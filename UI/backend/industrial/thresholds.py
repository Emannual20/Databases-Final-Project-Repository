"""
Sensor anomaly thresholds: the ONE place that turns alert_rule rows into numbers.

The group's rules (alert_rule, rule_type 'baseline_deviation') are percentages
against each machine's own 7-day baseline, exactly as in Rayan's predictive.py:

    deviation % = 100 * (R - B) / B
        R = average of the readings in (as_of - 24 h, as_of]        (recent)
        B = average of the readings in (as_of - 8 d, as_of - 24 h]  (baseline)

The same rule expressed as a numerical boundary on the 24-hour average:

    boundary = B * (1 + t / 100)        t = alert_rule.threshold (percent, signed)
    upper rule (operator > or >=):  breach when R >= B * (1 + t/100)   e.g. vibration t = +15 -> B * 1.15
    lower rule (operator < or <=):  breach when R <= B * (1 + t/100)   e.g. rotation  t = -10 -> B * 0.90

For B > 0 both forms are the same inequality (multiply by B / 100 and add B).
An upper rule gets no lower boundary and vice versa. B <= 0, a missing
baseline or a missing 24-hour average is reported as such, never evaluated.

Ties: "at least 8 %" is inclusive. Computing 100 * (R - B) / B in floating
point can land 1e-14 below the threshold when R is exactly the boundary, so
the comparison treats |deviation - t| <= TIE_PP percentage points as equal.
In the 2015 data no evaluation lies within 1e-6 pp of a threshold, so this
changes no decision; tests/test_thresholds.py checks equality with
predictive.detect() for every machine and morning.

Which breach becomes which task is Rayan's logic, unchanged:
  * machine maintained in the 7 days up to as_of -> no task (the repair shifts the baseline)
  * breach + an error code of the same component in the last 24 h -> maintenance
  * breach alone -> inspection
A breach is an anomaly against the machine's own recent behaviour, not a
confirmed failure, and no breach is not proof that a machine is fault-free.

The optional statistical reference range (5th-95th percentile of the same
168 baseline readings) is information only: it raises nothing.
"""
import math
from datetime import timedelta

import predictive

from .common import METRICS, METRIC_LABELS, METRIC_UNITS, BadRequest, machine_or_404, meta, one, parse_ts, rows, ts

TIE_PP = 1e-9
OP_TEXT = {">=": "≥", ">": ">", "<=": "≤", "<": "<"}
UPPER_OPS = (">", ">=")
LOWER_OPS = ("<", "<=")
REFERENCE_PERCENTILES = (5, 50, 95)
SOURCE = "alert_rule (rule_type 'baseline_deviation', is_active = 1)"

STATUS_TEXT = {
    "breach_upper": "Above upper anomaly threshold",
    "breach_lower": "Below lower anomaly threshold",
    "no_breach": "No threshold breach detected",
    "insufficient_data": "Insufficient historical data",
    "invalid_baseline": "Invalid baseline",
    "no_rule": "No active rule for this sensor",
}
OUTCOME_TEXT = {
    "maintenance": "Maintenance recommended",
    "inspection": "Inspection recommended",
    "suppressed": "Breach, but no task: maintained in the last 7 days",
    "none": "No task",
}


def active_rules(conn) -> dict:
    """{metric: rule} for the active baseline-deviation rules (the authoritative configuration)."""
    out = {}
    for r in rows(conn, """SELECT alert_rule_id, rule_code, description, metric, operator, threshold, severity
                            FROM alert_rule WHERE rule_type = 'baseline_deviation' AND is_active = 1
                            ORDER BY alert_rule_id"""):
        if r["metric"] not in METRICS:
            raise BadRequest(f"alert_rule {r['rule_code']}: unknown metric {r['metric']!r}")
        direction(r["operator"])                      # validates the operator
        out.setdefault(r["metric"], r)                # one rule per sensor, lowest id first (as seeded)
    return out


def direction(operator: str) -> str:
    if operator in UPPER_OPS:
        return "upper"
    if operator in LOWER_OPS:
        return "lower"
    raise BadRequest(f"unsupported alert_rule operator {operator!r}")


def boundary(base: float, threshold_pct: float) -> float:
    return base * (1.0 + threshold_pct / 100.0)


def deviation_pct(recent: float, base: float) -> float:
    return 100.0 * (recent - base) / base


def compare(dev: float, operator: str, threshold: float) -> bool:
    """The rule's comparison on the percentage, inclusive operators robust to rounding."""
    if operator == ">=":
        return dev >= threshold - TIE_PP
    if operator == ">":
        return dev > threshold + TIE_PP
    if operator == "<=":
        return dev <= threshold + TIE_PP
    if operator == "<":
        return dev < threshold - TIE_PP
    raise BadRequest(f"unsupported alert_rule operator {operator!r}")


def _finite(x) -> bool:
    return isinstance(x, (int, float)) and math.isfinite(x)


def evaluate(recent, base, rule) -> dict:
    """One sensor against one rule. Pure function; used by every module."""
    if rule is None:
        return {"status": "no_rule", "breached": False, "direction": None, "boundary": None,
                "deviation_pct": None, "beyond_boundary": None}
    d = direction(rule["operator"])
    out = {"direction": d, "boundary": None, "deviation_pct": None, "beyond_boundary": None, "breached": False}
    if recent is None or base is None:
        return {**out, "status": "insufficient_data"}
    if not (_finite(recent) and _finite(base)) or base <= 0:
        return {**out, "status": "invalid_baseline"}
    dev = deviation_pct(recent, base)
    b = boundary(base, rule["threshold"])
    hit = compare(dev, rule["operator"], rule["threshold"])
    return {**out, "boundary": b, "deviation_pct": dev,
            # positive = how far the 24 h average is past the boundary, negative = room left
            "beyond_boundary": (recent - b) if d == "upper" else (b - recent),
            "breached": hit, "status": ("breach_" + d) if hit else "no_breach"}


def windows(as_of: str) -> dict:
    t = parse_ts(as_of)
    return {"recent": {"from": ts(t - timedelta(hours=24)), "to": as_of, "bounds": "(from, to]", "expected_readings": 24},
            "baseline": {"from": ts(t - timedelta(days=8)), "to": ts(t - timedelta(hours=24)), "bounds": "(from, to]",
                         "expected_readings": 168}}


def _percentile(sorted_vals: list, p: float):
    """Linear interpolation between closest ranks (the common 'type 7' definition)."""
    if not sorted_vals:
        return None
    k = (len(sorted_vals) - 1) * p / 100.0
    lo = math.floor(k)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def window_values(conn, machine_id: int, as_of: str) -> dict:
    """Recent and baseline averages and counts per sensor (same SQL windows as predictive.FEATURES_SQL)."""
    p = {"m": machine_id, "a": as_of}
    agg = one(conn, f"""
        SELECT {', '.join(f"AVG(CASE WHEN ts >  datetime(:a, '-24 hours') THEN {m} END) AS {m}_recent, "
                          f"AVG(CASE WHEN ts <= datetime(:a, '-24 hours') THEN {m} END) AS {m}_base, "
                          f"COUNT(CASE WHEN ts >  datetime(:a, '-24 hours') THEN {m} END) AS {m}_n_recent, "
                          f"COUNT(CASE WHEN ts <= datetime(:a, '-24 hours') THEN {m} END) AS {m}_n_base" for m in METRICS)}
        FROM telemetry WHERE machine_id = :m AND ts > datetime(:a, '-8 days') AND ts <= :a""", p)
    base_rows = rows(conn, f"""SELECT {', '.join(METRICS)} FROM telemetry
                               WHERE machine_id = :m AND ts > datetime(:a, '-8 days') AND ts <= datetime(:a, '-24 hours')""", p)
    latest = one(conn, f"SELECT ts, {', '.join(METRICS)} FROM telemetry WHERE machine_id = ? AND ts <= ? ORDER BY ts DESC LIMIT 1",
                 (machine_id, as_of))
    out = {}
    for m in METRICS:
        vals = sorted(r[m] for r in base_rows if r[m] is not None)
        out[m] = {"recent": agg[f"{m}_recent"], "base": agg[f"{m}_base"],
                  "n_recent": agg[f"{m}_n_recent"], "n_base": agg[f"{m}_n_base"],
                  "latest": latest and {"ts": latest["ts"], "value": latest[m]},
                  "reference": ({f"p{q:02d}": _percentile(vals, q) for q in REFERENCE_PERCENTILES} | {"n": len(vals)})
                  if vals else None}
    return out


def _maintenance_7d(conn, machine_id: int, as_of: str) -> list:
    return rows(conn, """SELECT ts, component_code FROM maintenance_event
                         WHERE machine_id = ? AND ts > datetime(?, '-7 days') AND ts <= datetime(?) ORDER BY ts""",
                (machine_id, as_of, as_of))


def _errors_24h(conn, machine_id: int, as_of: str) -> dict:
    return {r["error_code"]: r["n"] for r in rows(conn, """
        SELECT error_code, COUNT(*) AS n FROM error_event
        WHERE machine_id = ? AND ts > datetime(?, '-24 hours') AND ts <= datetime(?) GROUP BY error_code""",
        (machine_id, as_of, as_of))}


def _task(conn, machine_id: int, rule_id: int, as_of: str):
    """The recorded check-in task (alert) for this machine and rule that is open on this morning, if any.
    Only the check-in's own alerts (telemetry_id NULL): a trigger alert on a rule both systems evaluate
    (VIB_BASELINE_30) is an immediate alert, not this task."""
    return one(conn, """SELECT alert_id, triggered_ts, status, closed_ts FROM alert
                        WHERE machine_id = ? AND alert_rule_id = ? AND triggered_ts <= ? AND telemetry_id IS NULL
                          AND (closed_ts IS NULL OR closed_ts >= ?)
                        ORDER BY triggered_ts DESC LIMIT 1""", (machine_id, rule_id, as_of, as_of))


def _num(x, nd=2):
    return "—" if x is None else f"{x:,.{nd}f}"


def explain(label: str, rule, wv: dict, ev: dict, outcome: str, matching: dict, comp: str, maint: list) -> str:
    """One technician-readable sentence block, built only from the computed values."""
    st = ev["status"]
    if st == "no_rule":
        return f"{label}: no active rule in alert_rule, so no anomaly threshold applies."
    if st == "insufficient_data":
        return (f"{label}: {wv['n_recent']} readings in the last 24 h and {wv['n_base']} in the 7 days before; "
                "the rule cannot be evaluated without both windows.")
    if st == "invalid_baseline":
        return f"{label}: the 7-day baseline ({_num(wv['base'])}) is not positive, so a percentage threshold is undefined."
    dev, b = ev["deviation_pct"], ev["boundary"]
    side = "above" if dev >= 0 else "below"
    kind = "upper" if ev["direction"] == "upper" else "lower"
    sign = "+" if rule["threshold"] > 0 else ""
    text = (f"{label}: the 24-hour average {_num(wv['recent'])} is {abs(dev):.1f} % {side} the 7-day baseline "
            f"{_num(wv['base'])}. Rule {rule['rule_code']} ({OP_TEXT[rule['operator']]} {sign}{rule['threshold']:g} %) puts the "
            f"{kind} anomaly threshold at {_num(b)}")
    if not ev["breached"]:
        return text + (f", {_num(-ev['beyond_boundary'])} away. No threshold breach detected "
                       "(this is not proof that the machine is fault-free).")
    text += f", passed by {_num(ev['beyond_boundary'])}."
    if outcome == "suppressed":
        last = maint[-1]
        return text + (f" No task: {last['component_code']} was replaced on {last['ts'][:16]}, within 7 days, "
                       "which shifts the baseline (check-in rule).")
    if outcome == "maintenance":
        errs = ", ".join(f"{c} ×{n}" for c, n in sorted(matching.items()))
        return text + f" {errs} in the last 24 h belongs to {comp}: maintenance recommended ({comp} is likely to fail soon)."
    return text + f" No matching error in the last 24 h: inspection recommended (early sign of wear on {comp})."


def machine_thresholds(conn, machine_id: int, as_of: str) -> dict:
    machine = machine_or_404(conn, machine_id)
    rules = active_rules(conn)
    wvals = window_values(conn, machine_id, as_of)
    maint = _maintenance_7d(conn, machine_id, as_of)
    errors = _errors_24h(conn, machine_id, as_of)
    sensors = []
    for m in METRICS:
        sig, rule, wv = predictive.SIGNALS[m], rules.get(m), wvals[m]
        ev = evaluate(wv["recent"], wv["base"], rule)
        matching = {c: n for c, n in errors.items() if c in sig["errors"]}
        outcome = ("none" if not ev["breached"] else "suppressed" if maint
                   else "maintenance" if matching else "inspection")
        ref, latest = wv["reference"], wv["latest"]
        lv = latest["value"] if latest else None
        sensors.append({
            "metric": m, "label": METRIC_LABELS[m], "unit": METRIC_UNITS[m],
            "component": sig["component"], "error_codes": list(sig["errors"]),
            "rule": rule and {"alert_rule_id": rule["alert_rule_id"], "code": rule["rule_code"],
                              "description": rule["description"], "operator": rule["operator"],
                              "threshold_pct": rule["threshold"], "severity": rule["severity"],
                              "formula": f"B × (1 {'+' if rule['threshold'] >= 0 else '−'} {abs(rule['threshold']) / 100:g})"},
            "baseline_7d": wv["base"], "baseline_readings": wv["n_base"],
            "recent_24h": wv["recent"], "recent_readings": wv["n_recent"],
            "latest": latest,
            **ev,
            "lower_threshold": ev["boundary"] if ev["direction"] == "lower" else None,
            "upper_threshold": ev["boundary"] if ev["direction"] == "upper" else None,
            "status_text": STATUS_TEXT[ev["status"]],
            "matching_errors_24h": matching,
            "outcome": outcome, "outcome_text": OUTCOME_TEXT[outcome],
            "task": _task(conn, machine_id, rule["alert_rule_id"], as_of) if rule else None,
            "reference_range": ref and {"low": ref["p05"], "median": ref["p50"], "high": ref["p95"], "n": ref["n"],
                                        "method": "5th–95th percentile of the baseline-window hourly readings (linear interpolation)"},
            "latest_vs_reference": (None if not ref or lv is None else
                                    "above" if lv > ref["p95"] else "below" if lv < ref["p05"] else "within"),
            "explanation": explain(METRIC_LABELS[m], rule, wv, ev, outcome, matching, sig["component"], maint),
        })
    return {
        **meta(as_of, ("historical_source", "derived")),
        "machine": machine, "windows": windows(as_of), "rules_source": SOURCE,
        "formulas": {"deviation_pct": "100 × (R − B) / B", "boundary": "B × (1 + t / 100)",
                     "upper_rule": "breach when R ≥ boundary (operator ≥) or R > boundary (operator >)",
                     "lower_rule": "breach when R ≤ boundary (operator ≤) or R < boundary (operator <)"},
        "baseline_disturbed": bool(maint), "maintenance_7d": maint, "errors_24h": errors,
        "sensors": sensors,
        "summary": {"breaches": [s["metric"] for s in sensors if s["breached"]],
                    "tasks": {k: sum(s["outcome"] == k for s in sensors) for k in ("maintenance", "inspection", "suppressed")}},
        "notes": [
            "Thresholds are relative to each machine's own 7-day baseline (alert_rule); they are anomaly thresholds, "
            "not manufacturer or safety limits. The source dataset is simulated and does not state units.",
            "The rule uses the 24-hour average. The latest single reading and the percentile reference range are shown "
            "for context only and raise nothing.",
            "Only readings at or before as_of are used.",
        ],
    }


def task_evidence(conn, machine_id: int, metric: str, raised_ts: str) -> dict | None:
    """The numbers behind a check-in task, on the morning it was raised."""
    rule = active_rules(conn).get(metric)
    if rule is None:
        return None
    wv = window_values(conn, machine_id, raised_ts)[metric]
    ev = evaluate(wv["recent"], wv["base"], rule)
    return {"evaluated_at": raised_ts, "rule_code": rule["rule_code"], "operator": rule["operator"],
            "threshold_pct": rule["threshold"], "baseline_7d": wv["base"], "recent_24h": wv["recent"],
            "boundary": ev["boundary"], "direction": ev["direction"], "deviation_pct": ev["deviation_pct"],
            "beyond_boundary": ev["beyond_boundary"], "breached": ev["breached"]}


def history(frame_rows: dict, rules: dict, maint_by_machine: dict, machine_id: int) -> list:
    """Per-morning evaluation from risk.drift_frame values (each morning uses only data available then)."""
    out = []
    for (mid, d), rec in sorted(frame_rows.items(), key=lambda kv: kv[0][1]):
        if mid != machine_id:
            continue
        as_of = f"{d} {predictive.READING_TIME}"
        week = ts(parse_ts(as_of) - timedelta(days=7))
        disturbed = any(week < t <= as_of for t, _ in maint_by_machine.get(mid, []))
        row = {"ts": as_of, "baseline_disturbed": disturbed}
        for m in METRICS:
            ev = evaluate(rec["recent"][m], rec["base"][m], rules.get(m))
            row[m] = {"recent": rec["recent"][m], "base": rec["base"][m], "boundary": ev["boundary"],
                      "deviation_pct": ev["deviation_pct"], "breached": ev["breached"],
                      "task": ev["breached"] and not disturbed}
        out.append(row)
    return out
