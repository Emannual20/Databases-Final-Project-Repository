// Entry point: backend check, shared context bar, router.
// Original screens:
//   #/                          HOME: map of Germany with the five sites (the
//                               application root opens it). Signed-in staff
//                               also get the daily check-in beside it: a
//                               technician their own assigned tasks, an
//                               administrator every task and every workload.
//   #/site/<id>                 factory floor of one site
//   #/site/<id>/machine/<id>    the same, with that machine's panel open
//   #/view                      the list view (Sites | Machines | Details)
// Industrial-intelligence modules: see ROUTES below. Each module is loaded
// on first use (dynamic import) and receives an AbortSignal that is
// cancelled when the user navigates away or changes the shared selection.
import { getJSON, url } from "./api.js";
import { authSlotHTML, loadSession, onAuth, isStaff } from "./auth.js";
import { initChrome, isPinned } from "./chrome.js";
import { renderMap } from "./views/map.js";
import { renderFloor } from "./views/floor.js";
import { renderList } from "./views/list.js";
import { getCtx, setCtx, onCtx, FIRST_DAY, LAST_DAY } from "./context.js";
import { shiftDay } from "./state.js";
import { disposeCharts, esc, toast } from "./components.js";

const view = document.getElementById("view");
const ctxbar = document.getElementById("ctxbar");
const crumbs = document.getElementById("crumbs");

export const shared = { plants: [], machines: [], scenarios: [] };

const ROUTES = [
  { re: /^#\/overview$/, nav: "overview", title: "Management overview", load: () => import("./views/overview.js") },
  { re: /^#\/reports$/, nav: "reports", title: "Operational analytics reports", load: () => import("./views/reports.js") },
  { re: /^#\/explorer$/, nav: "explorer", title: "Machine explorer", load: () => import("./views/explorer.js") },
  { re: /^#\/machine\/(\d+)(?:\/([a-z]+))?$/, nav: "explorer", title: "Machine", load: () => import("./views/machine.js") },
  { re: /^#\/factory3d$/, nav: "factory3d", title: "3D factory", load: () => import("./views/factory3d.js") },
  { re: /^#\/sensors$/, nav: "sensors", title: "Sensor analytics", load: () => import("./views/sensors.js") },
  { re: /^#\/predictive$/, nav: "predictive", title: "Predictive maintenance", load: () => import("./views/predictive.js") },
  { re: /^#\/risk$/, nav: "risk", title: "Risk & reliability", load: () => import("./views/risk.js") },
  { re: /^#\/work-orders(?:\/(new)\/(\d+)|\/(\d+))?$/, nav: "workorders", title: "Work orders", load: () => import("./views/workorders.js") },
  { re: /^#\/planning$/, nav: "planning", title: "Maintenance planning", load: () => import("./views/planning.js") },
  { re: /^#\/oee$/, nav: "oee", title: "Machine states & OEE", load: () => import("./views/oee.js") },
  { re: /^#\/scenarios$/, nav: "scenarios", title: "Operational scenarios", load: () => import("./views/scenarios.js") },
  { re: /^#\/database\/queries(?:\/([a-z0-9_]+))?(?:\?(.*))?$/, nav: "database", title: "Database analytics · official queries", load: () => import("./views/officialqueries.js") },
  { re: /^#\/database$/, nav: "database", title: "Database analytics", load: () => import("./views/database.js") },
];

let controller = null;
let current = null;    // { route, params, module }

export function viewSignal() { return controller?.signal; }

function setNav(key) {
  document.querySelectorAll("[data-nav]").forEach((a) => a.classList.toggle("active", a.dataset.nav === key));
}

export function setCrumbs(parts) {
  crumbs.innerHTML = [`<a href="#/" title="Home: factory map">MachineX</a>`, ...parts.map((p) =>
    (p.href ? `<a href="${esc(p.href)}">${esc(p.label)}</a>` : `<span>${esc(p.label)}</span>`))].join(" <span class=\"muted\">/</span> ");
}

// Pages removed from the interface after the group's review (Supply network, Machine lifecycle). The data,
// the SQL and the API behind them are kept; an old bookmark lands on the closest page that still exists.
function redirect(hash) {
  if (hash === "#/network") return "#/";
  if (hash === "#/lifecycle") return `#/machine/${getCtx().machine ?? 17}`;
  const life = hash.match(/^#\/machine\/(\d+)\/lifecycle$/);
  if (life) return `#/machine/${life[1]}`;
  return null;
}

const mapLabel = () => (isStaff() ? "Factory map & check-in" : "Factory map");

async function route() {
  const hash = location.hash;
  if (!hash || hash === "#") { location.replace("#/"); return; }   // the application root opens the map
  const moved = redirect(hash);
  if (moved) { location.replace(moved); return; }
  controller?.abort();
  controller = new AbortController();
  const signal = controller.signal;
  if (shared.plants.length) renderCtxBar();   // a link may have changed the selection silently (task cards)
  disposeCharts();
  current?.module?.dispose?.();
  window.scrollTo(0, 0);

  const site = hash.match(/^#\/site\/(\d+)(?:\/machine\/(\d+))?$/);
  if (site) {
    setNav("map"); current = null;
    setCrumbs([{ label: "Factory map", href: "#/" }, { label: `Plant ${site[1]} floor` }]);
    return renderFloor(view, Number(site[1]), site[2] ? Number(site[2]) : null);
  }
  if (hash === "#/view") { setNav("view"); current = null; setCrumbs([{ label: "Classic list view" }]); return renderList(view); }
  if (hash === "#/") { setNav("map"); current = null; setCrumbs([{ label: isStaff() ? "Factory map & daily check-in" : "Factory map" }]); return renderMap(view, { signal }); }

  const r = ROUTES.find((x) => x.re.test(hash));
  if (!r) { view.innerHTML = `<div class="empty"><strong>Page not found</strong>${esc(hash)}</div>`; return; }
  setNav(r.nav);
  setCrumbs([{ label: r.title }]);
  const params = hash.match(r.re).slice(1);
  view.innerHTML = `<div class="loading-row"><span class="spinner"></span>Loading ${esc(r.title)}…</div>`;
  try {
    const module = await r.load();
    if (signal.aborted) return;
    current = { route: r, params, module };
    await module.render(view, { params, signal, ctx: getCtx() });
  } catch (e) {
    if (signal.aborted || e.name === "AbortError") return;
    console.error(e);
    view.innerHTML = `<div class="notice err">This module failed to load: ${esc(e.message)}</div>`;
  }
}

// ---- context bar -------------------------------------------------------------
function renderCtxBar() {
  const c = getCtx();
  const plants = shared.plants;
  const machines = shared.machines.filter((m) => !c.plant || m.plant_id === c.plant);
  const scen = shared.scenarios.filter((s) => s.status === "ready");
  const opt = (v, label, sel) => `<option value="${esc(v)}" ${String(sel) === String(v) ? "selected" : ""}>${esc(label)}</option>`;
  ctxbar.innerHTML = `
    <label class="ctx-field"><span>Factory</span>
      <select id="c-plant">${opt("", "All factories", c.plant ?? "")}${plants.map((p) => opt(p.plant_id, `${p.plant_id} · ${p.city}`, c.plant)).join("")}</select></label>
    <label class="ctx-field"><span>Machine</span>
      <select id="c-machine">${machines.map((m) => opt(m.machine_id, `${m.machine_name} (#${m.machine_id})${c.plant ? "" : " · " + m.city}`, c.machine)).join("")}</select></label>
    <label class="ctx-field"><span>Machine type</span>
      <select id="c-model">${opt("", "All types", c.model ?? "")}${[["model1", "CNC machining centre"], ["model2", "Test bench"], ["model3", "Hydraulic fixture"], ["model4", "Line station"]].map(([v, l]) => opt(v, l, c.model)).join("")}</select></label>
    <div class="ctx-field"><span>As of (06:00 reading)</span>
      <div class="ctx-date"><button class="btn small" id="c-prev" aria-label="Previous day">◀</button>
        <input type="date" id="c-day" value="${c.day}" min="${FIRST_DAY}" max="${LAST_DAY}">
        <button class="btn small" id="c-next" aria-label="Next day">▶</button></div></div>
    <label class="ctx-field"><span>Period</span>
      <select id="c-period">${[["24h", "Last 24 hours"], ["7d", "Last 7 days"], ["30d", "Last 30 days"], ["90d", "Last 90 days"], ["all", "Entire history"], ["custom", "Custom range"]].map(([v, l]) => opt(v, l, c.period)).join("")}</select></label>
    ${c.period === "custom" ? `<div class="ctx-field"><span>From – to</span><div class="ctx-date">
        <input type="date" id="c-from" value="${c.from || ""}" min="2015-01-01" max="${c.day}">
        <input type="date" id="c-to" value="${c.to || c.day}" min="2015-01-01" max="${c.day}"></div></div>` : ""}
    <label class="ctx-field"><span>Shift</span>
      <select id="c-shift">${opt("", "All shifts", c.shift ?? "")}${[["MORNING", "Morning"], ["AFTERNOON", "Afternoon"], ["NIGHT", "Night"], ["DAY", "Day (Frankfurt)"]].map(([v, l]) => opt(v, l, c.shift)).join("")}</select></label>
    <div class="ctx-field"><span>Data mode</span>
      <div class="seg" role="group" aria-label="Data mode">
        <button id="c-hist" class="${c.mode === "historical" ? "on" : ""}" title="Historical Analytics Mode: recorded data and valid derivations only">Historical</button>
        <button id="c-sim" class="${c.mode === "simulation" ? "on sim" : ""}" title="Operational Simulation Mode: labelled, generated operational data">Simulation</button></div></div>
    <label class="ctx-field"><span>Scenario</span>
      <select id="c-scen" ${c.mode !== "simulation" ? "disabled" : ""}>${scen.length ? scen.map((s) => opt(s.scenario_id, s.name, c.scenario)).join("") : opt("", "No scenario yet", "")}</select></label>
    <div class="ctx-spacer"></div>
    <span class="mode-banner ${c.mode === "simulation" ? "sim" : "hist"}">${c.mode === "simulation" ? "Simulated operational data" : "Historical analytics"}</span>
    <button class="btn small" id="c-theme" title="Switch light / dark theme">${document.documentElement.dataset.theme === "dark" ? "◑ Light theme" : "◐ Dark theme"}</button>
    ${authSlotHTML()}
    <button class="icon-btn pin-btn ctx-pin" type="button" data-pin="top" aria-pressed="${isPinned("top")}">${PIN_SVG}</button>`;
  const $ = (id) => ctxbar.querySelector(id);
  $("#c-plant").onchange = (e) => {
    const plant = e.target.value ? Number(e.target.value) : null;
    const m = shared.machines.find((x) => x.machine_id === getCtx().machine);
    const patch = { plant };
    if (plant && m && m.plant_id !== plant) patch.machine = shared.machines.find((x) => x.plant_id === plant)?.machine_id;
    setCtx(patch);
  };
  $("#c-machine").onchange = (e) => setCtx({ machine: Number(e.target.value) });
  $("#c-model").onchange = (e) => setCtx({ model: e.target.value || null });
  const go = (d) => { if (d >= FIRST_DAY && d <= LAST_DAY) setCtx({ day: d }); };
  $("#c-prev").onclick = () => go(shiftDay(getCtx().day, -1));
  $("#c-next").onclick = () => go(shiftDay(getCtx().day, 1));
  $("#c-day").onchange = (e) => go(e.target.value);
  $("#c-period").onchange = (e) => {
    const p = e.target.value;
    const d = getCtx().day;
    setCtx(p === "custom" ? { period: p, from: getCtx().from || shiftDay(d, -14), to: getCtx().to || d } : { period: p });
  };
  $("#c-from")?.addEventListener("change", (e) => setCtx({ from: e.target.value }));
  $("#c-to")?.addEventListener("change", (e) => setCtx({ to: e.target.value }));
  $("#c-shift").onchange = (e) => setCtx({ shift: e.target.value || null });
  $("#c-hist").onclick = () => setCtx({ mode: "historical" });
  $("#c-sim").onclick = () => {
    const s = getCtx().scenario && scen.some((x) => x.scenario_id === getCtx().scenario) ? getCtx().scenario : scen[0]?.scenario_id;
    if (!s) { toast("No simulated scenario yet: generate one under Operational scenarios", true); return; }
    setCtx({ mode: "simulation", scenario: s });
  };
  $("#c-scen").onchange = (e) => setCtx({ scenario: Number(e.target.value) });
  $("#c-theme").onclick = () => {
    const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = t;
    localStorage.setItem("machinex.theme", t);
    renderCtxBar();
    route();   // charts read theme colours when they are drawn
  };
}

const PIN_SVG = `<svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true" focusable="false"><path d="M10.6 1.4 14.6 5.4 13.2 6.1 11.6 7.7 11.9 10.9 10.8 12 8.1 9.3 4.2 13.2 2.8 13.2 2.8 11.8 6.7 7.9 4 5.2 5.1 4.1 8.3 4.4 9.9 2.8Z" fill="currentColor"/></svg>`;

export async function refreshScenarios() {
  try { shared.scenarios = (await getJSON("/api/scenarios")).scenarios; } catch { shared.scenarios = []; }
  renderCtxBar();
}

async function boot() {
  document.documentElement.dataset.theme = localStorage.getItem("machinex.theme") || "light";
  await loadSession();                       // public demo unless a valid session cookie exists
  const label = document.getElementById("nav-map-label");
  label.textContent = mapLabel();
  // Re-draw so every control reflects the new mode. Signing out re-renders the current page from scratch,
  // so no technician task stays on screen.
  onAuth(() => { label.textContent = mapLabel(); renderCtxBar(); route(); });
  initChrome();                              // pinned / automatically hiding filter bar and menu
  const status = document.getElementById("status");
  try {
    const [h, plants, ms, sc] = await Promise.all([
      getJSON("/api/health"), getJSON("/api/plants"),
      getJSON(url("/api/machines", { as_of: getCtx().day, sort: "name" })), getJSON("/api/scenarios").catch(() => ({ scenarios: [] })),
    ]);
    status.textContent = `● connected · ${h.row_counts.machine} machines`;
    status.className = "status ok";
    status.title = `database schema v${h.schema_version}`;
    shared.plants = plants;
    shared.machines = ms.machines.map((m) => ({ machine_id: m.machine_id, machine_name: m.machine_name, plant_id: m.plant_id,
                                                city: m.city, model: m.model }));
    shared.scenarios = sc.scenarios;
    const c = getCtx();
    if (!shared.machines.some((m) => m.machine_id === c.machine)) setCtx({ machine: shared.machines[0]?.machine_id }, { silent: true });
    if (c.mode === "simulation" && !shared.scenarios.some((s) => s.scenario_id === c.scenario && s.status === "ready"))
      setCtx({ mode: "historical" }, { silent: true });
  } catch (e) {
    status.textContent = "● backend not reachable";
    status.title = e.message;
    status.className = "status err";
  }
  renderCtxBar();
  onCtx((c, patch) => {
    renderCtxBar();
    if ("machine" in patch && /^#\/machine\/\d+/.test(location.hash)) {
      const tab = location.hash.split("/")[3];
      location.hash = `#/machine/${c.machine}${tab ? "/" + tab : ""}`;
      return;
    }
    if (current?.module?.onCtx && current.module.onCtx(c, patch) === true) return;   // the view updated itself
    route();
  });
  window.addEventListener("hashchange", route);
  route();
}

boot();
