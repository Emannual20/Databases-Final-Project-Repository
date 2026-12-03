// The technicians' daily tasks: loading the report, drawing a task card,
// and the "inspected" checkbox. Used by the map page and the floor view.
import { postJSON } from "./api.js";
import { esc } from "./ui.js";

// Runs the predictive algorithm for that morning (safe to repeat) and
// returns the daily report.
export function loadReport(day) {
  return postJSON("/api/daily-report/generate", { date: day });
}

const CLOSED_TEXT = {
  inspected: "Inspected",
  fixed: "Closed automatically: component replaced",
  normal: "Closed automatically: readings back to normal",
};

export function taskCardHTML(t, { showMachine = true } = {}) {
  const pending = t.state === "pending";
  const tickable = pending || t.state === "inspected";
  const check = tickable
    ? `<input type="checkbox" class="task-check" data-alert-id="${t.alert_id}"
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
        </div>
        <p class="task-problem">${esc(t.problem)}</p>
        ${pending ? `
          <p class="task-label">Prepare</p>
          <ul class="task-prepare">${t.prepare.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
          <p class="task-meta">
            ${t.technician ? `👷 ${esc(t.technician.name)} <span class="hint">(${esc(t.technician.specialty)})</span>` : "👷 no technician covers this plant"}
            ${t.carried_over ? ` · <span class="carried">open since ${esc(t.raised.slice(0, 10))}</span>` : ""}
          </p>` : `<p class="task-meta hint">${esc(CLOSED_TEXT[t.state])}</p>`}
      </div>
    </li>`;
}

// Wire every checkbox under root. onChanged() runs after a successful save.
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
