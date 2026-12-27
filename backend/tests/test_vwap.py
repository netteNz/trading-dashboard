import numpy as np
import pytest

from indicators.custom.vwap_band import vwap_band


def _tp(df):
    return (df["high"] + df["low"] + df["close"]) / 3


def test_session_vwap_resets_each_session(intraday_bars):
    out = vwap_band(intraday_bars, anchor="session")
    tp = _tp(intraday_bars)
    day2 = intraday_bars.index.normalize() == intraday_bars.index[-1].normalize()
    first_of_day2 = intraday_bars.index[day2][0]
    # First bar of each session: VWAP is just that bar's typical price.
    assert out["VWAP"].iloc[0] == pytest.approx(tp.iloc[0])
    assert out.loc[first_of_day2, "VWAP"] == pytest.approx(tp.loc[first_of_day2])
    # Later bars are a cumulative blend, not the bar's own typical price.
    assert out["VWAP"].iloc[10] != pytest.approx(tp.iloc[10])


def test_session_vwap_collapses_on_daily_bars(daily_bars):
    # The regression the rolling anchor exists to avoid.
    out = vwap_band(daily_bars, anchor="session")
    np.testing.assert_allclose(out["VWAP"], _tp(daily_bars))


def test_rolling_vwap_on_daily_bars(daily_bars):
    out = vwap_band(daily_bars, anchor="rolling", period=20)
    tp = _tp(daily_bars)
    assert not np.allclose(out["VWAP"].iloc[20:], tp.iloc[20:])
    vol = daily_bars["volume"]
    expected = (tp * vol).iloc[-20:].sum() / vol.iloc[-20:].sum()
    assert out["VWAP"].iloc[-1] == pytest.approx(expected)
    assert (out["VWAP_UPPER"].iloc[1:] >= out["VWAP"].iloc[1:]).all()


def test_bad_anchor_rejected(daily_bars):
    with pytest.raises(ValueError):
        vwap_band(daily_bars, anchor="weekly")


def test_session_vwap_bands_reset_at_session_open(intraday_bars):
    out = vwap_band(intraday_bars, std_mult=2.0, anchor="session")
    tp = _tp(intraday_bars)
    day2 = intraday_bars.index.normalize() == intraday_bars.index[-1].normalize()
    first_of_day2 = intraday_bars.index[day2][0]
    for ts in (intraday_bars.index[0], first_of_day2):
        assert out.loc[ts, "VWAP"] == pytest.approx(tp.loc[ts])
        assert out.loc[ts, "VWAP_UPPER"] == pytest.approx(tp.loc[ts])
        assert out.loc[ts, "VWAP_LOWER"] == pytest.approx(tp.loc[ts])


def test_session_vwap_band_matches_weighted_std():
    import pandas as pd

    idx = pd.date_range("2025-01-06 14:30", periods=6, freq="5min", tz="UTC")
    # High-price BTC scale (~100,000) with unequal volumes to verify cancellation safety.
    tp_vals = np.array([100000.0, 100120.0, 99850.0, 100400.0, 100250.0, 100600.0])
    vol = np.array([1.0, 10.0, 2.0, 50.0, 5.0, 20.0])
    df = pd.DataFrame({
        "open": tp_vals, "high": tp_vals + 10.0, "low": tp_vals - 10.0,
        "close": tp_vals, "volume": vol,
    }, index=idx)

    out = vwap_band(df, std_mult=2.0, anchor="session")
    for i in range(len(df)):
        w = vol[:i + 1]
        x = tp_vals[:i + 1]
        vw = np.sum(w * x) / np.sum(w)
        sd = np.sqrt(np.sum(w * (x - vw) ** 2) / np.sum(w))
        assert out["VWAP"].iloc[i] == pytest.approx(vw, abs=1e-6)
        assert out["VWAP_UPPER"].iloc[i] == pytest.approx(vw + 2.0 * sd, abs=1e-6)
        assert out["VWAP_LOWER"].iloc[i] == pytest.approx(vw - 2.0 * sd, abs=1e-6)


def test_rolling_vwap_band_matches_weighted_std(daily_bars):
    period = 20
    std_mult = 2.0
    out = vwap_band(daily_bars, std_mult=std_mult, period=period, anchor="rolling")
    tp = _tp(daily_bars).iloc[-period:].to_numpy(dtype=float)
    vol = daily_bars["volume"].iloc[-period:].to_numpy(dtype=float)
    vw = np.sum(vol * tp) / np.sum(vol)
    sd = np.sqrt(np.sum(vol * (tp - vw) ** 2) / np.sum(vol))
    assert out["VWAP"].iloc[-1] == pytest.approx(vw, abs=1e-8)
    assert out["VWAP_UPPER"].iloc[-1] == pytest.approx(vw + std_mult * sd, abs=1e-8)
    assert out["VWAP_LOWER"].iloc[-1] == pytest.approx(vw - std_mult * sd, abs=1e-8)


def test_vwap_zero_volume_bars_produce_nan_not_inf():
    import pandas as pd

    idx = pd.date_range("2025-01-06 14:30", periods=4, freq="5min", tz="UTC")
    df = pd.DataFrame({
        "open": [10.0] * 4, "high": [11.0] * 4, "low": [9.0] * 4,
        "close": [10.0] * 4, "volume": [0.0] * 4,
    }, index=idx)
    for anchor in ("session", "utc", "rolling"):
        out = vwap_band(df, anchor=anchor)
        assert out.isna().all().all(), anchor
        assert not np.isinf(out.to_numpy(dtype=float)).any(), anchor


def test_rolling_vwap_ignores_leading_nan(daily_bars):
    df = daily_bars.copy()
    df.iloc[0, df.columns.get_loc("close")] = np.nan
    out = vwap_band(df, anchor="rolling", period=20)
    assert np.isnan(out["VWAP"].iloc[0])
    assert np.isfinite(out["VWAP"].iloc[1:]).all()
    assert np.isfinite(out["VWAP_UPPER"].iloc[1:]).all()
    assert np.isfinite(out["VWAP_LOWER"].iloc[1:]).all()
