// Shared selection state used by every module: plant, machine, machine type,
// as-of date, period, shift, data mode and scenario. Stored in localStorage
// and announced to the views with a "ctx" event, so a selection made in one
// module (e.g. a machine clicked in the 3D factory) is the selection in all.
//
// The as-of DATE is the same value as the original check-in's report day
// (key "machinex.day" in state.js): the analytics never use data after that
// morning's 06:00 reading.
import { getDay, setDay, FIRST_DAY, LAST_DAY } from "./state.js";

const KEY = "machinex.ctx";
const DEFAULTS = {
  plant: null, machine: 17, model: null, period: "7d", from: null, to: null,
  shift: null, mode: "historical", scenario: null,
};
let ctx = { ...DEFAULTS, ...safeParse(localStorage.getItem(KEY)) };
const listeners = new Set();

function safeParse(s) { try { return JSON.parse(s) || {}; } catch { return {}; } }

export function getCtx() {
  return { ...ctx, day: getDay() };
}

export function setCtx(patch, { silent = false } = {}) {
  if ("day" in patch) {
    const d = patch.day;
    if (d >= FIRST_DAY && d <= LAST_DAY) setDay(d);
    delete patch.day;
  }
  ctx = { ...ctx, ...patch };
  localStorage.setItem(KEY, JSON.stringify(ctx));
  if (!silent) listeners.forEach((fn) => fn(getCtx(), patch));
}

export function onCtx(fn) { listeners.add(fn); return () => listeners.delete(fn); }

export const isSim = (c = getCtx()) => c.mode === "simulation" && c.scenario;

// Query parameters every API call shares.
export function baseParams(c = getCtx(), { withScenario = true, withPeriod = true } = {}) {
  const p = { as_of: c.day };
  if (withPeriod) {
    p.period = c.period;
    if (c.period === "custom") { p.from = c.from; p.to = c.to; }
  }
  if (withScenario && isSim(c)) p.scenario = c.scenario;
  return p;
}

export { FIRST_DAY, LAST_DAY };
