// Recorded alerts (alert table) and the alert rules behind them.
// Backend: industrial/alerts.py (GET /api/alerts, GET /api/alert-rules), read-only.
// Nothing here computes an alert: the rows were written by Person 5's database
// trigger (T-15, one inserted reading breached a rule) or recorded by the daily
// check-in (24 h average vs 7-day baseline). Neither is a work order.
// Two systems, two lifecycles (docs/ALERT-SYSTEM-COEXISTENCE-REPORT.md):
//   immediate alerts (trigger)  -> an administrator acknowledges / resolves / dismisses them here
//                                  (POST /api/alerts/<id>/status); never closed automatically;
//   check-in tasks (predictive) -> Record tasks and the technician's tick in Factory check-in.
import { getJSON, postJSON, url } from "./api.js";
import { esc, chip, dataTable, empty, errorBlock, loadingBlock, machineLink, fmtN } from "./components.js";

export const ORIGIN_LABEL = { reading: "Immediate telemetry alert", checkin: "Historical predictive alert" };
export const SOURCE_TEXT = { reading: "telemetry trigger (each new reading)", checkin: "historical analysis (24 h average vs 7-day baseline, 06:00)" };
const ORIGIN_CLS = { reading: "info", checkin: "none" };
const RULE_CODES = ["VIB_HIGH_ABS", "VOLT_HIGH_ABS", "PRESSURE_LOW_ABS", "VIB_BASELINE_30", "VOLT_DRIFT", "ROTATE_DROP", "PRESSURE_DRIFT"];
const SEVERITY_CLS = { critical: "high", warning: "moderate", info: "info" };
const STATUS_CLS = { open: "elevated", acknowledged: "moderate", resolved: "low", dismissed: "low" };
const OP = { ">": ">", ">=": "≥", "<": "<", "<=": "≤" };

const num = (x, d = 2) => (x == null ? "—" : Number(x).toFixed(d));
const signed = (x, d = 2) => (x == null ? "—" : `${x > 0 ? "+" : ""}${Number(x).toFixed(d)}`);

// "> 55" for an absolute rule (sensor units), "> +30 % vs 7-day baseline" for a baseline rule.
export function conditionText(rule) {
  const op = OP[rule.operator] || rule.operator;
  return rule.rule_type === "absolute_threshold"
    ? `${rule.metric_label || rule.metric} ${op} ${rule.threshold}`
    : `${rule.metric_label || rule.metric} ${op} ${rule.threshold > 0 ? "+" : ""}${rule.threshold} % vs 7-day baseline`;
}

function observedText(a) {
  if (a.observed_value == null) return "—";
  return a.observed_kind === "reading"
    ? `${num(a.observed_value)} <span class="hint">reading</span>`
    : `${signed(a.observed_value, 1)} % <span class="hint">vs baseline</span>`;
}

function marginText(a) {
  if (a.margin == null) return "—";
  return a.observed_kind === "reading" ? signed(a.margin) : `${signed(a.margin, 1)} pp`;
}

function statusCell(a) {
  const now = chip(a.status, STATUS_CLS[a.status] || "none");
  // as_of view: the row may have been closed after the selected morning.
  const then = a.active && !["open", "acknowledged"].includes(a.status)
    ? ` <span class="hint">active on this date, closed ${esc((a.closed_ts || "").slice(0, 16))}</span>` : "";
  return now + then;
}

function recoveryHTML(a) {
  const r = a.recovery;
  if (!r) return "";
  if (!r.latest) return `<p class="hint">Recovery evidence: ${esc(r.note)}</p>`;
  const shown = a.observed_kind === "reading" ? num(r.latest.value) : `${num(r.latest.value)} (${signed(r.latest.compared, 1)} % vs its 7-day baseline)`;
  return `<p class="${r.still_breaching ? "" : "hint"}"><strong>Recovery evidence</strong> (read-only): latest ${esc(a.rule.metric_label)} reading
    ${esc(r.latest.ts)} = ${shown}, ${r.readings_since_alert} reading(s) since the alert. ${esc(r.note)}</p>`;
}

const pad = (x) => (x && x.length === 16 ? `${x}:00` : x);

// Administrator controls for an ACTIVE immediate alert. Public visitors see them disabled (data-admin).
function lifecycleHTML(a, day) {
  if (a.origin !== "reading" || !["open", "acknowledged"].includes(a.status)) return "";
  const morning = day ? `${day} 06:00:00` : null;
  const floor = [a.triggered_ts, a.acknowledged_ts].filter(Boolean).sort().pop();
  const at = morning && morning > floor ? morning : floor;
  const need = "Administrator access required to change an alert.";
  return `<form class="alert-lifecycle" data-alert-id="${a.alert_id}" novalidate>
      <strong>Manage this immediate alert</strong>
      <label>Data time <input name="at" value="${esc(pad(at))}" size="19" aria-label="Time of the change for alert ${a.alert_id}" data-admin="${need}"></label>
      ${a.status === "open" ? `<button type="button" class="btn small" data-move="acknowledged" data-admin="${need}">Acknowledge</button>` : ""}
      <button type="button" class="btn small" data-move="resolved" data-admin="${need}">Resolve</button>
      <label>Reason <input name="reason" size="28" maxlength="250" placeholder="required to dismiss" aria-label="Reason to dismiss alert ${a.alert_id}" data-admin="${need}"></label>
      <button type="button" class="btn small" data-move="dismissed" data-admin="${need}">Dismiss</button>
      <span class="lifecycle-msg hint" role="status"></span>
      <span class="hint public-hint">Public view: only an administrator can change an alert.</span>
    </form>`;
}

function evidenceHTML(a, day) {
  const parts = [];
  parts.push(`<p><strong>${esc(ORIGIN_LABEL[a.origin])}</strong> · source: ${esc(SOURCE_TEXT[a.origin])}.
    Managed by: ${esc(a.managed_by || "")}</p>`);
  if (a.companion) parts.push(`<p class="notice info"><strong>The same rule is also active in the other system:</strong>
    alert #${a.companion.alert_id} (${esc(ORIGIN_LABEL[a.companion.origin])}, ${esc(a.companion.status)}). These are two independent
    findings of two detection methods, not a duplicate. They may describe one physical condition, so one inspection or work order
    may cover both; each alert keeps its own status and is closed by its own system.</p>`);
  parts.push(`<p><strong>Rule ${esc(a.rule.rule_code)}</strong> (${esc(a.rule.rule_type)}, ${a.rule.owner === "team" ? "team rule, seed.sql" : "extension rule"}${a.rule.is_active ? "" : ", now inactive"}): ${esc(a.rule.description)}</p>`);
  parts.push(`<p>${esc(a.message)}</p>`);
  if (a.after_history) parts.push(`<p class="hint"><strong>Raised after the end of the historical dataset</strong> (2016-01-01 06:00):
    the reading was inserted later (a live or demonstration reading), it is not part of the 2015 source data.</p>`);
  if (a.reading) {
    const v = a.reading.values;
    parts.push(`<p>Triggering reading #${a.reading.telemetry_id} at ${esc(a.reading.ts)}: volt ${num(v.volt)}, rotate ${num(v.rotate)},
      pressure ${num(v.pressure)}, vibration ${num(v.vibration)}.</p>`);
  }
  if (a.baseline) {
    const b = a.baseline;
    parts.push(`<p>Baseline recomputed with the trigger's formula (${esc(b.window)}): ${b.readings} readings from ${esc(b.from)},
      mean ${num(b.mean)}; boundary = mean × (1 + ${a.rule.threshold} / 100) = <strong>${num(b.boundary)}</strong>.
      Stored deviation ${signed(a.observed_value, 1)} %, reading ${num(a.reading?.value)}.</p>`);
  } else if (a.origin === "checkin") {
    parts.push(`<p class="hint">Recorded by the daily check-in at 06:00: the stored value is the change of the 24-hour average against
      the machine's 7-day baseline. Its numbers are on the check-in card and in the machine's operating ranges.</p>`);
  }
  if (a.observed_kind === "reading" && a.origin === "checkin") {
    parts.push(`<p class="hint">Unusual: an absolute rule recorded without a reading.</p>`);
  }
  parts.push(recoveryHTML(a));
  parts.push(`<p class="hint">Work orders raised from this alert: ${a.work_orders}. An alert never becomes a work order by itself.</p>`);
  parts.push(lifecycleHTML(a, day));
  return parts.join("");
}

export function alertRowsHTML(alerts, { showMachine = true, day = null } = {}) {
  const cols = showMachine ? 12 : 10;
  return alerts.map((a) => `<tr>
    <td class="num">#${a.alert_id}<br><button type="button" class="btn small ev-toggle" aria-expanded="false"
      aria-controls="ev-${a.alert_id}">Evidence</button></td>
    <td>${esc((a.triggered_ts || "").slice(0, 16))}${a.after_history ? `<br>${chip("after the 2015 data", "moderate")}` : ""}</td>
    ${showMachine ? `<td>${machineLink(a.machine.machine_id, a.machine.machine_name)} <span class="hint">#${a.machine.machine_id}</span></td><td>${esc(a.plant.city)}</td>` : ""}
    <td>${esc(a.rule.metric_label)}</td>
    <td><code>${esc(a.rule.rule_code)}</code></td>
    <td>${esc(conditionText(a.rule))}</td>
    <td class="num">${observedText(a)}</td>
    <td class="num">${marginText(a)}</td>
    <td>${chip(a.rule.severity, SEVERITY_CLS[a.rule.severity] || "none")}</td>
    <td>${statusCell(a)}</td>
    <td>${chip(ORIGIN_LABEL[a.origin], ORIGIN_CLS[a.origin])}${a.companion ? `<br><small class="hint">also #${a.companion.alert_id}, ${esc(ORIGIN_LABEL[a.companion.origin].toLowerCase())}</small>` : ""}</td>
  </tr>
  <tr class="evidence-row" id="ev-${a.alert_id}" hidden><td colspan="${cols}"><div class="alert-evidence">${evidenceHTML(a, day)}</div></td></tr>`);
}

export function alertTableHTML(alerts, opts = {}) {
  const headers = ["ID", "Raised (data time)", ...(opts.showMachine === false ? [] : ["Machine", "Factory"]),
    "Sensor", "Rule", "Condition", { label: "Observed", num: true }, { label: "Beyond threshold", num: true },
    "Severity", "Status", "Source"];
  return `<div class="table-scroll">${dataTable(headers, alertRowsHTML(alerts, opts), { cls: "alerts-table" })}</div>`;
}

// Evidence rows open and close under their alert (no inline handlers: the page's CSP forbids them).
export function bindEvidence(root) {
  root.querySelectorAll(".ev-toggle").forEach((btn) => btn.addEventListener("click", () => {
    const row = root.querySelector(`#${btn.getAttribute("aria-controls")}`);
    if (!row) return;
    row.hidden = !row.hidden;
    btn.setAttribute("aria-expanded", String(!row.hidden));
    btn.textContent = row.hidden ? "Evidence" : "Hide";
  }));
}

function summaryHTML(d, scope) {
  const s = d.summary;
  const by = (o) => Object.entries(o).map(([k, n]) => `${esc(ORIGIN_LABEL[k] || k)} ${n}`).join(" · ") || "none";
  const when = d.all_dates ? "now (all dates)" : `on ${esc(d.as_of)}`;
  return `<div class="alert-summary chips-row">
      ${chip(`${s.active} active ${when}`, s.active ? "elevated" : "low")}
      ${scope === "machine" ? "" : chip(`${s.active_machines} machine${s.active_machines === 1 ? "" : "s"}`, "info")}
      ${scope === "machine" ? "" : chip(s.active_plants.length ? s.active_plants.join(", ") : "no factory affected", "info")}
      ${chip(`${s.recorded} recorded${d.all_dates ? "" : " up to this date"}`, "none")}
      ${s.raised_last_7_days != null ? chip(`${s.raised_last_7_days} raised in the 7 days before`, "none") : ""}
    </div>
    ${(s.active_same_rule_both_sources || []).length ? `<p class="notice info"><strong>Same machine and rule active in both systems:</strong>
      ${s.active_same_rule_both_sources.map((x) => `<a href="#/machine/${x.machine_id}">machine ${x.machine_id}</a> <code>${esc(x.rule_code)}</code>
      (alerts ${x.alert_ids.map((i) => `#${i}`).join(", ")})`).join("; ")}. Two independent findings, one per source
      (the database allows one active alert per machine, rule and source); they may describe one physical condition.</p>` : ""}
    <p class="hint">Active by source: ${by(s.active_by_origin)}.
      ${Object.keys(s.active_by_severity).length ? `By severity: ${Object.entries(s.active_by_severity).map(([k, n]) => `${esc(k)} ${n}`).join(" · ")}.` : ""}
      ${d.raised_after_as_of ? ` ${d.raised_after_as_of} alert(s) were raised after this date and are not shown; tick “All dates” to include them.` : ""}</p>`;
}

// Acknowledge / resolve / dismiss buttons (administrator). Errors are shown inline, never as a dialog.
export function bindLifecycle(root, onChanged) {
  root.querySelectorAll(".alert-lifecycle").forEach((form) => {
    form.querySelectorAll("[data-move]").forEach((btn) => btn.addEventListener("click", async () => {
      const msg = form.querySelector(".lifecycle-msg");
      const body = { status: btn.dataset.move, at: form.elements.at.value.trim(), reason: form.elements.reason.value.trim() || null };
      form.querySelectorAll("button").forEach((b) => (b.disabled = true));
      msg.textContent = "Saving…";
      try {
        const r = await postJSON(`/api/alerts/${form.dataset.alertId}/status`, body);
        msg.textContent = `Saved: ${r.before} → ${r.after} at ${r.at}.`;
        await onChanged?.();
      } catch (e) {
        msg.textContent = `Not saved: ${e.message}`;
        form.querySelectorAll("button").forEach((b) => (b.disabled = false));
      }
    }));
  });
}

// The register: filters (status, source, rule, machine, all dates) + summary + table. The factory filter is the
// page's own. Writes only through bindLifecycle.
export async function loadAlertRegister(el, { day, plant = null, machine = null, signal, scope = "fleet" }) {
  const state = { state: scope === "machine" ? "all" : "active", origin: "all", all: false, rule: "", machine: "" };
  const draw = async () => {
    el.querySelector(".alert-body").innerHTML = loadingBlock(140);
    let d;
    try {
      d = await getJSON(url("/api/alerts", { as_of: state.all ? null : day, all: state.all ? 1 : null, plant,
                                             machine: machine ?? (/^\d{1,6}$/.test(state.machine) ? state.machine : null),
                                             state: state.state, origin: state.origin, rule: state.rule || null }), { signal });
    } catch (e) { if (!signal?.aborted) el.querySelector(".alert-body").innerHTML = errorBlock(e); return; }
    if (signal?.aborted) return;
    const what = state.state === "active" ? "active" : state.state === "closed" ? "closed" : "recorded";
    el.querySelector(".alert-body").innerHTML = summaryHTML(d, scope) + (d.alerts.length
      ? alertTableHTML(d.alerts, { showMachine: scope !== "machine", day: state.all ? null : day }) + (d.truncated ? `<p class="hint">Showing the newest ${d.alerts.length}.</p>` : "")
      : empty(`No ${what} alert`, scope === "machine" ? " for this machine" : (plant ? " in this factory" : "")));
    bindEvidence(el);
    bindLifecycle(el, draw);
  };
  el.innerHTML = `
    <div class="panel-tools alert-filters" style="margin-bottom:8px;flex-wrap:wrap">
      <label>Status <select data-f="state"><option value="active">active (open or acknowledged)</option><option value="open">open</option>
        <option value="acknowledged">acknowledged</option><option value="closed">closed</option><option value="resolved">resolved</option>
        <option value="dismissed">dismissed</option><option value="all">all</option></select></label>
      <label>Source <select data-f="origin"><option value="all">all sources</option><option value="reading">immediate telemetry alerts</option><option value="checkin">historical predictive alerts</option></select></label>
      <label>Rule <select data-f="rule"><option value="">all rules</option>${RULE_CODES.map((c) => `<option>${c}</option>`).join("")}</select></label>
      ${scope === "machine" ? "" : `<label>Machine # <input data-f="machine" inputmode="numeric" size="5" maxlength="6" placeholder="any"></label>`}
      <label class="toggle"><input type="checkbox" data-f="all"> All dates (also readings inserted after the historical data)</label>
    </div>
    <div class="alert-body"></div>`;
  el.querySelector('[data-f="state"]').value = state.state;
  el.querySelectorAll("[data-f]").forEach((input) => input.addEventListener("change", () => {
    const f = input.dataset.f;
    state[f] = input.type === "checkbox" ? input.checked : input.value;
    draw();
  }));
  await draw();
}

// Every alert_rule row and the evaluator(s) that apply it in THIS database.
export function rulesTableHTML(r) {
  const who = { trigger: "Immediate · trigger, each new reading", checkin: "Predictive · check-in, 24 h average at 06:00" };
  const MODE = { reading: "single readings", daily_average: "24 h average", both: "both" };
  const body = r.rules.map((x) => `<tr class="${x.is_active ? "" : "muted"}">
      <td><code>${esc(x.rule_code)}</code><br><small class="hint">${esc(x.description)}</small></td>
      <td>${esc(x.metric_label)}</td>
      <td>${x.rule_type === "absolute_threshold" ? "absolute" : "baseline"}</td>
      <td>${esc(conditionText(x))}${x.rule_type === "baseline_deviation" ? `<br><small class="hint">boundary = baseline × ${fmtN(1 + x.threshold / 100, 2)}</small>` : ""}</td>
      <td>${chip(x.severity, SEVERITY_CLS[x.severity] || "none")}</td>
      <td>${x.is_active ? (x.evaluated_by.map((k, i) => `${esc(who[k])}<br><small class="hint">${esc(x.calculation?.[i] || "")}</small>`).join("<br>") || "none") : "inactive"}
        ${x.evaluation_mode ? `<br><small>mode: <code>${esc(x.evaluation_mode)}</code> (${esc(MODE[x.evaluation_mode] || "")})</small>` : ""}</td>
      <td>${x.owner === "team" ? "team (seed.sql, T-13)" : "extension"}</td>
      <td class="num">${x.recorded_alerts}</td></tr>`);
  return dataTable(["Rule", "Sensor", "Type", "Condition", "Severity", "Evaluated by", "Defined by", { label: "Alerts", num: true }], body) +
    `<p class="hint" style="margin-top:6px">${r.trigger_installed ? "" : "<strong>The T-15 trigger is not installed in this database.</strong> "}
     ${esc(r.evaluators.trigger)}</p>
     <p class="${r.evaluation_modes ? "hint" : "notice warn"}">${esc(r.classification || "")}</p><p class="hint">${esc(r.evaluators.checkin)}</p><p class="hint">${esc(r.historical_load)}</p>`;
}

export async function loadRules(el, { signal } = {}) {
  el.innerHTML = loadingBlock(160);
  try {
    const r = await getJSON("/api/alert-rules", { signal });
    if (!signal?.aborted) el.innerHTML = rulesTableHTML(r);
    return r;
  } catch (e) { if (!signal?.aborted) el.innerHTML = errorBlock(e); }
}
