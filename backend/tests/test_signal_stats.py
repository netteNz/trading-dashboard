import numpy as np
import pandas as pd
import pytest

import app as app_module
from auth import AuthConfig
from indicators.custom.combo_signals import combo_signals
from indicators.custom.signal_stats import score_markers
from tests.conftest import make_bars


def _frame(close) -> pd.DataFrame:
    close = np.asarray(close, dtype=float)
    idx = pd.date_range("2025-01-02", periods=len(close), freq="B", tz="UTC")
    return pd.DataFrame({"open": close, "high": close + 0.5, "low": close - 0.5,
                         "close": close, "volume": 1000.0}, index=idx)


# ── scorecard ─────────────────────────────────────────────────────────────────

@pytest.fixture
def ramp():
    # Flat at 100 for 20 bars, then +0.1 a bar. High-low is always 1 and no gap
    # beats it, so ATR(14) is exactly 1.
    close = [100.0] * 20 + [100 + 0.1 * i for i in range(20)]
    return _frame(close)


def _mask(df, *positions):
    m = pd.Series(False, index=df.index)
    m.iloc[list(positions)] = True
    return m


def test_score_markers_counts_moves_and_drawdown(ramp):
    buy, sell = _mask(ramp, 20, 35), _mask(ramp, 25)
    s = score_markers(ramp, buy, sell, horizon=10)

    assert s["horizon"] == 10
    assert s["cost_bps"] == 10.0
    # Bar 20 → bar 30: 100 → 101 (+1.0% gross, +0.9% net of 10 bps); zero loss -> profit_factor None.
    assert s["buy"] == {
        "n": 1, "open": 1, "hit": 1.0, "median_move_pct": 1.0,
        "median_mae_atr": 0.4, "median_mfe_atr": 1.5,
        "expectancy_pct": 0.9, "profit_factor": None,
    }
    # Sell at 100.5 → 101.5: price rose, a miss; highest high 102.0 → 1.5 ATR against; lowest low 100.1 → 0.4 ATR favorable.
    assert s["sell"]["n"] == 1 and s["sell"]["hit"] == 0.0
    assert s["sell"]["median_move_pct"] == pytest.approx(-1.0, abs=0.01)
    assert s["sell"]["median_mae_atr"] == 1.5
    assert s["sell"]["median_mfe_atr"] == 0.4
    assert s["sell"]["expectancy_pct"] == pytest.approx(-1.1, abs=0.01)
    assert s["sell"]["profit_factor"] == 0.0
    # 30 bars have a full window; closes rose on bars 11–29.
    assert s["base_up"] == pytest.approx(19 / 30, abs=1e-3)


def test_score_markers_only_counts_the_window(ramp):
    buy, sell = _mask(ramp, 20, 35), _mask(ramp, 25)
    s = score_markers(ramp, buy, sell, horizon=10, last=12)     # rows 28–39
    assert s["buy"] == {
        "n": 0, "open": 1, "hit": None, "median_move_pct": None,
        "median_mae_atr": None, "median_mfe_atr": None,
        "expectancy_pct": None, "profit_factor": None,
    }
    assert s["sell"]["n"] == 0 and s["sell"]["open"] == 0
    assert s["base_up"] == 1.0                                  # rows 28, 29


# ── confirmed RSI divergence ──────────────────────────────────────────────────

def _divergence_close():
    up      = list(np.linspace(100, 103, 30))
    crash   = list(np.linspace(102, 90, 5))           # fast drop: deep RSI low at 90
    bounce  = list(np.linspace(91, 96, 8))
    drift   = list(np.linspace(95.5, 89.5, 12))       # slow drift to a lower low: milder RSI
    recover = list(np.linspace(90.5, 95, 8))
    return up + crash + bounce + drift + recover


def test_rdiv_marks_the_confirmation_bar_only():
    close = _divergence_close()
    df = _frame(close)
    p2 = 30 + 5 + 8 + 12 - 1                          # bar of the lower low
    out = combo_signals(df, "rdiv", anchor="rolling")
    buys = np.flatnonzero(out["SIG_RDIV_BUY"].notna().to_numpy())
    assert list(buys) == [p2 + 3]
    assert out["SIG_RDIV_SELL"].isna().all()
    # Nothing is known before the confirmation bar: truncating there drops it.
    early = combo_signals(df.iloc[:p2 + 3], "rdiv", anchor="rolling")
    assert early["SIG_RDIV_BUY"].isna().all()


# ── /api/chart: warm-up and stats ─────────────────────────────────────────────

@pytest.fixture
def long_client(monkeypatch):
    bars = make_bars(pd.date_range("2023-01-02", periods=500, freq="B", tz="UTC"), seed=3)
    requested = []

    def get_bars(symbol, tf, limit=500):
        requested.append(limit)
        return bars.tail(limit)

    monkeypatch.setattr(app_module.ds, "get_bars", get_bars)
    monkeypatch.setitem(app_module.app.config, "AUTH", AuthConfig(disabled=True))
    return app_module.app.test_client(), requested


def test_chart_fetches_warmup_and_trims(long_client):
    client, requested = long_client
    body = client.get("/api/chart/SPY?limit=100&preset=tmt").get_json()
    assert requested == [100 + app_module.WARMUP_BARS]
    assert len(body["candles"]) == 100
    assert body["candles"][0]["SMA_200"] is not None


def test_chart_stats_per_combo(long_client):
    client, _ = long_client
    body = client.get("/api/chart/SPY?limit=200&preset=ttp").get_json()
    ttp = body["stats"]["TTP"]
    assert ttp["horizon"] == app_module.HORIZON_BARS
    marked = sum(c["SIG_TTP_BUY"] is not None for c in body["candles"])
    assert ttp["buy"]["n"] + ttp["buy"]["open"] == marked
    assert client.get("/api/chart/SPY?limit=200&preset=full").get_json()["stats"] == {}


def test_score_markers_clamps_negative_mae_to_zero():
    # Straight uptrend: future lows stay above entry close, so MAE must clamp to 0.0.
    up = _frame([100.0 + 2.0 * i for i in range(40)])
    s = score_markers(up, _mask(up, 15), _mask(up), horizon=5)
    assert s["buy"]["n"] == 1
    assert s["buy"]["median_mae_atr"] == 0.0
    assert s["buy"]["median_mfe_atr"] > 0.0


def test_rdiv_handles_flat_double_bar_low_tie():
    close = _divergence_close()
    p2 = 30 + 5 + 8 + 12 - 1
    # Duplicate the exact second swing low so two adjacent bars tie at the trough.
    tied = close[:p2 + 1] + [close[p2]] + close[p2 + 1:]
    df = _frame(tied)
    out = combo_signals(df, "rdiv", anchor="rolling")
    buys = np.flatnonzero(out["SIG_RDIV_BUY"].notna().to_numpy())
    assert list(buys) == [p2 + 3]


def test_chart_custom_horizon_and_bad_horizon(long_client):
    client, _ = long_client
    res = client.get("/api/chart/SPY?limit=200&preset=ttp&horizon=20")
    assert res.status_code == 200
    assert res.get_json()["stats"]["TTP"]["horizon"] == 20

    bad = client.get("/api/chart/SPY?limit=200&preset=ttp&horizon=abc")
    assert bad.status_code == 400
    assert "horizon" in bad.get_json()["error"]


def test_score_markers_handles_short_df_and_flat_atr():
    short = _frame([100.0 + i for i in range(8)])
    s_short = score_markers(short, _mask(short, 1), _mask(short), horizon=3)
    assert s_short["buy"]["n"] == 1
    assert s_short["buy"]["median_mae_atr"] is None
    assert s_short["buy"]["median_mfe_atr"] is None

    # Exact zero-range flat bars for 30 bars (pandas-ta ATR returns ~2.2e-16 epsilon floor).
    idx = pd.date_range("2025-01-02", periods=35, freq="B", tz="UTC")
    close = np.array([100.0] * 30 + [101.0, 102.0, 103.0, 104.0, 105.0])
    flat = pd.DataFrame({
        "open": close, "high": close, "low": close, "close": close, "volume": 1000.0,
    }, index=idx)
    s_flat = score_markers(flat, _mask(flat, 28), _mask(flat), horizon=5)
    assert s_flat["buy"]["n"] == 1
    assert s_flat["buy"]["median_mae_atr"] is None
    assert s_flat["buy"]["median_mfe_atr"] is None


def test_score_markers_expectancy_profit_factor_and_cost_bps():
    # Two buy signals with horizon=1: +4.0% (100->104) and -2.0% (100->98).
    closes = [100.0, 104.0, 100.0, 98.0, 100.0]
    df = _frame(closes)
    buy = _mask(df, 0, 2)
    sell = _mask(df)

    gross = score_markers(df, buy, sell, horizon=1, cost_bps=0.0)
    assert gross["cost_bps"] == 0.0
    assert gross["buy"]["expectancy_pct"] == 1.0        # (4 + -2) / 2
    assert gross["buy"]["profit_factor"] == 2.0         # 4 / 2

    net = score_markers(df, buy, sell, horizon=1, cost_bps=25.0)
    assert net["cost_bps"] == 25.0
    assert net["buy"]["expectancy_pct"] == 0.75         # (3.75 + -2.25) / 2
    assert net["buy"]["profit_factor"] == pytest.approx(3.75 / 2.25, abs=0.01)


def test_chart_custom_cost_bps_and_bad_cost_bps(long_client):
    client, _ = long_client
    res = client.get("/api/chart/SPY?limit=200&preset=ttp&cost_bps=25")
    assert res.status_code == 200
    assert res.get_json()["stats"]["TTP"]["cost_bps"] == 25.0

    bad = client.get("/api/chart/SPY?limit=200&preset=ttp&cost_bps=abc")
    assert bad.status_code == 400
    assert "cost_bps" in bad.get_json()["error"]
