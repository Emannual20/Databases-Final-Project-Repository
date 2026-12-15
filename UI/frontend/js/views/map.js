// Home page: a map of Germany with the five RICE & SHINE sites.
//
//   public visitor   the map only, over the whole content area. No daily
//                    check-in, no task data is requested at all.
//   technician       the map and, beside it, their OWN daily check-in: the
//                    work assigned to them (GET /api/technician/check-in,
//                    refused by the server for anyone else).
//   administrator    the map and the check-in: every task of the morning
//                    (with Record tasks, as before) or any technician's
//                    assigned work (workload view).
//
// The site badges show how many machines of the site need maintenance (red)
// or an inspection (yellow) on the selected morning, from the same alert_rule
// evaluation as the factory floor's status strip (GET /api/plants/<id>/status).
import { getJSON, url } from "../api.js";
import { esc, loading, errorBox } from "../ui.js";
import { getDay, setDay, shiftDay, prettyDay, FIRST_DAY, LAST_DAY } from "../state.js";
import { loadReport, previewReport, recordReport, recordBarHTML, taskCardHTML, bindCheckboxes } from "../tasks.js";
import { isAdmin, isTechnician, isStaff, technician } from "../auth.js";
import { setCtx } from "../context.js";

// Site positions come from the API (/api/plants -> table plant_location,
// city-level coordinates keyed by plant_id). Only the label-card placement
// is layout, in SVG units, keyed by plant_id: the Rhine pair (Düsseldorf,
// Cologne) gets cards on the left, the eastern pair (Gütersloh, Bielefeld)
// and Frankfurt on the right, each with a line to the real location.
const CARD_POS = {
  1: { x: -200, y: 262 },   // Düsseldorf
  4: { x: -200, y: 330 },   // Cologne
  3: { x: 228,  y: 168 },   // Bielefeld
  2: { x: 228,  y: 232 },   // Gütersloh
  5: { x: 228,  y: 420 },   // Frankfurt
};
const CARD_W = 160, CARD_H = 50;

// Simplified outline of Germany as [lat, lon] points (schematic, not exact).
const GERMANY = [
  [54.92, 8.30], [54.91, 8.65], [54.80, 9.45], [54.83, 9.95], [54.50, 10.10], [54.43, 10.80],
  [54.48, 11.20], [54.05, 10.90], [54.00, 11.40], [54.20, 12.10], [54.45, 12.50], [54.68, 13.40],
  [54.30, 13.70], [53.95, 14.22], [53.40, 14.40], [52.85, 14.15], [52.35, 14.55], [51.95, 14.72],
  [51.40, 15.00], [51.00, 14.95], [50.85, 14.35], [50.65, 13.45], [50.35, 12.40], [50.20, 12.10],
  [49.75, 12.50], [49.30, 12.95], [48.78, 13.83], [48.55, 13.45], [48.25, 13.00], [47.80, 13.00],
  [47.55, 13.00], [47.65, 12.60], [47.60, 12.20], [47.45, 11.10], [47.40, 10.45], [47.30, 10.25],
  [47.55, 9.70], [47.65, 9.20], [47.70, 8.60], [47.58, 7.60], [48.00, 7.55], [48.58, 7.80],
  [48.97, 8.20], [49.10, 7.50], [49.20, 6.95], [49.47, 6.37], [49.80, 6.50], [50.15, 6.12],
  [50.77, 6.05], [51.05, 5.88], [51.37, 6.17], [51.85, 6.05], [52.20, 7.02], [52.45, 7.00],
  [53.25, 7.20], [53.60, 6.95], [53.70, 7.60], [53.55, 8.10], [53.90, 8.70], [54.10, 8.85],
  [54.48, 9.00],
];

// Simple equirectangular projection, longitude shrunk for latitude ~51°.
const project = (lat, lon) => [(lon - 5.8) * 0.63 * 80, (55.1 - lat) * 80];

export async function renderMap(root, { signal } = {}) {
  root.innerHTML = loading;
  let plants;
  try {
    plants = await getJSON("/api/plants", { signal });
  } catch (e) {
    if (!signal?.aborted) root.innerHTML = errorBox(e);
    return;
  }
  const staff = isStaff();
  root.innerHTML = `
    <div class="map-page ${staff ? "with-checkin" : "map-only"}">
      ${staff ? `<aside class="daily" id="daily" aria-label="Daily check-in"></aside>` : ""}
      <div class="map-wrap">
        <p class="hint map-hint">Click a site to open its factory floor.</p>
        <svg class="map" id="map" viewBox="-210 -10 690 660" role="img"
             aria-label="Map of Germany with the five plants"></svg>
        <p class="hint map-legend" id="map-legend"></p>
      </div>
    </div>`;

  const svg = root.querySelector("#map");
  drawMap(svg, plants, {});
  drawStatus(root, svg, plants, getDay(), signal);
  if (!staff) return;                       // public: the check-in is not rendered and not requested

  const daily = root.querySelector("#daily");
  const day = getDay();
  const changeDay = (d) => { if (d >= FIRST_DAY && d <= LAST_DAY) { setCtx({ day: d }); } };
  if (isTechnician()) return technicianCheckin(daily, day, changeDay, plants, signal);
  return adminCheckin(daily, day, changeDay, plants, signal);
}

// ---- Site status (public) ------------------------------------------------------
async function drawStatus(root, svg, plants, day, signal) {
  const counts = {};
  await Promise.all(plants.map(async (p) => {
    try {
      const s = await getJSON(url(`/api/plants/${p.plant_id}/status`, { as_of: day }), { signal });
      const st = Object.values(s.machines).map((m) => m.status);
      counts[p.plant_id] = { maintenance: st.filter((x) => x === "maintenance").length,
                             inspection: st.filter((x) => x === "inspection").length };
    } catch { /* the badge is a bonus: the map works without it */ }
  }));
  if (signal?.aborted || !document.body.contains(svg)) return;
  drawMap(svg, plants, counts);
  const legend = root.querySelector("#map-legend");
  if (legend) legend.innerHTML = `<span class="lg-item"><span class="site-badge-key maintenance"></span> machines needing maintenance</span>
    <span class="lg-item"><span class="site-badge-key inspection"></span> machines needing an inspection only</span>
    <span class="lg-item">${esc(prettyDay(day))}, 06:00 reading (alert_rule thresholds, the same status as the factory floor)</span>`;
}

// ---- Day picker shared by both check-in views ------------------------------------
function dayPickerHTML(day) {
  return `<div class="day-picker">
      <button class="btn" id="prev" ${day <= FIRST_DAY ? "disabled" : ""} aria-label="Previous day">◀</button>
      <input type="date" id="day" value="${day}" min="${FIRST_DAY}" max="${LAST_DAY}" aria-label="Report day">
      <button class="btn" id="next" ${day >= LAST_DAY ? "disabled" : ""} aria-label="Next day">▶</button>
    </div>
    <p class="hint">${esc(prettyDay(day))} · 06:00 report</p>`;
}

function bindDayPicker(el, day, changeDay) {
  el.querySelector("#prev").onclick = () => changeDay(shiftDay(day, -1));
  el.querySelector("#next").onclick = () => changeDay(shiftDay(day, 1));
  el.querySelector("#day").onchange = (e) => changeDay(e.target.value);
}

// ---- Technician: own assigned work only -----------------------------------------------
async function technicianCheckin(el, day, changeDay, plants, signal) {
  const me = technician();
  el.innerHTML = `<div class="daily-head"><h2>Daily check-in</h2>${dayPickerHTML(day)}</div>
    <div class="daily-tasks busy" aria-busy="true">${loading}</div>`;
  bindDayPicker(el, day, changeDay);
  let d;
  try {
    d = await getJSON(url("/api/technician/check-in", { date: day }), { signal });
  } catch (e) {
    if (!signal?.aborted) el.querySelector(".daily-tasks").outerHTML = `<div class="daily-tasks">${errorBox(e)}</div>`;
    return;
  }
  if (signal?.aborted || !document.body.contains(el)) return;
  el.querySelector(".daily-head").insertAdjacentHTML("beforeend", `
    <p class="tech-who">👷 <strong>${esc(d.technician.full_name)}</strong> · ${esc(d.technician.specialty)} ·
      <span class="hint">covers ${d.technician.plants.map((p) => esc(p.city) + (p.is_home_plant ? " (home)" : "")).join(", ") || "no plant"}</span></p>
    ${countsHTML(d)}
    <p class="hint small">Only work assigned to you: work orders and planning-calendar entries. A technician suggested by the
      predictive check-in is a recommendation, not an assignment, and is not listed.</p>`);
  el.querySelector(".daily-tasks").outerHTML = tasksHTML(d.tasks, plants, me ? "No assigned tasks" : "No tasks");
  bindTaskLinks(el);
}

function countsHTML(d) {
  return `<p class="daily-counts">
      <span class="badge">${d.counts.tasks} assigned</span>
      <span class="badge maintenance">${d.counts.maintenance} maintenance</span>
      <span class="badge inspection">${d.counts.inspection} inspection</span></p>`;
}

function tasksHTML(tasks, plants, emptyText) {
  if (!tasks.length) return `<div class="daily-tasks"><p class="all-clear neutral" role="status">${esc(emptyText)}</p></div>`;
  const bySite = {};
  for (const t of tasks) (bySite[t.plant.city] ??= []).push(t);
  const order = plants.map((p) => p.city).filter((c) => bySite[c]);
  return `<div class="daily-tasks">${order.map((city) => `
      <h3 class="site-head">${esc(city)} <span class="hint">${bySite[city].length} task${bySite[city].length === 1 ? "" : "s"}</span></h3>
      <ul class="ttasks">${bySite[city].map(techTaskCardHTML).join("")}</ul>`).join("")}</div>`;
}

const STATUS = { requested: "requested", planned: "planned", in_progress: "in progress", waiting_parts: "waiting for parts",
                 done: "done", closed: "closed" };
const f2 = (v) => (v == null ? "—" : Number(v).toFixed(2));
const OP = { ">=": "≥", ">": ">", "<=": "≤", "<": "<" };

function alertHTML(a) {
  if (!a) return "";
  const r = a.rule;
  const cond = `${esc(r.rule_code)} ${OP[r.operator] || esc(r.operator)} ${r.threshold}${r.rule_type === "baseline_deviation" ? " %" : ""}`;
  let reading = "";
  if (a.origin === "reading" && a.reading) {
    reading = `Reading <strong>${f2(a.reading.value)}</strong> (${esc(r.metric_label)}) at ${esc(a.reading.ts)}`;
    if (a.baseline) reading += ` · 7-day baseline ${f2(a.baseline.mean)} · threshold ${f2(a.baseline.boundary)}`;
    else if (r.rule_type === "absolute_threshold") reading += ` · threshold ${f2(r.threshold)}`;
  } else if (a.evidence) {
    const e = a.evidence;
    reading = `24 h average <strong>${f2(e.recent_24h)}</strong> (${esc(r.metric_label)}) · 7-day baseline ${f2(e.baseline_7d)} ·
      threshold ${f2(e.boundary)} (${e.threshold_pct > 0 ? "+" : ""}${e.threshold_pct} %)`;
  } else if (a.observed_value != null) {
    reading = `Observed ${a.observed_kind === "deviation_pct" ? `${a.observed_value > 0 ? "+" : ""}${f2(a.observed_value)} %` : f2(a.observed_value)}`;
  }
  return `<span class="ttask-line"><span class="lbl">Alert</span> #${a.alert_id} · ${esc(a.source_label)} · ${cond} ·
      raised ${esc(a.triggered_ts)} · ${esc(a.status_on_day)} on this morning</span>
    ${reading ? `<span class="ttask-line"><span class="lbl">Sensor</span> ${reading}</span>` : ""}`;
}

function primaryHref(t) {
  return t.task_type === "work_order" ? t.links.work_order : t.links.machine;
}

export function techTaskCardHTML(t) {
  const wo = t.work_order, plan = t.plan;
  const kind = t.category === "maintenance" ? "Maintenance" : "Inspection";
  const what = wo ? `Work order #${wo.work_order_id}` : `${plan.plan_type[0].toUpperCase()}${plan.plan_type.slice(1)} plan #${plan.plan_id}`;
  const when = wo ? `requested ${esc(wo.requested_ts)}${wo.planned_ts ? ` · planned ${esc(wo.planned_ts)}` : ""}`
                  : `${esc(plan.planned_start.slice(0, 16))}–${esc(plan.planned_end.slice(11, 16))}`;
  const statusChip = `<span class="chip wo-${esc(t.status_on_day)}" title="Status on this morning">${esc(STATUS[t.status_on_day] || t.status_on_day)}</span>`;
  const problem = t.alert?.message || t.description || "";
  const label = `${kind}: ${t.machine.machine_name}, ${what}. Open ${wo ? "the work order" : "the machine"}`;
  const links = [
    ["Machine", t.links.machine], ["Sensor analytics", t.links.sensors], ["Thresholds", t.links.thresholds],
    ...(t.alert ? [[`Alert #${t.alert.alert_id}`, t.links.machine]] : []),
    ...(wo ? [[`Work order #${wo.work_order_id}`, t.links.work_order]] : [["Planning calendar", t.links.plan]]),
  ];
  return `
    <li class="ttask ${t.category}" data-task="${esc(t.task_key)}">
      <a class="ttask-main" href="${esc(primaryHref(t))}" data-plant="${t.plant.plant_id}" data-machine="${t.machine.machine_id}"
         aria-label="${esc(label)}">
        <span class="ttask-head"><strong class="task-machine">${esc(t.machine.machine_name)}</strong> <span class="muted">#${t.machine.machine_id}</span>
          <span class="badge ${t.category}">${kind}</span> ${statusChip}</span>
        <span class="ttask-line"><span class="lbl">${esc(what)}</span> ${esc(t.plant.city)} · ${when}</span>
        <span class="ttask-title">${esc(t.title)}</span>
        ${t.changed_later ? `<span class="ttask-line hint">Current status: ${esc(STATUS[t.current_status] || t.current_status)} (changed after this morning)</span>` : ""}
        ${alertHTML(t.alert)}
        ${problem ? `<span class="task-problem">${esc(problem)}</span>` : ""}
        <span class="ttask-line"><span class="lbl">Assigned</span> ${esc(t.technician.name)} (${esc(t.technician.specialty)})
          <span class="hint">· ${esc(t.technician.assigned_by)}</span>
          ${plan && !plan.q7_covered ? `<span class="chip warn" title="The technician does not cover this plant (Q7); the planning calendar allowed it as a fallback">outside Q7 coverage</span>` : ""}</span>
        ${t.required_action.length ? `<span class="ttask-line"><span class="lbl">Action</span> ${t.required_action.map(esc).join(" · ")}</span>` : ""}
        <span class="ttask-open" aria-hidden="true">Open ${wo ? "work order" : "machine"} →</span>
      </a>
      <div class="ttask-actions" role="group" aria-label="Related pages for ${esc(t.machine.machine_name)}">
        ${links.map(([l, h]) => `<a class="btn small" href="${esc(h)}" data-plant="${t.plant.plant_id}" data-machine="${t.machine.machine_id}">${esc(l)}</a>`).join("")}
      </div>
    </li>`;
}

// Following a task keeps the shared selection: its factory and machine become the selection (the report
// day is already shared), so the page that opens shows the same machine and morning.
function bindTaskLinks(el) {
  el.querySelectorAll("a[data-machine]").forEach((a) => a.addEventListener("click", () => {
    setCtx({ plant: Number(a.dataset.plant), machine: Number(a.dataset.machine) }, { silent: true });
  }));
}

// ---- Administrator: every task, or one technician's assigned work ---------------------------
const ADMIN_VIEW = "machinex.checkin.admin";

async function adminCheckin(el, day, changeDay, plants, signal) {
  const mode = sessionStorage.getItem(ADMIN_VIEW) || "all";
  el.innerHTML = `<div class="daily-head"><h2>Daily check-in</h2>
      <div class="seg checkin-seg" role="group" aria-label="Check-in view">
        <button type="button" data-v="all" class="${mode === "all" ? "on" : ""}" aria-pressed="${mode === "all"}">All tasks</button>
        <button type="button" data-v="workload" class="${mode !== "all" ? "on" : ""}" aria-pressed="${mode !== "all"}">Technician workload</button></div>
      ${dayPickerHTML(day)}</div><div class="admin-body">${loading}</div>`;
  bindDayPicker(el, day, changeDay);
  el.querySelectorAll(".checkin-seg button").forEach((b) => b.onclick = () => {
    sessionStorage.setItem(ADMIN_VIEW, b.dataset.v);
    adminCheckin(el, day, changeDay, plants, signal);
  });
  const box = el.querySelector(".admin-body");
  if (mode === "all") return allTasks(el, box, day, plants, signal, () => adminCheckin(el, day, changeDay, plants, signal));
  return workload(box, day, plants, signal);
}

async function allTasks(el, box, day, plants, signal, refresh) {
  try {
    const [report, preview] = await Promise.all([loadReport(day), previewReport(day).catch(() => null)]);
    if (signal?.aborted || !document.body.contains(box)) return;
    const c = report.counts;
    const bySite = {};
    for (const t of report.tasks) (bySite[t.plant.city] ??= []).push(t);
    const order = plants.map((p) => p.city).filter((city) => bySite[city]);
    box.innerHTML = `
      <p class="daily-counts">
        <span class="badge maintenance">${c.maintenance} maintenance</span>
        <span class="badge inspection">${c.inspection} inspection</span>
        <span class="badge done">${c.inspected} inspected</span>
      </p>${recordBarHTML(preview)}
      <p class="hint small">Every finding of the 06:00 predictive check. "Suggested" technicians are recommendations; assign work
        with a work order or a plan.</p>
      <div class="daily-tasks">
        ${order.length ? order.map((city) => `
          <h3 class="site-head">${esc(city)}
            <span class="hint">${bySite[city].filter((t) => t.state === "pending").length} open</span></h3>
          <ul class="tasks">${bySite[city].map((t) => taskCardHTML(t)).join("")}</ul>`).join("")
          : `<p class="all-clear">✅ No machine needs a visit this morning.</p>`}
      </div>`;
    const rec = box.querySelector("#record-tasks");
    if (rec) rec.onclick = async () => {
      rec.disabled = true;
      try { await recordReport(day); } catch (e) { alert(`Could not record: ${e.message}`); }
      refresh();
    };
    bindCheckboxes(box, day, refresh);
  } catch (e) {
    if (!signal?.aborted) box.innerHTML = errorBox(e);
  }
}

const WL_KEY = "machinex.checkin.technician";
let wlRequest = 0;                  // only the latest choice may fill the task list (clicks can overtake answers)

async function workload(box, day, plants, signal) {
  const mine = ++wlRequest;
  let w;
  try { w = await getJSON(url("/api/technician/workload", { date: day }), { signal }); }
  catch (e) { if (!signal?.aborted) box.innerHTML = errorBox(e); return; }
  if (signal?.aborted || !document.body.contains(box) || mine !== wlRequest) return;
  const chosen = Number(sessionStorage.getItem(WL_KEY)) || (w.technicians.find((t) => t.tasks) || w.technicians[0])?.technician_id;
  box.innerHTML = `
    <table class="data wl-table"><thead><tr><th>Technician</th><th class="num">Tasks</th><th>Covers</th></tr></thead><tbody>
      ${w.technicians.map((t) => `<tr class="clickable ${t.technician_id === chosen ? "sel" : ""}" data-tid="${t.technician_id}" tabindex="0"
          aria-label="Show the assigned work of ${esc(t.full_name)}"><td>${esc(t.full_name)} <span class="hint">${esc(t.specialty)}${t.is_active ? "" : " · inactive"}</span></td>
          <td class="num">${t.tasks}</td><td class="hint">${t.plants.map(esc).join(", ")}</td></tr>`).join("")}
    </tbody></table>
    <div id="wl-tasks">${loading}</div>`;
  const pick = (tid) => { sessionStorage.setItem(WL_KEY, String(tid)); workload(box, day, plants, signal); };
  box.querySelectorAll("tr[data-tid]").forEach((tr) => {
    tr.onclick = () => pick(Number(tr.dataset.tid));
    tr.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(Number(tr.dataset.tid)); } };
  });
  if (!chosen) { box.querySelector("#wl-tasks").innerHTML = ""; return; }
  try {
    const d = await getJSON(url("/api/technician/check-in", { date: day, technician_id: chosen }), { signal });
    if (signal?.aborted || !document.body.contains(box) || mine !== wlRequest) return;
    const host = box.querySelector("#wl-tasks");
    host.innerHTML = `<h3 class="wl-who">${esc(d.technician.full_name)}</h3>${countsHTML(d)}` + tasksHTML(d.tasks, plants, "No assigned tasks");
    bindTaskLinks(host);
  } catch (e) { if (!signal?.aborted && mine === wlRequest) box.querySelector("#wl-tasks").innerHTML = errorBox(e); }
}

// ---- Right column: the map --------------------------------------------
function drawMap(svg, plants, status) {
  const outline = GERMANY.map(([la, lo]) => project(la, lo).map((n) => n.toFixed(1)).join(",")).join(" ");

  const sites = plants.map((p) => {
    if (p.latitude == null || p.longitude == null) return "";
    const [x, y] = project(p.latitude, p.longitude);
    const c = CARD_POS[p.plant_id] ?? { x: 228, y: 480 + 60 * p.plant_id };
    // Draw the connecting line from whichever side of the card faces the dot.
    const lx = c.x + CARD_W < x ? c.x + CARD_W : c.x;
    const ly = c.y + CARD_H / 2;
    const st = status[p.plant_id];
    const n = st ? st.maintenance + st.inspection : 0;
    const text = st ? `${st.maintenance} machine${st.maintenance === 1 ? "" : "s"} needing maintenance, ${st.inspection} needing an inspection` : "";
    const badge = n ? `
        <circle cx="${c.x + CARD_W - 4}" cy="${c.y + 4}" r="13" class="site-badge ${st.maintenance ? "maintenance" : "inspection"}"/>
        <text x="${c.x + CARD_W - 4}" y="${c.y + 9}" class="site-badge-text">${n}</text>` : "";
    return `
      <g class="site" data-id="${p.plant_id}" tabindex="0" role="link"
         aria-label="Open ${esc(p.city)} factory floor, ${p.machine_count} machines${text ? `; ${text}` : ""}">
        <title>${esc(p.city)}: ${esc(p.role)}${text ? `\n${text}` : ""}</title>
        <line x1="${lx}" y1="${ly}" x2="${x}" y2="${y}" class="site-line"/>
        <circle cx="${x}" cy="${y}" r="4.5" class="site-dot"/>
        <rect x="${c.x}" y="${c.y}" width="${CARD_W}" height="${CARD_H}" rx="6" class="site-card"/>
        <text x="${c.x + 12}" y="${c.y + 21}" class="site-name">${p.plant_id} · ${esc(p.city)}</text>
        <text x="${c.x + 12}" y="${c.y + 39}" class="site-sub">${p.machine_count} machines · ${esc(p.state)}</text>
        ${badge}
      </g>`;
  }).join("");

  svg.innerHTML = `<polygon points="${outline}" class="country"/>${sites}`;

  svg.querySelectorAll(".site").forEach((g) => {
    const open = () => { location.hash = `#/site/${g.dataset.id}`; };
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") open(); });
  });
}
