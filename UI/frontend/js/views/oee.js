// Module 9 — Machine state timeline, downtime analysis and OEE.
// Everything here is SIMULATED operational data (the historical source has
// no shifts, states, durations or part counts). OEE = A × P × Q with
//   planned time = scheduled − excluded (breaks / planned stops)
//   A = run ÷ planned, P = Σ(ideal cycle × count) ÷ run, Q = good ÷ total,
// pooled over machines (sum first, divide once) and never capped.
import { getJSON, url } from "../api.js";
import { getCtx, setCtx, baseParams, isSim } from "../context.js";
import { shared, setCrumbs, refreshScenarios } from "../main.js";
import { panel, chart, esc, fmtN, fmtPct, fmtDur, fmtH, errorBlock, loadingBlock, provs, kpi, css, series, empty, downloadCSV,
         fullscreenButton, toast } from "../components.js";

const page = { group: "plant", extra: [], states: null };

export async function render(root, { signal }) {
  const c = getCtx();
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Module 9 · Operations</div><h1>Machine states, downtime & OEE</h1>
      <p>Shift-level state timeline, stop episodes with their waiting and repair phases, and OEE with every term shown.
      Recorded failure and replacement timestamps anchor the simulated stops; durations, shifts and part counts are generated.</p></div></div>
    <div id="o-body"></div>`;
  const host = root.querySelector("#o-body");
  if (!isSim(c)) {
    if (!shared.scenarios.length) await refreshScenarios();
    const ready = shared.scenarios.filter((s) => s.status === "ready");
    host.innerHTML = `<div class="panel"><div class="panel-body">
      <div class="notice"><strong>Historical Analytics Mode cannot compute OEE.</strong> The source dataset records hourly telemetry and
      event timestamps only: no shift calendar, no machine states, no stop durations, no part counts and no ideal cycle times.
      Availability, Performance, Quality, MTTR and downtime would all be invented. They are calculated only in Operational Simulation
      Mode, from a seeded scenario whose every row is labelled <em>simulated</em>.</div>
      ${ready.length ? `<p>Available scenarios:</p><div class="chips-row">${ready.map((s) =>
        `<button class="btn" data-s="${s.scenario_id}">▶ ${esc(s.name)} <span class="muted">${esc(s.start_day)} → ${esc(s.end_day)}</span></button>`).join("")}</div>`
        : `<p><a class="btn primary" href="#/scenarios">Generate a scenario</a></p>`}</div></div>`;
    host.querySelectorAll("[data-s]").forEach((b) => b.onclick = () => setCtx({ mode: "simulation", scenario: Number(b.dataset.s) }));
    return;
  }
  host.innerHTML = `
    <div id="o-meta"></div>
    <div id="o-kpis" class="kpis">${loadingBlock(90)}</div>
    ${panel({ id: "o-gantt", title: "Machine state timeline", sub: "one row per machine · click a stop for its episode",
      provenance: ["simulated", "historical_source"],
      tools: `<select id="o-add" class="btn small"><option value="">+ compare machine</option>${shared.machines.filter((m) => m.machine_id !== c.machine)
        .map((m) => `<option value="${m.machine_id}">${esc(m.machine_name)} · ${esc(m.city)}</option>`).join("")}</select>
        <button class="btn small" id="o-plantrows">All machines of this factory</button>`,
      body: `<div id="o-legend" class="legend-row" style="margin-bottom:6px"></div><div class="chart tall" id="o-gantt-chart"></div>
        <p class="hint" id="o-gantt-note"></p>` })}
    <div class="grid g3" style="margin-top:14px">
      ${panel({ id: "o-episode", title: "Stop episode", body: empty("Click a fault, maintenance or inspection bar") })}
      ${panel({ id: "o-wf", title: "Time-loss waterfall", sub: "scheduled time down to fully productive time", cls: "span2", body: `<div class="chart tall" id="o-wf-chart"></div>` })}
      ${panel({ id: "o-groups", title: "OEE by group", cls: "span2",
        tools: `<div class="seg">${[["plant", "Factory"], ["model", "Machine type"], ["machine", "Machine"], ["shift", "Shift"], ["product", "Product"]]
          .map(([k, l]) => `<button data-g="${k}" class="${page.group === k ? "on" : ""}">${l}</button>`).join("")}</div>`,
        body: `<div class="chart" id="o-groups-chart"></div><div class="scroll" id="o-groups-table"></div>` })}
      ${panel({ id: "o-pareto", title: "Downtime Pareto", sub: "availability losses by cause", body: `<div class="chart tall" id="o-pareto-chart"></div>` })}
      ${panel({ id: "o-trend", title: "OEE trend", cls: "span2", body: `<div class="chart" id="o-trend-chart"></div>` })}
      ${panel({ id: "o-explain", title: "How these numbers were calculated", provenance: ["simulated", "derived"], body: "" })}
      ${panel({ id: "o-shifts", title: "Shift comparison", cls: "spanall", body: "" })}
    </div>`;
  host.querySelector("#o-add").onchange = (e) => { if (e.target.value) { page.extra = [...new Set([...page.extra, Number(e.target.value)])].slice(0, 11); gantt(host, signal); } };
  host.querySelector("#o-plantrows").onclick = () => {
    const m = shared.machines.find((x) => x.machine_id === getCtx().machine);
    page.extra = shared.machines.filter((x) => x.plant_id === m?.plant_id && x.machine_id !== m.machine_id).slice(0, 11).map((x) => x.machine_id);
    gantt(host, signal);
  };
  host.querySelectorAll("#o-groups [data-g]").forEach((b) => b.onclick = () => {
    page.group = b.dataset.g;
    host.querySelectorAll("#o-groups [data-g]").forEach((x) => x.classList.toggle("on", x === b));
    oee(host, signal, { groupsOnly: true });
  });
  fullscreenButton(host.querySelector("#o-gantt"));
  await Promise.all([oee(host, signal), gantt(host, signal)]);
}

let lastOee = null;
async function oee(host, signal, { groupsOnly = false } = {}) {
  const c = getCtx();
  let d;
  try {
    d = await getJSON(url("/api/oee", { ...baseParams(c), plant: c.plant, model: c.model, shift: c.shift, group_by: page.group }), { signal });
  } catch (e) {
    if (!signal.aborted) host.querySelector("#o-kpis").innerHTML = errorBlock(e);
    return;
  }
  lastOee = d;
  const t = d.total;
  const S = series();
  groupsChart(host, d);
  if (groupsOnly) return;
  host.querySelector("#o-meta").innerHTML = `<div class="notice sim"><span class="provs">${provs(d.provenance)}</span>
    <strong>${esc(d.scenario.name)}</strong> · profile ${esc(d.scenario.profile)} · seed ${d.scenario.seed} · window ${esc(d.from)} → ${esc(d.to)}
    ${d.window_clipped_to_scenario ? ` · <strong>clipped to the scenario dates</strong>` : ""}
    ${c.plant || c.model || c.shift ? ` · filters: ${[c.plant && `factory ${c.plant}`, c.model, c.shift].filter(Boolean).map(esc).join(", ")}` : ""}</div>`;
  const status = t.status === "ok" ? "" : `<span class="chip ${t.status === "invalid" ? "high" : "moderate"}">${esc(t.status)}</span>`;
  host.querySelector("#o-kpis").innerHTML = [
    kpi({ label: "OEE", value: fmtPct(t.oee), provenance: "simulated", cls: "sim", sub: `A × P × Q ${status}` }),
    kpi({ label: "Availability", value: fmtPct(t.availability), provenance: "simulated", cls: "sim", sub: `${fmtH(t.run_s, 0)} run ÷ ${fmtH(t.planned_s, 0)} planned` }),
    kpi({ label: "Performance", value: fmtPct(t.performance), provenance: "simulated", cls: "sim", sub: `${fmtH(t.ideal_output_s, 0)} ideal ÷ ${fmtH(t.run_s, 0)} run` }),
    kpi({ label: "Quality", value: fmtPct(t.quality), provenance: "simulated", cls: "sim", sub: `${fmtN(t.good_count)} good ÷ ${fmtN(t.total_count)}` }),
    kpi({ label: "Scheduled time", value: fmtN(t.scheduled_s / 3600, 0), unit: "h", provenance: "simulated", cls: "sim", sub: `excluded ${fmtH(t.excluded_s, 0)}` }),
    kpi({ label: "Fault downtime", value: fmtN((t.losses_s.FAULT || 0) / 3600, 1), unit: "h", provenance: "simulated", cls: "sim", sub: `${t.faults} fault stops · ${t.failures} recorded failures` }),
    kpi({ label: "Maintenance downtime", value: fmtN((t.losses_s.MAINTENANCE || 0) / 3600, 1), unit: "h", provenance: "simulated", cls: "sim", sub: `${t.maintenance_events} events` }),
    kpi({ label: "Setup + changeover", value: fmtN(((t.losses_s.SETUP || 0) + (t.losses_s.CHANGEOVER || 0)) / 3600, 1), unit: "h", provenance: "simulated", cls: "sim" }),
    kpi({ label: "Restarts", value: fmtN(t.restarts), provenance: "simulated", cls: "sim", sub: "returns to RUN after a stop" }),
    kpi({ label: "Rejects", value: fmtN(t.reject_count), provenance: "simulated", cls: "sim", sub: t.total_count ? fmtPct(t.reject_count / t.total_count, 2) : "" }),
  ].join("") + (t.issues.length ? `<div class="notice warn" style="grid-column:1/-1">Data-quality flags: ${t.issues.map(esc).join(", ")}. Values are shown as calculated, never capped.</div>` : "");

  const wf = d.waterfall;
  let run = 0;
  const base = [], vals = [], colors = [];
  for (const w of wf) {
    if (w.kind === "total" || w.kind === "subtotal" || w.kind === "result") { base.push(0); vals.push(w.hours); run = w.hours; colors.push(w === wf[wf.length - 1] ? css("--good") : S[0]); }
    else { run += w.hours; base.push(run); vals.push(-w.hours); colors.push(w.kind === "excluded" ? css("--axis") : w.kind === "availability" ? S[7] : w.kind === "performance" ? S[3] : S[4]); }
  }
  chart(host.querySelector("#o-wf-chart"), {
    grid: { left: 10, right: 20, top: 16, bottom: 10 },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => { const w = wf[ps[0].dataIndex]; return `${esc(w.label)}<br>${fmtN(Math.abs(w.hours), 1)} h · ${esc(w.kind)}`; } },
    xAxis: { type: "category", data: wf.map((w) => w.label), axisLabel: { rotate: 30, fontSize: 10.5, interval: 0 } }, yAxis: { type: "value", name: "hours" },
    series: [
      { type: "bar", stack: "w", data: base, itemStyle: { color: "transparent" }, silent: true, tooltip: { show: false } },
      { type: "bar", stack: "w", name: "Hours", data: vals.map((v, i) => ({ value: +v.toFixed(1), itemStyle: { color: colors[i], borderRadius: 3 } })),
        label: { show: true, position: "top", fontSize: 10, color: css("--text-2"), formatter: (p) => fmtN(p.value, 0) } },
    ],
  });
  const pa = d.pareto.slice(0, 12);
  chart(host.querySelector("#o-pareto-chart"), {
    grid: { left: 10, right: 30, top: 24, bottom: 10 },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => `${esc(pa[ps[0].dataIndex].cause)}<br>${fmtN(pa[ps[0].dataIndex].hours, 1)} h · cumulative ${pa[ps[0].dataIndex].cum_pct} %` },
    xAxis: { type: "value", name: "h" }, yAxis: { type: "category", inverse: true, data: pa.map((p) => p.cause), axisLabel: { fontSize: 10.5, width: 130, overflow: "truncate" } },
    series: [{ type: "bar", name: "Hours", data: pa.map((p) => p.hours), itemStyle: { color: S[7], borderRadius: [0, 4, 4, 0] },
               label: { show: true, position: "right", formatter: (p) => `${pa[p.dataIndex].cum_pct}%`, fontSize: 10, color: css("--text-3") } }],
  });
  chart(host.querySelector("#o-trend-chart"), {
    legend: { data: ["OEE", "Availability", "Performance", "Quality"] },
    tooltip: { trigger: "axis", valueFormatter: (v) => (v == null ? "—" : `${v} %`) },
    xAxis: { type: "category", data: d.trend.map((r) => r.group) }, yAxis: { type: "value", min: (v) => Math.max(0, Math.floor(v.min / 10) * 10), max: 100, axisLabel: { formatter: "{value} %" } },
    series: [["OEE", "oee", css("--prov-sim")], ["Availability", "availability", S[0]], ["Performance", "performance", S[1]], ["Quality", "quality", S[2]]].map(([n, k, col], i) => ({
      type: "line", name: n, data: d.trend.map((r) => (r[k] == null ? null : +(r[k] * 100).toFixed(2))), symbolSize: 6,
      lineStyle: { width: i ? 1.6 : 2.6, color: col }, itemStyle: { color: col } })),
  });
  host.querySelector("#o-explain .panel-body").innerHTML = `<dl class="kv">${Object.entries(d.explain).map(([k, v]) =>
    `<dt>${esc(k.replace(/_/g, " "))}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
    <p class="hint" style="margin-top:8px">Formulas and the 480-minute fixture are covered by <code>tests/test_oee_math.py</code>.</p>
    <button class="btn small" id="o-csv">⬇ Export totals and groups</button>`;
  host.querySelector("#o-csv").onclick = () => downloadCSV(`oee-${d.scenario.code}-${d.from.slice(0, 10)}.csv`, [t, ...d.groups].map((g) => ({
    group: g.label || g.group, scheduled_h: (g.scheduled_s / 3600).toFixed(2), excluded_h: (g.excluded_s / 3600).toFixed(2), planned_h: (g.planned_s / 3600).toFixed(2),
    run_h: (g.run_s / 3600).toFixed(2), ideal_output_h: (g.ideal_output_s / 3600).toFixed(2), total: g.total_count.toFixed(1), good: g.good_count.toFixed(1),
    availability: g.availability, performance: g.performance, quality: g.quality, oee: g.oee, status: g.status, issues: g.issues.join(" ") })));
  host.querySelector("#o-shifts .panel-body").innerHTML = shiftTable(d.shifts);
}

function groupsChart(host, d) {
  const gs = d.groups.slice(0, 30);
  const S = series();
  chart(host.querySelector("#o-groups-chart"), {
    legend: { data: ["OEE", "Availability", "Performance", "Quality"] },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, valueFormatter: (v) => (v == null ? "—" : `${v} %`) },
    xAxis: { type: "category", data: gs.map((g) => g.label), axisLabel: { interval: 0, rotate: gs.length > 6 ? 30 : 0, fontSize: 10.5 } },
    yAxis: { type: "value", max: (v) => Math.max(100, Math.ceil(v.max)), axisLabel: { formatter: "{value} %" } },
    series: [["OEE", "oee", css("--prov-sim")], ["Availability", "availability", S[0]], ["Performance", "performance", S[1]], ["Quality", "quality", S[2]]].map(([n, k, col]) => ({
      type: "bar", name: n, data: gs.map((g) => (g[k] == null ? null : +(g[k] * 100).toFixed(2))), itemStyle: { color: col, borderRadius: [3, 3, 0, 0] }, barMaxWidth: 16 })),
  }, { onClick: (p) => {
    const g = gs[p.dataIndex];
    if (page.group === "plant") setCtx({ plant: g.group });
    else if (page.group === "machine") setCtx({ machine: g.group });
    else if (page.group === "model") setCtx({ model: g.group });
    else if (page.group === "shift") setCtx({ shift: g.group });
  } });
  host.querySelector("#o-groups-table").innerHTML = `<table class="data"><thead><tr><th>${esc(page.group)}</th><th class="num">Planned h</th><th class="num">Run h</th>
    <th class="num">Parts</th><th class="num">Rejects</th><th class="num">A</th><th class="num">P</th><th class="num">Q</th><th class="num">OEE</th><th>Status</th></tr></thead><tbody>
    ${d.groups.map((g) => `<tr><td>${esc(g.label)}</td><td class="num">${fmtN(g.planned_s / 3600, 1)}</td><td class="num">${fmtN(g.run_s / 3600, 1)}</td>
      <td class="num">${fmtN(g.total_count)}</td><td class="num">${fmtN(g.reject_count)}</td><td class="num">${fmtPct(g.availability)}</td>
      <td class="num">${fmtPct(g.performance)}</td><td class="num">${fmtPct(g.quality)}</td><td class="num"><strong>${fmtPct(g.oee)}</strong></td>
      <td>${g.status === "ok" ? "ok" : `<span class="chip moderate" title="${esc(g.issues.join(", "))}">${esc(g.status)}</span>`}</td></tr>`).join("")}</tbody></table>`;
}

function shiftTable(rows) {
  if (!rows.length) return empty("No shift data in this window");
  return `<table class="data"><thead><tr><th>Shift</th><th class="num">Scheduled h</th><th class="num">Planned h</th><th class="num">Run h</th>
    <th class="num">Fault h</th><th class="num">Setup h</th><th class="num">Idle h</th><th class="num">Parts</th><th class="num">A</th><th class="num">P</th><th class="num">Q</th><th class="num">OEE</th></tr></thead><tbody>
    ${rows.map((g) => `<tr><td>${esc(g.label || g.group)}</td><td class="num">${fmtN(g.scheduled_s / 3600, 1)}</td><td class="num">${fmtN(g.planned_s / 3600, 1)}</td>
      <td class="num">${fmtN(g.run_s / 3600, 1)}</td><td class="num">${fmtN((g.losses_s.FAULT || 0) / 3600, 1)}</td><td class="num">${fmtN((g.losses_s.SETUP || 0) / 3600, 1)}</td>
      <td class="num">${fmtN((g.losses_s.IDLE || 0) / 3600, 1)}</td><td class="num">${fmtN(g.total_count)}</td><td class="num">${fmtPct(g.availability)}</td>
      <td class="num">${fmtPct(g.performance)}</td><td class="num">${fmtPct(g.quality)}</td><td class="num"><strong>${fmtPct(g.oee)}</strong></td></tr>`).join("")}</tbody></table>`;
}

async function gantt(host, signal) {
  const c = getCtx();
  const ids = [c.machine, ...page.extra.filter((x) => x !== c.machine)].slice(0, 12);
  const period = ids.length > 1 && ["90d", "all"].includes(c.period) ? "30d" : c.period === "all" ? "90d" : c.period;
  const el = host.querySelector("#o-gantt-chart");
  let d;
  try {
    d = await getJSON(url("/api/states", { ...baseParams(c), period, from: c.period === "custom" ? c.from : null, to: c.period === "custom" ? c.to : null, machines: ids.join(",") }), { signal });
  } catch (e) { if (!signal.aborted) el.outerHTML = errorBlock(e); return; }
  page.states = d;
  const color = Object.fromEntries(d.states.map((s) => [s.state_code, s.color]));
  const used = new Set(d.intervals.map((i) => i.state_code));
  host.querySelector("#o-legend").innerHTML = d.states.filter((s) => used.has(s.state_code)).map((s) =>
    `<span title="${esc(s.meaning)}"><span class="swatch" style="background:${s.color}"></span>${esc(s.label)}</span>`).join("") +
    `<span><span class="swatch" style="background:${css("--warning")};clip-path:polygon(50% 0,100% 100%,0 100%)"></span>recorded error</span>
     <span><span class="swatch" style="background:${css("--critical")};width:3px"></span>recorded failure</span>`;
  const rows = d.machines.map((m) => `${m.machine_name} · ${m.city}`);
  const rowOf = Object.fromEntries(d.machines.map((m, i) => [m.machine_id, i]));
  el.style.height = `${Math.max(200, 70 + 46 * d.machines.length)}px`;
  const toT = (s) => new Date(s.replace(" ", "T")).getTime();
  const data = d.intervals.map((iv) => ({ value: [rowOf[iv.machine_id], toT(iv.start_ts), toT(iv.end_ts), iv.state_code, iv.episode_id, iv.interval_id],
                                          itemStyle: { color: color[iv.state_code] }, iv }));
  const markers = d.markers.map((mk) => ({ value: [toT(mk.ts), rowOf[mk.machine_id]], mk }));
  chart(el, {
    animation: false,
    grid: { left: 10, right: 20, top: 10, bottom: 56 },
    tooltip: { trigger: "item", formatter: (p) => {
      if (p.seriesType === "scatter") return `${esc(p.data.mk.kind)} ${esc(p.data.mk.detail)}<br>${esc(p.data.mk.ts)} (recorded source event)`;
      const iv = p.data.iv;
      return `<strong>${esc(iv.state_code)}</strong> · ${esc(iv.shift_code || "off shift")} ${esc(iv.shift_day || "")}<br>${esc(iv.full_start)} → ${esc(iv.full_end)}<br>
        ${fmtDur((toT(iv.full_end) - toT(iv.full_start)) / 1000)}${iv.product_code ? `<br>${esc(iv.product_code)} · ${fmtN(iv.total_count)} parts, ${fmtN(iv.reject_count)} rejects` : ""}
        ${iv.episode_id ? "<br><i>click for the stop episode</i>" : ""}`;
    } },
    xAxis: { type: "time", min: toT(d.from), max: toT(d.to) },
    yAxis: { type: "category", data: rows, inverse: true, axisLabel: { fontSize: 11 }, splitLine: { show: true } },
    dataZoom: [{ type: "inside", filterMode: "weakFilter" }, { type: "slider", height: 16, bottom: 10, filterMode: "weakFilter" }],
    series: [
      { type: "custom", name: "states", encode: { x: [1, 2], y: 0 }, data,
        renderItem: (params, api) => {
          const y = api.value(0), a = api.coord([api.value(1), y]), b = api.coord([api.value(2), y]);
          const h = api.size([0, 1])[1] * 0.56;
          const shape = window.echarts.graphic.clipRectByRect({ x: a[0], y: a[1] - h / 2, width: Math.max(b[0] - a[0], 0.6), height: h },
            { x: params.coordSys.x, y: params.coordSys.y, width: params.coordSys.width, height: params.coordSys.height });
          return shape && { type: "rect", transition: [], shape, style: api.style() };
        } },
      { type: "scatter", name: "events", data: markers, symbol: (v, p) => (p.data.mk.kind === "failure" ? "rect" : "triangle"),
        symbolSize: (v, p) => (p.data.mk.kind === "failure" ? [3, 30] : 9), symbolOffset: (v, p) => (p.data.mk.kind === "failure" ? [0, 0] : [0, -17]),
        itemStyle: { color: (p) => (p.data.mk.kind === "failure" ? css("--critical") : p.data.mk.kind === "maintenance" ? css("--s1") : css("--warning")) }, z: 10 },
    ],
  }, { onClick: (p) => { if (p.seriesType === "custom" && p.data.iv.episode_id) episode(host, p.data.iv.episode_id, signal); } });
  host.querySelector("#o-gantt-note").textContent = `${d.intervals.length} intervals · ${d.episodes.length} stop episodes · ${d.marker_note} Window ${d.from} → ${d.to}${period !== c.period ? " (shortened for several machines)" : ""}.`;
  const firstFailure = d.episodes.find((e) => e.failure_event_id) || d.episodes.find((e) => e.kind === "FAULT");
  if (firstFailure) episode(host, firstFailure.episode_id, signal);
}

async function episode(host, id, signal) {
  const box = host.querySelector("#o-episode .panel-body");
  box.innerHTML = loadingBlock(200);
  let d;
  try { d = await getJSON(`/api/episodes/${id}`, { signal }); } catch (e) { if (!signal.aborted) box.innerHTML = errorBlock(e); return; }
  const e = d.episode, du = d.durations_s;
  const S = series();
  const acol = { WAIT_TECHNICIAN: css("--warning"), REPAIR_ACTIVE: S[0], WAIT_PARTS: S[1], RESTART_CHECK: S[2] };
  const total = du.episode_calendar || 1;
  box.innerHTML = `
    <div style="display:flex;justify-content:space-between;gap:8px;align-items:center"><h4>${esc(e.kind)} · ${esc(d.machine.machine_name)}</h4>${provs(d.provenance)}</div>
    <p class="hint" style="margin:4px 0 8px">${esc(e.cause)}</p>
    <dl class="kv"><dt>Start</dt><dd>${esc(e.start_ts)}</dd><dt>End</dt><dd>${esc(e.end_ts)}</dd>
      <dt>Anchor</dt><dd>${esc(e.anchor.replace(/_/g, " "))}</dd>${e.component_code ? `<dt>Component</dt><dd>${esc(e.component_code)}</dd>` : ""}
      <dt>Technician</dt><dd>${esc(e.technician || "—")} ${e.technician_specialty ? `<span class="hint">(${esc(e.technician_specialty)})</span>` : ""}</dd></dl>
    <div style="display:flex;height:16px;border-radius:4px;overflow:hidden;margin:12px 0 4px;gap:2px">
      ${d.activities.map((a) => `<span title="${esc(a.label)} ${fmtDur(a.duration_s)}" style="flex:${a.duration_s};background:${acol[a.activity_code] || css("--axis")}"></span>`).join("")}</div>
    <div class="legend-row">${[...new Set(d.activities.map((a) => a.activity_code))].map((k) => `<span><span class="swatch" style="background:${acol[k]}"></span>${esc(d.activities.find((a) => a.activity_code === k).label)}</span>`).join("")}</div>
    <table class="data" style="margin-top:10px"><tbody>
      ${[["Fault duration (calendar)", du.episode_calendar], ["Downtime in planned production", du.downtime_in_planned_production], ["Scheduled breaks inside", du.scheduled_breaks_inside],
         ["Outside the shift schedule", du.outside_shift_schedule], ["Waiting for technician", du.waiting_for_technician], ["Active repair (MTTR basis)", du.active_repair],
         ["Waiting for parts", du.waiting_for_parts], ["Restart and check", du.restart_check], ["Administrative closure", du.administrative_closure]]
        .map(([l, v]) => `<tr><td>${l}</td><td class="num">${fmtDur(v)}</td><td class="num hint">${v != null ? Math.round(100 * v / total) + " %" : ""}</td></tr>`).join("")}</tbody></table>
    ${d.predictive_signal ? `<div class="notice" style="margin-top:10px"><strong>Rule model at 06:00 that morning:</strong> score ${d.predictive_signal.score ?? "—"} ·
      ${d.predictive_signal.breaches.length ? `breaches: ${d.predictive_signal.breaches.map(esc).join(", ")}` : "no rule breach"} · task ${esc(d.predictive_signal.task_kind || "none")}
      <br><span class="hint">${esc(d.predictive_signal.note)}</span></div>` : ""}
    ${d.related_failure ? `<p class="hint">Recorded failure #${d.related_failure.failure_event_id} at ${esc(d.related_failure.ts)} (${esc(d.related_failure.component_code)}).</p>` : ""}
    <div class="detail-links"><a class="btn small" href="#/machine/${e.machine_id}/sensors">Sensor charts</a><a class="btn small" href="#/machine/${e.machine_id}/lifecycle">Lifecycle</a></div>`;
  void toast;
}
