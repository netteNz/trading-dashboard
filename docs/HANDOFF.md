# Handoff: Phase D (correct and merge FINDINGS.md)

Phases A (backend correctness), B (chart fixes), C (frontend consistency), the auth gate, the
container/Azure packaging and the TA combo work are done. Azure resources are **not** created yet;
see `docs/DEPLOY_AZURE.md`. Next is Phase D: correct `FINDINGS.md` against the current code (many of
its items were fixed in A–C) and merge it.

## Setting up on a new machine (macOS)

```bash
git pull
# needs Python 3.12+ (pandas-ta 0.4.x); check python3 --version, else e.g. brew install python@3.13
cd backend && python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env          # .env is gitignored; set AUTH_DISABLED=1 for local dev
python -m pytest tests -q     # all tests pass
python app.py                 # :5000

cd ../frontend && npm ci && npm run dev   # :3000
```

- RL signals resolve from `../../agentic-dev/reinforcement-learning-stocks/data/dashboard_signals`
  on macOS (candidate 1 in `backend/app.py` `get_rl_signals`). Otherwise set `RL_SIGNALS_DIR`.
- The live stream needs real Alpaca keys and market hours. Without them, `/api/health` reports
  `stream: disabled` and the badge shows DELAYED; that is expected. With valid keys outside market
  hours it shows MARKET CLOSED (status stays `starting` until the first bar).

## What Phase C + combos changed

- **Presets** come from `GET /api/presets` (`INDICATOR_PRESETS` + `PRESET_INFO` in `backend/app.py`).
  Toolbar: core buttons + combos select. The highlight is derived from the active list.
- **RL signals**: one fetch per symbol (`useRLSignals`); `ExitControls` and `RLAgentMetrics` are prop-driven.
- **Stream badge**: `stream_status` is sent on `subscribe`; `StreamBadge` shows LIVE only for `live`.
- **New indicators**: `adx`, `kc`, `mfi`, `obv`, `cmf`, `mrd` (market regime, per-bar colours via `colorMap`).
- **Combos**: `ttp tsf ksqz bbrsi osc tmt wvs vrb mburst vcs regime rdiv`, plus crypto-only `bmsb cpb uvb`.
  All but `regime` include a `sig` entry with BUY/SELL markers (`backend/indicators/custom/combo_signals.py`),
  hidden by the SIGNALS toggle (`rdiv` marks confirmed pivots 3 bars after the swing so it does not repaint).
- Deliberately skipped: Opening Range Break (session state), Adaptive RSI.
- **Sub-panes**: resizable (drag the top edge) and hideable (eye icon); layout persists in localStorage.
- **Badge**: MARKET CLOSED outside regular hours instead of a misleading CONNECTING.

## Session log — 2026-10-07 (branch `phase-c-combos`, merged into `main` and pushed)

| Commit | What |
|---|---|
| `ab451ef` | Backend: ADX/KC/MFI/OBV/CMF/Market Regime, `combo_signals.py` (10 rules), 8 combo presets, `PRESET_INFO`, `/api/presets` objects, `stream_status` on subscribe, 9 new tests |
| `75d151e` | Frontend Phase C: presets from the backend, derived highlight, `useRLSignals`, `StreamBadge`, SIGNALS toggle, regime colours |
| `71bf65f` | Docs: CLAUDE.md, README, ARCHITECTURE, combo-builder skill, this handoff |
| `e71008a` | Resizable/hideable sub-panes; MARKET CLOSED badge |

Verified: backend tests pass, `npm run build` clean, every preset builds without warnings on real
yfinance data (QQQ 1D and 5Min), and the browser checks from the Phase C list (all presets listed,
highlight clears on edit, one `/api/signals` per symbol change, no LIVE without bars, toggle keeps zoom,
pane layout survives a symbol change).

Correction found this session: the old handoff said `stream_status` arrives on connect. It didn't (only on
change); it is now sent on `subscribe`.

Later the same session, on `main`:
- `1fc3e80` CI actions moved to their Node 24 majors (checkout v7, setup-python v7, setup-buildx v4,
  login v4, build-push v7). Run green, Node 20 warning gone.
- Yahoo fetch sized to the bar limit (`yf_lookback()` in `backend/data/source.py`, test added).
- `a0411d8` (`crypto-markets-scorecard`): stocks/crypto markets, in-memory bar cache, indicator warm-up, signal scorecard, `rdiv` + crypto combos `bmsb cpb uvb`.
- Cleanup: Socket.IO same-origin callable (A1), warnings strip (A2), `IndicatorPanel` min-2 params (A3), `surface-5` → `surface-4` (A4), `backend/Dockerfile` Python 3.13 (A5), Alpaca lookback widening (A6), unknown preset warning (A7), `get_rl_signals` validation & path-leak fix (A8), docs/skill sync, `FINDINGS.md` folded into `WIRING_TODO.md`.

## Findings for next session (from running the production container locally)

Local container: Docker Desktop's CLI is at `C:\Program Files\Docker\Docker\resources\bin` (now on the
user PATH). `docker build -t tradeview:local . && docker run -d --name tradeview-local -p 8000:8000
--env-file backend/.env -e AUTH_DISABLED=1 tradeview:local` → http://localhost:8000.

1. **Fixed: Socket.IO rejects the container's own origin.** `_allow_socket_origin(origin, environ)` in
   `backend/app.py` now accepts no-origin requests, `ALLOWED_ORIGINS`, and the request's own `scheme://host`.
   Covered by `test_socket_same_origin_allowed_and_cross_origin_rejected` in `backend/tests/test_app.py`.
2. **Ticker switch latency.** Measured: server ~0.3–0.6 s for a ticker not fetched recently (almost all
   Yahoo), ~70 ms when Yahoo answers from its side quickly; browser render is negligible (no long tasks).
   - Occasional multi-second spikes (5 s, one 15 s) are Yahoo; nothing in our code.
   - First request after a container start takes ~5 s (worker's first yfinance call warms up).
   - Fixed: daily charts downloaded 5 years to keep 500 bars; now `yf_lookback()` sizes the window
     (1Min fetch 0.55 s → 0.13 s; every timeframe still returns 500 bars; 5000 daily bars still works).
   - Done (2026-10-08): in-memory bar cache in `DataSource.get_bars` (60 s intraday, 5 min daily). Indicator
     and preset toggles on SPY 1D went from ~0.8–2 s to ~15 ms.
   - Rapid switching cancels requests in the browser, but the server still finishes each one, competing
     in the single gunicorn worker (`-w 1`, gthread).
3. **Pitfall: only one Alpaca stream per key.** Importing `app` in a second process with `ENABLE_STREAM=1`
   (e.g. `docker exec … python -c "import app"`) starts another stream and Alpaca answers
   `connection limit exceeded`. For ad-hoc scripts in the container set `ENABLE_STREAM=0`. Same rule for
   staging slots / a local `python app.py` while the container runs.
4. **CI notice:** `ubuntu-latest` moves to Ubuntu 26 from 2026-10-19. Should be harmless (Python pinned by
   setup-python, build in Docker); pin `ubuntu-24.04` if it causes trouble.

## Session log — 2026-12-26 (branch `crypto-markets-scorecard`, pushed)

- `395cb1b`: multi-arch `linux/amd64,linux/arm64` GHCR CI workflow, `docker-compose.lan.yml`, and LAN Raspberry Pi (ARM64) deployment docs in `README.md`.
- `2f9b759`: High-severity indicator fixes (`vwap_band.py` causal translation-shifted volume-weighted variance, zero-band guards in `_vrb`/`_uvb`, `momentum.py` zero-loss handling).
- `2197517`: LAN runtime overview & `docker compose` cheat sheet in `README.md`.
- `0c9f529`: `signal_stats.py` MAE clamp (`>= 0`), `squeeze_momentum` Keltner alignment + `ta.linreg`, `GET /api/quotes` (60s TTL cache) + live watchlist/footer ticker tape, zero-re-render DOM crosshair legend.
- `6a83a7e`: Grafana dashboard `docs/grafana/tradeview-pi.json` (initial 12 panels for Blackbox HTTP probe + host `node_exporter` metrics).
- `83f6e69`: native Prometheus `/metrics` (`backend/metrics.py`, `prometheus-client==0.21.1`) with fail-closed `METRICS_TOKEN`/`AUTH_DISABLED` gating, hooks in `ws/stream.py`, `data/source.py`, and `app.py`, and Grafana dashboard expanded to 24 panels.
- `6864e2d`: UX polish (`A1–A8`: Scorecard repositioned top-right, live 1s clock + close/`%` fallback, `localStorage` persistence for `timeframe`/per-market `indicators`/per-market `watchlist`/`priceScale`/`horizon`, inline param add/edit hydrated from `/api/indicators`, `Lin/Log/%` scale + `Reset` zoom, global hotkeys + search arrow nav, muted RL `N/A` pill), indicator upgrades (`B1–B5`: zero-line `squeezeDots`, `momentum4`/`sign`/`candle` dynamic histograms, `TMA_ALIGN` warm-up mask + Scorecard registration, `valueMap` labels, Stoch `80/20` & RSI `50` levels, `_divergence` flat-tie fix, symmetric `_vcs` ATR filter, Scorecard `MFE` + `5/10/20` horizon), and new catalog additions `divs` (2-of-3 confirmed RSI/MACD/OBV divergence) + `vdelta` (Volume Delta Proxy, `pane: 13`).

## Session log — 2026-12-27 (Phases 0–4, PR #2 merged into `main` at `3ca4945`)

| Commit | Phase | What |
|---|---|---|
| `fcc9571`, `e7cd326` | Phase 0 | BB visual polish (`BandFillPrimitive`, grouped legends, `ErrorBoundary`) + indicator audit (`helpers.py`, `lower_std`/`upper_std` + `ddof=0`, canonical MFI, ADX `tvmode=True`, short-frame `None` safety, flat-bar ATR guard, `macd`/`triple_ma` validation, rolling VWAP & `volume_delta` hygiene) |
| `5ba8393` | Phase 1 | VWAP/KC band fills, abort-race fix + `Updating…` refetch pill, zero-rebuild markers, synced sub-pane crosshairs, scorecard legend clearance, live bar-rollover refetch |
| `ff835ba` | Phase 2 | Single-flight bar cache (`_inflight` coalescing), stdlib `gzip` compression middleware, bounded RL TTL+`mtime` cache (`_rl_cache`), algorithmic NYSE holiday calendar (`marketHours.js`) |
| `d0a65b3` | Phase 3 | `bbp` (BB %B, pane 14) & `bbw` (BB Bandwidth, pane 15), cost-adjusted `expectancy_pct` / `profit_factor` (`cost_bps`), two-pass combo & squeeze param sync |
| `1c10cb4` | Phase 4 | Chart types (`Candles / Hollow / Heikin-Ashi / Line`), persistent S/R price lines (`H` / `Shift+Click`), Node 22 zero-dep frontend unit tests (`npm test`) |
| `3ca4945` | Merge | PR #2 (`feature/frontend-tests-and-tools` → `main`) merged; remote head branch deleted |

Deployment & verification:
- GHCR multi-arch builds (`linux/amd64,linux/arm64`) green on `1c10cb4` and `main` (`3ca4945`).
- Pi compose switched to `image: ghcr.io/nettenz/trading-dashboard:latest` and verified healthy (`/api/health` OK, `"bbp"` and `"bbw"` live in `/api/indicators`).
- Tests: `135` backend pytest passing, `12` frontend Node unit tests passing, Vite production build clean.

## Session log — 2026-12-28 (Carry Book v2, 3-State Markers & Pi UI Polish, PR #3 merged into `main` at `1f940fb`)

| Commit | Scope | What |
|---|---|---|
| `cf14a6e` | `feature/carry-v3-book` | Backend `GET /api/rankings` with shared `_signal_candidate_dirs` (strictly scoped when `RL_SIGNALS_DIR` is set), `backend/tests/conftest.py` (`ENABLE_STREAM=0`), 3-state `rlTradeMarkers` (`Long`/`Short`/`Hedge`/`Exit`, v1-compatible), `useRankings.js`, `RLAgentMetrics.jsx` Carry Book `<aside>` (`RESEARCH ONLY`, clickable BTC Hedge / Longs / Shorts, `Show 1D Markers`), `muted: "#8b949e"` contrast token, single-row toolbar fit |
| `1f940fb` | Merge | PR #3 (`feature/carry-v3-book` → `main`) squash-merged |

Deployment & verification:
- Tests: `140` backend pytest passing, `13` frontend Node unit tests passing, Vite production build clean.
- GHCR multi-arch build (`linux/amd64,linux/arm64`, run `52227524948`) green; image deployed on Pi (`healthy`).
- `43` live v2 signal JSONs mounted read-only at `/data/signals` with `RL_SIGNALS_DIR=/data/signals` (`_rl_cache` invalidates on `st_mtime`).
- Browser-verified live on `<pi-ip>:8000` (Carry Book on `ANT` and `ATOM-USD`, `1D` markers rendered, single-row toolbar, legible `text-muted`, zero console errors).

## Open ideas (not scheduled)

- Markers are rule onsets, not backtested edges. Partly answered (2026-10-08): the in-sample scorecard
  (`signal_stats.py`, hit rate vs baseline, median move, drawdown in ATR over 10 bars, plus cost-adjusted
  expectancy and profit factor). A proper walk-forward backtest with costs is still open.
- A "collapse all sub-panes" control, if per-pane eyes turn out to be too fiddly.
- Optional compact `1D` marker labels (e.g. `+3.9%` / `-12.3%`) in `frontend/src/lib/bars.js` to reduce crowding near the right price axis, and scheduled daily Carry Book sync to Pi.
