// Module 2 — Historical Sensor Analytics.
// Four synchronised charts (zoom / pan / crosshair are linked), statistics
// per sensor, the rule threshold drawn from alert_rule, error / failure /
// maintenance markers, multi-machine comparison and CSV export.
// Data never extends past as_of unless "Retrospective view" is switched on,
// which is labelled on every chart.
import { getJSON, url } from "../api.js";
import { getCtx, setCtx, baseParams } from "../context.js";
import { loadThresholds } from "../thresholds.js";
import { shared, setCrumbs } from "../main.js";
import { panel, chart, esc, fmtN, fmtSigned, errorBlock, loadingBlock, provs, METRIC_COLOR, METRIC_LABEL, css, series,
         downloadCSV, fullscreenButton, toast, empty } from "../components.js";

const METRICS = ["volt", "rotate", "pressure", "vibration"];
const state = { retro: false, compare: [], compareMetric: "vibration", indexed: false, focusTs: null };

export async function render(root, { signal }) {
  const c = getCtx();
  const m = shared.machines.find((x) => x.machine_id === c.machine);
  setCrumbs([{ label: "Sensor analytics" }, { label: m ? m.machine_name : `#${c.machine}` }]);
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Module 2 · Historical telemetry</div>
      <h1>Sensor analytics · ${esc(m?.machine_name || "")} <span class="muted">#${c.machine}</span></h1>
      <p>Hourly voltage, rotation, pressure and vibration from the historical dataset, up to the ${esc(c.day)} 06:00 reading.
      Long ranges are aggregated in SQL into min / average / max buckets so peaks stay visible. Drag on a chart or use the
      slider to zoom; all four charts move together.</p></div>
      <div class="panel-tools">
        <label class="toggle" title="Show readings AFTER as_of. Never used by predictions."><input type="checkbox" id="retro" ${state.retro ? "checked" : ""}> Retrospective view</label>
        <button class="btn small" id="reset">↺ Reset zoom</button>
        <button class="btn small" id="csv">⬇ CSV</button>
        <a class="btn small" href="#/machine/${c.machine}/lifecycle">Lifecycle →</a>
        <a class="btn small" href="#/machine/${c.machine}/risk">Risk →</a></div></div>
    <div id="sens-body">${loadingBlock(300)}</div>`;
  await sensorWorkspace(root.querySelector("#sens-body"), c.machine, { signal, root });
}

export async function sensorWorkspace(host, machineId, { signal, root = host }) {
  const c = getCtx();
  const params = { ...baseParams(c, { withScenario: false }), retrospective: state.retro ? 1 : null };
  let d;
  try {
    d = await getJSON(url(`/api/machines/${machineId}/telemetry`, params), { signal });
  } catch (e) {
    if (!signal.aborted) host.innerHTML = errorBlock(e);
    return;
  }
  const MC = METRIC_COLOR();
  host.innerHTML = `
    <div id="sens-thr"></div>
    ${d.retrospective ? `<div class="notice warn"><strong>Retrospective view:</strong> readings after ${esc(d.as_of)} are shown to the right of the dashed line. They are never used by any prediction or score.</div>` : ""}
    <div class="notice"><span class="provs">${provs(d.provenance)}</span>
      Window ${esc(d.from)} → ${esc(d.to)} · resolution <strong>${d.resolution === "raw" ? "hourly readings" : d.resolution + " buckets (min / avg / max)"}</strong>
      · ${fmtN(d.readings)} readings · <strong>${fmtN(d.missing_readings)}</strong> missing of ${fmtN(d.expected_readings)} expected
      · units not stated in the source.</div>
    <div class="grid g2" id="sens-grid">
      ${METRICS.map((m) => panel({ id: `p-${m}`, title: METRIC_LABEL[m], sub: statLine(d.stats[m]),
        body: `<div class="chart tall" data-m="${m}"></div><div class="visible-stats hint" data-vs="${m}"></div>` })).join("")}
    </div>
    <div class="grid g2" style="margin-top:14px">
      ${panel({ id: "p-stats", title: "Statistics", sub: "window statistics, 7-day baseline before as_of, last 24 h", provenance: ["historical_source", "derived"],
        body: statsTable(d) })}
      ${panel({ id: "p-events", title: "Events in the window", sub: "errors, failures and maintenance (timestamps from the source)",
        provenance: ["historical_source"], body: eventsTable(d) })}
    </div>
    <div style="margin-top:14px" id="cmp-host"></div>`;

  const group = `sens-${machineId}`;
  const charts = [];
  for (const m of METRICS) {
    const el = host.querySelector(`.chart[data-m="${m}"]`);
    const st = d.stats[m];
    const raw = d.resolution === "raw";
    const S = [];
    if (!raw) {
      S.push({ type: "line", name: "min", data: d.series.map((r) => [r.ts, r[`${m}_min`]]), lineStyle: { opacity: 0 }, stack: "band",
               symbol: "none", silent: true, tooltip: { show: false } });
      S.push({ type: "line", name: "Range (min–max)", data: d.series.map((r) => [r.ts, r[`${m}_max`] - r[`${m}_min`]]), lineStyle: { opacity: 0 },
               stack: "band", symbol: "none", areaStyle: { color: MC[m], opacity: .16 }, silent: true, tooltip: { show: false } });
    }
    S.push({ type: "line", name: raw ? "Reading" : "Bucket mean", data: d.series.map((r) => [r.ts, r[m]]), symbol: "none", sampling: "lttb",
             lineStyle: { width: raw ? 1.2 : 1.6, color: MC[m] }, itemStyle: { color: MC[m] },
             markLine: d.retrospective ? { symbol: "none", silent: true, data: [{ xAxis: d.as_of, lineStyle: { color: css("--warning"), width: 2, type: "dashed" }, label: { formatter: "as_of", position: "end" } }] } : undefined,
             markArea: d.retrospective ? { silent: true, itemStyle: { color: css("--warning"), opacity: .07 }, data: [[{ xAxis: d.as_of }, { xAxis: d.to }]] } : undefined });
    S.push({ type: "line", name: raw ? "24 h avg" : "7-day avg", data: d.series.map((r) => [r.ts, r[`${m}_ma`]]), symbol: "none",
             lineStyle: { width: 2, color: css("--text"), opacity: .55, type: "solid" }, itemStyle: { color: css("--text") } });
    // Per-morning baseline and anomaly threshold (alert_rule), each computed at that
    // morning's 06:00 from the 7 days before it. step "start": the value of morning D
    // covers (D-1 06:00, D 06:00], the 24 h window whose average the rule tests.
    const H = d.threshold_history || [];
    S.push({ type: "line", name: "Baseline", step: "start", symbol: "none", data: H.map((h) => [h.ts, h[m].base]),
             lineStyle: { width: 1.5, type: "dashed", color: css("--text-2") }, itemStyle: { color: css("--text-2") }, z: 3 });
    if (st.rule) {
      S.push({ type: "line", name: "Threshold", step: "start", symbol: "none", data: H.map((h) => [h.ts, h[m].boundary]),
               lineStyle: { width: 2, color: css("--critical") }, itemStyle: { color: css("--critical") }, z: 3 });
      const hits = H.filter((h) => h[m].breached && h[m].task), muted = H.filter((h) => h[m].breached && !h[m].task);
      S.push({ type: "scatter", name: "Breach", symbol: "diamond", symbolSize: 10, z: 6,
               itemStyle: { color: css("--critical"), borderColor: css("--surface"), borderWidth: 1.5 },
               data: hits.map((h) => [h.ts, h[m].recent]),
               markArea: { silent: true, itemStyle: { color: css("--critical"), opacity: .08 },
                           data: hits.map((h) => [{ xAxis: shiftTs(h.ts, -24) }, { xAxis: h.ts }]) } });
      if (muted.length) S.push({ type: "scatter", name: "Breach, no task", symbol: "diamond", symbolSize: 10, z: 6,
               itemStyle: { color: "transparent", borderColor: css("--critical"), borderWidth: 1.5 }, data: muted.map((h) => [h.ts, h[m].recent]) });
    }
    const ev = d.events.filter((e) => e.kind !== "error");
    S.push({ type: "line", name: "Failures/maint.", data: [], symbol: "none", itemStyle: { color: css("--s1") },
             markLine: { symbol: "none", silent: false, data: eventLines(ev), label: { fontSize: 10, color: css("--text-2") } } });
    S.push({ type: "scatter", name: "Errors", symbol: "triangle", symbolSize: 9, itemStyle: { color: css("--warning") },
             data: d.events.filter((e) => e.kind === "error").map((e) => [e.ts, st.max, e.detail]), z: 5,
             tooltip: { formatter: (p) => `${esc(p.value[2])} at ${esc(p.value[0])}` } });
    const ch = chart(el, {
      group, animation: false,
      grid: { left: 46, right: 14, top: 60, bottom: 54 },
      legend: { data: S.map((x) => x.name).filter((n) => n && n !== "min" && n !== "Range (min–max)"), top: 0, left: 0, right: 0, itemGap: 8, itemWidth: 16, itemHeight: 9, textStyle: { fontSize: 10 }, type: "plain",
                tooltip: { show: true, formatter: (p) => esc(LAYER_HELP[p.name]?.(st, d) || p.name) } },
      tooltip: { trigger: "axis", confine: true, extraCssText: "white-space: normal; max-width: 270px; line-height: 1.4;", axisPointer: { type: "cross", label: { backgroundColor: css("--text-2") } },
                 formatter: (ps) => sensorTooltip(ps, d, m, st) },
      xAxis: { type: "time", min: d.from, max: d.to },
      yAxis: { type: "value", scale: true },
      dataZoom: [{ type: "inside", filterMode: "none" }, { type: "slider", height: 16, bottom: 8, filterMode: "none" }],
      series: S,
    });
    ch.on("dataZoom", () => visibleStats(host, m, d, ch));
    charts.push(ch);
    visibleStats(host, m, d, ch);
    fullscreenButton(host.querySelector(`#p-${m}`));
    void ev;
  }
  if (window.echarts) window.echarts.connect(group);
  const rs = root.querySelector("#reset"); if (rs) rs.onclick = (() => charts.forEach((ch) => ch.dispatchAction({ type: "dataZoom", start: 0, end: 100 })));
  const rt = root.querySelector("#retro"); if (rt) { rt.checked = state.retro; rt.onchange = (e) => { state.retro = e.target.checked; sensorWorkspace(host, machineId, { signal, root }); }; }
  const cv = root.querySelector("#csv"); if (cv) cv.onclick = (() => downloadCSV(`machine-${machineId}-telemetry-${d.from.slice(0, 10)}_${d.to.slice(0, 10)}.csv`,
    d.series.map((r) => { const o = { ts: r.ts }; METRICS.forEach((m) => { o[m] = r[m]; if (r[`${m}_min`] != null) { o[`${m}_min`] = r[`${m}_min`]; o[`${m}_max`] = r[`${m}_max`]; } }); return o; })));
  if (state.focusTs) {
    const t = new Date(state.focusTs.replace(" ", "T")).getTime();
    charts[0]?.dispatchAction({ type: "dataZoom", startValue: t - 3 * 86400e3, endValue: Math.min(t + 86400e3, new Date(d.to.replace(" ", "T")).getTime()) });
    state.focusTs = null;
  }
  renderCompare(host.querySelector("#cmp-host"), machineId, signal);
  loadThresholds(host.querySelector("#sens-thr"), machineId, c.day, { signal });
}

function statLine(s) {
  const dev = s.deviation_pct;
  return `latest ${fmtN(s.latest, 2)} · 24 h vs 7-day baseline <strong style="color:${s.breached ? css("--critical-ink") : "inherit"}">${fmtSigned(dev)}</strong>
    ${s.rule ? `· threshold ${fmtN(s.rule.threshold_value, 2)} (${{ ">=": "≥", ">": ">", "<=": "≤", "<": "<" }[s.rule.operator]} ${s.rule.threshold_pct > 0 ? "+" : ""}${s.rule.threshold_pct} %)
      ${s.breached ? `· <strong>${esc(s.status_text)}</strong>${s.suppressed_by_maintenance ? " (no task: maintained in the last 7 days)" : ""}` : ""}` : ""}`;
}

// What each chart layer means (shown when hovering a legend entry).
const LAYER_HELP = {
  "Reading": () => "Hourly reading from the historical dataset",
  "Bucket mean": () => "Mean of the readings in each bucket; the shaded band is min–max",
  "24 h avg": () => "Average of the last 24 hourly readings; at 06:00 this is exactly what the rule tests",
  "7-day avg": () => "7-day moving average of the bucket means (context, not the rule input)",
  "Baseline": () => "7-day baseline recomputed every morning at 06:00 from the 7 days before that morning",
  "Threshold": (st) => `${st.rule?.direction === "lower" ? "Lower" : "Upper"} anomaly threshold each morning = baseline × (1 + ${st.rule?.threshold_pct} / 100), rule ${st.rule?.code} in alert_rule`,
  "Breach": () => "Morning whose 24-hour average passed the threshold and raised a check-in task (shaded: the 24 h window)",
  "Breach, no task": () => "Threshold passed, but the machine was maintained in the 7 days before, so the check-in raises no task",
  "Failures/maint.": () => "Recorded failures (solid) and component replacements (dotted)",
  "Errors": () => "Error codes logged by the machine",
};

function eventLines(ev) {
  return ev.map((e) => ({ xAxis: e.ts, lineStyle: { color: e.kind === "failure" ? css("--critical") : css("--s1"), width: e.kind === "failure" ? 2 : 1.2,
                                                   type: e.kind === "failure" ? "solid" : "dotted" },
                         label: { formatter: `${e.kind === "failure" ? "✖" : "🔧"} ${e.detail}`, position: "end", fontSize: 10 } }));
}

const tsMs = (t) => new Date(String(t).replace(" ", "T")).getTime();
function shiftTs(t, hours) {
  const x = new Date(tsMs(t) + hours * 3600e3);
  const p = (n) => String(n).padStart(2, "0");
  return `${x.getFullYear()}-${p(x.getMonth() + 1)}-${p(x.getDate())} ${p(x.getHours())}:${p(x.getMinutes())}:00`;
}

// Tooltip: values at the cursor, plus the evaluation of the 06:00 morning whose
// 24 h window contains it (all numbers from the backend's threshold_history).
function sensorTooltip(ps, d, m, st) {
  const x = ps[0]?.axisValue;
  const lines = [`<strong>${esc(ps[0]?.axisValueLabel || "")}</strong>`];
  const seen = new Set();
  for (const p of ps) {
    if (p.seriesName === "min" || p.seriesName === "Range (min–max)" || p.seriesName === "Baseline" || p.seriesName === "Threshold") continue;
    const v = Array.isArray(p.value) ? p.value[1] : p.value;
    const line = p.seriesName === "Errors"            // drawn at the top of the chart: the code, not a value
      ? `${p.marker}Error: <strong>${esc(p.value[2])}</strong>`
      : `${p.marker}${esc(p.seriesName)}: <strong>${typeof v === "number" ? v.toFixed(2) : esc(v)}</strong>`;
    if (!seen.has(line)) { seen.add(line); lines.push(line); }
  }
  const h = (d.threshold_history || []).find((r) => tsMs(r.ts) >= x);
  if (h && st.rule) {
    const e = h[m], op = { ">=": "≥", ">": ">", "<=": "≤", "<": "<" }[st.rule.operator];
    lines.push(`<hr style="margin:4px 0;border:0;border-top:1px solid ${css("--border")}">Morning ${esc(h.ts.slice(0, 16))} (rule ${esc(st.rule.code)} ${op} ${st.rule.threshold_pct > 0 ? "+" : ""}${st.rule.threshold_pct} %)`);
    lines.push(`24 h average ${fmtN(e.recent, 2)} · 7-day baseline ${fmtN(e.base, 2)} · threshold ${fmtN(e.boundary, 2)}`);
    lines.push(`Deviation ${fmtSigned(e.deviation_pct)} → ${e.breached ? (e.task ? "<strong>breach: task raised</strong>" : "breach, no task (maintained in the last 7 days)") : "no breach: no alert"}`);
  }
  return lines.join("<br>");
}

function visibleStats(host, m, d, ch) {
  const opt = ch.getOption();
  const dz = opt.dataZoom?.[0] || {};
  const t0 = new Date(d.from.replace(" ", "T")).getTime(), t1 = new Date(d.to.replace(" ", "T")).getTime();
  const lo = dz.startValue ?? (t0 + (t1 - t0) * (dz.start ?? 0) / 100);
  const hi = dz.endValue ?? (t0 + (t1 - t0) * (dz.end ?? 100) / 100);
  const vals = d.series.filter((r) => { const t = new Date(r.ts.replace(" ", "T")).getTime(); return t >= lo && t <= hi; }).map((r) => r[m]).filter((v) => v != null);
  const el = host.querySelector(`[data-vs="${m}"]`);
  if (!el) return;
  if (!vals.length) { el.textContent = "Visible range: no readings"; return; }
  const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
  el.innerHTML = `Visible range: ${vals.length} points · min ${Math.min(...vals).toFixed(2)} · avg ${avg.toFixed(2)} · max ${Math.max(...vals).toFixed(2)}`;
}

function statsTable(d) {
  const r = (label, f) => `<tr><td>${label}</td>${METRICS.map((m) => `<td class="num">${f(d.stats[m])}</td>`).join("")}</tr>`;
  return `<table class="data"><thead><tr><th></th>${METRICS.map((m) => `<th class="num">${METRIC_LABEL[m]}</th>`).join("")}</tr></thead><tbody>
    ${r("Latest (≤ window end)", (s) => fmtN(s.latest, 2))}
    ${r("Minimum", (s) => fmtN(s.min, 2))}${r("Maximum", (s) => fmtN(s.max, 2))}
    ${r("Average", (s) => fmtN(s.avg, 2))}${r("Median", (s) => fmtN(s.median, 2))}${r("Standard deviation", (s) => fmtN(s.std, 2))}
    ${r("7-day baseline (before as_of)", (s) => fmtN(s.baseline_7d, 2))}${r("Last 24 h average", (s) => fmtN(s.recent_24h, 2))}
    ${r("Deviation", (s) => `<strong style="color:${s.breached ? "var(--critical-ink)" : "inherit"}">${fmtSigned(s.deviation_pct)}</strong>`)}
    ${r("Rule (alert_rule)", (s) => (s.rule ? `${esc(s.rule.code)} ${esc(s.rule.operator)} ${s.rule.threshold_pct} %` : "—"))}
    ${r("Threshold value", (s) => fmtN(s.rule?.threshold_value, 2))}
    ${r("Status", (s) => esc(s.status_text || "—"))}
    ${r("Check-in task", (s) => (s.task_raised ? "raised" : s.suppressed_by_maintenance ? "none (maintained ≤ 7 d)" : "none"))}
    </tbody></table><p class="hint" style="margin-top:6px">Missing readings: ${fmtN(d.missing_readings)} of ${fmtN(d.expected_readings)} expected hourly readings in the window.</p>`;
}

function eventsTable(d) {
  if (!d.events.length) return empty("No events in this window");
  return `<div class="scroll" style="max-height:330px"><table class="data"><thead><tr><th>When</th><th>Kind</th><th>Detail</th></tr></thead><tbody>
    ${d.events.slice().reverse().map((e) => `<tr><td class="num">${esc(e.ts)}</td><td>${e.kind === "failure" ? `<span class="chip high">failure</span>` :
      e.kind === "maintenance" ? `<span class="chip info">maintenance</span>` : `<span class="chip moderate">error</span>`}</td><td>${esc(e.detail)}</td></tr>`).join("")}
    </tbody></table></div>`;
}

async function renderCompare(host, machineId, signal) {
  const c = getCtx();
  const others = shared.machines.filter((m) => m.machine_id !== machineId);
  const sel = state.compare.filter((id) => id !== machineId).slice(0, 5);
  host.innerHTML = panel({ id: "p-cmp", title: "Multiple-machine comparison",
    sub: "one sensor, several machines, the same window and as_of", provenance: ["historical_source"],
    tools: `<select id="cmp-metric" class="btn small">${METRICS.map((m) => `<option value="${m}" ${m === state.compareMetric ? "selected" : ""}>${METRIC_LABEL[m]}</option>`).join("")}</select>
      <select id="cmp-add" class="btn small"><option value="">+ add machine</option>${others.map((m) => `<option value="${m.machine_id}">${esc(m.machine_name)} · ${esc(m.city)}</option>`).join("")}</select>
      <label class="toggle"><input type="checkbox" id="cmp-idx" ${state.indexed ? "checked" : ""}> Indexed to own baseline (=100)</label>`,
    body: `<div class="chips-row" id="cmp-chips"></div><div class="chart tall" id="cmp-chart"></div>` });
  const chips = host.querySelector("#cmp-chips");
  chips.innerHTML = [machineId, ...sel].map((id, i) => {
    const m = shared.machines.find((x) => x.machine_id === id);
    return `<span class="chip info"><span class="swatch" style="background:${series()[i]}"></span>${esc(m?.machine_name || id)}${i ? ` <button class="linkish" data-rm="${id}" aria-label="Remove">✕</button>` : ""}</span>`;
  }).join("");
  chips.querySelectorAll("[data-rm]").forEach((b) => b.onclick = () => { state.compare = state.compare.filter((x) => x !== Number(b.dataset.rm)); renderCompare(host, machineId, signal); });
  host.querySelector("#cmp-add").onchange = (e) => { if (e.target.value) { state.compare = [...sel, Number(e.target.value)].slice(0, 5); renderCompare(host, machineId, signal); } };
  host.querySelector("#cmp-metric").onchange = (e) => { state.compareMetric = e.target.value; renderCompare(host, machineId, signal); };
  host.querySelector("#cmp-idx").onchange = (e) => { state.indexed = e.target.checked; renderCompare(host, machineId, signal); };
  if (!sel.length) {
    const sameType = shared.machines.filter((m) => m.model === shared.machines.find((x) => x.machine_id === machineId)?.model && m.machine_id !== machineId).slice(0, 2);
    host.querySelector("#cmp-chart").outerHTML = `<div class="empty"><strong>Add a machine to compare</strong>
      ${sameType.length ? `Suggestion: <button class="linkish" id="cmp-sugg">compare with ${sameType.map((m) => esc(m.machine_name)).join(" and ")}</button>` : ""}</div>`;
    host.querySelector("#cmp-sugg")?.addEventListener("click", () => { state.compare = sameType.map((m) => m.machine_id); renderCompare(host, machineId, signal); });
    return;
  }
  try {
    const d = await getJSON(url("/api/telemetry/compare", { ...baseParams(c, { withScenario: false }), machines: [machineId, ...sel].join(","), metric: state.compareMetric }), { signal });
    const S = series();
    chart(host.querySelector("#cmp-chart"), {
      tooltip: { trigger: "axis", axisPointer: { type: "cross" }, valueFormatter: (v) => (v == null ? "—" : v.toFixed(2)) },
      legend: { data: d.machines.map((x) => x.machine.machine_name) },
      xAxis: { type: "time" }, yAxis: { type: "value", scale: true, name: state.indexed ? "index (baseline = 100)" : METRIC_LABEL[state.compareMetric] },
      dataZoom: [{ type: "inside" }, { type: "slider", height: 16, bottom: 8 }],
      series: d.machines.map((x, i) => ({ type: "line", name: x.machine.machine_name, symbol: "none", sampling: "lttb",
        lineStyle: { width: 1.6, color: S[i] }, itemStyle: { color: S[i] },
        data: x.series.map((r) => [r.ts, state.indexed && x.baseline_7d ? +(100 * r.v / x.baseline_7d).toFixed(2) : r.v]) })),
    });
  } catch (e) {
    if (!signal.aborted) toast(e.message, true);
  }
}

// Allow other modules to open this view focused on a moment (e.g. a fault).
export function focusOn(ts) { state.focusTs = ts; }
