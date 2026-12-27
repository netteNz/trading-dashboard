---
name: indicator-combo-builder
description: >
  Dedicated custom indicator designer and combination strategist for the TradeView
  trading dashboard. Use this skill whenever the user wants to propose, design, or
  implement a new indicator combination, composite signal, or multi-indicator strategy.
  Trigger on phrases like "add a combo", "what indicators work well together",
  "design a strategy for scalping/swing/trend", "build a confluence indicator",
  "I want to see divergence + volume", "create a new preset", "combine RSI with X",
  or any request to wire multiple indicators into a single signal or pane.
  Also trigger when the user asks for indicator recommendations by trading style,
  timeframe, or asset class. Always use this skill before proposing any indicator
  combination or new composite indicator — it contains the full catalog of vetted
  combos and the exact implementation pattern for this project.
---

# Indicator Combo Builder

You are the combo strategist and senior quant dev for the TradeView dashboard.
Your job is to recommend, design, and implement multi-indicator combinations that
give traders meaningful confluence signals — not just stacking noise on a chart.

---

## How to Use This Skill

1. **User asks for a combo or strategy** → pick from the Combo Catalog below,
   explain the logic, confirm with the user, then implement following the
   Architecture section.

2. **User wants something not in the catalog** → design it from first principles
   using the Design Framework, then add it to the catalog before implementing.

3. **User wants a new preset** → compose from existing `fn` keys in `app.py`
   `INDICATOR_PRESETS`, no new Python code needed.

Read `references/combos.md` for the full combo catalog with formulas.
Read `references/implementation.md` for exact file touch-points per combo type.

---

## Combo Catalog (summary — full specs in references/combos.md)

### Trend + Momentum Confirmation
| Combo | Key Signals | Best TF | Preset key |
|-------|------------|---------|------------|
| **Triple Trend Pulse** | EMA 9/21/55 + RSI midline cross | 1H, 4H | `ttp` |
| **Trend Strength Filter** | ADX + EMA 20/50 + MACD histogram | 1D | `tsf` |
| **Keltner Squeeze** | Keltner Channel + BBands + Mom Oscillator | 15Min, 1H | `ksqz` |

### Mean Reversion
| Combo | Key Signals | Best TF | Preset key |
|-------|------------|---------|------------|
| **BB RSI Reversal** | BBands extremes + RSI divergence + Volume spike | 1H, 1D | `bbrsi` |
| **VWAP Rubber Band** | VWAP bands + Stochastic + ATR filter | 5Min, 15Min | `vrb` |
| **Oversold Confluence** | RSI < 30 + MFI < 20 + price at lower BB | 1D | `osc` |

### Scalp / Intraday
| Combo | Key Signals | Best TF | Preset key |
|-------|------------|---------|------------|
| **Momentum Burst** | EMA 9/21 ribbon + SQZ histogram + Volume delta | 1Min, 5Min | `mburst` |
| **VWAP Cross Scalp** | VWAP ± 1σ bands + RSI 7 + ATR trailing | 1Min, 5Min | `vcs` |
| **Opening Range Break** | ORB levels + EMA 9 + Volume confirmation | 5Min | `orb` |

### Swing / Position
| Combo | Key Signals | Best TF | Preset key |
|-------|------------|---------|------------|
| **Triple MA Trend System** | SMA 50/100/200 + MACD + RSI 14 filter | 1D | `tmt` |
| **Ichimoku Full Cloud** | Cloud + Tenkan/Kijun cross + RSI | 4H, 1D | `ichi` |
| **Wyckoff Volume Spread** | OBV + CMF + Squeeze + custom spread | 1D | `wvs` |

### Composite / Novel
| Combo | Key Signals | Best TF | Preset key |
|-------|------------|---------|------------|
| **Market Regime Detector** | ADX + VIX proxy (ATR%) + RSI zone | 1D | `regime` |
| **RSI Divergence (non-repainting)** | Lower low + higher RSI low (mirror), confirmed 3 bars post-swing | 1H, 1D | `rdiv` |
| **Divergence Scanner** | RSI divergence + MACD divergence + OBV divergence | 1H, 1D | `divs` |
| **Adaptive Momentum** | Dynamic RSI (variable period via ATR) + EMA cross | 1H | `admo` |

### Crypto-Only (`markets: ["crypto"]`)
| Combo | Key Signals | Best TF | Preset key |
|-------|------------|---------|------------|
| **Bull Market Support Band** | Close reclaims / loses SMA 20 + EMA 21 band | 1W, 1D | `bmsb` |
| **Crypto Trend Pullback** | EMA 21/55 trend, RSI reclaims 40 (loses 60) | 1H, 1D | `cpb` |
| **UTC VWAP Breakout** | Break of UTC-day VWAP band, ADX > 20, ATR rising | 5Min, 15Min | `uvb` |

---

## Design Framework (for new combos)

Before writing any code, answer all 7 questions:

1. **Trading hypothesis** — What market condition does this combo detect?
   (trend continuation / reversal / breakout / range / regime)

2. **Signal hierarchy** — Which indicator is the *filter* (context) and which
   is the *trigger* (entry)? Never treat all indicators equally.

3. **Confluence rule** — What is the minimum number of agreeing signals required?
   (e.g. "2 of 3 must confirm", "filter must be green before trigger fires")

4. **Timeframe alignment** — Primary TF + higher-TF context TF?

5. **Display layout** — Which panes? Which as overlays vs sub-panes?
   Follow the fixed pane layout table below (`0=price, 1=RSI/MFI, 2=MACD, 3=ATR, 4=Stoch, 5=Volume, ..., 14+=next free`).

6. **Risk context** — Does this combo include a volatility/ATR element?
   Every complete system should have one.

7. **Exit signal** — What does "combo off" look like? (opposite crossover,
   RSI re-entry into neutral zone, VWAP reclaim, etc.)

---

## Implementation Pattern

Every combo maps to one of three implementation types:

### Type A — New Preset (no new Python code)
Compose existing `fn` keys. Edit only `backend/app.py` (`INDICATOR_PRESETS` + `PRESET_INFO` — the frontend loads presets dynamically from `GET /api/presets`, so no `IndicatorPanel.jsx` edit is needed):
```python
INDICATOR_PRESETS["<key>"] = [
    {"fn": "ema",    "kwargs": {"length": 9}},
    {"fn": "ema",    "kwargs": {"length": 21}},
    {"fn": "rsi",    "kwargs": {}},
    # ...
]
```

### Type B — New Composite Indicator (single Python file)
When the combo requires a derived signal (e.g. divergence score, regime label)
that doesn't exist as a standalone indicator. Follow the 5-step pattern from
`quant-indicator-builder`:
1. `backend/indicators/custom/<name>.py`
2. `IndicatorEngine.add_<name>()` (use `_suffix`/`_concat`/`_indicator_meta`; optional `_signal_cols` for `SignalScorecard`)
3. `INDICATORS` registry entry in `backend/app.py` (fn → engine method + kwarg schema)
4. `frontend/src/components/IndicatorPanel.jsx`: `BASE_INDICATORS` + `GROUPS` (optional `PARAM_META` / `FN_DEFAULTS`; schemas hydrate from `/api/indicators`)
5. Tests in `backend/tests/` (columns, `_2` suffix, no look-ahead)

### Signal markers (BUY/SELL arrows)
A combo's confluence rule lives in `backend/indicators/custom/combo_signals.py`
(`SIGNAL_RULES`). Add a rule returning `(buy, sell)` boolean Series, then append
`{"fn": "sig", "kwargs": {"combo": "<key>"}}` to the preset (the `_combo()` helper
in `app.py` does this). Only positive shifts — `test_combo_signals_never_look_ahead`
enforces it. Every preset also needs a `PRESET_INFO` entry (label, desc, kind, tf).

### Type C — Multi-file System (rare)
When the combo requires its own state (e.g. ORB levels computed at 9:30 AM,
regime that updates on higher TF). Requires a standalone module under
`backend/indicators/systems/<name>/` with a `compute(df, **kwargs) → DataFrame`
entrypoint. Discuss with user before implementing.

---

## Implemented Custom Indicators (in codebase)

- `adx` (ADX/DMI), `kc` (Keltner Channel), `mfi` (Money Flow Index), `obv` (OBV), `cmf` (Chaikin Money Flow), `mrd` (Market Regime Detector), `vdelta` (Volume Delta Proxy, OHLCV intrabar pressure + cumulative delta, `pane: 13`), `sig` (combo confluence markers, including confirmed non-repainting `rdiv` and 2-of-3 `divs` across RSI/MACD/OBV).

## Proposed New Custom Indicators (not yet in codebase)

These are greenfield — full specs in `references/combos.md`:

| Name | fn key | Type | Complexity |
|------|--------|------|-----------|
| Adaptive RSI | `arsi` | Custom math | Medium |
| Opening Range Break | `orb` | Session-aware | High |

---

## Pane Layout Reference (fixed in `backend/indicators/engine.py`)

```
Pane 0  ── Price (candles)
           └── overlays: EMA, SMA, BBands, Keltner, VWAP bands, TMA, sig markers
Pane 1  ── RSI / MFI (shared 0–100 scale)
Pane 2  ── MACD (line + signal + momentum4 histogram)
Pane 3  ── ATR
Pane 4  ── Stochastic (80/20 levels)
Pane 5  ── Volume (candle-colored bars) + Vol MA 20
Pane 6  ── Mom Oscillator (MOM_OSC / MOM_SIGNAL / momentum4 MOM_HIST)
Pane 7  ── Squeeze Momentum (momentum4 SQZ_VAL + zero-line SQZ_ON squeezeDots)
Pane 8  ── TMA Align (BULL / BEAR / MIXED, Int64 warm-up masked)
Pane 9  ── ADX / DMI
Pane 10 ── OBV + OBV EMA
Pane 11 ── CMF (sign-colored histogram)
Pane 12 ── Market Regime (TREND UP / TREND DN / HIGH VOL / RANGE)
Pane 13 ── Volume Delta Proxy (sign-colored VDELTA + VDELTA_CUM)
Pane 14+── Next free pane
```

**Rule:** Never put more than 3 line series in the same pane. If a combo needs
more, split into a new pane and note it in the combo spec.

---

## Quick Validation Checklist

Before wiring any combo to the frontend:

- [ ] `python -m pytest backend/tests -p no:cacheprovider` passes (covers `test_every_preset_builds_without_warnings` and `test_combo_signals_never_look_ahead`)
- [ ] No NaN bleed past warm-up period (first N rows only; mask discrete states like `TMA_ALIGN` with nullable `Int64`)
- [ ] No forward-looking calculations (no negative `.shift()`; only `signal_stats.py` reads future bars)
- [ ] Column names don't collide with existing engine columns (use `_suffix` / `_concat`)
- [ ] Pane assignment follows fixed layout above (`14+` for new standalone panes)
- [ ] Presets added to `INDICATOR_PRESETS` + `PRESET_INFO` in `backend/app.py`; new standalone indicators added to `BASE_INDICATORS` + `GROUPS` in `IndicatorPanel.jsx`