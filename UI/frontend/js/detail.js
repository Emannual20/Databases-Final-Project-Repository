// Full information about one machine. Used by the floor view (side panel)
// and by the report view (right column).
import { getJSON } from "./api.js";
import { esc, fmt, table, loading, errorBox, MACHINE_TYPES } from "./ui.js";
import { getDay } from "./state.js";

export async function loadMachineInto(el, machineId) {
  el.innerHTML = loading;
  try {
    // as_of: statistics only use data up to the selected morning (no future data).
    const d = await getJSON(`/api/machines/${machineId}?as_of=${encodeURIComponent(getDay())}`);
    el.innerHTML = machineDetailHTML(d);
  } catch (e) {
    el.innerHTML = errorBox(e);
  }
}

export function machineDetailHTML(d) {
  const m = d.machine, t = d.telemetry;
  const color = MACHINE_TYPES[m.model]?.color ?? "#888";
  return `
    <h2 class="detail-title"><span class="swatch" style="background:${color}"></span>${esc(m.machine_name)}</h2>
    <p class="hint">${esc(m.plant_city)} · machine #${m.machine_id}${d.as_of ? ` · data up to ${esc(d.as_of)}` : ""}</p>
    <div class="detail-links">
      <a class="btn small" href="#/machine/${m.machine_id}">Full machine page</a>
      <a class="btn small" href="#/machine/${m.machine_id}/sensors">Sensor charts</a>
      <a class="btn small" href="#/machine/${m.machine_id}/lifecycle">Lifecycle</a>
      <a class="btn small" href="#/machine/${m.machine_id}/risk">Risk</a>
      <a class="btn small" href="#/machine/${m.machine_id}/states">States &amp; OEE</a>
      <a class="btn small" href="#/work-orders/new/${m.machine_id}">Create work order</a>
    </div>

    <h3>Machine</h3>
    ${table(["Field", "Value"], [
      ["Machine ID", m.machine_id],
      ["Type", `${m.machine_type} (${m.model})`],
      ["Description", m.machine_type_description],
      ["Age (years)", m.age_years],
      ["Plant", `${m.plant_city}, ${m.plant_state}`],
    ])}

    <h3>Telemetry — ${t.readings} readings</h3>
    <p class="hint">${esc(t.first_ts)} → ${esc(t.last_ts)}</p>
    ${table(["Metric", "Min", "Average", "Max", "Latest"],
      Object.entries(t.metrics).map(([k, s]) => [k, fmt(s.min), fmt(s.avg), fmt(s.max), fmt(s.latest)]))}

    <h3>Errors — ${d.errors.total} total</h3>
    ${table(["Error code", "Count", "Last seen"], d.errors.by_code.map((e) => [e.error_code, e.count, e.last_ts]))}

    <h3>Failures — ${d.failures.total} total</h3>
    ${table(["Component", "Count", "Last failure"], d.failures.by_component.map((f) => [f.component_code, f.count, f.last_ts]))}

    <h3>Maintenance — ${d.maintenance.total} total</h3>
    ${table(["Component", "Count", "Last maintenance"], d.maintenance.by_component.map((x) => [x.component_code, x.count, x.last_ts]))}

    <h3>Alerts &amp; work orders</h3>
    ${table(["", "Total", "Active / open"], [
      ["Alerts", d.alerts.total, d.alerts.active],
      ...(d.alerts.active_immediate != null ? [
        ["· immediate telemetry alerts (active)", "", d.alerts.active_immediate],
        ["· historical predictive alerts (active)", "", d.alerts.active_checkin]] : []),
      ["Work orders", d.work_orders.total, d.work_orders.open],
    ])}
    ${d.alerts.active ? `<p class="hint">One machine, ${d.alerts.active} active alert record${d.alerts.active === 1 ? "" : "s"}: the two systems may each record
      one for the same rule. <a href="#/machine/${d.machine.machine_id}">See them in the machine's alert register →</a></p>` : ""}
    <p class="hint"><a href="#/work-orders">All work orders →</a> · a recommendation never creates a work order by itself.</p>

    <h3>Most recent events</h3>
    ${table(["When", "Kind", "Detail"], d.recent_events.map((e) => [e.ts, e.kind, e.detail]))}
  `;
}
