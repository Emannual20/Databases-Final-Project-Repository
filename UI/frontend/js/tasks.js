// The technicians' daily tasks: loading the report, drawing a task card,
// and the "inspected" checkbox. Used by the map page and the floor view.
import { getJSON, postJSON } from "./api.js";
import { esc } from "./ui.js";

// READ-ONLY: the tasks already recorded for that morning. Opening a page
// never writes to the database (fix for the audited POST-on-view defect).
export function loadReport(day) {
  return getJSON(`/api/daily-report?date=${encodeURIComponent(day)}`);
}

// READ-ONLY: what the 06:00 predictive check would record that morning.
export function previewReport(day) {
  return getJSON(`/api/daily-report/preview?date=${encodeURIComponent(day)}`);
}

// EXPLICIT write: runs the predictive algorithm for that morning (safe to
// repeat) and records its tasks. Only called from the "Record tasks" button.
export function recordReport(day) {
  return postJSON("/api/daily-report/generate", { date: day });
}

// The immediate alerts Record tasks leaves alone, and new findings on a rule the database trigger also
// evaluates (VIB_BASELINE_30). With migration 008 (one active alert per machine, rule and source) such a
// finding is recorded as the check-in's own alert next to the trigger's; without 008 the database allows
// only one, so the finding is "held" and shown here. All from the read-only preview.
function coexistenceHTML(preview) {
  const held = preview.held_by_immediate_alert || [];
  const imm = preview.immediate_alerts_active_not_managed_here || 0;
  const both = preview.alerts_unique_per_source ? (preview.new_tasks || []).filter((t) => t.immediate_alert_same_rule) : [];
  if (!held.length && !imm && !both.length) return "";
  const bothList = both.map((h) => `<a href="#/machine/${h.machine_id}">machine ${h.machine_id}</a> ${esc(h.rule)} ${
    h.change_pct > 0 ? "+" : ""}${h.change_pct} %`).join(", ");
  const heldList = held.map((h) => `<a href="#/machine/${h.machine_id}">machine ${h.machine_id}</a> ${esc(h.rule)} ${
    h.change_pct > 0 ? "+" : ""}${h.change_pct} %`).join(", ");
  return `<div class="record-bar coexist hint">${imm ? `<span>${chip_(imm)} immediate alert${imm === 1 ? "" : "s"} from the database trigger
      ${imm === 1 ? "is" : "are"} active. Record tasks does not close or adopt them; an administrator manages them in
      <a href="#/predictive">Recorded alerts</a>.</span>` : ""}
    ${both.length ? `<span><strong>${both.length} new finding${both.length === 1 ? "" : "s"} on a rule the trigger also evaluates</strong>
      (${bothList}): the trigger already has an active alert there. Record tasks records the check-in's own alert
      beside it (one active alert per machine, rule and source); each is managed by its own system.</span>` : ""}
    ${held.length ? `<span><strong>${held.length} finding${held.length === 1 ? "" : "s"} held by an immediate alert</strong> on the same rule
      (${heldList}): the database allows one active alert per machine and rule, so the check-in shows the finding here
      instead of recording a second alert. Migration 008 (local proposal) lets each system keep one active alert for the rule.</span>` : ""}</div>`;
}
const chip_ = (n) => `<span class="chip info">${n}</span>`;

export function recordBarHTML(preview) {
  if (!preview) return "";
  const n = preview.new_tasks.length;
  if (!n && !preview.older_open_tasks_to_recheck) {
    return `<div class="record-bar"><span class="chip low">✓ Check-in up to date</span>
      <span class="hint">The 06:00 predictive check finds nothing new to record.</span></div>${coexistenceHTML(preview)}`;
  }
  return `<div class="record-bar notice warn">
      <span><strong>${n} new task${n === 1 ? "" : "s"}</strong> found by the 06:00 predictive check, not recorded yet${
        preview.older_open_tasks_to_recheck ? `; ${preview.older_open_tasks_to_recheck} older open task(s) to re-check` : ""}.</span>
      <button class="btn primary small" id="record-tasks" data-admin="Administrator access required to record tasks.">Record tasks</button>
      <span class="hint">Viewing never writes; this button does.<span class="public-hint"> Public demo: an administrator records tasks.</span></span></div>${coexistenceHTML(preview)}`;
}

// One line after Record tasks: what the check-in did to its OWN tasks, and that immediate alerts were not touched.
export function recordedText(g) {
  if (!g) return "Tasks recorded";
  return `Tasks recorded: ${g.created} new, ${g.closed_fixed + g.closed_back_to_normal} closed automatically` +
    (g.held_by_immediate_alert ? `, ${g.held_by_immediate_alert} held by an immediate alert` : "") +
    ". Immediate alerts were not changed.";
}

const CLOSED_TEXT = {
  inspected: "Inspected",
  fixed: "Closed automatically: component replaced",
  normal: "Closed automatically: readings back to normal",
};

const LOCK_TEXT = {
  fixed: "closed automatically later (component replaced)",
  normal: "closed automatically later (readings back to normal)",
  inspected: "ticked as inspected on a later morning",
  closed: "closed later",
};

export function taskCardHTML(t, { showMachine = true } = {}) {
  const pending = t.state === "pending";
  // A task that is pending on this morning but was closed on a later one
  // must not be ticked here: that would overwrite the later record (D-09).
  const locked = pending && t.locked;
  const tickable = !locked && (pending || t.state === "inspected");
  const lockNote = locked
    ? `<p class="task-meta hint task-locked">🔒 Open on this morning; ${esc(LOCK_TEXT[t.locked] ?? "closed later")} on ${esc((t.closed_later ?? "").slice(0, 10))}. Not tickable here, so the later record is kept.</p>`
    : "";
  const check = locked
    ? `<span class="task-auto" title="${esc(LOCK_TEXT[t.locked] ?? "")}">🔒</span>`
    : tickable
    ? `<input type="checkbox" class="task-check" data-alert-id="${t.alert_id}"
              data-admin="Administrator access required to record this inspection."
              ${t.state === "inspected" ? "checked" : ""}
              aria-label="Mark ${esc(t.machine.machine_name)} as inspected">`
    : `<span class="task-auto" title="${esc(CLOSED_TEXT[t.state])}">✔</span>`;

  const machine = showMachine
    ? `<a class="task-machine" href="#/site/${t.plant.plant_id}/machine/${t.machine.machine_id}">${esc(t.machine.machine_name)}</a>`
    : `<span class="task-machine">${esc(t.signal)}</span>`;

  return `
    <li class="task ${t.kind} state-${t.state}">
      <label class="task-tick">${check}</label>
      <div class="task-body">
        <div class="task-head">
          ${machine}
          <span class="badge ${t.kind}">${t.kind === "maintenance" ? "Maintenance" : "Inspection"}</span>
          ${t.origin === "reading" ? `<span class="chip info" title="Opened by the database trigger trg_telemetry_check_alert_rules when a reading was inserted; not found by the 06:00 check-in">Database trigger (T-15) · ${esc(t.rule_code || "")} ${esc(t.rule_condition || "")}</span>` : ""}
        </div>
        <p class="task-problem">${esc(t.problem)}</p>
        ${evidenceHTML(t)}
        ${lockNote}
        ${pending ? `
          <p class="task-label">Prepare</p>
          <ul class="task-prepare">${t.prepare.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
          <p class="task-meta">
            ${t.technician ? `<span title="Computed from plant coverage and specialty. A recommendation, not an assignment: assign work with a work order or a plan.">👷 Suggested: ${esc(t.technician.name)} <span class="hint">(${esc(t.technician.specialty)}; recommendation, not assigned)</span></span>` : "👷 no technician covers this plant"}
            ${t.carried_over ? ` · <span class="carried">open since ${esc(t.raised.slice(0, 10))}</span>` : ""}
          </p>` : `<p class="task-meta hint">${esc(CLOSED_TEXT[t.state])}</p>`}
      </div>
    </li>`;
}

// Wire every checkbox under root. onChanged() runs after a successful save.
// The numbers behind the task (backend: industrial/thresholds.py, rule from alert_rule).
function evidenceHTML(t) {
  const e = t.evidence;
  if (!e || e.boundary == null) return "";
  const op = { ">=": "≥", ">": ">", "<=": "≤", "<": "<" }[e.operator] || e.operator;
  const f = (v) => (v == null ? "—" : Number(v).toFixed(2));
  return `<p class="task-evidence">24 h average <strong>${f(e.recent_24h)}</strong> vs ${e.direction} threshold <strong>${f(e.boundary)}</strong>
    (7-day baseline ${f(e.baseline_7d)}, rule ${esc(e.rule_code)} ${op} ${e.threshold_pct > 0 ? "+" : ""}${e.threshold_pct} %)
    · <a href="#/machine/${t.machine.machine_id}/ranges">sensor ranges →</a>
    · <a href="#/work-orders/new/${t.machine.machine_id}">create work order →</a></p>`;
}

export function bindCheckboxes(root, day, onChanged) {
  root.querySelectorAll(".task-check").forEach((box) => {
    box.addEventListener("change", async () => {
      box.disabled = true;
      try {
        await postJSON(`/api/tasks/${box.dataset.alertId}/inspected`, { inspected: box.checked, date: day });
        await onChanged();
      } catch (e) {
        box.checked = !box.checked;
        box.disabled = false;
        alert(`Could not save: ${e.message}`);
      }
    });
  });
}
