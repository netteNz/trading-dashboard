import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { mergeTick, rlTradeMarkers, heikinAshi, heikinAshiBar, roundLevel } from "./bars.js";

describe("mergeTick", () => {
  it("folds an in-bucket tick into the current bar", () => {
    const cur = { time: 1000, open: 10, high: 12, low: 9, close: 11, volume: 100 };
    const tick = { time: 1060, open: 11, high: 15, low: 8, close: 14, volume: 50 };
    const merged = mergeTick(cur, tick, 300);
    assert.deepEqual(merged, { time: 1000, open: 10, high: 15, low: 8, close: 14, volume: 150 });
  });

  it("does not double-count volume for exact 1m bar updates", () => {
    const cur = { time: 1000, open: 10, high: 12, low: 9, close: 11, volume: 100 };
    const tick = { time: 1000, open: 10, high: 13, low: 9, close: 12.5, volume: 120 };
    const merged = mergeTick(cur, tick, 60);
    assert.equal(merged.volume, 120);
    assert.equal(merged.high, 13);
    assert.equal(merged.close, 12.5);
  });

  it("starts a new bar bucket on rollover and ignores stale ticks", () => {
    const cur = { time: 1000, open: 10, high: 12, low: 9, close: 11, volume: 100 };
    assert.equal(mergeTick(cur, { time: 940, open: 1, high: 1, low: 1, close: 1, volume: 5 }, 60), null);
    const next = mergeTick(cur, { time: 1120, open: 12, high: 14, low: 11, close: 13, volume: 30 }, 60);
    assert.deepEqual(next, { time: 1120, open: 12, high: 14, low: 11, close: 13, volume: 30 });
  });
});

describe("rlTradeMarkers", () => {
  it("emits only position transitions within the loaded candle range", () => {
    const signals = [
      { date: 200_000, action: 1, confidence: 0.72 },
      { date: 100_000, action: 1, confidence: 0.8 },   // unsorted, before range -> dropped
      { date: 300_000, action: 1, confidence: 0.7 },   // hold -> skipped
      { date: 400_000, action: 0, confidence: 0.5 },   // exit after prev=1
      { date: 500_000, action: 1, confidence: 0.65 },  // new entry
    ];
    const markers = rlTradeMarkers(signals, 250_000, 550_000);
    assert.equal(markers.length, 2);
    assert.equal(markers[0].time, 400_000);
    assert.equal(markers[0].text, "RL exit");
    assert.equal(markers[1].time, 500_000);
    assert.equal(markers[1].text, "RL buy 65%");
  });
});

describe("heikinAshi", () => {
  it("computes canonical HA recursion and handles empty input", () => {
    assert.deepEqual(heikinAshi([]), []);
    const candles = [
      { time: 1, open: 10, high: 14, low: 8, close: 12 },
      { time: 2, open: 12, high: 18, low: 11, close: 15 },
    ];
    const ha = heikinAshi(candles);
    assert.equal(ha[0].open, 11);
    assert.equal(ha[0].close, 11);
    assert.equal(ha[0].high, 14);
    assert.equal(ha[0].low, 8);
    assert.equal(ha[1].open, 11);
    assert.equal(ha[1].close, 14);
    assert.equal(ha[1].high, 18);
    assert.equal(ha[1].low, 11);
    assert.deepEqual(heikinAshiBar(candles[1], ha[0]), ha[1]);
  });
});

describe("roundLevel", () => {
  it("uses 1 decimal above 1000 and 2 decimals below", () => {
    assert.equal(roundLevel(740.236), 740.24);
    assert.equal(roundLevel(95123.47), 95123.5);
  });
});
