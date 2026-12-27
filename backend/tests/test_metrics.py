import sys

import pytest
from prometheus_client import REGISTRY

import app as app_module
from auth import AuthConfig
from data.source import DataSource
from ws import stream as stream_mod


def _metric_val(name: str, labels: dict[str, str] | None = None) -> float:
    val = REGISTRY.get_sample_value(name, labels or {})
    return 0.0 if val is None else val


@pytest.fixture
def disabled_auth_client(monkeypatch, daily_bars):
    monkeypatch.delenv("METRICS_TOKEN", raising=False)
    monkeypatch.setitem(app_module.app.config, "AUTH", AuthConfig(disabled=True))
    monkeypatch.setattr(app_module.ds, "_fetch_bars", lambda symbol, tf, limit=500: daily_bars.tail(limit))
    return app_module.app.test_client()


def test_metrics_open_when_auth_disabled(disabled_auth_client):
    res = disabled_auth_client.get("/metrics")
    assert res.status_code == 200
    assert res.content_type.startswith("text/plain")
    body = res.get_data(as_text=True)
    expected_metrics = [
        "tradeview_stream_status_code",
        "tradeview_cache_requests_total",
        "tradeview_http_requests_total",
        "tradeview_ws_clients",
    ]
    # ProcessCollector reads /proc/self/statm and is Linux-only.
    if sys.platform.startswith("linux"):
        expected_metrics.append("process_resident_memory_bytes")
    for expected in expected_metrics:
        assert expected in body


def test_metrics_fails_closed_when_auth_enabled_no_token(monkeypatch):
    monkeypatch.delenv("METRICS_TOKEN", raising=False)
    monkeypatch.setitem(
        app_module.app.config,
        "AUTH",
        AuthConfig(disabled=False, secret="x" * 48, client_id="c", client_secret="s", allowed=frozenset({"u"})),
    )
    client = app_module.app.test_client()
    res = client.get("/metrics")
    assert res.status_code == 404
    assert res.is_json
    assert res.get_json() == {"error": "not found"}


def test_metrics_bearer_token_enforced(monkeypatch):
    monkeypatch.setenv("METRICS_TOKEN", "s3cr3t-metrics-tok")
    monkeypatch.setitem(app_module.app.config, "AUTH", AuthConfig(disabled=True))
    client = app_module.app.test_client()

    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Basic s3cr3t-metrics-tok"}).status_code == 401

    ok = client.get("/metrics", headers={"Authorization": "Bearer s3cr3t-metrics-tok"})
    assert ok.status_code == 200
    assert "tradeview_http_requests_total" in ok.get_data(as_text=True)


def test_http_and_bars_cache_metrics(disabled_auth_client):
    app_module.ds._cache.clear()
    req_before = _metric_val(
        "tradeview_http_requests_total", {"route": "/api/chart/<symbol>", "status": "200"}
    )
    health_before = _metric_val(
        "tradeview_http_requests_total", {"route": "/api/health", "status": "200"}
    )
    miss_before = _metric_val("tradeview_cache_requests_total", {"cache": "bars", "outcome": "miss"})
    hit_before = _metric_val("tradeview_cache_requests_total", {"cache": "bars", "outcome": "hit"})

    assert disabled_auth_client.get("/api/health").status_code == 200
    assert disabled_auth_client.get("/api/chart/SPY?limit=10").status_code == 200
    assert disabled_auth_client.get("/api/chart/SPY?limit=10").status_code == 200

    assert _metric_val("tradeview_http_requests_total", {"route": "/api/health", "status": "200"}) == health_before + 1
    assert _metric_val(
        "tradeview_http_requests_total", {"route": "/api/chart/<symbol>", "status": "200"}
    ) == req_before + 2
    assert _metric_val("tradeview_cache_requests_total", {"cache": "bars", "outcome": "miss"}) == miss_before + 1
    assert _metric_val("tradeview_cache_requests_total", {"cache": "bars", "outcome": "hit"}) == hit_before + 1


def test_stream_status_metrics():
    ch = stream_mod.CHANNELS["crypto"]
    prev = ch.status
    try:
        ch.set_status("live")
        assert _metric_val("tradeview_stream_status_code", {"market": "crypto"}) == 5.0
        assert _metric_val("tradeview_stream_live", {"market": "crypto"}) == 1.0
        assert _metric_val("tradeview_stream_state", {"market": "crypto", "state": "live"}) == 1.0
        assert _metric_val("tradeview_stream_state", {"market": "crypto", "state": "disabled"}) == 0.0
    finally:
        ch.set_status(prev)


def test_quotes_cache_metrics(monkeypatch, daily_bars):
    ds = DataSource(provider="yfinance")
    monkeypatch.setattr(ds, "_fetch_bars", lambda symbol, tf, limit=500: daily_bars.tail(limit))
    miss_before = _metric_val("tradeview_cache_requests_total", {"cache": "quotes", "outcome": "miss"})
    hit_before = _metric_val("tradeview_cache_requests_total", {"cache": "quotes", "outcome": "hit"})

    q1 = ds.get_quotes(["SPY"])
    q2 = ds.get_quotes(["SPY"])
    assert "SPY" in q1 and "SPY" in q2
    assert _metric_val("tradeview_cache_requests_total", {"cache": "quotes", "outcome": "miss"}) == miss_before + 1
    assert _metric_val("tradeview_cache_requests_total", {"cache": "quotes", "outcome": "hit"}) == hit_before + 1
