// Module 6 — Maintenance planning calendar (FullCalendar).
// Shows recorded replacements and failures (historical), the rule model's
// daily tasks (derived, never after as_of), user-entered plans and, in
// Simulation mode, simulated maintenance / inspection stops. A plan is
// validated on the server (read-only call) before it can be saved; double
// booking and machine conflicts block saving, other findings are warnings.
import { getJSON, postJSON, url } from "../api.js";
import { getCtx, isSim } from "../context.js";
import { isAdmin } from "../auth.js";
import { shared } from "../main.js";
import { panel, esc, errorBlock, loadingBlock, provs, prov, toast, empty, fmtN } from "../components.js";

const COMP_SPECIALTY = { comp1: "Electrical", comp2: "Mechanical", comp3: "Hydraulics", comp4: "Vibration analysis" };
let cal = null;
const page = { tech: null };

export function dispose() { try { cal?.destroy(); } catch { /* gone */ } cal = null; }

export async function render(root, { signal }) {
  const c = getCtx();
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Module 6 · Planning layer (optional extension)</div><h1>Maintenance planning</h1>
      <p>Recorded work, the rule model's daily tasks and planned work in one calendar. Click a task or an empty slot to plan
      work; drag a plan to move it. Every plan is checked for technician double-booking, machine conflicts, coverage,
      specialty and shift impact before it is saved.</p>
      <div class="notice warn" style="margin-top:8px"><strong>Plans are not work orders.</strong> The project's official workflow is the
        <code>work_order</code> table (requested → planned → in_progress ↔ waiting_parts → done → closed; form T-18, Person 7;
        transition trigger T-14, Person 5). This calendar stores <em>planning entries</em> in a separate table
        (<code>maintenance_plan</code>) and never reads or writes work orders. How plans should feed official work orders is a
        pending group decision.</div></div></div>
    <div class="grid g3">
      <section class="panel span2"><div class="panel-head"><div class="legend-row" id="pl-legend"></div>
        <div class="panel-tools"><select id="pl-tech" class="btn small"><option value="">All technicians</option></select></div></div>
        <div class="panel-body"><div id="pl-cal"></div><p class="hint" id="pl-note"></p></div></section>
      <div class="grid" style="align-content:start">
        ${panel({ id: "pl-form", title: "Add a planning entry (not a work order)", provenance: ["user_entered"], body: formHTML(c) })}
        ${panel({ id: "pl-sel", title: "Selected", body: empty("Click an event") })}
        ${panel({ id: "pl-techs", title: "Technician workload", sub: "planned hours in the next two weeks", body: loadingBlock(140) })}
      </div>
    </div>`;
  const legend = [["recorded_maintenance", "Recorded replacement", "historical_source"], ["recorded_failure", "Recorded failure", "historical_source"],
    ["task_maintenance", "Maintenance due (rule)", "derived"], ["task_inspection", "Inspection due (rule)", "derived"], ["plan", "Planned (user)", "user_entered"],
    ...(isSim(c) ? [["simulated_maintenance", "Simulated stop", "simulated"]] : [])];
  root.querySelector("#pl-legend").innerHTML = legend.map(([k, l]) => `<span><span class="swatch ev-${k}" style="background:var(--fc-event-bg-color)"></span>${esc(l)}</span>`).join("");
  bindForm(root, signal);
  await technicians(root, signal);
  if (!window.FullCalendar) { root.querySelector("#pl-cal").innerHTML = errorBlock("FullCalendar did not load"); return; }
  cal = new window.FullCalendar.Calendar(root.querySelector("#pl-cal"), {
    initialView: "dayGridMonth", initialDate: c.day, firstDay: 1, height: "auto", nowIndicator: false,
    headerToolbar: { left: "prev,next today", center: "title", right: "dayGridMonth,timeGridWeek,listWeek" },
    buttonText: { today: "as-of day", month: "Month", week: "Week", list: "List" },
    now: `${c.day}T06:00:00`, dayMaxEvents: 4, eventTimeFormat: { hour: "2-digit", minute: "2-digit", hour12: false },
    slotMinTime: "05:00:00", slotMaxTime: "24:00:00", selectable: true, editable: isAdmin(), eventStartEditable: isAdmin(), eventDurationEditable: isAdmin(),
    events: (info, ok, fail) => {
      const p = { as_of: c.day, from: info.startStr.slice(0, 10), to: shiftDate(info.endStr.slice(0, 10), -1), plant: c.plant, technician: page.tech,
                  scenario: isSim(c) ? c.scenario : null };
      getJSON(url("/api/maintenance/calendar", p), { signal }).then((d) => {
        root.querySelector("#pl-note").innerHTML = `${d.events.length} events · ${provs(d.provenance)} · rule tasks shown only up to ${esc(d.as_of)}`;
        ok(d.events.map((e) => ({ id: e.id, title: e.title, start: e.start.replace(" ", "T"), end: e.end ? e.end.replace(" ", "T") : undefined,
          allDay: !!e.allDay || (!e.end && e.kind.startsWith("recorded")), classNames: [`ev-${e.kind}`, e.status ? `st-${e.status}` : ""],
          editable: isAdmin() && e.kind === "plan" && e.status === "planned", extendedProps: e })));
      }).catch((e) => { if (!signal.aborted) { toast(e.message, true); fail(e); } });
    },
    eventClick: ({ event }) => selectEvent(root, event.extendedProps, signal),
    select: (info) => {
      const s = info.allDay ? `${info.startStr}T08:00` : info.startStr.slice(0, 16);
      const e = info.allDay ? `${info.startStr}T10:00` : info.endStr.slice(0, 16);
      fillForm(root, { planned_start: s, planned_end: e });
      cal.unselect();
    },
    eventDrop: (info) => movePlan(info, signal), eventResize: (info) => movePlan(info, signal),
  });
  cal.render();
}

function shiftDate(d, n) { const x = new Date(`${d}T00:00:00Z`); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); }

function formHTML(c) {
  const ms = shared.machines.filter((m) => !c.plant || m.plant_id === c.plant);
  return `<form id="pl-f" class="form-grid" style="grid-template-columns:1fr 1fr" novalidate>
    <label class="field wide">Machine<select name="machine_id" required>${ms.map((m) => `<option value="${m.machine_id}" ${m.machine_id === c.machine ? "selected" : ""}>${esc(m.machine_name)} · ${esc(m.city)}</option>`).join("")}</select></label>
    <label class="field">Type<select name="plan_type"><option value="preventive">Preventive</option><option value="inspection">Inspection</option><option value="corrective">Corrective</option></select></label>
    <label class="field">Component<select name="component_code"><option value="">—</option>${Object.entries(COMP_SPECIALTY).map(([k, v]) => `<option value="${k}">${k} · ${v}</option>`).join("")}</select></label>
    <label class="field wide">Title<input name="title" maxlength="200" required placeholder="e.g. Replace spindle bearing"></label>
    <label class="field">Start<input type="datetime-local" name="planned_start" value="${c.day}T08:00" required></label>
    <label class="field">End<input type="datetime-local" name="planned_end" value="${c.day}T10:00" required></label>
    <label class="field wide">Technician<select name="technician_id"><option value="">Unassigned</option></select></label>
    <div class="wide hint" id="pl-sugg"></div>
    <label class="field wide">Note<textarea name="note" rows="2" maxlength="2000"></textarea></label>
    <input type="hidden" name="alert_id">
    <div class="wide" id="pl-check"></div>
    <div class="wide chips-row"><button type="button" class="btn" id="pl-validate">Check plan</button><button type="submit" class="btn primary" id="pl-save" disabled data-admin="Administrator access required to save maintenance plans.">Save plan</button>
      <span class="hint public-hint">Public demo: you can check a plan; saving needs an administrator.</span></div>
  </form>`;
}

function readForm(root) {
  const f = root.querySelector("#pl-f");
  const v = (n) => f.elements[n].value;
  return { machine_id: Number(v("machine_id")), plan_type: v("plan_type"), component_code: v("component_code") || null, title: v("title").trim(),
    planned_start: v("planned_start").replace("T", " ") + ":00", planned_end: v("planned_end").replace("T", " ") + ":00",
    technician_id: v("technician_id") ? Number(v("technician_id")) : null, note: v("note") || null, alert_id: v("alert_id") ? Number(v("alert_id")) : null };
}

function fillForm(root, vals) {
  const f = root.querySelector("#pl-f");
  for (const [k, v] of Object.entries(vals)) if (f.elements[k] && v != null) f.elements[k].value = v;
  root.querySelector("#pl-save").disabled = true;
  root.querySelector("#pl-check").innerHTML = "";
  suggest(root);
  f.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

let suggTimer;
function bindForm(root, signal) {
  const f = root.querySelector("#pl-f");
  f.addEventListener("change", (e) => {
    root.querySelector("#pl-save").disabled = true;
    if (["machine_id", "component_code", "planned_start", "planned_end"].includes(e.target.name)) { clearTimeout(suggTimer); suggTimer = setTimeout(() => suggest(root), 150); }
  });
  root.querySelector("#pl-validate").onclick = () => validate(root, signal);
  f.onsubmit = async (e) => {
    e.preventDefault();
    const ok = await validate(root, signal);
    if (!ok) return;
    try {
      const r = await postJSON("/api/maintenance/plans", readForm(root));
      toast(`Plan #${r.plan_id} saved${r.warnings.length ? ` with ${r.warnings.length} warning(s)` : ""}`);
      root.querySelector("#pl-save").disabled = true;
      cal?.refetchEvents();
      technicians(root, signal);
    } catch (err) { toast(err.message, true); }
  };
  suggest(root);
}

async function suggest(root) {
  const b = readForm(root);
  const box = root.querySelector("#pl-sugg");
  const sel = root.querySelector('#pl-f [name="technician_id"]');
  try {
    const d = await getJSON(url("/api/technicians/suggest", { machine: b.machine_id, component: b.component_code, start: b.planned_start, end: b.planned_end }));
    const cur = sel.value;
    sel.innerHTML = `<option value="">Unassigned</option>` + d.candidates.map((t) =>
      `<option value="${t.technician_id}">${esc(t.full_name)} · ${esc(t.specialty)}${t.covers_plant ? "" : " (fallback)"}${t.specialty_match ? " ✓" : ""}${t.conflicts.length ? " ⚠ busy" : ""}</option>`).join("");
    const best = d.candidates.find((t) => t.covers_plant && !t.conflicts.length && (t.specialty_match || !d.required_specialty));
    sel.value = cur && d.candidates.some((t) => String(t.technician_id) === cur) ? cur : best ? String(best.technician_id) : "";
    box.innerHTML = d.required_specialty ? `${esc(b.component_code)} needs <strong>${esc(d.required_specialty)}</strong>.
      ${best ? `Suggested: ${esc(best.full_name)} (covers the plant, free at that time).` : "No covering specialist is free: a fallback is needed."}` : "Pick a component to match the technician's specialty.";
  } catch (e) { box.textContent = e.message; }
}

async function validate(root, signal) {
  const box = root.querySelector("#pl-check");
  const b = readForm(root);
  if (!b.title) { box.innerHTML = `<div class="notice err">A title is required.</div>`; return false; }
  try {
    const d = await postJSON("/api/maintenance/plans/validate", b, { signal });
    box.innerHTML = (d.errors.length ? `<div class="notice err"><strong>Cannot save:</strong><ul style="margin:4px 0 0 18px;padding:0">${d.errors.map((e) => `<li>${esc(e.message)}</li>`).join("")}</ul></div>` : `<div class="notice ok">✓ No blocking conflict.</div>`) +
      (d.warnings.length ? `<div class="notice warn"><ul style="margin:0 0 0 18px;padding:0">${d.warnings.map((w) => `<li>${esc(w.message)}</li>`).join("")}</ul></div>` : "");
    root.querySelector("#pl-save").disabled = !d.valid || !isAdmin();
    return d.valid;
  } catch (e) { box.innerHTML = errorBlock(e); root.querySelector("#pl-save").disabled = true; return false; }
}

function selectEvent(root, e, signal) {
  const box = root.querySelector("#pl-sel .panel-body");
  const m = shared.machines.find((x) => x.machine_id === e.machine_id);
  box.innerHTML = `<h4>${esc(e.title)}</h4> ${prov(e.provenance)}
    <dl class="kv" style="margin-top:8px"><dt>Start</dt><dd>${esc(e.start)}</dd>${e.end ? `<dt>End</dt><dd>${esc(e.end)}</dd>` : ""}
    ${e.technician ? `<dt>Technician</dt><dd>${esc(e.technician)}</dd>` : ""}${e.status ? `<dt>Status</dt><dd>${esc(e.status)}</dd>` : ""}
    ${e.note ? `<dt>Note</dt><dd>${esc(e.note)}</dd>` : ""}</dl>
    <div class="detail-links" style="margin-top:10px">
      ${e.kind.startsWith("task_") ? `<button class="btn small primary" id="pl-fromtask">Plan this ${e.kind === "task_maintenance" ? "maintenance" : "inspection"}</button>` : ""}
      ${e.kind === "plan" && (e.status === "planned" || e.status === "overdue") ? `<button class="btn small" data-st="done" data-admin="Administrator access required to change this plan.">Mark done</button><button class="btn small danger" data-st="cancelled" data-admin="Administrator access required to change this plan.">Cancel plan</button>` : ""}
      ${m ? `<a class="btn small" href="#/machine/${m.machine_id}/risk">Machine risk</a>` : ""}
      ${e.episode_id ? `<a class="btn small" href="#/oee">Episode in States & OEE</a>` : ""}</div>`;
  box.querySelector("#pl-fromtask")?.addEventListener("click", () => {
    const day = e.start.slice(0, 10);
    fillForm(root, { machine_id: e.machine_id, plan_type: e.kind === "task_maintenance" ? "corrective" : "inspection",
                     title: e.kind === "task_maintenance" ? "Maintenance stop (rule task)" : "Inspection (rule task)",
                     planned_start: `${day}T08:00`, planned_end: `${day}T10:00` });
  });
  box.querySelectorAll("[data-st]").forEach((b) => b.onclick = async () => {
    try { await postJSON(`/api/maintenance/plans/${e.plan_id}`, { status: b.dataset.st }); toast(`Plan #${e.plan_id} ${b.dataset.st}`); cal?.refetchEvents(); technicians(root, signal); }
    catch (err) { toast(err.message, true); }
  });
}

async function movePlan(info, signal) {
  const e = info.event.extendedProps;
  const fmt = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}:00`;
  const start = info.event.start, end = info.event.end || new Date(start.getTime() + 2 * 3600e3);
  try {
    const r = await postJSON(`/api/maintenance/plans/${e.plan_id}`, { planned_start: fmt(start), planned_end: fmt(end) }, { signal });
    toast(`Plan moved${r.warnings?.length ? ` · ${r.warnings.map((w) => w.message).join("; ")}` : ""}`);
  } catch (err) { info.revert(); toast(`Not moved: ${err.message}`, true); }
}

async function technicians(root, signal) {
  const c = getCtx();
  const box = root.querySelector("#pl-techs .panel-body");
  try {
    const d = await getJSON(url("/api/technicians", { as_of: c.day }), { signal });
    const sel = root.querySelector("#pl-tech");
    sel.innerHTML = `<option value="">All technicians</option>` + d.technicians.map((t) => `<option value="${t.technician_id}" ${page.tech === t.technician_id ? "selected" : ""}>${esc(t.full_name)}</option>`).join("");
    sel.onchange = () => { page.tech = sel.value ? Number(sel.value) : null; cal?.refetchEvents(); };
    const max = Math.max(8, ...d.technicians.map((t) => t.planned_hours));
    box.innerHTML = `<table class="data"><thead><tr><th>Technician</th><th>Specialty</th><th>Plants</th><th class="num">Planned h</th></tr></thead><tbody>
      ${d.technicians.map((t) => `<tr><td>${esc(t.full_name)}${t.is_active ? "" : ' <span class="chip none">inactive</span>'}${t.conflicts.length ? ' <span class="chip high">double-booked</span>' : ""}</td>
        <td>${esc(t.specialty)}</td><td class="hint">${t.plants.map((p) => esc(p.city) + (p.home ? "*" : "")).join(", ")}</td>
        <td class="num">${fmtN(t.planned_hours, 1)} <span style="display:inline-block;height:7px;border-radius:3px;background:var(--prov-user);width:${Math.round(50 * t.planned_hours / max)}px"></span></td></tr>`).join("")}
      </tbody></table><p class="hint">* home plant · window ${esc(d.from)} → ${esc(d.to)}</p>`;
  } catch (e) { if (!signal.aborted) box.innerHTML = errorBlock(e); }
}
