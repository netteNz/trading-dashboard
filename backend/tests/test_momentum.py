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
