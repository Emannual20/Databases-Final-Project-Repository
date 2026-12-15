// Module 5 — Risk and reliability.
// After the group's review this page shows only the Machine ranking: the
// fleet ranked by an explainable heuristic score (NOT a probability) with the
// contribution of each of the six factors, filtered by the factory and the
// machine type of the filter bar. The score, its weights (analysis_setting)
// and the thresholds are unchanged (industrial/risk.py). The summary cards,
// band panels, matrix, component, reliability and evaluation sections were
// removed from the page; their API routes still exist. The machine page's
// Risk tab still uses showDetail below for one machine's explanation.
import { getJSON, url } from "../api.js";
import { getCtx, setCtx } from "../context.js";
import { panel, chart, esc, fmtSigned, errorBlock, loadingBlock, bandChip, BAND_COLOR, css, empty,
         downloadCSV, machineLink, METRIC_LABEL } from "../components.js";

const FACTOR_COLOR = () => ({ drift: css("--s1"), anomalies: css("--s2"), errors: css("--s4"), failures: css("--s8"),
                              maintenance: css("--s3"), alert_age: css("--s7") });

export async function render(root, { signal }) {
  const c = getCtx();
  root.innerHTML = `
    <div class="page-head"><div><h1>Risk &amp; reliability</h1>
      <p class="hint">Machine ranking on ${esc(c.day)} (06:00). Each bar is a heuristic score from 0 to 100, the weighted sum of six
      factors; the coloured parts show what each factor contributes. It ranks machines; it is <strong>not</strong> a failure
      probability. Click a bar for the machine's full explanation.</p></div></div>
    <div id="r-body">${loadingBlock(420)}</div>`;
  const host = root.querySelector("#r-body");
  let d;
  try {
    d = await getJSON(url("/api/risk/overview", { as_of: c.day }), { signal });
  } catch (e) { if (!signal.aborted) host.innerHTML = errorBlock(e); return; }
  const rank = d.ranking.filter((r) => (!c.plant || r.plant_id === c.plant) && (!c.model || r.model === c.model));
  const FC = FACTOR_COLOR();
  const top = rank.slice(0, 25).reverse();
  host.innerHTML = panel({ id: "r-rank", title: "Machine ranking",
    sub: `${top.length < rank.length ? `top ${top.length} of ` : ""}${rank.length} machines${c.plant || c.model ? " (filtered by the factory and machine type in the filter bar)" : ""} · stacked bars show each factor's contribution`,
    cls: "rank-only", tools: `<button class="btn small" id="r-csv">⬇ CSV</button>`,
    body: rank.length ? `<div class="chart rank-chart" id="r-rank-chart" style="height:${Math.max(360, 96 + top.length * 26)}px"></div>`
                      : empty("No machine matches the filter", "Choose another factory or machine type in the filter bar.") });
  host.querySelector("#r-csv").onclick = () => downloadCSV(`machinex-risk-${c.day}.csv`, rank.map((r) => ({
    rank: r.rank, machine_id: r.machine_id, machine: r.machine_name, city: r.city, score: r.score, band: r.band, task: r.task_kind, top_factor: r.top_factor,
    ...Object.fromEntries(Object.entries(r.contributions).map(([k, v]) => [`contrib_${k}`, v])) })));
  if (!rank.length) return;
  chart(host.querySelector("#r-rank-chart"), {
    legend: { data: d.factors.map((f) => f.label) },
    grid: { left: 10, right: 30, top: 58, bottom: 34 },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => {
      const r = top[ps[0].dataIndex];
      return `<strong>${esc(r.machine_name)}</strong> · ${esc(r.city)}<br>score ${r.score} (${r.band})<br>` +
        ps.filter((p) => p.value > 0).map((p) => `${p.marker}${esc(p.seriesName)}: ${p.value.toFixed(1)}`).join("<br>");
    } },
    xAxis: { type: "value", max: 100, name: "score", nameLocation: "middle", nameGap: 22 },
    yAxis: { type: "category", data: top.map((r) => `${r.machine_name} · ${r.city}`), axisLabel: { fontSize: 11 } },
    series: d.factors.map((f, i) => ({ type: "bar", stack: "s", name: f.label, data: top.map((r) => +(r.contributions[f.key] || 0).toFixed(2)),
      itemStyle: { color: FC[f.key], borderColor: css("--surface"), borderWidth: 1 }, barMaxWidth: 16,
      label: i === d.factors.length - 1 ? { show: true, position: "right", formatter: (p) => top[p.dataIndex].score.toFixed(0), color: css("--text-2"), fontSize: 11 } : undefined })),
  }, { onClick: (p) => {
    const r = top[p.dataIndex];
    setCtx({ plant: r.plant_id, machine: r.machine_id }, { silent: true });
    location.hash = `#/machine/${r.machine_id}/risk`;
  } });
}

// Used by the machine page's Risk tab.
export async function machineRisk(host, machineId, signal) { await showDetail(host, machineId, signal); }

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
    <div class="detail-links"><a class="btn small" href="#/machine/${machineId}/sensors">Sensor charts</a><a class="btn small" href="#/machine/${machineId}">Machine details</a>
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
