"""
BUY/SELL confluence markers for the combo presets.

Each rule rebuilds its own inputs from OHLCV, so markers don't depend on which
lines happen to be on the chart. A marker sits on the bar where the rule turns
true (not on every bar while it stays true). Only trailing data is used — every
shift is positive — so a marker never moves once its bar has closed.
"""
import pandas as pd
import pandas_ta as ta

from indicators.helpers import money_flow_index, safe_pick, safe_series
from indicators.custom.momentum import squeeze_momentum
from indicators.custom.vwap_band import vwap_band


# ── helpers ───────────────────────────────────────────────────────────────────

def _onset(cond: pd.Series) -> pd.Series:
    cond = cond.fillna(False).astype(bool)
    return cond & ~cond.shift(1, fill_value=False)


def _cross_above(s: pd.Series, level) -> pd.Series:
    return (s > level) & (s.shift(1) <= (level.shift(1) if isinstance(level, pd.Series) else level))


def _cross_below(s: pd.Series, level) -> pd.Series:
    return (s < level) & (s.shift(1) >= (level.shift(1) if isinstance(level, pd.Series) else level))


def _ema(s: pd.Series, length: int) -> pd.Series:
    return safe_series(ta.ema(s, length), s.index)


def _sma(s: pd.Series, length: int) -> pd.Series:
    return safe_series(ta.sma(s, length), s.index)


def _rsi(s: pd.Series, length: int = 14) -> pd.Series:
    return safe_series(ta.rsi(s, length), s.index)


def _atr(df: pd.DataFrame, length: int = 14) -> pd.Series:
    return safe_series(ta.atr(df["high"], df["low"], df["close"], length), df.index)


def _adx(df, length=14):
    return safe_pick(
        ta.adx(df["high"], df["low"], df["close"], length=length, tvmode=True),
        "ADX_", df.index,
    )


def _macd_hist(close):
    return safe_pick(ta.macd(close), "MACDh", close.index)


def _bbands(close, length=20, std=2.0):
    bb = ta.bbands(close, length=length, lower_std=std, upper_std=std, ddof=0)
    return safe_pick(bb, "BBL", close.index), safe_pick(bb, "BBU", close.index)


def _obv(df: pd.DataFrame) -> pd.Series:
    return safe_series(ta.obv(df["close"], _vol_float(df)), df.index)


def _cmf(df: pd.DataFrame, length: int = 20) -> pd.Series:
    return safe_series(
        ta.cmf(df["high"], df["low"], df["close"], _vol_float(df), length=length),
        df.index,
    )


def _stoch_k(df: pd.DataFrame) -> pd.Series:
    return safe_pick(ta.stoch(df["high"], df["low"], df["close"]), "STOCHk", df.index)


def _vol_float(df):
    return df["volume"].astype(float)


# ── rules: each returns (buy, sell) boolean Series ───────────────────────────

def _ttp(df, **_):
    c = df["close"]
    e9, e21, e55 = _ema(c, 9), _ema(c, 21), _ema(c, 55)
    rsi = _rsi(c, 14)
    buy  = (e9 > e21) & (e21 > e55) & _cross_above(rsi, 50)
    sell = (e9 < e21) & (e21 < e55) & _cross_below(rsi, 50)
    return buy, sell


def _tsf(df, **_):
    c = df["close"]
    e20, e50 = _ema(c, 20), _ema(c, 50)
    adx, hist = _adx(df), _macd_hist(c)
    buy  = (e20 > e50) & (adx > 25) & _cross_above(hist, 0)
    sell = (e20 < e50) & (adx > 25) & _cross_below(hist, 0)
    return buy, sell


def _ksqz(df, **_):
    sq = squeeze_momentum(df)
    fired = (sq["SQZ_ON"] == 0) & (sq["SQZ_ON"].shift(1) == 1)
    return fired & (sq["SQZ_VAL"] > 0), fired & (sq["SQZ_VAL"] < 0)


def _bbrsi(df, **_):
    c = df["close"]
    lower, upper = _bbands(c)
    rsi = _rsi(c, 14)
    vol = _vol_float(df)
    spike = vol > 1.5 * vol.rolling(20).mean()
    # Setup on the prior bar, confirmation when this bar closes back inside the band.
    buy  = ((c.shift(1) < lower.shift(1)) & (rsi.shift(1) < 35) & spike.shift(1, fill_value=False)
            & (c > lower))
    sell = ((c.shift(1) > upper.shift(1)) & (rsi.shift(1) > 65) & spike.shift(1, fill_value=False)
            & (c < upper))
    return buy, sell


def _osc(df, **_):
    c = df["close"]
    lower, upper = _bbands(c)
    rsi = _rsi(c, 14)
    mfi = money_flow_index(df["high"], df["low"], c, _vol_float(df), length=14)
    return (rsi < 30) & (mfi < 20) & (c <= lower), (rsi > 70) & (mfi > 80) & (c >= upper)


def _tmt(df, **_):
    c = df["close"]
    s50, s100, s200 = _sma(c, 50), _sma(c, 100), _sma(c, 200)
    hist, rsi = _macd_hist(c), _rsi(c, 14)
    buy  = (s50 > s100) & (s100 > s200) & (hist > 0) & rsi.between(40, 65)
    sell = (s50 < s100) & (s100 < s200) & (hist < 0) & rsi.between(35, 60)
    return buy, sell


def _wvs(df, **_):
    obv = _obv(df)
    obv_ema = _ema(obv, 21)
    cmf = _cmf(df, length=20)
    return (_cross_above(cmf, 0) & (obv > obv_ema)), (_cross_below(cmf, 0) & (obv < obv_ema))


def _vrb(df, anchor="session", **_):
    vw = vwap_band(df, anchor=anchor)
    has_band = vw["VWAP_UPPER"] > vw["VWAP_LOWER"]
    k = _stoch_k(df)
    atr = _atr(df, 14)
    calm = atr < atr.rolling(20).mean()
    buy  = has_band & (df["low"]  <= vw["VWAP_LOWER"]) & (k < 20) & calm
    sell = has_band & (df["high"] >= vw["VWAP_UPPER"]) & (k > 80) & calm
    return buy, sell


def _mburst(df, **_):
    c = df["close"]
    e9, e21 = _ema(c, 9), _ema(c, 21)
    sq = squeeze_momentum(df)["SQZ_VAL"]
    vol = _vol_float(df)
    active = vol > vol.rolling(20).mean()
    buy  = (e9 > e21) & _cross_above(sq, 0) & active
    sell = (e9 < e21) & _cross_below(sq, 0) & active
    return buy, sell


def _vcs(df, anchor="session", **_):
    c = df["close"]
    vwap = vwap_band(df, anchor=anchor)["VWAP"]
    rsi7 = _rsi(c, 7)
    atr = _atr(df, 14)
    calm = atr <= atr.rolling(20).mean()
    return (_cross_above(c, vwap) & (rsi7 > 50) & calm,
            _cross_below(c, vwap) & (rsi7 < 50) & calm)


# ── crypto (24/7) rules ───────────────────────────────────────────────────────

def _bmsb(df, **_):
    """Bull Market Support Band: SMA 20 + EMA 21 (the BTC cycle reference on 1W)."""
    c = df["close"]
    s20, e21 = _sma(c, 20), _ema(c, 21)
    top, bottom = pd.concat([s20, e21], axis=1).max(axis=1), pd.concat([s20, e21], axis=1).min(axis=1)
    return _cross_above(c, top), _cross_below(c, bottom)


def _cpb(df, **_):
    """Trend pullback: in an EMA 21/55 trend, RSI dips past 40 (60) and reclaims it.
    Crypto trends ride RSI 70+, so fading extremes fails; buying dips in trend doesn't."""
    c = df["close"]
    e21, e55 = _ema(c, 21), _ema(c, 55)
    rsi = _rsi(c, 14)
    return (e21 > e55) & _cross_above(rsi, 40), (e21 < e55) & _cross_below(rsi, 60)


def _uvb(df, anchor="utc", **_):
    """Breakout through the UTC-day VWAP band with ADX trend and expanding ATR.
    (No volume-spike filter: single-venue crypto volume is too thin to trust.)"""
    c = df["close"]
    vw = vwap_band(df, anchor=anchor)
    adx = _adx(df)
    atr = _atr(df, 14)
    expanding = (adx > 20) & (atr > atr.rolling(20).mean())
    has_band = vw["VWAP_UPPER"] > vw["VWAP_LOWER"]
    return ((has_band & _cross_above(c, vw["VWAP_UPPER"]) & expanding),
            (has_band & _cross_below(c, vw["VWAP_LOWER"]) & expanding))


# ── divergence (both markets) ─────────────────────────────────────────────────

def _divergence(price: pd.Series, osc: pd.Series, k: int, min_gap: int, max_gap: int,
                lows: bool, osc_mid: float | None = None) -> pd.Series:
    """
    True on the bar that confirms a pivot (k bars after it) whose price makes a
    new extreme vs the previous pivot while `osc` does not.

    A pivot at p = t - k is confirmed at t when price[p] is the extreme of
    p-k … p+k: that window ends at t, so only bars up to t are used.
    Consecutive tied extrema (flat plateaus) are deduplicated so `prev_pos` is
    not overwritten with gap=1.
    """
    roll = price.rolling(2 * k + 1)
    raw_conf = (price.shift(k) == (roll.min() if lows else roll.max())) & osc.shift(k).notna()
    conf = raw_conf & ~raw_conf.shift(1, fill_value=False)

    pos = pd.Series(range(len(price)), index=price.index, dtype=float)
    piv_price = price.shift(k).where(conf)
    piv_osc   = osc.shift(k).where(conf)
    piv_pos   = (pos - k).where(conf)
    prev_price = piv_price.ffill().shift(1)
    prev_osc   = piv_osc.ffill().shift(1)
    prev_pos   = piv_pos.ffill().shift(1)

    gap = piv_pos - prev_pos
    if lows:
        div = (piv_price < prev_price) & (piv_osc > prev_osc)
        if osc_mid is not None:
            div = div & (piv_osc < osc_mid)
    else:
        div = (piv_price > prev_price) & (piv_osc < prev_osc)
        if osc_mid is not None:
            div = div & (piv_osc > osc_mid)
    return conf & div & gap.between(min_gap, max_gap)


def _rdiv(df, k=3, min_gap=5, max_gap=60, **_):
    """Confirmed RSI divergence: lower price low + higher RSI low → BUY, mirror → SELL.
    Marked k bars after the swing, when the pivot is known, so it never repaints."""
    rsi = _rsi(df["close"], 14)
    return (_divergence(df["low"],  rsi, k, min_gap, max_gap, lows=True,  osc_mid=50.0),
            _divergence(df["high"], rsi, k, min_gap, max_gap, lows=False, osc_mid=50.0))


def _divs(df, k=3, min_gap=5, max_gap=60, **_):
    """Confirmed 2-of-3 divergence across RSI(14), MACD histogram, and OBV."""
    c = df["close"]
    rsi = _rsi(c, 14)
    macd_h = _macd_hist(c)
    obv = _obv(df)

    buy_votes = (
        _divergence(df["low"], rsi,    k, min_gap, max_gap, lows=True, osc_mid=50.0).astype(int)
        + _divergence(df["low"], macd_h, k, min_gap, max_gap, lows=True).astype(int)
        + _divergence(df["low"], obv,    k, min_gap, max_gap, lows=True).astype(int)
    )
    sell_votes = (
        _divergence(df["high"], rsi,    k, min_gap, max_gap, lows=False, osc_mid=50.0).astype(int)
        + _divergence(df["high"], macd_h, k, min_gap, max_gap, lows=False).astype(int)
        + _divergence(df["high"], obv,    k, min_gap, max_gap, lows=False).astype(int)
    )
    return buy_votes >= 2, sell_votes >= 2


SIGNAL_RULES = {
    "ttp": _ttp, "tsf": _tsf, "ksqz": _ksqz, "bbrsi": _bbrsi, "osc": _osc,
    "tmt": _tmt, "wvs": _wvs, "vrb": _vrb, "mburst": _mburst, "vcs": _vcs,
    "bmsb": _bmsb, "cpb": _cpb, "uvb": _uvb, "rdiv": _rdiv, "divs": _divs,
}


def combo_signals(df: pd.DataFrame, combo: str, anchor: str = "session") -> pd.DataFrame:
    """
    Columns added:
        SIG_<COMBO>_BUY  — close on the bar where the long rule turns true, NaN elsewhere
        SIG_<COMBO>_SELL — close on the bar where the short rule turns true, NaN elsewhere
    """
    if combo not in SIGNAL_RULES:
        raise ValueError(f"unknown combo: {combo!r}")
    buy, sell = SIGNAL_RULES[combo](df, anchor=anchor)
    buy, sell = _onset(buy), _onset(sell)
    both = buy & sell           # contradictory bar: show neither
    buy, sell = buy & ~both, sell & ~both

    name = combo.upper()
    result = pd.DataFrame(index=df.index)
    result[f"SIG_{name}_BUY"]  = df["close"].where(buy)
    result[f"SIG_{name}_SELL"] = df["close"].where(sell)
    return result
