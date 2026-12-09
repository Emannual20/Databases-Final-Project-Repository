"""
Historical analytics: management dashboard, sensor telemetry, machine
explorer, machine comparison and the machine lifecycle timeline.

Every query is bounded by as_of (the selected morning's 06:00). Telemetry
series are aggregated in SQL (min/avg/max buckets) when the range is long,
so peaks survive the downsampling and the browser never receives the full
876,100-row table.
"""
import re
from datetime import date, datetime, timedelta

import predictive

from .common import (METRICS, METRIC_LABELS, BadRequest, NotFound, rows, one, meta, report_day, parse_ts, ts,
                     int_arg, id_list, period_from, as_of_from, machine_or_404, has_table)
from . import risk as riskmod
from . import thresholds
from .common import DATA_END


def _scope(query: dict):
    plant = int_arg(query, "plant", None, 1, 10_000)
    model = query.get("model") or None
    if model and not re.fullmatch(r"model\d{1,2}", model):
        raise BadRequest("model must look like model1")
    return plant, model


SCOPE_CTE = """scope AS (SELECT machine_id FROM machine
                         WHERE (:plant IS NULL OR plant_id = :plant) AND (:model IS NULL OR model = :model))"""


def _natural(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


# ---------------------------------------------------------------------
# Management dashboard
# ---------------------------------------------------------------------

def api_overview(conn, query: dict) -> dict:
    as_of = as_of_from(query)
    start, end = period_from({**query, "period": query.get("period") or "90d"}, as_of)
    plant, model = _scope(query)
    p = {"plant": plant, "model": model, "from": start, "to": end, "as_of": as_of}
    scope_ids = [r[0] for r in conn.execute(f"WITH {SCOPE_CTE} SELECT machine_id FROM scope", p)]
    if not scope_ids:
        raise NotFound("no machines match the plant / machine-type filter")

    def q(sql):
        return rows(conn, f"WITH {SCOPE_CTE} {sql}", p)

    k = q("""SELECT
        (SELECT COUNT(DISTINCT plant_id) FROM machine JOIN scope USING (machine_id)) AS factories,
        (SELECT COUNT(*) FROM scope) AS machines,
        (SELECT COUNT(*) FROM failure_event f JOIN scope USING (machine_id) WHERE f.ts > :from AND f.ts <= :to) AS failures,
        (SELECT COUNT(*) FROM maintenance_event x JOIN scope USING (machine_id) WHERE x.ts > :from AND x.ts <= :to) AS maintenance,
        (SELECT COUNT(*) FROM error_event e JOIN scope USING (machine_id) WHERE e.ts > :from AND e.ts <= :to) AS errors,
        (SELECT COUNT(*) FROM alert a JOIN scope USING (machine_id)
          WHERE a.triggered_ts <= :as_of AND (a.closed_ts IS NULL OR a.closed_ts > :as_of)) AS recorded_open_alerts,
        (SELECT COUNT(*) FROM alert a JOIN scope USING (machine_id)
          WHERE a.telemetry_id IS NOT NULL
            AND a.triggered_ts <= :as_of AND (a.closed_ts IS NULL OR a.closed_ts > :as_of)) AS open_immediate_alerts,
        (SELECT COUNT(*) FROM alert a JOIN scope USING (machine_id)
          WHERE a.telemetry_id IS NULL
            AND a.triggered_ts <= :as_of AND (a.closed_ts IS NULL OR a.closed_ts > :as_of)) AS open_checkin_tasks,
        (SELECT COUNT(DISTINCT a.machine_id) FROM alert a JOIN scope USING (machine_id)
          WHERE a.triggered_ts <= :as_of AND (a.closed_ts IS NULL OR a.closed_ts > :as_of)) AS machines_with_open_alerts,
        (SELECT COUNT(*) FROM alert a JOIN scope USING (machine_id)
          WHERE a.triggered_ts <= datetime(:as_of, '-1 day') AND (a.closed_ts IS NULL OR a.closed_ts > :as_of)) AS alert_backlog
    """)[0]
    gap = q("""SELECT AVG(julianday(ts) - julianday(prev)) AS days, COUNT(prev) AS gaps FROM (
                 SELECT f.machine_id, f.ts, LAG(f.ts) OVER (PARTITION BY f.machine_id ORDER BY f.ts) AS prev
                 FROM (SELECT DISTINCT machine_id, ts FROM failure_event WHERE ts <= :as_of) f
                 JOIN scope USING (machine_id)) WHERE prev IS NOT NULL""")[0]

    d = report_day(as_of)
    rf = riskmod.risk_frame(conn, d, d, scope_ids)["frame"] if d >= "2015-01-09" else {}
    today = list(rf.values())
    k.update({
        "machines_with_anomalies": sum(bool(r["breaches"]) for r in today),
        # MACHINES (each counted once, by its most severe task) ...
        "machines_needing_inspection": sum(r["task_kind"] == "inspection" for r in today),
        "machines_needing_maintenance": sum(r["task_kind"] == "maintenance" for r in today),
        # ... versus TASKS (one per breached sensor, the check-in's unit) and the
        # components behind them (each sensor maps to one component).
        "maintenance_tasks": sum(r["task_counts"]["maintenance"] for r in today),
        "inspection_tasks": sum(r["task_counts"]["inspection"] for r in today),
        "components_needing_attention": sum(len(r["breaches"]) for r in today),
        "mean_days_between_recorded_failures": round(gap["days"], 1) if gap["days"] else None,
        "failure_gaps_observed": gap["gaps"],
    })

    charts = {}
    charts["failures_by_plant"] = q("""SELECT p.plant_id, p.city AS label,
            COUNT(f.failure_event_id) AS failures, COUNT(DISTINCT m.machine_id) AS machines,
            ROUND(1.0 * COUNT(f.failure_event_id) / COUNT(DISTINCT m.machine_id), 2) AS per_machine
        FROM machine m JOIN scope USING (machine_id) JOIN plant p ON p.plant_id = m.plant_id
        LEFT JOIN failure_event f ON f.machine_id = m.machine_id AND f.ts > :from AND f.ts <= :to
        GROUP BY p.plant_id ORDER BY p.plant_id""")
    charts["failures_by_type"] = q("""SELECT m.model, mt.name AS label, COUNT(f.failure_event_id) AS failures,
            COUNT(DISTINCT m.machine_id) AS machines
        FROM machine m JOIN scope USING (machine_id) JOIN machine_type mt ON mt.source_model = m.model
        LEFT JOIN failure_event f ON f.machine_id = m.machine_id AND f.ts > :from AND f.ts <= :to
        GROUP BY m.model ORDER BY mt.machine_type_id""")
    charts["failures_by_component"] = q("""SELECT c.component_code AS label, COUNT(f.failure_event_id) AS failures
        FROM component c LEFT JOIN (SELECT f.* FROM failure_event f JOIN scope USING (machine_id)
                                    WHERE f.ts > :from AND f.ts <= :to) f ON f.component_code = c.component_code
        GROUP BY c.component_code ORDER BY c.component_code""")
    charts["monthly"] = q("""SELECT month, SUM(kind = 'failure') AS failures, SUM(kind = 'maintenance') AS maintenance,
            SUM(kind = 'error') AS errors FROM (
          SELECT strftime('%Y-%m', ts) AS month, 'failure' AS kind FROM failure_event JOIN scope USING (machine_id)
            WHERE ts >= '2015-01-01' AND ts <= :as_of
          UNION ALL SELECT strftime('%Y-%m', ts), 'maintenance' FROM maintenance_event JOIN scope USING (machine_id)
            WHERE ts >= '2015-01-01' AND ts <= :as_of
          UNION ALL SELECT strftime('%Y-%m', ts), 'error' FROM error_event JOIN scope USING (machine_id)
            WHERE ts >= '2015-01-01' AND ts <= :as_of)
        GROUP BY month ORDER BY month""")
    charts["maintenance_by_component"] = q("""SELECT x.component_code AS label,
            SUM(EXISTS (SELECT 1 FROM failure_event f WHERE f.machine_id = x.machine_id AND f.ts = x.ts
                        AND f.component_code = x.component_code)) AS corrective,
            SUM(NOT EXISTS (SELECT 1 FROM failure_event f WHERE f.machine_id = x.machine_id AND f.ts = x.ts
                        AND f.component_code = x.component_code)) AS scheduled
        FROM maintenance_event x JOIN scope USING (machine_id) WHERE x.ts > :from AND x.ts <= :to
        GROUP BY x.component_code ORDER BY x.component_code""")
    charts["pareto"] = q(""", c AS (
            SELECT f.component_code || ' · ' || mt.short_name AS label, COUNT(*) AS n
            FROM failure_event f JOIN scope USING (machine_id) JOIN machine m ON m.machine_id = f.machine_id
            JOIN machine_type mt ON mt.source_model = m.model
            WHERE f.ts > :from AND f.ts <= :to GROUP BY 1)
        SELECT label, n,
               ROUND(100.0 * SUM(n) OVER (ORDER BY n DESC, label ROWS UNBOUNDED PRECEDING) / SUM(n) OVER (), 1) AS cum_pct
        FROM c ORDER BY n DESC, label""")
    charts["alerts_recorded"] = q("""SELECT r.rule_code AS label, a.status, COUNT(*) AS n
        FROM alert a JOIN scope USING (machine_id) JOIN alert_rule r ON r.alert_rule_id = a.alert_rule_id
        WHERE a.triggered_ts <= :as_of GROUP BY 1, 2 ORDER BY 1, 2""")
    by_sensor = {}
    for r in today:
        for m in r["breaches"]:
            o = by_sensor.setdefault(m, {"label": METRIC_LABELS[m], "maintenance": 0, "inspection": 0})
            o[r["task_kind"]] += 1
    charts["tasks_by_sensor"] = list(by_sensor.values())

    # Anomaly trend over the period (daily, derived from the rule model).
    d0 = max("2015-01-09", report_day(start) if start >= "2015-01-02" else "2015-01-09")
    trend = {}
    if d0 <= d:
        for (mid, day), r in riskmod.drift_frame(conn, d0, d, scope_ids)["frame"].items():
            t = trend.setdefault(day, {"day": day, "machines_drifting": 0, "breaches": 0})
            t["machines_drifting"] += bool(r["breaches"])
            t["breaches"] += len(r["breaches"])
    charts["anomaly_trend"] = [trend[k_] for k_ in sorted(trend)]

    bins = [0] * 10
    for r in today:
        bins[min(9, int(r["score"] // 10))] += 1
    charts["risk_distribution"] = [{"label": f"{i * 10}–{i * 10 + 10}", "machines": n} for i, n in enumerate(bins)]
    plant_of = {r[0]: r[1] for r in conn.execute("SELECT machine_id, plant_id FROM machine")}
    comp = {r["plant_id"]: r for r in charts["failures_by_plant"]}
    errs = {r["plant_id"]: r["n"] for r in q("""SELECT m.plant_id, COUNT(e.error_event_id) AS n
        FROM machine m JOIN scope USING (machine_id) LEFT JOIN error_event e ON e.machine_id = m.machine_id
        AND e.ts > :from AND e.ts <= :to GROUP BY m.plant_id""")}
    charts["factory_comparison"] = []
    for pid, r in comp.items():
        scores = [x["score"] for x in today if plant_of[x["machine_id"]] == pid]
        charts["factory_comparison"].append({
            "plant_id": pid, "label": r["label"], "machines": r["machines"],
            "failures_per_machine": r["per_machine"],
            "errors_per_machine": round(errs.get(pid, 0) / r["machines"], 2) if r["machines"] else None,
            "mean_risk": round(sum(scores) / len(scores), 1) if scores else None,
            "tasks": sum(1 for x in today if plant_of[x["machine_id"]] == pid and x["task_kind"])})

    # Today's tasks by the technician the original check-in would suggest.
    staff = {}
    for r in conn.execute("""SELECT a.plant_id, t.full_name, t.specialty, a.is_home_plant FROM technician_assignment a
                             JOIN technician t ON t.technician_id = a.technician_id AND t.is_active = 1"""):
        staff.setdefault(r[0], []).append({"name": r[1], "specialty": r[2], "home": r[3]})
    workload = {}
    for r in today:
        for m in r["breaches"]:
            spec = predictive.SIGNALS[m]["specialty"]
            cands = sorted(staff.get(plant_of[r["machine_id"]], []),
                           key=lambda s: (s["specialty"] != spec, -s["home"], s["name"]))
            if cands:
                w = workload.setdefault(cands[0]["name"], {"label": cands[0]["name"], "specialty": cands[0]["specialty"],
                                                           "maintenance": 0, "inspection": 0})
                w[r["task_kind"]] += 1
    charts["technician_tasks_today"] = sorted(workload.values(), key=lambda w: w["label"])
    top_comp = max(charts["failures_by_component"], key=lambda r: r["failures"], default=None)
    k["most_failure_prone_component"] = top_comp["label"] if top_comp and top_comp["failures"] else None

    out = {**meta(as_of, ("historical_source", "derived")), "period": {"from": start, "to": end},
           "filters": {"plant": plant, "model": model}, "kpis": k, "charts": charts,
           "notes": {
               "mean_days_between_recorded_failures": "Average calendar gap between consecutive recorded failures "
                                                      "of the same machine. Not MTBF: the source has no operating time.",
               "recorded_open_alerts": ("Alert rows active at as_of, each counted once: open_immediate_alerts (opened by the database "
                                        "trigger T-15 for a single inserted reading) + open_checkin_tasks (recorded by the daily check-in, "
                                        "only mornings an administrator recorded). Not recalculated; not work orders. "
                                        "machines_with_open_alerts counts each machine once, however many alerts it has "
                                        "(two systems may record two alerts for one physical condition)."),
               "machines_needing_maintenance": "Derived from the original rule model at this morning's 06:00 reading.",
           }}
    from .operations import oee_summary_for_dashboard
    sid = int_arg(query, "scenario")
    if sid:
        out["simulation"] = oee_summary_for_dashboard(conn, sid, start, end, plant, model)
        out["provenance"].append({"code": "simulated", "label": "Simulated operational scenario"})
    return out


# ---------------------------------------------------------------------
# Telemetry
# ---------------------------------------------------------------------

def _resolution(start: str, end: str, requested: str):
    hours = (parse_ts(end) - parse_ts(start)).total_seconds() / 3600
    if requested in ("raw", "6h", "1d"):
        return requested
    return "raw" if hours <= 24 * 31 else ("6h" if hours <= 24 * 120 else "1d")


def api_telemetry(conn, machine_id: int, query: dict) -> dict:
    machine = machine_or_404(conn, machine_id)
    as_of = as_of_from(query)
    start, end = period_from(query, as_of)
    res = _resolution(start, end, query.get("resolution", "auto"))
    p = {"m": machine_id, "from": start, "to": end}
    if res == "raw":
        series = rows(conn, f"""
            SELECT ts, {', '.join(METRICS)},
                   {', '.join(f"AVG({m}) OVER (ORDER BY ts ROWS BETWEEN 23 PRECEDING AND CURRENT ROW) AS {m}_ma" for m in METRICS)}
            FROM telemetry WHERE machine_id = :m AND ts > datetime(:from, '-1 day') AND ts <= :to""", p)
        series = [r for r in series if r["ts"] > start]
        ma_label = "24-hour moving average"
    else:
        hours = 6 if res == "6h" else 24
        p["h"] = hours
        series = rows(conn, f"""
            WITH b AS (
              SELECT CAST((julianday(ts) - julianday(:from)) * 24 / :h AS INTEGER) AS bucket,
                     MIN(ts) AS ts, COUNT(*) AS n,
                     {', '.join(f"AVG({m}) AS {m}, MIN({m}) AS {m}_min, MAX({m}) AS {m}_max" for m in METRICS)}
              FROM telemetry WHERE machine_id = :m AND ts > :from AND ts <= :to GROUP BY bucket)
            SELECT *, {', '.join(f"AVG({m}) OVER (ORDER BY bucket ROWS BETWEEN {int(168 / hours) - 1} PRECEDING AND CURRENT ROW) AS {m}_ma" for m in METRICS)}
            FROM b ORDER BY bucket""", p)
        ma_label = "7-day moving average (of bucket means)"

    stats = {}
    agg = one(conn, f"""SELECT COUNT(*) AS n, MAX(ts) AS last_ts,
        {', '.join(f"MIN({m}) AS {m}_min, MAX({m}) AS {m}_max, AVG({m}) AS {m}_avg, AVG({m}*{m}) AS {m}_sq" for m in METRICS)}
        FROM telemetry WHERE machine_id = :m AND ts > :from AND ts <= :to""", p)
    latest = one(conn, f"SELECT ts, {', '.join(METRICS)} FROM telemetry WHERE machine_id = ? AND ts <= ? ORDER BY ts DESC LIMIT 1",
                 (machine_id, end))
    base = one(conn, f"""SELECT {', '.join(f"AVG(CASE WHEN ts > datetime(:a, '-24 hours') THEN {m} END) AS {m}_recent, "
                                         f"AVG(CASE WHEN ts <= datetime(:a, '-24 hours') THEN {m} END) AS {m}_base" for m in METRICS)}
                         FROM telemetry WHERE machine_id = :m AND ts > datetime(:a, '-8 days') AND ts <= :a""",
               {"m": machine_id, "a": as_of})
    rules = thresholds.active_rules(conn)
    maint7 = thresholds._maintenance_7d(conn, machine_id, as_of)
    expected = int((parse_ts(end) - parse_ts(max(start, "2015-01-01 06:00:00"))).total_seconds() // 3600)
    n = agg["n"] or 0
    for m in METRICS:
        median = None
        if n:
            mid = rows(conn, f"SELECT {m} AS v FROM telemetry WHERE machine_id = :m AND ts > :from AND ts <= :to "
                             f"ORDER BY {m} LIMIT {2 - n % 2} OFFSET {(n - 1) // 2}", p)
            median = sum(r["v"] for r in mid) / len(mid)
        var = (agg[f"{m}_sq"] - agg[f"{m}_avg"] ** 2) if n else None
        recent, b = base[f"{m}_recent"], base[f"{m}_base"]
        rule = rules.get(m)
        ev = thresholds.evaluate(recent, b, rule)
        dev = ev["deviation_pct"]
        stats[m] = {
            "label": METRIC_LABELS[m], "unit": "unit not stated in source",
            "latest": latest[m] if latest else None, "latest_ts": latest["ts"] if latest else None,
            "min": agg[f"{m}_min"], "max": agg[f"{m}_max"], "avg": agg[f"{m}_avg"], "median": median,
            "std": (max(var, 0.0) ** 0.5) if var is not None else None,
            "baseline_7d": b, "recent_24h": recent, "deviation_pct": dev,
            "rule": rule and {"code": rule["rule_code"], "operator": rule["operator"], "threshold_pct": rule["threshold"],
                              "threshold_value": ev["boundary"], "direction": ev["direction"]},
            "status": ev["status"], "status_text": thresholds.STATUS_TEXT[ev["status"]],
            "breached": ev["breached"],
            # Same check-in rule as predictive.detect: no task within 7 days of a replacement.
            "task_raised": ev["breached"] and not maint7,
            "suppressed_by_maintenance": ev["breached"] and bool(maint7),
        }
    events = rows(conn, """
        SELECT 'error' AS kind, ts, error_code AS detail FROM error_event WHERE machine_id = :m AND ts > :from AND ts <= :to
        UNION ALL SELECT 'failure', ts, component_code FROM failure_event WHERE machine_id = :m AND ts > :from AND ts <= :to
        UNION ALL SELECT 'maintenance', ts, component_code FROM maintenance_event WHERE machine_id = :m AND ts > :from AND ts <= :to
        ORDER BY ts""", p)
    retro = end > as_of
    # Boundary per morning (06:00), each computed only from data available at that morning.
    h_from = max(report_day(start) if start > "2015-01-09" else "2015-01-09", "2015-01-09")
    h_to = report_day(end) if end < DATA_END else "2016-01-01"
    history = []
    if h_from <= h_to and has_table(conn, "sensor_day"):
        df = riskmod.drift_frame(conn, h_from, h_to, [machine_id])
        maint_all = {machine_id: [(r["ts"], r["component_code"]) for r in rows(
            conn, "SELECT ts, component_code FROM maintenance_event WHERE machine_id = ? ORDER BY ts", (machine_id,))]}
        history = [h for h in thresholds.history(df["frame"], rules, maint_all, machine_id) if start < h["ts"] <= end]
    return {
        **meta(as_of, ("historical_source", "derived")),
        "machine": machine, "from": start, "to": end, "resolution": res, "moving_average": ma_label,
        "retrospective": retro,
        "retrospective_note": "Shows readings after as_of. Not used by any prediction." if retro else None,
        "readings": n, "expected_readings": expected, "missing_readings": max(0, expected - n),
        "series": series, "stats": stats, "events": events,
        "threshold_history": history,
        "threshold_history_note": ("Baseline and anomaly threshold recomputed every morning at 06:00 from the 7 days "
                                   "before that morning only; the marker is that morning's 24-hour average."),
        "baseline_disturbed": bool(maint7),
    }


def api_telemetry_compare(conn, query: dict) -> dict:
    ids = id_list(query, "machines", 6)
    if len(ids) < 1:
        raise BadRequest("machines=<id,id,...> is required")
    metric = query.get("metric") or "vibration"
    if metric not in METRICS:
        raise BadRequest(f"metric must be one of {', '.join(METRICS)}")
    as_of = as_of_from(query)
    start, end = period_from(query, as_of)
    res = _resolution(start, end, query.get("resolution", "auto"))
    hours = {"raw": 1, "6h": 6, "1d": 24}[res]
    out = []
    for mid in ids:
        mach = machine_or_404(conn, mid)
        series = rows(conn, f"""SELECT MIN(ts) AS ts, AVG({metric}) AS v, MIN({metric}) AS lo, MAX({metric}) AS hi
            FROM telemetry WHERE machine_id = :m AND ts > :from AND ts <= :to
            GROUP BY CAST((julianday(ts) - julianday(:from)) * 24 / :h AS INTEGER) ORDER BY 1""",
                      {"m": mid, "from": start, "to": end, "h": hours})
        base = one(conn, f"SELECT AVG({metric}) AS b FROM telemetry WHERE machine_id = ? "
                         f"AND ts > datetime(?, '-8 days') AND ts <= datetime(?, '-24 hours')", (mid, as_of, as_of))
        out.append({"machine": mach, "baseline_7d": base["b"], "series": series})
    return {**meta(as_of, ("historical_source",)), "metric": metric, "from": start, "to": end,
            "resolution": res, "machines": out}


# ---------------------------------------------------------------------
# Explorer and comparison
# ---------------------------------------------------------------------

def api_machine_list(conn, query: dict) -> dict:
    as_of = as_of_from(query)
    p = {"as_of": as_of}
    ms = rows(conn, """
        SELECT m.machine_id, m.machine_name, m.model, mt.name AS machine_type, m.age_years, m.plant_id, p.city,
          (SELECT COUNT(*) FROM failure_event f WHERE f.machine_id = m.machine_id AND f.ts <= :as_of) AS failures,
          (SELECT MAX(ts) FROM failure_event f WHERE f.machine_id = m.machine_id AND f.ts <= :as_of) AS last_failure,
          (SELECT group_concat(DISTINCT component_code) FROM failure_event f
             WHERE f.machine_id = m.machine_id AND f.ts <= :as_of) AS failed_components,
          (SELECT COUNT(*) FROM maintenance_event x WHERE x.machine_id = m.machine_id AND x.ts <= :as_of) AS maintenance,
          (SELECT MAX(ts) FROM maintenance_event x WHERE x.machine_id = m.machine_id AND x.ts <= :as_of) AS last_maintenance,
          (SELECT COUNT(*) FROM error_event e WHERE e.machine_id = m.machine_id
             AND e.ts > datetime(:as_of, '-30 days') AND e.ts <= :as_of) AS errors_30d,
          (SELECT COUNT(*) FROM alert a WHERE a.machine_id = m.machine_id AND a.triggered_ts <= :as_of
             AND (a.closed_ts IS NULL OR a.closed_ts > :as_of)) AS recorded_open_alerts,
          (SELECT COUNT(*) FROM alert a WHERE a.machine_id = m.machine_id AND a.triggered_ts <= :as_of
             AND a.telemetry_id IS NOT NULL AND (a.closed_ts IS NULL OR a.closed_ts > :as_of)) AS open_immediate_alerts
        FROM machine m JOIN machine_type mt ON mt.source_model = m.model JOIN plant p ON p.plant_id = m.plant_id""", p)
    d = report_day(as_of)
    rf = riskmod.risk_frame(conn, d, d)["frame"] if d >= "2015-01-09" else {}
    sid = int_arg(query, "scenario")
    states = {}
    if sid:
        for r in conn.execute("SELECT machine_id, state_code FROM state_interval WHERE scenario_id = ? "
                              "AND start_ts <= ? AND end_ts > ?", (sid, as_of, as_of)):
            states[r[0]] = r[1]
    for m in ms:
        r = rf.get((m["machine_id"], d))
        m["risk_score"] = r["score"] if r else None
        m["risk_band"] = r["band"] if r else None
        m["priority"] = (r["task_kind"] if r and r["task_kind"] else "none") if r else None
        m["breaches"] = r["breaches"] if r else []
        m["top_factor"] = max(r["contributions"].items(), key=lambda kv: kv[1])[0] if r else None
        m["sim_state"] = states.get(m["machine_id"])
        m["failed_components"] = (m["failed_components"] or "").split(",") if m["failed_components"] else []
    sort = query.get("sort") or "machine_id"
    keyf = {"machine_id": lambda m: m["machine_id"], "name": lambda m: _natural(m["machine_name"]),
            "risk": lambda m: -(m["risk_score"] or 0), "failures": lambda m: -m["failures"],
            "age": lambda m: -m["age_years"]}.get(sort)
    if keyf is None:
        raise BadRequest("sort must be machine_id, name, risk, failures or age")
    ms.sort(key=keyf)
    total = len(ms)
    page = int_arg(query, "page", None, 1, 10_000)
    size = int_arg(query, "page_size", 25, 1, 200)
    if page:
        ms = ms[(page - 1) * size: page * size]
    return {**meta(as_of, ("historical_source", "derived") + (("simulated",) if sid else ())),
            "total": total, "page": page, "page_size": size if page else None, "machines": ms}


def api_machine_compare(conn, query: dict) -> dict:
    ids = id_list(query, "ids", 4)
    if len(ids) < 2:
        raise BadRequest("compare needs ids=<id,id> (2 to 4 machines)")
    as_of = as_of_from(query)
    start, end = period_from({**query, "period": query.get("period") or "30d"}, as_of)
    d = report_day(as_of)
    rf = riskmod.risk_frame(conn, d, d, ids)["frame"] if d >= "2015-01-09" else {}
    sid = int_arg(query, "scenario")
    out = []
    for mid in ids:
        m = machine_or_404(conn, mid)
        t = one(conn, f"""SELECT COUNT(*) AS readings, {', '.join(f"AVG({x}) AS {x}_avg, MAX({x}) AS {x}_max" for x in METRICS)}
                          FROM telemetry WHERE machine_id = ? AND ts > ? AND ts <= ?""", (mid, start, end))
        c = one(conn, """SELECT
            (SELECT COUNT(*) FROM error_event WHERE machine_id = :m AND ts > :f AND ts <= :t) AS errors,
            (SELECT COUNT(*) FROM failure_event WHERE machine_id = :m AND ts > :f AND ts <= :t) AS failures,
            (SELECT COUNT(*) FROM maintenance_event WHERE machine_id = :m AND ts > :f AND ts <= :t) AS maintenance""",
                {"m": mid, "f": start, "t": end})
        r = rf.get((mid, d))
        entry = {"machine": m, "telemetry": t, "events": c,
                 "risk": r and {"score": r["score"], "band": r["band"], "changes": r["changes"], "breaches": r["breaches"]}}
        if sid:
            from .operations import oee_for
            entry["oee"] = oee_for(conn, sid, start, end, machine_id=mid)
        out.append(entry)
    return {**meta(as_of, ("historical_source", "derived") + (("simulated",) if sid else ())),
            "from": start, "to": end, "machines": out,
            "note": "All machines are compared over the same window and the same as_of."}


# ---------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------

def api_lifecycle(conn, machine_id: int, query: dict) -> dict:
    machine = machine_or_404(conn, machine_id)
    as_of = as_of_from(query)
    start, end = period_from({**query, "period": query.get("period") or "90d"}, as_of)
    p = {"m": machine_id, "from": start, "to": end}
    items = []

    def add(_group, _type, _start, _end, _title, _prov, **detail):
        items.append({"id": f"{_group}-{len(items)}", "group": _group, "type": _type, "start": _start,
                      "end": _end, "title": _title, "provenance": _prov, "detail": detail})

    for r in rows(conn, "SELECT error_event_id, ts, error_code FROM error_event WHERE machine_id = :m AND ts > :from AND ts <= :to", p):
        add("errors", "point", r["ts"], None, r["error_code"], "historical_source", error_code=r["error_code"],
            error_event_id=r["error_event_id"])
    linked = {}
    for r in rows(conn, """SELECT f.failure_event_id, f.ts, f.component_code, x.maintenance_event_id
                           FROM failure_event f LEFT JOIN maintenance_event x ON x.machine_id = f.machine_id
                             AND x.ts = f.ts AND x.component_code = f.component_code
                           WHERE f.machine_id = :m AND f.ts > :from AND f.ts <= :to""", p):
        linked[r["maintenance_event_id"]] = r["failure_event_id"]
        add("failures", "point", r["ts"], None, f"Failure {r['component_code']}", "historical_source",
            component=r["component_code"], failure_event_id=r["failure_event_id"],
            same_time_maintenance_event_id=r["maintenance_event_id"])
    for r in rows(conn, "SELECT maintenance_event_id, ts, component_code FROM maintenance_event WHERE machine_id = :m AND ts > :from AND ts <= :to", p):
        corrective = r["maintenance_event_id"] in linked
        add("maintenance", "point", r["ts"], None,
            f"{'Corrective' if corrective else 'Scheduled'} replacement {r['component_code']}", "historical_source",
            component=r["component_code"], maintenance_event_id=r["maintenance_event_id"],
            classification=("corrective: recorded at the same time as a failure of the same component"
                            if corrective else "scheduled: no failure recorded at the same time"),
            duration="not recorded in the source")
    for r in rows(conn, """SELECT a.alert_id, a.triggered_ts, a.closed_ts, a.status, a.message, r.rule_code
                           FROM alert a JOIN alert_rule r ON r.alert_rule_id = a.alert_rule_id
                           WHERE a.machine_id = :m AND a.triggered_ts > :from AND a.triggered_ts <= :to""", p):
        add("alerts", "point", r["triggered_ts"], None, r["rule_code"], "derived", status=r["status"],
            message=r["message"], alert_id=r["alert_id"],
            closed=r["closed_ts"] if r["closed_ts"] and r["closed_ts"] <= as_of else None)
    # Anomaly episodes: consecutive mornings on which a rule breached (derived).
    d0, d1 = max("2015-01-09", report_day(start)), report_day(min(end, as_of) if end > as_of else end)
    if d0 <= d1:
        frame = riskmod.drift_frame(conn, d0, d1, [machine_id])["frame"]
        open_eps = {}
        for day in sorted({k[1] for k in frame}):
            rec = frame[(machine_id, day)]
            for metric in list(open_eps):
                if metric not in rec["breaches"]:
                    s, peak = open_eps.pop(metric)
                    add("anomalies", "range", f"{s} 06:00:00", f"{day} 06:00:00", f"{METRIC_LABELS[metric]} drift",
                        "derived", sensor=metric, peak_change_pct=round(peak, 1),
                        meaning="Mornings on which the 24 h average breached the rule versus the 7-day baseline")
            for metric in rec["breaches"]:
                ch = rec["changes"][metric]
                if metric in open_eps:
                    s, peak = open_eps[metric]
                    open_eps[metric] = (s, ch if abs(ch) > abs(peak) else peak)
                else:
                    prev = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
                    open_eps[metric] = (prev, ch)
        for metric, (s, peak) in open_eps.items():
            add("anomalies", "range", f"{s} 06:00:00", f"{d1} 06:00:00", f"{METRIC_LABELS[metric]} drift (ongoing)",
                "derived", sensor=metric, peak_change_pct=round(peak, 1), ongoing=True)
    if has_table(conn, "maintenance_plan"):
        for r in rows(conn, """SELECT plan_id, plan_type, title, planned_start, planned_end, status, technician_id, provenance
                               FROM maintenance_plan WHERE machine_id = :m AND planned_end > :from AND planned_start <= :to""", p):
            add("plans", "range", r["planned_start"], r["planned_end"], r["title"], r["provenance"], **r)
    sid = int_arg(query, "scenario")
    if sid:
        for r in rows(conn, """SELECT e.episode_id, e.kind, e.start_ts, e.end_ts, e.component_code, e.anchor, e.cause,
                                      t.full_name AS technician
                               FROM stop_episode e LEFT JOIN technician t ON t.technician_id = e.technician_id
                               WHERE e.scenario_id = :s AND e.machine_id = :m AND e.end_ts > :from AND e.start_ts <= :to
                                 AND e.anchor <> 'simulated' OR (e.scenario_id = :s AND e.machine_id = :m
                                 AND e.kind = 'INSPECTION' AND e.end_ts > :from AND e.start_ts <= :to)""", {**p, "s": sid}):
            add("simulated", "range", r["start_ts"], r["end_ts"], f"{r['kind'].title()} (simulated duration)", "simulated", **r)
    items.sort(key=lambda i: i["start"])
    groups = [
        {"id": "anomalies", "label": "Sensor anomalies", "provenance": "derived"},
        {"id": "alerts", "label": "Recorded alerts", "provenance": "derived"},
        {"id": "errors", "label": "Error events", "provenance": "historical_source"},
        {"id": "failures", "label": "Failures", "provenance": "historical_source"},
        {"id": "maintenance", "label": "Replacements", "provenance": "historical_source"},
        {"id": "plans", "label": "Planned work", "provenance": "user_entered"},
    ] + ([{"id": "simulated", "label": "Stops (simulated)", "provenance": "simulated"}] if sid else [])
    return {**meta(as_of, ("historical_source", "derived") + (("simulated",) if sid else ())),
            "machine": machine, "from": start, "to": end, "groups": groups, "items": items,
            "causality_note": "Events are shown together in time. Proximity does not prove that one caused another."}
