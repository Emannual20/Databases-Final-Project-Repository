// Database analytics: the schema as an ER diagram (from the live
// database's own catalogue), table classes and provenance, migrations,
// integrity checks and EXPLAIN QUERY PLAN with measured timings.
import { getJSON, url } from "../api.js";
import { getCtx } from "../context.js";
import { panel, esc, errorBlock, loadingBlock, fmtN, css, empty, kpi, prov } from "../components.js";

let cy = null;
const CLASS_COLOR = () => ({ company: css("--s1"), reference: css("--s6"), lookup: css("--axis"), historical_source: css("--prov-hist"),
  workflow: css("--s2"), data_quality: css("--s4"), derived: css("--prov-derived"), configured: css("--prov-config"), simulated: css("--prov-sim"),
  user_entered: css("--prov-user"), metadata: css("--text-3") });

export function dispose() { try { cy?.destroy(); } catch { /* gone */ } cy = null; }

export async function render(root, { signal }) {
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Data layer</div><h1>Database analytics</h1>
      <nav class="tabs"><a href="#/database" class="on">Schema &amp; integrity</a><a href="#/database/queries">Official query forms</a></nav>
      <p>The SQLite schema read from the live development database: every table, its class and row count, foreign keys,
      triggers and migrations. Integrity checks and query plans run on request.</p></div></div>
    <div id="db-kpis" class="kpis">${loadingBlock(90)}</div>
    <div class="grid g3">
      ${panel({ id: "db-er", title: "Entity-relationship diagram", sub: "nodes = tables (colour = class), edges = foreign keys", cls: "span2",
        tools: `<label class="toggle"><input type="checkbox" id="db-orig"> Original 17 tables only</label>`, body: `<div class="cy" id="db-cy" style="height:600px"></div><div class="legend-row" id="db-legend" style="margin-top:8px"></div>` })}
      ${panel({ id: "db-table", title: "Table", body: empty("Click a table in the diagram") })}
      ${panel({ id: "db-int", title: "Integrity", tools: `<button class="btn small primary" id="db-run-int">Run checks</button>`, body: `<p class="hint">PRAGMA quick_check, foreign_key_check and the scenario validation queries (read-only, about 5 s).</p>` })}
      ${panel({ id: "db-plans", title: "Query plans and measured timings", cls: "span2", tools: `<button class="btn small primary" id="db-run-qp">Run EXPLAIN + timings</button>`,
        body: `<p class="hint">Runs each representative query five times on this computer and reports the median. Nothing is estimated.</p>` })}
      ${panel({ id: "db-list", title: "All tables", cls: "spanall", body: "" })}
    </div>`;
  let d;
  try { d = await getJSON("/api/db/overview", { signal }); } catch (e) { if (!signal.aborted) root.querySelector("#db-kpis").innerHTML = errorBlock(e); return; }
  const orig = d.tables.filter((t) => t.original);
  root.querySelector("#db-kpis").innerHTML = [
    kpi({ label: "Schema version", value: d.user_version, sub: d.migrations.map((m) => esc(m.name)).join(", ") }),
    kpi({ label: "Tables", value: d.tables.length, sub: `${orig.length} original · ${d.tables.length - orig.length} added` }),
    kpi({ label: "Triggers", value: d.triggers.length }),
    kpi({ label: "Database size", value: fmtN(d.size_mb, 1), unit: "MB", sub: "development copy" }),
    kpi({ label: "SQLite", value: esc(d.sqlite_version) }),
    kpi({ label: "Rows (all tables)", value: fmtN(d.tables.reduce((a, t) => a + t.rows, 0)) }),
  ].join("");
  const CC = CLASS_COLOR();
  root.querySelector("#db-legend").innerHTML = [...new Set(d.tables.map((t) => t.class))].map((k) => `<span><span class="swatch" style="background:${CC[k]}"></span>${esc(k.replace(/_/g, " "))}</span>`).join("") +
    `<span>bold border = original table (Rayan's schema)</span>`;
  root.querySelector("#db-list .panel-body").innerHTML = `<div class="scroll"><table class="data"><thead><tr><th>Table</th><th>Class</th><th></th><th class="num">Rows</th><th class="num">Columns</th><th>References</th><th>Indexes</th></tr></thead><tbody>
    ${d.tables.map((t) => `<tr class="clickable" data-t="${esc(t.name)}"><td><code>${esc(t.name)}</code></td><td><span class="swatch" style="background:${CC[t.class]}"></span> ${esc(t.class)}</td><td>${t.original ? "original" : '<span class="hint">v4</span>'}</td>
      <td class="num">${fmtN(t.rows)}</td><td class="num">${t.columns.length}</td><td class="hint">${[...new Set(t.foreign_keys.map((f) => f.table))].map(esc).join(", ") || "—"}</td><td class="hint">${t.indexes.length}</td></tr>`).join("")}</tbody></table></div>
    <h4 style="margin-top:10px">Migrations</h4><table class="data"><tbody>${d.migrations.map((m) => `<tr><td>v${m.version}</td><td>${esc(m.name)}</td><td class="hint"><code>${esc(m.checksum.slice(0, 16))}…</code></td><td>${esc(m.applied_at)}</td></tr>`).join("")}</tbody></table>
    <h4 style="margin-top:10px">Provenance classes</h4><dl class="kv">${d.provenance.map((p) => `<dt>${prov(p.code)}</dt><dd>${esc(p.description)}</dd>`).join("")}</dl>`;
  root.querySelectorAll("#db-list tr[data-t]").forEach((tr) => tr.onclick = () => showTable(root, d, tr.dataset.t));
  const draw = (onlyOrig) => {
    dispose();
    if (!window.cytoscape) { root.querySelector("#db-cy").outerHTML = errorBlock("Cytoscape did not load"); return; }
    const ts = d.tables.filter((t) => !onlyOrig || t.original);
    const names = new Set(ts.map((t) => t.name));
    const edges = [];
    ts.forEach((t) => [...new Set(t.foreign_keys.map((f) => f.table))].forEach((to) => { if (names.has(to) && to !== t.name) edges.push({ data: { id: `${t.name}>${to}`, source: t.name, target: to } }); }));
    cy = window.cytoscape({
      container: root.querySelector("#db-cy"),
      elements: [...ts.map((t) => ({ data: { id: t.name, label: `${t.name}\n${fmtN(t.rows)} rows`, color: CC[t.class], bw: t.original ? 3 : 0 } })), ...edges],
      style: [
        { selector: "node", style: { shape: "round-rectangle", width: "label", height: "label", padding: 8, label: "data(label)", "text-wrap": "wrap", "text-valign": "center",
          "font-size": 10, color: "#fff", "background-color": "data(color)", "border-width": "data(bw)", "border-color": css("--text") } },
        { selector: "edge", style: { width: 1.3, "line-color": css("--axis"), "target-arrow-shape": "triangle", "target-arrow-color": css("--axis"), "curve-style": "bezier", "arrow-scale": .8 } },
        { selector: "node.hl", style: { "border-width": 4, "border-color": css("--accent") } },
        { selector: "edge.hl", style: { "line-color": css("--accent"), "target-arrow-color": css("--accent"), width: 2.5 } },
        { selector: ".faded", style: { opacity: .25 } },
      ],
      layout: { name: "cose", animate: false, nodeRepulsion: () => 9000, idealEdgeLength: () => 90, padding: 20, randomize: false },
      wheelSensitivity: .3,
    });
    cy.on("tap", "node", (e) => showTable(root, d, e.target.id()));
    cy.on("tap", (e) => { if (e.target === cy) cy.elements().removeClass("hl faded"); });
  };
  draw(false);
  root.querySelector("#db-orig").onchange = (e) => draw(e.target.checked);
  root.querySelector("#db-run-int").onclick = () => integrity(root, signal);
  root.querySelector("#db-run-qp").onclick = () => plans(root, signal);
}

function showTable(root, d, name) {
  const t = d.tables.find((x) => x.name === name);
  if (!t) return;
  if (cy) {
    cy.elements().removeClass("hl faded").addClass("faded");
    const n = cy.$id(name);
    n.closedNeighborhood().removeClass("faded").addClass("hl");
  }
  const refBy = d.tables.filter((x) => x.foreign_keys.some((f) => f.table === name)).map((x) => x.name);
  root.querySelector("#db-table .panel-body").innerHTML = `<h4><code>${esc(t.name)}</code></h4>
    <p class="hint" style="margin:4px 0 8px">${esc(t.class)} · ${t.original ? "original table" : "added in migration v4"} · ${fmtN(t.rows)} rows</p>
    <table class="data"><thead><tr><th>Column</th><th>Type</th><th></th></tr></thead><tbody>
      ${t.columns.map((c) => { const fk = t.foreign_keys.find((f) => f.from === c.name); return `<tr><td><code>${esc(c.name)}</code></td><td class="hint">${esc(c.type)}</td>
        <td>${c.pk ? '<span class="chip info">PK</span>' : ""}${c.notnull ? ' <span class="hint">not null</span>' : ""}${fk ? ` → <code>${esc(fk.table)}.${esc(fk.to)}</code>` : ""}</td></tr>`; }).join("")}</tbody></table>
    <p class="hint" style="margin-top:8px">Indexes: ${t.indexes.map(esc).join(", ") || "none"}<br>Referenced by: ${refBy.map(esc).join(", ") || "none"}
    <br>Triggers: ${d.triggers.filter((x) => x.tbl_name === name).map((x) => esc(x.name)).join(", ") || "none"}</p>`;
}

async function integrity(root, signal) {
  const box = root.querySelector("#db-int .panel-body");
  box.innerHTML = `<span class="spinner"></span>Checking…`;
  try {
    const d = await getJSON("/api/db/integrity", { signal });
    box.innerHTML = `<dl class="kv"><dt>quick_check</dt><dd>${d.quick_check === "ok" ? '<span class="chip low">ok</span>' : esc(d.quick_check)}</dd>
      <dt>Foreign-key violations</dt><dd>${d.foreign_key_violations}</dd><dt>Measured time</dt><dd>${fmtN(d.elapsed_ms)} ms</dd></dl>
      <h4 style="margin:10px 0 4px">Simulated scenarios</h4>${d.scenarios.map((s) => `<div>${s.ok ? "✓" : "✗"} <code>${esc(s.code)}</code> ${s.ok ? '<span class="chip low">valid</span>' : `<span class="chip high">${Object.keys(s.problems).map(esc).join(", ")}</span>`}</div>`).join("")}`;
  } catch (e) { if (!signal.aborted) box.innerHTML = errorBlock(e); }
}

async function plans(root, signal) {
  const box = root.querySelector("#db-plans .panel-body");
  box.innerHTML = `<span class="spinner"></span>Measuring…`;
  try {
    const d = await getJSON(url("/api/db/query-plans", { as_of: getCtx().day }), { signal });
    box.innerHTML = `<p class="hint">${esc(d.note || "")} · ${d.runs_per_query} runs per query · measured ${esc(d.measured || "")}</p>
      ${d.queries.map((q) => `<details style="margin:6px 0"><summary><strong>${esc(q.title)}</strong> — median <strong>${fmtN(q.median_ms, 2)} ms</strong>
        <span class="hint">(min ${fmtN(q.min_ms, 2)} ms, ${fmtN(q.rows)} rows)</span></summary>
        <pre style="white-space:pre-wrap;font-size:11.5px;background:var(--surface-2);padding:8px;border-radius:6px;margin:6px 0">${esc(q.sql)}</pre>
        <div class="hint">EXPLAIN QUERY PLAN:</div><ul style="margin:2px 0 0 18px;padding:0;font-size:12px">${q.plan.map((p) => `<li><code>${esc(p)}</code>${/SCAN (?!.*USING)/.test(p) && !/CONSTANT|SUBQUERY|CTE|COVERING/.test(p) ? ' <span class="chip moderate">full scan</span>' : ""}</li>`).join("")}</ul></details>`).join("")}`;
  } catch (e) { if (!signal.aborted) box.innerHTML = errorBlock(e); }
}
