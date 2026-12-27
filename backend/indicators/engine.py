import zlib

import pandas as pd
import numpy as np
import pandas_ta as ta

from indicators.helpers import money_flow_index, safe_series
from indicators.custom.vwap_band import vwap_band
from indicators.custom.momentum  import momentum_oscillator, squeeze_momentum
from indicators.custom.triple_ma import triple_ma
from indicators.custom.regime    import market_regime, REGIME_COLORS
from indicators.custom.combo_signals import combo_signals
from indicators.custom.signal_stats import score_markers
from indicators.custom.volume_delta import volume_delta


class IndicatorEngine:
    """
    Chainable indicator engine.  All .add_*() methods return self so you
    can chain them builder-style:

        engine = (
            IndicatorEngine(df)
            .add_ema(20).add_ema(50)
            .add_bbands()
            .add_rsi()
            .add_macd()
            .add_vwap_band()
            .add_momentum_oscillator()
        )
        payload = engine.serialize()

    Adding the same indicator twice never overwrites the first one's columns:
    the second call gets a "_2" suffix on every column key ("_3" for the third,
    and so on). The first call keeps the plain key.
    """

    def __init__(self, df: pd.DataFrame):
        self.df = df.copy()
        self._indicator_meta: list[dict] = []
        self._signal_cols: list[tuple[str, str, str]] = []   # (label, buy col, sell col)

    # ── Standard indicators (pandas-ta) ──────────────────────────────────────

    def add_ema(self, length: int = 20, color: str = None) -> "IndicatorEngine":
        col = f"EMA_{length}"
        col += self._suffix(col)
        self.df[col] = safe_series(ta.ema(self.df["close"], length=length), self.df.index)
        self._indicator_meta.append({"key": col, "type": "line", "pane": 0,
                                     "color": color or self._auto_color(col), "label": f"EMA {length}"})
        return self

    def add_sma(self, length: int = 20, color: str = None) -> "IndicatorEngine":
        col = f"SMA_{length}"
        col += self._suffix(col)
        self.df[col] = safe_series(ta.sma(self.df["close"], length=length), self.df.index)
        self._indicator_meta.append({"key": col, "type": "line", "pane": 0,
                                     "color": color or self._auto_color(col), "label": f"SMA {length}"})
        return self

    _BB_PALETTES = [
        {"band": "#60a5fab3", "mid": "#93c5fd", "fill": "rgba(59, 130, 246, 0.09)"},
        {"band": "#a78bfab3", "mid": "#c4b5fd", "fill": "rgba(167, 139, 250, 0.08)"},
        {"band": "#f59e0bb3", "mid": "#fcd34d", "fill": "rgba(245, 158, 11, 0.07)"},
        {"band": "#2dd4bfb3", "mid": "#5eead4", "fill": "rgba(45, 212, 191, 0.07)"},
    ]

    def add_bbands(self, length: int = 20, std: float = 2.0) -> "IndicatorEngine":
        # pandas-ta 0.4.x expects lower_std/upper_std (std= is silently ignored);
        # ddof=0 matches John Bollinger / TradingView population std.
        bb = ta.bbands(self.df["close"], length=length, lower_std=std, upper_std=std, ddof=0)
        if bb is not None:
            sfx = self._suffix("BB_UPPER")
            # Suffix is "" for instance 0, "_2" for instance 1, "_3" for instance 2, ...
            idx = 0 if not sfx else int(sfx[1:]) - 1
            pal = self._BB_PALETTES[idx % len(self._BB_PALETTES)]
            tag = f"BB({length},{std:g})"

            upper_col = [c for c in bb.columns if "BBU" in c][0]
            mid_col   = [c for c in bb.columns if "BBM" in c][0]
            lower_col = [c for c in bb.columns if "BBL" in c][0]

            upper_key = "BB_UPPER" + sfx
            mid_key   = "BB_MID"   + sfx
            lower_key = "BB_LOWER" + sfx
            group_id  = "BB" + sfx

            self.df[upper_key] = bb[upper_col]
            self.df[mid_key]   = bb[mid_col]
            self.df[lower_key] = bb[lower_col]

            # Keep exactly 3 meta entries per instance; fill attaches to BB_UPPER via fillTo.
            self._indicator_meta.extend([
                {
                    "key": upper_key, "type": "line", "pane": 0,
                    "color": pal["band"], "label": f"{tag} Upper",
                    "lineWidth": 1, "lastValueVisible": False,
                    "fillTo": lower_key, "fillColor": pal["fill"],
                    "group": group_id, "groupLabel": tag, "shortLabel": "U",
                },
                {
                    "key": mid_key, "type": "line", "pane": 0,
                    "color": pal["mid"], "label": f"{tag} Mid",
                    "lineStyle": "dashed", "lineWidth": 1.5, "lastValueVisible": True,
                    "group": group_id, "groupLabel": tag, "shortLabel": "M",
                },
                {
                    "key": lower_key, "type": "line", "pane": 0,
                    "color": pal["band"], "label": f"{tag} Lower",
                    "lineWidth": 1, "lastValueVisible": False,
                    "group": group_id, "groupLabel": tag, "shortLabel": "L",
                },
            ])
        return self

    def add_rsi(self, length: int = 14) -> "IndicatorEngine":
        col = f"RSI_{length}"
        col += self._suffix(col)
        self.df[col] = safe_series(ta.rsi(self.df["close"], length=length), self.df.index)
        self._indicator_meta.append({"key": col, "type": "line", "pane": 1,
                                     "color": "#a78bfa", "label": f"RSI {length}",
                                     "levels": [{"value": 70, "color": "#ef4444"},
                                                {"value": 50, "color": "#484f58"},
                                                {"value": 30, "color": "#22c55e"}]})
        return self

    def add_macd(self, fast: int = 12, slow: int = 26, signal: int = 9) -> "IndicatorEngine":
        if fast >= slow:
            raise ValueError(f"macd requires fast < slow, got fast={fast}, slow={slow}")
        macd = ta.macd(self.df["close"], fast=fast, slow=slow, signal=signal)
        if macd is not None:
            sfx = self._suffix("MACD")
            macd_col   = [c for c in macd.columns if c.startswith("MACD_")][0]
            signal_col = [c for c in macd.columns if "MACDs" in c][0]
            hist_col   = [c for c in macd.columns if "MACDh" in c][0]
            self.df["MACD"        + sfx] = macd[macd_col]
            self.df["MACD_SIGNAL" + sfx] = macd[signal_col]
            self.df["MACD_HIST"   + sfx] = macd[hist_col]
            self._indicator_meta.append({"key": "MACD"        + sfx, "type": "line",      "pane": 2, "color": "#38bdf8", "label": "MACD"})
            self._indicator_meta.append({"key": "MACD_SIGNAL" + sfx, "type": "line",      "pane": 2, "color": "#fb923c", "label": "Signal"})
            self._indicator_meta.append({"key": "MACD_HIST"   + sfx, "type": "histogram", "pane": 2,
                                         "color": "#6ee7b7", "colorMode": "momentum4", "label": "Hist"})
        return self

    def add_atr(self, length: int = 14) -> "IndicatorEngine":
        col = f"ATR_{length}"
        col += self._suffix(col)
        self.df[col] = safe_series(
            ta.atr(self.df["high"], self.df["low"], self.df["close"], length=length),
            self.df.index,
        )
        self._indicator_meta.append({"key": col, "type": "line", "pane": 3,
                                     "color": "#fbbf24", "label": f"ATR {length}"})
        return self

    def add_stoch(self, k: int = 14, d: int = 3, smooth_k: int = 3) -> "IndicatorEngine":
        stoch = ta.stoch(self.df["high"], self.df["low"], self.df["close"],
                         k=k, d=d, smooth_k=smooth_k)
        if stoch is not None:
            sfx = self._suffix("STOCH_K")
            stoch_k_col = [c for c in stoch.columns if "STOCHk" in c][0]
            stoch_d_col = [c for c in stoch.columns if "STOCHd" in c][0]
            self.df["STOCH_K" + sfx] = stoch[stoch_k_col]
            self.df["STOCH_D" + sfx] = stoch[stoch_d_col]
            self._indicator_meta.append({"key": "STOCH_K" + sfx, "type": "line", "pane": 4, "color": "#34d399", "label": "Stoch K",
                                         "levels": [{"value": 80, "color": "#ef4444"},
                                                    {"value": 20, "color": "#22c55e"}]})
            self._indicator_meta.append({"key": "STOCH_D" + sfx, "type": "line", "pane": 4, "color": "#f87171", "label": "Stoch D"})
        return self

    def add_adx(self, length: int = 14) -> "IndicatorEngine":
        # tvmode=True matches Wilder/TradingView ADX seeding (first value at bar 2*length - 1).
        adx = ta.adx(self.df["high"], self.df["low"], self.df["close"], length=length, tvmode=True)
        if adx is not None:
            sfx = self._suffix(f"ADX_{length}")
            # ta.adx also returns ADXR_*; pick by prefix, not by formatted name.
            for prefix, base, color, label in [("ADX_", "ADX", "#e6edf3", f"ADX {length}"),
                                               ("DMP_", "DMP", "#3fb950", "+DI"),
                                               ("DMN_", "DMN", "#f85149", "-DI")]:
                src = [c for c in adx.columns if c.startswith(prefix)][0]
                key = f"{base}_{length}{sfx}"
                self.df[key] = adx[src]
                meta = {"key": key, "type": "line", "pane": 9, "color": color, "label": label}
                if base == "ADX":
                    meta["levels"] = [{"value": 25, "color": "#8b949e"}]
                self._indicator_meta.append(meta)
        return self

    def add_keltner(self, length: int = 20, scalar: float = 1.5) -> "IndicatorEngine":
        kc = ta.kc(self.df["high"], self.df["low"], self.df["close"], length=length, scalar=scalar)
        if kc is not None:
            sfx = self._suffix("KC_UPPER")
            tag = f"KC({length},{scalar:g})"
            group_id = "KC" + sfx
            # Column names embed the scalar as written (KCLe_20_2 vs KCLe_20_2.0): match on prefix.
            upper_src = [c for c in kc.columns if c.startswith("KCU")][0]
            mid_src   = [c for c in kc.columns if c.startswith("KCB")][0]
            lower_src = [c for c in kc.columns if c.startswith("KCL")][0]
            upper_key = "KC_UPPER" + sfx
            mid_key   = "KC_MID"   + sfx
            lower_key = "KC_LOWER" + sfx
            self.df[upper_key] = kc[upper_src]
            self.df[mid_key]   = kc[mid_src]
            self.df[lower_key] = kc[lower_src]
            self._indicator_meta.extend([
                {
                    "key": upper_key, "type": "line", "pane": 0,
                    "color": "#2dd4bfb3", "label": f"{tag} Upper",
                    "lineStyle": "dotted", "lineWidth": 1, "lastValueVisible": False,
                    "fillTo": lower_key, "fillColor": "rgba(45, 212, 191, 0.07)",
                    "group": group_id, "groupLabel": tag, "shortLabel": "U",
                },
                {
                    "key": mid_key, "type": "line", "pane": 0,
                    "color": "#5eead4", "label": f"{tag} Mid",
                    "lineStyle": "dotted", "lineWidth": 1.5, "lastValueVisible": True,
                    "group": group_id, "groupLabel": tag, "shortLabel": "M",
                },
                {
                    "key": lower_key, "type": "line", "pane": 0,
                    "color": "#2dd4bfb3", "label": f"{tag} Lower",
                    "lineStyle": "dotted", "lineWidth": 1, "lastValueVisible": False,
                    "group": group_id, "groupLabel": tag, "shortLabel": "L",
                },
            ])
        return self

    def add_mfi(self, length: int = 14) -> "IndicatorEngine":
        col = f"MFI_{length}"
        col += self._suffix(col)
        self.df[col] = money_flow_index(
            self.df["high"], self.df["low"], self.df["close"],
            self.df["volume"], length=length,
        )
        # Shares the RSI pane: same 0–100 scale.
        self._indicator_meta.append({"key": col, "type": "line", "pane": 1,
                                     "color": "#f472b6", "label": f"MFI {length}",
                                     "levels": [{"value": 80, "color": "#ef4444"},
                                                {"value": 20, "color": "#22c55e"}]})
        return self

    def add_obv(self, signal: int = 21) -> "IndicatorEngine":
        sfx = self._suffix("OBV")
        # ta.obv keeps volume's dtype; integer volume would give an integer OBV.
        obv = safe_series(ta.obv(self.df["close"], self.df["volume"].astype(float)), self.df.index)
        self.df["OBV" + sfx]     = obv
        self.df["OBV_EMA" + sfx] = safe_series(ta.ema(obv, length=signal), self.df.index)
        self._indicator_meta.append({"key": "OBV" + sfx,     "type": "line", "pane": 10,
                                     "color": "#38bdf8", "label": "OBV"})
        self._indicator_meta.append({"key": "OBV_EMA" + sfx, "type": "line", "pane": 10,
                                     "color": "#fb923c", "label": f"OBV EMA {signal}"})
        return self

    def add_cmf(self, length: int = 20) -> "IndicatorEngine":
        col = f"CMF_{length}"
        col += self._suffix(col)
        self.df[col] = safe_series(
            ta.cmf(self.df["high"], self.df["low"], self.df["close"],
                   self.df["volume"].astype(float), length=length),
            self.df.index,
        )
        self._indicator_meta.append({"key": col, "type": "histogram", "pane": 11,
                                     "color": "#34d399", "colorMode": "sign", "label": f"CMF {length}",
                                     "levels": [{"value": 0, "color": "#8b949e"}]})
        return self

    def add_volume_profile(self) -> "IndicatorEngine":
        """Volume histogram + 20-bar volume MA in their own sub-pane."""
        col = "VOL_MA" + self._suffix("VOL_MA")
        self.df[col] = safe_series(ta.sma(self.df["volume"], length=20), self.df.index)
        self._indicator_meta.append({"key": "volume", "type": "histogram", "pane": 5,
                                     "color": "#374151", "colorMode": "candle", "label": "Volume"})
        self._indicator_meta.append({"key": col,      "type": "line",      "pane": 5,
                                     "color": "#fbbf24", "label": "Vol MA 20"})
        return self

    # ── Custom indicators ─────────────────────────────────────────────────────

    def add_vwap_band(self, std_mult: float = 2.0, period: int = 20,
                      anchor: str = "session") -> "IndicatorEngine":
        sfx = self._suffix("VWAP")
        result = vwap_band(self.df, std_mult=std_mult, period=period, anchor=anchor)
        self._concat(result, sfx)
        label = {"session": "VWAP", "utc": "VWAP (UTC)"}.get(anchor, f"VWAP ({period})")
        group_id = "VWAP" + sfx
        # Keep VWAP{sfx} first with its exact anchor label (tests assert meta[0]["label"]).
        self._indicator_meta.extend([
            {
                "key": "VWAP" + sfx, "type": "line", "pane": 0,
                "color": "#f0883e", "label": label,
                "lineWidth": 1.5, "lastValueVisible": True,
                "group": group_id, "groupLabel": label, "shortLabel": "M",
            },
            {
                "key": "VWAP_UPPER" + sfx, "type": "line", "pane": 0,
                "color": "#f0883e99", "label": "VWAP Upper",
                "lineStyle": "dashed", "lineWidth": 1, "lastValueVisible": False,
                "fillTo": "VWAP_LOWER" + sfx, "fillColor": "rgba(240, 136, 62, 0.06)",
                "group": group_id, "groupLabel": label, "shortLabel": "U",
            },
            {
                "key": "VWAP_LOWER" + sfx, "type": "line", "pane": 0,
                "color": "#f0883e99", "label": "VWAP Lower",
                "lineStyle": "dashed", "lineWidth": 1, "lastValueVisible": False,
                "group": group_id, "groupLabel": label, "shortLabel": "L",
            },
        ])
        return self

    def add_momentum_oscillator(self, period: int = 14, smooth: int = 3) -> "IndicatorEngine":
        sfx = self._suffix("MOM_OSC")
        result = momentum_oscillator(self.df, period=period, smooth=smooth)
        self._concat(result, sfx)
        self._indicator_meta.append({"key": "MOM_OSC"    + sfx, "type": "line",      "pane": 6, "color": "#c084fc", "label": "Mom Osc"})
        self._indicator_meta.append({"key": "MOM_SIGNAL" + sfx, "type": "line",      "pane": 6, "color": "#fb923c", "label": "Signal"})
        self._indicator_meta.append({"key": "MOM_HIST"   + sfx, "type": "histogram", "pane": 6,
                                     "color": "#6ee7b7", "colorMode": "momentum4", "label": "Hist"})
        return self

    def add_bb_percent_b(self, length: int = 20, std: float = 2.0) -> "IndicatorEngine":
        bb = ta.bbands(self.df["close"], length=length, lower_std=std, upper_std=std, ddof=0)
        sfx = self._suffix("BBP")
        key = "BBP" + sfx
        tag = f"BB %B({length},{std:g})"
        if bb is not None:
            upper_col = [c for c in bb.columns if "BBU" in c][0]
            lower_col = [c for c in bb.columns if "BBL" in c][0]
            bbp_col   = [c for c in bb.columns if "BBP" in c][0]
            width = bb[upper_col] - bb[lower_col]
            # Mask flat zero-width bands so pandas-ta's 1.0 artifact becomes NaN.
            self.df[key] = bb[bbp_col].where(width > 1e-12)
        else:
            self.df[key] = pd.Series(np.nan, index=self.df.index, dtype=float)
        self._indicator_meta.append({
            "key": key, "type": "line", "pane": 14,
            "color": "#60a5fa", "label": tag,
            "levels": [{"value": 1.0, "color": "#ef4444"},
                       {"value": 0.5, "color": "#484f58"},
                       {"value": 0.0, "color": "#22c55e"}],
        })
        return self

    def add_bb_bandwidth(self, length: int = 20, std: float = 2.0, sqz_window: int = 50) -> "IndicatorEngine":
        bb = ta.bbands(self.df["close"], length=length, lower_std=std, upper_std=std, ddof=0)
        sfx = self._suffix("BBW")
        bw_key = "BBW" + sfx
        sqz_key = "BBW_SQZ" + sfx
        tag = f"BBW({length},{std:g})"
        if bb is not None:
            upper_col = [c for c in bb.columns if "BBU" in c][0]
            mid_col   = [c for c in bb.columns if "BBM" in c][0]
            lower_col = [c for c in bb.columns if "BBL" in c][0]
            raw_w = bb[upper_col] - bb[lower_col]
            width = raw_w.where(raw_w > 1e-12, 0.0)
            bw = (width / bb[mid_col].replace(0.0, np.nan) * 100.0).where(bb[upper_col].notna())
            sqz_line = bw.rolling(sqz_window, min_periods=sqz_window).quantile(0.20)
        else:
            bw = pd.Series(np.nan, index=self.df.index, dtype=float)
            sqz_line = pd.Series(np.nan, index=self.df.index, dtype=float)
        self.df[bw_key] = bw
        self.df[sqz_key] = sqz_line
        self._indicator_meta.extend([
            {"key": bw_key,  "type": "line", "pane": 15, "color": "#38bdf8", "label": tag},
            {"key": sqz_key, "type": "line", "pane": 15, "color": "#f59e0b",
             "label": f"Sqz P20 ({sqz_window})", "lineStyle": "dashed"},
        ])
        return self

    def add_squeeze_momentum(self, bb_period: int = 20, kc_period: int = 20,
                             bb_mult: float = 2.0, kc_mult: float = 1.5) -> "IndicatorEngine":
        sfx = self._suffix("SQZ_VAL")
        result = squeeze_momentum(self.df, bb_period=bb_period, kc_period=kc_period,
                                  bb_mult=bb_mult, kc_mult=kc_mult)
        self._concat(result, sfx)
        self._indicator_meta.append({"key": "SQZ_VAL" + sfx, "type": "histogram", "pane": 7,
                                     "color": "#818cf8", "colorMode": "momentum4", "label": "Squeeze"})
        self._indicator_meta.append({"key": "SQZ_ON"  + sfx, "type": "squeezeDots", "pane": 7,
                                     "color": "#ef4444", "label": "Sqz"})
        return self

    def add_triple_ma(self, fast: int = 3, mid: int = 7, slow: int = 20) -> "IndicatorEngine":
        """Add Triple MA crossover — 3 overlay lines + buy/sell signal markers."""
        sfx = self._suffix("TMA_ALIGN")
        result = triple_ma(self.df, fast=fast, mid=mid, slow=slow)
        self._concat(result, sfx)

        self._indicator_meta.append({"key": f"TMA_{fast}{sfx}", "type": "line", "pane": 0, "color": "#58a6ff", "label": f"SMA {fast}"})
        self._indicator_meta.append({"key": f"TMA_{mid}{sfx}",  "type": "line", "pane": 0, "color": "#f0883e", "label": f"SMA {mid}"})
        self._indicator_meta.append({"key": f"TMA_{slow}{sfx}", "type": "line", "pane": 0, "color": "#bc8cff", "label": f"SMA {slow}"})
        self._indicator_meta.append({"key": "TMA_BUY"   + sfx,  "type": "scatter", "pane": 0, "color": "#3fb950", "label": "TMA Buy"})
        self._indicator_meta.append({"key": "TMA_SELL"  + sfx,  "type": "scatter", "pane": 0, "color": "#f85149", "label": "TMA Sell"})
        self._indicator_meta.append({"key": "TMA_ALIGN" + sfx,  "type": "histogram", "pane": 8, "color": "#3fb950",
                                     "label": "TMA Align",
                                     "colorMap": {"1": "#3fb950", "-1": "#f85149", "0": "#484f58"},
                                     "valueMap": {"1": "BULL", "-1": "BEAR", "0": "MIXED"}})
        self._signal_cols.append((f"TMA{sfx}", f"TMA_BUY{sfx}", f"TMA_SELL{sfx}"))

        return self

    def add_market_regime(self) -> "IndicatorEngine":
        """Regime per bar: 1 trend up, -1 trend down, 2 high volatility, 0 range."""
        sfx = self._suffix("MRD_REGIME")
        self._concat(market_regime(self.df), sfx)
        self._indicator_meta.append({"key": "MRD_REGIME" + sfx, "type": "histogram", "pane": 12,
                                     "color": "#8b949e", "label": "Regime", "colorMap": REGIME_COLORS,
                                     "valueMap": {"1": "TREND UP", "-1": "TREND DN", "2": "HIGH VOL", "0": "RANGE"}})
        return self

    def add_volume_delta(self, cum_period: int = 20) -> "IndicatorEngine":
        """OHLCV intrabar buying/selling pressure proxy + rolling cumulative delta."""
        sfx = self._suffix("VDELTA")
        self._concat(volume_delta(self.df, cum_period=cum_period), sfx)
        self._indicator_meta.append({"key": "VDELTA" + sfx, "type": "histogram", "pane": 13,
                                     "color": "#34d399", "colorMode": "sign", "label": "Vol Delta",
                                     "levels": [{"value": 0, "color": "#8b949e"}]})
        self._indicator_meta.append({"key": "VDELTA_CUM" + sfx, "type": "line", "pane": 13,
                                     "color": "#38bdf8", "label": f"Cum Delta {cum_period}"})
        return self

    def add_combo_signals(self, combo: str, anchor: str = "session",
                          params: dict | None = None) -> "IndicatorEngine":
        """BUY/SELL confluence markers for one combo preset (scatter, pane 0)."""
        name = combo.upper()
        sfx = self._suffix(f"SIG_{name}_BUY")
        self._concat(combo_signals(self.df, combo, anchor=anchor, params=params), sfx)
        self._indicator_meta.append({"key": f"SIG_{name}_BUY{sfx}",  "type": "scatter", "pane": 0,
                                     "color": "#3fb950", "label": name})
        self._indicator_meta.append({"key": f"SIG_{name}_SELL{sfx}", "type": "scatter", "pane": 0,
                                     "color": "#f85149", "label": name})
        self._signal_cols.append((name + sfx, f"SIG_{name}_BUY{sfx}", f"SIG_{name}_SELL{sfx}"))
        return self

    # ── Scorecard / trimming ──────────────────────────────────────────────────

    def signal_stats(self, horizon: int = 10, last: int | None = None,
                     cost_bps: float = 10.0) -> dict:
        """In-sample scorecard per combo on the chart (see signal_stats.py).
        Call before tail(): the forward bars and the ATR warm-up are needed."""
        return {label: score_markers(self.df, self.df[buy].notna(), self.df[sell].notna(),
                                     horizon=horizon, last=last, cost_bps=cost_bps)
                for label, buy, sell in self._signal_cols}

    def tail(self, n: int) -> "IndicatorEngine":
        """Keep the last n rows: indicators are computed on extra warm-up bars,
        then trimmed so only the requested window is sent."""
        self.df = self.df.tail(n)
        return self

    # ── Generic passthrough ───────────────────────────────────────────────────

    def add(self, indicator: str, pane: int = 0, color: str = "#94a3b8", **kwargs) -> "IndicatorEngine":
        """Attach any pandas-ta indicator by name."""
        fn = getattr(ta, indicator, None)
        if fn is None:
            raise ValueError(f"Unknown pandas-ta indicator: {indicator}")
        result = fn(self.df["close"], **kwargs)
        if isinstance(result, pd.DataFrame):
            for col in result.columns:
                self.df[col] = result[col]
                self._indicator_meta.append({"key": col, "type": "line", "pane": pane,
                                             "color": color, "label": col})
        else:
            col = indicator.upper()
            self.df[col] = result
            self._indicator_meta.append({"key": col, "type": "line", "pane": pane,
                                         "color": color, "label": col})
        return self

    # ── Serialization ─────────────────────────────────────────────────────────

    def serialize(self) -> dict:
        df = self.df.copy()
        float_cols = df.select_dtypes(include="floating").columns
        if len(float_cols):
            df[float_cols] = df[float_cols].replace([np.inf, -np.inf], np.nan)
        df = df.reset_index()

        # Normalise timestamp to Unix seconds (int)
        # pandas 3.x stores DatetimeTZDtype as datetime64[s] (not ns),
        # so .astype(int64) or .view(int64) return seconds, not nanoseconds.
        # Epoch subtraction via total_seconds() is resolution-agnostic.
        _epoch = pd.Timestamp("1970-01-01", tz="UTC")

        def _to_unix(series: pd.Series) -> pd.Series:
            dt = pd.to_datetime(series, utc=True)
            return (dt - _epoch).dt.total_seconds().astype("int64")

        for ts_col in ("timestamp", "index"):
            if ts_col in df.columns:
                df["time"] = _to_unix(df[ts_col])
                break
        # Drop the raw datetime columns: jsonify would otherwise send each one
        # as an HTTP-date string, and NaT can't be serialised at all.
        df = df.drop(columns=[c for c in ("timestamp", "index") if c in df.columns])

        # Object dtype + to_dict boxes every cell as a native Python type,
        # with NaN replaced by None for JSON.
        clean = df.astype(object).where(df.notna(), None).to_dict(orient="records")

        return {
            "candles":    clean,
            "indicators": self._indicator_meta,
        }

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _suffix(self, base_key: str) -> str:
        """Return "" if base_key is free, otherwise the first free "_N" suffix."""
        if base_key not in self.df.columns:
            return ""
        n = 2
        while f"{base_key}_{n}" in self.df.columns:
            n += 1
        return f"_{n}"

    def _concat(self, result: pd.DataFrame, sfx: str) -> None:
        if sfx:
            result = result.rename(columns=lambda c: c + sfx)
        self.df = pd.concat([self.df, result], axis=1)

    _COLOR_WHEEL = [
        "#38bdf8", "#34d399", "#fb923c", "#a78bfa",
        "#f472b6", "#fbbf24", "#6ee7b7", "#c084fc",
    ]

    def _auto_color(self, key: str) -> str:
        # crc32, not hash(): Python salts str hashes per process, which made
        # line colours change on every server restart.
        return self._COLOR_WHEEL[zlib.crc32(key.encode()) % len(self._COLOR_WHEEL)]
