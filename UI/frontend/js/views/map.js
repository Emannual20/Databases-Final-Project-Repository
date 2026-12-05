// Start screen: the technicians' daily check-in list (left) and a map of
// Germany with the five RICE & SHINE sites (right).
import { getJSON } from "../api.js";
import { esc, loading, errorBox } from "../ui.js";
import { getDay, setDay, shiftDay, prettyDay, FIRST_DAY, LAST_DAY } from "../state.js";
import { loadReport, previewReport, recordReport, recordBarHTML, taskCardHTML, bindCheckboxes } from "../tasks.js";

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

export async function renderMap(root) {
  root.innerHTML = loading;
  let plants;
  try {
    plants = await getJSON("/api/plants");
  } catch (e) {
    root.innerHTML = errorBox(e);
    return;
  }

  root.innerHTML = `
    <div class="map-page">
      <aside class="daily" id="daily"></aside>
      <div class="map-wrap">
        <p class="hint map-hint">Click a site to open its factory floor.</p>
        <svg class="map" id="map" viewBox="-210 -10 690 660" role="img"
             aria-label="Map of Germany with the five plants"></svg>
      </div>
    </div>`;

  const daily = root.querySelector("#daily");
  const svg = root.querySelector("#map");
  drawMap(svg, plants, {});

  async function refresh() {
    const day = getDay();
    daily.querySelector(".daily-tasks")?.classList.add("busy");
    try {
      const [report, preview] = await Promise.all([loadReport(day), previewReport(day).catch(() => null)]);
      if (!document.body.contains(daily) || getDay() !== day) return;   // user moved on
      renderDaily(daily, report, refresh, plants);
      daily.querySelector(".daily-head").insertAdjacentHTML("beforeend", recordBarHTML(preview));
      const rec = daily.querySelector("#record-tasks");
      if (rec) rec.onclick = async () => {
        rec.disabled = true;
        try { await recordReport(day); } catch (e) { alert(`Could not record: ${e.message}`); }
        refresh();
      };
      drawMap(svg, plants, pendingByPlant(report));
    } catch (e) {
      daily.innerHTML = errorBox(e);
    }
  }
  refresh();
}

function pendingByPlant(report) {
  const out = {};
  for (const t of report.tasks) {
    if (t.state !== "pending") continue;
    const o = (out[t.plant.plant_id] ??= { count: 0, maintenance: false });
    o.count += 1;
    o.maintenance ||= t.kind === "maintenance";
  }
  return out;
}

// ---- Left column: the daily check-in list ----------------------------
function renderDaily(el, report, refresh, plants) {
  const day = report.date;
  const c = report.counts;
  const bySite = {};
  for (const t of report.tasks) (bySite[t.plant.city] ??= []).push(t);
  const order = plants.map((p) => p.city).filter((city) => bySite[city]);

  el.innerHTML = `
    <div class="daily-head">
      <h2>Daily check-in</h2>
      <div class="day-picker">
        <button class="btn" id="prev" ${day <= FIRST_DAY ? "disabled" : ""} aria-label="Previous day">◀</button>
        <input type="date" id="day" value="${day}" min="${FIRST_DAY}" max="${LAST_DAY}">
        <button class="btn" id="next" ${day >= LAST_DAY ? "disabled" : ""} aria-label="Next day">▶</button>
      </div>
      <p class="hint">${esc(prettyDay(day))} · 06:00 report</p>
      <p class="daily-counts">
        <span class="badge maintenance">${c.maintenance} maintenance</span>
        <span class="badge inspection">${c.inspection} inspection</span>
        <span class="badge done">${c.inspected} inspected</span>
      </p>
    </div>
    <div class="daily-tasks">
      ${order.length ? order.map((city) => `
        <h3 class="site-head">${esc(city)}
          <span class="hint">${bySite[city].filter((t) => t.state === "pending").length} open</span></h3>
        <ul class="tasks">${bySite[city].map((t) => taskCardHTML(t)).join("")}</ul>`).join("")
        : `<p class="all-clear">✅ No machine needs a visit this morning.</p>`}
    </div>`;

  const go = (d) => { if (d >= FIRST_DAY && d <= LAST_DAY) { setDay(d); refresh(); } };
  el.querySelector("#prev").onclick = () => go(shiftDay(day, -1));
  el.querySelector("#next").onclick = () => go(shiftDay(day, 1));
  el.querySelector("#day").onchange = (e) => go(e.target.value);
  bindCheckboxes(el, day, refresh);
}

// ---- Right column: the map --------------------------------------------
function drawMap(svg, plants, pending) {
  const outline = GERMANY.map(([la, lo]) => project(la, lo).map((n) => n.toFixed(1)).join(",")).join(" ");

  const sites = plants.map((p) => {
    if (p.latitude == null || p.longitude == null) return "";
    const [x, y] = project(p.latitude, p.longitude);
    const c = CARD_POS[p.plant_id] ?? { x: 228, y: 480 + 60 * p.plant_id };
    // Draw the connecting line from whichever side of the card faces the dot.
    const lx = c.x + CARD_W < x ? c.x + CARD_W : c.x;
    const ly = c.y + CARD_H / 2;
    const pend = pending[p.plant_id];
    const badge = pend ? `
        <circle cx="${c.x + CARD_W - 4}" cy="${c.y + 4}" r="13" class="site-badge ${pend.maintenance ? "maintenance" : "inspection"}"/>
        <text x="${c.x + CARD_W - 4}" y="${c.y + 9}" class="site-badge-text">${pend.count}</text>` : "";
    return `
      <g class="site" data-id="${p.plant_id}" tabindex="0" role="link"
         aria-label="Open ${esc(p.city)} factory floor${pend ? `, ${pend.count} open tasks` : ""}">
        <title>${esc(p.city)}: ${esc(p.role)}</title>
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
