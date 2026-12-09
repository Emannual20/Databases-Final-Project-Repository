// Predictive maintenance: the original 06:00 check-in (Rayan's rule model)
// presented as a work queue. Viewing is read-only: the stored tasks plus a
// preview of what the check would record. Recording is an explicit button.
import { getJSON, url } from "../api.js";
import { getCtx } from "../context.js";
import { loadReport, previewReport, recordReport, recordBarHTML, recordedText, taskCardHTML, bindCheckboxes } from "../tasks.js";
import { panel, esc, errorBlock, loadingBlock, kpi, provs, toast, empty } from "../components.js";
import { loadAlertRegister, loadRules } from "../alerts.js";

export async function render(root, { signal }) {
  const c = getCtx();
  root.innerHTML = `
    <div class="page-head"><div><div class="eyebrow">Predictive maintenance · original rule model</div><h1>Daily check-in · ${esc(c.day)}</h1>
      <p>At 06:00 the rule model compares each machine's last 24 hours with its own 7-day baseline. A drift beyond a rule threshold
      raises an <strong>inspection</strong>; a drift together with the matching error code raises <strong>maintenance</strong>.
      Opening this page never writes to the database.</p>
      <p class="hint">Two monitoring systems work side by side. <strong>Immediate condition monitoring</strong> (the database trigger, T-15)
      checks every single reading against the absolute limits and opens an immediate alert. <strong>Predictive maintenance</strong>
      (this check-in) looks at the 24-hour average against the 7-day baseline to find gradual wear. They answer different
      questions, so a spike without a trend, or a trend without a spike, is not a contradiction. Each system manages only its own records.
      When both flag the same machine and rule (VIB_BASELINE_30 is evaluated by both), each keeps its own alert: one active alert
      per machine, rule and source, never two from the same source.</p></div>
      <div class="panel-tools"><a class="btn small" href="#/risk">Risk ranking →</a><a class="btn small" href="#/planning">Plan the work →</a></div></div>
    <div id="pd-kpis" class="kpis">${loadingBlock(90)}</div>
    <div id="pd-rec"></div>
    <div class="grid g2">
      ${panel({ id: "pd-m", title: "Maintenance", sub: "drift + matching error", provenance: ["derived"], body: loadingBlock(200) })}
      ${panel({ id: "pd-i", title: "Inspection", sub: "drift only", provenance: ["derived"], body: loadingBlock(200) })}
    </div>
    ${panel({ id: "pd-rules", title: "Rules in force", sub: "alert_rule: every row, which system applies it and how it is calculated", provenance: ["historical_source"], body: loadingBlock(160) })}
    ${panel({ id: "pd-alerts", title: "Recorded alerts", sub: "alert table · immediate alerts (database trigger) and check-in tasks · administrators manage immediate alerts here",
              provenance: ["derived"], body: loadingBlock(160) })}`;
  const load = async () => {
    let rep, prev, risk;
    try {
      [rep, prev, risk] = await Promise.all([loadReport(c.day), previewReport(c.day).catch(() => null),
        getJSON(url("/api/risk/overview", { as_of: c.day }), { signal })]);
    } catch (e) { if (!signal.aborted) root.querySelector("#pd-kpis").innerHTML = errorBlock(e); return; }
    if (signal.aborted) return;
    const tasks = rep.tasks.filter((t) => !c.plant || t.plant.plant_id === c.plant);
    root.querySelector("#pd-kpis").innerHTML = [
      kpi({ label: "Open tasks", value: rep.counts.pending, provenance: "derived" }),
      kpi({ label: "Maintenance", value: rep.counts.maintenance, provenance: "derived", cls: rep.counts.maintenance ? "alert" : "" }),
      kpi({ label: "Inspection", value: rep.counts.inspection, provenance: "derived", cls: rep.counts.inspection ? "warn" : "" }),
      kpi({ label: "Inspected", value: rep.counts.inspected, provenance: "user_entered" }),
      kpi({ label: "Closed automatically", value: rep.counts.closed_automatically, provenance: "derived", sub: "component replaced or readings normal" }),
      kpi({ label: "Findings at 06:00", value: prev?.findings ?? "—", provenance: "derived", sub: "preview, nothing written" }),
      kpi({ label: "Immediate alerts active", value: prev?.immediate_alerts_active_not_managed_here ?? "—", provenance: "derived",
            cls: prev?.immediate_alerts_active_not_managed_here ? "warn" : "",
            sub: "database trigger · managed in Recorded alerts", title: "Single readings that breached a rule (T-15 trigger). Not check-in tasks; Record tasks never closes them." }),
    ].join("");
    root.querySelector("#pd-rec").innerHTML = recordBarHTML(prev);
    const rec = root.querySelector("#record-tasks");
    if (rec) rec.onclick = async () => {
      rec.disabled = true;
      try { const r = await recordReport(c.day); toast(recordedText(r.generated)); } catch (e) { toast(`Could not record: ${e.message}`, true); }
      load();
    };
    const list = (kind) => {
      const ts = tasks.filter((t) => t.kind === kind);
      return ts.length ? `<ul class="tasks" style="list-style:none;padding:0;margin:0">${ts.map((t) => taskCardHTML(t)).join("")}</ul>` : empty(`No ${kind} task`, c.plant ? "for this factory" : "");
    };
    const mBox = root.querySelector("#pd-m .panel-body"), iBox = root.querySelector("#pd-i .panel-body");
    mBox.innerHTML = list("maintenance");
    iBox.innerHTML = list("inspection");
    bindCheckboxes(mBox, c.day, load);
    bindCheckboxes(iBox, c.day, load);
    const rulesBox = root.querySelector("#pd-rules .panel-body");
    await loadRules(rulesBox, { signal });
    if (signal.aborted) return;
    rulesBox.insertAdjacentHTML("beforeend", `
      <p class="hint" style="margin-top:6px">Each machine has its own boundary because the baseline is its own 7-day average: open a machine's
      <a href="#/machine/${c.machine}/ranges">Sensor Operating Ranges &amp; Anomaly Thresholds</a>.</p>
      <p class="hint" style="margin-top:8px">${provs(risk.provenance)} Recorded task states come from the alert table; the preview reruns the original
      <code>predictive.detect</code> logic in read-only mode.</p>`);
    await loadAlertRegister(root.querySelector("#pd-alerts .panel-body"), { day: c.day, plant: c.plant || null, signal });
  };
  await load();
}
