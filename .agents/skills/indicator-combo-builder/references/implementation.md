# Implementation Reference

Full file touch-points for each combo type. Read this when you're ready to code.

---

## Type A — New Preset Only

**Touch points: 1 file** (`backend/app.py`; optional rule in `backend/indicators/custom/combo_signals.py` if adding BUY/SELL markers). The frontend loads all presets dynamically from `GET /api/presets` — no `IndicatorPanel.jsx` edit is needed.

### 1. `backend/app.py`

Add to `INDICATOR_PRESETS` and `PRESET_INFO`:
```python
INDICATOR_PRESETS["<key>"] = _combo("<key>", _i("<fn1>"), _i("<fn2>"))
PRESET_INFO["<key>"] = {
    "kind": "combo", "markets": _BOTH, "label": "<Display Name>",
    "tf": "1H, 1D", "desc": "<short rule description>",
}
```

---

## Type B — New Composite Indicator

**Touch points: 5 files**

### 1. `backend/indicators/custom/<name>.py`
```python
import pandas as pd
import numpy as np
# import pandas_ta as ta  (if wrapping pandas-ta)

def <name>(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """
    <Description>
    Warm-up: <N> bars
    Output cols: <COL_A> (<range>), <COL_B> (<range>)
    """
    result = pd.DataFrame(index=df.index)
    result["<COL_A>"] = ...
    result["<COL_B>"] = ...
    return result
```

### 2. `backend/indicators/engine.py`

Import at top:
```python
from indicators.custom.<name> import <name>
```

Add method to `IndicatorEngine`:
```python
def add_<name>(self, period: int = 14) -> "IndicatorEngine":
    sfx = self._suffix("<COL_A>")
    result = <name>(self.df, period=period)
    self._concat(result, sfx)
    self._indicator_meta.append({
        "key":   "<COL_A>" + sfx,
        "type":  "line",        # "line" | "histogram" | "scatter" | "squeezeDots"
        "pane":  14,            # 0=price; next free sub-pane (14+)
        "color": "#58a6ff",
        "label": "<Display>",
        # optional: "lineStyle", "levels", "colorMap", "colorMode", "valueMap"
    })
    return self
```

### 3. `backend/app.py`

In the `INDICATORS` registry (`_build_engine()` dispatches from it):
```python
"<key>": ("add_<name>", {"<kwarg>": (int, 1, 500)}),   # INDICATORS registry in app.py
```

Add to relevant preset(s):
```python
INDICATOR_PRESETS["<preset>"].append({"fn": "<key>", "kwargs": {}})
```

### 4. `frontend/src/components/IndicatorPanel.jsx`

Add `{ fn: "<key>", label: "<Display Name>" }` to `BASE_INDICATORS`, place `"<key>"` in `GROUPS`, and optionally add human labels/defaults in `PARAM_META` / `FN_DEFAULTS`. Parameter `min`/`max`/`type` hydrate automatically from `GET /api/indicators`.

### 5. Verify (run from repo root)
```bash
backend/venv/Scripts/python.exe -m pytest backend/tests -p no:cacheprovider
```
Ensure tests cover output columns, `_2` suffix collision safety, edge cases (e.g. zero-range bars), and non-look-ahead (`test_combo_signals_never_look_ahead`).

---

## Type C — Session-Aware / Stateful System

**Only needed for ORB, multi-TF indicators, or regime systems with external state.**

Structure:
```
backend/indicators/systems/<name>/
├── __init__.py
└── compute.py      ← def compute(df, **kwargs) -> pd.DataFrame
```

`compute.py` signature must match the engine's `add_*` convention:
```python
def compute(df: pd.DataFrame, **kwargs) -> pd.DataFrame:
    """Returns only new columns, no OHLCV pass-through."""
    ...
```

Wire into engine:
```python
from indicators.systems.<name>.compute import compute as <name>_compute

def add_<name>(self, **kwargs) -> "IndicatorEngine":
    sfx = self._suffix("<FIRST_COL>")
    result = <name>_compute(self.df, **kwargs)
    self._concat(result, sfx)
    # append meta entries using "<COL>" + sfx ...
    return self
```

---

## Color Palette (use these for new indicators)

```python
# Blues (trend lines)
"#58a6ff"   # bright blue — primary trend
"#388bfd"   # mid blue — secondary trend
"#1f6feb"   # deep blue — tertiary / slow MA

# Purples (momentum)
"#bc8cff"   # bright purple — oscillator line
"#8957e5"   # deep purple — signal line

# Greens (positive / bullish)
"#3fb950"   # positive histogram
"#2ea043"   # buy signal

# Reds (negative / bearish)
"#f85149"   # negative histogram
"#da3633"   # sell signal

# Yellows / Oranges (volatility, bands)
"#f0883e"   # VWAP, ATR
"#e3b341"   # BB bands, channel boundaries

# Neutral
"#8b949e"   # secondary lines, signal line
"#30363d"   # zero lines, reference levels
```

---

## Quick Combo → Preset Mapping

| Combo key | Status | Markets | Notes |
|-----------|--------|---------|-------|
| `ttp` | Implemented | stocks, crypto | EMA 9/21/55 + RSI + `sig` |
| `tsf` | Implemented | stocks, crypto | EMA 20/50 + ADX + MACD + `sig` |
| `ksqz` | Implemented | stocks, crypto | BB + KC + `sqz` (`squeezeDots` + `momentum4`) + `sig` |
| `bbrsi` | Implemented | stocks | BB + RSI + Vol + `sig` |
| `vrb` | Implemented | stocks, crypto | VWAP + Stoch + ATR + `sig` |
| `osc` | Implemented | stocks | RSI + MFI + BB + `sig` |
| `mburst` | Implemented | stocks | EMA 9/21 + `sqz` + Vol + `sig` |
| `vcs` | Implemented | stocks, crypto | RSI 7 + VWAP + ATR (symmetric calm filter) + `sig` |
| `tmt` | Implemented | stocks | SMA 50/100/200 + MACD + RSI + `sig` |
| `wvs` | Implemented | stocks | OBV + CMF + `sqz` + `sig` |
| `regime` | Implemented | stocks, crypto | `mrd` + ADX + ATR (no `sig`) |
| `rdiv` | Implemented | stocks, crypto | RSI 14 + ATR + tie-safe confirmed `sig` |
| `divs` | Implemented | stocks, crypto | RSI + MACD + OBV + ATR + 2-of-3 `sig` |
| `bmsb` | Implemented | crypto | SMA 20 + EMA 21 + ATR + `sig` |
| `cpb` | Implemented | crypto | EMA 21/55 + RSI + ATR + `sig` |
| `uvb` | Implemented | crypto | UTC VWAP + ADX + ATR + `sig` |
| `admo` | Greenfield | — | Adaptive RSI (`arsi`, Type B) |
| `orb` | Greenfield | — | Session-aware ORB (Type C) |
| `ichi` | Greenfield | — | Ichimoku Full Cloud (Type B) |