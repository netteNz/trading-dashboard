import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { BandFillPrimitive } from "./bandFillPrimitive.js";

function makeTarget() {
  const ops = [];
  const ctx = {
    fillStyle: "",
    beginPath() { ops.push(["begin"]); },
    moveTo(x, y) { ops.push(["move", x, y]); },
    lineTo(x, y) { ops.push(["line", x, y]); },
    closePath() { ops.push(["close"]); },
    fill() { ops.push(["fill"]); },
  };
  return {
    ops,
    useMediaCoordinateSpace(fn) {
      fn({ context: ctx });
    },
  };
}

describe("BandFillPrimitive", () => {
  it("splits warm-up gaps and projects upper/lower against separate series baselines", () => {
    const candles = [
      { time: 1, U: null, L: null },
      { time: 2, U: 110, L: 90 },
      { time: 3, U: 120, L: 100 },
      { time: 4, U: null, L: null },
      { time: 5, U: 130, L: 110 },
      { time: 6, U: 140, L: 120 },
    ];
    const upperCalls = [];
    const lowerCalls = [];
    const upperSeries = { priceToCoordinate: (v) => { upperCalls.push(v); return 200 - v; } };
    const lowerSeries = { priceToCoordinate: (v) => { lowerCalls.push(v); return 300 - v; } };
    const chart = {
      timeScale: () => ({
        getVisibleLogicalRange: () => ({ from: 0, to: 5 }),
        logicalToCoordinate: (i) => i * 10,
      }),
    };

    const prim = new BandFillPrimitive(candles, "U", "L", "rgba(59, 130, 246, 0.09)", lowerSeries);
    assert.equal(prim.paneViews()[0].zOrder(), "bottom");
    assert.equal(prim.paneViews(), prim.paneViews()); // stable array reference

    prim.attached({ chart, series: upperSeries, requestUpdate: () => {} });
    assert.deepEqual(upperCalls, [110, 120, 130, 140]);
    assert.deepEqual(lowerCalls, [90, 100, 110, 120]);

    const target = makeTarget();
    prim.paneViews()[0].renderer().draw(target);
    // Two separate filled polygons (bars 1–2 and bars 4–5), never bridging bar 3 null gap.
    const fills = target.ops.filter(o => o[0] === "fill");
    assert.equal(fills.length, 2);
    // Verify lower vertex uses lowerSeries baseline (300 - 100 = 200, not upperSeries 200 - 100 = 100).
    assert.deepEqual(target.ops[3], ["line", 20, 200]);

    prim.detached();
    assert.equal(prim.paneViews()[0].renderer(), null);
  });
});
