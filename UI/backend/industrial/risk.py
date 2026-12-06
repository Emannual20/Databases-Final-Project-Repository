"""
Machine risk and reliability analysis (historical mode).

Two layers:

1. drift_frame(): the original rule-based model, recomputed for many
   mornings at once from the derived table sensor_day with a window
   function. For morning D it is EXACTLY predictive.py's comparison:
   recent = readings in (D-1 06:00, D 06:00], baseline = (D-8 06:00, D-1 06:00].
   Thresholds come from alert_rule, never from code. The equivalence with
   predictive.detect() is checked by tests/test_industrial_db.py.

2. risk_frame(): an explainable HEURISTIC score 0-100 built on top. It is a
   weighted sum of six bounded factors whose weights live in
   analysis_setting. It is a ranking aid, NOT a failure probability, and
   every response says so.

Only data at or before each morning's 06:00 is used for that morning.
Outcomes (failures afterwards) are used only by evaluate(), which is a
separately labelled retrospective backtest.
"""
from datetime import date, timedelta

import predictive

from . import thresholds
from .common import METRICS, BadRequest, rows, one, report_day, meta

COMPONENT_OF = {m: s["component"] for m, s in predictive.SIGNALS.items()}
ERRORS_OF = {m: s["errors"] for m, s in predictive.SIGNALS.items()}
DEFAULT_SETTINGS = {
    "risk.w.drift": 30, "risk.w.anomalies": 15, "risk.w.errors": 20, "risk.w.failures": 10,
    "risk.w.maintenance": 10, "risk.w.alert_age": 15, "risk.drift_cap": 2, "risk.errors_cap": 6,
    "risk.failures_cap": 4, "risk.maint_days_cap": 120, "risk.alert_days_cap": 7,
    "risk.band.moderate": 20, "risk.band.elevated": 40, "risk.band.high": 60,
}
FACTORS = [
    ("drift", "Sensor drift magnitude", "Largest adverse drift ÷ its rule threshold"),
    ("anomalies", "Active anomalies", "Sensors breaching their rule this morning (of 4)"),
    ("errors", "Recent errors", "Errors in the last 24 h; matching-component errors count double"),
    ("failures", "Failure history", "Recorded failures in the 90 days up to as_of"),
    ("maintenance", "Time since maintenance", "Days since the last recorded maintenance"),
    ("alert_age", "Alert age", "Consecutive mornings with an active rule breach"),
]

DRIFT_SQL = """
WITH d AS (
  SELECT sd.machine_id, sd.report_day, sd.readings,
         sd.volt_sum, sd.rotate_sum, sd.pressure_sum, sd.vibration_sum,
         SUM(sd.readings)      OVER w AS b_n,
         SUM(sd.volt_sum)      OVER w AS b_volt,
         SUM(sd.rotate_sum)    OVER w AS b_rotate,
         SUM(sd.pressure_sum)  OVER w AS b_pressure,
         SUM(sd.vibration_sum) OVER w AS b_vibration
  FROM sensor_day sd
  WHERE sd.report_day BETWEEN date(:from_day, '-7 days') AND :to_day {machine_filter}
  WINDOW w AS (PARTITION BY sd.machine_id ORDER BY julianday(sd.report_day)
               RANGE BETWEEN 7 PRECEDING AND 1 PRECEDING)
)
SELECT machine_id, report_day, readings, b_n,
       volt_sum / readings      AS volt_recent,      b_volt / b_n      AS volt_base,
       rotate_sum / readings    AS rotate_recent,    b_rotate / b_n    AS rotate_base,
       pressure_sum / readings  AS pressure_recent,  b_pressure / b_n  AS pressure_base,
       vibration_sum / readings AS vibration_recent, b_vibration / b_n AS vibration_base
FROM d
WHERE report_day BETWEEN :from_day AND :to_day
ORDER BY report_day, machine_id
"""

OPS = predictive.OPS


def settings(conn) -> dict:
    out = dict(DEFAULT_SETTINGS)
    try:
        for r in conn.execute("SELECT setting_key, value FROM analysis_setting"):
            out[r[0]] = r[1]
    except Exception:
        pass
    return out


def active_rules(conn) -> list:
    return rows(conn, """SELECT alert_rule_id, rule_code, metric, operator, threshold, severity
                         FROM alert_rule WHERE rule_type = 'baseline_deviation' AND is_active = 1
                         ORDER BY alert_rule_id""")


def _day(d) -> str:
    return d if isinstance(d, str) else d.isoformat()


def drift_frame(conn, from_day, to_day, machine_ids=None) -> dict:
    """{(machine_id, report_day): {metric: change_pct, ...}} plus breaches.
    Returns dict with keys 'frame' and 'rules'."""
    params = {"from_day": _day(from_day), "to_day": _day(to_day)}
    mf = ""
    if machine_ids:
        mf = f"AND sd.machine_id IN ({','.join(str(int(m)) for m in machine_ids)})"
    rules = active_rules(conn)
    by_metric = thresholds.active_rules(conn)          # the one evaluation shared by every module
    frame = {}
    for r in conn.execute(DRIFT_SQL.format(machine_filter=mf), params):
        r = dict(r)
        changes, breaches = {}, []
        for m in METRICS:
            recent, base = r[f"{m}_recent"], r[f"{m}_base"]
            if m in by_metric:
                ev = thresholds.evaluate(recent, base, by_metric[m])
                changes[m] = ev["deviation_pct"]
                if ev["breached"]:
                    breaches.append(m)
            else:
                changes[m] = thresholds.deviation_pct(recent, base) if (recent is not None and base and base > 0) else None
        frame[(r["machine_id"], r["report_day"])] = {
            "changes": changes, "breaches": breaches, "readings": r["readings"], "baseline_readings": r["b_n"],
            "recent": {m: r[f"{m}_recent"] for m in METRICS}, "base": {m: r[f"{m}_base"] for m in METRICS}}
    return {"frame": frame, "rules": rules}


def _errors_by_day(conn, from_day, to_day, machine_ids=None):
    """{(machine, report_day): {error_code: n}} for errors in (D-1 06:00, D 06:00]."""
    mf = ""
    p = {"f": _day(from_day), "t": _day(to_day)}
    if machine_ids:
        for i, m in enumerate(machine_ids):
            p[f"m{i}"] = int(m)
        mf = f"AND machine_id IN ({','.join(f':m{i}' for i in range(len(machine_ids)))})"
    out = {}
    for mid, d, code, n in conn.execute(f"""
        SELECT machine_id, date(ts, '-6 hours', '-1 seconds', '+1 day') AS d, error_code, COUNT(*)
        FROM error_event
        WHERE ts > datetime(:f, '-1 day', '+6 hours') AND ts <= datetime(:t, '+6 hours') {mf}
        GROUP BY 1, 2, 3""", p):
        out.setdefault((mid, d), {})[code] = n
    return out


EVENT_TABLES = ("failure_event", "maintenance_event")   # identifier allow-list


def _events(conn, table, machine_ids=None):
    if table not in EVENT_TABLES:
        raise ValueError(f"table {table!r} is not in the allow-list")
    ids = [int(m) for m in machine_ids] if machine_ids else []
    mf = f"WHERE machine_id IN ({','.join('?' * len(ids))})" if ids else ""
    out = {}
    for mid, ts, comp in conn.execute(f"SELECT machine_id, ts, component_code FROM {table} {mf} ORDER BY ts", ids):
        out.setdefault(mid, []).append((ts, comp))
    return out


def _clamp01(x):
    return 0.0 if x is None else max(0.0, min(1.0, x))


def band(score: float, s: dict) -> str:
    if score >= s["risk.band.high"]:
        return "high"
    if score >= s["risk.band.elevated"]:
        return "elevated"
    if score >= s["risk.band.moderate"]:
        return "moderate"
    return "low"


def risk_frame(conn, from_day, to_day, machine_ids=None) -> dict:
    """Risk factors and score per (machine, morning) for mornings from_day..to_day."""
    s = settings(conn)
    df = drift_frame(conn, from_day, to_day, machine_ids)
    frame, rules = df["frame"], df["rules"]
    # Mornings before from_day are needed to count consecutive breach days.
    lookback = drift_frame(conn, date.fromisoformat(_day(from_day)) - timedelta(days=int(s["risk.alert_days_cap"])),
                           date.fromisoformat(_day(from_day)) - timedelta(days=1), machine_ids)["frame"]
    errors = _errors_by_day(conn, from_day, to_day, machine_ids)
    failures = _events(conn, "failure_event", machine_ids)
    maint = _events(conn, "maintenance_event", machine_ids)
    rule_by_metric = {r["metric"]: r for r in rules}
    w = {k: s[f"risk.w.{k}"] for k, _, _ in FACTORS}
    wsum = sum(w.values()) or 1.0

    out = {}
    streak = {}
    for (mid, d) in sorted(frame, key=lambda k: (k[0], k[1])):
        rec = frame[(mid, d)]
        as_of = f"{d} {predictive.READING_TIME}"
        week_ago = (date.fromisoformat(d) - timedelta(days=7)).isoformat() + " 06:00:00"
        recent_maint = [t for t, _ in maint.get(mid, []) if week_ago < t <= as_of]
        baseline_disturbed = bool(recent_maint)
        # Drift factor: adverse direction only, relative to the rule threshold.
        ratios = {}
        for m in METRICS:
            rule, ch = rule_by_metric.get(m), rec["changes"].get(m)
            if rule is None or ch is None or rule["threshold"] == 0:
                ratios[m] = 0.0
                continue
            ratios[m] = max(0.0, ch / rule["threshold"])   # threshold sign gives the adverse direction
        breaches = [] if baseline_disturbed else rec["breaches"]
        f_drift = 0.0 if baseline_disturbed else _clamp01(max(ratios.values()) / s["risk.drift_cap"])
        f_anom = len(breaches) / 4.0
        errs = errors.get((mid, d), {})
        matching = {c for m in breaches for c in ERRORS_OF[m]}
        weighted_err = sum(n * (2 if c in matching else 1) for c, n in errs.items())
        f_err = _clamp01(weighted_err / s["risk.errors_cap"])
        ninety = (date.fromisoformat(d) - timedelta(days=90)).isoformat() + " 06:00:00"
        fails90 = [t for t, _ in failures.get(mid, []) if ninety < t <= as_of]
        f_fail = _clamp01(len(fails90) / s["risk.failures_cap"])
        past_m = [t for t, _ in maint.get(mid, []) if t <= as_of]
        days_since_m = None
        if past_m:
            days_since_m = (date.fromisoformat(d) - date.fromisoformat(past_m[-1][:10])).days
        f_maint = _clamp01((days_since_m if days_since_m is not None else s["risk.maint_days_cap"]) / s["risk.maint_days_cap"])
        # Consecutive mornings with a breach (the age the open alert would have).
        key = mid
        if key not in streak:
            n, back = 0, date.fromisoformat(d) - timedelta(days=1)
            while (mid, back.isoformat()) in lookback and lookback[(mid, back.isoformat())]["breaches"]:
                n += 1
                back -= timedelta(days=1)
            streak[key] = n
        streak[key] = streak[key] + 1 if breaches else 0
        f_age = _clamp01(streak[key] / s["risk.alert_days_cap"])
        factors = {"drift": f_drift, "anomalies": f_anom, "errors": f_err, "failures": f_fail,
                   "maintenance": f_maint, "alert_age": f_age}
        contributions = {k: 100.0 * w[k] * v / wsum for k, v in factors.items()}
        score = sum(contributions.values())
        has_matching_error = any(c in errs for c in matching)
        out[(mid, d)] = {
            "machine_id": mid, "report_day": d, "score": round(score, 2), "band": band(score, s),
            "factors": {k: round(v, 4) for k, v in factors.items()},
            "contributions": {k: round(v, 2) for k, v in contributions.items()},
            "sensor_ratios": {m: round(v, 3) for m, v in ratios.items()},
            "changes": {m: (None if v is None else round(v, 2)) for m, v in rec["changes"].items()},
            "breaches": breaches,
            "task_kind": ("maintenance" if breaches and has_matching_error else "inspection" if breaches else None),
            # One task per breached sensor, as the original check-in raises them:
            # maintenance when THAT sensor's matching error occurred, else inspection.
            "task_counts": {"maintenance": sum(1 for m in breaches if any(c in errs for c in ERRORS_OF[m])),
                            "inspection": sum(1 for m in breaches if not any(c in errs for c in ERRORS_OF[m]))},
            "baseline_disturbed": baseline_disturbed,
            "errors_24h": errs, "failures_90d": len(fails90), "days_since_maintenance": days_since_m,
            "breach_streak": streak[key],
        }
    return {"frame": out, "settings": s, "rules": rules}


NOT_PROBABILITY = ("Heuristic ranking score (0-100) from six bounded, weighted factors. "
                   "It is not a statistical failure probability.")


def _validate_day(as_of: str) -> str:
    d = report_day(as_of)
    if d < "2015-01-09":
        raise BadRequest("risk needs 8 days of history: pick an as_of on or after 2015-01-09")
    return d


def api_risk_overview(conn, as_of: str, plant_id=None, model=None) -> dict:
    d = _validate_day(as_of)
    machines = rows(conn, """SELECT m.machine_id, m.machine_name, m.model, m.plant_id, p.city, mt.name AS machine_type
                             FROM machine m JOIN plant p ON p.plant_id = m.plant_id
                             JOIN machine_type mt ON mt.source_model = m.model ORDER BY m.machine_id""")
    if plant_id:
        machines = [m for m in machines if m["plant_id"] == plant_id]
    if model:
        machines = [m for m in machines if m["model"] == model]
    ids = [m["machine_id"] for m in machines]
    rf = risk_frame(conn, d, d, ids) if ids else {"frame": {}, "settings": settings(conn), "rules": active_rules(conn)}
    ranking = []
    for m in machines:
        r = rf["frame"].get((m["machine_id"], d))
        if r:
            top = max(r["contributions"].items(), key=lambda kv: kv[1])
            ranking.append({**m, **r, "top_factor": top[0]})
    ranking.sort(key=lambda r: -r["score"])
    for i, r in enumerate(ranking, 1):
        r["rank"] = i
    bands = {b: sum(r["band"] == b for r in ranking) for b in ("low", "moderate", "elevated", "high")}
    # Plant x sensor anomaly matrix and component exposure.
    plants = sorted({(r["plant_id"], r["city"]) for r in ranking})
    matrix = []
    for pid, city in plants:
        mine = [r for r in ranking if r["plant_id"] == pid]
        matrix.append({"plant_id": pid, "city": city,
                       **{m: sum(m in r["breaches"] for r in mine) for m in METRICS},
                       "machines": len(mine), "mean_score": round(sum(r["score"] for r in mine) / len(mine), 2)})
    comp_hist = rows(conn, f"""
        SELECT component_code, COUNT(*) AS failures,
               COUNT(DISTINCT machine_id) AS machines
        FROM failure_event WHERE ts <= ? {'AND machine_id IN (%s)' % ','.join(map(str, ids)) if ids else ''}
        GROUP BY component_code ORDER BY component_code""", (as_of,))
    current_by_comp = {}
    for r in ranking:
        for m in r["breaches"]:
            current_by_comp[COMPONENT_OF[m]] = current_by_comp.get(COMPONENT_OF[m], 0) + 1
    for c in comp_hist:
        c["machines_drifting_now"] = current_by_comp.get(c["component_code"], 0)
    s = rf["settings"]
    return {
        **meta(as_of, ("derived", "configured")),
        "report_day": d,
        "score_note": NOT_PROBABILITY,
        "factors": [{"key": k, "label": l, "meaning": t, "weight": s[f"risk.w.{k}"]} for k, l, t in FACTORS],
        "bands": {"thresholds": {b: s[f"risk.band.{b}"] for b in ("moderate", "elevated", "high")}, "counts": bands},
        "rules": rf["rules"],
        "ranking": ranking,
        "plant_sensor_matrix": matrix,
        "components": comp_hist,
    }


def api_machine_risk(conn, machine, as_of: str, days: int = 60) -> dict:
    d = _validate_day(as_of)
    start = max(date(2015, 1, 9), date.fromisoformat(d) - timedelta(days=days - 1))
    rf = risk_frame(conn, start, d, [machine["machine_id"]])
    trend = [rf["frame"][k] for k in sorted(rf["frame"])]
    current = rf["frame"].get((machine["machine_id"], d))
    s = rf["settings"]
    recs = []
    if current:
        for m in current["breaches"]:
            sig = predictive.SIGNALS[m]
            recs.append({
                "sensor": m, "component": sig["component"], "specialty": sig["specialty"],
                "action": ("Plan a maintenance stop: drift and the matching error" if current["task_kind"] == "maintenance"
                           else "Inspect: drift without the matching error"),
                "tools": sig["tools"],
            })
        if not current["breaches"] and current["score"] >= s["risk.band.elevated"]:
            recs.append({"sensor": None, "component": None, "specialty": None,
                         "action": "No active rule breach; score driven by history. Review at the next planned stop.",
                         "tools": ""})
    return {
        **meta(as_of, ("derived", "configured")),
        "machine": machine, "report_day": d, "score_note": NOT_PROBABILITY,
        "factors": [{"key": k, "label": l, "meaning": t, "weight": s[f"risk.w.{k}"]} for k, l, t in FACTORS],
        "rules": rf["rules"], "current": current, "trend": trend, "recommendations": recs,
        "bands": {b: s[f"risk.band.{b}"] for b in ("moderate", "elevated", "high")},
    }


def evaluate(conn, from_day: str, to_day: str, horizon_days: int = 1) -> dict:
    """RETROSPECTIVE backtest. For every machine and morning D in the range,
    the score uses only data up to D 06:00; the outcome is whether that
    machine had a recorded failure in (D 06:00, D+horizon 06:00]."""
    if to_day < from_day:
        raise BadRequest("to must be on or after from")
    if (date.fromisoformat(to_day) - date.fromisoformat(from_day)).days > 120:
        raise BadRequest("evaluate at most 120 mornings at a time")
    rf = risk_frame(conn, from_day, to_day)
    s = rf["settings"]
    fails = {}
    for mid, ts in conn.execute("SELECT machine_id, ts FROM failure_event"):
        fails.setdefault(mid, []).append(ts)

    def failed(mid, d):
        lo = f"{d} 06:00:00"
        hi = (date.fromisoformat(d) + timedelta(days=horizon_days)).isoformat() + " 06:00:00"
        return any(lo < t <= hi for t in fails.get(mid, []))

    records = [(r, failed(r["machine_id"], r["report_day"])) for r in rf["frame"].values()]
    positives = sum(y for _, y in records)

    def confusion(pred):
        tp = sum(1 for r, y in records if pred(r) and y)
        fp = sum(1 for r, y in records if pred(r) and not y)
        fn = sum(1 for r, y in records if not pred(r) and y)
        tn = len(records) - tp - fp - fn
        return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
                "precision": round(tp / (tp + fp), 4) if tp + fp else None,
                "recall": round(tp / (tp + fn), 4) if tp + fn else None,
                "false_positive_rate": round(fp / (fp + tn), 4) if fp + tn else None,
                "flagged": tp + fp}

    rules = {
        "Original rule: maintenance task (drift + matching error)": lambda r: r["task_kind"] == "maintenance",
        "Original rule: any task (any drift)": lambda r: r["task_kind"] is not None,
    }
    for b in ("moderate", "elevated", "high"):
        thr = s[f"risk.band.{b}"]
        rules[f"Risk score ≥ {thr:g} ({b})"] = (lambda t: lambda r: r["score"] >= t)(thr)
    return {
        **meta(None, ("derived",)),
        "mode": "retrospective evaluation",
        "warning": ("Retrospective: outcomes after each morning are used ONLY to score the prediction, "
                    "never as an input. Chronological, no training step, no shuffling."),
        "from": from_day, "to": to_day, "horizon_days": horizon_days,
        "machine_mornings": len(records), "positives": positives,
        "base_rate": round(positives / len(records), 4) if records else None,
        "results": [{"rule": k, **confusion(f)} for k, f in rules.items()],
    }
