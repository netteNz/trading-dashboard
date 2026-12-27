import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { sameInstance, hasInstance, sameSet } from "./indicators.js";

describe("indicators helpers", () => {
  it("compares instances independent of kwarg key order", () => {
    const a = { fn: "bbands", kwargs: { length: 20, std: 2 } };
    const b = { fn: "bbands", kwargs: { std: 2, length: 20 } };
    const c = { fn: "bbands", kwargs: { length: 20, std: 1 } };
    assert.equal(sameInstance(a, b), true);
    assert.equal(sameInstance(a, c), false);
    assert.equal(hasInstance([a], b), true);
    assert.equal(hasInstance([a], c), false);
  });

  it("compares sets regardless of ordering or length", () => {
    const x = [{ fn: "ema", kwargs: { length: 20 } }, { fn: "rsi", kwargs: {} }];
    const y = [{ fn: "rsi", kwargs: {} }, { fn: "ema", kwargs: { length: 20 } }];
    assert.equal(sameSet(x, y), true);
    assert.equal(sameSet(x, [y[0]]), false);
  });
});
