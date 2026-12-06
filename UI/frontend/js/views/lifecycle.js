// Module 3 — Machine Lifecycle Timeline (vis-timeline).
// One row per event type: anomalies, recorded alerts, errors, failures,
// replacements, planned work, and (Simulation mode) simulated stops.
// Selecting an item shows its detail and links to the sensor charts at
// that moment. Proximity on the timeline is never presented as causation.
import { getJSON, url } from "../api.js";
import { getCtx, baseParams } from "../context.js";
import { shared, setCrumbs } from "../main.js";
import { panel, esc, errorBlock, loadingBlock, provs, prov, empty, downloadCSV } from "../components.js";

let tl = null;

export function dispose() { try { tl?.destroy(); } catch { /* gone */ } tl = null; }

export async function render(root, { signal }) {
  const c = getCtx();
  const m = shared.machines.find((x) => x.machine_id === c.machine);
  setCrumbs([{ label: "Machine lifecycle" }, { label: m ? m.machine_name : `#${c.machine}` }]);
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Module 3 · Event history</div>
      <h1>Lifecycle · ${esc(m?.machine_name || "")} <span class="muted">#${c.machine}</span></h1>
      <p>Everything recorded or derived for this machine up to the ${esc(c.day)} 06:00 reading. Scroll to zoom, drag to pan,
      click an item for its detail. Grouping by period comes from the Period selector (choose “Entire history” for the full year).</p></div>
      <div class="panel-tools"><a class="btn small" href="#/machine/${c.machine}/sensors">Sensor charts →</a></div></div>
    <div id="lc-body">${loadingBlock(380)}</div>`;
  await lifecycleWorkspace(root.querySelector("#lc-body"), c.machine, { signal });
}

export async function lifecycleWorkspace(host, machineId, { signal }) {
  dispose();
  const c = getCtx();
  let d;
  try {
    d = await getJSON(url(`/api/machines/${machineId}/lifecycle`, { ...baseParams(c), period: c.period === "24h" ? "7d" : c.period }), { signal });
  } catch (e) {
    if (!signal.aborted) host.innerHTML = errorBlock(e);
    return;
  }
  const counts = Object.fromEntries(d.groups.map((g) => [g.id, d.items.filter((i) => i.group === g.id).length]));
  const hidden = new Set();
  host.innerHTML = `
    <div class="notice"><span class="provs">${provs(d.provenance)}</span> ${esc(d.from)} → ${esc(d.to)} ·
      <strong>${d.items.length}</strong> items. <em>${esc(d.causality_note)}</em></div>
    <div class="chips-row" id="lc-filter" style="margin:6px 0 10px">
      ${d.groups.map((g) => `<label class="toggle chip info"><input type="checkbox" data-g="${g.id}" checked> ${esc(g.label)} (${counts[g.id]}) ${prov(g.provenance)}</label>`).join("")}
      <span class="ctx-spacer"></span>
      <button class="btn small" id="lc-fit">Fit all</button>
      <button class="btn small" id="lc-csv">⬇ CSV</button>
    </div>
    <div class="grid g3">
      <section class="panel span2"><div class="panel-body"><div id="lc-tl"></div></div></section>
      ${panel({ id: "lc-detail", title: "Selected event", body: empty("Nothing selected", "Click an item on the timeline.") })}
    </div>`;
  if (!d.items.length) { host.querySelector("#lc-tl").innerHTML = empty("No events in this period", "Choose a longer period."); return; }
  if (!window.vis) { host.querySelector("#lc-tl").innerHTML = errorBlock("vis-timeline did not load"); return; }

  const items = new window.vis.DataSet(d.items.map((i) => ({
    id: i.id, group: i.group, start: i.start.replace(" ", "T"), end: i.end ? i.end.replace(" ", "T") : undefined,
    type: i.end ? "range" : "point", content: esc(i.title), title: `${esc(i.title)}<br>${esc(i.start)}${i.end ? " → " + esc(i.end) : ""}`,
    className: `${i.group} ${i.provenance === "simulated" ? "simulated" : ""}`,
  })));
  const groups = new window.vis.DataSet(d.groups.map((g) => ({ id: g.id, content: `${esc(g.label)}` })));
  tl = new window.vis.Timeline(host.querySelector("#lc-tl"), items, groups, {
    stack: true, maxHeight: 520, minHeight: 320, zoomMin: 3600e3 * 6, orientation: "top",
    min: d.from.replace(" ", "T"), max: d.to.replace(" ", "T"), tooltip: { followMouse: true }, margin: { item: 4 },
  });
  const byId = Object.fromEntries(d.items.map((i) => [i.id, i]));
  tl.on("select", ({ items: sel }) => {
    const it = byId[sel[0]];
    const box = host.querySelector("#lc-detail .panel-body");
    if (!it) { box.innerHTML = empty("Nothing selected"); return; }
    box.innerHTML = `<h4 style="margin-bottom:6px">${esc(it.title)}</h4>${prov(it.provenance)}
      <dl class="kv" style="margin-top:10px"><dt>Start</dt><dd>${esc(it.start)}</dd>${it.end ? `<dt>End</dt><dd>${esc(it.end)}</dd>` : ""}
      ${Object.entries(it.detail || {}).map(([k, v]) => `<dt>${esc(k.replace(/_/g, " "))}</dt><dd>${esc(typeof v === "object" ? JSON.stringify(v) : v)}</dd>`).join("")}</dl>
      <div class="detail-links" style="margin-top:12px">
        <button class="btn small" id="lc-sens">Sensor charts at this moment</button>
        ${it.detail?.episode_id ? `<a class="btn small" href="#/oee">Open stop in States & OEE</a>` : ""}</div>
      <p class="hint" style="margin-top:8px">Nearby items are context only; the timeline does not establish cause.</p>`;
    box.querySelector("#lc-sens").onclick = async () => {
      (await import("./sensors.js")).focusOn(it.start);
      location.hash = `#/machine/${machineId}/sensors`;
    };
  });
  host.querySelectorAll("#lc-filter input[data-g]").forEach((cb) => cb.onchange = () => {
    cb.checked ? hidden.delete(cb.dataset.g) : hidden.add(cb.dataset.g);
    groups.update(d.groups.map((g) => ({ id: g.id, visible: !hidden.has(g.id) })));
  });
  host.querySelector("#lc-fit").onclick = () => tl.fit();
  host.querySelector("#lc-csv").onclick = () => downloadCSV(`machine-${machineId}-lifecycle.csv`,
    d.items.map((i) => ({ group: i.group, start: i.start, end: i.end, title: i.title, provenance: i.provenance, detail: JSON.stringify(i.detail) })));
}
