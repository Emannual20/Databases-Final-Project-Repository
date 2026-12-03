// "View": the original three-column list. Sites | Machines | Machine details.
import { getJSON } from "../api.js";
import { esc, errorBox, MACHINE_TYPES } from "../ui.js";
import { loadMachineInto } from "../detail.js";

export async function renderList(root) {
  root.innerHTML = `
    <div class="page-bar">
      <a href="#/" class="btn">← All sites</a>
      <h2>View</h2>
    </div>
    <div class="list-view">
      <section class="column">
        <h3>Sites</h3>
        <ul id="r-plants" class="list"><li class="hint">Loading…</li></ul>
      </section>
      <section class="column">
        <h3 id="r-machines-title">Machines</h3>
        <ul id="r-machines" class="list"><li class="hint">Select a site</li></ul>
      </section>
      <section class="column">
        <div id="r-detail"><p class="hint">Select a machine</p></div>
      </section>
    </div>`;

  const plantsUl = root.querySelector("#r-plants");
  const machinesUl = root.querySelector("#r-machines");
  const detail = root.querySelector("#r-detail");

  const setActive = (ul, li) => {
    ul.querySelectorAll("li").forEach((x) => x.classList.remove("active"));
    li.classList.add("active");
  };

  async function loadMachines(plantId) {
    machinesUl.innerHTML = `<li class="hint">Loading…</li>`;
    detail.innerHTML = `<p class="hint">Select a machine</p>`;
    try {
      const plant = await getJSON(`/api/plants/${plantId}/machines`);
      root.querySelector("#r-machines-title").textContent = `Machines in ${plant.city}`;
      machinesUl.innerHTML = "";
      for (const m of plant.machines) {
        const li = document.createElement("li");
        const color = MACHINE_TYPES[m.model]?.color ?? "#888";
        li.innerHTML = `<span class="swatch" style="background:${color}"></span>${esc(m.machine_name)}
          <small>#${m.machine_id} · ${esc(m.machine_type)} · ${m.age_years} yrs</small>`;
        li.onclick = () => { setActive(machinesUl, li); loadMachineInto(detail, m.machine_id); };
        machinesUl.appendChild(li);
      }
    } catch (e) {
      machinesUl.innerHTML = `<li>${errorBox(e)}</li>`;
    }
  }

  try {
    const plants = await getJSON("/api/plants");
    plantsUl.innerHTML = "";
    for (const p of plants) {
      const li = document.createElement("li");
      li.innerHTML = `${esc(p.city)} <small>${esc(p.state)} · ${p.machine_count} machines</small>`;
      li.onclick = () => { setActive(plantsUl, li); loadMachines(p.plant_id); };
      plantsUl.appendChild(li);
    }
  } catch (e) {
    plantsUl.innerHTML = `<li>${errorBox(e)}</li>`;
  }
}
