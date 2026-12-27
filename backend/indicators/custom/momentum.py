import pandas as pd
import numpy as np
import pandas_ta as ta


def momentum_oscillator(df: pd.DataFrame, period: int = 14, smooth: int = 3) -> pd.DataFrame:
    """
    Custom momentum oscillator: RSI-core with a signal line and histogram.

    Columns added:
        MOM_OSC      — raw oscillator (0–100)
        MOM_SIGNAL   — EMA smoothed signal line
        MOM_HIST     — oscillator minus signal (histogram)
    """
    delta = df["close"].diff()
    gain  = delta.clip(lower=0).ewm(span=period, adjust=False).mean()
    loss  = (-delta.clip(upper=0)).ewm(span=period, adjust=False).mean()

    total = gain + loss
    # Equivalent to 100 - 100/(1 + gain/loss), but handles loss==0 -> 100 and
    # flat gain==loss==0 -> 50 without NaN/inf. Preserves NaN on bar 0.
    osc = (100.0 * gain / total.replace(0.0, np.nan)).where(total != 0.0, 50.0)
    osc = osc.where(gain.notna())

    signal = osc.ewm(span=smooth, adjust=False).mean()

    result = pd.DataFrame(index=df.index)
    result["MOM_OSC"]    = osc
    result["MOM_SIGNAL"] = signal
    result["MOM_HIST"]   = osc - signal
    return result


def squeeze_momentum(df: pd.DataFrame, bb_period: int = 20, kc_period: int = 20,
                     bb_mult: float = 2.0, kc_mult: float = 1.5) -> pd.DataFrame:
    """
    Lazybear Squeeze Momentum indicator.

    Columns added:
        SQZ_VAL    — momentum value (histogram)
        SQZ_ON     — 1.0 when squeeze is active (BB inside KC), else 0.0
    """
    close = df["close"]
    high  = df["high"]
    low   = df["low"]

    # Bollinger Bands (ddof=0 matches engine.add_bbands / TradingView population std)
    bb_mid   = close.rolling(bb_period).mean()
    bb_std   = close.rolling(bb_period).std(ddof=0)
    bb_upper = bb_mid + bb_mult * bb_std
    bb_lower = bb_mid - bb_mult * bb_std

    # Keltner Channels via ta.kc (matches engine.add_keltner / ksqz chart overlay)
    kc_df = ta.kc(high, low, close, length=kc_period, scalar=kc_mult)
    if kc_df is not None and len(kc_df.columns):
        kc_upper = kc_df[[c for c in kc_df.columns if c.startswith("KCU")][0]]
        kc_lower = kc_df[[c for c in kc_df.columns if c.startswith("KCL")][0]]
    else:
        kc_upper = pd.Series(np.nan, index=df.index)
        kc_lower = pd.Series(np.nan, index=df.index)

    # Squeeze condition (NaN during warm-up rather than false 0.0)
    warm = bb_lower.notna() & kc_lower.notna()
    sqz_on = ((bb_lower > kc_lower) & (bb_upper < kc_upper)).astype(float).where(warm)

    # Momentum value (linear regression of delta from midline)
    kc_mid       = close.rolling(kc_period).mean()
    highest_high = high.rolling(kc_period).max()
    lowest_low   = low.rolling(kc_period).min()
    mid          = (highest_high + lowest_low) / 2
    delta_val    = close - ((mid + kc_mid) / 2)

    mom_val = ta.linreg(delta_val, length=kc_period)
    if mom_val is None:
        mom_val = pd.Series(np.nan, index=df.index)

    result = pd.DataFrame(index=df.index)
    result["SQZ_VAL"] = mom_val
    result["SQZ_ON"]  = sqz_on
    return result
