# Trading Dashboard — Active Backlog

**Last Updated**: 2026-12-28

Consolidated backlog (open items from the retired `FINDINGS.md` are folded in below).

---

## Completed Items (removed from open queue)

- [x] **Chart Zoom Default** — `DEFAULT_VISIBLE_BARS` in `TradingChart.jsx`; zoom preserved across indicator changes (`viewRef`); pane layout persisted (`tv.paneLayout`).
- [x] **Signal overlay on chart** — `rlTradeMarkers` renders RL buy/sell markers on the 1D candlestick pane while the RL AI toggle is on.
- [x] **Toolbar price direction** — compares live tick `price` against `prevClose` (`Toolbar.jsx`).
- [x] **Tests & CI** — backend pytest suite (`backend/tests/`) and `.github/workflows/build-image.yml`.
- [x] **Bar cache, warm-up, scorecard** — `DataSource.get_bars` TTL cache, `WARMUP_BARS`, `signal_stats.py`.
- [x] **Contract & security cleanup** — Socket.IO same-origin callable (`A1`), warnings banner (`A2`), `IndicatorPanel` `min: 2` (`A3`), `surface-5` → `surface-4` (`A4`), `backend/Dockerfile` Python 3.13 (`A5`), Alpaca lookback widening (`A6`), unknown preset warning (`A7`), `get_rl_signals` symbol validation & `checked_paths` removal (`A8`).
- [x] **Indicator accuracy & speed** — volume-weighted anchored `vwap_band` std bands, `momentum_oscillator` zero-loss handling (`100`/`50`), `signal_stats.py` MAE clamp (`>= 0`), `ksqz` Keltner alignment + `ta.linreg` replacement of per-bar `np.polyfit` loop (`C3`).
- [x] **Crosshair readout & live quotes** — zero-re-render DOM OHLC + indicator legend (`B1`), `GET /api/quotes` snapshot endpoint with 60s TTL cache (`B8`), live prices & `%` change in watchlist and footer ticker tape (`B6`).
- [x] **UX polish & workspace persistence** — Scorecard repositioned (`top-right`), ticking toolbar clock + close/`%` fallback, `B3` (`timeframe` + per-market `indicators`), `B5` (editable per-market watchlist), `B7` (`Lin/Log/%` scale + `Reset Zoom`), `B9` (`/api/indicators` dynamic param add/edit inline), `B10` (global hotkeys + search arrow nav), muted RL `N/A` pill, vestigial `BASE`/`inputRef` cleanup.
- [x] **Indicator visuals & new catalog additions** — zero-line `squeezeDots` for `SQZ_ON`, `momentum4`/`sign`/`candle` dynamic histogram colors, `TMA_ALIGN` warm-up mask + scorecard registration, `valueMap` labels (`Regime`/`TMA`), Stoch `80/20` & RSI `50` lines, `_divergence` flat-tie fix, symmetric `_vcs` ATR filter, Scorecard `MFE` + `5/10/20` horizon selector, `divs` (2-of-3 RSI/MACD/OBV divergence), `vdelta` (Volume Delta Proxy).
- [x] **Indicator audit & band fills (Phase 0–1)** — shared `helpers.py` + canonical MFI, `bbands` `lower_std`/`upper_std` + `ddof=0`, ADX `tvmode=True`, short-frame `None` safety, flat-bar ATR guard, `macd`/`triple_ma` validation, rolling VWAP & `volume_delta` NaN hygiene, `BandFillPrimitive` for BB/VWAP/KC fills + grouped legends, `ErrorBoundary`, abort-race fix + `Updating…` refetch pill, zero-rebuild markers, synced sub-pane crosshairs, live bar-rollover refetch.
- [x] **Backend perf & NYSE holiday calendar (Phase 2)** — single-flight `_inflight` bar cache coalescing, stdlib `gzip` response compression, bounded `_rl_cache` (5-min hit TTL + `mtime`, 60-s miss TTL), algorithmic NYSE holiday calendar (`frontend/src/lib/marketHours.js`).
- [x] **Quant & signal analytics (Phase 3)** — `bbp` (BB %B, pane 14) & `bbw` (BB Bandwidth, pane 15), cost-adjusted `expectancy_pct` & `profit_factor` (`?cost_bps=`, `bps: 0 / 10 / 25` toggle), two-pass combo & squeeze param sync.
- [x] **Frontend tests, chart types & S/R levels (Phase 4)** — `Candles / Hollow / Heikin-Ashi / Line` chart types, persistent horizontal S/R price lines (`H` / `Shift+Click`), zero-dependency Node 22 unit tests (`npm test`).
- [x] **Live v2 Carry Book, 3-state markers & Pi UI polish (PR #3, `1f940fb`)** — `GET /api/rankings` (strict `RL_SIGNALS_DIR` scoping), `useRankings.js`, `RLAgentMetrics.jsx` Carry Book `<aside>` (`RESEARCH ONLY`, clickable cross-market legs, `Show 1D Markers`), 3-state `rlTradeMarkers` (`Long`/`Short`/`Hedge`/`Exit`, v1-compatible), `text-muted` (`#8b949e`) contrast token, single-row toolbar fit at ~1448px, `backend/tests/conftest.py` (`ENABLE_STREAM=0`).

---

## Known Issues & Open Items

### RL Signal Integration (legacy PPO `production_ready: false`; v2 Carry Book live as `RESEARCH ONLY`)
- [ ] **Daily Carry Book auto-sync to Pi** — schedule RL repo `scripts/live_carry_snapshot.py` + `scp` to `/mnt/share/containers/configs/tradeview/signals/` after UTC daily close (`_rl_cache` auto-reloads on `st_mtime`, zero restart).
- [ ] **Compact `1D` marker labels** — optional shortening in `frontend/src/lib/bars.js` (e.g. `+3.9%` / `-12.3%` instead of `Long +3.9%`) to reduce crowding on dense candle clusters.
- [ ] **NVDA signal bias** — legacy exported JSON reflects un-promoted runs; confirm before any future re-enable.
- [ ] **Signal quality filter & win rate** — minimum confidence filter, hold period, `win_rate_pct` in export script.
- [ ] **RL panel error UI** — `RLAgentMetrics.jsx` returns `null` when missing/errored (hiding collapse control).
- [ ] **Live signal refresh / trade history / leaderboard deep-link / uniform obs shapes**.

### Performance & Code Hygiene (carried over from `FINDINGS.md` C & E)
- [ ] **C4 — Live indicator overlay updates** — live bar-rollover refetch is implemented; intra-bar indicator recomputation between rollovers remains open.

---

## Quickstart

```bash
# Backend
cd D:\code\web-development\trading-dashboard\backend
venv\Scripts\activate
python app.py

# Frontend
cd D:\code\web-development\trading-dashboard\frontend
npm run dev
# → http://localhost:3000
```
