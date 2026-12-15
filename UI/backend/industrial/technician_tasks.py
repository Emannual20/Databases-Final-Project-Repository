"""
Personal daily check-in of a signed-in technician (group feedback, local proposal).

WHAT COUNTS AS "ASSIGNED"
The database records two assignments of work to a person, and only these are
used:
  * work_order.technician_id (official schema, Person 1; Q7 decides who may
    be assigned, Person 5's trigger decides the status moves);
  * maintenance_plan.technician_id (planning calendar of the extended
    application, migration 004; plan_type inspection / preventive /
    corrective), only rows entered by a user (provenance 'user_entered'),
    never simulated ones.
The daily check-in's "technician" (predictive.daily_report) is only a
SUGGESTION computed on the fly from technician_assignment (specialty first,
then home plant); nothing records that the suggested person accepted the
task. Treating suggestions as assignments would invent data, so this module
never does.

A check-in finding (inspection or maintenance) therefore becomes a
technician's task when an administrator raises a work order from its alert
and assigns them (T-18 workflow, Q7 enforced), or books an inspection or
maintenance plan for them on the planning calendar. No new table and no
change to the application database.

HISTORICAL DATE LOGIC (the report morning is <date> 06:00, data time):
  * listed only if requested_ts <= 06:00 and neither completed nor closed by then;
  * if the work order was planned AFTER that morning, the assignment is taken
    to date from the planning (the schema does not record when technician_id
    was set), so it is not shown earlier: never shows the future;
  * the status shown is the status on that morning, rebuilt from the
    timestamps; the current status is returned beside it.
  * the linked alert is described as of that morning (alerts.describe), and a
    check-in alert gets the 24 h / 7-day evidence of the morning it was raised.

Plans: listed when they overlap the selected calendar day (the 06:00 check-in
shows the day's schedule) and are not cancelled. A plan's status has no
timestamp, so a plan marked done is shown with its current status.

READ-ONLY: every function here runs on the read-only connection of a GET.
Access (app.py): GET /api/technician/check-in needs a signed-in technician
(own tasks only; another technician_id is refused with 403) or an
administrator (any technician). GET /api/technician/workload is
administrator only.
"""
import re
from datetime import date as Date

import predictive
from datetime import timedelta

from .common import BadRequest, NotFound, has_table, one, rows
from . import alerts as alert_info
from . import thresholds

READING_TIME = predictive.READING_TIME
ORIGIN_LABEL = {
    "reading": "Immediate telemetry alert (database trigger trg_telemetry_check_alert_rules)",
    "checkin": "Historical predictive alert (06:00 daily check-in)",
}
STATUS_ORDER = {"in_progress": 0, "waiting_parts": 1, "planned": 2, "requested": 3}


class Forbidden(Exception):
    """403: signed in, but not allowed to see or change this (another technician's tasks)."""


def report_day(value) -> Date:
    try:
        return predictive.parse_day(value)
    except ValueError as e:
        raise BadRequest(f"bad date {str(value)[:40]!r}: {e}")


def technician_or_404(conn, technician_id: int) -> dict:
    t = one(conn, "SELECT technician_id, full_name, specialty, is_active FROM technician WHERE technician_id = ?",
            (technician_id,))
    if t is None:
        raise NotFound(f"No technician exists with ID {technician_id}.")
    t["plants"] = rows(conn, """SELECT p.plant_id, p.city, a.is_home_plant FROM technician_assignment a
                                JOIN plant p ON p.plant_id = a.plant_id WHERE a.technician_id = ?
                                ORDER BY a.is_home_plant DESC, p.plant_id""", (technician_id,))
    return t


def requested_technician(req) -> int:
    """The technician whose tasks are asked for. A technician may only ask for their own."""
    raw = (req.query.get("technician_id") or "").strip()
    if raw and not re.fullmatch(r"\d{1,9}", raw):
        raise BadRequest(f"'{raw[:40]}' is not a technician id: it must be a whole number.")
    asked = int(raw) if raw else None
    if req.role == "technician":
        if asked is not None and asked != req.technician_id:
            raise Forbidden("You can only see your own assigned tasks.")
        return req.technician_id
    if req.role == "admin":
        if asked is None:
            raise BadRequest("Choose a technician (technician_id).")
        return asked
    raise Forbidden("Sign-in required.")          # never reached: app.py refuses anonymous calls first


def status_on(w: dict, ts: str) -> str:
    """The work order's status on that morning, rebuilt from its timestamps.
    waiting_parts has no timestamp: an order that is waiting now and was started by then is shown as waiting."""
    if w["closed_ts"] and w["closed_ts"] <= ts:
        return "closed"
    if w["completed_ts"] and w["completed_ts"] <= ts:
        return "done"
    if w["started_ts"] and w["started_ts"] <= ts:
        return "waiting_parts" if w["status"] == "waiting_parts" else "in_progress"
    if w["planned_ts"] and w["planned_ts"] <= ts:
        return "planned"
    return "requested"


ORDERS_SQL = """
SELECT w.work_order_id, w.status, w.title, w.description, w.request_source, w.alert_id, w.technician_note,
       w.requested_ts, w.planned_ts, w.started_ts, w.completed_ts, w.closed_ts,
       m.machine_id, m.machine_name, m.model, mt.name AS machine_type,
       p.plant_id, p.city AS plant_city,
       t.technician_id, t.full_name AS technician, t.specialty AS technician_specialty
FROM work_order w
JOIN machine m       ON m.machine_id = w.machine_id
JOIN machine_type mt ON mt.source_model = m.model
JOIN plant p         ON p.plant_id = m.plant_id
JOIN technician t    ON t.technician_id = w.technician_id
WHERE w.technician_id = :technician_id
  AND w.requested_ts <= :ts
  AND (w.planned_ts IS NULL OR w.planned_ts <= :ts)
  AND (w.completed_ts IS NULL OR w.completed_ts > :ts)
  AND (w.closed_ts IS NULL OR w.closed_ts > :ts)
ORDER BY w.requested_ts, w.work_order_id
"""


def _kind(conn, machine_id: int, metric: str | None, at_ts: str) -> str | None:
    """The check-in's own rule (predictive.py): maintenance = the matching error code in the 24 h before the
    alert, inspection = the drift alone. None when the sensor has no error mapping."""
    codes = predictive.SIGNALS.get(metric or "", {}).get("errors", ())
    if not codes:
        return None
    hit = conn.execute(f"""SELECT 1 FROM error_event WHERE machine_id = ? AND ts > datetime(?, '-24 hours') AND ts <= ?
                           AND error_code IN ({','.join('?' * len(codes))})""",
                       (machine_id, at_ts, at_ts, *codes)).fetchone()
    return "maintenance" if hit else "inspection"


def _alert(conn, alert_id: int, ts: str) -> dict | None:
    mode = "r.evaluation_mode" if alert_info.extension_rules.has_evaluation_mode(conn) else "NULL"
    found = rows(conn, alert_info.ALERT_SQL.format(mode=mode) + " AND a.alert_id = :alert_id",
                 {"as_of": ts, "plant": None, "machine": None, "origin": None, "rule": None, "alert_id": alert_id})
    if not found:
        return None                                   # raised after that morning: not shown (no future data)
    a = found[0]
    d = alert_info.describe(conn, a, ts)
    if d["active"]:
        d["status_on_day"] = "acknowledged" if a["acknowledged_ts"] and a["acknowledged_ts"] <= ts else "open"
    else:
        d["status_on_day"] = a["status"]
    d["source_label"] = ORIGIN_LABEL[d["origin"]]
    d["evidence"] = None
    if d["origin"] == "checkin":
        ev = thresholds.task_evidence(conn, a["machine_id"], a["metric"], a["triggered_ts"])
        d["evidence"] = ev if ev and ev.get("rule_code") == a["rule_code"] else None
    d["kind"] = _kind(conn, a["machine_id"], a["metric"], a["triggered_ts"])
    return d


def _action(kind: str | None, metric: str | None, component: str | None = None) -> list:
    """What to prepare, from the check-in's own sensor -> component table (predictive.SIGNALS)."""
    sig = predictive.SIGNALS.get(metric or "") or next(
        (x for x in predictive.SIGNALS.values() if component and x["component"] == component), None)
    if not sig:
        return []
    comp = sig["component"]
    if kind == "maintenance":
        return [f"Spare {comp}: replacement is likely", sig["tools"], "Plan a short machine stop with the line lead"]
    return [sig["tools"], f"Spare {comp} in the van, in case"]


def _common(w: dict) -> dict:
    return {
        "machine": {"machine_id": w["machine_id"], "machine_name": w["machine_name"], "model": w["model"],
                    "machine_type": w["machine_type"]},
        "plant": {"plant_id": w["plant_id"], "city": w["plant_city"]},
        "technician": {"technician_id": w["technician_id"], "name": w["technician"],
                       "specialty": w["technician_specialty"]},
    }


def task_from(conn, w: dict, ts: str) -> dict:
    alert = _alert(conn, w["alert_id"], ts) if w["alert_id"] is not None else None
    metric = alert["rule"]["metric"] if alert else None
    if alert:
        category, basis = alert["kind"] or "inspection", (
            "from the linked alert, by the check-in's rule: maintenance when the matching error code occurred "
            "in the 24 h before the alert, otherwise inspection")
    else:
        category, basis = "maintenance", "work order raised from an operator report (no alert)"
    on_day = status_on(w, ts)
    out = _common(w)
    out["technician"]["assigned_by"] = "work_order.technician_id"
    return out | {
        "task_type": "work_order", "task_key": f"wo-{w['work_order_id']}",
        "title": w["title"], "description": w["description"],
        "status_on_day": on_day, "current_status": w["status"], "changed_later": on_day != w["status"],
        "when": {"label": "Requested", "ts": w["requested_ts"]},
        "plan": None,
        "work_order": {k: w[k] for k in ("work_order_id", "title", "description", "request_source", "alert_id",
                                         "requested_ts", "planned_ts", "started_ts", "completed_ts", "closed_ts",
                                         "technician_note")}
                      | {"status_on_day": on_day, "current_status": w["status"],
                         "changed_later": on_day != w["status"]},
        "category": category,
        "category_basis": basis,
        "alert": alert,
        "required_action": _action(category, metric),
        "links": {"machine": f"#/machine/{w['machine_id']}", "sensors": f"#/machine/{w['machine_id']}/sensors",
                  "thresholds": f"#/machine/{w['machine_id']}/ranges",
                  "floor": f"#/site/{w['plant_id']}/machine/{w['machine_id']}",
                  "work_order": f"#/work-orders/{w['work_order_id']}"},
    }


PLANS_SQL = """
SELECT mp.plan_id, mp.plan_type, mp.component_code, mp.title, mp.note, mp.planned_start, mp.planned_end,
       mp.status, mp.alert_id,
       m.machine_id, m.machine_name, m.model, mt.name AS machine_type,
       p.plant_id, p.city AS plant_city,
       t.technician_id, t.full_name AS technician, t.specialty AS technician_specialty,
       EXISTS (SELECT 1 FROM technician_assignment a WHERE a.technician_id = mp.technician_id
               AND a.plant_id = m.plant_id) AS q7_covered
FROM maintenance_plan mp
JOIN machine m       ON m.machine_id = mp.machine_id
JOIN machine_type mt ON mt.source_model = m.model
JOIN plant p         ON p.plant_id = m.plant_id
JOIN technician t    ON t.technician_id = mp.technician_id
WHERE mp.technician_id = :technician_id
  AND mp.provenance = 'user_entered'
  AND mp.status <> 'cancelled'
  AND mp.planned_start < :day_end AND mp.planned_end > :day_start
ORDER BY mp.planned_start, mp.plan_id
"""
PLAN_CATEGORY = {"inspection": "inspection", "preventive": "maintenance", "corrective": "maintenance"}


def plan_task(conn, r: dict, ts: str) -> dict:
    alert = _alert(conn, r["alert_id"], ts) if r["alert_id"] is not None else None
    category = PLAN_CATEGORY[r["plan_type"]]
    out = _common(r)
    out["technician"]["assigned_by"] = "maintenance_plan.technician_id"
    return out | {
        "task_type": "maintenance_plan", "task_key": f"plan-{r['plan_id']}",
        "title": r["title"], "description": r["note"],
        "status_on_day": r["status"], "current_status": r["status"], "changed_later": False,
        "when": {"label": "Planned", "ts": r["planned_start"], "end": r["planned_end"]},
        "work_order": None,
        "plan": {k: r[k] for k in ("plan_id", "plan_type", "component_code", "title", "note", "planned_start",
                                   "planned_end", "status", "alert_id")} | {"q7_covered": bool(r["q7_covered"])},
        "category": category,
        "category_basis": f"plan type '{r['plan_type']}' on the planning calendar",
        "alert": alert,
        "required_action": _action(category, alert["rule"]["metric"] if alert else None, r["component_code"]),
        "links": {"machine": f"#/machine/{r['machine_id']}", "sensors": f"#/machine/{r['machine_id']}/sensors",
                  "thresholds": f"#/machine/{r['machine_id']}/ranges",
                  "floor": f"#/site/{r['plant_id']}/machine/{r['machine_id']}",
                  "plan": "#/planning", "new_work_order": f"#/work-orders/new/{r['machine_id']}"},
    }


def tasks_for(conn, technician_id: int, day: Date) -> list:
    ts = predictive.as_of(day)
    tasks = [task_from(conn, w, ts) for w in rows(conn, ORDERS_SQL, {"technician_id": technician_id, "ts": ts})]
    if has_table(conn, "maintenance_plan"):
        day_start = f"{day.isoformat()} 00:00:00"
        day_end = f"{(day + timedelta(days=1)).isoformat()} 00:00:00"
        tasks += [plan_task(conn, r, ts) for r in rows(conn, PLANS_SQL, {"technician_id": technician_id,
                                                                         "day_start": day_start, "day_end": day_end})]
    tasks.sort(key=lambda t: (t["plant"]["plant_id"], t["category"] != "maintenance",
                              STATUS_ORDER.get(t["status_on_day"], 9), t["task_key"]))
    return tasks


def api_check_in(conn, req) -> dict:
    """GET /api/technician/check-in?date=YYYY-MM-DD[&technician_id=N]: the assigned work orders open that morning."""
    day = report_day(req.query.get("date"))
    tid = requested_technician(req)
    tech = technician_or_404(conn, tid)
    tasks = tasks_for(conn, tid, day)
    return {
        "date": day.isoformat(), "as_of": predictive.as_of(day),
        "technician": tech,
        "counts": {"tasks": len(tasks),
                   "maintenance": sum(t["category"] == "maintenance" for t in tasks),
                   "inspection": sum(t["category"] == "inspection" for t in tasks)},
        "tasks": tasks,
        "source": "Work orders assigned to this technician (work_order.technician_id) that are open at 06:00 of the "
                  "selected morning, and planning-calendar entries assigned to them (maintenance_plan.technician_id, "
                  "user-entered, not cancelled) on that day. Suggested technicians of the predictive check-in are "
                  "recommendations, not assignments, and are not listed here.",
    }


def api_workload(conn, req) -> dict:
    """GET /api/technician/workload?date=YYYY-MM-DD (administrator): every technician's open assigned work."""
    day = report_day(req.query.get("date"))
    ts = predictive.as_of(day)
    techs = rows(conn, "SELECT technician_id, full_name, specialty, is_active FROM technician ORDER BY technician_id")
    out = []
    for t in techs:
        tasks = tasks_for(conn, t["technician_id"], day)
        out.append(t | {"tasks": len(tasks),
                        "work_orders": sum(x["task_type"] == "work_order" for x in tasks),
                        "plans": sum(x["task_type"] == "maintenance_plan" for x in tasks),
                        "plants": [r["city"] for r in rows(conn, """SELECT p.city FROM technician_assignment a
                                   JOIN plant p ON p.plant_id = a.plant_id WHERE a.technician_id = ?
                                   ORDER BY a.is_home_plant DESC, p.plant_id""", (t["technician_id"],))]})
    return {"date": day.isoformat(), "as_of": ts, "technicians": out}
