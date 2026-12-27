import pandas as pd
import numpy as np

ANCHORS = ("session", "utc", "rolling")


def vwap_band(df: pd.DataFrame, std_mult: float = 2.0, period: int = 20,
              anchor: str = "session") -> pd.DataFrame:
    """
    VWAP with dynamic standard-deviation bands.

    anchor="session" — resets at the start of each trading session (US calendar
        day). Correct for intraday bars; a running cumsum across the whole
        fetched history would drift further from price the more days are loaded.
    anchor="utc" — resets at 00:00 UTC, the daily open for 24/7 crypto markets.
    anchor="rolling" — volume-weighted mean of the last `period` bars. Used for
        daily/weekly bars, where each session is a single bar and a
        session-anchored VWAP would collapse onto the bar's typical price.

    Columns added:
        VWAP        — volume-weighted average price
        VWAP_UPPER  — VWAP + std_mult * volume-weighted std around VWAP
        VWAP_LOWER  — VWAP - std_mult * volume-weighted std around VWAP
    """
    if anchor not in ANCHORS:
        raise ValueError(f"anchor must be one of {ANCHORS}, got {anchor!r}")

    tp = (df["high"] + df["low"] + df["close"]) / 3.0
    vol = df["volume"].astype(float).clip(lower=0.0)

    # Shift tp by a causal origin `c` so sum(v * d^2) avoids float64 cancellation
    # on high-priced assets (e.g. BTC-USD ~100k) while staying prefix-invariant.
    if anchor == "rolling":
        valid_tp = tp.dropna()
        c = float(valid_tp.iloc[0]) if len(valid_tp) else 0.0
        d = tp - c
        vol_sum = vol.rolling(window=period, min_periods=1).sum().replace(0.0, np.nan)
        mean_d = (d * vol).rolling(window=period, min_periods=1).sum() / vol_sum
        mean_d2 = (d * d * vol).rolling(window=period, min_periods=1).sum() / vol_sum
        vwap = c + mean_d
        vwap_std = np.sqrt((mean_d2 - mean_d * mean_d).clip(lower=0.0))
    else:
        idx = pd.DatetimeIndex(df.index)
        # Data is stored in UTC; convert to US market time before taking the
        # session date so the boundary falls at US midnight, not UTC midnight
        # (matters for any pre/post-market bars that cross the UTC day rollover).
        if idx.tz is not None:
            tz = "UTC" if anchor == "utc" else "America/New_York"
            idx = idx.tz_convert(tz).tz_localize(None)
        session = idx.normalize()

        c = tp.groupby(session).transform("first")
        d = tp - c
        cum_vol = vol.groupby(session).cumsum().replace(0.0, np.nan)
        mean_d = (d * vol).groupby(session).cumsum() / cum_vol
        mean_d2 = (d * d * vol).groupby(session).cumsum() / cum_vol
        vwap = c + mean_d
        vwap_std = np.sqrt((mean_d2 - mean_d * mean_d).clip(lower=0.0))

    result = pd.DataFrame(index=df.index)
    result["VWAP"]       = vwap
    result["VWAP_UPPER"] = vwap + std_mult * vwap_std
    result["VWAP_LOWER"] = vwap - std_mult * vwap_std
    return result
