"""Prometheus metrics definitions, helpers, and /metrics endpoint for TradeView.

Runs under a single Gunicorn worker (`-w 1 --threads 50`) so the default
in-process `prometheus_client` registry tracks all state, including built-in
`process_resident_memory_bytes` and `process_cpu_seconds_total`.

All label sets are strictly bounded (never raw ticker symbols).
"""
import os
import secrets
import time

from flask import Response, g, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

STREAM_STATES = ("disabled", "unauthorized", "starting", "reconnecting", "stopped", "live")
STREAM_STATUS_CODE = {
    "disabled": 0,
    "unauthorized": 1,
    "starting": 2,
    "reconnecting": 3,
    "stopped": 4,
    "live": 5,
}
MARKETS_LABELS = ("stocks", "crypto")
PROVIDERS = ("yfinance", "alpaca", "alpaca_crypto")
HTTP_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
FETCH_BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)

# ── Metric definitions ────────────────────────────────────────────────────────

STREAM_STATE = Gauge(
    "tradeview_stream_state",
    "One-hot state of each Alpaca live stream",
    ["market", "state"],
)
STREAM_STATUS = Gauge(
    "tradeview_stream_status_code",
    "Numeric state of each Alpaca stream (0=disabled,1=unauthorized,2=starting,3=reconnecting,4=stopped,5=live)",
    ["market"],
)
STREAM_LIVE = Gauge(
    "tradeview_stream_live",
    "1 if the Alpaca stream for market is live, else 0",
    ["market"],
)
STREAM_TICKS = Counter(
    "tradeview_stream_ticks_total",
    "Total live bars received from Alpaca streams",
    ["market"],
)
STREAM_LAST_TICK = Gauge(
    "tradeview_stream_last_tick_timestamp_seconds",
    "Unix timestamp of last live bar received",
    ["market"],
)
STREAM_RECONNECTS = Counter(
    "tradeview_stream_reconnects_total",
    "Total Alpaca stream reconnect attempts",
    ["market"],
)
STREAM_SUBSCRIPTIONS = Gauge(
    "tradeview_stream_subscriptions",
    "Active refcounted symbols subscribed on each stream",
    ["market"],
)
WS_CLIENTS = Gauge(
    "tradeview_ws_clients",
    "Currently connected Socket.IO clients",
)
CACHE_REQUESTS = Counter(
    "tradeview_cache_requests_total",
    "In-memory data cache lookups",
    ["cache", "outcome"],
)
CACHE_ENTRIES = Gauge(
    "tradeview_cache_entries",
    "Current number of entries in each in-memory cache",
    ["cache"],
)
UPSTREAM_FETCH_DURATION = Histogram(
    "tradeview_upstream_fetch_duration_seconds",
    "Upstream market-data fetch duration in seconds",
    ["provider"],
    buckets=FETCH_BUCKETS,
)
UPSTREAM_FETCH_ERRORS = Counter(
    "tradeview_upstream_fetch_errors_total",
    "Upstream market-data fetch errors (including fallbacks)",
    ["provider"],
)
HTTP_REQUESTS = Counter(
    "tradeview_http_requests_total",
    "HTTP API requests by Flask route rule and status code",
    ["route", "status"],
)
HTTP_REQUEST_DURATION = Histogram(
    "tradeview_http_request_duration_seconds",
    "HTTP API request duration in seconds",
    ["route"],
    buckets=HTTP_BUCKETS,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def record_stream_status(market: str, status: str) -> None:
    """Update one-hot, numeric, and live gauges for a stream channel."""
    for state in STREAM_STATES:
        STREAM_STATE.labels(market=market, state=state).set(1 if state == status else 0)
    STREAM_STATUS.labels(market=market).set(STREAM_STATUS_CODE.get(status, 0))
    STREAM_LIVE.labels(market=market).set(1 if status == "live" else 0)


def record_stream_tick(market: str) -> None:
    STREAM_TICKS.labels(market=market).inc()
    STREAM_LAST_TICK.labels(market=market).set(time.time())


def record_stream_reconnect(market: str) -> None:
    STREAM_RECONNECTS.labels(market=market).inc()


def set_stream_subscriptions(market: str, count: int) -> None:
    STREAM_SUBSCRIPTIONS.labels(market=market).set(count)


def set_ws_clients(count: int) -> None:
    WS_CLIENTS.set(count)


def record_cache(cache: str, hit: bool, size: int | None = None) -> None:
    CACHE_REQUESTS.labels(cache=cache, outcome="hit" if hit else "miss").inc()
    if size is not None:
        CACHE_ENTRIES.labels(cache=cache).set(size)


def set_cache_entries(cache: str, size: int) -> None:
    CACHE_ENTRIES.labels(cache=cache).set(size)


def observe_upstream_fetch(provider: str, duration_s: float, error: bool = False) -> None:
    UPSTREAM_FETCH_DURATION.labels(provider=provider).observe(max(0.0, duration_s))
    if error:
        UPSTREAM_FETCH_ERRORS.labels(provider=provider).inc()


# Seed initial series at import time so Prometheus receives non-empty targets immediately.
for _market in MARKETS_LABELS:
    record_stream_status(_market, "disabled")
    STREAM_TICKS.labels(market=_market)
    STREAM_RECONNECTS.labels(market=_market)
    STREAM_SUBSCRIPTIONS.labels(market=_market).set(0)
    STREAM_LAST_TICK.labels(market=_market).set(0)
WS_CLIENTS.set(0)
for _cache in ("bars", "quotes"):
    CACHE_ENTRIES.labels(cache=_cache).set(0)
    CACHE_REQUESTS.labels(cache=_cache, outcome="hit")
    CACHE_REQUESTS.labels(cache=_cache, outcome="miss")
for _provider in PROVIDERS:
    UPSTREAM_FETCH_ERRORS.labels(provider=_provider)


# ── Flask integration ─────────────────────────────────────────────────────────

def init_metrics(app) -> None:
    """Register API request instrumentation and fail-safe `/metrics` route.

    Call before `init_auth(app)` so auth rejections (401/503) are timed too.
    """

    @app.before_request
    def _metrics_before():
        if request.path.startswith("/api/"):
            g._metrics_start = time.monotonic()

    @app.after_request
    def _metrics_after(resp):
        if request.path.startswith("/api/"):
            start = getattr(g, "_metrics_start", None)
            route = request.url_rule.rule if request.url_rule else "unmatched"
            HTTP_REQUESTS.labels(route=route, status=str(resp.status_code)).inc()
            if start is not None:
                HTTP_REQUEST_DURATION.labels(route=route).observe(max(0.0, time.monotonic() - start))
        return resp

    @app.route("/metrics")
    def prometheus_metrics():
        # Explicit token overrides AUTH_DISABLED; otherwise fail closed when OAuth auth is active.
        token = os.getenv("METRICS_TOKEN", "")
        if token:
            auth_header = request.headers.get("Authorization", "")
            provided = auth_header[7:] if auth_header.startswith("Bearer ") else ""
            if not provided or not secrets.compare_digest(provided, token):
                return jsonify({"error": "unauthorized"}), 401
        else:
            cfg = app.config.get("AUTH")
            if cfg is None or not cfg.disabled:
                return jsonify({"error": "not found"}), 404
        return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)
