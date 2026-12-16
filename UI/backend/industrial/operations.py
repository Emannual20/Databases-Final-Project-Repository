"""
Machine-state timeline, downtime analysis, OEE and reliability for a
simulated operational scenario, plus the scenario API.

Aggregation happens in SQL: every primary-state row is CLIPPED to the
selected window with julianday arithmetic, so an interval that crosses the
window edge counts only its inside part. Rows never overlap (database
trigger), so summing clipped durations never double counts. Parts made in
a RUN row that crosses the window edge are pro-rated by the same fraction.

Shift policy: scheduled time = rows inside a shift (shift_code NOT NULL).
Excluded = scheduled rows whose state has in_planned_time = 0 (BREAK,
PLANNED_STOP). Stops outside the shift schedule (e.g. a repair at night in
a two-shift plant) are reported but are NOT availability losses.
"""
import json
import os
import re
from datetime import date, datetime, timedelta

from .common import (BadRequest, NotFound, rows, one, meta, int_arg, id_list, choice, as_of_from, period_from,
                     machine_or_404, scenario_from, report_day, has_table)
from . import oee_math as om
from . import generator

LOSS_STATES = ["SETUP", "CHANGEOVER", "FAULT", "MAINTENANCE", "INSPECTION", "IDLE", "UNKNOWN",
               "WAITING_FOR_PARTS", "WAITING_FOR_TECHNICIAN", "UNPLANNED_STOP"]
GROUPS = {
    "all": "'all'", "machine": "iv.machine_id", "plant": "iv.plant_id", "model": "iv.model",
    "day": "iv.shift_day", "week": "strftime('%Y-W%W', iv.shift_day)", "month": "substr(iv.shift_day, 1, 7)",
    "shift": "iv.shift_code",
}


def _filters(plant=None, model=None, machine_id=None, shift=None, machines=None):
    sql, p = [], {}
    if plant:
        sql.append("m.plant_id = :plant"); p["plant"] = plant
    if model:
        sql.append("m.model = :model"); p["model"] = model
    if machine_id:
        sql.append("s.machine_id = :mid"); p["mid"] = machine_id
    if machines:
        # one named placeholder per id; values are bound, never formatted into SQL
        names = []
        for i, x in enumerate(machines):
            p[f"m{i}"] = int(x)
            names.append(f":m{i}")
        sql.append(f"s.machine_id IN ({','.join(names)})")
    if shift:
        sql.append("s.shift_code = :shift"); p["shift"] = shift
    return (" AND " + " AND ".join(sql)) if sql else "", p


IV_CTE = """iv AS (
    SELECT s.interval_id, s.machine_id, m.plant_id, m.model, s.state_code, s.shift_day, s.shift_code,
           s.product_code, s.episode_id, s.duration_s,
           MAX(0.0, (julianday(MIN(s.end_ts, :to)) - julianday(MAX(s.start_ts, :from))) * 86400.0) AS clip_s
    FROM state_interval s JOIN machine m ON m.machine_id = s.machine_id
    WHERE s.scenario_id = :sid AND s.end_ts > :from AND s.start_ts < :to {filters})"""


def oee_breakdown(conn, sid: int, start: str, end: str, group_by="all", **flt) -> dict:
    """Per-group OEE (pooled inside each group) plus the pooled total."""
    if group_by not in GROUPS:
        raise BadRequest(f"group_by must be one of {', '.join(GROUPS)}")
    f_sql, p = _filters(**flt)
    p.update({"sid": sid, "from": start, "to": end})
    cte = IV_CTE.format(filters=f_sql)
    key = GROUPS[group_by]
    time_rows = rows(conn, f"""WITH {cte}
        SELECT {key} AS grp, iv.state_code, ms.in_planned_time,
               SUM(CASE WHEN iv.shift_code IS NOT NULL THEN iv.clip_s ELSE 0 END) AS in_shift_s,
               SUM(CASE WHEN iv.shift_code IS NULL THEN iv.clip_s ELSE 0 END) AS off_shift_s,
               COUNT(*) AS pieces
        FROM iv JOIN machine_state ms ON ms.state_code = iv.state_code
        GROUP BY grp, iv.state_code""", p)
    prod_rows = rows(conn, f"""WITH {cte}
        SELECT {key} AS grp, c.product_code, k.ideal_cycle_s,
               SUM(c.total_count * iv.clip_s / iv.duration_s) AS total,
               SUM(c.reject_count * iv.clip_s / iv.duration_s) AS reject
        FROM iv JOIN production_count c ON c.interval_id = iv.interval_id
        LEFT JOIN cycle_time_spec k ON k.scenario_id = :sid AND k.model = iv.model AND k.product_code = c.product_code
        WHERE iv.clip_s > 0 GROUP BY grp, c.product_code, k.ideal_cycle_s""", p)
    restarts = {r["grp"]: r["n"] for r in rows(conn, f"""WITH {cte},
        seq AS (SELECT iv.*, LAG(iv.state_code) OVER (PARTITION BY iv.machine_id ORDER BY iv.interval_id) AS prev FROM iv)
        SELECT {key.replace('iv.', 'seq.')} AS grp, COUNT(*) AS n FROM seq
        WHERE seq.state_code = 'RUN' AND seq.prev IN ('FAULT', 'MAINTENANCE', 'INSPECTION') AND seq.clip_s > 0
        GROUP BY grp""", p)}
    episodes = {r["grp"]: r for r in rows(conn, f"""
        SELECT {key.replace('iv.', 'x.')} AS grp,
               SUM(x.kind = 'FAULT') AS faults, SUM(x.kind = 'FAULT' AND x.anchor = 'historical_failure') AS failures,
               SUM(x.kind = 'MAINTENANCE') AS maintenance_events, SUM(x.kind = 'INSPECTION') AS inspections
        FROM (SELECT e.*, m.plant_id, m.model, e.machine_id AS machine_id, date(e.start_ts) AS shift_day,
                     NULL AS shift_code
              FROM stop_episode e JOIN machine m ON m.machine_id = e.machine_id
              WHERE e.scenario_id = :sid AND e.start_ts >= :from AND e.start_ts < :to
              {f_sql.replace('s.machine_id', 'e.machine_id').replace('s.shift_code = :shift', '1')}) x
        GROUP BY grp""", p)}

    groups = {}
    for r in time_rows:
        g = groups.setdefault(r["grp"], {"states": {}, "off_shift": {}, "lines": [], "scheduled": 0.0, "excluded": 0.0})
        g["states"][r["state_code"]] = r["in_shift_s"]
        if r["off_shift_s"]:
            g["off_shift"][r["state_code"]] = r["off_shift_s"]
        g["scheduled"] += r["in_shift_s"]
        if not r["in_planned_time"]:
            g["excluded"] += r["in_shift_s"]
    for r in prod_rows:
        g = groups.setdefault(r["grp"], {"states": {}, "off_shift": {}, "lines": [], "scheduled": 0.0, "excluded": 0.0})
        g["lines"].append(om.ProductionLine(r["ideal_cycle_s"], r["total"], r["reject"]))
        g.setdefault("products", []).append({"product_code": r["product_code"], "ideal_cycle_s": r["ideal_cycle_s"],
                                             "total": round(r["total"], 1), "reject": round(r["reject"], 1)})

    def finish(name, g):
        res = om.compute_oee(g["scheduled"], g["excluded"], g["states"].get("RUN", 0.0), g["lines"])
        d = res.as_dict()
        # Ratios above are computed from the unrounded sums. Pro-rated counts may legitimately be fractional, but
        # digits past the third decimal are only floating-point residue (92695.99996627068 -> 92696.0).
        for k in ("scheduled_s", "excluded_s", "planned_s", "run_s", "ideal_output_s",
                  "total_count", "good_count", "reject_count"):
            if isinstance(d.get(k), float):
                d[k] = round(d[k], 3)
        d["group"] = name
        d["losses_s"] = {s: round(g["states"].get(s, 0.0), 1) for s in LOSS_STATES if g["states"].get(s)}
        d["state_s"] = {s: round(v, 1) for s, v in g["states"].items()}
        d["off_shift_s"] = {s: round(v, 1) for s, v in g["off_shift"].items()}
        d["products"] = g.get("products", [])
        d["restarts"] = restarts.get(name, 0) if name != "__total__" else sum(restarts.values())
        ep = episodes.get(name) if name != "__total__" else None
        if name == "__total__":
            ep = {k: sum((e.get(k) or 0) for e in episodes.values()) for k in ("faults", "failures", "maintenance_events", "inspections")}
        d.update({k: (ep or {}).get(k) or 0 for k in ("faults", "failures", "maintenance_events", "inspections")})
        return d

    out = [finish(k, g) for k, g in sorted(groups.items(), key=lambda kv: (kv[0] is None, str(kv[0])))]
    tot = {"states": {}, "off_shift": {}, "lines": [], "scheduled": 0.0, "excluded": 0.0}
    for g in groups.values():
        for s, v in g["states"].items():
            tot["states"][s] = tot["states"].get(s, 0.0) + v
        for s, v in g["off_shift"].items():
            tot["off_shift"][s] = tot["off_shift"].get(s, 0.0) + v
        tot["lines"].extend(g["lines"])
        tot["scheduled"] += g["scheduled"]
        tot["excluded"] += g["excluded"]
        for pr in g.get("products", []):
            tot.setdefault("products", []).append(pr)
    total = finish("__total__", tot)
    if group_by in ("day", "week", "month", "shift"):
        out = [g for g in out if g["group"] is not None]   # stops outside the schedule have no shift
    return {"groups": out, "total": total}


def _label_groups(conn, group_by, groups):
    if group_by == "machine":
        names = {r[0]: r[1] for r in conn.execute("SELECT machine_id, machine_name FROM machine")}
        for g in groups:
            g["label"] = names.get(g["group"], str(g["group"]))
    elif group_by == "plant":
        names = {r[0]: r[1] for r in conn.execute("SELECT plant_id, city FROM plant")}
        for g in groups:
            g["label"] = names.get(g["group"], str(g["group"]))
    elif group_by == "model":
        names = {r[0]: r[1] for r in conn.execute("SELECT source_model, name FROM machine_type")}
        for g in groups:
            g["label"] = names.get(g["group"], str(g["group"]))
    else:
        for g in groups:
            g["label"] = str(g["group"]).title() if group_by == "shift" else str(g["group"])


def _window(conn, query, scenario):
    as_of = as_of_from(query)
    start, end = period_from({**query, "period": query.get("period") or "7d"}, as_of)
    s0, s1 = f"{scenario['start_day']} 00:00:00", (date.fromisoformat(scenario["end_day"]) + timedelta(days=1)).isoformat() + " 00:00:00"
    c0, c1 = max(start, s0), min(end, s1)
    if c0 >= c1:
        raise BadRequest(f"the selected window {start} – {end} does not overlap scenario "
                         f"{scenario['code']} ({scenario['start_day']} – {scenario['end_day']})")
    return as_of, c0, c1, (c0 != start or c1 != end)


def waterfall(total: dict) -> list:
    """Loss waterfall in hours: scheduled → planned → run → net → fully productive."""
    h = lambda s: round(s / 3600.0, 2)
    st = total["state_s"]
    steps = [("Scheduled time", h(total["scheduled_s"]), "total")]
    steps.append(("Breaks / planned stops", -h(total["excluded_s"]), "excluded"))
    steps.append(("Planned production time", h(total["planned_s"]), "subtotal"))
    for s in LOSS_STATES:
        if st.get(s):
            steps.append((f"{s.title().replace('_', ' ')} loss", -h(st[s]), "availability"))
    steps.append(("Run time", h(total["run_s"]), "subtotal"))
    if total["performance"] is not None:
        steps.append(("Speed loss", -h(total["run_s"] - total["ideal_output_s"]), "performance"))
        steps.append(("Net run time (ideal × total)", h(total["ideal_output_s"]), "subtotal"))
        if total["quality"] is not None:
            reject_time = total["ideal_output_s"] * (1 - total["quality"])
            steps.append(("Quality loss (rejects × ideal)", -h(reject_time), "quality"))
            steps.append(("Fully productive time", h(total["ideal_output_s"] - reject_time), "subtotal"))
    return [{"label": a, "hours": b, "kind": c} for a, b, c in steps]


def downtime_pareto(conn, sid, start, end, **flt) -> list:
    f_sql, p = _filters(**flt)
    p.update({"sid": sid, "from": start, "to": end})
    data = rows(conn, f"""WITH {IV_CTE.format(filters=f_sql)},
        c AS (
          SELECT CASE
                   WHEN iv.state_code = 'FAULT' AND e.anchor = 'historical_failure' THEN 'Fault · ' || e.component_code || ' failure'
                   WHEN iv.state_code = 'FAULT' THEN 'Fault · minor stoppage'
                   WHEN iv.state_code = 'MAINTENANCE' THEN 'Maintenance · ' || COALESCE(e.component_code, '?')
                   ELSE initcap END AS cause,
                 iv.clip_s
          FROM (SELECT iv.*, upper(substr(iv.state_code, 1, 1)) || lower(substr(iv.state_code, 2)) AS initcap FROM iv) iv
          LEFT JOIN stop_episode e ON e.episode_id = iv.episode_id
          JOIN machine_state ms ON ms.state_code = iv.state_code
          WHERE iv.shift_code IS NOT NULL AND ms.category IN ('availability_loss', 'unknown'))
        SELECT cause, ROUND(SUM(clip_s) / 3600.0, 2) AS hours,
               ROUND(100.0 * SUM(SUM(clip_s)) OVER (ORDER BY SUM(clip_s) DESC ROWS UNBOUNDED PRECEDING)
                     / SUM(SUM(clip_s)) OVER (), 1) AS cum_pct
        FROM c GROUP BY cause ORDER BY hours DESC""", p)
    return data


def oee_for(conn, sid, start, end, **flt) -> dict:
    return oee_breakdown(conn, sid, start, end, "all", **flt)["total"]


def oee_summary_for_dashboard(conn, sid, start, end, plant=None, model=None) -> dict:
    s = one(conn, "SELECT scenario_id, code, name, start_day, end_day, status FROM operational_scenario WHERE scenario_id = ?", (sid,))
    if s is None:
        raise NotFound(f"scenario {sid} not found")
    s0, s1 = f"{s['start_day']} 00:00:00", (date.fromisoformat(s["end_day"]) + timedelta(days=1)).isoformat() + " 00:00:00"
    c0, c1 = max(start, s0), min(end, s1)
    if c0 >= c1:
        return {"scenario": s, "available": False, "reason": "the dashboard period is outside the scenario dates"}
    br = oee_breakdown(conn, sid, c0, c1, "plant", plant=plant, model=model)
    _label_groups(conn, "plant", br["groups"])
    t = br["total"]
    return {"scenario": s, "available": True, "window": {"from": c0, "to": c1},
            "total": t, "by_plant": br["groups"],
            "downtime_h": {k: round(v / 3600.0, 1) for k, v in t["losses_s"].items()}}


# ---------------------------------------------------------------------
# API handlers
# ---------------------------------------------------------------------

def _flt_from(query):
    plant = int_arg(query, "plant", None, 1, 10_000)
    model = query.get("model") or None
    if model and not re.fullmatch(r"model\d{1,2}", model):
        raise BadRequest("model must look like model1")
    shift = query.get("shift") or None
    if shift and shift not in ("MORNING", "AFTERNOON", "NIGHT", "DAY"):
        raise BadRequest("shift must be MORNING, AFTERNOON, NIGHT or DAY")
    mid = int_arg(query, "machine", None, 1, 10_000_000)
    return {"plant": plant, "model": model, "shift": shift, "machine_id": mid}


def api_oee(conn, query: dict) -> dict:
    sc = scenario_from(conn, query, required=True)
    as_of, start, end, clipped = _window(conn, query, sc)
    flt = _flt_from(query)
    if flt["machine_id"]:
        machine_or_404(conn, flt["machine_id"])
    group_by = choice(query, "group_by", list(GROUPS), "plant")
    br = oee_breakdown(conn, sc["scenario_id"], start, end, group_by, **flt)
    _label_groups(conn, group_by, br["groups"])
    trend_by = "day" if (datetime.fromisoformat(end) - datetime.fromisoformat(start)).days <= 45 else "week"
    trend = oee_breakdown(conn, sc["scenario_id"], start, end, trend_by, **flt)["groups"]
    shifts = oee_breakdown(conn, sc["scenario_id"], start, end, "shift", **flt)["groups"]
    _label_groups(conn, "shift", shifts)
    t = br["total"]
    explain = {
        "planned_production_time": f"{t['scheduled_s'] / 60:.1f} min scheduled − {t['excluded_s'] / 60:.1f} min excluded = {t['planned_s'] / 60:.1f} min",
        "availability": (f"{t['run_s'] / 60:.1f} min run ÷ {t['planned_s'] / 60:.1f} min planned = {t['availability']:.4%}"
                         if t["availability"] is not None else "undefined"),
        "performance": (f"Σ(ideal cycle × count) {t['ideal_output_s'] / 60:.1f} min ÷ {t['run_s'] / 60:.1f} min run = {t['performance']:.4%}"
                        if t["performance"] is not None else "undefined"),
        "quality": (f"{t['good_count']:.0f} good ÷ {t['total_count']:.0f} total = {t['quality']:.4%}"
                    if t["quality"] is not None else "undefined"),
        "oee": (f"{t['availability']:.4f} × {t['performance']:.4f} × {t['quality']:.4f} = {t['oee']:.4%}"
                if t["oee"] is not None else "undefined"),
        "pooling": "Groups and totals sum times and counts first, then divide once (never an average of percentages).",
        "counts_at_edges": "Parts of a RUN interval that crosses the window edge are pro-rated by the time inside the window.",
    }
    return {**meta(as_of, ("simulated",)), "scenario": {k: sc[k] for k in ("scenario_id", "code", "name", "profile", "seed", "start_day", "end_day")},
            "from": start, "to": end, "window_clipped_to_scenario": clipped, "filters": flt, "group_by": group_by,
            "total": t, "groups": br["groups"], "trend_by": trend_by, "trend": trend, "shifts": shifts,
            "waterfall": waterfall(t), "pareto": downtime_pareto(conn, sc["scenario_id"], start, end, **flt),
            "explain": explain}


def api_states(conn, query: dict) -> dict:
    sc = scenario_from(conn, query, required=True)
    as_of, start, end, clipped = _window(conn, query, sc)
    ids = id_list(query, "machines", 12)
    if not ids:
        mid = int_arg(query, "machine")
        if not mid:
            raise BadRequest("machines=<id,...> or machine=<id> is required")
        ids = [mid]
    span_days = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 86400
    if span_days > (93 if len(ids) == 1 else 31):
        raise BadRequest("timeline window too long: at most 93 days for one machine, 31 days for several")
    machines = [machine_or_404(conn, i) for i in ids]
    p = {"sid": sc["scenario_id"], "from": start, "to": end}
    id_sql = ",".join(map(str, ids))
    intervals = rows(conn, f"""
        SELECT s.interval_id, s.machine_id, s.state_code, MAX(s.start_ts, :from) AS start_ts, MIN(s.end_ts, :to) AS end_ts,
               s.start_ts AS full_start, s.end_ts AS full_end, s.shift_day, s.shift_code, s.episode_id, s.product_code,
               c.total_count, c.reject_count
        FROM state_interval s LEFT JOIN production_count c ON c.interval_id = s.interval_id
        WHERE s.scenario_id = :sid AND s.machine_id IN ({id_sql}) AND s.end_ts > :from AND s.start_ts < :to
        ORDER BY s.machine_id, s.start_ts""", p)
    episodes = rows(conn, f"""
        SELECT e.episode_id, e.machine_id, e.kind, e.start_ts, e.end_ts, e.component_code, e.anchor, e.cause, e.planned,
               e.failure_event_id, e.maintenance_event_id, t.full_name AS technician
        FROM stop_episode e LEFT JOIN technician t ON t.technician_id = e.technician_id
        WHERE e.scenario_id = :sid AND e.machine_id IN ({id_sql}) AND e.end_ts > :from AND e.start_ts < :to
        ORDER BY e.start_ts""", p)
    markers = rows(conn, f"""
        SELECT 'failure' AS kind, machine_id, ts, component_code AS detail FROM failure_event
          WHERE machine_id IN ({id_sql}) AND ts >= :from AND ts < :to
        UNION ALL SELECT 'maintenance', machine_id, ts, component_code FROM maintenance_event
          WHERE machine_id IN ({id_sql}) AND ts >= :from AND ts < :to
        UNION ALL SELECT 'error', machine_id, ts, error_code FROM error_event
          WHERE machine_id IN ({id_sql}) AND ts >= :from AND ts < :to ORDER BY ts""", p)
    states = rows(conn, "SELECT * FROM machine_state ORDER BY sort_order")
    return {**meta(as_of, ("simulated", "historical_source")), "scenario": {"scenario_id": sc["scenario_id"], "code": sc["code"], "name": sc["name"]},
            "from": start, "to": end, "machines": machines, "intervals": intervals, "episodes": episodes,
            "markers": markers, "states": states,
            "marker_note": "Markers are the recorded source events (timestamps only)."}


def api_episode(conn, episode_id: int) -> dict:
    e = one(conn, """SELECT e.*, t.full_name AS technician, t.specialty AS technician_specialty,
                            s.code AS scenario_code, s.name AS scenario_name
                     FROM stop_episode e JOIN operational_scenario s ON s.scenario_id = e.scenario_id
                     LEFT JOIN technician t ON t.technician_id = e.technician_id WHERE e.episode_id = ?""", (episode_id,))
    if e is None:
        raise NotFound(f"episode {episode_id} not found")
    machine = machine_or_404(conn, e["machine_id"])
    acts = rows(conn, """SELECT a.activity_code, at.label, a.start_ts, a.end_ts, a.duration_s, t.full_name AS technician
                         FROM activity_interval a JOIN activity_type at ON at.activity_code = a.activity_code
                         LEFT JOIN technician t ON t.technician_id = a.technician_id
                         WHERE a.episode_id = ? ORDER BY a.start_ts""", (episode_id,))
    pieces = rows(conn, """SELECT s.state_code, s.start_ts, s.end_ts, s.duration_s, s.shift_day, s.shift_code,
                                  ms.in_planned_time
                           FROM state_interval s JOIN machine_state ms ON ms.state_code = s.state_code
                           WHERE s.scenario_id = ? AND s.machine_id = ? AND s.start_ts < ? AND s.end_ts > ?
                           ORDER BY s.start_ts""", (e["scenario_id"], e["machine_id"], e["end_ts"], e["start_ts"]))
    sum_act = lambda code: sum(a["duration_s"] for a in acts if a["activity_code"] == code) or 0
    episode_s = (datetime.fromisoformat(e["end_ts"]) - datetime.fromisoformat(e["start_ts"])).total_seconds()
    downtime_planned = sum(p["duration_s"] for p in pieces if p["state_code"] == e["kind"] and p["shift_code"])
    breaks_inside = sum(p["duration_s"] for p in pieces if p["state_code"] == "BREAK")
    failure = one(conn, "SELECT * FROM failure_event WHERE failure_event_id = ?", (e["failure_event_id"],)) if e["failure_event_id"] else None
    maint = one(conn, "SELECT * FROM maintenance_event WHERE maintenance_event_id = ?", (e["maintenance_event_id"],)) if e["maintenance_event_id"] else None
    alerts = rows(conn, """SELECT a.alert_id, a.triggered_ts, a.status, a.message, r.rule_code FROM alert a
                           JOIN alert_rule r ON r.alert_rule_id = a.alert_rule_id
                           WHERE a.machine_id = ? AND a.triggered_ts BETWEEN datetime(?, '-3 days') AND ?""",
                  (e["machine_id"], e["start_ts"], e["start_ts"]))
    signal = None
    d = report_day(e["start_ts"])
    if d >= "2015-01-09":
        from .risk import risk_frame
        r = risk_frame(conn, d, d, [e["machine_id"]])["frame"].get((e["machine_id"], d))
        if r:
            signal = {"report_day": d, "breaches": r["breaches"], "changes": r["changes"], "task_kind": r["task_kind"],
                      "score": r["score"],
                      "note": "What the rule model saw at 06:00 on the morning of this stop (derived, no future data)."}
    return {**meta(None, ("simulated", "historical_source")), "episode": e, "machine": machine, "activities": acts,
            "pieces": pieces, "related_failure": failure, "related_maintenance": maint, "recorded_alerts": alerts,
            "predictive_signal": signal,
            "durations_s": {
                "episode_calendar": episode_s,
                "downtime_in_planned_production": downtime_planned,
                "scheduled_breaks_inside": breaks_inside,
                "outside_shift_schedule": sum(p["duration_s"] for p in pieces if p["state_code"] == e["kind"] and not p["shift_code"]),
                "waiting_for_technician": sum_act("WAIT_TECHNICIAN"),
                "active_repair": sum_act("REPAIR_ACTIVE"),
                "waiting_for_parts": sum_act("WAIT_PARTS"),
                "restart_check": sum_act("RESTART_CHECK"),
                "administrative_closure": None,
            },
            "duration_notes": {
                "episode_calendar": "Fault duration: from fault start to recovery (calendar time).",
                "downtime_in_planned_production": "Part of the stop inside scheduled shifts, excluding breaks: the availability loss.",
                "active_repair": "Hands-on repair time: the MTTR basis.",
                "administrative_closure": "Not modelled: no work-order closure data exists.",
            }}


def api_reliability(conn, query: dict) -> dict:
    as_of = as_of_from(query)
    start, end = period_from({**query, "period": query.get("period") or "90d"}, as_of)
    flt = _flt_from(query)
    p = {"from": start, "to": end, "plant": flt["plant"], "model": flt["model"], "mid": flt["machine_id"]}
    scope = """(SELECT machine_id FROM machine WHERE (:plant IS NULL OR plant_id = :plant)
                AND (:model IS NULL OR model = :model) AND (:mid IS NULL OR machine_id = :mid))"""
    hist = one(conn, f"""SELECT
        (SELECT COUNT(*) FROM {scope}) AS machines,
        (SELECT COUNT(*) FROM failure_event WHERE machine_id IN {scope} AND ts > :from AND ts <= :to) AS failures,
        (SELECT COUNT(*) FROM maintenance_event x WHERE machine_id IN {scope} AND ts > :from AND ts <= :to) AS maintenance,
        (SELECT COUNT(*) FROM maintenance_event x WHERE machine_id IN {scope} AND ts > :from AND ts <= :to
            AND EXISTS (SELECT 1 FROM failure_event f WHERE f.machine_id = x.machine_id AND f.ts = x.ts
                        AND f.component_code = x.component_code)) AS corrective_maintenance""", p)
    gaps = one(conn, f"""SELECT AVG((julianday(ts) - julianday(prev)) * 24) AS h, COUNT(prev) AS n FROM (
        SELECT machine_id, ts, LAG(ts) OVER (PARTITION BY machine_id ORDER BY ts) AS prev
        FROM (SELECT DISTINCT machine_id, ts FROM failure_event WHERE machine_id IN {scope} AND ts <= :to))
        WHERE prev IS NOT NULL AND ts > :from""", p)
    days = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 86400
    out = {**meta(as_of, ("historical_source", "derived")), "from": start, "to": end, "filters": flt,
           "historical": {
               **hist,
               "scheduled_maintenance": hist["maintenance"] - hist["corrective_maintenance"],
               "failures_per_machine_year": round(hist["failures"] / hist["machines"] / days * 365, 2) if hist["machines"] and days else None,
               "maintenance_per_machine_month": round(hist["maintenance"] / hist["machines"] / days * 30.44, 2) if hist["machines"] and days else None,
               "mean_elapsed_hours_between_recorded_failures": round(gaps["h"], 1) if gaps["h"] else None,
               "mean_elapsed_gaps_observed": gaps["n"],
               "mtbf": None, "mttr": None,
               "unavailable": {"mtbf": "The source has no operating time, so true MTBF cannot be computed. "
                                       "The mean elapsed interval between recorded failures is shown instead.",
                               "mttr": "The source records only timestamps; repair durations do not exist."},
           }}
    sc = scenario_from(conn, query)
    if sc:
        _, c0, c1, clipped = _window(conn, query | {"period": query.get("period") or "90d"}, sc)
        t = oee_breakdown(conn, sc["scenario_id"], c0, c1, "all", **flt)["total"]
        f_sql = "".join([" AND m.plant_id = :plant" if flt["plant"] else "", " AND m.model = :model" if flt["model"] else "",
                         " AND e.machine_id = :mid" if flt["machine_id"] else ""])
        q = {"sid": sc["scenario_id"], "from": c0, "to": c1, **{k: v for k, v in p.items() if k in ("plant", "model", "mid")}}
        fc_sql = ("(SELECT COUNT(*) FROM stop_episode_component c WHERE c.episode_id = e.episode_id "
                  "AND c.failure_event_id IS NOT NULL)") if has_table(conn, "stop_episode_component")             else "(CASE WHEN e.failure_event_id IS NOT NULL THEN 1 ELSE 0 END)"
        eps = rows(conn, f"""SELECT e.kind, e.anchor, e.planned,
                (julianday(e.end_ts) - julianday(e.start_ts)) * 86400 AS dur,
                (SELECT SUM(duration_s) FROM activity_interval a WHERE a.episode_id = e.episode_id AND a.activity_code = 'REPAIR_ACTIVE') AS repair,
                (SELECT SUM(duration_s) FROM activity_interval a WHERE a.episode_id = e.episode_id AND a.activity_code = 'WAIT_TECHNICIAN') AS wait_tech,
                (SELECT SUM(duration_s) FROM activity_interval a WHERE a.episode_id = e.episode_id AND a.activity_code = 'WAIT_PARTS') AS wait_parts,
                (SELECT SUM(duration_s) FROM state_interval s WHERE s.episode_id = e.episode_id AND s.shift_code IS NOT NULL) AS planned_down,
                {fc_sql} AS failed_components
            FROM stop_episode e JOIN machine m ON m.machine_id = e.machine_id
            WHERE e.scenario_id = :sid AND e.start_ts >= :from AND e.start_ts < :to {f_sql}""", q)
        setups = one(conn, f"""SELECT AVG(s.duration_s) AS a, COUNT(*) AS n FROM state_interval s JOIN machine m ON m.machine_id = s.machine_id
            WHERE s.scenario_id = :sid AND s.state_code = 'SETUP' AND s.start_ts >= :from AND s.start_ts < :to
            {f_sql.replace('e.machine_id', 's.machine_id')}""", q)
        # A FAILURE STOP is a stoppage containing at least one recorded failure;
        # one stop can contain several failed components (D-11), so the two
        # are counted separately and never added up as downtime twice.
        fails = [e for e in eps if (e["failed_components"] or 0) > 0]
        n_components = sum(e["failed_components"] or 0 for e in fails)
        faults = [e for e in eps if e["kind"] == "FAULT"]
        run = t["run_s"]
        st = t["state_s"]
        planned_dt = st.get("SETUP", 0) + st.get("CHANGEOVER", 0) + sum(
            e["planned_down"] or 0 for e in eps if e["kind"] == "MAINTENANCE" and e["planned"])
        unplanned_dt = st.get("FAULT", 0) + st.get("IDLE", 0) + st.get("UNKNOWN", 0) + st.get("INSPECTION", 0)
        h = lambda s: None if s is None else round(s / 3600.0, 3)
        # Boundary convention: the historical block counts recorded failures with
        # from < ts <= as_of (the 06:00 reading is known), a simulated stop counts
        # when it STARTS in [from, as_of) (its duration lies after as_of and would
        # be future data). A failure recorded exactly at the as_of reading is
        # therefore in the historical count now and in the simulated count of
        # the next window: each failure once per system. Reported, not hidden.
        at_boundary = one(conn, f"""SELECT COUNT(*) AS n FROM failure_event f JOIN machine m ON m.machine_id = f.machine_id
            WHERE f.ts = :to {f_sql.replace('e.machine_id', 'f.machine_id')}""", q)["n"] if c1 == end else 0
        out["simulation"] = {
            "scenario": {"scenario_id": sc["scenario_id"], "code": sc["code"], "name": sc["name"]},
            "from": c0, "to": c1, "window_clipped_to_scenario": clipped,
            "operating_hours": h(run), "failures": len(fails), "failure_stops": len(fails),
            "failed_components": n_components, "all_fault_stops": len(faults),
            "failures_at_as_of_boundary": at_boundary,
            "mtbf_h": h(om.mtbf(run, len(fails))),
            "mtbf_all_stops_h": h(om.mtbf(run, len(faults))),
            "mean_time_to_restoration_h": h(om.mean([e["dur"] for e in fails])),
            "mean_active_repair_h": h(om.mttr([e["repair"] for e in fails])),
            "mean_waiting_h": h(om.mean([(e["wait_tech"] or 0) + (e["wait_parts"] or 0) for e in fails])),
            "mean_fault_downtime_h": h(om.mean([e["planned_down"] or 0 for e in fails])),
            "mean_fault_duration_h": h(om.mean([e["dur"] for e in fails])),
            "mean_downtime_per_failure_h": h(om.mean([e["planned_down"] or 0 for e in fails])),
            "mean_wait_technician_h": h(om.mean([e["wait_tech"] or 0 for e in fails])),
            "mean_wait_parts_h": h(om.mean([e["wait_parts"] or 0 for e in fails])),
            "failure_rate_per_1000h": (round(om.failure_rate_per_1000h(len(fails), run), 3) if run else None),
            "operational_availability": (round(om.operational_availability(run, unplanned_dt + planned_dt), 4)
                                         if run else None),
            "maintenance_events": sum(1 for e in eps if e["kind"] == "MAINTENANCE"),
            "mean_maintenance_duration_h": h(om.mean([e["dur"] for e in eps if e["kind"] == "MAINTENANCE"])),
            "mean_setup_min": round(setups["a"] / 60, 1) if setups["a"] else None,
            "mean_repair_h": h(om.mean([e["repair"] for e in faults])),
            "planned_downtime_h": h(planned_dt), "unplanned_downtime_h": h(unplanned_dt),
            "definitions": {
                "failure_stop": "A stoppage that contains at least one recorded failure_event (minor stoppages excluded). "
                                "Several components failing at the same timestamp are ONE stop.",
                "failed_components": "Recorded failure_event rows linked to those stops (one per failed component).",
                "failures_at_as_of_boundary": "Recorded failures exactly at the as_of reading. They appear in the historical "
                                              "count but their simulated stop starts at as_of, so it is counted in the next window.",
                "mtbf": "Mean time between failures = run time inside shifts ÷ failure stops starting in the window.",
                "mean_time_to_restoration": "MTTR as used here: stop start to the machine's release for production "
                                            "(calendar time, including waiting for technician/parts and the restart check).",
                "mean_active_repair": "Hands-on repair time per failure stop (REPAIR_ACTIVE only; no waiting). "
                                      "Earlier versions labelled this 'MTTR'.",
                "mean_waiting": "Waiting for a technician plus waiting for spare parts, per failure stop.",
                "mean_fault_downtime": "Part of the failure stop inside scheduled shifts, excluding breaks (lost planned time).",
                "fault_duration": "Same as mean_time_to_restoration (kept for compatibility).",
                "downtime": "Part of the fault inside scheduled shifts, excluding breaks.",
                "planned_downtime": "Setup + changeover + planned maintenance inside shifts.",
                "unplanned_downtime": "Fault + idle + unknown + inspection inside shifts.",
                "operational_availability": "Run ÷ (run + planned + unplanned downtime).",
            },
        }
        out["provenance"].append({"code": "simulated", "label": "Simulated operational scenario"})
    return out


# ---------------------------------------------------------------------
# Scenarios
# ---------------------------------------------------------------------

def api_scenarios(conn, query: dict) -> dict:
    sc = rows(conn, """SELECT scenario_id, code, name, description, profile, seed, start_day, end_day, generator_version,
                              status, generated_at, generation_ms, scope_json, provenance FROM operational_scenario
                       ORDER BY scenario_id""")
    for s in sc:
        s["scope"] = json.loads(s.pop("scope_json"))
        s["machines"] = len(s["scope"]["machine_ids"])
    return {**meta(None, ("simulated",)), "scenarios": sc}


def api_scenario(conn, sid: int) -> dict:
    s = one(conn, "SELECT * FROM operational_scenario WHERE scenario_id = ?", (sid,))
    if s is None:
        raise NotFound(f"scenario {sid} not found")
    s["parameters"] = json.loads(s.pop("parameters_json"))
    s["scope"] = json.loads(s.pop("scope_json"))
    s["validation"] = json.loads(s.pop("validation_json") or "null")
    s["shifts"] = rows(conn, """SELECT p.plant_id, pl.city, p.shift_code, p.name, p.start_min, p.duration_min, p.weekdays,
                                       (SELECT group_concat(offset_min || '+' || duration_min, ', ') FROM shift_break b
                                        WHERE b.scenario_id = p.scenario_id AND b.plant_id = p.plant_id
                                          AND b.shift_code = p.shift_code) AS breaks
                                FROM shift_pattern p JOIN plant pl ON pl.plant_id = p.plant_id
                                WHERE p.scenario_id = ? ORDER BY p.plant_id, p.start_min""", (sid,))
    s["cycle_times"] = rows(conn, """SELECT k.model, k.product_code, pr.name, k.ideal_cycle_s FROM cycle_time_spec k
                                     JOIN product pr ON pr.product_code = k.product_code WHERE k.scenario_id = ?
                                     ORDER BY k.model, k.product_code""", (sid,))
    return {**meta(None, ("simulated", "configured")), "scenario": s}


def api_profiles(conn, query: dict) -> dict:
    return {"profiles": [{"code": k, **v} for k, v in generator.PROFILES.items()],
            "base_parameters": generator.BASE_PARAMS, "generator_version": generator.GENERATOR_VERSION,
            "limits": {"max_days": 184, "years": "2015"}}


# Public deployment (MACHINEX_PUBLIC=1, set in the hosting service's environment):
# the site is open to anyone with the link, so the shared simulation data is
# protected without a login: the three built-in scenarios cannot be deleted
# and at most PUBLIC_MAX_EXTRA_SCENARIOS user scenarios can exist at once
# (bounded disk use). Unset locally: behaviour unchanged.
PUBLIC_MODE = os.environ.get("MACHINEX_PUBLIC") == "1"
PUBLIC_MAX_EXTRA_SCENARIOS = 10


def _builtin_codes() -> set:
    from .migrate import DEFAULT_SCENARIOS
    return {s["code"] for s in DEFAULT_SCENARIOS}


def api_generate(conn, body: dict) -> dict:
    if PUBLIC_MODE:
        extra = sum(1 for (c,) in conn.execute("SELECT code FROM operational_scenario") if c not in _builtin_codes())
        if extra >= PUBLIC_MAX_EXTRA_SCENARIOS:
            raise BadRequest(f"this shared deployment keeps at most {PUBLIC_MAX_EXTRA_SCENARIOS} extra scenarios: "
                             "delete one of yours first")
    name = str(body.get("name") or "").strip()
    if not 3 <= len(name) <= 80:
        raise BadRequest("name must be 3 to 80 characters")
    code = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:50] or "scenario"
    base, n = code, 1
    while conn.execute("SELECT 1 FROM operational_scenario WHERE code = ?", (code,)).fetchone():
        n += 1
        code = f"{base}-{n}"
    seed = body.get("seed", 1)
    if not isinstance(seed, int) or isinstance(seed, bool) or not 0 <= seed < 2 ** 31:
        raise BadRequest("seed must be an integer between 0 and 2^31-1")
    plants = body.get("plant_ids") or None
    machines = body.get("machine_ids") or None
    for lst, label in ((plants, "plant_ids"), (machines, "machine_ids")):
        if lst is not None and not (isinstance(lst, list) and all(isinstance(x, int) for x in lst) and len(lst) <= 200):
            raise BadRequest(f"{label} must be a list of integers")
    overrides = body.get("overrides") or {}
    if not isinstance(overrides, dict):
        raise BadRequest("overrides must be an object")
    return generator.generate(conn, code=code, name=name, profile=str(body.get("profile") or "normal"), seed=seed,
                              start_day=body.get("start_day"), end_day=body.get("end_day"),
                              plant_ids=plants, machine_ids=machines, overrides=overrides,
                              description=(str(body["description"])[:500] if body.get("description") else None),
                              max_days=184)


def api_delete_scenario(conn, sid: int) -> dict:
    s = one(conn, "SELECT scenario_id, code FROM operational_scenario WHERE scenario_id = ?", (sid,))
    if s is None:
        raise NotFound(f"scenario {sid} not found")
    if PUBLIC_MODE and s["code"] in _builtin_codes():
        raise BadRequest("the built-in scenarios are shared by everyone on this deployment and cannot be deleted")
    with conn:
        conn.execute("DELETE FROM operational_scenario WHERE scenario_id = ?", (sid,))   # cascades to its rows
    return {"deleted": s}


def api_states_catalog(conn, query: dict) -> dict:
    return {"states": rows(conn, "SELECT * FROM machine_state ORDER BY sort_order"),
            "activities": rows(conn, "SELECT * FROM activity_type"),
            "provenance": rows(conn, "SELECT * FROM data_provenance")}
