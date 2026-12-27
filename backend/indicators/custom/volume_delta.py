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
    vol = df["volume"].astype(float).clip(lower=0.0)
    valid = df["high"].notna() & df["low"].notna() & df["close"].notna() & vol.notna()
    spread = (df["high"] - df["low"]).astype(float)
    raw_ratio = ((df["close"] - df["low"]) - (df["high"] - df["close"])) / spread.replace(0.0, np.nan)
    # Zero-range valid doji bars yield 0.0; missing OHLCV bars stay NaN.
    ratio = raw_ratio.where(spread != 0.0, 0.0).clip(-1.0, 1.0).where(valid)

    vdelta = vol * ratio
    vdelta_cum = vdelta.rolling(cum_period, min_periods=cum_period).sum()

    result = pd.DataFrame(index=df.index)
    result["VDELTA"] = vdelta
    result["VDELTA_CUM"] = vdelta_cum
    return result
