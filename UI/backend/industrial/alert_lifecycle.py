"""
Lifecycle of IMMEDIATE alerts: the ones Person 5's database trigger
(trg_telemetry_check_alert_rules, T-15) opens when a single telemetry
reading breaches a rule. LOCAL PROPOSAL for group review: no requirement or
backlog card defines who closes these alerts (see
docs/ALERT-SYSTEM-COEXISTENCE-REPORT.md).

    POST /api/alerts/<id>/status   body {"status": ..., "at": "YYYY-MM-DD HH:MM:SS", "reason": ...}

Only a signed-in administrator reaches this route (app.needs_admin, CSRF
token, same Origin) and every call is written to the audit log by app.py.

Allowed moves (the statuses and their CHECK constraints are the team's, from
schema.sql; nothing here changes them):

    open          -> acknowledged   someone has seen it and is looking into it
    open|acknowl. -> resolved       the cause was investigated and corrected
    open|acknowl. -> dismissed      not a real problem; a reason is required

resolved and dismissed are final: a new breach opens a new alert (the
trigger's INSERT OR IGNORE only skips while an alert is open or acknowledged).

What this module never does:
  * close an alert automatically. Normal readings afterwards are shown as
    recovery evidence in the register, not used to close the alert;
  * touch a check-in task (telemetry_id IS NULL): those keep Rayan's
    lifecycle in Factory check-in (Record tasks, tick);
  * store the reason in the alert row: the alert table has no column for it,
    so the reason is kept in the administrator audit log.
"""
import sqlite3

from .common import NotFound
from .work_orders import Rejected, parse_timestamp

MOVES = {"open": ("acknowledged", "resolved", "dismissed"), "acknowledged": ("resolved", "dismissed")}
REASON_MIN, REASON_MAX = 5, 250


def api_change_status(conn, req) -> dict:
    alert_id = req.args[0]
    body = req.body or {}
    target = body.get("status")
    if target not in ("acknowledged", "resolved", "dismissed"):
        raise Rejected("Choose acknowledged, resolved or dismissed.", field="status")
    row = conn.execute("SELECT alert_id, status, telemetry_id, triggered_ts, acknowledged_ts FROM alert "
                       "WHERE alert_id = ?", (alert_id,)).fetchone()
    if row is None:
        raise NotFound(f"alert {alert_id} not found")
    status, telemetry_id, triggered, acked = row[1], row[2], row[3], row[4]
    if telemetry_id is None:
        raise Rejected(f"Alert {alert_id} is a daily check-in task. It is managed in Factory check-in "
                       "(Record tasks and the technician's tick), not here.", field="status")
    if target not in MOVES.get(status, ()):
        allowed = ", ".join(MOVES.get(status, ())) or "none (resolved and dismissed are final)"
        raise Rejected(f"Alert {alert_id} is {status}; it cannot become {target}. Allowed from {status}: {allowed}.",
                       field="status")
    at = parse_timestamp(conn, body.get("at"), "at")
    if at < triggered:
        raise Rejected(f"{at} is before the alert was raised ({triggered}).", field="at")
    if acked and at < acked:
        raise Rejected(f"{at} is before the alert was acknowledged ({acked}).", field="at")
    reason = body.get("reason")
    reason = reason.strip() if isinstance(reason, str) else ""
    if target == "dismissed" and not REASON_MIN <= len(reason) <= REASON_MAX:
        raise Rejected(f"A dismissal needs a reason of {REASON_MIN} to {REASON_MAX} characters "
                       "(for example: sensor was being calibrated).", field="reason")
    if len(reason) > REASON_MAX:
        raise Rejected(f"The note may have at most {REASON_MAX} characters.", field="reason")

    if target == "acknowledged":
        sql, params = "UPDATE alert SET status = 'acknowledged', acknowledged_ts = ? WHERE alert_id = ? AND status = ?", \
            (at, alert_id, status)
    else:
        sql, params = f"UPDATE alert SET status = '{target}', closed_ts = ? WHERE alert_id = ? AND status = ?", \
            (at, alert_id, status)          # target is one of two fixed words checked above
    old = conn.isolation_level
    conn.isolation_level = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            changed = conn.execute(sql, params).rowcount
            if changed != 1:
                raise Rejected(f"Alert {alert_id} was changed by someone else; reload and try again.", field="status")
            conn.execute("COMMIT")
        except Rejected:
            conn.execute("ROLLBACK")
            raise
        except sqlite3.Error as e:
            conn.execute("ROLLBACK")
            raise Rejected("The database refused the change, so nothing was saved.", db_message=str(e)) from None
    finally:
        conn.isolation_level = old
    after = conn.execute("SELECT status, acknowledged_ts, closed_ts FROM alert WHERE alert_id = ?",
                         (alert_id,)).fetchone()
    return {"alert_id": alert_id, "before": status, "after": after[0], "at": at,
            "acknowledged_ts": after[1], "closed_ts": after[2], "reason": reason or None}
