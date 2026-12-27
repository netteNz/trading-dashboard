# Trading Dashboard — Active Backlog

**Last Updated**: 2026-12-26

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

---

## Known Issues & Open Items

### RL Signal Integration (archived in RL repo — all tickers `production_ready: false`)
- [ ] **NVDA signal bias** — exported JSON reflects un-promoted/legacy runs; confirm before any future re-enable.
- [ ] **Signal quality filter & win rate** — minimum confidence filter, hold period, `win_rate_pct` in export script.
- [ ] **RL panel error UI** — `RLAgentMetrics.jsx` returns `null` when missing/errored (hiding collapse control).
- [ ] **Signal payload caching** — add 5–15 min TTL cache in `/api/signals/<symbol>` (currently reads JSON from disk per request).
- [ ] **Live signal refresh / trade history / leaderboard deep-link / uniform obs shapes**.

### Chart & UI Features (carried over from `FINDINGS.md` B)
- [ ] **B7 (remaining) — Chart-type switch & drawing tools**.

### Performance & Code Hygiene (carried over from `FINDINGS.md` C & E)
- [ ] **C4 — Live indicator overlay updates** — overlays remain frozen between full REST refetches on live ticks.
- [ ] **Exchange holiday calendar** — MARKET CLOSED badge does not yet model US market holidays.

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
