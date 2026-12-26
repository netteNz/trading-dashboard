import numpy as np
import pandas as pd


def volume_delta(df: pd.DataFrame, cum_period: int = 20) -> pd.DataFrame:
    """
    OHLCV Volume Delta Proxy: estimates intrabar buying vs selling pressure
    from where the close lands within the bar's high-low range.

    Zero-range bars (high == low) produce 0.0 instead of NaN/inf.
    Strictly trailing — no look-ahead.

    Columns added:
        VDELTA     — signed volume delta proxy in [-volume, +volume]
        VDELTA_CUM — rolling cumulative delta over `cum_period` bars
    """
    spread = (df["high"] - df["low"]).astype(float)
    ratio = (
        ((df["close"] - df["low"]) - (df["high"] - df["close"]))
        / spread.replace(0.0, np.nan)
    ).fillna(0.0).clip(-1.0, 1.0)

    vdelta = df["volume"].astype(float) * ratio
    vdelta_cum = vdelta.rolling(cum_period, min_periods=cum_period).sum()

    result = pd.DataFrame(index=df.index)
    result["VDELTA"] = vdelta
    result["VDELTA_CUM"] = vdelta_cum
    return result
