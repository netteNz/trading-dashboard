"""Shared helpers and canonical indicator primitives used across engine & combos."""
import numpy as np
import pandas as pd


def safe_series(s: pd.Series | None, index: pd.Index) -> pd.Series:
    """Return `s`, or an all-NaN float Series on `index` when pandas-ta returns None."""
    if s is None:
        return pd.Series(np.nan, index=index, dtype=float)
    return s


def safe_pick(frame: pd.DataFrame | None, prefix: str, index: pd.Index) -> pd.Series:
    """Return the first column matching `prefix`, or an all-NaN float Series if missing."""
    if frame is None:
        return pd.Series(np.nan, index=index, dtype=float)
    for col in frame.columns:
        if col.startswith(prefix):
            return frame[col]
    return pd.Series(np.nan, index=index, dtype=float)


def money_flow_index(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
    length: int = 14,
) -> pd.Series:
    """
    Canonical Quong & Soudack / TradingView Money Flow Index (0–100).

    Differs from pandas-ta's `ta.mfi` in two ways:
    - Flat typical price (`tp == prev_tp`) is neutral (0 flow), not negative flow.
    - Zero-volume or completely flat-TP windows yield NaN instead of 0.0.
    """
    tp = (high.astype(float) + low.astype(float) + close.astype(float)) / 3.0
    vol = volume.astype(float).clip(lower=0.0)
    rmf = tp * vol
    diff = tp.diff()

    valid = tp.notna() & vol.notna()
    pos = rmf.where(diff > 0, 0.0).where(valid)
    neg = rmf.where(diff < 0, 0.0).where(valid)

    pos_sum = pos.rolling(length, min_periods=length).sum()
    neg_sum = neg.rolling(length, min_periods=length).sum()
    total = pos_sum + neg_sum

    mfi = 100.0 * pos_sum / total.replace(0.0, np.nan)
    # Bar 0 has no prior typical price for diff(); mask through bar `length - 1`.
    mfi.iloc[:length] = np.nan
    return mfi.astype(float)
