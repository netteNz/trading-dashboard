import json
import os
import subprocess
import sys

from indicators.engine import IndicatorEngine


def test_repeated_indicator_gets_suffixed_columns(daily_bars):
    engine = IndicatorEngine(daily_bars).add_bbands(length=20).add_bbands(length=10)
    keys = [m["key"] for m in engine._indicator_meta]
    assert keys == ["BB_UPPER", "BB_MID", "BB_LOWER", "BB_UPPER_2", "BB_MID_2", "BB_LOWER_2"]
    # The second call must not overwrite the first one's values.
    assert not engine.df["BB_UPPER"].equals(engine.df["BB_UPPER_2"])


def test_bbands_metadata_styling_and_fill(daily_bars):
    engine = IndicatorEngine(daily_bars).add_bbands(length=20, std=2.0)
    by_key = {m["key"]: m for m in engine._indicator_meta}

    assert set(by_key) == {"BB_UPPER", "BB_MID", "BB_LOWER"}
    upper, mid, lower = by_key["BB_UPPER"], by_key["BB_MID"], by_key["BB_LOWER"]

    assert upper["label"] == "BB(20,2) Upper"
    assert mid["label"] == "BB(20,2) Mid"
    assert lower["label"] == "BB(20,2) Lower"

    assert upper["fillTo"] == "BB_LOWER"
    assert upper["fillColor"].startswith("rgba(")
    assert upper["lineWidth"] == 1
    assert upper["lastValueVisible"] is False
    assert "lineStyle" not in upper

    assert mid["lineStyle"] == "dashed"
    assert mid["lineWidth"] == 1.5
    assert mid["lastValueVisible"] is True
    assert mid["color"] != upper["color"]

    assert lower["lineWidth"] == 1
    assert lower["lastValueVisible"] is False
    assert lower["color"] == upper["color"]

    for m, short in ((upper, "U"), (mid, "M"), (lower, "L")):
        assert m["group"] == "BB"
        assert m["groupLabel"] == "BB(20,2)"
        assert m["shortLabel"] == short


def test_multiple_bbands_distinct_palettes_and_labels(daily_bars):
    engine = IndicatorEngine(daily_bars).add_bbands(length=20, std=2.0).add_bbands(length=10, std=1.5)
    by_key = {m["key"]: m for m in engine._indicator_meta}

    u1, m1 = by_key["BB_UPPER"], by_key["BB_MID"]
    u2, m2 = by_key["BB_UPPER_2"], by_key["BB_MID_2"]

    assert u2["fillTo"] == "BB_LOWER_2"
    assert u2["group"] == "BB_2"
    assert u2["groupLabel"] == "BB(10,1.5)"
    assert m2["label"] == "BB(10,1.5) Mid"

    assert u2["color"] != u1["color"]
    assert u2["fillColor"] != u1["fillColor"]
    assert m2["color"] != m1["color"]


def test_repeated_custom_indicator_suffixed(daily_bars):
    engine = (IndicatorEngine(daily_bars)
              .add_vwap_band(anchor="rolling")
              .add_vwap_band(anchor="rolling", period=5))
    assert {"VWAP", "VWAP_2", "VWAP_UPPER_2", "VWAP_LOWER_2"} <= set(engine.df.columns)
    engine = IndicatorEngine(daily_bars).add_triple_ma().add_triple_ma()
    assert {"TMA_BUY", "TMA_BUY_2", "TMA_ALIGN_2"} <= set(engine.df.columns)


def test_auto_color_is_stable_across_processes(daily_bars):
    # hash() is salted per process; run the lookup in a fresh interpreter to prove it isn't used.
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    code = ("import pandas as pd; from indicators.engine import IndicatorEngine; "
            "print(IndicatorEngine(pd.DataFrame())._auto_color('EMA_20'))")
    other = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           check=True, cwd=backend_dir)
    assert other.stdout.strip() == IndicatorEngine(daily_bars)._auto_color("EMA_20")


def test_serialize_shape(daily_bars):
    payload = IndicatorEngine(daily_bars).add_rsi().add_triple_ma().serialize()
    candle = payload["candles"][0]
    assert "timestamp" not in candle and "index" not in candle
    assert isinstance(candle["time"], int)
    assert candle["time"] == int(daily_bars.index[0].timestamp())
    assert candle["RSI_14"] is None                       # warm-up NaN → None
    assert candle["TMA_ALIGN"] is None                    # warm-up masked → None
    assert isinstance(payload["candles"][-1]["RSI_14"], float)
    assert isinstance(payload["candles"][-1]["TMA_ALIGN"], int)
    json.dumps(payload)                                   # plain-JSON serialisable


def test_triple_ma_registers_in_scorecard(daily_bars):
    stats = IndicatorEngine(daily_bars).add_triple_ma().signal_stats(horizon=5)
    assert "TMA" in stats
    assert stats["TMA"]["horizon"] == 5


def test_volume_delta_columns_doji_and_suffix(daily_bars):
    import numpy as np
    df = daily_bars.copy()
    # Force a zero-range doji on the last bar.
    df.iloc[-1, df.columns.get_loc("high")] = df.iloc[-1]["close"]
    df.iloc[-1, df.columns.get_loc("low")] = df.iloc[-1]["close"]

    engine = IndicatorEngine(df).add_volume_delta().add_volume_delta(cum_period=5)
    keys = [m["key"] for m in engine._indicator_meta]
    assert keys == ["VDELTA", "VDELTA_CUM", "VDELTA_2", "VDELTA_CUM_2"]
    assert engine.df["VDELTA"].iloc[-1] == 0.0
    assert np.isfinite(engine.df["VDELTA"]).all()
    assert engine.df["VDELTA_CUM"].iloc[0] != engine.df["VDELTA_CUM"].iloc[0]  # NaN warm-up
    assert np.isfinite(engine.df["VDELTA_CUM"].iloc[-1])


# ── New indicators ────────────────────────────────────────────────────────────

def test_new_indicators_columns_and_suffix(daily_bars):
    engine = (IndicatorEngine(daily_bars)
              .add_adx().add_keltner().add_mfi().add_obv().add_cmf().add_market_regime()
              .add_adx(length=10))
    keys = [m["key"] for m in engine._indicator_meta]
    assert keys == ["ADX_14", "DMP_14", "DMN_14", "KC_UPPER", "KC_MID", "KC_LOWER", "MFI_14",
                    "OBV", "OBV_EMA", "CMF_20", "MRD_REGIME", "ADX_10", "DMP_10", "DMN_10"]
    assert set(keys) <= set(engine.df.columns)
    regime = engine.df["MRD_REGIME"].dropna()
    assert len(regime) and set(regime.unique()) <= {-1.0, 0.0, 1.0, 2.0}


def test_volume_indicators_accept_integer_volume(daily_bars):
    df = daily_bars.copy()
    df["volume"] = df["volume"].astype("int64")
    engine = IndicatorEngine(df).add_obv().add_mfi().add_cmf()
    for col in ("OBV", "OBV_EMA", "MFI_14", "CMF_20"):
        assert engine.df[col].dtype.kind == "f", col
        assert engine.df[col].notna().any(), col


# ── Combo signals ─────────────────────────────────────────────────────────────

def test_combo_signals_never_look_ahead():
    import pandas as pd
    from tests.conftest import make_bars
    from indicators.custom.combo_signals import SIGNAL_RULES, combo_signals

    df = make_bars(pd.date_range("2023-01-02", periods=400, freq="B", tz="UTC"), seed=3)
    cut = 300
    for combo in SIGNAL_RULES:
        full = combo_signals(df, combo, anchor="rolling")
        part = combo_signals(df.iloc[:cut], combo, anchor="rolling")
        pd.testing.assert_frame_equal(full.iloc[:cut], part, obj=combo)
        buy, sell = full.iloc[:, 0], full.iloc[:, 1]
        assert not (buy.notna() & sell.notna()).any(), combo


def test_combo_signals_meta_are_scatter_markers(daily_bars):
    engine = IndicatorEngine(daily_bars).add_combo_signals("ttp", anchor="rolling")
    assert [(m["key"], m["type"], m["pane"]) for m in engine._indicator_meta] == [
        ("SIG_TTP_BUY", "scatter", 0), ("SIG_TTP_SELL", "scatter", 0)]


# ── Audit regression tests ───────────────────────────────────────────────────

def test_bbands_std_parameter_and_population_ddof(daily_bars):
    engine = IndicatorEngine(daily_bars).add_bbands(length=20, std=2.0).add_bbands(length=20, std=1.0).add_bbands(length=20, std=3.0)
    df = engine.df
    valid = df["BB_UPPER"].notna()
    assert valid.any()
    assert (df.loc[valid, "BB_UPPER_3"] > df.loc[valid, "BB_UPPER"]).all()
    assert (df.loc[valid, "BB_UPPER"] > df.loc[valid, "BB_UPPER_2"]).all()

    close = daily_bars["close"]
    expected_upper = close.rolling(20).mean() + 2.0 * close.rolling(20).std(ddof=0)
    import numpy as np
    np.testing.assert_allclose(df.loc[valid, "BB_UPPER"], expected_upper.loc[valid], atol=1e-10)


def test_short_dataframe_never_crashes_engine_or_combos(daily_bars):
    from indicators.custom.combo_signals import SIGNAL_RULES, combo_signals

    short = daily_bars.iloc[:5]
    engine = (
        IndicatorEngine(short)
        .add_ema(20).add_sma(20).add_bbands(20).add_rsi(14).add_macd()
        .add_atr(14).add_stoch().add_adx(14).add_keltner(20).add_mfi(14)
        .add_obv(21).add_cmf(20).add_volume_profile()
        .add_vwap_band(anchor="rolling").add_momentum_oscillator()
        .add_squeeze_momentum().add_triple_ma().add_market_regime().add_volume_delta()
    )
    payload = engine.serialize()
    json.dumps(payload)

    # Single-series outputs that pandas-ta returns None for must stay float NaN, not object None.
    # OBV has no lookback period (only bar 0 is NaN); its EMA(21) and all other period series are all-NaN.
    for col in ("EMA_20", "SMA_20", "RSI_14", "ATR_14", "MFI_14", "CMF_20", "OBV_EMA", "VOL_MA"):
        assert engine.df[col].dtype.kind == "f", col
        assert engine.df[col].isna().all(), col
    assert engine.df["OBV"].dtype.kind == "f"
    assert engine.df["OBV"].iloc[0] != engine.df["OBV"].iloc[0]

    for combo in SIGNAL_RULES:
        out = combo_signals(short, combo, anchor="rolling")
        assert out.isna().all().all(), combo


def test_canonical_mfi_edge_cases():
    import numpy as np
    import pandas as pd
    from indicators.helpers import money_flow_index

    idx = pd.date_range("2025-01-02", periods=25, freq="B", tz="UTC")

    # Flat typical price -> neutral flow (0/0), so MFI is NaN after warm-up (not 0.0).
    flat = pd.Series(100.0, index=idx)
    vol = pd.Series(1000.0, index=idx)
    mfi_flat = money_flow_index(flat, flat, flat, vol, length=14)
    assert mfi_flat.isna().all()

    # Rising prices with zero volume -> NaN (not 0.0, so `osc` never falsely triggers).
    up = pd.Series(100.0 + np.arange(25, dtype=float), index=idx)
    zvol = pd.Series(0.0, index=idx)
    mfi_zvol = money_flow_index(up + 1.0, up - 1.0, up, zvol, length=14)
    assert mfi_zvol.isna().all()

    # Pure uptrend with positive volume -> 100.0; pure downtrend -> 0.0.
    mfi_up = money_flow_index(up + 1.0, up - 1.0, up, vol, length=14)
    assert mfi_up.iloc[:14].isna().all()
    np.testing.assert_allclose(mfi_up.iloc[14:], 100.0)

    down = pd.Series(200.0 - np.arange(25, dtype=float), index=idx)
    mfi_dn = money_flow_index(down + 1.0, down - 1.0, down, vol, length=14)
    assert mfi_dn.iloc[:14].isna().all()
    np.testing.assert_allclose(mfi_dn.iloc[14:], 0.0)


def test_adx_uses_wilder_tvmode_warmup(daily_bars):
    import pandas as pd
    import pandas_ta as ta

    engine = IndicatorEngine(daily_bars).add_adx(length=14)
    expected = ta.adx(daily_bars["high"], daily_bars["low"], daily_bars["close"], length=14, tvmode=True)
    # Wilder/TradingView ADX(14) produces its first value at bar 2*14 - 1 (index 27).
    assert engine.df["ADX_14"].iloc[:27].isna().all()
    pd.testing.assert_series_equal(engine.df["ADX_14"], expected["ADX_14"], check_names=False)


def test_invalid_macd_and_triple_ma_periods_raise_and_warn(daily_bars):
    import pytest
    import app as app_module

    with pytest.raises(ValueError, match="fast < slow"):
        IndicatorEngine(daily_bars).add_macd(fast=26, slow=12)
    with pytest.raises(ValueError, match="fast < mid < slow"):
        IndicatorEngine(daily_bars).add_triple_ma(fast=7, mid=7, slow=20)
    with pytest.raises(ValueError, match="fast < mid < slow"):
        IndicatorEngine(daily_bars).add_triple_ma(fast=20, mid=7, slow=3)

    _, warnings = app_module._build_engine(
        daily_bars,
        [{"fn": "macd", "kwargs": {"fast": 26, "slow": 12}},
         {"fn": "tma", "kwargs": {"fast": 7, "mid": 7, "slow": 20}}],
        "1Day",
    )
    assert any("macd" in w for w in warnings)
    assert any("tma" in w for w in warnings)


def test_volume_delta_preserves_nan_and_clips_negative_volume(daily_bars):
    import numpy as np

    df = daily_bars.copy()
    df.iloc[0, df.columns.get_loc("close")] = np.nan
    df.iloc[1, df.columns.get_loc("volume")] = -500.0
    engine = IndicatorEngine(df).add_volume_delta(cum_period=5)
    assert np.isnan(engine.df["VDELTA"].iloc[0])
    assert engine.df["VDELTA"].iloc[1] == 0.0


def test_keltner_and_vwap_band_fill_and_group_metadata(daily_bars):
    engine = IndicatorEngine(daily_bars).add_keltner(length=20, scalar=1.5).add_vwap_band(anchor="rolling", period=20)
    by_key = {m["key"]: m for m in engine._indicator_meta}

    kc_u, kc_m, kc_l = by_key["KC_UPPER"], by_key["KC_MID"], by_key["KC_LOWER"]
    assert kc_u["fillTo"] == "KC_LOWER"
    assert kc_u["fillColor"].startswith("rgba(")
    assert kc_u["lastValueVisible"] is False
    assert kc_u["group"] == "KC"
    assert kc_u["groupLabel"] == "KC(20,1.5)"
    assert kc_m["lastValueVisible"] is True
    assert kc_l["lastValueVisible"] is False

    vw_m, vw_u, vw_l = by_key["VWAP"], by_key["VWAP_UPPER"], by_key["VWAP_LOWER"]
    assert vw_m["label"] == "VWAP (20)"
    assert vw_m["lastValueVisible"] is True
    assert vw_u["fillTo"] == "VWAP_LOWER"
    assert vw_u["fillColor"].startswith("rgba(")
    assert vw_u["lastValueVisible"] is False
    assert vw_u["group"] == "VWAP"
    assert vw_l["lastValueVisible"] is False


# ── Phase 3: BB %B, Bandwidth, squeeze params ────────────────────────────────

def test_bb_percent_b_and_bandwidth_columns_flat_and_short(daily_bars):
    import numpy as np

    engine = (
        IndicatorEngine(daily_bars)
        .add_bbands(length=20, std=2.0)
        .add_bb_percent_b(length=20, std=2.0)
        .add_bb_bandwidth(length=20, std=2.0, sqz_window=30)
        .add_bb_bandwidth(length=10, std=1.5, sqz_window=20)
    )
    by_key = {m["key"]: m for m in engine._indicator_meta}
    assert by_key["BBP"]["pane"] == 14
    assert by_key["BBW"]["pane"] == 15
    assert by_key["BBW_SQZ"]["pane"] == 15
    assert {"BBW_2", "BBW_SQZ_2"} <= set(by_key)

    df = engine.df
    valid = df["BB_UPPER"].notna()
    expected_bbp = (df["close"] - df["BB_LOWER"]) / (df["BB_UPPER"] - df["BB_LOWER"])
    expected_bbw = (df["BB_UPPER"] - df["BB_LOWER"]) / df["BB_MID"] * 100.0
    np.testing.assert_allclose(df.loc[valid, "BBP"], expected_bbp.loc[valid], atol=1e-10)
    np.testing.assert_allclose(df.loc[valid, "BBW"], expected_bbw.loc[valid], atol=1e-10)

    expected_sqz = expected_bbw.rolling(30, min_periods=30).quantile(0.20)
    sv = expected_sqz.notna()
    np.testing.assert_allclose(df.loc[sv, "BBW_SQZ"], expected_sqz.loc[sv], atol=1e-10)

    # Flat prices -> zero-width band: BBP must be NaN (not 1.0), BBW must be 0.0.
    import pandas as pd
    idx = pd.date_range("2025-01-02", periods=30, freq="B", tz="UTC")
    flat = pd.DataFrame({"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0, "volume": 1000.0}, index=idx)
    fe = IndicatorEngine(flat).add_bb_percent_b(20, 2.0).add_bb_bandwidth(20, 2.0, sqz_window=10)
    assert fe.df["BBP"].isna().all()
    assert (fe.df["BBW"].dropna() == 0.0).all()

    # Short 5-bar frame never crashes and stays float NaN.
    short = daily_bars.iloc[:5]
    se = IndicatorEngine(short).add_bb_percent_b(20, 2.0).add_bb_bandwidth(20, 2.0, sqz_window=30)
    assert se.df["BBP"].dtype.kind == "f" and se.df["BBP"].isna().all()
    assert se.df["BBW"].dtype.kind == "f" and se.df["BBW"].isna().all()


def test_squeeze_momentum_accepts_custom_bb_kc_params(daily_bars):
    e1 = IndicatorEngine(daily_bars).add_squeeze_momentum()
    e2 = IndicatorEngine(daily_bars).add_squeeze_momentum(bb_period=10, bb_mult=1.5, kc_period=15, kc_mult=2.0)
    assert not e1.df["SQZ_VAL"].equals(e2.df["SQZ_VAL"])
