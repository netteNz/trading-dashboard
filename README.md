# TradeView — Agent Handoff

Self-hosted trading dashboard. Unlimited indicators, custom indicator engine, live WebSocket streaming.

---

## STACK

- Frontend: React 18 + Vite + Lightweight Charts v4 — `frontend/`
- Backend: Flask + Flask-SocketIO (`async_mode="threading"`) — `backend/`
- Indicators: pandas-ta + custom modules — `backend/indicators/custom/`
- Data: yfinance (default, no keys) · Alpaca (real-time, requires keys)
- Streaming: Alpaca WebSocket → Flask-SocketIO → React useWebSocket hook

---

## SETUP

Run in order. Do not skip steps.

```bash
# 1. Backend
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env

# 2. Frontend
cd ../frontend
npm install
```

---

## ENVIRONMENT

File: `backend/.env`

| Variable            | Required | Default                             | Notes                             |
|---------------------|----------|-------------------------------------|-----------------------------------|
| `DATA_PROVIDER`     | yes      | `yfinance`                          | set `alpaca` for real-time        |
| `ALPACA_API_KEY`    | no       | —                                   | required if DATA_PROVIDER=alpaca  |
| `ALPACA_SECRET_KEY` | no       | —                                   | required if DATA_PROVIDER=alpaca  |
| `ALPACA_FEED`       | no       | `iex`                               | `iex` (free) or `sip`             |
| `ENABLE_STREAM`     | no       | `1`                                 | `0` disables live Alpaca streams  |
| `ALPACA_BASE_URL`   | no       | —                                   | unused, kept for future           |
| `FLASK_PORT`        | no       | `5000`                              |                                   |
| `RL_SIGNALS_DIR`    | no       | —                                   | override RL signals directory     |
| `METRICS_TOKEN`     | no       | —                                   | Bearer token for `/metrics`; without it, open only if `AUTH_DISABLED=1`, else `404` |
| `AUTH_DISABLED`     | dev      | `0`                                 | `1` skips OAuth/JWT locally only  |
| `JWT_SECRET`        | prod     | —                                   | HS256 signing secret (≥ 32 chars) |
| `GITHUB_CLIENT_ID`  | prod     | —                                   | GitHub OAuth app client ID        |
| `GITHUB_CLIENT_SECRET` | prod  | —                                   | GitHub OAuth app client secret    |
| `ALLOWED_USERS`     | prod     | —                                   | comma-separated GitHub logins     |
| `PUBLIC_URL`        | prod     | —                                   | public origin URL for OAuth       |

---

## ENTRYPOINTS

```bash
# Backend — http://localhost:5000
cd backend && source venv/bin/activate && python app.py

# Frontend — http://localhost:3000
cd frontend && npm run dev

# Both via Docker
cp backend/.env.example backend/.env
docker compose up --build

# Backend tests
cd backend && pip install -r requirements-dev.txt && python -m pytest tests -q

# Frontend unit tests (Node 22 built-in test runner, zero extra deps)
cd frontend && npm test
```

All `/api/*` routes (except `/api/health`) and the Socket.IO connection require sign-in: GitHub OAuth →
app-issued JWT cookies (`backend/auth.py`). For local work set `AUTH_DISABLED=1` in `backend/.env`
(the `.env.example` default); without either, `/api/*` answers 503.

**Deploying:**
- **Azure Container Apps (cloud standby):** see [docs/DEPLOY_AZURE.md](docs/DEPLOY_AZURE.md).
- **LAN / Raspberry Pi (ARM64, \$0/mo):** see below.

## LAN / Raspberry Pi (ARM64)

Requires **64-bit OS** (`uname -m` → `aarch64`, e.g. Debian 12 / Raspberry Pi OS 64-bit) so `numpy`/`pandas` install from prebuilt `manylinux_aarch64` wheels on Python 3.13.

```bash
# Keep secrets off Samba-exported paths
mkdir -p ~/.config/tradeview && chmod 700 ~/.config/tradeview
cp backend/.env ~/.config/tradeview/.env && chmod 600 ~/.config/tradeview/.env

# Start (pulls multi-arch amd64/arm64 image from GHCR, or add --build to compile locally)
TRADEVIEW_ENV_FILE=~/.config/tradeview/.env docker compose -f docker-compose.lan.yml up -d
```

Open `http://<pi-ip>:8000`. Same-origin Socket.IO works automatically without `PUBLIC_URL`.
`docker-compose.lan.yml` caps memory at `768m` and container logs at `10m × 3` to protect SD cards.

> **Security:** `AUTH_DISABLED=1` trusts every host that can reach port `8000` on your LAN. Never port-forward `8000` to the internet; isolate from untrusted/IoT VLANs or enable GitHub OAuth instead.

### Runtime Overview

```text
LAN Browser (http://<pi-ip>:8000)
   └─► Docker container: tradeview (ARM64, 768 MiB cap)
         ├─ gunicorn (gthread, 1 worker × 50 threads)
         │    ├─ serves built React UI from /app/static
         │    ├─ serves /api/* REST (yfinance + Alpaca REST, in-memory TTL bar cache)
         │    └─ serves Socket.IO (/socket.io, same-origin allowed)
         └─ background Alpaca WS threads (stocks: SPY, crypto: BTC-USD)
              └─ reads secrets from ~/.config/tradeview/.env (chmod 600, off Samba)
```

- **Stateless:** Bar cache lives in RAM (rebuilds on start). Logs rotate via Docker `json-file` (`10m × 3`).
- **Optional RL / Carry Book signals:** mount pre-exported JSON read-only (`volumes: ["./signals:/data/signals:ro"]`) and set `RL_SIGNALS_DIR=/data/signals`. `_rl_cache` auto-invalidates on `st_mtime`, so syncing updated JSON files needs no container restart.
- **Reboot behavior:** `restart: unless-stopped` auto-starts the container on boot **unless** you explicitly ran `stop` or `down`.
- **One-stream rule:** While running with `ENABLE_STREAM=1`, keep `ENABLE_STREAM=0` on any other dev/local instance using the same Alpaca keys (Alpaca allows one live stream per key).

### Control Cheat Sheet

Run from `<deploy-dir>` (or prefix with `ssh <pi-host> "cd <deploy-dir> && ..."`):

```bash
# Status & health
docker compose -f docker-compose.lan.yml ps

# Live resource usage
docker stats --no-stream tradeview

# Tail logs (Ctrl+C to exit)
docker logs -f --tail 50 tradeview

# Stop (stays stopped even after a reboot)
docker compose -f docker-compose.lan.yml stop

# Resume / start again
docker compose -f docker-compose.lan.yml start

# Restart (use `up -d` instead if you edited .env so Docker reloads env vars)
docker compose -f docker-compose.lan.yml restart
docker compose -f docker-compose.lan.yml up -d

# Rebuild after updating source
docker compose -f docker-compose.lan.yml up -d --build

# Pull & deploy latest multi-arch GHCR image (auto-built on push to main)
docker compose -f docker-compose.lan.yml pull && docker compose -f docker-compose.lan.yml up -d

# Tear down container & network (keeps source, compose file, and .env)
docker compose -f docker-compose.lan.yml down
```

*Tip: Omit `-f docker-compose.lan.yml` if your deployment file is named `docker-compose.yml`.*

### Observability (Prometheus & Grafana)

- **Native metrics (`GET /metrics`):** exposed by `backend/metrics.py` (`prometheus-client`, single Gunicorn worker). Uses bounded label sets only (never raw ticker symbols):
  - `tradeview_stream_*` (`state`, `status_code`, `live`, `ticks_total`, `last_tick_timestamp_seconds`, `reconnects_total`, `subscriptions`) and `tradeview_ws_clients`
  - `tradeview_cache_*` (`requests_total`, `entries` for `bars` and `quotes`)
  - `tradeview_upstream_fetch_*` (`duration_seconds`, `errors_total` for `yfinance`, `alpaca`, `alpaca_crypto`)
  - `tradeview_http_*` (`requests_total`, `request_duration_seconds` by Flask route rule and status)
  - Built-in Linux process metrics: `process_resident_memory_bytes`, `process_cpu_seconds_total`
- **Blackbox probe:** configure `blackbox_exporter` against `http://<pi-ip>:8000/api/health` expecting HTTP `200` and `"status": "ok"`.
- **Grafana dashboard:** ready-to-import 24-panel dashboard at [docs/grafana/tradeview-pi.json](docs/grafana/tradeview-pi.json) (`schemaVersion: 39`, `uid: "tradeview-pi"`, Prometheus datasource UID `"prometheus"`). Covers HTTP probe health/latency, stream states, RSS vs `768 MiB` cap, WS clients, tick rate, API p95 latency, cache hit ratios, upstream fetch p95/errors, and Pi CPU/RAM/temp/disk.

---

## API

| Method | Route                    | Params                                                                  | Returns                        |
|--------|--------------------------|---------------------------------------------------------------------------|--------------------------------|
| GET    | `/api/health`            | — (public)                                                              | `{ status, provider, stream: { stocks, crypto } }` |
| GET    | `/api/markets`           | —                                                                       | `{ stocks, crypto }` market metadata & watchlists |
| GET    | `/api/chart/:symbol`     | `tf` (default `1Day`), `limit` (default `500`, max `5000`), `horizon` (default `10`, `1..100`), `cost_bps` (default `10.0`, `0..100`), `preset`, `indicators` | `{ candles[], indicators[], stats{}, warnings[] }` |
| GET    | `/api/presets`           | —                                                                       | `{ name, label, desc, kind, tf, markets[], indicators[] }[]` |
| GET    | `/api/presets/:name`     | —                                                                       | indicator list, or 404         |
| GET    | `/api/indicators`        | —                                                                       | `{ standard[], custom[], params{} }` |
| GET    | `/api/quotes`            | `symbols` (comma-separated, max 25) or `market`                         | `{ quotes: { SYM: { price, prevClose, changePct } } }` (60s TTL cache) |
| GET    | `/api/search?q=`         | `q`                                                                     | `{ symbol, name, exchange }[]` |
| GET    | `/api/signals/:symbol`   | —                                                                       | RL ensemble / v2 Carry Book signals JSON, or 404 |
| GET    | `/api/rankings`          | `exp` (optional, regex-validated)                                       | Cross-sectional v2 Carry Book rankings JSON, or 404 |
| GET    | `/metrics`               | — (Bearer `METRICS_TOKEN`, open if `AUTH_DISABLED=1`, else JSON `404`)  | Prometheus text exposition     |

`tf` values: `1Min` `5Min` `15Min` `30Min` `1Hour` `1Day` `1Week`

`preset` values (20 total): core `trend` `momentum` `scalp` `full`; combos `ttp` `tsf` `ksqz` `bbrsi` `osc` `tmt` `wvs`
`vrb` `mburst` `vcs` `regime` `rdiv` `divs`; crypto-only `bmsb` `cpb` `uvb` (`markets` tag filters by market). Combo presets include a `sig` entry that draws BUY/SELL confluence markers
(rules in `backend/indicators/custom/combo_signals.py`; the toolbar's SIGNALS toggle hides them).

### Shortcuts & UI Controls

- **Keyboard:** `/` or `Ctrl+K` focus symbol search (`↑`/`↓`/`Enter`/`Esc` navigate results) · `1`–`7` switch timeframe (`1m`…`1W`) · `L` toggle Log/Linear price scale · `H` toggle horizontal S/R draw mode (`Shift+Click` anytime, `Esc` cancel) · `S` toggle BUY/SELL signal markers.
- **Chart controls:** `Candles / Hollow / Heikin-Ashi / Line` chart types, persistent horizontal S/R price lines, `Lin / Log / %` price scale modes, `Reset` zoom, BB/VWAP/KC canvas channel fills with grouped legends, synced sub-pane crosshairs, zero-rebuild marker updates, resizable/hideable sub-panes, zero-re-render crosshair legend (OHLCV + overlays + readable `valueMap` labels for Regime/TMA/Squeeze), and non-blocking `Updating…` pill on cached refetches.
- **Sidebar & Scorecard:** editable per-market watchlist (`+`, hover `✕`, `↺` reset), inline indicator add/edit hydrated from `/api/indicators` (with `bbp` BB %B on pane 14, `bbw` BB Bandwidth on pane 15, and combo/squeeze param pass-through when editing bands), top-right Scorecard with `MFE`/`MAE` (in ATR), cost-adjusted `Expectancy` & `PF`, `5 / 10 / 20` bar horizon selector, and `bps: 0 / 10 / 25` toggle.
- **Persistence (`localStorage`):** `symbol`, `timeframe`, per-market `indicators`, per-market `watchlist`, `priceScale`, `chartType`, `levels.<symbol>`, `scorecardHorizon`, `scorecardCostBps`, `showSignals`, `paneLayout`, and Scorecard collapse state.

### Socket.IO events

| Direction | Event         | Payload         | Notes                                  |
|-----------|---------------|-----------------|-----------------------------------------|
| client→server | `subscribe`   | `{ symbol }`    | joins the symbol's room, starts the feed |
| client→server | `unsubscribe` | `{ symbol }`    | leaves the room                         |
| server→client | `tick`        | OHLCV bar dict  | emitted to the symbol's room            |
| server→client | `stream_status` | `{ market, status }` | sent on subscribe and on status change |
| server→client | `auth_expired` | `{}`           | emitted when JWT expires mid-session    |

`indicators` param: JSON array — `[{"fn":"ema","kwargs":{"length":20}}]`

Candle object shape: `{ time: unix_seconds, open, high, low, close, volume, ...indicator_keys }`

Indicator meta shape: `{ key, type: "line"|"histogram"|"scatter"|"squeezeDots", pane: int, color: hex, label, lineStyle?, lineWidth?, lastValueVisible?, fillTo?, fillColor?, group?, groupLabel?, shortLabel?, levels?, colorMap?, colorMode?, valueMap? }`

---

## EXTEND — Adding a Custom Indicator

Follow this exact pattern. Three touch points.

**1. Create** `backend/indicators/custom/<name>.py`

```python
import pandas as pd

def <name>(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    result = pd.DataFrame(index=df.index)
    result["<COL_KEY>"] = # your logic using df["close"], df["high"], df["low"], df["volume"]
    return result
```

**2. Register** in `backend/indicators/engine.py` — add a method to `IndicatorEngine`:

```python
from indicators.custom.<name> import <name>

def add_<name>(self, period: int = 14) -> "IndicatorEngine":
    sfx = self._suffix("<COL_KEY>")
    result = <name>(self.df, period=period)
    self._concat(result, sfx)
    self._indicator_meta.append({
        "key":   "<COL_KEY>" + sfx,
        "type":  "line",          # or "histogram" | "scatter"
        "pane":  1,               # 0 = main chart overlay, 1+ = sub-pane
        "color": "#hex",
        "label": "Display Name",
    })
    return self
```

**3. Wire** in `INDICATORS` in `backend/app.py`:

```python
"<shortname>": ("add_<name>", {"<kwarg>": (int, 1, 500)}),
```

Then expose in `frontend/src/components/IndicatorPanel.jsx` by adding `{ fn: "<shortname>", label: "Display Name" }` to `BASE_INDICATORS`, placing `"<shortname>"` in `GROUPS`, and optionally adding defaults/labels in `PARAM_META` / `FN_DEFAULTS` (param `min`/`max`/`type` hydrate automatically from `/api/indicators`).

---

## DATA FLOW

```
GET /api/chart/:symbol
  → DataSource.get_bars(limit + WARMUP_BARS)  # yfinance or Alpaca REST (single-flight TTL bar cache)
  → IndicatorEngine(df)                       # loads OHLCV
      .add_*()                                # mutates self.df + appends to _indicator_meta
  → engine.signal_stats(horizon, last=limit)  # combo scorecard before trimming
  → engine.tail(limit).serialize()            # { candles[], indicators[], stats{}, warnings[] } (stdlib gzip >= 1 KB)
  → useChartData()                            # React fetch hook (non-blocking refetch pill)
  → TradingChart.jsx                          # pane 0 = main chart, pane 1+ = sub-charts

GET /api/signals/:symbol · GET /api/rankings
  → bounded TTL + mtime cache (_rl_cache)     # 5-min hit TTL, 60-s miss TTL, max 64 entries

Live tick:
  Alpaca WS → ws/stream.py → socketio.emit("tick") → useWebSocket() → TradingChart update
```