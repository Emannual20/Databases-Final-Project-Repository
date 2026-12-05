// Factory floor of one site: every machine is a coloured square, grouped
// into zones by machine type. A badge marks machines with an open task in
// today's check-in. Clicking a square opens its tasks and full details.
import { getJSON } from "../api.js";
import { esc, loading, errorBox, MACHINE_TYPES, shortLabel } from "../ui.js";
import { loadMachineInto } from "../detail.js";
import { getDay, prettyDay } from "../state.js";
import { loadReport, taskCardHTML, bindCheckboxes } from "../tasks.js";

export async function renderFloor(root, plantId, openMachineId = null) {
  root.innerHTML = loading;
  let plant;
  try {
    plant = await getJSON(`/api/plants/${plantId}/machines`);
  } catch (e) {
    root.innerHTML = errorBox(e);
    return;
  }
  const day = getDay();

  // Group machines by type, sorted by their number (MC2 before MC10).
  const zones = {};
  for (const m of plant.machines) (zones[m.model] ??= []).push(m);
  const num = (m) => parseInt(m.machine_name.match(/\d+$/)?.[0] ?? "0", 10);
  Object.values(zones).forEach((list) => list.sort((a, b) => num(a) - num(b)));

  const legend = Object.keys(zones).map((model) => `
    <span class="legend-item"><span class="swatch" style="background:${MACHINE_TYPES[model]?.color}"></span>
    ${esc(MACHINE_TYPES[model]?.label ?? model)} (${zones[model].length})</span>`).join("");

  const floor = Object.entries(zones).map(([model, list]) => `
    <section class="zone" style="--c:${MACHINE_TYPES[model]?.color ?? "#888"}">
      <h3>${esc(list[0].machine_type)} zone</h3>
      <div class="bays">
        ${list.map((m) => `
          <button class="machine" data-id="${m.machine_id}"
                  title="${esc(m.machine_name)} · #${m.machine_id} · ${m.age_years} yrs">
            ${esc(shortLabel(m.machine_name))}
            <span class="mstatus" aria-hidden="true"></span>
          </button>`).join("")}
      </div>
    </section>`).join("");

  root.innerHTML = `
    <div class="floor-page">
      <div class="page-bar">
        <a href="#/" class="btn">← All sites</a>
        <div>
          <h2>Plant ${plant.plant_id} · ${esc(plant.city)}</h2>
          <p class="hint">${esc(plant.role)} · ${plant.machines.length} machines</p>
        </div>
      </div>
      <div class="legend">
        ${legend}
        <span class="legend-item"><span class="dot maintenance"></span> needs maintenance</span>
        <span class="legend-item"><span class="dot inspection"></span> needs inspection</span>
      </div>
      <div class="legend" id="status-legend">
        <span class="legend-item"><strong>Status strip:</strong></span>
        <span class="legend-item"><span class="mstatus-key st-normal"></span> normal (green)</span>
        <span class="legend-item"><span class="mstatus-key st-inspection"></span> inspection (yellow)</span>
        <span class="legend-item"><span class="mstatus-key st-maintenance"></span> maintenance (red)</span>
        <span class="legend-item"><span class="mstatus-key st-no_data"></span> not judged (grey)</span>
        <span class="legend-item hint">square colour = machine type · schematic layout, not a measured floor plan</span>
        <span class="legend-item hint">check-in of ${esc(prettyDay(day))}</span>
      </div>
      <div class="floor">${floor}</div>
    </div>
    <aside class="drawer" id="drawer" aria-hidden="true">
      <button class="btn drawer-close" id="drawer-close" aria-label="Close">✕ Close</button>
      <div id="drawer-tasks"></div>
      <div id="drawer-body"></div>
    </aside>`;

  const drawer = root.querySelector("#drawer");
  let report = { tasks: [] };
  let openId = null;

  // Badges: one per machine with a pending task (red wins over amber).
  function drawBadges() {
    root.querySelectorAll(".machine").forEach((btn) => {
      const mine = report.tasks.filter((t) => t.machine.machine_id === Number(btn.dataset.id) && t.state === "pending");
      btn.querySelector(".mbadge")?.remove();
      if (!mine.length) return;
      const kind = mine.some((t) => t.kind === "maintenance") ? "maintenance" : "inspection";
      btn.insertAdjacentHTML("beforeend",
        `<span class="mbadge ${kind}" title="${mine.length} open task(s)">${kind === "maintenance" ? "!" : "?"}</span>`);
    });
  }

  function drawTasks() {
    const box = root.querySelector("#drawer-tasks");
    const mine = report.tasks.filter((t) => t.machine.machine_id === openId);
    box.innerHTML = mine.length
      ? `<h3>Check-in tasks · ${esc(day)}</h3><ul class="tasks">${mine.map((t) => taskCardHTML(t, { showMachine: false })).join("")}</ul>`
      : "";
    bindCheckboxes(box, day, refreshTasks);
  }

  // Status strip (story: green / yellow / red), from the server's alert_rule evaluation for this morning.
  async function drawStatus() {
    let s;
    try { s = await getJSON(`/api/plants/${plantId}/status?as_of=${encodeURIComponent(day)}`); } catch { return; }
    root.querySelectorAll(".machine").forEach((btn) => {
      const st = s.machines[btn.dataset.id];
      const strip = btn.querySelector(".mstatus");
      if (!st || !strip) return;
      const cls = st.status === "repaired" ? "normal" : st.status === "partial_baseline" ? "no_data" : st.status;
      strip.className = `mstatus st-${cls}`;
      strip.textContent = { normal: "OK", inspection: "Insp.", maintenance: "Maint.", no_data: "n/a" }[cls];
      btn.title = `${btn.title.split(" — ")[0]} — ${st.label}`;
      btn.dataset.status = st.status;
    });
  }

  async function refreshTasks() {
    try {
      report = await loadReport(day);
    } catch {
      return;   // badges are a bonus: the floor still works without them
    }
    drawBadges();
    if (openId != null) drawTasks();
  }

  function open(id) {
    openId = Number(id);
    root.querySelectorAll(".machine").forEach((b) => b.classList.toggle("active", Number(b.dataset.id) === openId));
    drawer.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    drawTasks();
    loadMachineInto(root.querySelector("#drawer-body"), openId);
  }

  const close = () => {
    openId = null;
    drawer.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    root.querySelectorAll(".machine.active").forEach((b) => b.classList.remove("active"));
  };
  root.querySelector("#drawer-close").onclick = close;
  // Escape closes the panel. The listener removes itself once this view is gone.
  const onKey = (e) => {
    if (!document.body.contains(drawer)) return document.removeEventListener("keydown", onKey);
    if (e.key === "Escape") close();
  };
  document.addEventListener("keydown", onKey);

  root.querySelectorAll(".machine").forEach((btn) => { btn.onclick = () => open(btn.dataset.id); });

  if (openMachineId != null && plant.machines.some((m) => m.machine_id === openMachineId)) open(openMachineId);
  await Promise.all([refreshTasks(), drawStatus()]);
}
