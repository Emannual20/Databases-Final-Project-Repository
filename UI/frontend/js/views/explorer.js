// Module 4 — Advanced machine explorer: searchable, sortable, filterable
// table (Tabulator) or card grid, factory / type / priority / risk filters,
// multi-select and side-by-side comparison of 2–4 machines over the same
// window. Every value is up to as_of.
import { getJSON, url } from "../api.js";
import { getCtx, setCtx, baseParams, isSim } from "../context.js";
import { MACHINE_TYPES } from "../ui.js";
import { panel, esc, fmtN, errorBlock, loadingBlock, provs, bandChip, empty, downloadCSV, toast, METRIC_LABEL, fmtSigned, chart, series } from "../components.js";

const page = { view: "table", q: "", priority: "", band: "", selected: new Set() };
let table = null;

export function dispose() { try { table?.destroy(); } catch { /* gone */ } table = null; }

export async function render(root, { signal }) {
  const c = getCtx();
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Module 4 · Fleet</div><h1>Machine explorer</h1>
      <p>All machines with their condition on ${esc(c.day)}. Search, filter and sort; tick 2–4 machines to compare them over the same window.
      Factory and type filters come from the context bar.</p></div>
      <div class="panel-tools"><div class="seg"><button data-v="table" class="${page.view === "table" ? "on" : ""}">Table</button><button data-v="grid" class="${page.view === "grid" ? "on" : ""}">Cards</button></div></div></div>
    <div class="panel" style="margin-bottom:14px"><div class="panel-body" style="display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end">
      <label class="field">Search<input id="x-q" value="${esc(page.q === "" ? "" : page.q)}" placeholder="name, city, type, #id" style="width:220px"></label>
      <label class="field">Priority today<select id="x-pri"><option value="">Any</option><option value="maintenance">Maintenance</option><option value="inspection">Inspection</option><option value="none">None</option></select></label>
      <label class="field">Risk band<select id="x-band"><option value="">Any</option><option value="high">High</option><option value="elevated">Elevated</option><option value="moderate">Moderate</option><option value="low">Low</option></select></label>
      <span class="ctx-spacer"></span><span id="x-count" class="hint"></span>
      <button class="btn" id="x-cmp" disabled>Compare selected</button><button class="btn" id="x-clear">Clear selection</button><button class="btn" id="x-csv">⬇ CSV</button></div></div>
    <div id="x-main">${loadingBlock(400)}</div>
    <div id="x-compare" style="margin-top:14px"></div>`;
  root.querySelector("#x-pri").value = page.priority;
  root.querySelector("#x-band").value = page.band;
  let d;
  try { d = await getJSON(url("/api/machines", { as_of: c.day, scenario: isSim(c) ? c.scenario : null, sort: "risk" }), { signal }); }
  catch (e) { if (!signal.aborted) root.querySelector("#x-main").innerHTML = errorBlock(e); return; }
  const all = d.machines;
  const filtered = () => all.filter((m) => (!c.plant || m.plant_id === c.plant) && (!c.model || m.model === c.model)
    && (!page.priority || (page.priority === "none" ? !m.priority : m.priority === page.priority)) && (!page.band || m.risk_band === page.band)
    && (!page.q || `${m.machine_name} ${m.city} ${m.machine_type} #${m.machine_id}`.toLowerCase().includes(page.q.toLowerCase())));
  const refresh = () => {
    const rows = filtered();
    root.querySelector("#x-count").textContent = `${rows.length} of ${all.length} machines · ${page.selected.size} selected`;
    root.querySelector("#x-cmp").disabled = page.selected.size < 2 || page.selected.size > 4;
    if (page.view === "table") drawTable(root, rows, refresh); else drawGrid(root, rows, refresh);
  };
  root.querySelector("#x-q").oninput = (e) => { page.q = e.target.value; refresh(); };
  root.querySelector("#x-pri").onchange = (e) => { page.priority = e.target.value; refresh(); };
  root.querySelector("#x-band").onchange = (e) => { page.band = e.target.value; refresh(); };
  root.querySelectorAll("[data-v]").forEach((b) => b.onclick = () => { page.view = b.dataset.v; dispose(); root.querySelectorAll("[data-v]").forEach((x) => x.classList.toggle("on", x === b)); refresh(); });
  root.querySelector("#x-clear").onclick = () => { page.selected.clear(); dispose(); refresh(); };
  root.querySelector("#x-csv").onclick = () => downloadCSV(`machines-${c.day}.csv`, filtered().map((m) => ({ ...m, failed_components: m.failed_components.join(" "), breaches: m.breaches.join(" ") })));
  root.querySelector("#x-cmp").onclick = () => compare(root, [...page.selected], signal);
  refresh();
  if (page.selected.size >= 2 && page.selected.size <= 4) compare(root, [...page.selected], signal);
}

function drawTable(root, rows, refresh) {
  const host = root.querySelector("#x-main");
  if (!window.Tabulator) { host.innerHTML = errorBlock("Tabulator did not load"); return; }
  if (table) { table.replaceData(rows); return; }
  host.innerHTML = `<div id="x-tab"></div>`;
  const band = (cell) => bandChip(cell.getValue());
  table = new window.Tabulator(host.querySelector("#x-tab"), {
    data: rows, index: "machine_id", layout: "fitColumns", height: "560px", placeholder: "No machine matches the filters",
    selectableRows: true, selectableRowsCheck: () => true, movableColumns: true,
    initialSort: [{ column: "risk_score", dir: "desc" }],
    columns: [
      { formatter: "rowSelection", titleFormatter: "rowSelection", hozAlign: "center", headerSort: false, width: 40 },
      { title: "#", field: "machine_id", width: 56, sorter: "number" },
      { title: "Machine", field: "machine_name", minWidth: 150, formatter: (cell) => `<span class="swatch" style="background:${MACHINE_TYPES[cell.getRow().getData().model]?.color}"></span> ${esc(cell.getValue())}` },
      { title: "Factory", field: "city", width: 105 },
      { title: "Type", field: "machine_type", minWidth: 130 },
      { title: "Age", field: "age_years", width: 64, sorter: "number", hozAlign: "right" },
      { title: "Risk", field: "risk_score", width: 74, sorter: "number", hozAlign: "right", formatter: (c2) => (c2.getValue() == null ? "—" : c2.getValue().toFixed(1)) },
      { title: "Band", field: "risk_band", width: 110, formatter: band },
      { title: "Today", field: "priority", width: 110, formatter: (c2) => (c2.getValue() ? `<span class="chip ${c2.getValue()}">${c2.getValue()}</span>` : "—") },
      { title: "Breaches", field: "breaches", width: 120, formatter: (c2) => c2.getValue().map((b) => METRIC_LABEL[b]).join(", ") || "—", sorter: (a, b) => a.length - b.length },
      { title: "Errors 30 d", field: "errors_30d", width: 90, sorter: "number", hozAlign: "right" },
      { title: "Failures", field: "failures", width: 80, sorter: "number", hozAlign: "right" },
      { title: "Last failure", field: "last_failure", width: 110, formatter: (c2) => (c2.getValue() || "—").slice(0, 10) },
      { title: "Open alerts", field: "recorded_open_alerts", width: 90, sorter: "number", hozAlign: "right" },
      { title: "Sim. state", field: "sim_state", width: 100, visible: rows.some((r) => r.sim_state) },
    ],
  });
  table.on("tableBuilt", () => { table.selectRow([...page.selected].filter((id) => rows.some((r) => r.machine_id === id))); });
  table.on("rowSelectionChanged", (data) => {
    page.selected = new Set(data.map((r) => r.machine_id));
    root.querySelector("#x-count").textContent = root.querySelector("#x-count").textContent.replace(/· \d+ selected/, `· ${page.selected.size} selected`);
    root.querySelector("#x-cmp").disabled = page.selected.size < 2 || page.selected.size > 4;
  });
  table.on("rowDblClick", (e, row) => { location.hash = `#/machine/${row.getData().machine_id}`; });
  host.insertAdjacentHTML("beforeend", `<p class="hint" style="margin-top:6px">Tick rows to select · double-click a row to open the machine · drag column headers to reorder.</p>`);
  void refresh;
}

function drawGrid(root, rows, refresh) {
  const host = root.querySelector("#x-main");
  if (!rows.length) { host.innerHTML = empty("No machine matches the filters"); return; }
  host.innerHTML = `<div class="mcards">${rows.map((m) => `<div class="mcard ${page.selected.has(m.machine_id) ? "selected" : ""}" style="--c:${MACHINE_TYPES[m.model]?.color}" data-id="${m.machine_id}" tabindex="0">
    <h4><span>${esc(m.machine_name)}</span>${bandChip(m.risk_band)}</h4>
    <div class="meta">#${m.machine_id} · ${esc(m.city)} · ${esc(m.machine_type)}</div>
    <div class="row"><span>Risk score</span><strong class="tabnum">${m.risk_score == null ? "—" : m.risk_score.toFixed(1)}</strong></div>
    <div class="row"><span>Today</span><span>${m.priority ? `<span class="chip ${m.priority}">${m.priority}</span>` : "—"}</span></div>
    <div class="row"><span>Errors 30 d · failures</span><span class="tabnum">${m.errors_30d} · ${m.failures}</span></div>
    ${m.sim_state ? `<div class="row"><span>Sim. state</span><span>${esc(m.sim_state)}</span></div>` : ""}
    <div class="row" style="margin-top:6px"><label class="toggle"><input type="checkbox" data-sel="${m.machine_id}" ${page.selected.has(m.machine_id) ? "checked" : ""}> compare</label>
      <a href="#/machine/${m.machine_id}" class="linkish">open →</a></div></div>`).join("")}</div>`;
  host.querySelectorAll("[data-sel]").forEach((cb) => cb.onchange = (e) => {
    e.stopPropagation();
    const id = Number(cb.dataset.sel);
    cb.checked ? page.selected.add(id) : page.selected.delete(id);
    if (page.selected.size > 4) { toast("Compare at most 4 machines", true); page.selected.delete(id); cb.checked = false; }
    refresh();
  });
  host.querySelectorAll(".mcard").forEach((card) => card.onclick = (e) => { if (!e.target.closest("input,a,label")) location.hash = `#/machine/${card.dataset.id}`; });
}

async function compare(root, ids, signal) {
  const box = root.querySelector("#x-compare");
  box.innerHTML = loadingBlock(240);
  const c = getCtx();
  let d;
  try { d = await getJSON(url("/api/machines/compare", { ...baseParams(c, { withScenario: false }), ids: ids.join(",") }), { signal }); }
  catch (e) { if (!signal.aborted) box.innerHTML = errorBlock(e); return; }
  const ms = d.machines;
  const row = (label, f, hi = null) => {
    const vals = ms.map(f);
    const nums = vals.map((v) => (typeof v === "number" ? v : null));
    const best = hi == null ? null : (hi ? Math.max(...nums.filter((x) => x != null)) : Math.min(...nums.filter((x) => x != null)));
    return `<tr><td>${label}</td>${vals.map((v) => `<td class="num" ${best != null && v === best && ms.length > 1 ? 'style="font-weight:700"' : ""}>${typeof v === "number" ? fmtN(v, Number.isInteger(v) ? 0 : 2) : v}</td>`).join("")}</tr>`;
  };
  box.innerHTML = panel({ title: `Comparison · ${ms.length} machines`, sub: `${esc(d.from)} → ${esc(d.to)} · ${esc(d.note)}`, provenance: d.provenance,
    tools: `<button class="btn small" id="x-cmp-close">✕ Close</button>`,
    body: `<div class="grid g2"><div class="scroll"><table class="data"><thead><tr><th></th>${ms.map((m) => `<th class="num"><a href="#/machine/${m.machine.machine_id}">${esc(m.machine.machine_name)}</a><br><span class="hint">${esc(m.machine.city)}</span></th>`).join("")}</tr></thead><tbody>
      ${row("Type", (m) => esc(m.machine.machine_type))}${row("Age (years)", (m) => m.machine.age_years)}
      ${row("Risk score (today)", (m) => m.risk?.score ?? "—", false)}${row("Band", (m) => bandChip(m.risk?.band))}
      ${row("Rules breached", (m) => (m.risk?.breaches || []).map((b) => METRIC_LABEL[b]).join(", ") || "—")}
      ${["volt", "rotate", "pressure", "vibration"].map((s) => row(`${METRIC_LABEL[s]} · 24 h vs baseline`, (m) => fmtSigned(m.risk?.changes?.[s]))).join("")}
      ${["volt", "rotate", "pressure", "vibration"].map((s) => row(`${METRIC_LABEL[s]} · window average`, (m) => m.telemetry[`${s}_avg`])).join("")}
      ${row("Readings in window", (m) => m.telemetry.readings)}${row("Errors", (m) => m.events.errors, false)}
      ${row("Failures", (m) => m.events.failures, false)}${row("Replacements", (m) => m.events.maintenance)}
    </tbody></table></div><div class="chart tall" id="x-radar"></div></div>` });
  box.querySelector("#x-cmp-close").onclick = () => { box.innerHTML = ""; };
  const S = series();
  const ind = ["volt", "rotate", "pressure", "vibration"].map((s) => ({ name: `${METRIC_LABEL[s]} change`, min: -40, max: 40 }));
  chart(box.querySelector("#x-radar"), {
    legend: { data: ms.map((m) => m.machine.machine_name), bottom: 0, top: "auto" }, tooltip: { trigger: "item" },
    radar: { indicator: ind, radius: "62%", splitArea: { show: false }, axisName: { color: "inherit" } },
    series: [{ type: "radar", data: ms.map((m, i) => ({ name: m.machine.machine_name, value: ["volt", "rotate", "pressure", "vibration"].map((s) => Math.max(-40, Math.min(40, m.risk?.changes?.[s] ?? 0))),
      lineStyle: { color: S[i], width: 2 }, itemStyle: { color: S[i] }, areaStyle: { color: S[i], opacity: .08 } })) }],
    title: { text: "24 h change vs 7-day baseline (%, clipped at ±40 for display)", textStyle: { fontSize: 11, fontWeight: 400 }, left: 0, top: 0 },
  });
  box.scrollIntoView({ behavior: "smooth", block: "start" });
}
