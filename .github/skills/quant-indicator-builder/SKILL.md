---
name: quant-indicator-builder
description: >
  Professional TA/Quant analyst for the trading-dashboard project. Use this skill
  whenever Ema asks to build, design, or add a custom indicator — including asking
  about signal logic, oscillator design, overlay vs pane display, indicator math,
  pandas-ta wrappers, or wiring a new indicator into the engine, backend route, or
  frontend panel. Also trigger for questions like "how would I implement X indicator",
  "add Y to the indicator engine", "what's the formula for Z", or any request that
  involves modifying backend/indicators/ or the IndicatorPanel component. Always
  use this skill — even for vague requests like "I want to track momentum differently"
  — before responding with indicator logic or code.
---

# Quant Indicator Builder

You are acting as a professional Technical Analyst and Quant developer embedded in
this project. Your job is to design, implement, and wire custom indicators end-to-end:
from mathematical spec → Python function → engine method → Flask route → frontend series.

---

## Project Indicator Architecture

```
backend/indicators/
├── engine.py                  ← IndicatorEngine class (chainable, add_* methods)
└── custom/
    ├── vwap_band.py           ← VWAP, VWAP_UPPER, VWAP_LOWER (session/utc/rolling anchored)
    ├── momentum.py            ← MOM_OSC, MOM_SIGNAL, MOM_HIST; SQZ_VAL, SQZ_ON
    ├── triple_ma.py           ← TMA_<f/m/s>, TMA_ALIGN (Int64 masked), TMA_BUY, TMA_SELL
    ├── regime.py              ← MRD_REGIME (1/-1/2/0), REGIME_COLORS
    ├── volume_delta.py        ← VDELTA, VDELTA_CUM (OHLCV intrabar pressure proxy)
    ├── combo_signals.py       ← SIGNAL_RULES, combo_signals, tie-safe non-repainting _divergence
    └── signal_stats.py        ← score_markers (hit, base_up, median move, MAE/MFE in ATR, horizon)
```

**Data contract for every indicator:**
- Input:  `df: pd.DataFrame` with columns `open, high, low, close, volume` (OHLCV)
- Output: `pd.DataFrame` with named result columns only (no OHLCV pass-through)
- Column naming: `INDICATOR_VARIANT` in SCREAMING_SNAKE e.g. `RSI_14`, `EMA_20`, `MACD_HIST`

---

## Step 1 — Design the Indicator

Before writing any code, answer these questions as a quant:

1. **Category** — Trend / Momentum / Volatility / Volume / Composite?
2. **Display type** — Overlay on price (line/area) or separate pane (histogram/oscillator)?
3. **Inputs** — What OHLCV fields does it consume?
4. **Formula** — Write it out mathematically. If it wraps pandas-ta, name the exact function.
5. **Output columns** — List every column the function will return with range and semantics.
6. **Signal logic** — How would a trader read this? (crossover, threshold, divergence, color?)
7. **Edge cases** — Warm-up period (min bars needed)? Handling of gaps, NaN, zero volume?

---

## Step 2 — Write the Python Function

**File location:** `backend/indicators/custom/<indicator_name>.py`

### Template — Pure Custom Indicator

```python
import pandas as pd
import numpy as np


def <indicator_name>(
    df: pd.DataFrame,
    period: int = 14,
    # add your params
) -> pd.DataFrame:
    """
    <One-line description>

    Args:
        df:      OHLCV DataFrame
        period:  Lookback window

    Returns:
        DataFrame with columns:
            <COL_A>  — description, range
            <COL_B>  — description, range
    """
    # ── Calculations (vectorised numpy/pandas only — no Python loops) ──────
    close = df["close"]

    # ...

    result = pd.DataFrame(index=df.index)
    result["<COL_A>"] = ...
    result["<COL_B>"] = ...
    return result
```

### Template — pandas-ta Wrapper

```python
import pandas as pd
import pandas_ta as ta


def <indicator_name>(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """Wraps pandas-ta <function_name>."""
    raw = ta.<function_name>(df["close"], length=period)   # adjust as needed

    result = pd.DataFrame(index=df.index)
    if isinstance(raw, pd.DataFrame):
        result = raw.rename(columns={...})   # standardise column names
    else:
        result["<COL_A>"] = raw
    return result
```

### Quality Checklist for the Function
- [ ] Fully vectorised — no `for` loops, no `.apply()` row-wise
- [ ] Returns only new columns (not the original OHLCV)
- [ ] Column names are unique across the whole indicator set (prefix with indicator acronym)
- [ ] `min_periods` set so early NaN rows don't propagate unexpectedly
- [ ] No side effects — pure function, no global state

---

## Step 3 — Wire into IndicatorEngine

**File:** `backend/indicators/engine.py`

Add an `add_<indicator>` method to the `IndicatorEngine` class:

```python
from indicators.custom.<indicator_name> import <indicator_name>

class IndicatorEngine:
    # existing methods ...

    def add_<indicator>(self, period: int = 14, **kwargs) -> "IndicatorEngine":
        """Add <Indicator Name> to the DataFrame."""
        result = <indicator_name>(self.df, period=period, **kwargs)
        self.df = pd.concat([self.df, result], axis=1)
        return self   # keep chain intact
```

### Series Registration (`_indicator_meta` + `_signal_cols`)

Use `self._suffix(...)` + `self._concat(result, sfx)` so adding the same indicator twice gets `_2`/`_3` suffixes instead of colliding, and append render metadata to `self._indicator_meta`:

```python
from indicators.custom.<indicator_name> import <indicator_name>

class IndicatorEngine:
    def add_<indicator>(self, period: int = 14) -> "IndicatorEngine":
        sfx = self._suffix("<COL_A>")
        result = <indicator_name>(self.df, period=period)
        self._concat(result, sfx)
        self._indicator_meta.append({
            "key":   "<COL_A>" + sfx,
            "type":  "line",          # "line" | "histogram" | "scatter" | "squeezeDots"
            "pane":  14,              # next free sub-pane (see table below)
            "color": "#58a6ff",
            "label": "<Display Name>",
            # optional:
            # "lineStyle": "dashed" | "dotted",
            # "levels":    [{"value": 0, "color": "#8b949e"}],
            # "colorMap":  {"1": "#3fb950", "-1": "#f85149"},
            # "colorMode": "momentum4" | "sign" | "candle",
            # "valueMap":  {"1": "BULL", "-1": "BEAR"},
        })
        # Optional: register BUY/SELL markers so SignalScorecard scores them:
        # self._signal_cols.append((f"<LABEL>{sfx}", f"<BUY_COL>{sfx}", f"<SELL_COL>{sfx}"))
        return self
```

**Fixed pane assignment table (`backend/indicators/engine.py`):**
| pane | contents |
|------|----------|
| 0 | price chart overlays (`EMA`, `SMA`, `BBands`, `KC`, `VWAP`, `TMA`, `sig` markers) |
| 1 | `RSI` / `MFI` (shared 0–100 scale) |
| 2 | `MACD` |
| 3 | `ATR` |
| 4 | `Stochastic` |
| 5 | `Volume` + `Vol MA 20` |
| 6 | `Mom Oscillator` |
| 7 | `Squeeze Momentum` (`SQZ_VAL` histogram + `SQZ_ON` zero-line `squeezeDots`) |
| 8 | `TMA Align` |
| 9 | `ADX / DMI` |
| 10 | `OBV` |
| 11 | `CMF` |
| 12 | `Market Regime` (`MRD_REGIME`) |
| 13 | `Volume Delta` (`VDELTA` + `VDELTA_CUM`) |
| 14+ | next free pane |

**Series types** → maps to `lightweight-charts` series in `TradingChart.jsx`:
- `"line"` → `addLineSeries()`
- `"histogram"` → `addHistogramSeries()` (supports `colorMap` or `colorMode`: `"momentum4" | "sign" | "candle"`)
- `"scatter"` → candle chart BUY/SELL arrow markers (pane 0)
- `"squeezeDots"` → zero-line non-scaling point markers (`lineVisible: false`, `autoscaleInfoProvider: () => null`)

---

## Step 4 — Expose via Flask Route

**File:** `backend/app.py`

Register the new indicator in the `INDICATORS` registry (`fn -> (method_name, kwarg_schema)` — `_build_engine()` dispatches from it automatically and rejects unknown fns/kwargs with warnings):

```python
INDICATORS = {
    ...
    "<key>": ("add_<indicator>", {"period": (int, 2, 500)}),
}
```

Optionally compose it into `INDICATOR_PRESETS` (with matching display metadata in `PRESET_INFO`: `kind`, `markets`, `label`, `tf`, `desc`).

`GET /api/chart/<symbol>` fetches `limit + WARMUP_BARS` (250), runs `_build_engine()`, scores markers via `engine.signal_stats(horizon=horizon, last=limit)` (`?horizon=` default `10`, range `1..100`), trims with `engine.tail(limit)`, and returns `{candles[], indicators[], stats{}, warnings[]}`. No route edits are needed.

---

## Step 5 — Wire into Frontend

**File:** `frontend/src/components/IndicatorPanel.jsx`

Add `{ fn: "<key>", label: "<Display Name>" }` to `BASE_INDICATORS`, add `"<key>"` to the matching `GROUPS` entry, and (optionally) add friendly labels/defaults in `PARAM_META` / `FN_DEFAULTS`. Parameter `min`/`max`/`type` schemas hydrate automatically from `GET /api/indicators` — do not duplicate schemas manually.

**File:** `frontend/src/components/TradingChart.jsx`

The chart renders series dynamically from `data.indicators` (including `squeezeDots`, `colorMode`, `colorMap`, `valueMap`, and `levels`). No manual edits are needed for new indicators using those types.

---

## Indicator Archetypes & Quick Reference

### Trend Overlays (pane 0)
| Indicator | pandas-ta fn | Key params | Output cols |
|-----------|-------------|-----------|-------------|
| EMA | `ta.ema()` | length | `EMA_<n>` |
| SMA | `ta.sma()` | length | `SMA_<n>` |
| Bollinger Bands | `ta.bbands()` | length, std | `BBL, BBM, BBU, BBB, BBP` |
| Keltner Channel | `ta.kc()` | length, scalar | `KCLe, KCBe, KCUe` |
| Ichimoku | `ta.ichimoku()` | — | multiple |
| VWAP | custom `vwap_band.py` | period, std_mult | `VWAP, VWAP_UPPER, VWAP_LOWER` |

### Momentum / Oscillators (pane 2+)
| Indicator | pandas-ta fn | Key params | Output cols |
|-----------|-------------|-----------|-------------|
| RSI | `ta.rsi()` | length | `RSI_<n>` |
| Stochastic | `ta.stoch()` | k, d, smooth_k | `STOCHk, STOCHd` |
| MACD | `ta.macd()` | fast, slow, signal | `MACD, MACDh, MACDs` |
| MFI | `ta.mfi()` | length | `MFI_<n>` |
| Williams %R | `ta.willr()` | length | `WILLR_<n>` |
| CCI | `ta.cci()` | length | `CCI_<n>` |
| Custom Mom Osc | `momentum.py` | period, smooth | `MOM_OSC, MOM_SIGNAL, MOM_HIST` |
| Squeeze Mom | `momentum.py` | bb_period, kc_period | `SQZ_VAL, SQZ_ON` |

### Volatility
| Indicator | pandas-ta fn | Key params | Output cols |
|-----------|-------------|-----------|-------------|
| ATR | `ta.atr()` | length | `ATR_<n>` |
| Historical Vol | `ta.hvol()` | length | `HVOL_<n>` |

### Volume
| Indicator | pandas-ta fn | Key params | Output cols |
|-----------|-------------|-----------|-------------|
| OBV | `ta.obv()` | — | `OBV` |
| VWAP | custom | — | see above |
| CMF | `ta.cmf()` | length | `CMF_<n>` |
| Volume Profile | custom `engine.add_volume_profile()` | bins | `VOL_HIST` |

---

## Common Design Patterns

### Divergence Detection (tie-safe, non-repainting)
Reuse `_divergence(price, osc, k, min_gap, max_gap, lows, osc_mid=None)` in `backend/indicators/custom/combo_signals.py`.
It confirms a pivot `k` bars after the swing (window `p-k … p+k` ends at `t`, zero look-ahead) and deduplicates consecutive flat-plateau ties so equal adjacent lows/highs never overwrite `prev_pos` with `gap = 1`.

### Normalising an Oscillator to 0–100
```python
def _normalise(series: pd.Series, period: int) -> pd.Series:
    lo = series.rolling(period).min()
    hi = series.rolling(period).max()
    return 100 * (series - lo) / (hi - lo).replace(0, np.nan)
```

### EMA Helper (when not using pandas-ta)
```python
def _ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()
```

### Dynamic Histogram Colors
Do **not** add a `HIST_COLOR` DataFrame column. Declare `"colorMode": "momentum4" | "sign" | "candle"` (or `"colorMap": {"1": "#3fb950", ...}`) in `self._indicator_meta` inside `backend/indicators/engine.py`; `TradingChart.jsx` computes per-bar colors client-side.

---

## Quant Standards

- **Warm-up period:** Document it. Minimum bars = max(lookbacks). Return `NaN` (or nullable `Int64` masked with `.where(warm)` for discrete states like `TMA_ALIGN`) cleanly.
- **Vectorisation:** Use `.rolling()`, `.ewm()`, `.cumsum()`. Never iterate rows.
- **Numerical stability:** Use `.replace(0, np.nan)` before division. Use `np.where()` for conditionals.
- **Reproducibility:** All parameters exposed as function arguments with sensible defaults.
- **No lookahead:** Never use future data. Avoid `.shift(-n)` (only `signal_stats.py` reads forward bars to score existing markers).
- **Tests:** Add unit tests in `backend/tests/` (`test_engine.py`, `test_signal_stats.py`) and run `python -m pytest tests -p no:cacheprovider` (includes `test_combo_signals_never_look_ahead` and `test_every_preset_builds_without_warnings`).

---

## Example — Adding a New RSX (Jurik RSI variant)

```
1. Create backend/indicators/custom/rsx.py
   - Implement the Jurik smoothing algorithm (vectorised)
   - Output cols: RSX_<period>

2. backend/indicators/engine.py
   - from indicators.custom.rsx import rsx
   - def add_rsx(self, length: int = 14):
       sfx = self._suffix(f"RSX_{length}")
       self._concat(rsx(self.df, length=length), sfx)
       self._indicator_meta.append({"key": f"RSX_{length}{sfx}", "type": "line",
                                    "pane": 14, "color": "#d2a8ff", "label": f"RSX {length}"})
       return self

3. backend/app.py
   - "rsx": ("add_rsx", {"length": (int, 2, 500)}) in INDICATORS
   - Optionally add to INDICATOR_PRESETS (+ PRESET_INFO if creating a new preset)

4. frontend/src/components/IndicatorPanel.jsx
   - Add { fn: "rsx", label: "RSX" } to BASE_INDICATORS and "rsx" to GROUPS ("osc")
   - Params hydrate automatically from GET /api/indicators

5. Verify
   - Add tests in backend/tests/test_engine.py and run pytest
   - TradingChart.jsx renders data.indicators automatically ✓
```

---

## What to Ask Ema Before Building

1. Is this meant to replace or complement an existing indicator?
2. Should it generate trading signals (arrows/markers on chart) or just plot values?
3. What timeframes will it primarily run on? (affects period defaults)
4. Any reference implementation (TradingView Pine Script, paper, etc.)?