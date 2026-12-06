// Module 8 — Interactive 3D factory (Three.js, vendored, no CDN).
// A SCHEMATIC layout generated from the database (machine counts per type,
// configured bay sizes). It is not real factory geometry and not a digital
// twin. Machines of a type share one InstancedMesh (one draw call per type);
// rendering happens on demand (camera move, hover, data change), not in a
// permanent loop. Without WebGL the module falls back to a 2D plan.
import { getJSON, url } from "../api.js";
import { getCtx, setCtx, isSim } from "../context.js";
import { shared, setCrumbs } from "../main.js";
import { MACHINE_TYPES } from "../ui.js";
import { panel, esc, errorBlock, loadingBlock, provs, bandChip, css, empty, toast, fmtN } from "../components.js";

const DIMS = { model1: [3.2, 2.4, 2.6], model2: [2.6, 1.3, 1.6], model3: [2.2, 1.9, 2.0], model4: [2.8, 1.5, 1.8] };
// Default colouring = the story's idea (green / yellow / red from the rule
// model's tasks; story.md marks it [CHECK with Person 7], so not approved).
const page = { colorBy: "rule", force2d: false, hour: 24 };
let ctx3 = null;   // { renderer, scene, camera, controls, meshes, ... }

export function dispose() {
  if (!ctx3) return;
  try {
    ctx3.ro?.disconnect();
    ctx3.controls?.dispose();
    ctx3.scene.traverse((o) => { o.geometry?.dispose?.(); (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => m?.dispose?.()); });
    ctx3.renderer.dispose();
    ctx3.renderer.forceContextLoss?.();
  } catch { /* already gone */ }
  ctx3 = null;
  delete window.__mx3d;
}

// A machine picked here becomes the shared selection; the scene itself
// does not need to be rebuilt for that.
export function onCtx(c, patch) { return Object.keys(patch).length === 1 && "machine" in patch; }

function webglOK() {
  try { const c = document.createElement("canvas"); return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl"))); }
  catch { return false; }
}

export async function render(root, { signal }) {
  const c = getCtx();
  const plantId = c.plant || shared.machines.find((m) => m.machine_id === c.machine)?.plant_id || 2;
  const sim = isSim(c);
  setCrumbs([{ label: "3D factory" }, { label: shared.plants.find((p) => p.plant_id === plantId)?.city || `Plant ${plantId}` }]);
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Module 8 · Spatial view</div><h1>3D factory · ${esc(shared.plants.find((p) => p.plant_id === plantId)?.city || "")}</h1>
      <p>Schematic floor generated from the database: one bay per machine, grouped in zones by machine type. Orbit with the mouse,
      click a machine to select it everywhere in MachineX.</p></div>
      <div class="panel-tools">
        <select id="f-plant" class="btn small">${shared.plants.map((p) => `<option value="${p.plant_id}" ${p.plant_id === plantId ? "selected" : ""}>${p.plant_id} · ${esc(p.city)}</option>`).join("")}</select>
        <div class="seg"><button data-c="rule" class="${page.colorBy === "rule" ? "on" : ""}" title="Story idea: green = no task, yellow = inspection, red = maintenance (pending Person 7)">Rule status</button><button data-c="risk" class="${page.colorBy === "risk" ? "on" : ""}" title="Proposed 4-band heuristic risk score (extension, not approved)">Risk score</button><button data-c="type" class="${page.colorBy === "type" ? "on" : ""}">Type</button>
          <button data-c="state" class="${page.colorBy === "state" ? "on" : ""}" ${sim ? "" : "disabled title='Simulation mode only'"}>Sim. state</button></div>
        <label class="toggle"><input type="checkbox" id="f-2d" ${page.force2d ? "checked" : ""}> 2D plan</label></div></div>
    ${sim ? `<div class="notice sim" style="display:flex;gap:12px;align-items:center;flex-wrap:wrap"><strong>Playback of the report day</strong>
      <input type="range" id="f-hour" min="1" max="24" step="1" value="${page.hour}" style="flex:1;min-width:200px">
      <span id="f-hour-l" class="tabnum"></span><span class="hint">Simulated states between the previous 06:00 and the as-of 06:00 reading.</span></div>` : ""}
    <div class="grid g3">
      <div class="span2"><div class="scene-wrap" id="f-wrap">${loadingBlock(400)}</div><div class="legend-row" id="f-legend" style="margin-top:8px"></div></div>
      ${panel({ id: "f-sel", title: "Selected machine", cls: "side-panel", body: empty("Click a machine") })}
    </div>`;
  root.querySelector("#f-plant").onchange = (e) => setCtx({ plant: Number(e.target.value) });
  root.querySelectorAll("[data-c]").forEach((b) => b.onclick = () => { page.colorBy = b.dataset.c; render(root, { signal }); });
  root.querySelector("#f-2d").onchange = (e) => { page.force2d = e.target.checked; render(root, { signal }); };
  const hourEl = root.querySelector("#f-hour");
  const atFor = (h) => { const d = new Date(`${c.day}T06:00:00`); d.setHours(d.getHours() - 24 + h); return d; };
  const fmtAt = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")} ${String(d.getHours()).padStart(2, "0")}:00:00`;
  if (hourEl) {
    const lab = () => { root.querySelector("#f-hour-l").textContent = fmtAt(atFor(Number(hourEl.value))).slice(0, 16); };
    lab();
    hourEl.oninput = lab;
    hourEl.onchange = () => { page.hour = Number(hourEl.value); load(); };
  }
  async function load() {
    let d;
    try {
      d = await getJSON(url(`/api/plants/${plantId}/layout`, { as_of: c.day, scenario: sim ? c.scenario : null, at: sim ? fmtAt(atFor(page.hour)) : null }), { signal });
    } catch (e) { if (!signal.aborted) root.querySelector("#f-wrap").innerHTML = errorBlock(e); return; }
    const states = sim ? (await getJSON("/api/states/catalog", { signal })).states : [];
    const colorOf = colorer(d, states);
    legend(root, d, states);
    if (ctx3 && ctx3.plantId === plantId && !page.force2d) { recolor(d, colorOf); return; }
    dispose();
    const wrap = root.querySelector("#f-wrap");
    wrap.innerHTML = "";
    if (page.force2d || !webglOK()) {
      if (!page.force2d) wrap.insertAdjacentHTML("beforebegin", `<div class="notice warn">WebGL is not available in this browser: showing the 2D plan.</div>`);
      plan2d(wrap, d, colorOf, root);
    } else {
      try { await scene3d(wrap, d, colorOf, root, plantId); }
      catch (e) { console.error(e); wrap.innerHTML = ""; wrap.insertAdjacentHTML("beforebegin", `<div class="notice warn">3D failed (${esc(e.message)}): showing the 2D plan.</div>`); plan2d(wrap, d, colorOf, root); }
    }
    const sel = d.machines.find((m) => m.machine_id === getCtx().machine);
    if (sel) selectMachine(root, d, sel, false);
  }
  await load();
}

function colorer(d, states) {
  const stc = Object.fromEntries(states.map((s) => [s.state_code, s.color]));
  const band = { low: css("--good"), moderate: css("--warning"), elevated: css("--serious"), high: css("--critical") };
  return (m) => {
    if (page.colorBy === "type") return MACHINE_TYPES[m.model]?.color || "#888";
    if (page.colorBy === "state") return stc[m.sim_state] || "#4a5563";
    if (page.colorBy === "rule") {
      // Same status as the 2D floor and the check-in (network.machine_status: alert_rule thresholds,
      // matching errors, 7-day repair suppression); grey when the data cannot support a judgement.
      const k = m.rule_status?.status;
      return k === "maintenance" ? css("--critical") : k === "inspection" ? css("--warning")
        : (k === "normal" || k === "repaired") ? css("--good") : "#9aa5b1";
    }
    return m.risk ? band[m.risk.band] : "#9aa5b1";
  };
}

function legend(root, d, states) {
  const el = root.querySelector("#f-legend");
  let items;
  if (page.colorBy === "type") items = Object.entries(MACHINE_TYPES).filter(([k]) => d.machines.some((m) => m.model === k)).map(([, v]) => [v.color, v.label]);
  else if (page.colorBy === "state") { const used = new Set(d.machines.map((m) => m.sim_state)); items = states.filter((s) => used.has(s.state_code)).map((s) => [s.color, s.label]); }
  else if (page.colorBy === "rule") items = [[css("--good"), "normal / repaired in last 7 days, no task (green)"], [css("--warning"), "inspection recommended (yellow)"],
    [css("--critical"), "maintenance recommended (red)"], ["#9aa5b1", "not judged: missing data or under 7 days of history (grey)"]];
  else items = [[css("--good"), "● low"], [css("--warning"), "▲ moderate"], [css("--serious"), "◆ elevated"], [css("--critical"), "■ high risk"]];
  const what = {
    rule: "Colour = rule-model task at 06:00 (story's green/yellow/red idea, pending Person 7's confirmation).",
    risk: "Colour = proposed 4-band heuristic risk score (extension; not an approved requirement; not a probability).",
    type: "Colour = machine type (identity only, says nothing about condition).",
    state: "Colour = SIMULATED operating state at the playback hour (not the machine's real condition).",
  }[page.colorBy];
  el.innerHTML = `<span class="hint" style="flex-basis:100%">${esc(what)}</span>` +
    items.map(([c, l]) => `<span><span class="swatch" style="background:${c}"></span>${esc(l)}</span>`).join("") +
    `<span>cone above a machine = task indicator (red maintenance, amber inspection), independent of the colour mode</span> ${provs(d.provenance)}`;
}

async function scene3d(wrap, d, colorOf, root, plantId) {
  const THREE = await import("three");
  const { OrbitControls } = await import("three/addons/OrbitControls.js");
  const W = d.layout.width_m, D = d.layout.depth_m;
  wrap.innerHTML = `<div class="scene-hud"><button class="btn small" data-v="iso">Isometric</button><button class="btn small" data-v="top">Top</button>
      <button class="btn small" data-v="reset">Reset</button><button class="btn small" id="f-bench">Measure FPS</button></div>
    <div class="scene-disclaimer">${esc(d.disclaimer)}</div><div class="scene-perf" id="f-perf"></div>`;
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(wrap.clientWidth, wrap.clientHeight);
  renderer.shadowMap.enabled = true;
  wrap.appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#0e1620");
  const camera = new THREE.PerspectiveCamera(45, wrap.clientWidth / wrap.clientHeight, 0.5, 600);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = false;
  controls.maxPolarAngle = Math.PI / 2.05;
  controls.target.set(W / 2, 0, D / 2);
  scene.add(new THREE.HemisphereLight("#dfe8f0", "#1a2430", 1.6));
  const sun = new THREE.DirectionalLight("#ffffff", 1.6);
  sun.position.set(W * 0.3, 60, D * 0.1);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024);
  Object.assign(sun.shadow.camera, { left: -W, right: W, top: D, bottom: -D, far: 200 });
  sun.target.position.set(W / 2, 0, D / 2);
  scene.add(sun, sun.target);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(W, D), new THREE.MeshStandardMaterial({ color: "#2a3542", roughness: .95 }));
  floor.rotation.x = -Math.PI / 2; floor.position.set(W / 2, 0, D / 2); floor.receiveShadow = true;
  scene.add(floor);
  const grid = new THREE.GridHelper(Math.max(W, D), Math.max(W, D) / 2, "#3a4858", "#313d4a");
  grid.position.set(W / 2, 0.01, D / 2);
  scene.add(grid);
  const labels = [];
  for (const z of d.zones) {
    const zw = z.x1 - z.x0, zd = z.z1 - z.z0;
    const m = new THREE.Mesh(new THREE.PlaneGeometry(zw, zd), new THREE.MeshBasicMaterial({ color: MACHINE_TYPES[z.zone_code]?.color || "#888", transparent: true, opacity: .13 }));
    m.rotation.x = -Math.PI / 2; m.position.set(z.x0 + zw / 2, 0.02, z.z0 + zd / 2);
    scene.add(m);
    const edge = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.PlaneGeometry(zw, zd)), new THREE.LineBasicMaterial({ color: MACHINE_TYPES[z.zone_code]?.color || "#888" }));
    edge.rotation.x = -Math.PI / 2; edge.position.copy(m.position).setY(0.03);
    scene.add(edge);
    labels.push({ pos: new THREE.Vector3(z.x0 + zw / 2, 0.1, z.z0 - 0.6), text: `${z.machine_type} · ${z.count}` });
  }
  // One InstancedMesh per machine type.
  const meshes = [];
  const byModel = {};
  d.machines.forEach((m) => (byModel[m.model] ||= []).push(m));
  const dummy = new THREE.Object3D();
  const col = new THREE.Color();
  for (const [model, list] of Object.entries(byModel)) {
    const [w, h, dep] = DIMS[model] || [2, 1.5, 2];
    const geo = new THREE.BoxGeometry(w, h, dep);
    geo.translate(0, h / 2, 0);
    const mat = new THREE.MeshStandardMaterial({ roughness: .55, metalness: .25 });
    const mesh = new THREE.InstancedMesh(geo, mat, list.length);
    mesh.castShadow = true; mesh.receiveShadow = true;
    list.forEach((m, i) => {
      dummy.position.set(m.x_m, 0, m.z_m); dummy.rotation.set(0, (m.rotation_deg || 0) * Math.PI / 180, 0); dummy.scale.set(1, 1, 1);
      dummy.updateMatrix(); mesh.setMatrixAt(i, dummy.matrix); mesh.setColorAt(i, col.set(colorOf(m)));
    });
    mesh.userData = { list, h };
    scene.add(mesh); meshes.push(mesh);
  }
  // Task beacons (one InstancedMesh).
  const tasks = d.machines.filter((m) => m.risk?.task_kind);
  const beacon = new THREE.InstancedMesh(new THREE.ConeGeometry(.45, .9, 4), new THREE.MeshBasicMaterial(), Math.max(1, tasks.length));
  beacon.count = tasks.length;
  tasks.forEach((m, i) => {
    dummy.position.set(m.x_m, (DIMS[m.model]?.[1] || 2) + 1.1, m.z_m); dummy.rotation.set(Math.PI, 0, 0); dummy.updateMatrix();
    beacon.setMatrixAt(i, dummy.matrix); beacon.setColorAt(i, col.set(m.risk.task_kind === "maintenance" ? css("--critical") : css("--warning")));
  });
  scene.add(beacon);
  const selBox = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshBasicMaterial({ color: "#3fc1a5", wireframe: true }));
  selBox.visible = false; scene.add(selBox);
  const hoverLabel = document.createElement("div"); hoverLabel.className = "scene-label"; hoverLabel.style.display = "none"; wrap.appendChild(hoverLabel);
  const zoneEls = labels.map((l) => { const e = document.createElement("div"); e.className = "scene-label"; e.style.opacity = ".85"; e.textContent = l.text; wrap.appendChild(e); return e; });

  const views = {
    // Distance that fits the whole floor for the current aspect ratio.
    iso: () => { const dist = Math.hypot(W, D) * .72 / Math.min(1, camera.aspect * 1.2);
                 const dir = new THREE.Vector3(.55, .62, .8).normalize();
                 camera.position.set(W / 2 + dir.x * dist, dir.y * dist, D / 2 + dir.z * dist); controls.target.set(W / 2, 0, D / 2); },
    top: () => { const h = Math.max(D, W / camera.aspect) * 1.25; camera.position.set(W / 2, h, D / 2 + .01); controls.target.set(W / 2, 0, D / 2); },
  };
  views.reset = views.iso;
  views.iso();
  const v = new THREE.Vector3();
  const project = (p, el) => {
    v.copy(p).project(camera);
    const vis = v.z < 1 && Math.abs(v.x) < 1.1 && Math.abs(v.y) < 1.1;
    el.style.display = vis ? "" : "none";
    if (vis) { el.style.left = `${(v.x + 1) / 2 * wrap.clientWidth}px`; el.style.top = `${(1 - v.y) / 2 * wrap.clientHeight}px`; }
  };
  let frames = 0;
  let hoverPos = null;
  const draw = () => {
    controls.update();
    renderer.render(scene, camera);
    frames++;
    labels.forEach((l, i) => project(l.pos, zoneEls[i]));
    if (hoverPos) project(hoverPos, hoverLabel);
  };
  let pending = false;
  const requestDraw = () => { if (!pending) { pending = true; requestAnimationFrame(() => { pending = false; draw(); }); } };
  controls.addEventListener("change", requestDraw);
  const ro = new ResizeObserver(() => { camera.aspect = wrap.clientWidth / wrap.clientHeight; camera.updateProjectionMatrix(); renderer.setSize(wrap.clientWidth, wrap.clientHeight); requestDraw(); });
  ro.observe(wrap);
  wrap.querySelectorAll("[data-v]").forEach((b) => b.onclick = () => { views[b.dataset.v](); controls.update(); requestDraw(); });

  const ray = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  const pick = (ev) => {
    const r = renderer.domElement.getBoundingClientRect();
    ndc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObjects(meshes, false)[0];
    return hit ? { m: hit.object.userData.list[hit.instanceId], h: hit.object.userData.h } : null;
  };
  let lastMove = 0;
  renderer.domElement.addEventListener("pointermove", (ev) => {
    const now = performance.now();
    if (now - lastMove < 40) return;
    lastMove = now;
    const p = pick(ev);
    renderer.domElement.style.cursor = p ? "pointer" : "grab";
    if (p) { hoverPos = new THREE.Vector3(p.m.x_m, p.h + .3, p.m.z_m); hoverLabel.textContent = `${p.m.machine_name}${p.m.risk ? ` · risk ${p.m.risk.score.toFixed(0)}` : ""}${p.m.sim_state ? ` · ${p.m.sim_state}` : ""}`; }
    else { hoverPos = null; hoverLabel.style.display = "none"; }
    requestDraw();
  });
  let downAt = null;
  renderer.domElement.addEventListener("pointerdown", (ev) => { downAt = [ev.clientX, ev.clientY]; });
  renderer.domElement.addEventListener("pointerup", (ev) => {
    if (!downAt || Math.hypot(ev.clientX - downAt[0], ev.clientY - downAt[1]) > 5) return;   // a drag, not a click
    const p = pick(ev);
    if (p) selectMachine(root, d, p.m, true);
  });
  wrap.querySelector("#f-bench").onclick = () => {
    const perf = wrap.querySelector("#f-perf");
    perf.textContent = "measuring…";
    const t0 = performance.now(); const f0 = frames; const start = camera.position.clone();
    const spin = () => {
      const t = performance.now() - t0;
      if (t < 3000) {
        const a = t / 3000 * Math.PI * 2;
        camera.position.set(W / 2 + Math.cos(a) * W, start.y, D / 2 + Math.sin(a) * D);
        draw();
        requestAnimationFrame(spin);
      } else {
        const fps = (frames - f0) / (t / 1000);
        camera.position.copy(start); draw();
        perf.textContent = `measured ${fps.toFixed(0)} FPS over 3 s orbit · ${d.machines.length} machines · ${renderer.info.render.calls} draw calls · ${fmtN(renderer.info.render.triangles)} triangles`;
        console.info("[MachineX 3D benchmark]", { fps: +fps.toFixed(1), machines: d.machines.length, draw_calls: renderer.info.render.calls, triangles: renderer.info.render.triangles });
      }
    };
    requestAnimationFrame(spin);
  };
  ctx3 = { renderer, scene, camera, controls, meshes, beacon, selBox, ro, requestDraw, plantId, THREE, dummy, col };
  // Read-only helper for the automated browser test: viewport coordinates of
  // a machine's top face, so the test can click the real WebGL canvas (the
  // click then goes through the same raycast picking as a user's click).
  window.__mx3d = {
    plantId,
    screenPos(machineId) {
      const m = d.machines.find((x) => x.machine_id === machineId);
      if (!m || !ctx3) return null;
      const p = new THREE.Vector3(m.x_m, (DIMS[m.model]?.[1] || 1.5) * 0.98, m.z_m).project(camera);
      const r = renderer.domElement.getBoundingClientRect();
      return { x: r.left + (p.x + 1) / 2 * r.width, y: r.top + (1 - p.y) / 2 * r.height, visible: p.z < 1 && Math.abs(p.x) < 1 && Math.abs(p.y) < 1 };
    },
  };
  draw();
  wrap.querySelector("#f-perf").textContent = `${d.machines.length} machines · ${renderer.info.render.calls} draw calls · rendering on demand`;
}

function recolor(d, colorOf) {
  const { meshes, col, requestDraw } = ctx3;
  const byId = Object.fromEntries(d.machines.map((m) => [m.machine_id, m]));
  for (const mesh of meshes) {
    mesh.userData.list = mesh.userData.list.map((m) => byId[m.machine_id] || m);
    mesh.userData.list.forEach((m, i) => mesh.setColorAt(i, col.set(colorOf(m))));
    mesh.instanceColor.needsUpdate = true;
  }
  requestDraw();
}

function plan2d(wrap, d, colorOf, root) {
  const W = d.layout.width_m, D = d.layout.depth_m;
  wrap.style.background = "var(--surface-2)";
  wrap.innerHTML = `<svg viewBox="-2 -4 ${W + 4} ${D + 6}" style="width:100%;height:100%" role="img" aria-label="2D factory plan">
    <rect x="0" y="0" width="${W}" height="${D}" fill="var(--surface)" stroke="var(--border-strong)" stroke-width=".2"/>
    ${d.zones.map((z) => `<rect x="${z.x0}" y="${z.z0}" width="${z.x1 - z.x0}" height="${z.z1 - z.z0}" fill="${MACHINE_TYPES[z.zone_code]?.color}" fill-opacity=".1" stroke="${MACHINE_TYPES[z.zone_code]?.color}" stroke-width=".15" rx=".4"/>
      <text x="${z.x0}" y="${z.z0 - .8}" font-size="1.4" fill="var(--text-2)">${esc(z.machine_type)} · ${z.count}</text>`).join("")}
    ${d.machines.map((m) => { const [w, , dep] = DIMS[m.model] || [2, 1, 2]; return `<g class="m2d" data-id="${m.machine_id}" style="cursor:pointer">
      <rect x="${m.x_m - w / 2}" y="${m.z_m - dep / 2}" width="${w}" height="${dep}" rx=".3" fill="${colorOf(m)}" stroke="var(--surface)" stroke-width=".2"><title>${esc(m.machine_name)}</title></rect>
      ${m.risk?.task_kind ? `<circle cx="${m.x_m + w / 2}" cy="${m.z_m - dep / 2}" r=".55" fill="${m.risk.task_kind === "maintenance" ? css("--critical") : css("--warning")}" stroke="#fff" stroke-width=".15"/>` : ""}
      <text x="${m.x_m}" y="${m.z_m + dep / 2 + 1.3}" font-size="1" text-anchor="middle" fill="var(--text-2)">${esc(m.machine_name.replace(/^(\w)\w+ (\w)\w+ /, "$1$2 "))}</text></g>`; }).join("")}
  </svg><div class="scene-disclaimer" style="color:var(--text-3)">${esc(d.disclaimer)}</div>`;
  wrap.querySelectorAll(".m2d").forEach((g) => g.onclick = () => selectMachine(root, d, d.machines.find((m) => m.machine_id === Number(g.dataset.id)), true));
}

function selectMachine(root, d, m, announce) {
  if (announce && getCtx().machine !== m.machine_id) setCtx({ machine: m.machine_id });
  if (ctx3?.selBox) {
    const [w, h, dep] = DIMS[m.model] || [2, 1.5, 2];
    ctx3.selBox.scale.set(w + .5, h + .5, dep + .5); ctx3.selBox.position.set(m.x_m, (h + .5) / 2, m.z_m); ctx3.selBox.visible = true; ctx3.requestDraw();
  }
  root.querySelectorAll(".m2d rect").forEach((r) => r.setAttribute("stroke", "var(--surface)"));
  root.querySelector(`.m2d[data-id="${m.machine_id}"] rect`)?.setAttribute("stroke", "var(--text)");
  const box = root.querySelector("#f-sel .panel-body");
  box.innerHTML = `<h4>${esc(m.machine_name)} <span class="muted">#${m.machine_id}</span></h4>
    <p class="hint" style="margin:2px 0 8px">${esc(m.machine_type)} · ${m.age_years} years</p>
    <dl class="kv"><dt>Risk score</dt><dd>${m.risk ? `${m.risk.score.toFixed(1)} ${bandChip(m.risk.band)}` : "n/a"}</dd>
      <dt>Task today</dt><dd>${m.risk?.task_kind ? `<span class="chip ${m.risk.task_kind}">${m.risk.task_kind}</span>` : "none"}</dd>
      <dt>Rules breached</dt><dd>${m.risk?.breaches?.join(", ") || "none"}</dd>
      ${d.scenario_id ? `<dt>Simulated state</dt><dd>${esc(m.sim_state || "—")} <span class="hint">at ${esc(d.state_ts || "")}</span></dd>` : ""}
      <dt>Bay position</dt><dd>${m.x_m} m, ${m.z_m} m <span class="hint">(configured)</span></dd></dl>
    <div class="detail-links" style="margin-top:10px"><a class="btn small primary" href="#/machine/${m.machine_id}">Machine page</a>
      <a class="btn small" href="#/machine/${m.machine_id}/sensors">Sensors</a><a class="btn small" href="#/machine/${m.machine_id}/risk">Risk</a>
      <a class="btn small" href="#/machine/${m.machine_id}/states">States</a>
      <a class="btn small" href="#/work-orders/new/${m.machine_id}">Create work order</a></div>
    <p class="hint">Selecting here also selects the machine in the context bar for every other module.</p>`;
  if (announce) toast(`${m.machine_name} selected`);
}
