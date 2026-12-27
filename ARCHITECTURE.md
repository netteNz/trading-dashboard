# Architecture Map

The maintained architecture reference lives in [CLAUDE.md](CLAUDE.md) (stack, auth, markets, request/data flow, `IndicatorEngine`, pane numbers, presets, frontend state) and [README.md](README.md) (setup, environment table, API contract, extending with custom indicators).

This file was retired to avoid a drifting duplicate copy. Quick pointers:

- **Backend entrypoint & registries:** `backend/app.py` (`INDICATORS`, `INDICATOR_PRESETS`, `PRESET_INFO`, REST + Socket.IO routes)
- **Auth gate:** `backend/auth.py` (GitHub OAuth + PKCE → HS256 JWT httpOnly cookies)
- **Markets & data cache:** `backend/markets.py`, `backend/data/source.py` (Alpaca + yfinance, in-memory TTL bar cache)
- **Live stream:** `backend/ws/stream.py` (separate `stocks` and `crypto` channels)
- **Indicators & scorecard:** `backend/indicators/engine.py`, `backend/indicators/custom/`
- **Frontend state & chart:** `frontend/src/App.jsx`, `frontend/src/components/TradingChart.jsx`, `frontend/src/hooks/`
- **Deployment:** [docs/DEPLOY_AZURE.md](docs/DEPLOY_AZURE.md)
