import json

import pandas as pd
import pytest

import app as app_module
from auth import AuthConfig
from tests.conftest import make_bars


@pytest.fixture
def client(monkeypatch, daily_bars):
    monkeypatch.setattr(app_module.ds, "get_bars", lambda symbol, tf, limit=500: daily_bars.tail(limit))
    monkeypatch.setitem(app_module.app.config, "AUTH", AuthConfig(disabled=True))
    return app_module.app.test_client()


def _chart(client, indicators):
    return client.get("/api/chart/SPY", query_string={"indicators": json.dumps(indicators)})


def test_bad_limit_is_400(client):
    res = client.get("/api/chart/SPY?limit=abc")
    assert res.status_code == 400
    assert "limit" in res.get_json()["error"]


def test_unknown_indicator_and_bad_param_warn(client):
    res = _chart(client, [{"fn": "nope"},
                          {"fn": "ema", "kwargs": {"length": 0}},
                          {"fn": "rsi", "kwargs": {"length": 14}}])
    body = res.get_json()
    assert res.status_code == 200
    assert any("nope" in w for w in body["warnings"])
    assert any("length" in w for w in body["warnings"])
    assert [m["key"] for m in body["indicators"]] == ["RSI_14"]


def test_duplicate_indicator_skipped(client):
    res = _chart(client, [{"fn": "ema", "kwargs": {"length": 20}},
                          {"fn": "ema", "kwargs": {"length": 20.0}}])
    assert [m["key"] for m in res.get_json()["indicators"]] == ["EMA_20"]


def test_vwap_anchor_follows_timeframe():
    df = make_bars(pd.date_range("2025-01-02", periods=40, freq="B", tz="UTC"))
    engine, _ = app_module._build_engine(df, [{"fn": "vwap", "kwargs": {}}], "1Day")
    assert engine._indicator_meta[0]["label"] == "VWAP (20)"
    engine, _ = app_module._build_engine(df, [{"fn": "vwap", "kwargs": {}}], "5Min")
    assert engine._indicator_meta[0]["label"] == "VWAP"
    # 24/7 crypto has no US session: intraday VWAP anchors at the UTC day.
    engine, _ = app_module._build_engine(df, [{"fn": "vwap", "kwargs": {}}], "5Min", "BTC-USD")
    assert engine._indicator_meta[0]["label"] == "VWAP (UTC)"
    engine, _ = app_module._build_engine(df, [{"fn": "vwap", "kwargs": {}}], "1Day", "BTC-USD")
    assert engine._indicator_meta[0]["label"] == "VWAP (20)"


def test_indicators_endpoint_lists_params(client):
    body = client.get("/api/indicators").get_json()
    assert "ema" in body["standard"] and "vwap" in body["custom"]
    assert body["params"]["ema"]["length"] == {"type": "int", "min": 1, "max": 500}


# ── Presets ───────────────────────────────────────────────────────────────────

def test_presets_endpoint_shape(client):
    body = client.get("/api/presets").get_json()
    names = [p["name"] for p in body]
    assert set(names) == set(app_module.INDICATOR_PRESETS)
    kinds = [p["kind"] for p in body]
    assert kinds == sorted(kinds, key=lambda k: k != "core")       # core first
    for p in body:
        assert p["label"] and p["desc"] and p["tf"]
        assert p["markets"] and set(p["markets"]) <= set(app_module.MARKETS), p["name"]
        assert p["indicators"] == app_module.INDICATOR_PRESETS[p["name"]]


def test_every_preset_is_valid():
    # Every preset has display info and only uses registered fns with valid kwargs.
    assert set(app_module.PRESET_INFO) == set(app_module.INDICATOR_PRESETS)
    for name, items in app_module.INDICATOR_PRESETS.items():
        for item in items:
            assert item["fn"] in app_module.INDICATORS, (name, item)
            _, schema = app_module.INDICATORS[item["fn"]]
            for k, v in item["kwargs"].items():
                assert k in schema, (name, item)
                app_module._coerce(item["fn"], k, v, schema[k])


def test_every_preset_builds_without_warnings():
    df = make_bars(pd.date_range("2023-01-02", periods=400, freq="B", tz="UTC"))
    for name, items in app_module.INDICATOR_PRESETS.items():
        engine, warnings = app_module._build_engine(df, items, "1Day")
        assert warnings == [], (name, warnings)
        assert engine._indicator_meta, name


def test_unknown_signal_combo_warns(client):
    body = _chart(client, [{"fn": "sig", "kwargs": {"combo": "nope"}}]).get_json()
    assert any("combo" in w for w in body["warnings"])
    assert body["indicators"] == []


# ── Socket.IO stream status ───────────────────────────────────────────────────

def test_stream_status_sent_on_subscribe(client, monkeypatch):
    import ws.stream as stream
    monkeypatch.setattr(stream, "subscribe", lambda symbol: None)
    monkeypatch.setattr(stream, "unsubscribe", lambda symbol: None)
    sio = app_module.socketio.test_client(app_module.app, flask_test_client=client)
    assert sio.is_connected()
    sio.emit("subscribe", {"symbol": "SPY"})
    events = [e for e in sio.get_received() if e["name"] == "stream_status"]
    payloads = [e["args"][0] for e in events]
    assert {p["market"]: p["status"] for p in payloads} == stream.get_status()
    sio.disconnect()


def test_markets_endpoint(client):
    body = client.get("/api/markets").get_json()
    assert body["crypto"]["default"] == "BTC-USD"
    assert body["stocks"]["default"] in body["stocks"]["watchlist"]


# ── Yahoo lookback ────────────────────────────────────────────────────────────

def test_yf_lookback_fits_limit_and_yahoo_caps():
    from datetime import timedelta
    from data.source import yf_lookback, MAX_LOOKBACK_YF

    # 500 daily bars ≈ 2 years of trading days, not the old fixed 5 years.
    assert timedelta(days=500 * 7 / 5) < yf_lookback("1Day", 500) < timedelta(days=365 * 3)
    # Grows with the limit, never past Yahoo's intraday caps.
    assert yf_lookback("1Day", 5000) > yf_lookback("1Day", 500)
    for tf, cap in MAX_LOOKBACK_YF.items():
        assert yf_lookback(tf, 5000) <= cap, tf
    assert yf_lookback("1Min", 500) == timedelta(days=7)


# ── Hardening: A1 (Socket.IO origin), A7 (unknown preset), A8 (symbol validation) ──

def test_socket_same_origin_allowed_and_cross_origin_rejected(client, monkeypatch):
    import ws.stream as stream
    monkeypatch.setattr(stream, "subscribe", lambda symbol: None)
    monkeypatch.setattr(stream, "unsubscribe", lambda symbol: None)

    sio = app_module.socketio.test_client(
        app_module.app,
        flask_test_client=client,
        headers={"Origin": "http://localhost"},
    )
    assert sio.is_connected()
    sio.disconnect()

    env = {"wsgi.url_scheme": "http", "HTTP_HOST": "localhost:8000"}
    assert app_module._allow_socket_origin("http://localhost:8000", env) is True
    assert app_module._allow_socket_origin("https://evil.example", env) is False
    assert app_module._allow_socket_origin(None, env) is True


def test_unknown_preset_warns(client):
    res = client.get("/api/chart/SPY?preset=nope")
    body = res.get_json()
    assert res.status_code == 200
    assert any("unknown preset" in w for w in body["warnings"])


@pytest.mark.parametrize("bad", ["..%5C..%5Cx", "c:%5Cx", "BAD SYMBOL", "A" * 13])
def test_rl_signals_rejects_invalid_symbol(client, bad):
    res = client.get(f"/api/signals/{bad}")
    assert res.status_code == 400


def test_rl_signals_404_hides_checked_paths(client, monkeypatch, tmp_path):
    monkeypatch.setenv("RL_SIGNALS_DIR", str(tmp_path))
    res = client.get("/api/signals/NOSUCHTICKER")
    body = res.get_json()
    assert res.status_code == 404
    assert "checked_paths" not in body


# ── /api/quotes ───────────────────────────────────────────────────────────────

def test_quotes_endpoint_returns_price_and_change(client, monkeypatch):
    app_module.ds._quote_cache.clear()
    bars = make_bars(pd.date_range("2025-01-02", periods=5, freq="B", tz="UTC"))
    monkeypatch.setattr(app_module.ds, "get_bars", lambda symbol, tf, limit=5: bars)

    res = client.get("/api/quotes?symbols=spy,qqq")
    assert res.status_code == 200
    quotes = res.get_json()["quotes"]
    assert set(quotes) == {"SPY", "QQQ"}
    expected_last = round(float(bars["close"].iloc[-1]), 4)
    expected_prev = round(float(bars["close"].iloc[-2]), 4)
    expected_pct = round((float(bars["close"].iloc[-1]) - float(bars["close"].iloc[-2])) / float(bars["close"].iloc[-2]) * 100.0, 2)
    assert quotes["SPY"] == {"price": expected_last, "prevClose": expected_prev, "changePct": expected_pct}


def test_quotes_skips_invalid_and_failed_symbols(client, monkeypatch):
    app_module.ds._quote_cache.clear()
    bars = make_bars(pd.date_range("2025-01-02", periods=5, freq="B", tz="UTC"))

    def fake_get_bars(symbol, tf, limit=5):
        if symbol == "BADONE":
            raise ValueError("boom")
        return bars

    monkeypatch.setattr(app_module.ds, "get_bars", fake_get_bars)
    res = client.get("/api/quotes?symbols=SPY,..%5Cx,BADONE")
    assert res.status_code == 200
    quotes = res.get_json()["quotes"]
    assert list(quotes) == ["SPY"]


# ── Phase 2: gzip compression & RL signals TTL+mtime cache ───────────────────

def test_gzip_compresses_large_json_and_skips_small_or_auth(client):
    import gzip

    res = client.get("/api/chart/SPY?limit=100&preset=full", headers={"Accept-Encoding": "gzip"})
    assert res.status_code == 200
    assert res.headers.get("Content-Encoding") == "gzip"
    assert "Accept-Encoding" in res.headers.get("Vary", "")
    raw = gzip.decompress(res.data)
    assert len(res.data) < len(raw)
    assert "candles" in json.loads(raw)

    small = client.get("/api/health", headers={"Accept-Encoding": "gzip"})
    assert small.status_code == 200
    assert "Content-Encoding" not in small.headers

    auth_res = client.get("/auth/me", headers={"Accept-Encoding": "gzip"})
    assert "Content-Encoding" not in auth_res.headers


def test_rl_signals_cache_hits_and_invalidates_on_mtime_change(client, monkeypatch, tmp_path):
    import os

    app_module._rl_cache.clear()
    monkeypatch.setenv("RL_SIGNALS_DIR", str(tmp_path))
    sig_file = tmp_path / "spy_signals.json"
    sig_file.write_text(json.dumps({"version": 1, "signals": []}))

    loads = 0
    real_load = app_module._json.load

    def counted_load(fh):
        nonlocal loads
        loads += 1
        return real_load(fh)

    monkeypatch.setattr(app_module._json, "load", counted_load)

    r1 = client.get("/api/signals/SPY")
    r2 = client.get("/api/signals/SPY")
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.get_json()["version"] == 1 and r2.get_json()["version"] == 1
    assert loads == 1

    # Bump content and mtime -> cache invalidates immediately without waiting for TTL.
    sig_file.write_text(json.dumps({"version": 2, "signals": []}))
    st = os.stat(sig_file)
    os.utime(sig_file, (st.st_atime, st.st_mtime + 5))

    r3 = client.get("/api/signals/SPY")
    assert r3.status_code == 200
    assert r3.get_json()["version"] == 2
    assert loads == 2


# ── Phase 3: combo & squeeze parameter pass-through ──────────────────────────

def test_combo_signals_and_sqz_inherit_edited_indicator_params():
    from indicators.custom.combo_signals import combo_signals
    from indicators.custom.momentum import squeeze_momentum

    df = make_bars(pd.date_range("2023-01-02", periods=300, freq="B", tz="UTC"), seed=3)

    eng, warns = app_module._build_engine(
        df,
        [{"fn": "bbands", "kwargs": {"length": 15, "std": 1.0}},
         {"fn": "kc", "kwargs": {"length": 18, "scalar": 1.2}},
         {"fn": "sqz", "kwargs": {}},
         {"fn": "sig", "kwargs": {"combo": "bbrsi"}}],
        "1Day",
    )
    assert warns == []

    expected_sqz = squeeze_momentum(df, bb_period=15, bb_mult=1.0, kc_period=18, kc_mult=1.2)
    pd.testing.assert_series_equal(eng.df["SQZ_VAL"], expected_sqz["SQZ_VAL"], check_names=False)

    expected_sig = combo_signals(
        df, "bbrsi", anchor="rolling",
        params={"bb_length": 15, "bb_std": 1.0, "kc_length": 18, "kc_scalar": 1.2},
    )
    pd.testing.assert_series_equal(eng.df["SIG_BBRSI_BUY"], expected_sig["SIG_BBRSI_BUY"], check_names=False)
    pd.testing.assert_series_equal(eng.df["SIG_BBRSI_SELL"], expected_sig["SIG_BBRSI_SELL"], check_names=False)


# ── /api/rankings ─────────────────────────────────────────────────────────────

def test_rankings_endpoint_default_and_fallback(client, monkeypatch, tmp_path):
    app_module._rl_cache.clear()
    monkeypatch.setenv("RL_SIGNALS_DIR", str(tmp_path))

    # Empty dir -> 404 without leaking candidate paths.
    r404 = client.get("/api/rankings")
    assert r404.status_code == 404
    assert "checked_paths" not in r404.get_json()

    # Fallback to rankings_crypto_carry_v3.json when rankings_latest.json is absent.
    app_module._rl_cache.clear()
    (tmp_path / "rankings_crypto_carry_v3.json").write_text(
        json.dumps({"exp_id": "crypto_carry_v3", "rankings": []}),
        encoding="utf-8",
    )
    rv3 = client.get("/api/rankings")
    assert rv3.status_code == 200
    assert rv3.get_json()["exp_id"] == "crypto_carry_v3"

    # rankings_latest.json takes priority once written.
    app_module._rl_cache.clear()
    (tmp_path / "rankings_latest.json").write_text(
        json.dumps({"exp_id": "hyperliquid_carry_live", "rankings": [{"symbol": "BTC-USD"}]}),
        encoding="utf-8",
    )
    rlatest = client.get("/api/rankings")
    assert rlatest.status_code == 200
    assert rlatest.get_json()["exp_id"] == "hyperliquid_carry_live"


@pytest.mark.parametrize("bad_exp", ["../secret", "bad id!", "a" * 65])
def test_rankings_endpoint_rejects_invalid_exp_id(client, bad_exp):
    res = client.get("/api/rankings", query_string={"exp_id": bad_exp})
    assert res.status_code == 400


def test_rankings_endpoint_exp_id_and_mtime_cache(client, monkeypatch, tmp_path):
    import os

    app_module._rl_cache.clear()
    monkeypatch.setenv("RL_SIGNALS_DIR", str(tmp_path))
    rank_file = tmp_path / "rankings_hyperliquid_carry_live.json"
    rank_file.write_text(json.dumps({"exp_id": "hyperliquid_carry_live", "version": 1}), encoding="utf-8")

    loads = 0
    real_load = app_module._json.load

    def counted_load(fh):
        nonlocal loads
        loads += 1
        return real_load(fh)

    monkeypatch.setattr(app_module._json, "load", counted_load)

    r1 = client.get("/api/rankings?exp_id=hyperliquid_carry_live")
    r2 = client.get("/api/rankings?exp_id=hyperliquid_carry_live")
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.get_json()["version"] == 1
    assert loads == 1

    rank_file.write_text(json.dumps({"exp_id": "hyperliquid_carry_live", "version": 2}), encoding="utf-8")
    st = os.stat(rank_file)
    os.utime(rank_file, (st.st_atime, st.st_mtime + 5))

    r3 = client.get("/api/rankings?exp_id=hyperliquid_carry_live")
    assert r3.status_code == 200
    assert r3.get_json()["version"] == 2
    assert loads == 2
