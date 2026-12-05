// Database analytics · Official queries (Person 7, T-09 / T-27).
//
//   #/database/queries                          list of the group's queries
//   #/database/queries/<name>?as_of=...&plant=   one query form, run with these values
//
// The queries come from MachineX-schema/queries.sql (Person 4) through the
// server, which also applies the same input checks and messages as the
// Datasette interface (interface/validation.py). The query runs on the
// server with bound parameters on a read-only connection; this page never
// sends SQL. The inputs are plain text (with suggestions) on purpose: a bad
// date, an unknown machine or an unknown plant is explained, not prevented.
import { getJSON, url } from "../api.js";
import { esc, errorBlock, loadingBlock, panel } from "../components.js";

let catalog = null;

const LABEL = { as_of: "as_of (data time)", plant: "plant", machine_id: "machine_id" };

function parseHashQuery(raw) {
  const out = {};
  (raw || "").split("&").filter(Boolean).forEach((kv) => {
    const [k, v = ""] = kv.split("=");
    out[decodeURIComponent(k)] = decodeURIComponent(v.replace(/\+/g, " "));
  });
  return out;
}

function head(active) {
  return `<div class="page-head"><div><div class="eyebrow">Data layer · official group queries (queries.sql, Person 4)</div>
    <h1>Database analytics</h1>
    <nav class="tabs"><a href="#/database">Schema &amp; integrity</a><a href="#/database/queries" class="${active ? "on" : ""}">Official query forms</a></nav>
    <p>Every query of the group's <code>queries.sql</code> as a form. Fill in the fields and press <strong>Run query</strong>: no SQL
    needed. The same queries, checks and messages as the Datasette interface (<code>uv run python serve.py --open</code>); here they run
    on this application's database, read-only.</p></div></div>`;
}

export async function render(root, { params, signal }) {
  const [name, rawQuery] = params;
  root.innerHTML = head(true) + loadingBlock(240);
  try { catalog ||= await getJSON("/api/official-queries", { signal }); } catch (e) {
    if (!signal.aborted) root.innerHTML = head(true) + errorBlock(e);
    return;
  }
  if (!name) return renderList(root);
  const q = catalog.queries.find((x) => x.name === name);
  if (!q) { root.innerHTML = head(true) + `<div class="notice err">There is no official query called <code>${esc(name)}</code>.</div>`; return; }
  return renderQuery(root, q, rawQuery, signal);
}

function renderList(root) {
  root.innerHTML = head(true) + `<section class="panel"><div class="panel-body"><table class="data"><thead><tr><th>Query</th><th>Question it answers</th><th>Parameters</th></tr></thead><tbody>
    ${catalog.queries.map((q) => `<tr><td><a href="#/database/queries/${esc(q.name)}"><strong>${esc(q.number)}</strong></a><div class="hint"><code>${esc(q.name)}</code></div></td>
      <td><a href="#/database/queries/${esc(q.name)}">${esc(q.title)}</a><div class="hint">${esc(q.description)}</div></td>
      <td>${q.params.length ? q.params.map((p) => `<code>${esc(p.name)}</code>${p.required ? "" : " (optional)"}`).join(", ") : "none"}</td></tr>`).join("")}
    </tbody></table><p class="hint">Source: <code>${esc(catalog.source)}</code> · data period ${esc(catalog.period[0])} to ${esc(catalog.period[1])}.</p></div></section>`;
}

function field(p, value) {
  const id = `oq-${p.name}`;
  const list = p.name === "plant" ? `<datalist id="oq-plants">${catalog.plants.map((n) => `<option value="${esc(n)}">`).join("")}</datalist>`
    : p.name === "machine_id" ? `<datalist id="oq-machines">${catalog.machines.map((m) => `<option value="${m.machine_id}">${esc(m.machine_name)} · ${esc(m.plant)}</option>`).join("")}</datalist>` : "";
  const listAttr = p.name === "plant" ? 'list="oq-plants"' : p.name === "machine_id" ? 'list="oq-machines"' : "";
  const placeholder = p.name === "as_of" ? "2015-03-31 06:00:00" : p.name === "plant" ? (p.required ? "e.g. Gütersloh" : "empty = all plants") : p.name === "machine_id" ? "e.g. 17" : "";
  return `<label class="field" for="${id}">${esc(LABEL[p.name] || p.name)}${p.required ? " (required)" : " (optional)"}
    <input id="${id}" name="${esc(p.name)}" value="${esc(value ?? "")}" placeholder="${esc(placeholder)}" ${listAttr} autocomplete="off">
    <span class="hint">${esc(p.help)}</span><span class="hint oq-err" data-for="${esc(p.name)}"></span></label>${list}`;
}

async function renderQuery(root, q, rawQuery, signal) {
  const values = parseHashQuery(rawQuery);
  const submitted = rawQuery !== undefined;
  root.innerHTML = head(true) + `
    <p><a href="#/database/queries">← All official queries</a></p>
    <div class="grid g3">
      <section class="panel"><div class="panel-head"><h3>${esc(q.title)}</h3></div><div class="panel-body">
        <p class="hint">${esc(q.description)}</p>
        <form id="oq-f" class="form-grid" style="grid-template-columns:1fr" novalidate>
          ${q.params.map((p) => field(p, submitted ? values[p.name] : (p.name === "as_of" ? "2015-03-31 06:00:00" : ""))).join("") || `<p class="hint">This query has no parameters.</p>`}
          <div class="chips-row"><button type="submit" class="btn primary">Run query</button></div>
        </form>
        <details style="margin-top:12px"><summary>Show the official SQL (queries.sql, <code>${esc(q.name)}</code>)</summary><pre class="oq-sql">${esc(q.sql)}</pre></details>
      </div></section>
      <section class="panel span2"><div class="panel-head"><h3>Result</h3><div class="panel-tools" id="oq-count"></div></div>
        <div class="panel-body" id="oq-result">${submitted ? loadingBlock(200) : `<p class="hint">Fill in the form and press Run query.</p>`}</div></section>
    </div>`;
  root.querySelector("#oq-f").onsubmit = (e) => {
    e.preventDefault();
    const f = e.target;
    const qs = q.params.map((p) => `${encodeURIComponent(p.name)}=${encodeURIComponent(f.elements[p.name].value)}`).join("&");
    location.hash = `#/database/queries/${q.name}?${qs}`;
  };
  if (!submitted) return;
  const box = root.querySelector("#oq-result");
  let r;
  try { r = await getJSON(url("/api/official-queries/run", { query: q.name, ...Object.fromEntries(q.params.map((p) => [p.name, values[p.name] ?? ""])) }), { signal }); }
  catch (e) { if (!signal.aborted) box.innerHTML = errorBlock(e); return; }
  // Empty values are dropped by url(); the server treats a missing parameter as empty, as Datasette does.
  r.problems.forEach((p) => {
    const slot = root.querySelector(`.oq-err[data-for="${p.field}"]`);
    if (slot && p.level === "error") { slot.textContent = p.message; slot.closest("label").classList.add("oq-invalid"); }
  });
  const msgs = r.problems.map((p) => `<div class="notice ${p.level === "error" ? "err" : "warn"}" role="${p.level === "error" ? "alert" : "status"}">
    <strong>${p.level === "error" ? "Invalid input" : "Note"}:</strong> ${esc(p.message)}</div>`).join("");
  if (!r.ran) {
    root.querySelector("#oq-count").textContent = "not run";
    box.innerHTML = msgs + `<p class="hint">The query was not run, so no table is shown: an empty table here would look like an answer.</p>`;
    return;
  }
  root.querySelector("#oq-count").textContent = `${r.row_count} row${r.row_count === 1 ? "" : "s"}${r.truncated ? " (first 1000)" : ""}`;
  if (!r.row_count) { box.innerHTML = msgs + `<div class="empty"><strong>No rows.</strong> ${esc(r.empty_message)}</div>`; return; }
  box.innerHTML = msgs + `<div style="overflow:auto"><table class="data"><thead><tr>${r.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
    <tbody>${r.rows.map((row) => `<tr>${row.map((v) => `<td>${v === null ? `<span class="hint">null</span>` : esc(v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
