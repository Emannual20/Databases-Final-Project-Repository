// Module 5 — Risk and reliability.
// Fleet ranking by an explainable heuristic score (NOT a probability), the
// factor contributions, a plant × sensor matrix, component exposure,
// reliability indicators (historical: elapsed time between recorded
// failures; Simulation: MTBF / MTTR / Ao from generated durations) and the
// chronological retrospective evaluation of the rules.
import { getJSON, url } from "../api.js";
import { getCtx, setCtx, baseParams, isSim } from "../context.js";
import { shared, setCrumbs } from "../main.js";
import { panel, chart, esc, fmtN, fmtPct, fmtSigned, errorBlock, loadingBlock, provs, bandChip, BAND_COLOR, css, series, empty,
         downloadCSV, kpi, machineLink, METRIC_LABEL } from "../components.js";

const FACTOR_COLOR = () => ({ drift: css("--s1"), anomalies: css("--s2"), errors: css("--s4"), failures: css("--s8"),
                              maintenance: css("--s3"), alert_age: css("--s7") });

export async function render(root, { signal }) {
  const c = getCtx();
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Module 5 · Prioritisation</div><h1>Risk & reliability</h1>
      <p>Which machines need attention first on ${esc(c.day)}, and why. The score is a transparent weighted sum of six bounded
      factors for ranking; it is <strong>not</strong> a failure probability. Click a machine for its full explanation.</p>
      <p class="hint">Supplementary to the original rule model (Q1 / daily check-in), which stays unchanged. The four bands
      (low · moderate · elevated · high) are a <em>proposed</em> extension; the story's own idea is green / yellow / red
      (marked [CHECK with Person 7]) and neither design has group approval yet. Band colours show the heuristic score, not
      the machine's operating state.</p></div></div>
    <div id="r-body">${loadingBlock(300)}</div>`;
  const host = root.querySelector("#r-body");
  let d;
  try {
    d = await getJSON(url("/api/risk/overview", { as_of: c.day }), { signal });
  } catch (e) { if (!signal.aborted) host.innerHTML = errorBlock(e); return; }
  const rank = d.ranking.filter((r) => (!c.plant || r.plant_id === c.plant) && (!c.model || r.model === c.model));
  const FC = FACTOR_COLOR();
  const BC = BAND_COLOR();
  host.innerHTML = `
    <div class="notice"><span class="provs">${provs(d.provenance)}</span> ${esc(d.score_note)}</div>
    <div class="kpis">
      ${["high", "elevated", "moderate", "low"].map((b) => kpi({ label: `${b[0].toUpperCase()}${b.slice(1)} band`, value: rank.filter((r) => r.band === b).length,
        sub: b === "low" ? `score < ${d.bands.thresholds.moderate}` : `score ≥ ${d.bands.thresholds[b]}`, cls: b === "high" ? "alert" : b === "elevated" ? "warn" : "", provenance: "derived" })).join("")}
      ${kpi({ label: "Maintenance tasks today", value: rank.filter((r) => r.task_kind === "maintenance").length, provenance: "derived", href: "#/predictive" })}
      ${kpi({ label: "Inspection tasks today", value: rank.filter((r) => r.task_kind === "inspection").length, provenance: "derived", href: "#/predictive" })}
    </div>
    <div class="grid g3">
      ${panel({ id: "r-rank", title: "Machine ranking", sub: `${rank.length} machines${c.plant || c.model ? " (filtered by context bar)" : ""} · stacked bars show each factor's contribution`,
        cls: "span2", tools: `<button class="btn small" id="r-csv">⬇ CSV</button>`, body: `<div class="chart xl" id="r-rank-chart"></div>` })}
      ${panel({ id: "r-detail", title: "Explanation", body: empty("Click a machine", "The bar or a table row.") })}
      ${panel({ id: "r-weights", title: "Factors and weights", sub: "stored in analysis_setting (configured)", provenance: ["configured"],
        body: `<table class="data"><thead><tr><th>Factor</th><th>Meaning</th><th class="num">Weight</th></tr></thead><tbody>
          ${d.factors.map((f) => `<tr><td><span class="swatch" style="background:${FC[f.key]}"></span> ${esc(f.label)}</td><td class="hint">${esc(f.meaning)}</td><td class="num">${f.weight}</td></tr>`).join("")}
          </tbody></table>` })}
      ${panel({ id: "r-matrix", title: "Factory × sensor drift matrix", sub: "machines breaching each sensor rule this morning", body: `<div class="chart short" id="r-matrix-chart"></div>` })}
      ${panel({ id: "r-comp", title: "Component exposure", sub: "recorded failures (all time ≤ as_of) and machines drifting now", body: `<div class="chart short" id="r-comp-chart"></div>` })}
      ${panel({ id: "r-table", title: "Ranking table", cls: "spanall", body: `<div class="scroll">${rankTable(rank.slice(0, 40))}</div>` })}
      <div class="spanall" id="r-rel">${loadingBlock(200)}</div>
      <div class="spanall" id="r-eval"></div>
    </div>`;
  const top = rank.slice(0, 25).reverse();
  chart(host.querySelector("#r-rank-chart"), {
    legend: { data: d.factors.map((f) => f.label) },
    grid: { left: 10, right: 30, top: 58, bottom: 20 },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => {
      const r = top[ps[0].dataIndex];
      return `<strong>${esc(r.machine_name)}</strong> · ${esc(r.city)}<br>score ${r.score} (${r.band})<br>` +
        ps.filter((p) => p.value > 0).map((p) => `${p.marker}${esc(p.seriesName)}: ${p.value.toFixed(1)}`).join("<br>");
    } },
    xAxis: { type: "value", max: 100, name: "score" },
    yAxis: { type: "category", data: top.map((r) => `${r.machine_name} · ${r.city}`), axisLabel: { fontSize: 11 } },
    series: d.factors.map((f, i) => ({ type: "bar", stack: "s", name: f.label, data: top.map((r) => +(r.contributions[f.key] || 0).toFixed(2)),
      itemStyle: { color: FC[f.key], borderColor: css("--surface"), borderWidth: 1 }, barMaxWidth: 16,
      label: i === d.factors.length - 1 ? { show: true, position: "right", formatter: (p) => top[p.dataIndex].score.toFixed(0), color: css("--text-2"), fontSize: 11 } : undefined })),
  }, { onClick: (p) => showDetail(host, top[p.dataIndex].machine_id, signal) });
  const sensors = ["volt", "rotate", "pressure", "vibration"];
  const mtx = d.plant_sensor_matrix;
  const maxV = Math.max(1, ...mtx.flatMap((r) => sensors.map((s) => r[s])));
  chart(host.querySelector("#r-matrix-chart"), {
    grid: { left: 10, right: 10, top: 10, bottom: 10 },
    tooltip: { trigger: "item", formatter: (p) => `${esc(mtx[p.value[1]].city)} · ${METRIC_LABEL[sensors[p.value[0]]]}: ${p.value[2]} of ${mtx[p.value[1]].machines} machines` },
    xAxis: { type: "category", data: sensors.map((s) => METRIC_LABEL[s]), splitArea: { show: false } },
    yAxis: { type: "category", data: mtx.map((r) => r.city) },
    visualMap: { show: false, min: 0, max: maxV, inRange: { color: [css("--surface-2"), css("--s2")] } },
    series: [{ type: "heatmap", data: mtx.flatMap((r, y) => sensors.map((s, x) => [x, y, r[s]])),
               label: { show: true, color: css("--text") }, itemStyle: { borderColor: css("--surface"), borderWidth: 2, borderRadius: 4 } }],
  }, { onClick: (p) => setCtx({ plant: mtx[p.value[1]].plant_id }) });
  chart(host.querySelector("#r-comp-chart"), {
    legend: { data: ["Recorded failures", "Machines drifting now"] }, tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    xAxis: { type: "category", data: d.components.map((x) => x.component_code) }, yAxis: { type: "value", minInterval: 1 },
    series: [
      { type: "bar", name: "Recorded failures", data: d.components.map((x) => x.failures), itemStyle: { color: series()[7], borderRadius: [4, 4, 0, 0] } },
      { type: "bar", name: "Machines drifting now", data: d.components.map((x) => x.machines_drifting_now), itemStyle: { color: series()[1], borderRadius: [4, 4, 0, 0] } },
    ],
  });
  host.querySelector("#r-csv").onclick = () => downloadCSV(`machinex-risk-${c.day}.csv`, rank.map((r) => ({
    rank: r.rank, machine_id: r.machine_id, machine: r.machine_name, city: r.city, score: r.score, band: r.band, task: r.task_kind, top_factor: r.top_factor,
    ...Object.fromEntries(Object.entries(r.contributions).map(([k, v]) => [`contrib_${k}`, v])) })));
  host.querySelectorAll("#r-table tr[data-mid]").forEach((tr) => tr.onclick = () => showDetail(host, Number(tr.dataset.mid), signal));
  if (rank.length) showDetail(host, rank.some((r) => r.machine_id === c.machine) ? c.machine : rank[0].machine_id, signal);
  reliability(host.querySelector("#r-rel"), signal);
  evaluation(host.querySelector("#r-eval"), signal);
}

// Used by the machine page's Risk tab.
export async function machineRisk(host, machineId, signal) { await showDetail(host, machineId, signal); }

function rankTable(rows) {
  return `<table class="data"><thead><tr><th class="num">#</th><th>Machine</th><th>Factory</th><th>Type</th><th class="num">Score</th><th>Band</th>
    <th>Task today</th><th>Top factor</th><th>Rules breached</th><th class="num">Failures 90 d</th><th class="num">Days since maint.</th></tr></thead><tbody>
    ${rows.map((r) => `<tr class="clickable" data-mid="${r.machine_id}"><td class="num">${r.rank}</td><td>${esc(r.machine_name)}</td><td>${esc(r.city)}</td>
      <td>${esc(r.machine_type)}</td><td class="num"><strong>${r.score.toFixed(1)}</strong></td><td>${bandChip(r.band)}</td>
      <td>${r.task_kind ? `<span class="chip ${r.task_kind}">${r.task_kind}</span>` : "—"}</td><td>${esc(r.top_factor)}</td>
      <td>${r.breaches.map((b) => esc(METRIC_LABEL[b] || b)).join(", ") || "—"}</td><td class="num">${r.failures_90d}</td><td class="num">${r.days_since_maintenance ?? "—"}</td></tr>`).join("")}
    </tbody></table>`;
}

async function showDetail(host, machineId, signal) {
  const box = host.querySelector("#r-detail .panel-body");
  box.innerHTML = loadingBlock(240);
  const c = getCtx();
  let d;
  try { d = await getJSON(url(`/api/machines/${machineId}/risk`, { as_of: c.day }), { signal }); }
  catch (e) { if (!signal.aborted) box.innerHTML = errorBlock(e); return; }
  const cur = d.current;
  const FC = FACTOR_COLOR();
  box.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
      <h4>${machineLink(d.machine.machine_id, d.machine.machine_name)} <span class="muted">· ${esc(d.machine.city)}</span></h4>${bandChip(cur.band)}</div>
    <div style="font-size:30px;font-weight:700;margin:6px 0 2px" class="tabnum">${cur.score.toFixed(1)}<small class="muted" style="font-size:13px"> / 100</small></div>
    <p class="hint" style="margin:0 0 8px">Heuristic score, not a probability.${cur.baseline_disturbed ? " A replacement in the last 7 days disturbs the baseline; breaches are suppressed." : ""}</p>
    <table class="data"><thead><tr><th>Factor</th><th class="num">Value</th><th class="num">Points</th></tr></thead><tbody>
      ${d.factors.map((f) => `<tr><td><span class="swatch" style="background:${FC[f.key]}"></span> ${esc(f.label)}</td>
        <td class="num">${(cur.factors[f.key] ?? 0).toFixed(2)}</td><td class="num"><strong>${(cur.contributions[f.key] ?? 0).toFixed(1)}</strong> / ${f.weight}</td></tr>`).join("")}
    </tbody></table>
    <h4 style="margin:12px 0 4px">Sensors vs 7-day baseline <a class="btn small" style="margin-left:6px" href="#/machine/${d.machine?.machine_id ?? d.machine_id}/ranges">Numerical thresholds →</a></h4>
    <table class="data"><tbody>${Object.entries(cur.changes).map(([s, v]) => {
      const rule = d.rules.find((r) => r.metric === s);
      return `<tr><td>${METRIC_LABEL[s]}</td><td class="num" style="color:${cur.breaches.includes(s) ? "var(--critical-ink)" : "inherit"}">${fmtSigned(v)}</td>
        <td class="hint">${rule ? `rule ${esc(rule.operator)} ${rule.threshold > 0 ? "+" : ""}${rule.threshold} %` : ""}</td><td>${cur.breaches.includes(s) ? "<strong>breach</strong>" : ""}</td></tr>`;
    }).join("")}</tbody></table>
    <dl class="kv" style="margin-top:10px"><dt>Errors last 24 h</dt><dd>${Object.entries(cur.errors_24h).map(([k, v]) => `${esc(k)} × ${v}`).join(", ") || "none"}</dd>
      <dt>Failures in 90 days</dt><dd>${cur.failures_90d}</dd><dt>Days since replacement</dt><dd>${cur.days_since_maintenance ?? "none recorded"}</dd>
      <dt>Consecutive breach mornings</dt><dd>${cur.breach_streak}</dd><dt>Task today</dt><dd>${cur.task_kind || "none"}</dd></dl>
    ${d.recommendations.length ? `<h4 style="margin:12px 0 4px">Recommended action</h4>${d.recommendations.map((r) => `<div class="notice">
      <strong>${esc(r.action)}</strong><br>${esc(METRIC_LABEL[r.sensor])} → ${esc(r.component)} · ${esc(r.specialty)}<br><span class="hint">${esc(r.tools)}</span></div>`).join("")}` : ""}
    <div class="chart short" id="r-trend"></div>
    <div class="detail-links"><a class="btn small" href="#/machine/${machineId}/sensors">Sensor charts</a><a class="btn small" href="#/machine/${machineId}/lifecycle">Lifecycle</a>
      <a class="btn small" href="#/planning">Plan maintenance</a></div>`;
  const BC = BAND_COLOR();
  chart(box.querySelector("#r-trend"), {
    grid: { left: 30, right: 10, top: 20, bottom: 24 },
    tooltip: { trigger: "axis", valueFormatter: (v) => v.toFixed(1) },
    xAxis: { type: "category", data: d.trend.map((t) => t.report_day.slice(5)) }, yAxis: { type: "value", max: 100, min: 0 },
    visualMap: { show: false, dimension: 1, pieces: [{ lt: d.bands.moderate, color: BC.low }, { gte: d.bands.moderate, lt: d.bands.elevated, color: BC.moderate },
      { gte: d.bands.elevated, lt: d.bands.high, color: BC.elevated }, { gte: d.bands.high, color: BC.high }] },
    series: [{ type: "line", name: "Score (60 days)", data: d.trend.map((t) => t.score), symbol: "none", lineStyle: { width: 2 } }],
  });
}

async function reliability(host, signal) {
  const c = getCtx();
  try {
    const d = await getJSON(url("/api/reliability", { ...baseParams(c), plant: c.plant, model: c.model }), { signal });
    const h = d.historical;
    const s = d.simulation ? { ...d.simulation, available: true } : null;
    host.innerHTML = panel({ title: "Reliability indicators", sub: "historical source vs simulated scenario, kept apart", provenance: d.provenance,
      body: `<div class="grid g2"><div>
        <h4 style="margin-bottom:6px">Historical (recorded timestamps only)</h4>
        <div class="kpis">
          ${kpi({ label: "Recorded failures", value: fmtN(h.failures), provenance: "historical_source" })}
          ${kpi({ label: "Mean time between recorded failures", value: fmtN(h.mean_elapsed_hours_between_recorded_failures, 0), unit: "h", provenance: "derived",
                  sub: `calendar time, not operating time · ${h.mean_elapsed_gaps_observed} gaps` })}
          ${kpi({ label: "Corrective replacements", value: fmtN(h.corrective_maintenance), provenance: "derived" })}
          ${kpi({ label: "Scheduled replacements", value: fmtN(h.scheduled_maintenance), provenance: "derived" })}
          ${kpi({ label: "MTBF / MTTR", na: "Unavailable", sub: esc(h.unavailable?.mttr || "the source records no repair durations") })}
        </div>
        <p class="hint">${fmtN(h.failures_per_machine_year, 2)} failures per machine-year · ${fmtN(h.maintenance_per_machine_month, 2)} replacements per machine-month</p></div>
        <div><h4 style="margin-bottom:6px">Simulated ${s?.available ? `· ${esc(s.scenario.name)}` : ""}</h4>
        ${s?.available ? `<div class="kpis">
          ${kpi({ label: "MTBF", value: fmtN(s.mtbf_h, 1), unit: "h", provenance: "simulated", cls: "sim",
                  sub: `run time ÷ ${s.failure_stops} failure stops (${s.failed_components} failed components) · all fault stops: ${fmtN(s.mtbf_all_stops_h, 1)} h`,
                  title: s.definitions?.mtbf })}
          ${kpi({ label: "Mean time to restoration (MTTR)", value: fmtN(s.mean_time_to_restoration_h, 2), unit: "h", provenance: "simulated", cls: "sim",
                  sub: "stop start → released for production, incl. waits", title: s.definitions?.mean_time_to_restoration })}
          ${kpi({ label: "Mean active repair time", value: fmtN(s.mean_active_repair_h, 2), unit: "h", provenance: "simulated", cls: "sim",
                  sub: "hands-on repair only, no waiting", title: s.definitions?.mean_active_repair })}
          ${kpi({ label: "Mean waiting time", value: fmtN(s.mean_waiting_h == null ? null : s.mean_waiting_h * 60, 0), unit: "min", provenance: "simulated", cls: "sim",
                  sub: "technician + spare parts", title: s.definitions?.mean_waiting })}
          ${kpi({ label: "Mean fault downtime", value: fmtN(s.mean_fault_downtime_h, 2), unit: "h", provenance: "simulated", cls: "sim",
                  sub: "lost scheduled time per failure stop", title: s.definitions?.mean_fault_downtime })}
          ${kpi({ label: "Mean technician wait", value: fmtN(s.mean_wait_technician_h == null ? null : s.mean_wait_technician_h * 60, 0), unit: "min", provenance: "simulated", cls: "sim" })}
          ${kpi({ label: "Mean parts wait", value: fmtN(s.mean_wait_parts_h == null ? null : s.mean_wait_parts_h * 60, 0), unit: "min", provenance: "simulated", cls: "sim" })}
          ${kpi({ label: "Failure rate", value: fmtN(s.failure_rate_per_1000h, 2), unit: "/1000 h", provenance: "simulated", cls: "sim" })}
          ${kpi({ label: "Operational availability", value: fmtPct(s.operational_availability), provenance: "simulated", cls: "sim" })}
          ${kpi({ label: "Planned downtime", value: fmtN(s.planned_downtime_h, 1), unit: "h", provenance: "simulated", cls: "sim" })}
          ${kpi({ label: "Unplanned downtime", value: fmtN(s.unplanned_downtime_h, 1), unit: "h", provenance: "simulated", cls: "sim" })}
        </div>${s.failures_at_as_of_boundary ? `<p class="hint">${s.failures_at_as_of_boundary} recorded failure(s) at exactly the as-of reading: counted in the historical figures above, but the simulated stop starts at the as-of moment, so it belongs to the next window (its duration is not known yet).</p>` : ""}` : `<div class="empty"><strong>${isSim(c) ? "Scenario has no data in this period" : "Switch to Simulation mode"}</strong>
          MTBF, MTTR and availability need operating time and repair durations, which only a simulated scenario provides.</div>`}</div></div>
        ${s?.definitions ? `<details style="margin-top:8px"><summary>Definitions</summary><dl class="kv" style="margin-top:8px">${Object.entries(s.definitions).map(([k, v]) =>
          `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl></details>` : ""}` });
  } catch (e) { if (!signal.aborted) host.innerHTML = errorBlock(e); }
}

async function evaluation(host, signal) {
  const c = getCtx();
  host.innerHTML = panel({ id: "r-ev", title: "Retrospective evaluation of the rules",
    sub: "chronological: each morning's flags vs a failure in the next 24 h. Outcomes are used only for scoring.",
    tools: `<label class="field" style="flex-direction:row;align-items:center;gap:6px">From <input type="date" id="ev-from" value="2015-02-01"></label>
      <label class="field" style="flex-direction:row;align-items:center;gap:6px">To <input type="date" id="ev-to" value="${c.day < "2015-02-15" ? "2015-05-31" : c.day}"></label>
      <button class="btn small primary" id="ev-run">Run evaluation</button>`,
    body: `<div id="ev-out" class="hint">Runs over a past window (about 2 s for four months). It never changes any prediction.</div>` });
  host.querySelector("#ev-run").onclick = async () => {
    const out = host.querySelector("#ev-out");
    out.innerHTML = `<span class="spinner"></span>Evaluating…`;
    try {
      const f = host.querySelector("#ev-from").value, t = host.querySelector("#ev-to").value;
      const d = await getJSON(url("/api/risk/evaluation", { as_of: t, from: f, to: t, retrospective: 1 }), { signal });
      out.innerHTML = `<div class="notice warn">${esc(d.warning)}</div>
        <p>${fmtN(d.machine_mornings)} machine-mornings, ${d.positives} with a failure in the next ${d.horizon_days * 24} h (base rate ${fmtPct(d.base_rate, 2)}).</p>
        <table class="data"><thead><tr><th>Rule</th><th class="num">Flagged</th><th class="num">TP</th><th class="num">FP</th><th class="num">FN</th>
        <th class="num">Precision</th><th class="num">Recall</th><th class="num">False-positive rate</th></tr></thead><tbody>
        ${d.results.map((r) => `<tr><td>${esc(r.rule)}</td><td class="num">${r.flagged}</td><td class="num">${r.tp}</td><td class="num">${r.fp}</td><td class="num">${r.fn}</td>
          <td class="num">${fmtPct(r.precision)}</td><td class="num">${fmtPct(r.recall)}</td><td class="num">${fmtPct(r.false_positive_rate, 2)}</td></tr>`).join("")}</tbody></table>
        <p class="hint">The dataset itself is simulated (Azure PdM). High scores on it show the rule matches the generator's failure pattern, not field performance.</p>`;
    } catch (e) { if (!signal.aborted) out.innerHTML = errorBlock(e); }
  };
}
