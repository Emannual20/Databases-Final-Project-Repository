// Reports: a printable management summary for the selected as-of day and
// context (print to PDF from the browser), plus the API reference served
// by the backend itself (/api/docs).
import { getJSON, url } from "../api.js";
import { getCtx, baseParams, isSim } from "../context.js";
import { shared } from "../main.js";
import { esc, fmtN, fmtPct, errorBlock, loadingBlock, provs, bandChip, panel, METRIC_LABEL } from "../components.js";

export async function render(root, { signal }) {
  const c = getCtx();
  const plant = shared.plants.find((p) => p.plant_id === c.plant);
  root.innerHTML = `
    <div class="page-head no-print"><div><div class="eyebrow">Reports · extended application</div><h1>Operational analytics report</h1>
      <p>A printable summary of the current selection. Use the button (or Ctrl+P) and choose “Save as PDF”.</p>
      <div class="notice warn" style="margin-top:8px"><strong>Not the official monthly report.</strong> The charter's monthly summary for
        Katharina Brenner is produced from a Parquet export with DuckDB, never from the live database (backlog T-20, Person 6).
        This page is an optional extension that reads the local SQLite copy directly; it does not fulfil T-20.</div></div>
      <div class="panel-tools"><button class="btn primary" id="rp-print">🖨 Print / save as PDF</button></div></div>
    <div class="tabs no-print"><button class="on" data-t="report">Operational analytics report</button><button data-t="api">API reference</button></div>
    <div id="rp-body">${loadingBlock(400)}</div>`;
  root.querySelector("#rp-print").onclick = () => window.print();   // no inline handler: the CSP forbids them
  root.querySelectorAll("[data-t]").forEach((b) => b.onclick = () => {
    root.querySelectorAll("[data-t]").forEach((x) => x.classList.toggle("on", x === b));
    b.dataset.t === "api" ? api(root.querySelector("#rp-body"), signal) : report(root.querySelector("#rp-body"), c, plant, signal);
  });
  await report(root.querySelector("#rp-body"), c, plant, signal);
}

async function report(host, c, plant, signal) {
  host.innerHTML = loadingBlock(400);
  let ov, risk, rel;
  try {
    [ov, risk, rel] = await Promise.all([
      getJSON(url("/api/analytics/overview", { ...baseParams(c), plant: c.plant, model: c.model }), { signal }),
      getJSON(url("/api/risk/overview", { as_of: c.day }), { signal }),
      getJSON(url("/api/reliability", { ...baseParams(c), plant: c.plant, model: c.model }), { signal }),
    ]);
  } catch (e) { if (!signal.aborted) host.innerHTML = errorBlock(e); return; }
  const k = ov.kpis;
  const rank = risk.ranking.filter((r) => (!c.plant || r.plant_id === c.plant) && (!c.model || r.model === c.model)).slice(0, 10);
  const sim = ov.simulation?.available ? ov.simulation : null;
  const h = rel.historical, s = rel.simulation;
  host.innerHTML = `<article class="panel"><div class="panel-body" style="padding:24px 28px;max-width:1000px">
    <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:20px;border-bottom:2px solid var(--text);padding-bottom:10px;margin-bottom:14px">
      <div><div class="eyebrow">MachineX · RICE &amp; SHINE</div><h1 style="font-size:24px">Operational analytics report</h1>
        <p class="hint" style="margin:2px 0 0">Extended application · local SQLite copy · not the official T-20 monthly report (Parquet → DuckDB)</p>
        <p class="hint" style="margin:4px 0 0">${esc(plant ? `Factory ${plant.city}` : "All factories")}${c.model ? ` · ${esc(c.model)}` : ""} · as of ${esc(ov.as_of)} · period ${esc(ov.period.from.slice(0, 10))} → ${esc(ov.period.to.slice(0, 10))}</p></div>
      <div style="text-align:right">${provs(ov.provenance)}<div class="hint" style="margin-top:4px">${isSim(c) && sim ? `Simulation: ${esc(sim.scenario.name)}` : "Historical analytics"}</div></div></div>
    <h3>1. Summary</h3>
    <p>${k.machines} machines in ${k.factories} factories. At the 06:00 reading, <strong>${k.machines_needing_maintenance}</strong> machines need maintenance
      (${k.maintenance_tasks} maintenance tasks) and <strong>${k.machines_needing_inspection}</strong> need inspection only (${k.inspection_tasks} inspection tasks in total); ${k.machines_with_anomalies} show a sensor-rule breach. In the period the source records
      ${fmtN(k.failures)} failures, ${fmtN(k.maintenance)} replacements and ${fmtN(k.errors)} error events. The most failure-prone component is ${esc(k.most_failure_prone_component || "—")}.</p>
    <h3 style="margin-top:14px">2. Machines to act on first</h3>
    <table class="data"><thead><tr><th>#</th><th>Machine</th><th>Factory</th><th class="num">Score</th><th>Band</th><th>Task</th><th>Rules breached</th></tr></thead><tbody>
      ${rank.map((r) => `<tr><td>${r.rank}</td><td>${esc(r.machine_name)}</td><td>${esc(r.city)}</td><td class="num">${r.score.toFixed(1)}</td><td>${bandChip(r.band)}</td>
        <td>${esc(r.task_kind || "—")}</td><td>${r.breaches.map((b) => METRIC_LABEL[b]).join(", ") || "—"}</td></tr>`).join("")}</tbody></table>
    <p class="hint">${esc(risk.score_note)}</p>
    <h3 style="margin-top:14px">3. Failures by component and factory</h3>
    <div class="grid g2"><table class="data"><tbody>${ov.charts.failures_by_component.map((r) => `<tr><td>${esc(r.label)}</td><td class="num">${r.failures}</td></tr>`).join("")}</tbody></table>
      <table class="data"><tbody>${ov.charts.failures_by_plant.map((r) => `<tr><td>${esc(r.label)}</td><td class="num">${r.failures}</td><td class="num hint">${r.per_machine} / machine</td></tr>`).join("")}</tbody></table></div>
    <h3 style="margin-top:14px">4. Reliability</h3>
    <p>Historical: mean elapsed time between recorded failures <strong>${fmtN(h.mean_elapsed_hours_between_recorded_failures, 0)} h</strong> (calendar time, ${h.mean_elapsed_gaps_observed} gaps);
      ${fmtN(h.corrective_maintenance)} corrective and ${fmtN(h.scheduled_maintenance)} scheduled replacements. MTBF and MTTR are unavailable from the source because it records no operating time or repair durations.</p>
    ${s ? `<p>Simulated (${esc(s.scenario.name)}): MTBF ${fmtN(s.mtbf_h, 1)} h, mean time to restoration ${fmtN(s.mean_time_to_restoration_h, 2)} h
      (active repair ${fmtN(s.mean_active_repair_h, 2)} h, waiting ${fmtN(s.mean_waiting_h * 60, 0)} min), operational availability ${fmtPct(s.operational_availability)},
      mean technician wait ${fmtN(s.mean_wait_technician_h * 60, 0)} min.</p>` : ""}
    ${sim ? `<h3 style="margin-top:14px">5. OEE (simulated)</h3>
      <p>OEE <strong>${fmtPct(sim.total.oee)}</strong> = availability ${fmtPct(sim.total.availability)} × performance ${fmtPct(sim.total.performance)} × quality ${fmtPct(sim.total.quality)}, pooled over machines.</p>
      <table class="data"><tbody>${sim.by_plant.map((g) => `<tr><td>${esc(g.label)}</td><td class="num">${fmtPct(g.oee)}</td></tr>`).join("")}</tbody></table>` : ""}
    <h3 style="margin-top:14px">${sim ? 6 : 5}. Data and limitations</h3>
    <ul class="hint" style="margin:4px 0 0 18px;padding:0"><li>Historical data: Microsoft Azure predictive-maintenance dataset, itself simulated; not verified factory measurements.</li>
      <li>No value uses data after the as-of reading (${esc(ov.as_of)}).</li>
      <li>OEE, downtime, MTTR and machine states exist only in simulated scenarios and are labelled as such.</li>
      <li>Supply links, plants and products are the case company's fictional facts.</li></ul>
    <p class="hint" style="margin-top:16px">Generated by the local MachineX development copy.</p>
  </div></article>`;
}

async function api(host, signal) {
  host.innerHTML = loadingBlock(300);
  try {
    const d = await getJSON("/api/docs", { signal });
    host.innerHTML = panel({ title: "API reference", sub: `${d.routes.length} routes served by UI/backend/app.py · GET routes never write`,
      body: `<table class="data"><thead><tr><th>Method</th><th>Path</th><th>Writes</th><th>Description</th></tr></thead><tbody>
        ${d.routes.map((r) => `<tr><td><span class="chip ${r.method === "GET" ? "info" : "moderate"}">${esc(r.method)}</span></td><td><code>${esc(r.path)}</code></td>
          <td>${r.writes ? "<strong>yes</strong>" : "no"}</td><td class="hint">${esc(r.summary)}</td></tr>`).join("")}</tbody></table>` });
  } catch (e) { if (!signal.aborted) host.innerHTML = errorBlock(e); }
}
