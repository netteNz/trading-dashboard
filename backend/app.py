import gzip
import os
import re
import time
import threading
import json as _json
import logging
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix
from flask_socketio import SocketIO, join_room, leave_room, emit, disconnect
from dotenv import load_dotenv

from auth import init_auth, socket_user
from metrics import init_metrics, set_ws_clients
from data.source import DataSource
from markets import MARKETS, is_crypto
from indicators.engine import IndicatorEngine
from indicators.custom.vwap_band import ANCHORS as VWAP_ANCHORS
from indicators.custom.combo_signals import SIGNAL_RULES

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
)
log = logging.getLogger("app")

# Built React app (frontend/dist locally, /app/static in the container). Missing
# in plain local dev, where Vite serves the UI and proxies /api, /auth, /socket.io.
STATIC_DIR = os.path.abspath(os.getenv(
    "STATIC_DIR", os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")))

app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="")
if os.getenv("TRUST_PROXY") == "1":
    # Behind Azure Container Apps ingress: honour X-Forwarded-Proto/Host so
    # request.scheme/host_url reflect the public https URL.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# The UI is same-origin in production; these extra origins are for the Vite dev
# server, whose proxy forwards the browser's Origin header unchanged.
ALLOWED_ORIGINS = [o.strip() for o in os.getenv(
    "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()]
if os.getenv("PUBLIC_URL"):
    ALLOWED_ORIGINS.append(os.getenv("PUBLIC_URL").rstrip("/"))

def _allow_socket_origin(origin, environ):
    # Accept requests with no Origin (non-browser/test clients), explicitly configured
    # origins, and the request's own scheme://host (same-origin container deploys).
    if not origin or origin in ALLOWED_ORIGINS:
        return True
    scheme = environ.get("wsgi.url_scheme")
    host = environ.get("HTTP_HOST")
    return bool(scheme and host and origin == f"{scheme}://{host}")


CORS(app, origins=ALLOWED_ORIGINS, supports_credentials=True)
socketio = SocketIO(app, cors_allowed_origins=_allow_socket_origin, async_mode="threading")
# Register metrics before auth so 401/503 responses are included in API latency/counts.
init_metrics(app)
init_auth(app)

_GZIP_MIN_BYTES = 1024
_GZIP_MIMETYPES = frozenset({
    "application/json", "text/plain", "text/html",
    "application/javascript", "text/css",
})


@app.after_request
def _compress_response(response):
    # Skip /auth/* (BREACH defense in depth), streaming/passthrough, and small payloads.
    if (
        response.status_code != 200
        or response.direct_passthrough
        or "Content-Encoding" in response.headers
        or request.path.startswith("/auth/")
        or "gzip" not in request.headers.get("Accept-Encoding", "").lower()
        or response.mimetype not in _GZIP_MIMETYPES
    ):
        return response
    body = response.get_data()
    if len(body) < _GZIP_MIN_BYTES:
        return response
    compressed = gzip.compress(body, compresslevel=6)
    response.set_data(compressed)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = len(compressed)
    response.vary.add("Accept-Encoding")
    return response

ds = DataSource()

MAX_LIMIT = 5000
# Extra bars fetched ahead of the displayed window so long indicators (SMA 200,
# EMA 55, regime) are warmed up from the first visible bar; trimmed before sending.
WARMUP_BARS = 250
# Scorecard: how many bars after a marker are measured, and round-trip cost in bps.
HORIZON_BARS = 10
DEFAULT_COST_BPS = 10.0
INTRADAY_TIMEFRAMES = {"1Min", "5Min", "15Min", "30Min", "1Hour"}

# ── Indicator registry ────────────────────────────────────────────────────────
# fn → (IndicatorEngine method, {kwarg: spec}). A spec is (int|float, min, max)
# or (str, allowed_values). Anything not listed here is rejected with a warning.

_PERIOD = (int, 1, 500)
INDICATORS = {
    "ema":    ("add_ema",    {"length": _PERIOD}),
    "sma":    ("add_sma",    {"length": _PERIOD}),
    "bbands": ("add_bbands", {"length": (int, 2, 500), "std": (float, 0.1, 10.0)}),
    "bbp":    ("add_bb_percent_b", {"length": (int, 2, 500), "std": (float, 0.1, 10.0)}),
    "bbw":    ("add_bb_bandwidth", {"length": (int, 2, 500), "std": (float, 0.1, 10.0),
                                    "sqz_window": (int, 5, 500)}),
    "rsi":    ("add_rsi",    {"length": (int, 2, 500)}),
    "macd":   ("add_macd",   {"fast": _PERIOD, "slow": (int, 2, 500), "signal": _PERIOD}),
    "atr":    ("add_atr",    {"length": _PERIOD}),
    "stoch":  ("add_stoch",  {"k": _PERIOD, "d": _PERIOD, "smooth_k": _PERIOD}),
    "vwap":   ("add_vwap_band",           {"std_mult": (float, 0.1, 10.0), "period": _PERIOD,
                                           "anchor": (str, VWAP_ANCHORS)}),
    "mom":    ("add_momentum_oscillator", {"period": (int, 2, 500), "smooth": _PERIOD}),
    "sqz":    ("add_squeeze_momentum",    {}),
    "vol":    ("add_volume_profile",      {}),
    "tma":    ("add_triple_ma",           {"fast": _PERIOD, "mid": _PERIOD, "slow": _PERIOD}),
    "adx":    ("add_adx",     {"length": (int, 2, 500)}),
    "kc":     ("add_keltner", {"length": (int, 2, 500), "scalar": (float, 0.1, 10.0)}),
    "mfi":    ("add_mfi",     {"length": (int, 2, 500)}),
    "obv":    ("add_obv",     {"signal": _PERIOD}),
    "cmf":    ("add_cmf",     {"length": (int, 2, 500)}),
    "mrd":    ("add_market_regime", {}),
    "vdelta": ("add_volume_delta",  {"cum_period": (int, 2, 200)}),
    "sig":    ("add_combo_signals", {"combo": (str, tuple(SIGNAL_RULES)),
                                     "anchor": (str, VWAP_ANCHORS)}),
}
STANDARD_INDICATORS = ["ema", "sma", "bbands", "rsi", "macd", "atr", "stoch"]

# ── Indicator presets ─────────────────────────────────────────────────────────

DEFAULT_INDICATORS = [
    {"fn": "ema",    "kwargs": {"length": 20}},
    {"fn": "ema",    "kwargs": {"length": 50}},
    {"fn": "bbands", "kwargs": {}},
    {"fn": "rsi",    "kwargs": {}},
    {"fn": "macd",   "kwargs": {}},
    {"fn": "vwap",   "kwargs": {}},
    {"fn": "mom",    "kwargs": {}},
    {"fn": "vol",    "kwargs": {}},
]

def _combo(key: str, *indicators: dict) -> list[dict]:
    """A combo preset: its indicators plus its BUY/SELL confluence markers."""
    return [*indicators, {"fn": "sig", "kwargs": {"combo": key}}]


def _i(fn: str, **kwargs) -> dict:
    return {"fn": fn, "kwargs": kwargs}


INDICATOR_PRESETS = {
    "trend":    [_i("ema", length=20), _i("ema", length=50), _i("bbands"), _i("vwap"),
                 _i("tma", fast=3, mid=7, slow=20)],
    "momentum": [_i("rsi"), _i("macd"), _i("mom")],
    "scalp":    [_i("ema", length=9), _i("ema", length=21), _i("rsi"), _i("stoch")],
    "full":     DEFAULT_INDICATORS,
    # ── Combo presets (signal rules: indicators/custom/combo_signals.py) ─────────
    "ttp":    _combo("ttp", _i("ema", length=9), _i("ema", length=21), _i("ema", length=55), _i("rsi")),
    "tsf":    _combo("tsf", _i("ema", length=20), _i("ema", length=50), _i("adx"), _i("macd")),
    "ksqz":   _combo("ksqz", _i("bbands"), _i("kc"), _i("sqz")),
    "bbrsi":  _combo("bbrsi", _i("bbands"), _i("rsi"), _i("vol")),
    "osc":    _combo("osc", _i("rsi"), _i("mfi"), _i("bbands")),
    "tmt":    _combo("tmt", _i("sma", length=50), _i("sma", length=100), _i("sma", length=200),
                     _i("macd"), _i("rsi")),
    "wvs":    _combo("wvs", _i("obv"), _i("cmf"), _i("sqz")),
    "vrb":    _combo("vrb", _i("vwap"), _i("stoch"), _i("atr")),
    "mburst": _combo("mburst", _i("ema", length=9), _i("ema", length=21), _i("sqz"), _i("vol")),
    "vcs":    _combo("vcs", _i("rsi", length=7), _i("vwap"), _i("atr")),
    "regime": [_i("mrd"), _i("adx"), _i("atr")],
    # ── Crypto combos (24/7: UTC-day VWAP, trend-pullback RSI) ──────────────────
    "bmsb":   _combo("bmsb", _i("sma", length=20), _i("ema", length=21), _i("atr")),
    "cpb":    _combo("cpb", _i("ema", length=21), _i("ema", length=55), _i("rsi"), _i("atr")),
    "uvb":    _combo("uvb", _i("vwap"), _i("adx"), _i("atr")),
    # ── Both markets ────────────────────────────────────────────────────────────
    "rdiv":   _combo("rdiv", _i("rsi"), _i("atr")),
    "divs":   _combo("divs", _i("rsi"), _i("macd"), _i("obv"), _i("atr")),
}

# Display info for every preset — the one place the UI gets labels from.
# "markets" picks which market toggle(s) list it. Volume-spike combos stay
# stocks-only: single-venue crypto volume (Alpaca) is too thin to trust.
_BOTH, _STOCKS, _CRYPTO = ["stocks", "crypto"], ["stocks"], ["crypto"]
PRESET_INFO = {
    "trend":    {"kind": "core", "markets": _BOTH,  "label": "Trend",    "desc": "EMA 20/50, BB, VWAP, Triple MA", "tf": "any"},
    "momentum": {"kind": "core", "markets": _BOTH,  "label": "Momentum", "desc": "RSI, MACD, Mom Osc",             "tf": "any"},
    "scalp":    {"kind": "core", "markets": _BOTH,  "label": "Scalp",    "desc": "EMA 9/21, RSI, Stoch",           "tf": "1m–15m"},
    "full":     {"kind": "core", "markets": _BOTH,  "label": "Full",     "desc": "Default overview",               "tf": "any"},
    "ttp":    {"kind": "combo", "markets": _BOTH, "label": "Triple Trend Pulse",    "tf": "1H, 1D",
               "desc": "Stacked EMA 9/21/55 + RSI 50 cross"},
    "tsf":    {"kind": "combo", "markets": _BOTH, "label": "Trend Strength Filter", "tf": "1D",
               "desc": "EMA 20/50 trend, ADX > 25, MACD flip"},
    "ksqz":   {"kind": "combo", "markets": _BOTH, "label": "Keltner Squeeze",       "tf": "15m, 1H",
               "desc": "BB inside KC, breakout on release"},
    "bbrsi":  {"kind": "combo", "markets": _STOCKS, "label": "BB-RSI Reversal",       "tf": "1H, 1D",
               "desc": "Band tag + RSI extreme + volume spike"},
    "osc":    {"kind": "combo", "markets": _STOCKS, "label": "Oversold Confluence",   "tf": "1D",
               "desc": "RSI, MFI and BB all at extremes"},
    "tmt":    {"kind": "combo", "markets": _STOCKS, "label": "Triple MA Trend",       "tf": "1D",
               "desc": "SMA 50/100/200 stack + MACD + RSI band"},
    "wvs":    {"kind": "combo", "markets": _STOCKS, "label": "Wyckoff Volume",        "tf": "1D",
               "desc": "CMF zero cross confirmed by OBV"},
    "vrb":    {"kind": "combo", "markets": _BOTH, "label": "VWAP Rubber Band",      "tf": "5m, 15m",
               "desc": "Mean reversion from VWAP bands"},
    "mburst": {"kind": "combo", "markets": _STOCKS, "label": "Momentum Burst",        "tf": "1m, 5m",
               "desc": "EMA ribbon + squeeze flip + volume"},
    "vcs":    {"kind": "combo", "markets": _BOTH, "label": "VWAP Cross Scalp",      "tf": "1m, 5m",
               "desc": "VWAP cross with RSI 7 momentum"},
    "regime": {"kind": "combo", "markets": _BOTH, "label": "Market Regime",         "tf": "1D",
               "desc": "Trend / range / high-vol context"},
    "bmsb":   {"kind": "combo", "markets": _CRYPTO, "label": "Bull Market Support Band", "tf": "1W, 1D",
               "desc": "Close reclaims / loses the SMA 20 + EMA 21 band"},
    "cpb":    {"kind": "combo", "markets": _CRYPTO, "label": "Crypto Trend Pullback",    "tf": "1H, 1D",
               "desc": "EMA 21/55 trend, RSI reclaims 40 (loses 60)"},
    "uvb":    {"kind": "combo", "markets": _CRYPTO, "label": "UTC VWAP Breakout",        "tf": "5m, 15m",
               "desc": "Break of the UTC-day VWAP band, ADX > 20, ATR rising"},
    "rdiv":   {"kind": "combo", "markets": _BOTH, "label": "RSI Divergence",           "tf": "1H, 1D",
               "desc": "Lower low + higher RSI low (and mirror), confirmed 3 bars after the swing"},
    "divs":   {"kind": "combo", "markets": _BOTH, "label": "Divergence Scanner",       "tf": "1H, 1D",
               "desc": "2-of-3 confirmed divergence across RSI, MACD, and OBV"},
}


def _coerce(fn: str, name: str, value, spec):
    """Validate one kwarg against its spec. Returns the coerced value or raises ValueError."""
    kind = spec[0]
    if kind is str:
        if value not in spec[1]:
            raise ValueError(f"{fn}: {name} must be one of {list(spec[1])}")
        return value
    lo, hi = spec[1], spec[2]
    if isinstance(value, bool):
        raise ValueError(f"{fn}: {name} must be a number")
    try:
        num = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{fn}: {name} must be a number")
    if kind is int:
        if not num.is_integer():
            raise ValueError(f"{fn}: {name} must be a whole number")
        num = int(num)
    if not lo <= num <= hi:
        raise ValueError(f"{fn}: {name} must be between {lo} and {hi}")
    return num


_PARAM_PASS_MAP = {
    "bbands": {"length": "bb_length", "std": "bb_std"},
    "kc":     {"length": "kc_length", "scalar": "kc_scalar"},
    "rsi":    {"length": "rsi_length"},
    "adx":    {"length": "adx_length"},
    "mfi":    {"length": "mfi_length"},
    "cmf":    {"length": "cmf_length"},
    "obv":    {"signal": "obv_signal"},
    "atr":    {"length": "atr_length"},
    "vwap":   {"std_mult": "vwap_std_mult", "period": "vwap_period"},
    "macd":   {"fast": "macd_fast", "slow": "macd_slow", "signal": "macd_signal"},
    "stoch":  {"k": "stoch_k", "d": "stoch_d", "smooth_k": "stoch_smooth_k"},
}


def _build_engine(df, indicator_list: list, timeframe: str = "1Day",
                  symbol: str = "") -> tuple[IndicatorEngine, list[str]]:
    engine = IndicatorEngine(df)
    warnings: list[str] = []
    seen: set[tuple[str, str]] = set()
    validated: list[tuple[str, str, dict]] = []
    active_params: dict = {}

    for item in indicator_list:
        if not isinstance(item, dict):
            warnings.append(f"ignored malformed indicator entry: {item!r}")
            continue
        fn = item.get("fn", "")
        raw_kw = item.get("kwargs") or {}
        if fn not in INDICATORS:
            warnings.append(f"unknown indicator: {fn!r}")
            continue
        if not isinstance(raw_kw, dict):
            warnings.append(f"{fn}: kwargs must be an object")
            continue

        method, schema = INDICATORS[fn]
        kw = {}
        try:
            for name, value in raw_kw.items():
                if name not in schema:
                    warnings.append(f"{fn}: ignored unknown parameter {name!r}")
                    continue
                kw[name] = _coerce(fn, name, value, schema[name])
        except ValueError as e:
            warnings.append(str(e))
            continue

        # Session-anchored VWAP is meaningless on daily/weekly bars (one bar
        # per session), so default to a rolling VWAP there. 24/7 crypto has no
        # US session: its intraday VWAP resets at the UTC daily open.
        if fn in ("vwap", "sig") and "anchor" not in kw:
            if timeframe not in INTRADAY_TIMEFRAMES:
                kw["anchor"] = "rolling"
            else:
                kw["anchor"] = "utc" if symbol and is_crypto(symbol) else "session"

        dedupe_key = (fn, _json.dumps(kw, sort_keys=True))
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        validated.append((fn, method, kw))

        # Record first-seen edited params so squeeze & combo signals match the overlay.
        for src_k, dst_k in _PARAM_PASS_MAP.get(fn, {}).items():
            if src_k in kw and dst_k not in active_params:
                active_params[dst_k] = kw[src_k]

    for fn, method, kw in validated:
        call_kw = dict(kw)
        if fn == "sig" and active_params:
            call_kw["params"] = active_params
        elif fn == "sqz" and active_params:
            for src_k, dst_k in (("bb_length", "bb_period"), ("bb_std", "bb_mult"),
                                 ("kc_length", "kc_period"), ("kc_scalar", "kc_mult")):
                if src_k in active_params:
                    call_kw[dst_k] = active_params[src_k]
        try:
            getattr(engine, method)(**call_kw)
        except Exception as e:
            log.warning("indicator %s%s failed: %s", fn, kw, e)
            warnings.append(f"{fn}: {e}")

    return engine, warnings


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/api/health")
def health():
    from ws.stream import get_status
    return jsonify({"status": "ok", "provider": ds.provider, "stream": get_status()})


@app.route("/api/chart/<symbol>")
def get_chart(symbol: str):
    timeframe = request.args.get("tf", "1Day")
    preset    = request.args.get("preset", "full")

    try:
        limit = int(request.args.get("limit", 500))
    except ValueError:
        return jsonify({"error": "limit must be an integer"}), 400
    limit = max(1, min(limit, MAX_LIMIT))

    try:
        horizon = int(request.args.get("horizon", HORIZON_BARS))
    except ValueError:
        return jsonify({"error": "horizon must be an integer"}), 400
    horizon = max(1, min(horizon, 100))

    try:
        cost_bps = float(request.args.get("cost_bps", DEFAULT_COST_BPS))
    except ValueError:
        return jsonify({"error": "cost_bps must be a number"}), 400
    cost_bps = max(0.0, min(cost_bps, 100.0))

    warnings: list[str] = []
    raw_indicators = request.args.get("indicators")
    if preset in INDICATOR_PRESETS:
        indicator_list = INDICATOR_PRESETS[preset]
    else:
        indicator_list = DEFAULT_INDICATORS
        if not raw_indicators:
            warnings.append(f"unknown preset {preset!r}; using 'full'")
    if raw_indicators:
        try:
            parsed = _json.loads(raw_indicators)
            if not isinstance(parsed, list):
                raise ValueError("indicators must be a JSON array")
            indicator_list = parsed
        except ValueError as e:
            warnings.append(f"bad indicators param ({e}); using preset {preset!r}")

    try:
        df = ds.get_bars(symbol, timeframe, limit=limit + WARMUP_BARS)
        engine, build_warnings = _build_engine(df, indicator_list, timeframe, symbol)
        # Scored before trimming: it needs the bars after each marker and a warm ATR.
        stats = engine.signal_stats(horizon=horizon, last=limit, cost_bps=cost_bps)
        payload = engine.tail(limit).serialize()
        payload["stats"] = stats
        payload["warnings"] = warnings + build_warnings
        return jsonify(payload)
    except Exception as e:
        log.warning("chart %s %s failed: %s", symbol, timeframe, e)
        return jsonify({"error": str(e)}), 400


@app.route("/api/markets")
def get_markets():
    return jsonify(MARKETS)


@app.route("/api/presets")
def get_presets():
    order = sorted(INDICATOR_PRESETS, key=lambda n: PRESET_INFO[n]["kind"] != "core")
    return jsonify([{"name": n, **PRESET_INFO[n], "indicators": INDICATOR_PRESETS[n]} for n in order])


@app.route("/api/presets/<name>")
def get_preset(name: str):
    indicators = INDICATOR_PRESETS.get(name)
    if indicators is None:
        return jsonify({"error": f"Unknown preset: {name}"}), 404
    return jsonify(indicators)


@app.route("/api/search")
def search():
    q = request.args.get("q", "")
    if not q:
        return jsonify([])
    return jsonify(ds.search_symbols(q))


@app.route("/api/quotes")
def get_quotes():
    raw = request.args.get("symbols", "").strip()
    if raw:
        symbols = [s.strip().upper() for s in raw.split(",") if s.strip()]
        symbols = [s for s in symbols if _RL_SYMBOL_RE.match(s)][:25]
    else:
        market = request.args.get("market", "stocks")
        if market not in MARKETS:
            market = "stocks"
        symbols = MARKETS[market]["watchlist"]
    return jsonify({"quotes": ds.get_quotes(symbols)})


@app.route("/api/indicators")
def list_indicators():
    def _spec_json(spec):
        if spec[0] is str:
            return {"type": "choice", "values": list(spec[1])}
        return {"type": spec[0].__name__, "min": spec[1], "max": spec[2]}

    return jsonify({
        "standard": STANDARD_INDICATORS,
        "custom":   [fn for fn in INDICATORS if fn not in STANDARD_INDICATORS],
        "params":   {fn: {k: _spec_json(s) for k, s in schema.items()}
                     for fn, (_, schema) in INDICATORS.items()},
    })


_RL_SYMBOL_RE = re.compile(r"^[A-Z0-9.\-]{1,12}$")
_EXP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,63}$")
_DEFAULT_RANKINGS_FILES = [
    "rankings_latest.json",
    "rankings_hyperliquid_carry_live.json",
    "rankings_crypto_carry_v3.json",
    "rankings_crypto_carry_v2.json",
]

RL_CACHE_TTL_HIT = 300.0
RL_CACHE_TTL_MISS = 60.0
RL_CACHE_MAX = 64
# (cache_id, env_override) -> (expires_at, file_path | None, mtime | None, payload | None)
_rl_cache: dict[tuple[str, str], tuple[float, str | None, float | None, dict | None]] = {}
_rl_cache_lock = threading.Lock()


def _rl_cache_put(cache_key: tuple[str, str], entry: tuple, now: float) -> None:
    with _rl_cache_lock:
        if len(_rl_cache) >= RL_CACHE_MAX:
            for k in [k for k, (exp, *_) in _rl_cache.items() if exp <= now]:
                del _rl_cache[k]
            if len(_rl_cache) >= RL_CACHE_MAX:
                del _rl_cache[min(_rl_cache, key=lambda k: _rl_cache[k][0])]
        _rl_cache[cache_key] = entry


def _signal_candidate_dirs(env_override: str | None) -> list[str]:
    """Candidate export directories: explicit env override only, else known sibling repos."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if env_override:
        return [os.path.normpath(env_override if os.path.isabs(env_override) else os.path.join(root, env_override))]
    candidates = [
        os.path.join(root, "../../agentic-dev/reinforcement-learning-stocks/data/dashboard_signals"),
        os.path.join(root, "../../agentic-development/reinforcement-learning-stocks/data/dashboard_signals"),
    ]
    return [os.path.normpath(d) for d in candidates]


def _read_cached_signal_json(cache_id: str, filenames: list[str], not_found_msg: str):
    env_override = os.getenv("RL_SIGNALS_DIR")
    cache_key = (cache_id, env_override or "")
    now = time.monotonic()

    with _rl_cache_lock:
        cached = _rl_cache.get(cache_key)
    if cached and cached[0] > now:
        _, cached_path, cached_mtime, cached_payload = cached
        if cached_path is None:
            return jsonify({"error": not_found_msg}), 404
        try:
            if os.stat(cached_path).st_mtime == cached_mtime:
                return jsonify(cached_payload)
        except OSError:
            pass  # File vanished or moved; fall through to re-probe.

    dirs = _signal_candidate_dirs(env_override)
    file_path = None
    for d in dirs:
        for fname in filenames:
            p = os.path.normpath(os.path.join(d, fname))
            if os.path.exists(p):
                file_path = p
                break
        if file_path is not None:
            break

    if file_path is None:
        log.debug("RL export not found for %s; checked dirs=%s files=%s", cache_id, dirs, filenames)
        _rl_cache_put(cache_key, (now + RL_CACHE_TTL_MISS, None, None, None), now)
        return jsonify({"error": not_found_msg}), 404

    try:
        mtime = os.stat(file_path).st_mtime
        with open(file_path, "r", encoding="utf-8") as f:
            payload = _json.load(f)
        _rl_cache_put(cache_key, (now + RL_CACHE_TTL_HIT, file_path, mtime, payload), now)
        return jsonify(payload)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/signals/<symbol>")
def get_rl_signals(symbol: str):
    clean = symbol.upper()
    if not _RL_SYMBOL_RE.match(clean):
        return jsonify({"error": f"Invalid symbol: {symbol}"}), 400
    return _read_cached_signal_json(
        f"sig:{clean}",
        [f"{clean.lower()}_signals.json"],
        f"Signals not found for {clean}",
    )


@app.route("/api/rankings")
def get_rankings():
    raw_exp = request.args.get("exp_id", "").strip()
    if raw_exp:
        exp_id = raw_exp.lower()
        if not _EXP_ID_RE.match(exp_id):
            return jsonify({"error": f"Invalid exp_id: {raw_exp}"}), 400
        return _read_cached_signal_json(
            f"rank:{exp_id}",
            [f"rankings_{exp_id}.json"],
            f"Rankings not found for {exp_id}",
        )
    return _read_cached_signal_json(
        "rank:__latest__",
        _DEFAULT_RANKINGS_FILES,
        "Rankings not found",
    )


# ── SocketIO events ───────────────────────────────────────────────────────────

# Symbols each connected client has subscribed to, so a closed tab releases
# its Alpaca subscriptions (ws.stream refcounts across clients).
_sid_symbols: dict[str, set[str]] = {}
_connected_sids: set[str] = set()


@socketio.on("connect")
def handle_connect(auth=None):
    # Cookies ride along with the Socket.IO handshake (same origin).
    if socket_user() is None:
        raise ConnectionRefusedError("unauthorized")
    _connected_sids.add(request.sid)
    set_ws_clients(len(_connected_sids))


@socketio.on("subscribe")
def handle_subscribe(data):
    from ws.stream import subscribe, get_status
    # The access token is short-lived but a socket can stay open for hours:
    # re-check on every subscribe and make the client refresh + reconnect.
    if socket_user() is None:
        emit("auth_expired")
        disconnect()
        return
    # Tell this client the Alpaca stream state now; later changes are broadcast.
    # (The client subscribes right after connecting, so this covers new sockets.)
    for market in MARKETS:
        emit("stream_status", {"market": market, "status": get_status(market)})
    symbol = (data or {}).get("symbol", "SPY").upper()
    symbols = _sid_symbols.setdefault(request.sid, set())
    if symbol in symbols:
        return
    symbols.add(symbol)
    join_room(symbol)
    subscribe(symbol)
    log.info("[ws] %s subscribed to %s", request.sid, symbol)


@socketio.on("unsubscribe")
def handle_unsubscribe(data):
    from ws.stream import unsubscribe
    symbol = (data or {}).get("symbol", "SPY").upper()
    symbols = _sid_symbols.get(request.sid, set())
    if symbol not in symbols:
        return
    symbols.discard(symbol)
    leave_room(symbol)
    unsubscribe(symbol)
    log.info("[ws] %s unsubscribed from %s", request.sid, symbol)


@socketio.on("disconnect")
def handle_disconnect(*_args):
    from ws.stream import unsubscribe
    _connected_sids.discard(request.sid)
    set_ws_clients(len(_connected_sids))
    for symbol in _sid_symbols.pop(request.sid, set()):
        unsubscribe(symbol)


# ── SPA ───────────────────────────────────────────────────────────────────────

@app.route("/")
def spa_index():
    if not os.path.exists(os.path.join(STATIC_DIR, "index.html")):
        return jsonify({"error": "frontend not built — use the Vite dev server on :3000"}), 404
    return send_from_directory(STATIC_DIR, "index.html")


@app.errorhandler(404)
def spa_fallback(err):
    # Client-side routes (and the post-login redirect with ?auth_error=) get the
    # SPA shell; API/auth misses stay JSON 404s.
    path = request.path
    if (request.method == "GET" and not path.startswith(("/api/", "/auth/", "/socket.io"))
            and os.path.exists(os.path.join(STATIC_DIR, "index.html"))):
        return send_from_directory(STATIC_DIR, "index.html")
    return jsonify({"error": "not found"}), 404


# ── Entry point ───────────────────────────────────────────────────────────────

_background_started = False


def start_background():
    """Start the Alpaca live stream once per process (no-op without API keys)."""
    global _background_started
    if _background_started:
        return
    _background_started = True
    from ws.stream import init_stream
    init_stream(socketio, feed=os.getenv("ALPACA_FEED", "iex"))


# Under gunicorn (the container) the module is imported, not run: ENABLE_STREAM=1
# is set in the Dockerfile. Tests and other importers don't start the stream.
if os.getenv("ENABLE_STREAM") == "1":
    start_background()


if __name__ == "__main__":
    port = int(os.getenv("FLASK_PORT", 5000))
    host = os.getenv("FLASK_HOST", "127.0.0.1")

    if os.getenv("ENABLE_STREAM", "1") != "0":
        start_background()

    log.info("starting on %s:%d — provider=%s", host, port, ds.provider)
    socketio.run(app, host=host, port=port, debug=os.getenv("FLASK_DEBUG") == "1",
                 use_reloader=False, allow_unsafe_werkzeug=True)
