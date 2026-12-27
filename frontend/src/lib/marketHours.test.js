import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { nyseHolidays, isRegularSession } from "./marketHours.js";

describe("marketHours", () => {
  it("computes all 10 NYSE full-day holidays for 2026", () => {
    assert.deepEqual([...nyseHolidays(2026)].sort(), [
      "2026-01-01",
      "2026-01-19",
      "2026-02-16",
      "2026-04-03",
      "2026-05-25",
      "2026-06-19",
      "2026-07-03",
      "2026-09-07",
      "2026-11-26",
      "2026-12-25",
    ]);
  });

  it("handles NYSE Rule 7.2 for Saturday New Year's Day and Juneteenth start year", () => {
    assert.equal(nyseHolidays(2022).has("2021-12-31"), false);
    assert.equal(nyseHolidays(2021).has("2021-06-18"), false);
    assert.equal(nyseHolidays(2022).has("2022-06-20"), true);
  });

  it("checks regular session hours excluding holidays and weekends", () => {
    assert.equal(isRegularSession(new Date("2026-06-15T14:00:00Z")), true);  // Mon 10:00 ET
    assert.equal(isRegularSession(new Date("2026-06-15T13:29:00Z")), false); // Mon 09:29 ET
    assert.equal(isRegularSession(new Date("2026-06-15T20:00:00Z")), false); // Mon 16:00 ET
    assert.equal(isRegularSession(new Date("2026-07-03T14:00:00Z")), false); // Observed July 4
    assert.equal(isRegularSession(new Date("2026-06-14T14:00:00Z")), false); // Sunday
  });
});
