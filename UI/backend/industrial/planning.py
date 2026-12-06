"""
Maintenance planning calendar and technician scheduling.

Planned work is stored in maintenance_plan (schema v4), a local planning
layer kept SEPARATE from work_order, whose form and status triggers are
assigned to teammates (backlog T-14, T-18). Integration notes are in
docs/industrial-intelligence/integration.md.

Calendar sources, never mixed silently:
  * recorded maintenance and failures (historical_source; timestamps only,
    shown as markers because the source has no durations)
  * tasks the original rule model raises each morning (derived)
  * maintenance plans (user_entered)
  * simulated maintenance / inspection stops of the selected scenario
"""
import re
from datetime import date, datetime, timedelta

import predictive

from .common import BadRequest, NotFound, rows, one, meta, int_arg, as_of_from, machine_or_404, has_table
from .generator import DEFAULT_SHIFTS, _hhmm

SPECIALTY_OF_COMPONENT = {"comp1": "Electrical", "comp2": "Mechanical", "comp3": "Hydraulics", "comp4": "Vibration analysis"}
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?$")


def _dates(query):
    try:
        f = date.fromisoformat(query.get("from") or "")
        t = date.fromisoformat(query.get("to") or "")
    except ValueError:
        raise BadRequest("from and to (YYYY-MM-DD) are required")
    if t < f:
        raise BadRequest("to must be on or after from")
    if (t - f).days > 62:
        raise BadRequest("the calendar loads at most 62 days at a time")
    return f, t


def api_calendar(conn, query: dict) -> dict:
    as_of = as_of_from(query)
    f, t = _dates(query)
    lo, hi = f"{f} 00:00:00", f"{t} 23:59:59"
    plant = int_arg(query, "plant", None, 1, 10_000)
    tech = int_arg(query, "technician", None, 1, 10_000)
    sid = int_arg(query, "scenario")
    p = {"lo": lo, "hi": hi, "plant": plant, "as_of": as_of, "tech": tech}
    scope = "(SELECT machine_id FROM machine WHERE :plant IS NULL OR plant_id = :plant)"
    names = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT machine_id, machine_name, plant_id FROM machine")}
    events = []
    if not tech:
        for r in rows(conn, f"""SELECT x.maintenance_event_id, x.machine_id, x.ts, x.component_code,
                EXISTS (SELECT 1 FROM failure_event f WHERE f.machine_id = x.machine_id AND f.ts = x.ts
                        AND f.component_code = x.component_code) AS corrective
            FROM maintenance_event x WHERE x.machine_id IN {scope} AND x.ts BETWEEN :lo AND :hi AND x.ts <= :as_of""", p):
            events.append({"id": f"m{r['maintenance_event_id']}", "kind": "recorded_maintenance", "start": r["ts"],
                           "title": f"{names[r['machine_id']][0]} · {'corrective' if r['corrective'] else 'scheduled'} {r['component_code']}",
                           "machine_id": r["machine_id"], "provenance": "historical_source",
                           "note": "Recorded timestamp only; duration not recorded"})
        for r in rows(conn, f"""SELECT failure_event_id, machine_id, ts, component_code FROM failure_event
                                WHERE machine_id IN {scope} AND ts BETWEEN :lo AND :hi AND ts <= :as_of""", p):
            events.append({"id": f"f{r['failure_event_id']}", "kind": "recorded_failure", "start": r["ts"],
                           "title": f"{names[r['machine_id']][0]} · failure {r['component_code']}",
                           "machine_id": r["machine_id"], "provenance": "historical_source"})
        # Daily rule-model tasks for mornings up to as_of (never after it).
        from .risk import risk_frame
        d0, d1 = max(f, date(2015, 1, 9)), min(t, date.fromisoformat(as_of[:10]))
        if d0 <= d1:
            for (mid, d), r in risk_frame(conn, d0, d1)["frame"].items():
                if r["task_kind"] and (plant is None or names[mid][1] == plant):
                    events.append({"id": f"t{mid}-{d}", "kind": f"task_{r['task_kind']}", "start": f"{d} 06:00:00",
                                   "allDay": True, "title": f"{names[mid][0]} · {r['task_kind']} due",
                                   "machine_id": mid, "provenance": "derived",
                                   "note": f"Rule breach on {', '.join(r['breaches'])} at the 06:00 reading"})
    if has_table(conn, "maintenance_plan"):
        for r in rows(conn, f"""SELECT mp.*, t.full_name AS technician FROM maintenance_plan mp
                LEFT JOIN technician t ON t.technician_id = mp.technician_id
                WHERE mp.machine_id IN {scope} AND mp.planned_end >= :lo AND mp.planned_start <= :hi
                AND (:tech IS NULL OR mp.technician_id = :tech)""", p):
            overdue = r["status"] == "planned" and r["planned_end"] < as_of
            events.append({"id": f"p{r['plan_id']}", "kind": "plan", "start": r["planned_start"], "end": r["planned_end"],
                           "title": f"{names[r['machine_id']][0]} · {r['title']}", "machine_id": r["machine_id"],
                           "plan_id": r["plan_id"], "status": "overdue" if overdue else r["status"],
                           "technician": r["technician"], "provenance": r["provenance"], "plan_type": r["plan_type"]})
    if sid:
        for r in rows(conn, f"""SELECT e.episode_id, e.machine_id, e.kind, e.start_ts, e.end_ts, e.component_code,
                                       t.full_name AS technician
                FROM stop_episode e LEFT JOIN technician t ON t.technician_id = e.technician_id
                WHERE e.scenario_id = :sid AND e.machine_id IN {scope} AND e.kind IN ('MAINTENANCE', 'INSPECTION')
                  AND e.end_ts >= :lo AND e.start_ts <= :hi AND (:tech IS NULL OR e.technician_id = :tech)""",
                      {**p, "sid": sid}):
            events.append({"id": f"s{r['episode_id']}", "kind": f"simulated_{r['kind'].lower()}", "start": r["start_ts"],
                           "end": r["end_ts"], "episode_id": r["episode_id"],
                           "title": f"{names[r['machine_id']][0]} · {r['kind'].lower()} (simulated)",
                           "machine_id": r["machine_id"], "technician": r["technician"], "provenance": "simulated"})
    return {**meta(as_of, ("historical_source", "derived", "user_entered") + (("simulated",) if sid else ())),
            "from": f.isoformat(), "to": t.isoformat(), "events": events}


def _staff(conn):
    out = {}
    for r in rows(conn, """SELECT t.technician_id, t.full_name, t.specialty, t.is_active, a.plant_id, a.is_home_plant, p.city
                           FROM technician t LEFT JOIN technician_assignment a ON a.technician_id = t.technician_id
                           LEFT JOIN plant p ON p.plant_id = a.plant_id ORDER BY t.technician_id, a.plant_id"""):
        t = out.setdefault(r["technician_id"], {"technician_id": r["technician_id"], "full_name": r["full_name"],
                                                "specialty": r["specialty"], "is_active": r["is_active"], "plants": []})
        if r["plant_id"]:
            t["plants"].append({"plant_id": r["plant_id"], "city": r["city"], "home": bool(r["is_home_plant"])})
    return out


def api_technicians(conn, query: dict) -> dict:
    as_of = as_of_from(query)
    f, t = _dates(query) if query.get("from") else (date.fromisoformat(as_of[:10]) - timedelta(days=6),
                                                    date.fromisoformat(as_of[:10]) + timedelta(days=7))
    lo, hi = f"{f} 00:00:00", f"{t} 23:59:59"
    staff = _staff(conn)
    sid = int_arg(query, "scenario")
    for tid, s in staff.items():
        plans = rows(conn, """SELECT plan_id, machine_id, planned_start, planned_end, status, title FROM maintenance_plan
                              WHERE technician_id = ? AND status <> 'cancelled' AND planned_end >= ? AND planned_start <= ?
                              ORDER BY planned_start""", (tid, lo, hi)) if has_table(conn, "maintenance_plan") else []
        s["planned_hours"] = round(sum((datetime.fromisoformat(p["planned_end"]) - datetime.fromisoformat(p["planned_start"])).total_seconds()
                                       for p in plans) / 3600, 2)
        s["plans"] = plans
        conflicts = []
        for i, a in enumerate(plans):
            for b in plans[i + 1:]:
                if a["planned_start"] < b["planned_end"] and b["planned_start"] < a["planned_end"]:
                    conflicts.append([a["plan_id"], b["plan_id"]])
        s["conflicts"] = conflicts
        if sid:
            r = one(conn, """SELECT COUNT(DISTINCT e.episode_id) AS jobs, COALESCE(SUM(a.duration_s), 0) / 3600.0 AS hours
                             FROM stop_episode e JOIN activity_interval a ON a.episode_id = e.episode_id
                             WHERE e.scenario_id = ? AND e.technician_id = ? AND a.activity_code = 'REPAIR_ACTIVE'
                               AND a.start_ts >= ? AND a.start_ts <= ?""", (sid, tid, lo, hi))
            s["simulated_jobs"], s["simulated_repair_hours"] = r["jobs"], round(r["hours"], 2)
    return {**meta(as_of, ("historical_source", "user_entered") + (("simulated",) if sid else ())),
            "from": f.isoformat(), "to": t.isoformat(), "technicians": list(staff.values()),
            "availability_note": "Technician availability (rosters, leave) is not in the database; only coverage and booked plans are shown."}


def suggest(conn, machine_id: int, component=None, start=None, end=None) -> list:
    """Technicians for a machine, in the original check-in's order: specialty match, then home plant.
    Technicians who do not cover the plant are listed last as fallbacks."""
    m = machine_or_404(conn, machine_id)
    spec = SPECIALTY_OF_COMPONENT.get(component)
    out = []
    for t in _staff(conn).values():
        if not t["is_active"]:
            continue
        cover = next((p for p in t["plants"] if p["plant_id"] == m["plant_id"]), None)
        busy = []
        if start and end and has_table(conn, "maintenance_plan"):
            busy = rows(conn, """SELECT plan_id, title, planned_start, planned_end FROM maintenance_plan
                                 WHERE technician_id = ? AND status = 'planned' AND planned_start < ? AND planned_end > ?""",
                        (t["technician_id"], end, start))
        out.append({"technician_id": t["technician_id"], "full_name": t["full_name"], "specialty": t["specialty"],
                    "covers_plant": cover is not None, "home_plant": bool(cover and cover["home"]),
                    "specialty_match": spec is not None and t["specialty"] == spec, "conflicts": busy})
    out.sort(key=lambda x: (not x["covers_plant"], not x["specialty_match"], not x["home_plant"], bool(x["conflicts"]), x["full_name"]))
    return out


def api_suggest(conn, query: dict) -> dict:
    mid = int_arg(query, "machine")
    if not mid:
        raise BadRequest("machine is required")
    comp = query.get("component") or None
    if comp and comp not in SPECIALTY_OF_COMPONENT:
        raise BadRequest("component must be comp1..comp4")
    start, end = _ts_or_none(query.get("start")), _ts_or_none(query.get("end"))
    return {"machine_id": mid, "component": comp, "required_specialty": SPECIALTY_OF_COMPONENT.get(comp),
            "candidates": suggest(conn, mid, comp, start, end)}


def _ts_or_none(v):
    if not v:
        return None
    if not TS_RE.match(str(v)):
        raise BadRequest(f"bad timestamp {v!r}: use YYYY-MM-DD HH:MM")
    return datetime.fromisoformat(str(v).replace("T", " ")).strftime("%Y-%m-%d %H:%M:%S")


def _validate_plan(conn, body, plan_id=None):
    errors, warnings = [], []
    mid = body.get("machine_id")
    if not isinstance(mid, int):
        raise BadRequest("machine_id (integer) is required")
    m = machine_or_404(conn, mid)
    ptype = body.get("plan_type")
    if ptype not in ("preventive", "inspection", "corrective"):
        raise BadRequest("plan_type must be preventive, inspection or corrective")
    comp = body.get("component_code") or None
    if comp and comp not in SPECIALTY_OF_COMPONENT:
        raise BadRequest("component_code must be comp1..comp4")
    title = str(body.get("title") or "").strip()
    if not 1 <= len(title) <= 200:
        raise BadRequest("title is required (at most 200 characters)")
    note = body.get("note")
    if note is not None and (not isinstance(note, str) or len(note) > 2000):
        raise BadRequest("note must be text up to 2000 characters")
    start, end = _ts_or_none(body.get("planned_start")), _ts_or_none(body.get("planned_end"))
    if not start or not end:
        raise BadRequest("planned_start and planned_end are required")
    if end <= start:
        raise BadRequest("planned_end must be after planned_start")
    if (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() > 72 * 3600:
        raise BadRequest("a plan can last at most 72 hours")
    if not "2015-01-01" <= start[:10] <= "2016-01-31":
        raise BadRequest("plans must fall in the data period (2015)")
    tid = body.get("technician_id")
    if tid is not None:
        if not isinstance(tid, int):
            raise BadRequest("technician_id must be an integer")
        t = one(conn, "SELECT technician_id, full_name, specialty, is_active FROM technician WHERE technician_id = ?", (tid,))
        if t is None:
            raise NotFound(f"technician {tid} not found")
        if not t["is_active"]:
            errors.append({"code": "technician_inactive", "message": f"{t['full_name']} is not active"})
        covers = conn.execute("SELECT 1 FROM technician_assignment WHERE technician_id = ? AND plant_id = ?",
                              (tid, m["plant_id"])).fetchone()
        if not covers:
            warnings.append({"code": "fallback_assignment",
                             "message": f"{t['full_name']} does not cover {m['city']}: fallback assignment"})
        need = SPECIALTY_OF_COMPONENT.get(comp)
        if need and t["specialty"] != need:
            warnings.append({"code": "specialty_mismatch",
                             "message": f"{comp} usually needs {need}; {t['full_name']} is {t['specialty']}"})
        clash = rows(conn, """SELECT plan_id, title, planned_start, planned_end FROM maintenance_plan
                              WHERE technician_id = ? AND status = 'planned' AND planned_start < ? AND planned_end > ?
                                AND (? IS NULL OR plan_id <> ?)""", (tid, end, start, plan_id, plan_id))
        for c in clash:
            errors.append({"code": "technician_double_booked",
                           "message": f"{t['full_name']} is already booked {c['planned_start'][:16]}–{c['planned_end'][11:16]} ({c['title']})",
                           "plan_id": c["plan_id"]})
    else:
        warnings.append({"code": "unassigned", "message": "No technician assigned yet"})
    mclash = rows(conn, """SELECT plan_id, title, planned_start, planned_end FROM maintenance_plan
                           WHERE machine_id = ? AND status = 'planned' AND planned_start < ? AND planned_end > ?
                             AND (? IS NULL OR plan_id <> ?)""", (mid, end, start, plan_id, plan_id))
    for c in mclash:
        errors.append({"code": "machine_conflict",
                       "message": f"{m['machine_name']} already has '{c['title']}' at {c['planned_start'][:16]}", "plan_id": c["plan_id"]})
    # Shift availability: compare with the default shift policy of the plant.
    shifts = DEFAULT_SHIFTS.get(str(m["plant_id"]), [])
    d = datetime.fromisoformat(start)
    smin = d.hour * 60 + d.minute
    in_shift = any(str(d.isoweekday()) in s["weekdays"] and _hhmm(s["start"]) <= smin < _hhmm(s["start"]) + s["minutes"]
                   for s in shifts) or any(
        str((d - timedelta(days=1)).isoweekday()) in s["weekdays"] and smin + 1440 < _hhmm(s["start"]) + s["minutes"]
        for s in shifts)
    if not in_shift:
        warnings.append({"code": "outside_shift", "message": "Starts outside the plant's default shift hours"})
    else:
        warnings.append({"code": "production_interrupted",
                         "message": "Starts inside a production shift: the stop will be an availability loss"})
    alert_id = body.get("alert_id")
    if alert_id is not None:
        if not isinstance(alert_id, int) or not conn.execute(
                "SELECT 1 FROM alert WHERE alert_id = ? AND machine_id = ?", (alert_id, mid)).fetchone():
            raise BadRequest("alert_id does not belong to this machine")
    return {"machine_id": mid, "technician_id": tid, "plan_type": ptype, "component_code": comp, "title": title,
            "note": note, "planned_start": start, "planned_end": end, "alert_id": alert_id}, errors, warnings


def api_validate_plan(conn, body: dict) -> dict:
    plan, errors, warnings = _validate_plan(conn, body, body.get("plan_id"))
    return {"valid": not errors, "errors": errors, "warnings": warnings, "plan": plan}


def api_create_plan(conn, body: dict) -> dict:
    plan, errors, warnings = _validate_plan(conn, body)
    if errors:
        raise BadRequest("; ".join(e["message"] for e in errors))
    with conn:
        cur = conn.execute("""INSERT INTO maintenance_plan (machine_id, technician_id, plan_type, component_code, title, note,
                                  planned_start, planned_end, alert_id, provenance, created_at)
                              VALUES (:machine_id, :technician_id, :plan_type, :component_code, :title, :note,
                                      :planned_start, :planned_end, :alert_id, 'user_entered', :now)""",
                           {**plan, "now": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
    return {"plan_id": cur.lastrowid, "warnings": warnings, "plan": plan}


def api_update_plan(conn, plan_id: int, body: dict) -> dict:
    cur = one(conn, "SELECT * FROM maintenance_plan WHERE plan_id = ?", (plan_id,))
    if cur is None:
        raise NotFound(f"plan {plan_id} not found")
    status = body.get("status", cur["status"])
    if status not in ("planned", "done", "cancelled"):
        raise BadRequest("status must be planned, done or cancelled")
    merged = {k: cur[k] for k in ("machine_id", "technician_id", "plan_type", "component_code", "title", "note",
                                  "planned_start", "planned_end", "alert_id")}
    for k in ("technician_id", "planned_start", "planned_end", "title", "note"):
        if k in body:
            merged[k] = body[k]
    warnings = []
    if status == "planned":
        plan, errors, warnings = _validate_plan(conn, merged, plan_id)
        if errors:
            raise BadRequest("; ".join(e["message"] for e in errors))
        merged.update(plan)
    with conn:
        conn.execute("""UPDATE maintenance_plan SET status = ?, technician_id = ?, planned_start = ?, planned_end = ?,
                        title = ?, note = ? WHERE plan_id = ?""",
                     (status, merged["technician_id"], merged["planned_start"], merged["planned_end"],
                      merged["title"], merged["note"], plan_id))
    return {"plan_id": plan_id, "status": status, "warnings": warnings}
