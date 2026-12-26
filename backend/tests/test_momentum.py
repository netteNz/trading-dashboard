import numpy as np
import pandas as pd
import pytest

from indicators.custom.momentum import momentum_oscillator


def _df_from_closes(closes):
    idx = pd.date_range("2025-01-02", periods=len(closes), freq="B", tz="UTC")
    c = pd.Series(closes, index=idx, dtype=float)
    return pd.DataFrame({"open": c, "high": c + 0.5, "low": c - 0.5, "close": c, "volume": 1000.0}, index=idx)


def test_momentum_oscillator_pure_uptrend_is_100():
    df = _df_from_closes(100.0 + np.arange(30, dtype=float))
    out = momentum_oscillator(df, period=14, smooth=3)
    assert np.isnan(out["MOM_OSC"].iloc[0])
    np.testing.assert_allclose(out["MOM_OSC"].iloc[1:], 100.0)
    np.testing.assert_allclose(out["MOM_SIGNAL"].iloc[1:], 100.0)
    np.testing.assert_allclose(out["MOM_HIST"].iloc[1:], 0.0, atol=1e-12)


def test_momentum_oscillator_pure_downtrend_is_0():
    df = _df_from_closes(200.0 - np.arange(30, dtype=float))
    out = momentum_oscillator(df, period=14, smooth=3)
    assert np.isnan(out["MOM_OSC"].iloc[0])
    np.testing.assert_allclose(out["MOM_OSC"].iloc[1:], 0.0)
    np.testing.assert_allclose(out["MOM_SIGNAL"].iloc[1:], 0.0)
    np.testing.assert_allclose(out["MOM_HIST"].iloc[1:], 0.0, atol=1e-12)


def test_momentum_oscillator_flat_is_50():
    df = _df_from_closes(np.full(30, 100.0))
    out = momentum_oscillator(df, period=14, smooth=3)
    assert np.isnan(out["MOM_OSC"].iloc[0])
    np.testing.assert_allclose(out["MOM_OSC"].iloc[1:], 50.0)
    np.testing.assert_allclose(out["MOM_SIGNAL"].iloc[1:], 50.0)
    np.testing.assert_allclose(out["MOM_HIST"].iloc[1:], 0.0, atol=1e-12)


def test_momentum_oscillator_matches_rs_formula_on_mixed_bars(daily_bars):
    out = momentum_oscillator(daily_bars, period=14, smooth=3)
    delta = daily_bars["close"].diff()
    gain = delta.clip(lower=0).ewm(span=14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(span=14, adjust=False).mean()
    ref = 100.0 - (100.0 / (1.0 + gain / loss))
    valid = gain.notna() & (loss > 0)
    np.testing.assert_allclose(out["MOM_OSC"][valid], ref[valid], atol=1e-12)


def test_squeeze_momentum_matches_chart_bb_and_kc(daily_bars):
    from indicators.custom.momentum import squeeze_momentum
    from indicators.engine import IndicatorEngine

    eng = IndicatorEngine(daily_bars).add_bbands(20, 2.0).add_keltner(20, 1.5).add_squeeze_momentum()
    df = eng.df
    chart_on = (df["BB_LOWER"] > df["KC_LOWER"]) & (df["BB_UPPER"] < df["KC_UPPER"])
    warm = df["BB_LOWER"].notna() & df["KC_LOWER"].notna()
    assert df["SQZ_ON"][~warm].isna().all()
    np.testing.assert_array_equal(df["SQZ_ON"][warm].to_numpy(), chart_on[warm].astype(float).to_numpy())


def test_squeeze_momentum_val_matches_ta_linreg(daily_bars):
    import pandas_ta as ta
    from indicators.custom.momentum import squeeze_momentum

    out = squeeze_momentum(daily_bars)
    close, high, low = daily_bars["close"], daily_bars["high"], daily_bars["low"]
    kc_mid = close.rolling(20).mean()
    mid = (high.rolling(20).max() + low.rolling(20).min()) / 2
    ref = ta.linreg(close - ((mid + kc_mid) / 2), length=20)
    pd.testing.assert_series_equal(out["SQZ_VAL"], ref, check_names=False)
