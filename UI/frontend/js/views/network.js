// Module 7 — Supply dependency network (Cytoscape.js).
// Plants are nodes, recorded plant_supply links are directed edges (the
// data behind query Q8). Selecting a plant shows its downstream and
// upstream reach (recursive CTE), the Q8 direct impact, affected product
// series and the machines that make the supplied goods. Exposure is
// structural only: no delay, quantity or cost is invented.
import { getJSON, url } from "../api.js";
import { getCtx, setCtx } from "../context.js";
import { panel, esc, errorBlock, loadingBlock, provs, css, empty, bandChip, fmtN } from "../components.js";

let cy = null;
const page = { layout: "geo" };

export function dispose() { try { cy?.destroy(); } catch { /* gone */ } cy = null; }

export async function render(root, { signal }) {
  const c = getCtx();
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Module 7 · Supply chain</div><h1>Supply dependency network</h1>
      <p>Which plants feed which, what goods move along each link, and what a problem at one plant structurally exposes downstream.
      Node colour is today's maintenance condition from the rule model; click a plant to trace its dependencies.</p></div>
      <div class="panel-tools"><div class="seg"><button data-l="geo" class="${page.layout === "geo" ? "on" : ""}">Geographic</button>
        <button data-l="flow" class="${page.layout === "flow" ? "on" : ""}">Flow (left → right)</button></div></div></div>
    <div class="grid g3">
      <section class="panel span2"><div class="panel-body"><div class="cy" id="cy"></div>
        <div class="legend-row" style="margin-top:8px" id="nw-legend"></div><p class="hint" id="nw-note"></p></div></section>
      ${panel({ id: "nw-sel", title: "Selected plant", body: empty("Click a plant", "or pick a factory in the context bar") })}
      ${panel({ id: "nw-edges", title: "Supply links", sub: "plant_supply (fictional case data)", cls: "spanall", body: loadingBlock(120) })}
    </div>`;
  root.querySelectorAll("[data-l]").forEach((b) => b.onclick = () => { page.layout = b.dataset.l; root.querySelectorAll("[data-l]").forEach((x) => x.classList.toggle("on", x === b)); layout(); });
  let d;
  try { d = await getJSON(url("/api/supply-network", { as_of: c.day }), { signal }); }
  catch (e) { if (!signal.aborted) root.querySelector("#cy").outerHTML = errorBlock(e); return; }
  const col = { high: css("--critical"), warn: css("--warning"), ok: css("--good") };
  const cond = (s) => (s.high_risk || s.maintenance_tasks ? "high" : s.tasks || s.elevated_risk ? "warn" : "ok");
  root.querySelector("#nw-legend").innerHTML = `<span><span class="swatch" style="background:${col.high}"></span>■ maintenance task or high risk today</span>
    <span><span class="swatch" style="background:${col.warn}"></span>▲ inspection task or elevated risk</span><span><span class="swatch" style="background:${col.ok}"></span>● no task</span>
    <span>node size = machines · arrow = supplier → receiver</span>`;
  root.querySelector("#nw-note").innerHTML = `${provs(d.provenance)} ${esc(d.source_note)} Geographic view: city-centre positions to scale (plant_location, city precision); nodes that would overlap (Gütersloh and Bielefeld are about 18 km apart) are moved apart along their true bearing.`;
  root.querySelector("#nw-edges .panel-body").innerHTML = `<table class="data"><thead><tr><th>Supplier</th><th></th><th>Receiver</th><th>Goods</th></tr></thead><tbody>
    ${d.edges.map((e) => `<tr class="clickable" data-p="${e.source}"><td>${esc(e.source_city)}</td><td>→</td><td>${esc(e.target_city)}</td><td>${esc(e.goods)}</td></tr>`).join("")}</tbody></table>`;
  root.querySelectorAll("#nw-edges tr[data-p]").forEach((tr) => tr.onclick = () => select(root, Number(tr.dataset.p), signal));
  if (!window.cytoscape) { root.querySelector("#cy").outerHTML = errorBlock("Cytoscape did not load"); return; }
  // Geographic, to scale: equirectangular projection of the city-level
  // coordinates in plant_location (cos(latitude) corrects east-west distance).
  // Gütersloh and Bielefeld are only ~18 km apart, so nodes that would overlap
  // are pushed apart along their TRUE bearing until node + label fit (a few
  // iterations, deterministic). The note under the graph says so.
  const size = (n) => 34 + n.status.machines * 1.6;
  const cLat = d.nodes.reduce((a, n) => a + n.lat, 0) / d.nodes.length;
  const kx = Math.cos(cLat * Math.PI / 180);
  const span = Math.max(...d.nodes.map((n) => n.lat)) - Math.min(...d.nodes.map((n) => n.lat)) || 1;
  const S = 520 / span;                 // map height in layout units; nodes keep their pixel size
  const pos = new Map(d.nodes.map((n) => [n.plant_id, { x: n.lon * kx * S, y: -n.lat * S }]));

  for (let it = 0; it < 60; it++) {
    let moved = false;
    for (let i = 0; i < d.nodes.length; i++) for (let j = i + 1; j < d.nodes.length; j++) {
      const a = pos.get(d.nodes[i].plant_id), b = pos.get(d.nodes[j].plant_id);
      const need = (size(d.nodes[i]) + size(d.nodes[j])) / 2 + 80;      // + room for the two-line label
      const dx = b.x - a.x, dy = b.y - a.y, dist = Math.hypot(dx, dy) || 1e-6;
      if (dist < need) {
        const push = (need - dist) / 2 + 0.5;
        a.x -= dx / dist * push; a.y -= dy / dist * push; b.x += dx / dist * push; b.y += dy / dist * push;
        moved = true;
      }
    }
    if (!moved) break;
  }
  const geo = (n) => pos.get(n.plant_id);
  cy = window.cytoscape({
    container: root.querySelector("#cy"),
    elements: [
      ...d.nodes.map((n) => ({ data: { id: `p${n.plant_id}`, pid: n.plant_id, label: `${n.city}\n${n.status.machines} machines · ${n.status.tasks} tasks`,
        size: size(n), color: col[cond(n.status)], shape: cond(n.status) === "high" ? "round-rectangle" : cond(n.status) === "warn" ? "round-triangle" : "ellipse",
        gx: geo(n).x, gy: geo(n).y },
        position: geo(n) })),
      ...d.edges.map((e, i) => ({ data: { id: `e${i}`, source: `p${e.source}`, target: `p${e.target}`, goods: e.goods } })),
    ],
    style: [
      { selector: "node", style: { "background-color": "data(color)", width: "data(size)", height: "data(size)", shape: "data(shape)", label: "data(label)",
        "text-wrap": "wrap", "font-size": 11, color: css("--text"), "text-valign": "bottom", "text-margin-y": 6, "border-width": 3, "border-color": css("--surface"),
        "text-background-color": css("--surface"), "text-background-opacity": .85, "text-background-padding": 2 } },
      { selector: "edge", style: { width: 2.5, "line-color": css("--axis"), "target-arrow-color": css("--axis"), "target-arrow-shape": "triangle", "curve-style": "bezier",
        label: "", "font-size": 10, color: css("--text-2"), "text-background-color": css("--surface"), "text-background-opacity": .9, "text-rotation": "autorotate" } },
      { selector: "edge.hover", style: { label: "data(goods)", "line-color": css("--accent"), "target-arrow-color": css("--accent"), width: 3.5 } },
      { selector: "edge.down", style: { "line-color": css("--s2"), "target-arrow-color": css("--s2"), width: 4 } },
      { selector: "node.down", style: { "border-color": css("--s2"), "border-width": 4 } },
      { selector: "edge.up", style: { "line-color": css("--s1"), "target-arrow-color": css("--s1"), width: 4 } },
      { selector: "node.up", style: { "border-color": css("--s1"), "border-width": 4 } },
      { selector: "node.sel", style: { "border-color": css("--text"), "border-width": 5 } },
      { selector: ".faded", style: { opacity: .3 } },
    ],
    layout: { name: "preset", fit: true, padding: 50 }, wheelSensitivity: .3, minZoom: .15, maxZoom: 3,
  });
  cy.on("mouseover", "edge", (e) => e.target.addClass("hover"));
  cy.on("mouseout", "edge", (e) => e.target.removeClass("hover"));
  cy.on("tap", "node", (e) => select(root, e.target.data("pid"), signal));
  cy.on("tap", (e) => { if (e.target === cy) { cy.elements().removeClass("down up sel faded"); } });
  layout();
  if (c.plant) select(root, c.plant, signal);
}

function layout() {
  if (!cy) return;
  if (page.layout === "geo") cy.nodes().forEach((n) => n.position({ x: n.data("gx"), y: n.data("gy") }));
  const opts = page.layout === "geo" ? { name: "preset", fit: true, padding: 50 } : { name: "breadthfirst", directed: true, spacingFactor: 1.3, padding: 40,
    transform: (n, p) => ({ x: p.y * 1.6, y: p.x * .8 }) };
  cy.layout(opts).run();
}

async function select(root, pid, signal) {
  const box = root.querySelector("#nw-sel .panel-body");
  box.innerHTML = loadingBlock(200);
  let d;
  try { d = await getJSON(url("/api/supply-network", { as_of: getCtx().day, plant: pid }), { signal }); }
  catch (e) { if (!signal.aborted) box.innerHTML = errorBlock(e); return; }
  const s = d.selection;
  const n = d.nodes.find((x) => x.plant_id === pid);
  if (cy) {
    cy.elements().removeClass("down up sel faded").addClass("faded");
    const me = cy.$id(`p${pid}`).addClass("sel").removeClass("faded");
    me.successors().addClass("down").removeClass("faded");
    me.predecessors().addClass("up").removeClass("faded");
  }
  box.innerHTML = `<h4>${esc(n.city)} <span class="muted">· plant ${pid}</span></h4><p class="hint" style="margin:4px 0 8px">${esc(n.role)}</p>
    <dl class="kv"><dt>Employees</dt><dd>${fmtN(n.employees)}</dd><dt>Site area</dt><dd>${fmtN(n.site_area_m2)} m²</dd>
      <dt>Machines</dt><dd>${n.machine_types.map((t) => `${t.count} × ${esc(t.name)}${t.produces_supplied_goods ? " (makes supplied goods)" : ""}`).join("<br>")}</dd>
      <dt>Today</dt><dd>${n.status.tasks} tasks (${n.status.maintenance_tasks} maintenance) · ${n.status.high_risk} high-risk · mean score ${n.status.mean_score}</dd>
      <dt>Failures, 30 days</dt><dd>${n.status.failures_30d}</dd>
      <dt>Builds</dt><dd>${n.products.map((p) => esc(`${p.series_code} · ${p.category}`)).join("<br>") || "—"}</dd></dl>
    <h4 style="margin:12px 0 4px"><span class="swatch" style="background:var(--s2)"></span> Downstream (depends on ${esc(n.city)})</h4>
    ${s.downstream.length ? `<ul style="margin:0 0 0 18px;padding:0">${s.downstream.map((x) => `<li>${esc(x.city)} <span class="hint">depth ${x.depth} · ${x.path.split(">").filter(Boolean).map((id) => esc(d.nodes.find((q) => q.plant_id === Number(id))?.city || id)).join(" → ")}</span></li>`).join("")}</ul>` : "<p class='hint'>Nothing downstream.</p>"}
    ${s.downstream_products.length ? `<p style="margin:6px 0">Product series exposed: <strong>${s.downstream_products.map((p) => esc(p.series_code)).join(", ")}</strong></p>` : ""}
    <h4 style="margin:12px 0 4px"><span class="swatch" style="background:var(--s1)"></span> Upstream (${esc(n.city)} depends on)</h4>
    ${s.upstream.length ? `<ul style="margin:0 0 0 18px;padding:0">${s.upstream.map((x) => `<li>${esc(x.city)} <span class="hint">depth ${x.depth}</span></li>`).join("")}</ul>` : "<p class='hint'>No recorded supplier.</p>"}
    ${s.q8_direct_impact.length ? `<h4 style="margin:12px 0 4px">Q8 · direct impact if ${esc(n.city)} stops</h4><table class="data"><tbody>
      ${s.q8_direct_impact.map((q) => `<tr><td>${esc(q.affected_plant)}</td><td>${esc(q.goods)}</td><td class="hint">${esc(q.products_built_there || "")}</td></tr>`).join("")}</tbody></table>` : ""}
    ${s.producing_machines.length ? `<p class="hint" style="margin-top:8px">${s.producing_machines.length} machines make the supplied goods:
      ${s.producing_machines.slice(0, 8).map((m) => `<a href="#/machine/${m.machine_id}">${esc(m.machine_name)}</a>`).join(", ")}${s.producing_machines.length > 8 ? "…" : ""}</p>` : ""}
    <div class="notice">${esc(s.exposure_note)}</div>
    <div class="detail-links"><button class="btn small" id="nw-ctx">Use as factory filter</button><a class="btn small" href="#/site/${pid}">Factory floor</a></div>`;
  box.querySelector("#nw-ctx").onclick = () => setCtx({ plant: pid });
  void bandChip;
}
