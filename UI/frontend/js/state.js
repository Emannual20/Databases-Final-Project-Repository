// The report day. The data is from 2015, so "today" is a day the user picks;
// it is remembered in the browser between visits.
const KEY = "machinex.day";
export const DEFAULT_DAY = "2015-03-31";   // the demo morning
export const FIRST_DAY = "2015-01-09";     // first day with 8 days of history
export const LAST_DAY = "2016-01-01";

export function getDay() {
  const d = localStorage.getItem(KEY);
  return d && d >= FIRST_DAY && d <= LAST_DAY ? d : DEFAULT_DAY;
}

export function setDay(day) {
  localStorage.setItem(KEY, day);
}

// "2015-03-31" + 1 -> "2015-04-01"
export function shiftDay(day, n) {
  const d = new Date(`${day}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

export function prettyDay(day) {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString("en-GB",
    { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}
