import pandas as pd
import pytest

import data.source as source
from data.source import DataSource
from tests.conftest import make_bars


@pytest.fixture
def counted(monkeypatch):
    """DataSource whose provider fetch is counted; the clock is controllable."""
    clock = {"t": 1000.0}
    monkeypatch.setattr(source.time, "monotonic", lambda: clock["t"])
    ds = DataSource(provider="yfinance")
    calls = []

    def fake(symbol, tf, limit):
        calls.append((symbol, tf, limit))
        return make_bars(pd.date_range("2025-01-02", periods=limit, freq="B", tz="UTC"))

    monkeypatch.setattr(ds, "_get_bars_yfinance", fake)
    return ds, calls, clock


def test_repeat_request_is_served_from_cache(counted):
    ds, calls, _ = counted
    a = ds.get_bars("spy", "1Day", 50)
    b = ds.get_bars("SPY", "1Day", 50)
    assert len(calls) == 1
    pd.testing.assert_frame_equal(a, b)


def test_timeframe_and_limit_are_separate_entries(counted):
    ds, calls, _ = counted
    ds.get_bars("SPY", "1Day", 50)
    ds.get_bars("SPY", "1Hour", 50)
    ds.get_bars("SPY", "1Day", 60)
    assert len(calls) == 3


def test_entry_expires_after_ttl(counted):
    ds, calls, clock = counted
    ds.get_bars("SPY", "5Min", 50)
    clock["t"] += source.CACHE_TTL_DEFAULT - 1
    ds.get_bars("SPY", "5Min", 50)
    assert len(calls) == 1
    clock["t"] += 2
    ds.get_bars("SPY", "5Min", 50)
    assert len(calls) == 2


def test_errors_are_not_cached(monkeypatch):
    ds = DataSource(provider="yfinance")
    calls = []

    def boom(symbol, tf, limit):
        calls.append(1)
        raise ValueError("No data returned")

    monkeypatch.setattr(ds, "_get_bars_yfinance", boom)
    for _ in range(2):
        with pytest.raises(ValueError):
            ds.get_bars("SPY", "1Day", 10)
    assert len(calls) == 2


def test_callers_get_a_copy(counted):
    ds, _, _ = counted
    got = ds.get_bars("SPY", "1Day", 50)
    got["close"] = 0.0
    assert (ds.get_bars("SPY", "1Day", 50)["close"] != 0.0).all()


def test_cache_is_bounded(counted, monkeypatch):
    ds, _, _ = counted
    monkeypatch.setattr(source, "CACHE_MAX", 3)
    for n in range(10, 16):
        ds.get_bars("SPY", "1Day", n)
    assert len(ds._cache) <= 3


def test_concurrent_misses_coalesce_into_single_fetch(monkeypatch):
    import threading

    ds = DataSource(provider="yfinance")
    started = threading.Event()
    release = threading.Event()
    count_lock = threading.Lock()
    calls = 0

    def slow_fetch(symbol, tf, limit):
        nonlocal calls
        with count_lock:
            calls += 1
        started.set()
        release.wait(timeout=5)
        return make_bars(pd.date_range("2025-01-02", periods=limit, freq="B", tz="UTC"))

    monkeypatch.setattr(ds, "_get_bars_yfinance", slow_fetch)
    results = []
    errors = []

    def worker():
        try:
            results.append(ds.get_bars("SPY", "1Day", 30))
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads:
        t.start()
    assert started.wait(timeout=5)
    release.set()
    for t in threads:
        t.join(timeout=5)

    assert not errors
    assert calls == 1
    assert len(results) == 5
    for frame in results[1:]:
        pd.testing.assert_frame_equal(results[0], frame)
    # Returned frames remain independent copies.
    results[0]["close"] = 0.0
    assert (results[1]["close"] != 0.0).all()


def test_concurrent_error_wakes_waiters_and_is_not_cached(monkeypatch):
    import threading

    ds = DataSource(provider="yfinance")
    started = threading.Event()
    release = threading.Event()
    calls = 0
    count_lock = threading.Lock()

    def boom(symbol, tf, limit):
        nonlocal calls
        with count_lock:
            calls += 1
        started.set()
        release.wait(timeout=5)
        raise ValueError("upstream down")

    monkeypatch.setattr(ds, "_get_bars_yfinance", boom)
    errors = []

    def worker():
        try:
            ds.get_bars("SPY", "1Day", 20)
        except ValueError as e:
            errors.append(str(e))

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    assert started.wait(timeout=5)
    release.set()
    for t in threads:
        t.join(timeout=5)

    assert calls == 1
    assert len(errors) == 4
    assert ("SPY", "1Day", 20) not in ds._cache
    assert not ds._inflight
