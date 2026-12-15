// Work orders (Person 7, backlog T-18 / T-27): the project's official
// workflow on the work_order table, the same rules as the group's Datasette
// interface (branch feature/p7-interface-work-orders).
//
//   #/work-orders        list with status filter + create form
//   #/work-orders/<id>   one work order and its status form
//   #/work-orders/new/<machine>  create form with that machine chosen (from a
//                        recommendation, the floor panel or the machine page)
//
// The server decides everything: Person 5's trigger decides which status
// changes are legal (the page only shows what the server reports it
// allows), the CHECK constraints decide which fields a status needs, and
// Q7's rule (technicians covering the machine's plant) is checked again on
// the server. When the database refuses, its own message is shown
// unchanged. Public visitors can read; every write needs an administrator,
// except that the technician a work order is assigned to may move it to
// planned (to themselves), in progress, waiting for parts or done (the server
// checks the assignment again inside the write transaction; closing stays an
// administrator sign-off).
import { getJSON, url, API } from "../api.js";
import { csrfToken, isAdmin, isTechnician, technician, sessionLost } from "../auth.js";
import { esc, errorBlock, loadingBlock, empty, dataTable, toast } from "../components.js";

const LABEL = { requested: "requested", planned: "planned", in_progress: "in progress", waiting_parts: "waiting for parts",
  done: "done", closed: "closed" };
const ADMIN_MSG = "Administrator access required to create or change work orders.";
const page = { status: "", machine: null };

// POST that keeps the server's structured refusal (error, db_message, explanation, field).
async function post(path, body) {
  const res = await fetch(API + path, { method: "POST", body: JSON.stringify(body),
    headers: { "Content-Type": "application/json", ...(csrfToken() ? { "X-CSRF-Token": csrfToken() } : {}) } });
  let data = {};
  try { data = await res.json(); } catch { /* empty body */ }
  if (res.status === 401 && data.code === "auth_required") sessionLost();
  return { ok: res.ok, status: res.status, data };
}

function refusalHTML(d) {
  return `<div class="notice err" role="alert"><strong>${esc(d.error || "The request was refused.")}</strong>
    ${d.db_message ? `<div style="margin-top:6px">Database rejection: <code class="wo-db-message">${esc(d.db_message)}</code></div>
      <div class="hint" style="margin-top:4px">${esc(d.explanation || "")}</div>` : ""}</div>`;
}

const chip = (s) => `<span class="chip wo-${esc(s)}">${esc(LABEL[s] || s)}</span>`;

export async function render(root, { params, signal }) {
  // params: ["new", machineId, undefined] | [undefined, undefined, workOrderId] | []
  if (params[2]) return renderDetail(root, Number(params[2]), signal);
  if (params[0] === "new") page.machine = params[1];
  return renderList(root, signal);
}

// ---- list + create ---------------------------------------------------------
async function renderList(root, signal) {
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Official workflow · T-18 Person 7 · trigger T-14 Person 5</div><h1>Work orders</h1>
      <p>Work to be done on a machine, with a status and a technician. A new work order starts as <em>requested</em> and moves
      requested → planned → in progress ↔ waiting for parts → done → closed. The database decides every move: illegal moves
      and incomplete rows are refused with the database's own message.</p>
      <p class="hint">Not the same as an alert (a rule was breached), a daily-report task, a planning entry on the
      <a href="#/planning">planning calendar</a>, or a recorded maintenance event from the 2015 data. Creating a work order
      creates none of those.</p></div></div>
    <div id="wo-trigger"></div>
    <div class="grid g3">
      <section class="panel span2"><div class="panel-head"><h3>Work orders</h3><div class="panel-tools">
        <select id="wo-filter" class="btn small" aria-label="Filter by status"></select></div></div>
        <div class="panel-body" id="wo-list">${loadingBlock(160)}</div></section>
      <section class="panel"><div class="panel-head"><h3>Create a work order</h3></div>
        <div class="panel-body" id="wo-create">${loadingBlock(220)}</div></section>
    </div>`;
  await Promise.all([loadList(root, signal), loadForm(root, signal)]);
}

async function loadList(root, signal) {
  const box = root.querySelector("#wo-list");
  try {
    const d = await getJSON(url("/api/work-orders", { status: page.status }), { signal });
    root.querySelector("#wo-trigger").innerHTML = d.trigger_installed ? "" : `<div class="notice warn"><strong>Status rule missing.</strong>
      This database does not have Person 5's status trigger, so work orders cannot be created or changed here until migration 006 is applied.</div>`;
    const f = root.querySelector("#wo-filter");
    const total = Object.values(d.counts).reduce((a, b) => a + b, 0);
    f.innerHTML = `<option value="">All statuses (${total})</option>` + d.statuses.map((s) =>
      `<option value="${s}" ${s === page.status ? "selected" : ""}>${esc(LABEL[s])} (${d.counts[s]})</option>`).join("");
    f.onchange = () => { page.status = f.value; loadList(root, signal); };
    box.innerHTML = d.work_orders.length ? dataTable(["#", "Plant", "Machine", "Status", "Title", "Technician", "Requested", "Closed"],
      d.work_orders.map((w) => `<tr><td><a href="#/work-orders/${w.work_order_id}">#${w.work_order_id}</a></td><td>${esc(w.plant)}</td>
        <td><a href="#/machine/${w.machine_id}">${esc(w.machine_name)}</a></td><td>${chip(w.status)}</td><td>${esc(w.title)}</td>
        <td>${esc(w.technician || "—")}</td><td>${esc(w.requested_ts)}</td><td>${esc(w.closed_ts || "—")}</td></tr>`))
      : empty(page.status ? `No work order is ${LABEL[page.status]}.` : "No work orders yet.",
        page.status ? " Choose another status or all statuses." : " Create the first one with the form.");
  } catch (e) { if (!signal.aborted) box.innerHTML = errorBlock(e); }
}

const SOURCE = { reading: "immediate telemetry alert", checkin: "historical predictive alert" };

async function loadForm(root, signal) {
  const box = root.querySelector("#wo-create");
  try {
    const d = await getJSON(url("/api/work-orders/form", { machine_id: page.machine }), { signal });
    const byPlant = {};
    d.machines.forEach((m) => (byPlant[m.plant] ||= []).push(m));
    const m = d.machine;
    box.innerHTML = `<form id="wo-f" class="form-grid" style="grid-template-columns:1fr" novalidate>
      <label class="field">1. Machine<select name="machine_id" required><option value="">Choose a machine…</option>
        ${Object.entries(byPlant).map(([p, ms]) => `<optgroup label="${esc(p)}">${ms.map((x) =>
          `<option value="${x.machine_id}" ${m && x.machine_id === m.machine_id ? "selected" : ""}>${esc(x.machine_name)} (id ${x.machine_id})</option>`).join("")}</optgroup>`).join("")}
      </select><span class="hint">The machine's plant decides which technicians can be assigned (Q7).</span></label>
      ${m ? `
      <div class="hint">${esc(m.machine_type)} · ${esc(m.plant)} · <a href="#/machine/${m.machine_id}">machine page</a></div>
      <label class="field">2. Title (required)<input name="title" maxlength="200" required placeholder="e.g. Inspect spindle vibration"></label>
      <label class="field">Description<textarea name="description" rows="2" maxlength="2000"></textarea></label>
      <label class="field">Raised from<select name="alert_id"><option value="">an operator report</option>
        ${d.alerts.map((a) => `<option value="${a.alert_id}" title="${esc(a.message)}">alert #${a.alert_id} · ${esc(SOURCE[a.origin] || "")} · ${esc(a.rule_code || "")} · ${esc(a.triggered_ts)} · ${esc(a.status)} · ${esc((a.message || "").length > 60 ? a.message.slice(0, 59) + "…" : a.message)}</option>`).join("")}</select>
        ${d.alerts.length ? `<span class="hint">A machine can have one immediate telemetry alert and one historical predictive alert for the same rule:
          two detection methods that may describe one physical problem. One work order is raised from one of them; the other alert
          stays visible and is closed by its own system.</span>` : `<span class="hint">This machine has no alerts, so the work order is raised from an operator report.</span>`}</label>
      <label class="field">Technician<select name="technician_id"><option value="">assign later (requested needs no technician)</option>
        ${d.technicians.map((t) => `<option value="${t.technician_id}">${esc(t.technician)}: ${esc(t.specialty)}, ${esc(t.assignment)}</option>`).join("")}</select>
        <span class="hint">${d.technicians.length ? `Only technicians who cover ${esc(m.plant)} are listed (Q7). The server checks this again before saving.`
          : `No active technician covers ${esc(m.plant)}: the work order can be requested but not planned.`}</span></label>
      <label class="field">Requested at (data time, required)<input name="requested_ts" value="${esc(d.default_requested_ts)}" maxlength="19" required>
        <span class="hint">YYYY-MM-DD HH:MM:SS. The data covers ${esc(d.period[0])} to ${esc(d.period[1])}; MachineX never uses today's date.</span></label>
      <div id="wo-msg"></div>
      <div class="chips-row"><button type="submit" class="btn primary" data-admin="${ADMIN_MSG}" ${d.trigger_installed ? "" : "disabled"}>Create work order</button>
        <span class="hint public-hint">Public demo: you can read work orders; creating one needs an administrator.</span></div>` : ""}
    </form>`;
    const f = box.querySelector("#wo-f");
    f.elements.machine_id.onchange = () => { page.machine = f.elements.machine_id.value || null; loadForm(root, signal); };
    f.onsubmit = async (e) => {
      e.preventDefault();
      if (!isAdmin()) return;
      const v = (n) => f.elements[n].value.trim();
      const body = { machine_id: Number(v("machine_id")), title: v("title"), description: v("description"),
        request_source: v("alert_id") ? "alert" : "operator_report", alert_id: v("alert_id") || null,
        technician_id: v("technician_id") || null, requested_ts: v("requested_ts") };
      const r = await post("/api/work-orders", body);
      if (!r.ok) { box.querySelector("#wo-msg").innerHTML = refusalHTML(r.data); return; }
      toast(r.data.message);
      location.hash = `#/work-orders/${r.data.work_order_id}`;
    };
  } catch (e) { if (!signal.aborted) box.innerHTML = errorBlock(e); }
}

// ---- one work order --------------------------------------------------------
async function renderDetail(root, id, signal, flash = "") {
  root.innerHTML = loadingBlock(300);
  let d;
  try { d = await getJSON(`/api/work-orders/${id}`, { signal }); } catch (e) {
    if (!signal.aborted) root.innerHTML = `<p><a href="#/work-orders">← Work orders</a></p>${errorBlock(e)}`;
    return;
  }
  const w = d.work_order;
  const rowsHTML = [["Title", esc(w.title)], ["Description", esc(w.description || "—")],
    ["Machine", `<a href="#/machine/${w.machine_id}">${esc(w.machine_name)}</a> (id ${w.machine_id}), ${esc(w.machine_type)}`],
    ["Plant", esc(w.plant)], ["Technician", w.technician ? `${esc(w.technician)} (${esc(w.technician_specialty)})` : "—"],
    ["Raised from", w.request_source === "alert" ? `alert #${w.alert_id}` : "operator report"],
    ["Requested", esc(w.requested_ts)], ["Planned", esc(w.planned_ts || "—")], ["Started", esc(w.started_ts || "—")],
    ["Completed", esc(w.completed_ts || "—")], ["Closed", esc(w.closed_ts || "—")], ["Technician note", esc(w.technician_note || "—")]];
  const final = d.trigger_installed && d.allowed.length === 0;
  const mine = isTechnician() && technician()?.technician_id === w.technician_id;
  const techNote = !isTechnician() ? "" : mine
    ? `<div class="notice">This work order is assigned to you. You can move it to planned, in progress, waiting for parts or done;
       closing it is an administrator's sign-off. The database still decides which moves are legal.</div>`
    : `<div class="notice warn">This work order is not assigned to you, so you cannot change it.</div>`;
  root.innerHTML = `
    <p><a href="#/work-orders">← Work orders</a>${isTechnician() ? ` · <a href="#/">← My daily check-in</a>` : ""}</p>
    <div class="page-head"><div><div class="eyebrow">Work order</div><h1>#${w.work_order_id} ${chip(w.status)}</h1></div></div>
    ${flash}
    <div class="grid g2">
      <section class="panel"><div class="panel-head"><h3>Details</h3></div><div class="panel-body">
        <table class="data"><tbody>${rowsHTML.map(([k, v]) => `<tr><th style="width:34%">${k}</th><td>${v}</td></tr>`).join("")}</tbody></table></div></section>
      <section class="panel"><div class="panel-head"><h3>Change status</h3></div><div class="panel-body">
        ${!d.trigger_installed ? `<div class="notice warn">This database does not have Person 5's status trigger; status changes are disabled.</div>` : ""}
        ${final ? `<div class="notice ok">This work order is <strong>${esc(LABEL[w.status])}</strong>, the last status. The database refuses every further change.</div>` : ""}
        ${techNote}
        <form id="wo-s" class="form-grid" style="grid-template-columns:1fr" novalidate>
          <label class="field">New status<select name="status">
            <optgroup label="Allowed by the database">${d.allowed.map((s) => `<option value="${s}">${esc(LABEL[s])}</option>`).join("")}</optgroup>
            <optgroup label="Refused by the database (choose one to see its message)">${d.refused.map((s) => `<option value="${s}">${esc(LABEL[s])}</option>`).join("")}</optgroup>
          </select><span class="hint">From ${esc(LABEL[w.status])} the trigger allows: ${d.allowed.length ? d.allowed.map((s) => esc(LABEL[s])).join(", ") : "nothing"}.</span></label>
          <label class="field">When (data time)<input name="event_ts" value="${esc(d.last_ts)}" maxlength="19">
            <span class="hint">YYYY-MM-DD HH:MM:SS: the planned, started, completed or closed time. Not earlier than the request (${esc(w.requested_ts)}).</span></label>
          <label class="field">Technician<select name="technician_id"><option value="">${w.technician ? `keep ${esc(w.technician)}` : "choose…"}</option>
            ${mine ? "" : d.technicians.map((t) => `<option value="${t.technician_id}">${esc(t.technician)}: ${esc(t.specialty)}, ${esc(t.assignment)}</option>`).join("")}</select>
            <span class="hint">Used when moving to planned. Only technicians covering ${esc(w.plant)} (Q7).</span></label>
          <label class="field">Technician note<textarea name="technician_note" rows="2" maxlength="2000"></textarea>
            <span class="hint">Needed for done (a CHECK constraint refuses done without a note).</span></label>
          <div id="wo-msg"></div>
          <div class="chips-row"><button type="submit" class="btn primary" data-admin="${ADMIN_MSG}" ${mine ? "data-tech-ok" : ""} ${d.trigger_installed ? "" : "disabled"}>Change status</button>
            <span class="hint public-hint">Public demo: changing a status needs an administrator.</span></div>
        </form></div></section>
    </div>`;
  const f = root.querySelector("#wo-s");
  f.onsubmit = async (e) => {
    e.preventDefault();
    if (!isAdmin() && !mine) return;
    const v = (n) => f.elements[n].value.trim();
    const r = await post(`/api/work-orders/${id}/status`, { status: v("status"), event_ts: v("event_ts"),
      technician_id: v("technician_id") || null, technician_note: v("technician_note") });
    if (!r.ok) {
      f.querySelector("#wo-msg").innerHTML = refusalHTML(r.data) +
        `<p class="hint">The work order is unchanged: it is still ${esc(LABEL[w.status])}.</p>`;
      return;
    }
    renderDetail(root, id, signal, `<div class="notice ok">${esc(r.data.message)}</div>`);
  };
}
