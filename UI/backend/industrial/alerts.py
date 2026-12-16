"""
Recorded alerts and the alert rules behind them (Person 5's T-13 seeds and
T-15 trigger, read by the extended application). READ-ONLY: every function
here runs on the read-only connection of a GET request; nothing is written.

Two writers fill the same alert table:

  * reading-level alerts: the database trigger trg_telemetry_check_alert_rules
    (schema.sql, T-15) opens one when an INSERTed telemetry reading breaches
    an active alert_rule. It always stores the triggering reading in
    alert.telemetry_id.
  * check-in alerts: the daily check-in (predictive.generate, Rayan's model)
    records one when the 24-hour average drifts beyond a baseline rule at
    06:00. It stores telemetry_id = NULL.

schema.sql documents telemetry_id as "triggering reading; NULL for
derived/baseline alerts", so the origin shown here is read from that column;
it is not a separate field in the database.

observed_value means different things per rule type, as the trigger stores it:
  absolute_threshold  the reading itself (same unit as the sensor)
  baseline_deviation  percent change versus a 7-day baseline
For a reading-level baseline alert the baseline is recomputed here with the
trigger's own formula (mean of the machine's readings in [ts - 7 days, ts)),
so the boundary and the reading can be shown next to the stored percentage.

Coexistence (migration 007, local proposal): alert_rule.evaluation_mode says
which evaluator applies a rule ('reading' = the trigger, 'daily_average' =
the check-in, 'both'). The rules list reports the evaluator that ACTUALLY
applies each rule in this database: the installed trigger text and the
column decide, not the rule's name. Without 007 the trigger applies every
active rule, and the list says so.
"""
from datetime import timedelta

from .common import BadRequest, NotFound, DATA_END, as_of_from, int_arg, one, parse_ts, rows, ts, METRIC_LABELS
from . import rules as extension_rules

ORIGIN = {
    "reading": "Database trigger (T-15): one telemetry reading breached an active rule",
    "checkin": "Daily check-in (predictive model): 24 h average vs 7-day baseline at 06:00",
}

MANAGED_BY = {
    "reading": "Administrator in Recorded alerts: acknowledge, resolve or dismiss with a reason (never closed automatically)",
    "checkin": "Daily check-in: Record tasks closes it when the component is replaced or the 24 h average is back to normal; a technician ticks it",
}

OPS = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b}

CALCULATION = {
    ("trigger", "absolute_threshold"): "each inserted reading compared with the threshold",
    ("trigger", "baseline_deviation"): "each inserted reading vs the mean of the machine's readings in the 7 days before it",
    ("checkin", "baseline_deviation"): "24-hour average at 06:00 vs the mean of the 7 days before it",
}


def rule_setup(conn) -> dict:
    """Which evaluator applies which rule in THIS database (column and installed trigger text)."""
    sql = one(conn, "SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = 'trg_telemetry_check_alert_rules'")
    has_mode = extension_rules.has_evaluation_mode(conn)
    per_source = one(conn, "SELECT 1 AS x FROM sqlite_master WHERE type = 'index' "
                           "AND name = 'ux_alert_one_active_per_rule_source'") is not None
    return {"trigger_installed": sql is not None, "has_mode": has_mode,
            "trigger_respects_modes": bool(sql and "evaluation_mode" in sql["sql"]),
            "unique_per_source": per_source}


def uniqueness_text(setup: dict) -> str:
    if setup["unique_per_source"]:
        return ("At most one open or acknowledged alert per machine, rule and source "
                "(ux_alert_one_active_per_rule_source, migration 008): the trigger and the check-in can each hold "
                "one for the same rule, but neither can hold two.")
    return "At most one open or acknowledged alert per machine and rule (ux_alert_one_active_per_rule)."


def evaluators(setup: dict, rule: dict) -> list:
    """['trigger'] / ['checkin'] / both, for one alert_rule row as this database evaluates it."""
    if not rule["is_active"]:
        return []
    mode = rule.get("evaluation_mode") or "both"
    out = []
    if setup["trigger_installed"] and (not setup["trigger_respects_modes"] or mode in ("reading", "both")):
        out.append("trigger")
    if rule["rule_type"] == "baseline_deviation" and (not setup["has_mode"] or mode in ("daily_average", "both")):
        out.append("checkin")
    return out

ALERT_SQL = """
SELECT a.alert_id, a.status, a.triggered_ts, a.acknowledged_ts, a.closed_ts, a.observed_value, a.message,
       a.telemetry_id, a.machine_id, m.machine_name, p.plant_id, p.city AS plant_city,
       r.alert_rule_id, r.rule_code, r.description AS rule_description, r.rule_type, r.metric,
       r.operator, r.threshold, r.severity, r.is_active AS rule_is_active, {mode} AS evaluation_mode,
       t.ts AS reading_ts, t.volt, t.rotate, t.pressure, t.vibration,
       (SELECT COUNT(*) FROM work_order w WHERE w.alert_id = a.alert_id) AS work_orders
FROM alert a
JOIN alert_rule r ON r.alert_rule_id = a.alert_rule_id
JOIN machine m    ON m.machine_id = a.machine_id
JOIN plant p      ON p.plant_id = m.plant_id
LEFT JOIN telemetry t ON t.telemetry_id = a.telemetry_id AND t.machine_id = a.machine_id
WHERE (:as_of IS NULL OR a.triggered_ts <= :as_of)
  AND (:plant IS NULL OR p.plant_id = :plant)
  AND (:machine IS NULL OR a.machine_id = :machine)
  AND (:origin IS NULL OR (:origin = 'reading') = (a.telemetry_id IS NOT NULL))
  AND (:rule IS NULL OR r.rule_code = :rule)
"""

STATES = ("active", "closed", "all", "open", "acknowledged", "resolved", "dismissed")  # the last four: current status
ORIGINS = ("reading", "checkin", "all")


def origin_of(telemetry_id) -> str:
    return "reading" if telemetry_id is not None else "checkin"


def rule_owner(rule_code: str) -> str:
    """'extension' for the extended application's own rules (industrial/rules.py), else 'team'."""
    return "extension" if rule_code in extension_rules.EXTENSION_CODES else "team"


def trigger_baseline(conn, machine_id: int, ts: str, metric: str):
    """Mean of the machine's readings in [ts - 7 days, ts): the trigger's baseline (schema.sql)."""
    if metric not in METRIC_LABELS:
        raise BadRequest(f"unknown metric {metric!r}")
    r = one(conn, f"""SELECT AVG({metric}) AS base, COUNT(*) AS n FROM telemetry
                       WHERE machine_id = ? AND ts >= datetime(?, '-7 days') AND ts < ?""",
            (machine_id, ts, ts))       # metric is one of four fixed column names, checked above
    return r["base"], r["n"]


def active_at(a: dict, as_of) -> bool:
    """Open or acknowledged on that moment (or now, without as_of)."""
    if as_of is None:
        return a["status"] in ("open", "acknowledged")
    return a["triggered_ts"] <= as_of and (a["closed_ts"] is None or a["closed_ts"] > as_of)


def recovery(conn, a: dict, as_of) -> dict | None:
    """Read-only evidence for an ACTIVE immediate alert: the machine's latest reading of that sensor
    (at as_of, or the latest of all) and whether it is back inside the rule. Never closes anything."""
    if origin_of(a["telemetry_id"]) != "reading" or not active_at(a, as_of):
        return None
    metric = a["metric"]
    if metric not in METRIC_LABELS:
        return None
    last = one(conn, f"SELECT ts, {metric} AS value FROM telemetry WHERE machine_id = ? AND ts <= ? "
                     "ORDER BY ts DESC LIMIT 1", (a["machine_id"], as_of or "9999-12-31 23:59:59"))
    if last is None or last["ts"] <= a["triggered_ts"]:
        return {"latest": None, "note": "No reading after the alert yet."}
    if a["rule_type"] == "absolute_threshold":
        compared = last["value"]
    else:
        base, _ = trigger_baseline(conn, a["machine_id"], last["ts"], metric)
        compared = None if not base else 100.0 * (last["value"] - base) / base
    breach = compared is not None and OPS[a["operator"]](compared, a["threshold"])
    later = one(conn, f"""SELECT COUNT(*) AS n FROM telemetry WHERE machine_id = ? AND ts > ? AND ts <= ?""",
                (a["machine_id"], a["triggered_ts"], last["ts"]))["n"]
    return {"latest": {"ts": last["ts"], "value": last["value"], "compared": compared},
            "readings_since_alert": later, "still_breaching": breach,
            "note": ("The latest reading still breaches the rule." if breach else
                     "The latest reading is back inside the rule. This is evidence of recovery only: an immediate "
                     "alert stays open until an administrator resolves or dismisses it.")}


def describe(conn, a: dict, as_of) -> dict:
    """One alert as the interface shows it: fields from the database plus clearly derived ones."""
    origin = origin_of(a["telemetry_id"])
    metric = a["metric"]
    out = {
        "alert_id": a["alert_id"], "status": a["status"], "active": active_at(a, as_of),
        "triggered_ts": a["triggered_ts"], "acknowledged_ts": a["acknowledged_ts"], "closed_ts": a["closed_ts"],
        "message": a["message"], "origin": origin,
        "machine": {"machine_id": a["machine_id"], "machine_name": a["machine_name"]},
        "plant": {"plant_id": a["plant_id"], "city": a["plant_city"]},
        "rule": {"alert_rule_id": a["alert_rule_id"], "rule_code": a["rule_code"],
                 "description": a["rule_description"], "rule_type": a["rule_type"], "metric": metric,
                 "metric_label": METRIC_LABELS.get(metric, metric), "operator": a["operator"],
                 "threshold": a["threshold"], "severity": a["severity"], "is_active": bool(a["rule_is_active"]),
                 "owner": rule_owner(a["rule_code"]), "evaluation_mode": a["evaluation_mode"]},
        "system": "immediate" if origin == "reading" else "predictive",
        "managed_by": MANAGED_BY[origin],
        "observed_value": a["observed_value"],
        "observed_kind": "reading" if a["rule_type"] == "absolute_threshold" else "deviation_pct",
        "work_orders": a["work_orders"],
        # The 2015 dataset ends at DATA_END; a later alert can only come from a reading inserted afterwards
        # (a live or demonstration reading), never from the historical source.
        "after_history": a["triggered_ts"] > DATA_END,
        "reading": None, "baseline": None,
        "recovery": recovery(conn, a, as_of),
    }
    if a["observed_value"] is not None:
        # Margin beyond the threshold, in the unit of observed_value (sensor unit or percentage points).
        out["margin"] = a["observed_value"] - a["threshold"]
    if origin == "reading" and a["reading_ts"] is not None:
        out["reading"] = {"telemetry_id": a["telemetry_id"], "ts": a["reading_ts"],
                          "values": {m: a[m] for m in ("volt", "rotate", "pressure", "vibration")},
                          "value": a[metric]}
        if a["rule_type"] == "baseline_deviation":
            base, n = trigger_baseline(conn, a["machine_id"], a["reading_ts"], metric)
            out["baseline"] = {
                "window": "readings in [ts - 7 days, ts)",
                "from": ts(parse_ts(a["reading_ts"]) - timedelta(days=7)), "to": a["reading_ts"],
                "readings": n, "mean": base,
                "boundary": None if not base else base * (1 + a["threshold"] / 100.0),
            }
    return out


def with_companion(d: dict, pairs: dict) -> dict:
    """Add the other system's active alert for the same machine and rule, if there is one."""
    other = [x for x in pairs.get((d["machine"]["machine_id"], d["rule"]["rule_code"]), ())
             if x["alert_id"] != d["alert_id"] and d["active"]]
    d["companion"] = ({"alert_id": other[0]["alert_id"], "origin": origin_of(other[0]["telemetry_id"]),
                       "status": other[0]["status"]} if other else None)
    return d


def api_alerts(conn, req) -> dict:
    """GET /api/alerts: recorded alerts with their rule, origin and evidence, plus a summary."""
    q = req.query
    every_date = q.get("all") in ("1", "true")
    as_of = None if every_date else as_of_from(q)
    state = q.get("state") or "all"
    origin = q.get("origin") or "all"
    if state not in STATES:
        raise BadRequest(f"state must be one of {', '.join(STATES)}")
    if origin not in ORIGINS:
        raise BadRequest(f"origin must be one of {', '.join(ORIGINS)}")
    plant = int_arg(q, "plant", None, 1, 10_000)
    machine = int_arg(q, "machine", None, 1, 1_000_000)
    limit = int_arg(q, "limit", 200, 1, 1000)
    rule = (q.get("rule") or "").strip() or None
    if rule is not None and one(conn, "SELECT 1 AS x FROM alert_rule WHERE rule_code = ?", (rule,)) is None:
        raise NotFound(f"alert rule {rule!r} not found")
    if machine is not None and one(conn, "SELECT 1 AS x FROM machine WHERE machine_id = ?", (machine,)) is None:
        raise NotFound(f"machine {machine} not found")
    if plant is not None and one(conn, "SELECT 1 AS x FROM plant WHERE plant_id = ?", (plant,)) is None:
        raise NotFound(f"plant {plant} not found")
    params = {"as_of": as_of, "plant": plant, "machine": machine,
              "origin": None if origin == "all" else origin, "rule": rule}
    mode = "r.evaluation_mode" if extension_rules.has_evaluation_mode(conn) else "NULL"
    found = rows(conn, ALERT_SQL.format(mode=mode) + " ORDER BY a.triggered_ts DESC, a.alert_id DESC", params)
    selected = [a for a in found if state == "all"
                or (a["status"] == state if state not in ("active", "closed") else active_at(a, as_of) == (state == "active"))]

    active = [a for a in found if active_at(a, as_of)]
    def count_by(key, items):
        out = {}
        for a in items:
            out[key(a)] = out.get(key(a), 0) + 1
        return out
    summary = {
        "recorded": len(found),
        "active": len(active),
        "active_machines": len({a["machine_id"] for a in active}),
        "active_plants": sorted({a["plant_city"] for a in active}),
        "active_by_origin": count_by(lambda a: origin_of(a["telemetry_id"]), active),
        "active_by_severity": count_by(lambda a: a["severity"], active),
        "active_by_sensor": count_by(lambda a: a["metric"], active),
        "active_by_rule": count_by(lambda a: a["rule_code"], active),
        "recorded_by_origin": count_by(lambda a: origin_of(a["telemetry_id"]), found),
    }
    # The same machine and rule active in BOTH systems (possible after migration 008): two independent
    # findings, which may still describe one physical condition. Each alert names its companion.
    by_pair = {}
    for a in active:
        by_pair.setdefault((a["machine_id"], a["rule_code"]), []).append(a)
    pairs = {k: v for k, v in by_pair.items() if len({origin_of(x["telemetry_id"]) for x in v}) > 1}
    summary["active_same_rule_both_sources"] = [
        {"machine_id": m, "rule_code": code, "alert_ids": sorted(x["alert_id"] for x in v)}
        for (m, code), v in sorted(pairs.items())]
    if as_of is not None:
        last_week = rows(conn, """SELECT COUNT(*) AS n FROM alert a JOIN machine m ON m.machine_id = a.machine_id
                                  WHERE a.triggered_ts > datetime(:as_of, '-7 days') AND a.triggered_ts <= :as_of
                                    AND (:plant IS NULL OR m.plant_id = :plant)
                                    AND (:machine IS NULL OR a.machine_id = :machine)""", params)[0]["n"]
        summary["raised_last_7_days"] = last_week
    later = None
    if as_of is not None:
        later = one(conn, """SELECT COUNT(*) AS n FROM alert a JOIN machine m ON m.machine_id = a.machine_id
                             WHERE a.triggered_ts > :as_of AND (:plant IS NULL OR m.plant_id = :plant)
                               AND (:machine IS NULL OR a.machine_id = :machine)""", params)["n"]
    return {
        "as_of": as_of, "all_dates": every_date, "filters": {"plant": plant, "machine": machine,
                                                             "state": state, "origin": origin, "rule": rule},
        "unique_per_source": rule_setup(conn)["unique_per_source"],
        "summary": summary,
        "raised_after_as_of": later,
        "alerts": [with_companion(describe(conn, a, as_of), pairs) for a in selected[:limit]],
        "truncated": len(selected) > limit,
        "origins": ORIGIN,
        "managed_by": MANAGED_BY,
        "note": ("Recorded alerts are rows of the alert table. They are not recalculated here: a reading-level "
                 "alert was written by the database trigger when a reading was inserted; a check-in alert was "
                 "recorded by the daily check-in. Neither is a work order."),
    }


def api_alert_rules(conn, req) -> dict:
    """GET /api/alert-rules: every row of alert_rule and which evaluator applies it."""
    out = []
    setup = rule_setup(conn)
    mode = "evaluation_mode" if setup["has_mode"] else "NULL AS evaluation_mode"
    for r in rows(conn, f"""SELECT alert_rule_id, rule_code, description, rule_type, metric, operator,
                                   threshold, severity, is_active, {mode} FROM alert_rule ORDER BY alert_rule_id"""):
        r["is_active"] = bool(r["is_active"])
        r["metric_label"] = METRIC_LABELS.get(r["metric"], r["metric"])
        r["owner"] = rule_owner(r["rule_code"])
        r["evaluated_by"] = evaluators(setup, r)
        r["calculation"] = [CALCULATION[(e, r["rule_type"])] for e in r["evaluated_by"]
                            if (e, r["rule_type"]) in CALCULATION]
        r["recorded_alerts"] = one(conn, "SELECT COUNT(*) AS n FROM alert WHERE alert_rule_id = ?",
                                   (r["alert_rule_id"],))["n"]
        out.append(r)
    return {
        "rules": out,
        "trigger_installed": setup["trigger_installed"],
        "evaluation_modes": setup["has_mode"],
        "trigger_respects_modes": setup["trigger_respects_modes"],
        "unique_per_source": setup["unique_per_source"],
        "uniqueness": uniqueness_text(setup),
        "classification": (
            "Migration 007 is applied: each rule's evaluation_mode decides which system applies it."
            if setup["has_mode"] and (setup["trigger_respects_modes"] or not setup["trigger_installed"]) else
            "Rules are not classified in this database (migration 007 not applied): the trigger applies EVERY "
            "active rule to single readings, including the check-in's 24-hour-average rules."),
        "evaluators": {
            "trigger": ("Immediate condition monitoring. trg_telemetry_check_alert_rules (schema.sql, T-15): runs AFTER "
                        "INSERT ON telemetry for every new reading and every active rule"
                        + (" whose evaluation_mode is 'reading' or 'both' (migration 007)" if setup["trigger_respects_modes"]
                           else "") + ". absolute_threshold: the reading itself; "
                        "baseline_deviation: the reading vs the mean of the machine's readings in the preceding 7 days. "
                        + uniqueness_text(setup)),
            "checkin": ("Predictive maintenance. Daily check-in (predictive.py): at 06:00, for baseline_deviation rules "
                        + ("whose evaluation_mode is 'daily_average' or 'both' " if setup["has_mode"] else "")
                        + "only, the 24-hour average vs the mean of the 7 days before it; machines maintained in the "
                        "last 7 days are skipped. Writes only when an administrator presses Record tasks, and then "
                        "only manages its own alerts (telemetry_id NULL)."),
        },
        "historical_load": ("ingest.py switches the trigger off while it loads the 2015 history (unless "
                            "--with-alert-triggers is given), so the historical readings created no alerts."),
    }
