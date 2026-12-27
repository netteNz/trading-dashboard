// Algorithmic NYSE full-day equity holiday calendar & regular-session check.

const _holidayCache = new Map();

const pad2 = (n) => String(n).padStart(2, "0");
const keyOf = (y, m, d) => `${y}-${pad2(m)}-${pad2(d)}`;

// Observed weekday for fixed-date US holidays (Sat -> Fri, Sun -> Mon).
function observedFixed(year, month, day, observeSaturday = true) {
  const dow = new Date(Date.UTC(year, month - 1, day)).getUTCDay();
  if (dow === 0) return keyOf(year, month, day + 1);
  if (dow === 6 && observeSaturday) {
    // Jan 1 on Saturday is handled via observeSaturday = false (NYSE Rule 7.2).
    return keyOf(year, month, day - 1);
  }
  return dow === 6 ? null : keyOf(year, month, day);
}

// nth occurrence (1-based) of `targetDow` (0=Sun..6=Sat) in `month` (1..12).
function nthWeekday(year, month, targetDow, n) {
  const firstDow = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
  const day = 1 + ((targetDow - firstDow + 7) % 7) + (n - 1) * 7;
  return keyOf(year, month, day);
}

function lastWeekday(year, month, targetDow) {
  const lastDay = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const lastDow = new Date(Date.UTC(year, month - 1, lastDay)).getUTCDay();
  const day = lastDay - ((lastDow - targetDow + 7) % 7);
  return keyOf(year, month, day);
}

// Good Friday via Meeus/Jones/Butcher Gregorian Easter algorithm.
function goodFriday(year) {
  const a = year % 19;
  const b = Math.floor(year / 100);
  const c = year % 100;
  const d = Math.floor(b / 4);
  const e = b % 4;
  const f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3);
  const h = (19 * a + b - d - g + 15) % 30;
  const i = Math.floor(c / 4);
  const k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7;
  const m = Math.floor((a + 11 * h + 22 * l) / 451);
  const month = Math.floor((h + l - 7 * m + 114) / 31);
  const day = ((h + l - 7 * m + 114) % 31) + 1;
  const gf = new Date(Date.UTC(year, month - 1, day - 2));
  return keyOf(gf.getUTCFullYear(), gf.getUTCMonth() + 1, gf.getUTCDate());
}

export function nyseHolidays(year) {
  if (_holidayCache.has(year)) return _holidayCache.get(year);
  const set = new Set();
  const add = (k) => { if (k) set.add(k); };

  // NYSE Rule 7.2: New Year's Day on Saturday is NOT observed on the prior Friday.
  add(observedFixed(year, 1, 1, false));
  add(nthWeekday(year, 1, 1, 3));       // MLK Day
  add(nthWeekday(year, 2, 1, 3));       // Presidents' Day
  add(goodFriday(year));                // Good Friday
  add(lastWeekday(year, 5, 1));         // Memorial Day
  if (year >= 2022) add(observedFixed(year, 6, 19)); // Juneteenth
  add(observedFixed(year, 7, 4));       // Independence Day
  add(nthWeekday(year, 9, 1, 1));       // Labor Day
  add(nthWeekday(year, 11, 4, 4));      // Thanksgiving Day
  add(observedFixed(year, 12, 25));     // Christmas Day

  _holidayCache.set(year, set);
  return set;
}

export function isNyseHoliday(year, month, day) {
  return nyseHolidays(year).has(keyOf(year, month, day));
}

// US equities regular session, 09:30–16:00 America/New_York, Mon–Fri excluding NYSE holidays.
export function isRegularSession(now = new Date()) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", {
      timeZone: "America/New_York",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      weekday: "short",
      hour: "numeric",
      minute: "numeric",
      hourCycle: "h23",
    }).formatToParts(now).map(p => [p.type, p.value]),
  );
  if (parts.weekday === "Sat" || parts.weekday === "Sun") return false;
  if (isNyseHoliday(Number(parts.year), Number(parts.month), Number(parts.day))) return false;
  const hour = Number(parts.hour) % 24;
  const minutes = hour * 60 + Number(parts.minute);
  return minutes >= 9 * 60 + 30 && minutes < 16 * 60;
}
