// Operational scenarios: list, inspect, generate and delete seeded,
// reproducible simulated operations. Every generated row is labelled
// "simulated"; the same seed and parameters always give the same data.
import { getJSON, postJSON } from "../api.js";
import { getCtx, setCtx } from "../context.js";
import { shared, refreshScenarios } from "../main.js";
import { panel, esc, errorBlock, loadingBlock, provs, toast, empty, fmtN } from "../components.js";

const page = { open: null };
const DAYS = { 1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat", 7: "Sun" };

export async function render(root, { signal }) {
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Operational Simulation Mode</div><h1>Operational scenarios</h1>
      <p>The historical dataset has no shifts, machine states, stop durations or part counts. A scenario generates them, anchored on
      the recorded failures and replacements, from documented parameters and a seed. Generated data is always labelled
      <em>simulated</em> and kept in its own tables; the historical tables are never changed.</p></div></div>
    <div class="grid g3">
      ${panel({ id: "sc-list", title: "Scenarios", cls: "span2", body: loadingBlock(200) })}
      ${panel({ id: "sc-new", title: "Generate a scenario", provenance: ["configured", "simulated"], body: loadingBlock(300) })}
      <div class="spanall" id="sc-detail"></div>
    </div>`;
  let prof;
  try { [prof] = await Promise.all([getJSON("/api/scenarios/profiles", { signal }), refreshScenarios()]); }
  catch (e) { if (!signal.aborted) root.querySelector("#sc-list .panel-body").innerHTML = errorBlock(e); return; }
  list(root, signal);
  form(root, prof, signal);
  if (page.open) detail(root, page.open, signal);
}

function list(root, signal) {
  const c = getCtx();
  const box = root.querySelector("#sc-list .panel-body");
  const sc = shared.scenarios;
  if (!sc.length) { box.innerHTML = empty("No scenario yet", "Generate one with the form."); return; }
  box.innerHTML = `<table class="data"><thead><tr><th>Name</th><th>Profile</th><th>Seed</th><th>Period</th><th class="num">Machines</th><th class="num">Generated in</th><th>Status</th><th></th></tr></thead><tbody>
    ${sc.map((s) => `<tr class="clickable" data-id="${s.scenario_id}"><td><strong>${esc(s.name)}</strong><br><span class="hint">${esc(s.code)}</span></td><td>${esc(s.profile)}</td>
      <td class="num">${s.seed}</td><td>${esc(s.start_day)} → ${esc(s.end_day)}</td><td class="num">${s.machines}</td><td class="num">${fmtN(s.generation_ms / 1000, 1)} s</td>
      <td>${s.status === "ready" ? '<span class="chip low">ready</span>' : `<span class="chip moderate">${esc(s.status)}</span>`}${c.mode === "simulation" && c.scenario === s.scenario_id ? ' <span class="chip info">in use</span>' : ""}</td>
      <td style="white-space:nowrap"><button class="btn small" data-use="${s.scenario_id}" ${s.status !== "ready" ? "disabled" : ""}>Use</button>
        <button class="btn small danger" data-del="${s.scenario_id}" data-admin="Administrator access required to delete scenarios.">Delete</button></td></tr>`).join("")}</tbody></table>
    <p class="hint">“Use” switches the context bar to Simulation mode with that scenario. Deleting removes only that scenario's simulated rows.</p>`;
  box.querySelectorAll("tr[data-id]").forEach((tr) => tr.onclick = (e) => { if (!e.target.closest("button")) { page.open = Number(tr.dataset.id); detail(root, page.open, signal); } });
  box.querySelectorAll("[data-use]").forEach((b) => b.onclick = () => setCtx({ mode: "simulation", scenario: Number(b.dataset.use) }));
  box.querySelectorAll("[data-del]").forEach((b) => b.onclick = async () => {
    const s = sc.find((x) => x.scenario_id === Number(b.dataset.del));
    if (b.dataset.confirm !== "1") { b.dataset.confirm = "1"; b.textContent = "Confirm delete"; setTimeout(() => { b.dataset.confirm = ""; b.textContent = "Delete"; }, 4000); return; }
    try {
      await postJSON(`/api/scenarios/${s.scenario_id}/delete`, {});
      toast(`Deleted ${s.name}`);
      if (getCtx().scenario === s.scenario_id) setCtx({ mode: "historical", scenario: null }, { silent: true });
      if (page.open === s.scenario_id) page.open = null;
      await refreshScenarios();
      list(root, signal);
      root.querySelector("#sc-detail").innerHTML = "";
    } catch (e) { toast(e.message, true); }
  });
}

function shiftRows(plant, shifts) {
  return shifts.map((s, i) => `<tr data-plant="${plant}" data-i="${i}">
    <td><select data-k="code">${["MORNING", "AFTERNOON", "NIGHT", "DAY"].map((x) => `<option ${x === s.code ? "selected" : ""}>${x}</option>`).join("")}</select></td>
    <td><input data-k="start" value="${esc(s.start)}" size="5" pattern="\\d{2}:\\d{2}"></td>
    <td><input data-k="minutes" type="number" min="30" max="720" value="${s.minutes}" style="width:70px"></td>
    <td>${Object.entries(DAYS).map(([d, l]) => `<label class="toggle" style="font-size:11px"><input type="checkbox" data-day="${d}" ${s.weekdays.includes(d) ? "checked" : ""}>${l}</label>`).join(" ")}</td>
    <td><input data-k="breaks" value="${esc((s.breaks || []).map((b) => `${b.offset}+${b.minutes}`).join(", "))}" size="12" title="offset+minutes, comma separated"></td>
    <td><button type="button" class="btn small danger" data-rm>✕</button></td></tr>`).join("");
}

function form(root, prof, signal) {
  const box = root.querySelector("#sc-new .panel-body");
  const shifts = structuredClone(prof.base_parameters.shifts_by_plant);
  box.innerHTML = `<form id="sc-f" class="form-grid" style="grid-template-columns:1fr 1fr" novalidate>
    <label class="field wide">Name<input name="name" required minlength="3" maxlength="80" placeholder="e.g. Night shift trial, May"></label>
    <label class="field wide">Profile<select name="profile">${prof.profiles.map((p) => `<option value="${p.code}" title="${esc(p.description)}">${esc(p.name)}</option>`).join("")}</select></label>
    <div class="wide hint" id="sc-pdesc"></div>
    <label class="field">Seed<input name="seed" type="number" min="0" value="${Math.floor(Math.random() * 100000)}"></label>
    <label class="field">Plants<select name="plants" multiple size="3">${shared.plants.map((p) => `<option value="${p.plant_id}" selected>${p.plant_id} · ${esc(p.city)}</option>`).join("")}</select></label>
    <label class="field">First day<input name="start_day" type="date" value="2015-05-01" min="2015-01-01" max="2015-12-31"></label>
    <label class="field">Last day<input name="end_day" type="date" value="2015-05-31" min="2015-01-01" max="2015-12-31"></label>
    <details class="wide"><summary>Main parameters (optional overrides)</summary><div class="form-grid" style="grid-template-columns:1fr 1fr;margin-top:8px">
      <label class="field">Minor stops per shift<input name="minor_stops_per_shift" type="number" step="0.01" min="0" max="5" placeholder="${prof.base_parameters.minor_stops_per_shift}"></label>
      <label class="field">Parts-wait probability<input name="parts_wait_probability" type="number" step="0.01" min="0" max="1" placeholder="${prof.base_parameters.parts_wait_probability}"></label>
      <label class="field">Repair time scale<input name="repair_scale" type="number" step="0.05" min="0.2" max="5" placeholder="1"></label>
      <label class="field">Reject rate scale<input name="reject_scale" type="number" step="0.05" min="0" max="10" placeholder="1"></label>
      <label class="field">Setup time scale<input name="setup_scale" type="number" step="0.05" min="0.2" max="5" placeholder="1"></label>
      <label class="field">Performance shift<input name="performance_shift" type="number" step="0.01" min="-0.5" max="0.2" placeholder="0"></label>
    </div></details>
    <details class="wide"><summary>Shift calendar editor</summary><div style="margin-top:8px" id="sc-shifts"></div></details>
    <div class="wide" id="sc-msg"></div>
    <div class="wide chips-row"><button class="btn primary" type="submit" id="sc-go" data-admin="Administrator access required to generate scenarios.">Generate</button><span class="hint"><span class="public-hint">Public demo: generating needs an administrator; every built-in scenario can be played back. </span>Up to 184 days. About 1 s per 10 machine-weeks.</span></div>
  </form>`;
  const f = box.querySelector("#sc-f");
  const desc = () => { box.querySelector("#sc-pdesc").textContent = prof.profiles.find((p) => p.code === f.elements.profile.value)?.description || ""; };
  f.elements.profile.onchange = desc; desc();
  const drawShifts = () => {
    box.querySelector("#sc-shifts").innerHTML = Object.entries(shifts).map(([plant, lst]) => `<h4 style="margin:8px 0 4px">${esc(shared.plants.find((p) => String(p.plant_id) === plant)?.city || plant)}</h4>
      <table class="data"><thead><tr><th>Shift</th><th>Start</th><th>Minutes</th><th>Days</th><th>Breaks</th><th></th></tr></thead><tbody>${shiftRows(plant, lst)}</tbody></table>
      <button type="button" class="btn small" data-add="${plant}">+ shift</button>`).join("");
    box.querySelectorAll("#sc-shifts tr[data-plant]").forEach((tr) => {
      const s = shifts[tr.dataset.plant][Number(tr.dataset.i)];
      tr.querySelectorAll("[data-k]").forEach((inp) => inp.onchange = () => {
        const k = inp.dataset.k;
        if (k === "minutes") s.minutes = Number(inp.value);
        else if (k === "breaks") s.breaks = inp.value.split(",").map((x) => x.trim()).filter(Boolean).map((x) => { const [o, m] = x.split("+").map(Number); return { offset: o, minutes: m }; });
        else s[k] = inp.value;
      });
      tr.querySelectorAll("[data-day]").forEach((cb) => cb.onchange = () => {
        s.weekdays = [...tr.querySelectorAll("[data-day]")].filter((x) => x.checked).map((x) => x.dataset.day).join("");
      });
      tr.querySelector("[data-rm]").onclick = () => { shifts[tr.dataset.plant].splice(Number(tr.dataset.i), 1); drawShifts(); };
    });
    box.querySelectorAll("[data-add]").forEach((b) => b.onclick = () => {
      shifts[b.dataset.add].push({ code: "NIGHT", name: "Night", start: "22:00", minutes: 480, weekdays: "12345", breaks: [{ offset: 240, minutes: 30 }] });
      drawShifts();
    });
  };
  drawShifts();
  f.onsubmit = async (e) => {
    e.preventDefault();
    const msg = box.querySelector("#sc-msg");
    const v = (n) => f.elements[n].value;
    const overrides = {};
    for (const k of ["minor_stops_per_shift", "parts_wait_probability", "repair_scale", "reject_scale", "setup_scale", "performance_shift"]) if (v(k) !== "") overrides[k] = Number(v(k));
    if (JSON.stringify(shifts) !== JSON.stringify(prof.base_parameters.shifts_by_plant)) {
      overrides.shifts_by_plant = Object.fromEntries(Object.entries(shifts).map(([p, l]) => [p, l.map((s) => ({ ...s, name: s.name || s.code[0] + s.code.slice(1).toLowerCase() }))]));
    }
    const body = { name: v("name").trim(), profile: v("profile"), seed: Number(v("seed")), start_day: v("start_day"), end_day: v("end_day"),
      plant_ids: [...f.elements.plants.selectedOptions].map((o) => Number(o.value)), overrides };
    if (body.name.length < 3) { msg.innerHTML = `<div class="notice err">Name must have at least 3 characters.</div>`; return; }
    const go = box.querySelector("#sc-go");
    go.disabled = true;
    msg.innerHTML = `<div class="notice"><span class="spinner"></span>Generating ${esc(body.name)}… (runs on this computer, nothing is uploaded)</div>`;
    const t0 = performance.now();
    try {
      const r = await postJSON("/api/scenarios/generate", body);
      msg.innerHTML = `<div class="notice ok">✓ ${esc(r.code)} generated in ${fmtN(r.generation_ms / 1000, 1)} s (round trip ${fmtN((performance.now() - t0) / 1000, 1)} s, measured).
        Validation: ${r.validation.ok ? "all checks passed" : "problems found"}.</div>`;
      await refreshScenarios();
      list(root, signal);
      page.open = r.scenario_id;
      detail(root, r.scenario_id, signal);
    } catch (err) { msg.innerHTML = `<div class="notice err">${esc(err.message)}</div>`; }
    go.disabled = false;
  };
}

async function detail(root, id, signal) {
  const box = root.querySelector("#sc-detail");
  box.innerHTML = loadingBlock(200);
  let d;
  try { d = await getJSON(`/api/scenarios/${id}`, { signal }); } catch (e) { if (!signal.aborted) box.innerHTML = errorBlock(e); return; }
  const s = d.scenario;
  const v = s.validation || {};
  box.innerHTML = panel({ title: `${s.name}`, sub: `${esc(s.code)} · ${esc(s.generator_version)} · generated ${esc(s.generated_at)}`, provenance: d.provenance,
    body: `<div class="grid g3">
      <div><h4>Identity</h4><dl class="kv"><dt>Profile</dt><dd>${esc(s.profile)}</dd><dt>Seed</dt><dd>${s.seed}</dd><dt>Period</dt><dd>${esc(s.start_day)} → ${esc(s.end_day)}</dd>
        <dt>Plants</dt><dd>${(s.scope?.plant_ids || []).join(", ")}</dd><dt>Machines</dt><dd>${(s.scope?.machine_ids || []).length}</dd>
        <dt>Description</dt><dd>${esc(s.description || "—")}</dd></dl>
        <p class="hint">Re-running with this seed and these parameters reproduces exactly the same rows.</p></div>
      <div><h4>Validation ${v.ok ? '<span class="chip low">passed</span>' : '<span class="chip high">failed</span>'}</h4>
        <table class="data"><tbody>${Object.entries(v.checks || {}).map(([k, n]) => `<tr><td>${esc(k.replace(/_/g, " "))}</td><td class="num">${n ? `<strong style="color:var(--critical-ink)">${n}</strong>` : "0"}</td></tr>`).join("")}</tbody></table></div>
      <div><h4>Shift calendar</h4><table class="data"><thead><tr><th>Plant</th><th>Shift</th><th>Start</th><th class="num">Min</th><th>Days</th><th>Breaks</th></tr></thead><tbody>
        ${(s.shifts || []).map((x) => `<tr><td>${esc(x.city)}</td><td>${esc(x.name)}</td><td>${String(Math.floor(x.start_min / 60)).padStart(2, "0")}:${String(x.start_min % 60).padStart(2, "0")}</td>
          <td class="num">${x.duration_min}</td><td>${[...x.weekdays].map((dd) => DAYS[dd]).join(" ")}</td><td class="hint">${esc(x.breaks || "—")}</td></tr>`).join("")}</tbody></table>
        <h4 style="margin-top:10px">Ideal cycle times</h4><table class="data"><tbody>${(s.cycle_times || []).map((x) => `<tr><td>${esc(x.model)}</td><td>${esc(x.name)}</td><td class="num">${x.ideal_cycle_s} s</td></tr>`).join("")}</tbody></table></div>
    </div>
    <details style="margin-top:10px"><summary>All parameters (JSON)</summary><pre style="max-height:300px;overflow:auto;font-size:11.5px;background:var(--surface-2);padding:10px;border-radius:8px">${esc(JSON.stringify(s.parameters, null, 2))}</pre></details>` });
}
