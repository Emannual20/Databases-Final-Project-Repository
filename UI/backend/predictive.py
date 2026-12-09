"""
UI/backend/predictive.py  |  Predictive maintenance and the technicians' daily report

Every morning at 06:00 (data time; the data is from 2015, so "today" is a
date the user picks) the algorithm looks at every machine:

  1. Drift: the average of each sensor over the last 24 h, compared with
     the machine's own baseline (the 7 days before that). The thresholds
     are rows in alert_rule (rule_type 'baseline_deviation'), not code.
  2. Errors: which error codes the machine logged in the last 24 h.
  3. Recent work: machines maintained in the last 7 days are skipped,
     because the repair itself shifts the baseline.

A breached rule opens an alert (table alert). The task's kind:
  * maintenance  the drift AND the error code that belongs to the same
                 component. In the 2015 backtest ~95 % of these machines
                 failed within 24 h.
  * inspection   the drift alone: an early warning. (Any drift, with or
                 without the error: 20-35 % failed within 24 h.)

Sensor -> component -> error code, measured on the 2015 data (Q4 and the
backtest described in UI/README.md):
    volt up       -> comp1 -> error1
    rotate down   -> comp2 -> error2, error3
    pressure up   -> comp3 -> error4
    vibration up  -> comp4 -> error5

Task life cycle (all in the alert table, timestamps are data time):
  pending    status 'open'
  inspected  a technician ticked it: 'resolved', acknowledged_ts = closed_ts
             = that morning's 06:00. Unticking reopens it.
  fixed      the component was replaced (maintenance_event) after the alert
             was raised: closed automatically, 'resolved', acknowledged_ts NULL
  normal     on a later morning the drift is gone: closed automatically,
             'dismissed'
A report shows every task pending that morning plus the ones closed in the
24 h before it, so nothing disappears without a reason.
"""
from datetime import date as Date

READING_TIME = "06:00:00"           # the daily report is made at the 06:00 reading
FIRST_DAY = Date(2015, 1, 9)        # first day with a full 8 days of history
LAST_DAY = Date(2016, 1, 1)
DEFAULT_DAY = Date(2015, 3, 31)     # the demo morning (see queries.sql)

# Domain knowledge per sensor. The source data anonymises the components
# (comp1..comp4), so the tools are generic suggestions to adapt on site.
SIGNALS = {
    "volt": {
        "label": "Voltage", "component": "comp1", "errors": ("error1",),
        "specialty": "Electrical",
        "tools": "Multimeter and power-supply diagnostics",
    },
    "rotate": {
        "label": "Rotation speed", "component": "comp2", "errors": ("error2", "error3"),
        "specialty": "Mechanical",
        "tools": "Tachometer; check drive belt, bearings and spindle",
    },
    "pressure": {
        "label": "Pressure", "component": "comp3", "errors": ("error4",),
        "specialty": "Hydraulics",
        "tools": "Pressure gauge; check valves, seals and hoses",
    },
    "vibration": {
        "label": "Vibration", "component": "comp4", "errors": ("error5",),
        "specialty": "Vibration analysis",
        "tools": "Vibration analyser; check mounting bolts, alignment and balance",
    },
}

# Seeded only when alert_rule has no baseline_deviation rules yet (backlog
# T-13 may replace them). Thresholds from the backtest in UI/README.md:
# each catches 96-100 % of the matching failures one day ahead.
DEFAULT_RULES = [
    ("VOLT_DRIFT", "Voltage 24 h average at least 8 % above the machine's 7-day baseline",
     "volt", ">=", 8.0),
    ("ROTATE_DROP", "Rotation 24 h average at least 10 % below the machine's 7-day baseline",
     "rotate", "<=", -10.0),
    ("PRESSURE_DRIFT", "Pressure 24 h average at least 15 % above the machine's 7-day baseline",
     "pressure", ">=", 15.0),
    ("VIBRATION_DRIFT", "Vibration 24 h average at least 15 % above the machine's 7-day baseline",
     "vibration", ">=", 15.0),
]

OPS = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
       "<": lambda a, b: a < b, "<=": lambda a, b: a <= b}


def parse_day(text) -> Date:
    """'YYYY-MM-DD' -> date inside the data range, else ValueError."""
    if text in (None, ""):
        return DEFAULT_DAY
    day = Date.fromisoformat(str(text))
    if not FIRST_DAY <= day <= LAST_DAY:
        raise ValueError(f"date must be between {FIRST_DAY} and {LAST_DAY}")
    return day


def as_of(day: Date) -> str:
    return f"{day.isoformat()} {READING_TIME}"


def ensure_rules(conn) -> int:
    """Insert DEFAULT_RULES if no baseline_deviation rule exists. Returns rows added."""
    if conn.execute("SELECT 1 FROM alert_rule WHERE rule_type = 'baseline_deviation'").fetchone():
        return 0
    with conn:
        conn.executemany("""
            INSERT INTO alert_rule (rule_code, description, rule_type, metric, operator, threshold, severity)
            VALUES (?, ?, 'baseline_deviation', ?, ?, ?, 'warning')
        """, DEFAULT_RULES)
    return len(DEFAULT_RULES)


# ---------------------------------------------------------------------
# 1. Detect
# ---------------------------------------------------------------------

# Per machine: 24 h average and 7-day baseline of every sensor. Joining
# through machine lets SQLite use the UNIQUE (machine_id, ts) index.
FEATURES_SQL = """
WITH w AS (SELECT datetime(:as_of)              AS t_now,
                  datetime(:as_of, '-24 hours') AS t_24h,
                  datetime(:as_of, '-8 days')   AS t_8d)
SELECT m.machine_id,
       AVG(CASE WHEN t.ts >  w.t_24h THEN t.volt      END) AS volt_recent,
       AVG(CASE WHEN t.ts <= w.t_24h THEN t.volt      END) AS volt_base,
       AVG(CASE WHEN t.ts >  w.t_24h THEN t.rotate    END) AS rotate_recent,
       AVG(CASE WHEN t.ts <= w.t_24h THEN t.rotate    END) AS rotate_base,
       AVG(CASE WHEN t.ts >  w.t_24h THEN t.pressure  END) AS pressure_recent,
       AVG(CASE WHEN t.ts <= w.t_24h THEN t.pressure  END) AS pressure_base,
       AVG(CASE WHEN t.ts >  w.t_24h THEN t.vibration END) AS vibration_recent,
       AVG(CASE WHEN t.ts <= w.t_24h THEN t.vibration END) AS vibration_base
FROM w
CROSS JOIN machine m
JOIN telemetry t ON t.machine_id = m.machine_id
                AND t.ts > w.t_8d AND t.ts <= w.t_now
GROUP BY m.machine_id
"""


def errors_last_24h(conn, ts: str) -> dict:
    """{machine_id: {error_code: count}} for the 24 h up to ts."""
    out = {}
    for mid, code, n in conn.execute("""
        SELECT machine_id, error_code, COUNT(*) FROM error_event
        WHERE ts > datetime(?, '-24 hours') AND ts <= datetime(?)
        GROUP BY machine_id, error_code
    """, (ts, ts)):
        out.setdefault(mid, {})[code] = n
    return out


def recently_maintained(conn, ts: str) -> set:
    """Machines with any maintenance in the 7 days up to ts."""
    return {r[0] for r in conn.execute("""
        SELECT DISTINCT machine_id FROM maintenance_event
        WHERE ts > datetime(?, '-7 days') AND ts <= datetime(?)
    """, (ts, ts))}


def checkin_rule_filter(conn) -> str:
    """Coexistence with the T-15 trigger (migration 007, local proposal): where
    alert_rule.evaluation_mode exists, the check-in reads only the rules meant
    for the 24 h average ('daily_average' or 'both'). Without the column every
    baseline rule is read, as before."""
    if any(r[1] == "evaluation_mode" for r in conn.execute("PRAGMA table_info(alert_rule)")):
        return " AND evaluation_mode IN ('daily_average', 'both')"
    return ""


def alerts_unique_per_source(conn) -> bool:
    """Migration 008 (local proposal): the database allows one active alert per
    machine, rule AND source (ux_alert_one_active_per_rule_source). Then an
    active trigger alert no longer stops the check-in recording its own."""
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' "
                        "AND name = 'ux_alert_one_active_per_rule_source'").fetchone() is not None


def detect(conn, day: Date) -> list:
    """Every (machine, rule) breach on this morning, with its evidence."""
    ts = as_of(day)
    rules = conn.execute("""
        SELECT alert_rule_id, rule_code, metric, operator, threshold
        FROM alert_rule WHERE rule_type = 'baseline_deviation' AND is_active = 1
    """ + checkin_rule_filter(conn)).fetchall()
    errors = errors_last_24h(conn, ts)
    maintained = recently_maintained(conn, ts)

    findings = []
    for f in conn.execute(FEATURES_SQL, {"as_of": ts}):
        f = dict(f)
        mid = f["machine_id"]
        if mid in maintained:
            continue
        for rule in rules:
            metric = rule["metric"]
            recent, base = f[f"{metric}_recent"], f[f"{metric}_base"]
            if recent is None or not base:
                continue
            change = 100.0 * (recent - base) / base
            if not OPS[rule["operator"]](change, rule["threshold"]):
                continue
            sig = SIGNALS[metric]
            matching = {c: n for c, n in errors.get(mid, {}).items() if c in sig["errors"]}
            findings.append({
                "machine_id": mid, "rule": dict(rule), "change_pct": round(change, 1),
                "matching_errors": matching,
                "message": summary(metric, change, matching),
            })
    return findings


def summary(metric: str, change: float, matching: dict) -> str:
    sig = SIGNALS[metric]
    text = f"{sig['label']} {change:+.1f} % against its 7-day normal"
    if matching:
        errs = ", ".join(f"{c} ×{n}" for c, n in sorted(matching.items()))
        text += f", with {errs} in the last 24 h. {sig['component']} is likely to fail soon"
    else:
        text += f". Early sign of wear on {sig['component']}"
    return text + "."


# ---------------------------------------------------------------------
# 2. Generate the day's alerts (idempotent)
# ---------------------------------------------------------------------

def generate(conn, day: Date) -> dict:
    """Open an alert for every new breach. Safe to run again for the same day:
    a breach already covered by an active alert, or by an alert raised (and
    maybe ticked) this morning, is not raised twice.

    Ownership (coexistence with the T-15 trigger): the check-in manages only
    its own alerts, the ones with telemetry_id IS NULL. An alert the trigger
    opened (telemetry_id = the reading) is never closed, adopted or counted
    here. With migration 008 the database keeps one active alert per machine,
    rule and source, so the check-in records its own alert even when the
    trigger already has one for the same rule (VIB_BASELINE_30). On a database
    without 008, ux_alert_one_active_per_rule allows no second active alert:
    such a finding is counted as held_by_immediate_alert and not written."""
    ts = as_of(day)
    created = carried = fixed = normal = held = 0
    per_source = alerts_unique_per_source(conn)
    findings = detect(conn, day)
    firing = {(f["machine_id"], f["rule"]["alert_rule_id"]) for f in findings}
    maintained = recently_maintained(conn, ts)
    older_open = conn.execute("""
        SELECT a.alert_id, a.machine_id, a.alert_rule_id, a.triggered_ts, r.metric
        FROM alert a JOIN alert_rule r ON r.alert_rule_id = a.alert_rule_id
        WHERE a.status IN ('open', 'acknowledged') AND a.triggered_ts < ?
          AND a.telemetry_id IS NULL
    """, (ts,)).fetchall()

    with conn:
        for a in older_open:
            comp = SIGNALS.get(a["metric"], {}).get("component")
            repaired = conn.execute("""
                SELECT MIN(ts) FROM maintenance_event
                WHERE machine_id = ? AND component_code = ? AND ts > ? AND ts <= ?
            """, (a["machine_id"], comp, a["triggered_ts"], ts)).fetchone()[0]
            if repaired:
                conn.execute("""UPDATE alert SET status = 'resolved', closed_ts = ?, acknowledged_ts = NULL
                                WHERE alert_id = ?""", (repaired, a["alert_id"]))
                fixed += 1
            elif (a["machine_id"], a["alert_rule_id"]) not in firing and a["machine_id"] not in maintained:
                conn.execute("""UPDATE alert SET status = 'dismissed', closed_ts = ?
                                WHERE alert_id = ?""", (ts, a["alert_id"]))
                normal += 1

        for f in findings:
            rid = f["rule"]["alert_rule_id"]
            if conn.execute("""
                SELECT 1 FROM alert
                WHERE machine_id = ? AND alert_rule_id = ? AND telemetry_id IS NULL
                  AND (status IN ('open', 'acknowledged') OR triggered_ts = ?)
            """, (f["machine_id"], rid, ts)).fetchone():
                carried += 1
                continue
            if not per_source and conn.execute("""
                SELECT 1 FROM alert
                WHERE machine_id = ? AND alert_rule_id = ? AND telemetry_id IS NOT NULL
                  AND status IN ('open', 'acknowledged')
            """, (f["machine_id"], rid)).fetchone():
                held += 1
                continue
            conn.execute("""
                INSERT INTO alert (machine_id, alert_rule_id, telemetry_id, triggered_ts,
                                   observed_value, message, status)
                VALUES (?, ?, NULL, ?, ?, ?, 'open')
            """, (f["machine_id"], rid, ts, f["change_pct"], f["message"]))
            created += 1
    return {"created": created, "already_known": carried,
            "closed_fixed": fixed, "closed_back_to_normal": normal,
            "held_by_immediate_alert": held}


# ---------------------------------------------------------------------
# 3. The daily report
# ---------------------------------------------------------------------

def daily_report(conn, day: Date) -> dict:
    """Tasks pending on this morning (raised on or before it, not closed
    before it), plus the ones closed in the 24 h up to it. Only the check-in's
    own alerts (telemetry_id IS NULL) are tasks; the T-15 trigger's alerts are
    shown separately as immediate alerts."""
    ts = as_of(day)
    alerts = [dict(r) for r in conn.execute("""
        SELECT a.alert_id, a.machine_id, a.triggered_ts, a.observed_value, a.message,
               a.status, a.closed_ts, a.acknowledged_ts,
               r.rule_code, r.metric,
               m.machine_name, m.model, mt.name AS machine_type,
               p.plant_id, p.city
        FROM alert a
        JOIN alert_rule r    ON r.alert_rule_id = a.alert_rule_id
        JOIN machine m       ON m.machine_id = a.machine_id
        JOIN machine_type mt ON mt.source_model = m.model
        JOIN plant p         ON p.plant_id = m.plant_id
        WHERE a.triggered_ts <= :ts AND a.telemetry_id IS NULL
          AND (a.closed_ts IS NULL OR a.closed_ts > datetime(:ts, '-24 hours'))
    """, {"ts": ts})]

    # Technicians per plant: specialty match first, then home plant.
    staff = {}
    for r in conn.execute("""
        SELECT a.plant_id, t.full_name, t.specialty, a.is_home_plant
        FROM technician_assignment a
        JOIN technician t ON t.technician_id = a.technician_id AND t.is_active = 1
    """):
        staff.setdefault(r["plant_id"], []).append(dict(r))

    tasks = []
    for a in alerts:
        sig = SIGNALS.get(a["metric"], {})
        codes = sig.get("errors", ())
        # Kind is recomputed from the data: did the matching error occur in
        # the 24 h before the alert was raised?
        has_error = bool(codes) and conn.execute(f"""
            SELECT 1 FROM error_event
            WHERE machine_id = ? AND ts > datetime(?, '-24 hours') AND ts <= ?
              AND error_code IN ({",".join("?" * len(codes))})
        """, (a["machine_id"], a["triggered_ts"], a["triggered_ts"], *codes)).fetchone() is not None
        kind = "maintenance" if has_error else "inspection"
        comp = sig.get("component", "?")
        prepare = ([f"Spare {comp}: replacement is likely", sig.get("tools", ""),
                    "Plan a short machine stop with the line lead"]
                   if kind == "maintenance" else
                   [sig.get("tools", ""), f"Spare {comp} in the van, in case"])
        candidates = sorted(staff.get(a["plant_id"], []),
                            key=lambda s: (s["specialty"] != sig.get("specialty"),
                                           -s["is_home_plant"], s["full_name"]))
        tech = candidates[0] if candidates else None
        if a["closed_ts"] is None or a["closed_ts"] > ts:
            state = "pending"
        elif a["status"] == "dismissed":
            state = "normal"
        elif a["acknowledged_ts"] is not None:
            state = "inspected"
        else:
            state = "fixed"
        tasks.append({
            "alert_id": a["alert_id"],
            "kind": kind,
            "machine": {"machine_id": a["machine_id"], "machine_name": a["machine_name"],
                        "model": a["model"], "machine_type": a["machine_type"]},
            "plant": {"plant_id": a["plant_id"], "city": a["city"]},
            "component": comp,
            "signal": sig.get("label", a["metric"]),
            "change_pct": a["observed_value"],
            "problem": a["message"],
            "prepare": [p for p in prepare if p],
            "technician": tech and {"name": tech["full_name"], "specialty": tech["specialty"]},
            "raised": a["triggered_ts"],
            "carried_over": a["triggered_ts"] < ts,
            "state": state,
            "closed": a["closed_ts"] if state != "pending" else None,
        })

    tasks.sort(key=lambda t: (t["state"] != "pending", t["plant"]["plant_id"],
                              t["kind"] != "maintenance", -abs(t["change_pct"] or 0)))
    return {
        "date": day.isoformat(),
        "as_of": ts,
        "counts": {
            "pending": sum(t["state"] == "pending" for t in tasks),
            "maintenance": sum(t["state"] == "pending" and t["kind"] == "maintenance" for t in tasks),
            "inspection": sum(t["state"] == "pending" and t["kind"] == "inspection" for t in tasks),
            "inspected": sum(t["state"] == "inspected" for t in tasks),
            "closed_automatically": sum(t["state"] in ("fixed", "normal") for t in tasks),
        },
        "tasks": tasks,
    }


def set_inspected(conn, alert_id: int, inspected: bool, day: Date) -> dict:
    """Tick (resolve) or untick (reopen) a task on the given morning."""
    ts = as_of(day)
    row = conn.execute("SELECT status, triggered_ts, acknowledged_ts FROM alert WHERE alert_id = ?",
                       (alert_id,)).fetchone()
    if row is None:
        raise LookupError(f"task {alert_id} not found")
    if row["triggered_ts"] > ts:
        raise ValueError("this task was raised after that date")
    if not inspected and not (row["status"] == "resolved" and row["acknowledged_ts"]):
        raise ValueError("only a task a technician ticked can be unticked")
    with conn:
        if inspected:
            conn.execute("""UPDATE alert SET status = 'resolved', acknowledged_ts = ?, closed_ts = ?
                            WHERE alert_id = ?""", (ts, ts, alert_id))
        else:
            # Can fail on ux_alert_one_active_per_rule (or, after 008, the
            # per-source index) if a newer alert for the same machine and rule
            # is already open; the caller reports a 409.
            conn.execute("""UPDATE alert SET status = 'open', closed_ts = NULL, acknowledged_ts = NULL
                            WHERE alert_id = ?""", (alert_id,))
    return {"alert_id": alert_id, "inspected": inspected, "date": day.isoformat()}
