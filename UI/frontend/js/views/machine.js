// Machine page: one machine across all modules, in tabs.
//   #/machine/<id>            overview (Rayan's machine panel, bounded by as_of)
//   #/machine/<id>/sensors    sensor analytics
//   (#/machine/<id>/lifecycle was removed from the interface after the group's review; main.js redirects
//    it to #/machine/<id>, whose overview keeps the recent errors, failures and replacements.)
//   #/machine/<id>/risk       risk explanation
//   #/machine/<id>/states     simulated state timeline (Simulation mode)
import { getCtx, setCtx, isSim } from "../context.js";
import { shared, setCrumbs } from "../main.js";
import { machineDetailHTML } from "../detail.js";
import { getJSON } from "../api.js";
import { esc, errorBlock, loadingBlock } from "../components.js";
import { loadThresholds } from "../thresholds.js";
import { loadAlertRegister } from "../alerts.js";

const TABS = [["", "Overview"], ["sensors", "Sensor analytics"], ["risk", "Risk"], ["states", "States & OEE"]];

export async function render(root, { params, signal }) {
  const id = Number(params[0]);
  const tab = params[1] === "ranges" ? "" : (params[1] || "");
  // Announce it, so the context bar and every other module follow (main.js
  // sees the hash already matches and does not re-route).
  if (getCtx().machine !== id) setCtx({ machine: id });
  const m = shared.machines.find((x) => x.machine_id === id);
  setCrumbs([{ label: "Machine explorer", href: "#/explorer" }, { label: m ? `${m.machine_name} · ${m.city}` : `#${id}`, href: `#/machine/${id}` },
             ...(tab ? [{ label: TABS.find((t) => t[0] === tab)?.[1] || tab }] : [])]);
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Machine #${id}</div><h1>${esc(m?.machine_name || `Machine ${id}`)} <span class="muted">· ${esc(m?.city || "")}</span></h1></div>
      <div class="panel-tools"><a class="btn small" href="#/site/${m?.plant_id}/machine/${id}">On the factory floor</a><a class="btn small" href="#/factory3d">In 3D</a><a class="btn small" href="#/work-orders/new/${id}">Create work order</a></div></div>
    <nav class="tabs">${TABS.map(([k, l]) => `<a href="#/machine/${id}${k ? "/" + k : ""}" class="${k === tab ? "on" : ""}">${l}</a>`).join("")}</nav>
    <div id="mt-body">${loadingBlock(300)}</div>`;
  const host = root.querySelector("#mt-body");
  if (tab === "sensors") {
    host.innerHTML = `<div class="panel-tools" style="margin-bottom:8px"><label class="toggle"><input type="checkbox" id="retro"> Retrospective view</label>
      <button class="btn small" id="reset">↺ Reset zoom</button><button class="btn small" id="csv">⬇ CSV</button></div><div id="mt-s"></div>`;
    const s = await import("./sensors.js");
    return s.sensorWorkspace(host.querySelector("#mt-s"), id, { signal, root: host });
  }
  if (tab === "risk") {
    host.innerHTML = `<div class="grid g2"><section class="panel" id="r-detail"><div class="panel-head"><h3>Risk explanation</h3></div><div class="panel-body"></div></section></div>`;
    return riskTab(host, id, signal);
  }
  if (tab === "states") {
    if (!isSim()) { host.innerHTML = `<div class="notice">The machine state timeline is simulated data. Switch the data mode to <strong>Simulation</strong> in the context bar, or open <a href="#/oee">States & OEE</a>.</div>`; return; }
    location.hash = "#/oee";
    return;
  }
  try {
    host.innerHTML = `<div id="mt-thr"></div>
      <section class="panel" id="mt-alerts"><div class="panel-head"><h3>Recorded alerts for this machine</h3>
        <span class="hint">alert table, up to ${esc(getCtx().day)} 06:00 · immediate alerts (database trigger) and check-in tasks · not work orders</span></div>
        <p class="hint" style="margin:0 12px 8px">Two separate assessments of this machine. The operating ranges above are the
          <strong>historical trend</strong> (24-hour average vs 7-day baseline, the daily check-in). An <strong>immediate alert</strong> below means
          one single reading breached a rule. Both can be true at once: a normal 24-hour average does not mean an abnormal reading
          never happened, and a drifting average needs no single extreme reading. The register shows both kinds:
          <strong>immediate telemetry alerts</strong> and <strong>historical predictive alerts</strong>. For the same rule there can be one of
          each: two detection methods, possibly one physical problem, each with its own status.</p>
        <div class="panel-body"></div></section>
      <div id="mt-detail">${loadingBlock(200)}</div>`;
    const thr = loadThresholds(host.querySelector("#mt-thr"), id, getCtx().day, { signal });
    const al = loadAlertRegister(host.querySelector("#mt-alerts .panel-body"), { day: getCtx().day, machine: id, signal, scope: "machine" });
    const d = await getJSON(`/api/machines/${id}?as_of=${encodeURIComponent(getCtx().day)}`, { signal });
    host.querySelector("#mt-detail").innerHTML = `<div class="panel"><div class="panel-body machine-detail">${machineDetailHTML(d)}</div></div>`;
    await Promise.all([thr, al]);
    if (location.hash.includes("ranges")) host.querySelector("#sensor-ranges")?.scrollIntoView();
  } catch (e) { if (!signal.aborted) host.innerHTML = errorBlock(e); }
}

async function riskTab(host, id, signal) {
  // Reuse the risk module's explanation panel and the reliability block.
  const risk = await import("./risk.js");
  await risk.machineRisk(host, id, signal);
}
