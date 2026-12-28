# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Stack

- **Backend**: Flask + Flask-SocketIO (`async_mode="threading"`, `backend/app.py`) — Python 3.12+ (pandas-ta 0.4.x requires it; CI and the image use 3.13)
- **Frontend**: React 18 + Vite + Lightweight Charts v4 + Tailwind CSS (`frontend/`)
- **Indicators**: pandas-ta (standard) + custom modules (`backend/indicators/custom/`)
- **Data**: yfinance (default, no keys) or Alpaca REST (requires env vars)
- **Live streaming**: Alpaca WebSocket → `ws/stream.py` → SocketIO `tick` event → `useWebSocket` hook

## Commands

```bash
# Backend (activate venv first)
cd backend && source venv/bin/activate
python app.py                        # http://localhost:5000

# Frontend
cd frontend && npm run dev           # http://localhost:3000
npm run build
npm run preview

# Both via Docker
cp backend/.env.example backend/.env
docker compose up --build

# Backend tests (synthetic data, no network)
cd backend && pip install -r requirements-dev.txt && python -m pytest tests -q

# Frontend unit tests (Node 22 built-in test runner, zero extra deps)
cd frontend && npm test

# Production-style single container (UI + API on :8000)
docker build -t tradeview:local . && docker run --rm -p 8000:8000 --env-file backend/.env tradeview:local
```

Deployment: Azure Container Apps (`docs/DEPLOY_AZURE.md`) and LAN / Raspberry Pi ARM64 (`README.md`).

### Auth

`backend/auth.py`: GitHub OAuth (with PKCE) → app-issued HS256 JWTs in httpOnly cookies
(`tv_access` 15 min, `tv_refresh` 7 days, `tv_csrf` double-submit). `gate()` protects every `/api/*`
except `/api/health`; Socket.IO `connect`/`subscribe` check `socket_user()`. Fails closed (503) when
not configured unless `AUTH_DISABLED=1`. Frontend: `src/lib/api.js` (`apiFetch`, silent refresh) and
`src/auth/` (`AuthProvider`, `LoginScreen`) — use `apiFetch`, never raw `fetch`, for `/api` calls.

### Metrics & Observability

`backend/metrics.py` (`prometheus-client`, single Gunicorn worker `-w 1 --threads 50`) exposes `GET /metrics`
with strictly bounded label sets (never raw ticker symbols): stream state/ticks/reconnects/subscriptions,
`tradeview_ws_clients`, `bars`/`quotes` cache hits/misses/entries, upstream fetch duration/errors
(`yfinance`, `alpaca`, `alpaca_crypto`), API request count/duration by Flask route rule, plus Linux process
RSS/CPU. `init_metrics(app)` is registered **before** `init_auth(app)` so `401`/`503` responses are timed.
`/metrics` gating: if `METRICS_TOKEN` is set, requires `Authorization: Bearer <token>`; otherwise allowed
only when `AUTH_DISABLED=1`, returning JSON `404` (bypassing SPA fallback) when OAuth auth is active.
Grafana dashboard: `docs/grafana/tradeview-pi.json` (24 panels, datasource UID `"prometheus"`).

## Environment

`backend/.env` (copy from `.env.example`):

| Variable            | Required | Notes                                        |
|---------------------|----------|----------------------------------------------|
| `DATA_PROVIDER`     | yes      | `yfinance` (default) or `alpaca`             |
| `ALPACA_API_KEY`    | no       | Required for real-time stream + Alpaca REST  |
| `ALPACA_SECRET_KEY` | no       | Required for real-time stream + Alpaca REST  |
| `ALPACA_BASE_URL`   | no       | Unused (kept for future)                     |
| `ALPACA_FEED`       | no       | `iex` (default, free plan) or `sip`          |
| `ENABLE_STREAM`     | no       | `1` (default) or `0` to disable live streams |
| `FLASK_PORT`        | no       | Default: `5000`                              |
| `FLASK_HOST`        | no       | Default: `127.0.0.1`                         |
| `FLASK_DEBUG`       | no       | `0` (default) or `1`                         |
| `CORS_ORIGINS`      | no       | Comma-separated extra allowed origins        |
| `TRUST_PROXY`       | no       | `1` behind reverse proxy (ProxyFix)          |
| `STATIC_DIR`        | no       | Built React app path (`frontend/dist`)       |
| `COOKIE_SECURE`     | no       | `1` (prod HTTPS) or `0` (local HTTP)         |
| `TOKEN_VERSION`     | no       | Increment to revoke all active JWT sessions  |
| `RL_SIGNALS_DIR`    | no       | Override path to RL signals JSON directory   |
| `METRICS_TOKEN`     | no       | Bearer token for `/metrics` (fails closed without `AUTH_DISABLED=1`) |
| `AUTH_DISABLED`     | dev      | `1` = skip auth (local only)                 |
| `JWT_SECRET`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `ALLOWED_USERS`, `PUBLIC_URL` | prod | Auth gate config — see `.env.example` |

Live WebSocket streams only start if `ALPACA_API_KEY` is set and non-placeholder, and Alpaca accepts the
keys (checked once at startup). Two channels run in `ws/stream.py`: `stocks` (StockDataStream, pinned SPY) and
`crypto` (CryptoDataStream, 24/7, pinned BTC-USD); `subscribe(symbol)` routes by `markets.market_of`. Status is
per market: `stream` in `/api/health` is `{stocks, crypto}`, and the `stream_status` event is
`{market, status}` (broadcast on change, and one per market sent to each client on `subscribe`).
`useWebSocket(symbol, market)` returns the current market's as `streamStatus`; `StreamBadge` shows LIVE only for
`live`; MARKET CLOSED for stocks `starting` outside 09:30–16:00 ET on weekdays or on full-day NYSE holidays
(algorithmic calendar in `frontend/src/lib/marketHours.js`, covering all 10 NYSE holidays including Meeus
Good Friday and Rule 7.2; stream stays `starting` until the first bar) — never for crypto; CONNECTING for
`starting`/`reconnecting` otherwise; DELAYED otherwise.

### Markets (stocks / crypto)

`backend/markets.py` holds `MARKETS` (label, default symbol, watchlist), served by `GET /api/markets`; the
frontend's watchlist, search popular list and footer all come from it. Crypto symbols are `BTC-USD` (Yahoo form)
everywhere in the app; Alpaca's `BTC/USD` exists only inside `data/source.py` (`to_/from_alpaca_crypto`).
Crypto bars always come from Alpaca's keyless crypto REST whatever `DATA_PROVIDER` says (Yahoo intraday crypto
has zero volume on ~⅓ of bars), falling back to Yahoo on error. Alpaca crypto volume is single-venue (coins, thin),
so volume-spike combos are stocks-only. The frontend derives `market` from the symbol (`lib/markets.js`
`marketOf`); the header `MarketToggle` jumps to the other market's default symbol, and the last symbol is
persisted (`tv.symbol`). VWAP anchors: `session` (US, NY midnight), `utc` (crypto intraday default), `rolling`
(daily/weekly).

## Architecture

### Request / Data Flow

```
GET /api/chart/:symbol?tf=&limit=&indicators=[]
  → DataSource.get_bars(limit + WARMUP_BARS)  # yfinance or Alpaca REST → OHLCV DataFrame (cached)
  → _build_engine(df, list)        # dispatches fn string → IndicatorEngine.add_*()
  → engine.signal_stats()          # combo scorecard, before trimming
  → engine.tail(limit).serialize() # { candles[], indicators[] } + stats, warnings
  → useChartData() hook            # React fetch with AbortController
  → TradingChart.jsx               # pane 0 = main overlay, pane 1+ = sub-charts

Live tick:
  Alpaca WS → ws/stream.py → socketio.emit("tick", room=symbol) → useWebSocket() → chart update
```

Vite proxies `/api` and `/socket.io` to `localhost:5000` in dev — no CORS wrangling needed locally.

- **Bar, quote & RL caches + compression**:
  - `DataSource.get_bars` keeps fetched frames in memory per `(symbol, tf, limit)` (60 s intraday, 5 min 1Day,
    15 min 1Week; `CACHE_*` in `data/source.py`) with single-flight `_inflight` event coalescing so concurrent
    misses share one upstream fetch and callers receive independent copies.
  - `DataSource.get_quotes` backs `GET /api/quotes` (60 s TTL cache, polled by `useQuotes` hook for watchlist
    and footer ticker tape). Errors aren't cached.
  - Stdlib `gzip` middleware (`@app.after_request` in `app.py`) compresses `200` JSON/text/JS/CSS responses
    `>= 1024` bytes when `Accept-Encoding: gzip` is present, skipping `/auth/*` and `direct_passthrough` and
    setting `Vary: Accept-Encoding`.
  - Bounded thread-safe `_rl_cache` in `app.py` caches `/api/signals/<symbol>` disk reads (5-min hit TTL with
    `os.stat().st_mtime` invalidation, 60-s miss TTL, max 64 entries).
- **Warm-up**: `get_chart` fetches `WARMUP_BARS` (250) extra bars, computes everything, then `engine.tail(limit)`
  — long indicators (SMA 200, EMA 55, regime) are valid from the first visible bar.
- **Scorecard**: `payload["stats"]` = `{COMBO: {horizon, cost_bps, base_up, buy, sell}}` from
  `indicators/custom/signal_stats.py` (`HORIZON_BARS` = 10 default, `?horizon=1..100`; `DEFAULT_COST_BPS` = 10.0 default, `?cost_bps=0..100` round-trip): per side `n`, `open`, `hit`, `median_move_pct`,
  `median_mae_atr`, `median_mfe_atr`, `expectancy_pct`, `profit_factor` (net of `cost_bps`; `None` when gross loss is 0), scored on the displayed window (`TMA` is registered in `_signal_cols` too). It is the **only** module that reads future bars, and only
  to score existing markers. `SignalScorecard.jsx` sits `top-right` (`right-[88px]`) to clear the top-left legend, exposes `bars: 5 / 10 / 20` and `bps: 0 / 10 / 25` toggles, hides with SIGNALS off, and persists collapse in `tv.scorecard`.
- `useChartData(…, enabled)` waits for `/api/presets` so the first load fetches once.

### IndicatorEngine Pattern

`IndicatorEngine` (`backend/indicators/engine.py`) is a chainable builder that mutates `self.df` (a copy of the OHLCV DataFrame) and appends to `self._indicator_meta`. `serialize()` converts the df to the candle JSON contract.

Indicator meta shape drives frontend rendering:
```python
{
    "key":       "COL_NAME",          # must match a column in self.df
    "type":      "line"|"histogram"|"scatter"|"squeezeDots",
    "pane":      0,                   # 0 = main chart overlay; 1+ = numbered sub-pane
    "color":     "#hex",
    "label":     "Display Name",
    "lineStyle": "dashed"|"dotted",   # optional
    "lineWidth": 1,                   # optional, default 1.5 on pane 0
    "lastValueVisible": False,        # optional, default True on pane 0
    "fillTo":    "LOWER_KEY",         # optional, pane 0: shade polygon to target series
    "fillColor": "rgba(...)",         # optional, CSS fill colour paired with fillTo
    "group":     "BB",                # optional, cluster series in crosshair legend
    "groupLabel": "BB(20,2)",         # optional, group header + primary right-axis tag
    "shortLabel": "U",                # optional, compact member label inside group
    "levels":    [{"value": 70, "color": "#hex"}],  # optional reference lines
    "colorMap":  {"1": "#hex", "-1": "#hex"},       # optional, histogram: colour per bar value
    "colorMode": "momentum4"|"sign"|"candle",       # optional, dynamic histogram colours
    "valueMap":  {"1": "TREND UP", "0": "RANGE"},   # optional, human-readable legend labels
}
```

Sub-panes are rendered as separate `lightweight-charts` chart instances stacked below the main chart in `TradingChart.jsx`.
They are resizable (drag a pane's top edge; it trades height with the visible pane above) and hideable (eye icon →
20px labelled strip). The layout is stored as weights + hidden flags per pane number in localStorage
(`tv.paneLayout`) and applied by `applyLayout()` without rebuilding charts, so zoom survives. Pane numbers are fixed
per indicator type (RSI 1, MACD 2, ATR 3, Stoch 4, Vol 5, Mom 6, SQZ 7, TMA 8, ADX 9, OBV 10, CMF 11, Regime 12,
Vol Delta 13, BB %B 14, BB Bandwidth 15; MFI shares RSI's pane), so a new indicator that needs its own pane takes the next free number.

### Adding a Custom Indicator (3 touch points)

**1. Create** `backend/indicators/custom/<name>.py` — return a DataFrame with named columns.

**2. Register** in `IndicatorEngine` (`backend/indicators/engine.py`):
```python
from indicators.custom.<name> import <name>

def add_<name>(self, ...) -> "IndicatorEngine":
    sfx = self._suffix("<FIRST_COL>")      # "" first time, "_2" if added again
    result = <name>(self.df, ...)
    self._concat(result, sfx)              # renames columns with sfx, then concats
    self._indicator_meta.append({"key": "<FIRST_COL>" + sfx, ...})
    return self
```

**3. Register** in the `INDICATORS` registry in `backend/app.py` (fn → engine method + kwarg schema; unknown fns/kwargs are rejected with a warning):
```python
"<shortname>": ("add_<name>", {"<kwarg>": (int, 1, 500)}),
```

Optionally expose in `frontend/src/components/IndicatorPanel.jsx` by adding `{ fn: "<shortname>", label: "Display Name" }` to `BASE_INDICATORS`, placing it in `GROUPS`, and optionally adding defaults in `PARAM_META` / `FN_DEFAULTS` (param schemas hydrate automatically from `/api/indicators`).

### RL Signal Integration

`/api/signals/<symbol>` and `/api/rankings` read pre-exported JSON from RL signal directories via shared
`_signal_candidate_dirs()` and `_read_cached_signal_json()` helpers in `backend/app.py`:
1. If `RL_SIGNALS_DIR` is set, lookup is **strictly scoped** to `[RL_SIGNALS_DIR]` (no sibling fallback, preventing
   test/container leakage).
2. Otherwise falls back to `../../agentic-dev/reinforcement-learning-stocks/data/dashboard_signals`, then
   `../../agentic-development/reinforcement-learning-stocks/data/dashboard_signals` (typical Windows checkout).

- `GET /api/rankings` (optional regex-validated `?exp=`) resolves in priority order:
  `rankings_latest.json` → `rankings_hyperliquid_carry_live.json` → `rankings_crypto_carry_v3.json` → `rankings_crypto_carry_v2.json`.
- `useRankings()` (`frontend/src/hooks/useRankings.js`) feeds `RLAgentMetrics.jsx` (accessible `<aside>` Carry Book
  panel visible on both stocks and crypto, amber `RESEARCH ONLY` badge, clickable cross-market legs for BTC Hedge /
  Longs / Shorts, `Show 1D Markers` toggle, legacy v1 fallback).
- `useRLSignals(symbol)` (`frontend/src/hooks/useRLSignals.js`) fetches `/api/signals/<symbol>` once per symbol in
  `App.jsx`; `rlTradeMarkers` (`frontend/src/lib/bars.js`) renders 3-state `Long` / `Short` / `Hedge` / `Exit` markers
  (v1-compatible) only while `ExitControls.jsx` toggle is on.
- `backend/tests/conftest.py` sets `os.environ.setdefault("ENABLE_STREAM", "0")` so test imports never open a live
  Alpaca stream.

### Presets

Defined as `INDICATOR_PRESETS` dict in `backend/app.py`, with display info (label, desc, `kind` core|combo, tf,
`markets` — which market toggle lists it) in `PRESET_INFO`; `App.jsx` filters presets to the active market. `GET /api/presets` serves both; the frontend fetches it once in `App.jsx` and renders the
toolbar (core buttons + combos select) and the IndicatorPanel combo cards from it — no preset lists in the
frontend. The highlighted preset is derived (exact match of the active list), not stored. Preset name is passed
as `?preset=` query param. Custom `indicators` JSON array param takes precedence over preset.

Current presets (20): core `trend`, `momentum`, `scalp`, `full`; combos `ttp`, `tsf`, `ksqz`, `bbrsi`, `osc`, `tmt`,
`wvs`, `vrb`, `mburst`, `vcs`, `regime`, `rdiv` (confirmed RSI divergence: marked on the bar that confirms the
pivot, 3 bars after the swing, so it never repaints), `divs` (2-of-3 confirmed divergence across RSI, MACD
histogram, and OBV); crypto-only combos `bmsb`, `cpb`, `uvb`.

Combo presets end with `{"fn": "sig", "kwargs": {"combo": "<key>"}}`: BUY/SELL confluence markers from
`backend/indicators/custom/combo_signals.py` (`SIGNAL_RULES`; markers on the bar a rule turns true, no
look-ahead — enforced by tests on daily `rolling` and hourly `utc` bars for every rule; `_build_engine` forwards first-seen edited overlay/oscillator kwargs into `sig` and `sqz` so markers match edited bands). The toolbar SIGNALS toggle hides all scatter markers client side.

### Frontend State (App.jsx)

Top-level state lives in `App.jsx`: `symbol` (`market` derived from it), `markets` (from `/api/markets`), `customWatchlists`, `timeframe`, `priceScaleMode`, `chartType`, `priceLevels`, `drawLevelMode`, `horizon`, `costBps`, `presets` (from `/api/presets`), `indicatorSchemas` (from `/api/indicators`), `indicators` (active indicator list), `rlEnabled`, `showSignals`, sidebar/panel collapse flags, and `useQuotes(watchlist)`. Persisted `localStorage` keys: `tv.symbol`, `tv.timeframe`, `tv.indicators.<market>`, `tv.watchlist.<market>`, `tv.priceScale`, `tv.chartType`, `tv.levels.<symbol>`, `tv.scorecardHorizon`, `tv.scorecardCostBps`, `tv.showSignals`, `tv.paneLayout`, `tv.scorecard`. Global hotkeys: `/` or `Ctrl+K` (search focus + `↑`/`↓`/`Enter`/`Esc`), `1`–`7` (timeframes), `L` (Log/Lin scale), `H` (horizontal S/R level draw mode), `S` (signals). `activePreset` and `rlSignals` are derived with `useMemo`. In `TradingChart.jsx`, `buildChart` depends only on
`[data, viewKey]`: scatter + RL markers update in a dedicated zero-rebuild `useEffect`, sub-pane crosshairs sync
via `setCrosshairPosition`/`clearCrosshairPosition` (re-entrancy guarded), and `BandFillPrimitive`
(`src/lib/bandFillPrimitive.js`) shades BB/VWAP/KC fills behind candles (`zOrder: "bottom"`). `useChartData`
re-fetches whenever symbol, timeframe, indicators, horizon, or costBps change (stable via `JSON.stringify`),
guards stale aborts, and renders a non-blocking `Updating…` pill on cached refetches; `onNewBar` triggers a
silent indicator refresh on live bar rollover. `ErrorBoundary` wraps `<AuthProvider><App /></AuthProvider>` in
`src/main.jsx`.

### Tailwind Theme

Dark blue GitHub-inspired theme. Custom color tokens used throughout: `bg-surface-0/1/2/3/4`, `text-muted` (`#8b949e`, `~6.3:1` contrast on `#0d1117` for secondary labels/icons), `text-accent-cyan`, `text-accent-green`, `text-accent-red`, `text-accent-yellow`. Defined in `frontend/tailwind.config.js`.
