// Module 1 — Industrial Management Dashboard.
import { getJSON, url } from "../api.js";
import { getCtx, setCtx, baseParams, isSim } from "../context.js";
import { kpi, panel, chart, bindHrefs, provs, esc, fmtN, fmtPct, errorBlock, loadingBlock, series, BAND_COLOR, css,
         fullscreenButton, downloadCSV, empty } from "../components.js";

export async function render(root, { signal }) {
  const c = getCtx();
  const params = { ...baseParams(c), period: c.period === "24h" || c.period === "7d" ? c.period : c.period, plant: c.plant, model: c.model };
  if (!["24h", "7d", "30d", "90d", "all", "custom"].includes(params.period)) params.period = "90d";
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Module 1 · Executive view</div><h1>Management overview</h1>
      <p>Fleet condition, failures and maintenance for the selected factory, machine type and period, as of the
      ${esc(c.day)} 06:00 reading. Click a card or a chart to open the matching detail.</p></div>
      <div class="panel-tools"><button class="btn small" id="export">⬇ Export KPIs</button></div></div>
    <div id="kpis" class="kpis">${loadingBlock(90)}</div>
    <div id="charts" class="grid g3"></div>`;
  let d;
  try {
    d = await getJSON(url("/api/analytics/overview", params), { signal });
  } catch (e) {
    if (signal.aborted) return;
    root.querySelector("#kpis").innerHTML = errorBlock(e);
    return;
  }
  const k = d.kpis;
  const per = `${d.period.from.slice(0, 10)} → ${d.period.to.slice(0, 10)}`;
  const sim = d.simulation;
  const simCards = sim && sim.available ? [
    kpi({ label: "OEE", value: fmtPct(sim.total.oee), provenance: "simulated", href: "#/oee", cls: "sim", sub: `${esc(sim.scenario.name)}` }),
    kpi({ label: "Availability", value: fmtPct(sim.total.availability), provenance: "simulated", href: "#/oee", cls: "sim" }),
    kpi({ label: "Performance", value: fmtPct(sim.total.performance), provenance: "simulated", href: "#/oee", cls: "sim" }),
    kpi({ label: "Quality", value: fmtPct(sim.total.quality), provenance: "simulated", href: "#/oee", cls: "sim" }),
    kpi({ label: "Fault downtime", value: fmtN(sim.downtime_h.FAULT || 0, 1), unit: "h", provenance: "simulated", href: "#/oee", cls: "sim",
          sub: "inside scheduled shifts" }),
    kpi({ label: "Maintenance downtime", value: fmtN(sim.downtime_h.MAINTENANCE || 0, 1), unit: "h", provenance: "simulated", href: "#/oee", cls: "sim" }),
  ] : [
    kpi({ label: "OEE / availability", na: sim ? "Scenario outside period" : "Unavailable in historical mode",
          sub: sim ? esc(sim.reason) : "The source has no shift, state or part-count data. Switch to Simulation mode.", href: "#/oee" }),
    kpi({ label: "Downtime", na: "Unavailable in historical mode", sub: "Source records timestamps only, no durations", href: "#/oee" }),
  ];
  root.querySelector("#kpis").innerHTML = [
    kpi({ label: "Factories", value: k.factories, provenance: "historical_source", href: "#/network" }),
    kpi({ label: "Machines", value: k.machines, provenance: "historical_source", href: "#/explorer" }),
    kpi({ label: "Machines with anomalies", value: k.machines_with_anomalies, provenance: "derived", href: "#/risk",
          cls: k.machines_with_anomalies ? "warn" : "", sub: "rule breach at 06:00" }),
    kpi({ label: "Machines needing maintenance", value: k.machines_needing_maintenance, provenance: "derived", href: "#/predictive",
          cls: k.machines_needing_maintenance ? "alert" : "",
          sub: `${k.maintenance_tasks ?? "—"} maintenance task${k.maintenance_tasks === 1 ? "" : "s"} · drift + matching error`,
          title: "MACHINES, each counted once by its most severe task. The daily check-in counts TASKS: one per breached sensor, " +
                 "so one machine can have several tasks (e.g. rotation and vibration). Both numbers are correct; they count different things." }),
    kpi({ label: "Machines needing inspection only", value: k.machines_needing_inspection, provenance: "derived", href: "#/predictive",
          cls: k.machines_needing_inspection ? "warn" : "",
          sub: `${k.inspection_tasks ?? "—"} inspection task${k.inspection_tasks === 1 ? "" : "s"} (all machines) · drift only`,
          title: "MACHINES whose breaches all lack the matching error. Inspection TASKS also include the drift-only sensors of " +
                 "machines that already need maintenance, so the task count can be higher than the machine count." }),
    kpi({ label: "Components needing attention", value: k.components_needing_attention, provenance: "derived", href: "#/risk",
          sub: "one per breached sensor (sensor → component)", title: "volt→comp1, rotate→comp2, pressure→comp3, vibration→comp4 (original mapping)" }),
    kpi({ label: "Recorded open alerts", value: k.recorded_open_alerts, provenance: "derived", href: "#/predictive",
          sub: `immediate ${k.open_immediate_alerts ?? "—"} · check-in ${k.open_checkin_tasks ?? "—"} · on ${k.machines_with_open_alerts ?? "—"} machine${k.machines_with_open_alerts === 1 ? "" : "s"} · backlog > 1 day: ${k.alert_backlog}`,
          title: d.notes.recorded_open_alerts }),
    kpi({ label: "Failures", value: fmtN(k.failures), provenance: "historical_source", href: "#/risk", sub: per }),
    kpi({ label: "Maintenance events", value: fmtN(k.maintenance), provenance: "historical_source", href: "#/planning", sub: per }),
    kpi({ label: "Error events", value: fmtN(k.errors), provenance: "historical_source", href: "#/sensors", sub: per }),
    kpi({ label: "Mean days between recorded failures", value: fmtN(k.mean_days_between_recorded_failures, 1), unit: "d",
          provenance: "derived", sub: "calendar gap, not MTBF", title: d.notes.mean_days_between_recorded_failures, href: "#/risk" }),
    kpi({ label: "Most failure-prone component", value: esc(k.most_failure_prone_component || "—"), provenance: "historical_source",
          sub: "in the period", href: "#/risk" }),
    ...simCards,
  ].join("");
  bindHrefs(root);
  root.querySelector("#export").onclick = () => downloadCSV(`machinex-kpis-${c.day}.csv`,
    Object.entries(k).map(([key, value]) => ({ key, value, as_of: d.as_of, period_from: d.period.from, period_to: d.period.to })));

  const ch = d.charts;
  const S = series();
  const panels = [
    ["p-plant", "Failures by factory", `per machine · ${per}`, ["historical_source"], ""],
    ["p-type", "Failures by machine type", per, ["historical_source"], ""],
    ["p-comp", "Failures by component", per, ["historical_source"], ""],
    ["p-pareto", "Pareto of failure causes", "component × machine type: share and cumulative share", ["historical_source", "derived"], "span2"],
    ["p-risk", "Machine risk distribution", "heuristic score at 06:00 (not a probability)", ["derived"], ""],
    ["p-monthly", "Monthly failures and maintenance", "2015 up to as_of", ["historical_source"], "span2"],
    ["p-errors", "Monthly error events", "2015 up to as_of", ["historical_source"], ""],
    ["p-anom", "Sensor anomaly trend", "machines breaching a rule each morning", ["derived"], "span2"],
    ["p-maint", "Maintenance frequency by component", "corrective (same time as a failure) vs scheduled", ["historical_source", "derived"], ""],
    ["p-alerts", "Alert distribution today", "tasks the rule model raises at 06:00, by sensor", ["derived"], ""],
    ["p-tech", "Maintenance workload by technician", "today's tasks by suggested technician (original check-in rule)", ["derived"], ""],
    ["p-factory", "Factory comparison", "normalised per machine", ["historical_source", "derived"], ""],
  ];
  if (sim && sim.available) {
    panels.push(["p-oee", "OEE by factory", `pooled · ${esc(sim.scenario.name)}`, ["simulated"], ""]);
    panels.push(["p-down", "Downtime distribution", "availability losses inside shifts, hours", ["simulated"], "span2"]);
  }
  root.querySelector("#charts").innerHTML = panels.map(([id, t, sub, pv, cls]) =>
    panel({ id, title: t, sub, provenance: pv, cls, body: id === "p-factory" ? "" : `<div class="chart${id === "p-pareto" || id === "p-monthly" ? "" : ""}"></div>` })).join("");
  const el = (id) => root.querySelector(`#${id} .chart`);
  const bar = (cats, data, color, name = "") => ({
    xAxis: { type: "category", data: cats, axisLabel: { interval: 0, hideOverlap: true } }, yAxis: { type: "value", minInterval: 1 },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    series: [{ type: "bar", name, data, itemStyle: { color, borderRadius: [4, 4, 0, 0] }, barMaxWidth: 38 }],
  });

  const goPlant = (pid) => { setCtx({ plant: pid }, { silent: true }); location.hash = "#/explorer"; };
  const plantOpt = bar(ch.failures_by_plant.map((r) => r.label), ch.failures_by_plant.map((r) => ({ value: r.failures, pid: r.plant_id, pm: r.per_machine })), S[0], "Failures");
  plantOpt.tooltip = { trigger: "axis", axisPointer: { type: "shadow" },
    formatter: (ps) => ps.map((p) => `${esc(p.name)}<br>${p.data.value} failures · ${p.data.pm} per machine<br><i>click: open in explorer</i>`).join("") };
  chart(el("p-plant"), plantOpt, { onClick: (p) => goPlant(p.data.pid) });
  chart(el("p-type"), bar(ch.failures_by_type.map((r) => r.label), ch.failures_by_type.map((r) => ({ value: r.failures, model: r.model })), S[1], "Failures"),
    { onClick: (p) => { setCtx({ model: p.data.model }, { silent: true }); location.hash = "#/explorer"; } });
  chart(el("p-comp"), bar(ch.failures_by_component.map((r) => r.label), ch.failures_by_component.map((r) => r.failures), S[2], "Failures"),
    { onClick: () => { location.hash = "#/risk"; } });
  const total = ch.pareto.reduce((a, r) => a + r.n, 0) || 1;
  chart(el("p-pareto"), {
    legend: { data: ["Share of failures", "Cumulative share"] },
    xAxis: { type: "category", data: ch.pareto.map((r) => r.label), axisLabel: { rotate: 35, fontSize: 10.5 } },
    yAxis: { type: "value", max: 100, axisLabel: { formatter: "{value} %" } },
    tooltip: { trigger: "axis", formatter: (ps) => `${esc(ps[0].name)}<br>${ch.pareto[ps[0].dataIndex].n} failures (${ps[0].value.toFixed(1)} %)<br>cumulative ${ps[1]?.value ?? ""} %` },
    series: [
      { type: "bar", name: "Share of failures", data: ch.pareto.map((r) => +(100 * r.n / total).toFixed(2)), itemStyle: { color: S[0], borderRadius: [4, 4, 0, 0] } },
      { type: "line", name: "Cumulative share", data: ch.pareto.map((r) => r.cum_pct), symbolSize: 6, lineStyle: { width: 2, color: S[1] }, itemStyle: { color: S[1] },
        markLine: { silent: true, symbol: "none", lineStyle: { type: "dashed", color: css("--text-3") }, data: [{ yAxis: 80 }], label: { formatter: "80 %" } } },
    ],
  });
  const BC = BAND_COLOR();
  const bandOf = (i) => (i >= 6 ? "high" : i >= 4 ? "elevated" : i >= 2 ? "moderate" : "low");
  chart(el("p-risk"), {
    xAxis: { type: "category", data: ch.risk_distribution.map((r) => r.label), name: "score" }, yAxis: { type: "value", minInterval: 1, name: "machines" },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    series: [{ type: "bar", name: "Machines", data: ch.risk_distribution.map((r, i) => ({ value: r.machines, itemStyle: { color: BC[bandOf(i)], borderRadius: [4, 4, 0, 0] } })) }],
  }, { onClick: () => { location.hash = "#/risk"; } });
  chart(el("p-monthly"), {
    legend: { data: ["Failures", "Maintenance"] },
    xAxis: { type: "category", data: ch.monthly.map((r) => r.month) }, yAxis: { type: "value" },
    series: [
      { type: "line", name: "Failures", data: ch.monthly.map((r) => r.failures), symbolSize: 7, lineStyle: { width: 2 }, itemStyle: { color: S[7] } },
      { type: "line", name: "Maintenance", data: ch.monthly.map((r) => r.maintenance), symbolSize: 7, lineStyle: { width: 2 }, itemStyle: { color: S[0] } },
    ],
  });
  chart(el("p-errors"), { xAxis: { type: "category", data: ch.monthly.map((r) => r.month) }, yAxis: { type: "value" },
    series: [{ type: "bar", name: "Errors", data: ch.monthly.map((r) => r.errors), itemStyle: { color: S[3], borderRadius: [4, 4, 0, 0] } }] });
  if (ch.anomaly_trend.length) {
    chart(el("p-anom"), {
      xAxis: { type: "category", data: ch.anomaly_trend.map((r) => r.day) }, yAxis: { type: "value", minInterval: 1, name: "machines" },
      dataZoom: [{ type: "inside" }],
      series: [{ type: "line", name: "Machines drifting", data: ch.anomaly_trend.map((r) => r.machines_drifting), areaStyle: { opacity: .15 },
                 lineStyle: { width: 2, color: S[1] }, itemStyle: { color: S[1] }, symbol: "none" }],
    }, { onClick: (p) => { setCtx({ day: p.name }); location.hash = "#/risk"; } });
  } else el("p-anom").outerHTML = empty("No anomaly history in this period", "Pick a longer period or a later date.");
  chart(el("p-maint"), {
    legend: { data: ["Corrective", "Scheduled"] }, tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    xAxis: { type: "category", data: ch.maintenance_by_component.map((r) => r.label) }, yAxis: { type: "value" },
    series: [
      { type: "bar", name: "Corrective", stack: "m", data: ch.maintenance_by_component.map((r) => r.corrective), itemStyle: { color: S[7] } },
      { type: "bar", name: "Scheduled", stack: "m", data: ch.maintenance_by_component.map((r) => r.scheduled), itemStyle: { color: S[0], borderRadius: [4, 4, 0, 0] } },
    ],
  }, { onClick: () => { location.hash = "#/planning"; } });
  const ts = ch.tasks_by_sensor;
  if (ts.length) {
    chart(el("p-alerts"), {
      legend: { data: ["Maintenance", "Inspection"] }, tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      xAxis: { type: "category", data: ts.map((r) => r.label) }, yAxis: { type: "value", minInterval: 1 },
      series: [
        { type: "bar", name: "Maintenance", stack: "t", data: ts.map((r) => r.maintenance), itemStyle: { color: css("--critical") } },
        { type: "bar", name: "Inspection", stack: "t", data: ts.map((r) => r.inspection), itemStyle: { color: css("--warning"), borderRadius: [4, 4, 0, 0] } },
      ],
    }, { onClick: () => { location.hash = "#/predictive"; } });
  } else el("p-alerts").outerHTML = empty("No rule breach this morning");
  const tw = ch.technician_tasks_today;
  if (tw.length) {
    chart(el("p-tech"), {
      legend: { data: ["Maintenance", "Inspection"] }, tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      grid: { left: 10 }, xAxis: { type: "value", minInterval: 1 }, yAxis: { type: "category", data: tw.map((r) => r.label) },
      series: [
        { type: "bar", name: "Maintenance", stack: "w", data: tw.map((r) => r.maintenance), itemStyle: { color: css("--critical") } },
        { type: "bar", name: "Inspection", stack: "w", data: tw.map((r) => r.inspection), itemStyle: { color: css("--warning"), borderRadius: [0, 4, 4, 0] } },
      ],
    }, { onClick: () => { location.hash = "#/planning"; } });
  } else el("p-tech").outerHTML = empty("No tasks to assign this morning");
  const fc = ch.factory_comparison;
  const mx = (key) => Math.max(...fc.map((r) => r[key] || 0), 0.0001);
  const barCell = (v, key, color) => `<td class="num"><div style="display:flex;align-items:center;gap:6px;justify-content:flex-end">
      ${fmtN(v, key === "mean_risk" ? 1 : 2)}<span style="display:inline-block;height:8px;border-radius:3px;width:${Math.round(60 * (v || 0) / mx(key))}px;background:${color}"></span></div></td>`;
  root.querySelector("#p-factory .panel-body").innerHTML = `<table class="data"><thead><tr><th>Factory</th><th class="num">Machines</th>
      <th class="num">Failures / machine</th><th class="num">Errors / machine</th><th class="num">Mean risk</th><th class="num">Tasks</th></tr></thead><tbody>
      ${fc.map((r) => `<tr class="clickable" data-pid="${r.plant_id}"><td>${esc(r.label)}</td><td class="num">${r.machines}</td>
        ${barCell(r.failures_per_machine, "failures_per_machine", S[7])}${barCell(r.errors_per_machine, "errors_per_machine", S[3])}
        ${barCell(r.mean_risk, "mean_risk", S[1])}<td class="num">${r.tasks}</td></tr>`).join("")}</tbody></table>`;
  root.querySelectorAll("#p-factory tr[data-pid]").forEach((tr) => tr.onclick = () => goPlant(Number(tr.dataset.pid)));
  if (sim && sim.available) {
    chart(el("p-oee"), {
      xAxis: { type: "category", data: sim.by_plant.map((g) => g.label) }, yAxis: { type: "value", max: 100, axisLabel: { formatter: "{value} %" } },
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, valueFormatter: (v) => `${v} %` },
      series: [{ type: "bar", name: "OEE", data: sim.by_plant.map((g) => g.oee == null ? null : +(g.oee * 100).toFixed(1)),
                 itemStyle: { color: css("--prov-sim"), borderRadius: [4, 4, 0, 0] }, barMaxWidth: 40,
                 label: { show: true, position: "top", formatter: "{c} %", color: css("--text-2") } }],
    }, { onClick: () => { location.hash = "#/oee"; } });
    const dt = Object.entries(sim.downtime_h).sort((a, b) => b[1] - a[1]);
    chart(el("p-down"), {
      xAxis: { type: "category", data: dt.map(([k2]) => k2.charAt(0) + k2.slice(1).toLowerCase()) }, yAxis: { type: "value", name: "hours" },
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, valueFormatter: (v) => `${v} h` },
      series: [{ type: "bar", name: "Hours", data: dt.map(([, v]) => v), itemStyle: { color: S[6], borderRadius: [4, 4, 0, 0] } }],
    }, { onClick: () => { location.hash = "#/oee"; } });
  }
  ["p-pareto", "p-monthly", "p-anom"].forEach((id) => { const p = root.querySelector(`#${id}`); if (p) fullscreenButton(p); });
}
