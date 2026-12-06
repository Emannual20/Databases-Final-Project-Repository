// "Sensor Operating Ranges & Anomaly Thresholds" for one machine.
// Every number comes from GET /api/machines/<id>/thresholds (backend module
// industrial/thresholds.py, rules from alert_rule). Nothing is recomputed here.
import { getJSON, url } from "./api.js";
import { esc, fmtN, fmtSigned, errorBlock, loadingBlock, provs } from "./components.js";

const OP = { ">=": "≥", ">": ">", "<=": "≤", "<": "<" };
const STATUS_CLS = { breach_upper: "high", breach_lower: "high", no_breach: "low", insufficient_data: "none", invalid_baseline: "none", no_rule: "none" };
const STATUS_ICON = { breach_upper: "▲", breach_lower: "▼", no_breach: "●", insufficient_data: "?", invalid_baseline: "!", no_rule: "–" };
const OUTCOME_CLS = { maintenance: "maintenance", inspection: "inspection", suppressed: "info", none: "" };

export async function loadThresholds(host, machineId, day, { signal } = {}) {
  host.innerHTML = loadingBlock(260);
  try {
    const d = await getJSON(url(`/api/machines/${machineId}/thresholds`, { as_of: day }), { signal });
    host.innerHTML = thresholdSectionHTML(d);
    host.querySelector(".thr-all-toggle")?.addEventListener("click", (e) => {
      const t = host.querySelector(".thr-all");
      t.hidden = !t.hidden;
      e.currentTarget.setAttribute("aria-expanded", String(!t.hidden));
      e.currentTarget.textContent = t.hidden ? "Show all values" : "Hide all values";
    });
    return d;
  } catch (e) {
    if (!signal?.aborted) host.innerHTML = errorBlock(e);
    return null;
  }
}

const ruleText = (r) => (r ? `${r.code} ${OP[r.operator] || r.operator} ${r.threshold_pct > 0 ? "+" : ""}${r.threshold_pct} %` : "—");

export function thresholdSectionHTML(d) {
  const w = d.windows;
  const nB = d.summary.breaches.length;
  return `<section class="panel thr" id="sensor-ranges">
    <div class="panel-head"><div><h3>Sensor Operating Ranges &amp; Anomaly Thresholds</h3>
      <div class="sub">Each sensor's last-24-hour average is compared with this machine's own 7-day baseline. The limits come from
      <code>alert_rule</code> in the database: boundary = baseline × (1 + rule %). Reference: 7 days ${esc(w.baseline.from)} → ${esc(w.baseline.to)};
      recent: ${esc(w.recent.from)} → ${esc(w.recent.to)}.</div></div>
      <div class="panel-tools">${provs(d.provenance)}</div></div>
    <div class="panel-body">
      <p class="thr-summary"><strong>${nB ? `${nB} of 4 sensors past their anomaly threshold` : "No sensor past its anomaly threshold"}</strong>
        on ${esc(d.as_of)}${d.baseline_disturbed ? ` · <span class="chip info">maintained in the last 7 days: the check-in raises no task</span>` : ""}</p>
      <div class="thr-grid">${d.sensors.map(sensorCard).join("")}</div>
      <p class="hint thr-key"><span class="k-base"></span> 7-day baseline <span class="k-thr"></span> anomaly threshold
        <span class="k-zone"></span> breach side <span class="k-ref"></span> typical range (5th–95th percentile, information only)
        <span class="k-avg">◆</span> 24-hour average (what the rule tests) <span class="k-last">○</span> latest single reading</p>
      <button class="btn small thr-all-toggle" aria-expanded="false" aria-controls="thr-all">Show all values</button>
      <div class="thr-all" id="thr-all" hidden>${allValuesTable(d)}</div>
      <ul class="hint thr-notes">${d.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>
    </div></section>`;
}

function sensorCard(s) {
  const dir = s.direction === "upper" ? "Upper" : s.direction === "lower" ? "Lower" : "";
  return `<article class="thr-card ${s.breached ? "is-breach" : ""}" data-metric="${esc(s.metric)}">
    <header><h4>${esc(s.label)}</h4>
      <span class="chip ${STATUS_CLS[s.status]}">${STATUS_ICON[s.status]} ${esc(s.status_text)}</span>
      ${s.outcome !== "none" ? `<span class="chip ${OUTCOME_CLS[s.outcome]}">${esc(s.outcome_text)}</span>` : ""}</header>
    ${rangeBar(s)}
    <dl class="thr-nums">
      <div><dt>7-day baseline</dt><dd>${fmtN(s.baseline_7d, 2)}<small>${s.baseline_readings} readings</small></dd></div>
      <div><dt>24 h average</dt><dd>${fmtN(s.recent_24h, 2)}<small>${s.recent_readings} readings</small></dd></div>
      <div><dt>${dir || "No"} threshold</dt><dd>${fmtN(s.boundary, 2)}<small>${esc(s.rule?.formula || "")}</small></dd></div>
      <div><dt>Deviation</dt><dd>${fmtSigned(s.deviation_pct)}<small>rule ${s.rule ? `${OP[s.rule.operator]} ${s.rule.threshold_pct > 0 ? "+" : ""}${s.rule.threshold_pct} %` : "—"}</small></dd></div>
    </dl>
    <p class="thr-expl">${esc(s.explanation)}</p>
    <p class="hint thr-foot">Latest reading ${fmtN(s.latest?.value, 2)} at ${esc(s.latest?.ts?.slice(0, 16) || "—")}${s.latest_vs_reference ? `, ${s.latest_vs_reference} the typical range` : ""}
      · ${esc(s.unit)}${s.task ? ` · <a href="#/predictive">check-in task #${s.task.alert_id} (${esc(s.task.status)})</a>` : ""}</p>
  </article>`;
}

// A horizontal scale with the baseline, the threshold (breach side shaded),
// the percentile band, the 24 h average and the latest reading.
function rangeBar(s) {
  const pts = [s.baseline_7d, s.boundary, s.recent_24h, s.latest?.value, s.reference_range?.low, s.reference_range?.high].filter((v) => v != null);
  if (pts.length < 2) return `<div class="thr-bar empty-bar">no range: ${esc(s.status_text.toLowerCase())}</div>`;
  let lo = Math.min(...pts), hi = Math.max(...pts);
  const pad = (hi - lo) * 0.08 || 1;
  lo -= pad; hi += pad;
  const x = (v) => `${(100 * (v - lo) / (hi - lo)).toFixed(2)}%`;
  const zone = s.boundary == null ? "" : s.direction === "upper"
    ? `<span class="z" style="left:${x(s.boundary)};right:0"></span>` : `<span class="z" style="left:0;width:${x(s.boundary)}"></span>`;
  const ref = s.reference_range ? `<span class="r" style="left:${x(s.reference_range.low)};width:calc(${x(s.reference_range.high)} - ${x(s.reference_range.low)})"></span>` : "";
  const aria = `${s.label}: baseline ${fmtN(s.baseline_7d, 2)}, threshold ${fmtN(s.boundary, 2)}, 24-hour average ${fmtN(s.recent_24h, 2)}, latest ${fmtN(s.latest?.value, 2)}`;
  return `<div class="thr-bar" role="img" aria-label="${esc(aria)}">${zone}${ref}
    ${s.baseline_7d != null ? `<span class="t base" style="left:${x(s.baseline_7d)}" title="7-day baseline ${fmtN(s.baseline_7d, 2)}"></span>` : ""}
    ${s.boundary != null ? `<span class="t thr" style="left:${x(s.boundary)}" title="Anomaly threshold ${fmtN(s.boundary, 2)}"></span>` : ""}
    ${s.latest?.value != null ? `<span class="m last" style="left:${x(s.latest.value)}" title="Latest reading ${fmtN(s.latest.value, 2)}">○</span>` : ""}
    ${s.recent_24h != null ? `<span class="m avg" style="left:${x(s.recent_24h)}" title="24-hour average ${fmtN(s.recent_24h, 2)}">◆</span>` : ""}
  </div>`;
}

function allValuesTable(d) {
  const S = d.sensors;
  const row = (label, f) => `<tr><th scope="row">${label}</th>${S.map((s) => `<td class="num">${f(s)}</td>`).join("")}</tr>`;
  return `<div class="scroll"><table class="data thr-table"><thead><tr><th></th>${S.map((s) => `<th class="num">${esc(s.label)}</th>`).join("")}</tr></thead><tbody>
    ${row("Historical reference period", () => `${esc(d.windows.baseline.from.slice(0, 16))} → ${esc(d.windows.baseline.to.slice(0, 16))}`)}
    ${row("Historical baseline (7-day average)", (s) => fmtN(s.baseline_7d, 4))}
    ${row("Baseline readings", (s) => `${s.baseline_readings} / ${d.windows.baseline.expected_readings}`)}
    ${row("Recent 24-hour average", (s) => fmtN(s.recent_24h, 4))}
    ${row("Recent readings", (s) => `${s.recent_readings} / ${d.windows.recent.expected_readings}`)}
    ${row("Latest individual reading", (s) => `${fmtN(s.latest?.value, 4)}<br><small>${esc(s.latest?.ts || "—")}</small>`)}
    ${row("Lower anomaly threshold", (s) => (s.lower_threshold == null ? "n/a (upper rule)" : fmtN(s.lower_threshold, 4)))}
    ${row("Upper anomaly threshold", (s) => (s.upper_threshold == null ? "n/a (lower rule)" : fmtN(s.upper_threshold, 4)))}
    ${row("Percentage deviation", (s) => fmtSigned(s.deviation_pct, 2))}
    ${row("Threshold direction", (s) => esc(s.direction || "—"))}
    ${row("Difference from threshold", (s) => (s.beyond_boundary == null ? "—" : s.beyond_boundary >= 0 ? `passed by ${fmtN(s.beyond_boundary, 4)}` : `${fmtN(-s.beyond_boundary, 4)} to go`))}
    ${row("Threshold status", (s) => esc(s.status_text))}
    ${row("Check-in outcome", (s) => esc(s.outcome_text))}
    ${row("Relevant alert rule", (s) => `${esc(ruleText(s.rule))}<br><small>${esc(s.rule?.description || "")}</small>`)}
    ${row("Matching errors (24 h)", (s) => esc(Object.entries(s.matching_errors_24h).map(([c, n]) => `${c} ×${n}`).join(", ") || "none"))}
    ${row("Typical range (P5–P95, information only)", (s) => (s.reference_range ? `${fmtN(s.reference_range.low, 2)} – ${fmtN(s.reference_range.high, 2)}<br><small>median ${fmtN(s.reference_range.median, 2)}, n = ${s.reference_range.n}</small>` : "—"))}
    ${row("Data provenance", () => `telemetry (historical source) → derived · rules: ${esc(d.rules_source)}`)}
    </tbody></table></div>`;
}
