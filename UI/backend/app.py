"""
UI/backend/app.py  |  MachineX interface backend (first version)

A small JSON API on top of machinex.db, plus a static file server for
UI/frontend. Standard library only (http.server + sqlite3), so it runs
with any Python 3.10+ and nothing to install.

Run from the repository root:
    python UI/backend/app.py                 # http://127.0.0.1:8000
    python UI/backend/app.py --port 8080
    python UI/backend/app.py --db path/to/machinex.db

    python UI/backend/app.py --reset-alerts  # delete all alerts, then start

Endpoints (all JSON):
    GET  /api/health                        DB reachable? row counts
    GET  /api/plants                        the five plants + machine count
    GET  /api/plants/<plant_id>/machines    machines in one plant
    GET  /api/machines/<machine_id>         full details and statistics of one machine
    GET  /api/daily-report?date=YYYY-MM-DD  the technicians' tasks for that morning
    POST /api/daily-report/generate         body {"date": "YYYY-MM-DD"}: run the
                                            predictive algorithm, return the report
    POST /api/tasks/<alert_id>/inspected    body {"inspected": true|false, "date": ...}

The predictive algorithm lives in predictive.py.

Repository rules followed here:
  * every connection runs PRAGMA foreign_keys = ON
  * every value from the URL or body is a bound parameter, never formatted into SQL
  * GET requests use a read-only connection; only the two POST routes write,
    and they only write to the alert table (and seed alert_rule once)
"""
import argparse
import base64
import hashlib
import json
import mimetypes
import os
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import auth
import predictive
from industrial import common as industrial_common
from industrial import routes as industrial_routes
from industrial.common import BadRequest, NotFound
from industrial.work_orders import Rejected as WorkOrderRejected
from industrial.technician_tasks import Forbidden
from industrial import rules as extension_rules

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
FRONTEND_DIR = HERE.parent / "frontend"
DEFAULT_DB = REPO_ROOT / "MachineX-schema" / "machinex.db"

DB_PATH: Path = Path(os.environ.get("MACHINEX_DB", DEFAULT_DB))

# Some Windows machines map .js to text/plain in the registry, which makes
# browsers refuse to load the frontend's ES modules. Pin the right types.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")


# ---------------------------------------------------------------------
# Database access
# ---------------------------------------------------------------------

def connect(write: bool = False) -> sqlite3.Connection:
    """Open machinex.db, read-only unless write=True. One connection per request."""
    conn = sqlite3.connect(f"{DB_PATH.as_uri()}?mode={'rw' if write else 'ro'}", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def one(conn, sql, params=()):
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else None


def ensure_extension_rules(conn) -> int:
    """The extension's alert rules for sensors no team rule covers, added by rule_code (industrial/rules.py)."""
    return extension_rules.ensure_extension_rules(conn)


def api_health(conn, req):
    tables = ["plant", "machine", "telemetry", "error_event",
              "failure_event", "maintenance_event", "alert", "work_order"]
    # Table names come from the fixed list above, not from the request.
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
    # No file path here: this endpoint is public, and the server's folder layout is nobody's business.
    return {"status": "ok", "schema_version": conn.execute("PRAGMA user_version").fetchone()[0], "row_counts": counts}


PLANTS_SQL = """
        SELECT p.plant_id, p.city, p.state, p.role, p.employees, p.site_area_m2,
               COUNT(m.machine_id) AS machine_count{loc_cols}
        FROM plant p
        LEFT JOIN machine m ON m.plant_id = p.plant_id{loc_join}
        GROUP BY p.plant_id
        ORDER BY p.plant_id
    """


def api_plants(conn, req):
    # Coordinates come from plant_location (schema v5) by plant_id; on an
    # older database they are simply absent. Both SQL variants are fixed text.
    if industrial_common.has_table(conn, "plant_location"):
        sql = PLANTS_SQL.format(loc_cols=", l.latitude, l.longitude, l.precision AS location_precision",
                                loc_join=" LEFT JOIN plant_location l ON l.plant_id = p.plant_id")
    else:
        sql = PLANTS_SQL.format(loc_cols="", loc_join="")
    return rows(conn, sql)


def api_plant_machines(conn, req):
    plant_id = req.args[0]
    plant = one(conn, "SELECT plant_id, city, state, role FROM plant WHERE plant_id = ?", (plant_id,))
    if plant is None:
        raise NotFound(f"plant {plant_id} not found")
    plant["machines"] = rows(conn, """
        SELECT m.machine_id, m.machine_name, m.model, mt.name AS machine_type, m.age_years
        FROM machine m
        JOIN machine_type mt ON mt.source_model = m.model
        WHERE m.plant_id = ?
        ORDER BY mt.machine_type_id, m.machine_name
    """, (plant_id,))
    return plant


def api_machine(conn, req):
    """Machine details. With ?as_of=YYYY-MM-DD every statistic only uses data up to
    that morning's 06:00 (no future data). Without it: the full history, as before."""
    machine_id = req.args[0]
    as_of = industrial_common.as_of_from(req.query) if req.query.get("as_of") else "9999-12-31 23:59:59"
    machine = one(conn, """
        SELECT m.machine_id, m.machine_name, m.model, m.age_years,
               mt.name AS machine_type, mt.description AS machine_type_description,
               p.plant_id, p.city AS plant_city, p.state AS plant_state
        FROM machine m
        JOIN machine_type mt ON mt.source_model = m.model
        JOIN plant p         ON p.plant_id = m.plant_id
        WHERE m.machine_id = ?
    """, (machine_id,))
    if machine is None:
        raise NotFound(f"machine {machine_id} not found")

    # Telemetry: one aggregate pass over this machine's ~8,760 readings
    # (uses the UNIQUE (machine_id, ts) index).
    agg = one(conn, """
        SELECT COUNT(*) AS readings, MIN(ts) AS first_ts, MAX(ts) AS last_ts,
               MIN(volt) AS volt_min, AVG(volt) AS volt_avg, MAX(volt) AS volt_max,
               MIN(rotate) AS rotate_min, AVG(rotate) AS rotate_avg, MAX(rotate) AS rotate_max,
               MIN(pressure) AS pressure_min, AVG(pressure) AS pressure_avg, MAX(pressure) AS pressure_max,
               MIN(vibration) AS vibration_min, AVG(vibration) AS vibration_avg, MAX(vibration) AS vibration_max
        FROM telemetry WHERE machine_id = ? AND ts <= ?
    """, (machine_id, as_of))
    latest = one(conn, """
        SELECT ts, volt, rotate, pressure, vibration
        FROM telemetry WHERE machine_id = ? AND ts <= ? ORDER BY ts DESC LIMIT 1
    """, (machine_id, as_of))
    metrics = ["volt", "rotate", "pressure", "vibration"]
    telemetry = {
        "readings": agg["readings"],
        "first_ts": agg["first_ts"],
        "last_ts": agg["last_ts"],
        "metrics": {
            m: {
                "min": agg[f"{m}_min"],
                "avg": agg[f"{m}_avg"],
                "max": agg[f"{m}_max"],
                "latest": latest[m] if latest else None,
            } for m in metrics
        },
        "latest_ts": latest["ts"] if latest else None,
    }

    errors_by_code = rows(conn, """
        SELECT error_code, COUNT(*) AS count, MAX(ts) AS last_ts
        FROM error_event WHERE machine_id = ? AND ts <= ?
        GROUP BY error_code ORDER BY error_code
    """, (machine_id, as_of))
    failures_by_component = rows(conn, """
        SELECT component_code, COUNT(*) AS count, MAX(ts) AS last_ts
        FROM failure_event WHERE machine_id = ? AND ts <= ?
        GROUP BY component_code ORDER BY component_code
    """, (machine_id, as_of))
    maintenance_by_component = rows(conn, """
        SELECT component_code, COUNT(*) AS count, MAX(ts) AS last_ts
        FROM maintenance_event WHERE machine_id = ? AND ts <= ?
        GROUP BY component_code ORDER BY component_code
    """, (machine_id, as_of))

    recent_events = rows(conn, """
        SELECT * FROM (
            SELECT 'error' AS kind, ts, error_code AS detail
              FROM error_event WHERE machine_id = :id AND ts <= :as_of
            UNION ALL
            SELECT 'failure', ts, component_code
              FROM failure_event WHERE machine_id = :id AND ts <= :as_of
            UNION ALL
            SELECT 'maintenance', ts, component_code
              FROM maintenance_event WHERE machine_id = :id AND ts <= :as_of
        ) ORDER BY ts DESC LIMIT 25
    """, {"id": machine_id, "as_of": as_of})

    alerts = one(conn, """
        SELECT COUNT(*) AS total,
               SUM(status IN ('open', 'acknowledged')) AS active,
               SUM(status IN ('open', 'acknowledged') AND telemetry_id IS NOT NULL) AS active_immediate,
               SUM(status IN ('open', 'acknowledged') AND telemetry_id IS NULL) AS active_checkin
        FROM alert WHERE machine_id = ? AND triggered_ts <= ?
    """, (machine_id, as_of))
    work_orders = one(conn, """
        SELECT COUNT(*) AS total,
               SUM(status NOT IN ('done', 'closed')) AS open
        FROM work_order WHERE machine_id = ?
    """, (machine_id,))

    return {
        "machine": machine,
        "telemetry": telemetry,
        "errors": {"total": sum(e["count"] for e in errors_by_code), "by_code": errors_by_code},
        "failures": {"total": sum(f["count"] for f in failures_by_component), "by_component": failures_by_component},
        "maintenance": {"total": sum(x["count"] for x in maintenance_by_component), "by_component": maintenance_by_component},
        "alerts": {"total": alerts["total"], "active": alerts["active"] or 0,
                   "active_immediate": alerts["active_immediate"] or 0, "active_checkin": alerts["active_checkin"] or 0},
        "work_orders": {"total": work_orders["total"], "open": work_orders["open"] or 0},
        "recent_events": recent_events,
        "as_of": None if as_of.startswith("9999") else as_of,
    }


# ---------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------

# NotFound and BadRequest are imported from industrial.common so the original
# routes and the industrial routes report errors the same way.


@dataclass
class Request:
    args: tuple                                 # integers captured from the URL
    query: dict = field(default_factory=dict)   # ?key=value
    body: dict = field(default_factory=dict)    # JSON body of a POST
    admin: str | None = None                    # signed-in administrator (None = public visitor or technician)
    user: str | None = None                     # signed-in account name (administrator or technician)
    role: str | None = None                     # 'admin', 'technician' or None (public visitor)
    technician_id: int | None = None            # technician.technician_id of a technician account


def day_from(value):
    try:
        return predictive.parse_day(value)
    except ValueError as e:
        raise BadRequest(f"bad date {value!r}: {e}")


def api_daily_report(conn, req):
    return annotate_evidence(conn, annotate_locks(conn, predictive.daily_report(conn, day_from(req.query.get("date")))))


def api_report_preview(conn, req):
    """READ-ONLY: what POST /api/daily-report/generate would record for that morning.
    Opening the check-in calls this and GET /api/daily-report; nothing is written
    until the user presses "Record tasks" (the explicit POST)."""
    day = day_from(req.query.get("date"))
    ts = predictive.as_of(day)
    findings = predictive.detect(conn, day)
    per_source = predictive.alerts_unique_per_source(conn)
    new, held = [], []
    for f in findings:
        rid = f["rule"]["alert_rule_id"]
        item = {"machine_id": f["machine_id"], "rule": f["rule"]["rule_code"],
                "change_pct": f["change_pct"], "message": f["message"]}
        # Same ownership rules as predictive.generate: only the check-in's own alerts (telemetry_id NULL)
        # make a finding "already known". Without migration 008 an active trigger alert on the same
        # machine and rule holds it; with 008 (one active alert per source) it is recorded as new.
        if conn.execute("""SELECT 1 FROM alert WHERE machine_id = ? AND alert_rule_id = ? AND telemetry_id IS NULL
                           AND (status IN ('open', 'acknowledged') OR triggered_ts = ?)""",
                        (f["machine_id"], rid, ts)).fetchone() is not None:
            continue
        if conn.execute("""SELECT 1 FROM alert WHERE machine_id = ? AND alert_rule_id = ? AND telemetry_id IS NOT NULL
                           AND status IN ('open', 'acknowledged')""", (f["machine_id"], rid)).fetchone() is not None:
            item["immediate_alert_same_rule"] = True
            (new if per_source else held).append(item)
        else:
            new.append(item)
    stale = conn.execute("""SELECT COUNT(*) FROM alert WHERE status IN ('open', 'acknowledged')
                            AND triggered_ts < ? AND telemetry_id IS NULL""", (ts,)).fetchone()[0]
    immediate = conn.execute("""SELECT COUNT(*) FROM alert WHERE status IN ('open', 'acknowledged')
                                AND triggered_ts <= ? AND telemetry_id IS NOT NULL""", (ts,)).fetchone()[0]
    return {"date": day.isoformat(), "as_of": ts, "findings": len(findings), "new_tasks": new,
            "held_by_immediate_alert": held,
            "alerts_unique_per_source": per_source,
            "older_open_tasks_to_recheck": stale,
            "immediate_alerts_active_not_managed_here": immediate,
            "note": "Preview only. Nothing has been written. Record tasks manages only the check-in's own tasks; "
                    "immediate alerts from the database trigger are acknowledged and resolved in Recorded alerts."}


def api_docs(conn, req):
    """The route table, generated from ROUTES (method, path, writes, summary)."""
    return {"routes": [{"method": m, "path": p.pattern.strip("^$").replace("(\\d+)", "{id}"), "writes": w,
                        "access": ACCESS_TEXT[access_level(m, p.pattern.strip("^$"), w)],
                        "summary": (doc or (h.__doc__ or "").strip().split("\n")[0])}
                       for m, p, h, w, *rest in ROUTES for doc in [rest[0] if rest else None]],
            "rules": ["GET requests use a read-only SQLite connection (mode=ro).",
                      "Every value from the URL or body is a bound parameter.",
                      "as_of (YYYY-MM-DD) = that morning's 06:00; no data after it is used unless retrospective=1."]}


def api_generate_report(conn, req):
    day = day_from(req.body.get("date"))
    result = predictive.generate(conn, day)
    return {"generated": result, **annotate_evidence(conn, annotate_locks(conn, predictive.daily_report(conn, day)))}


class TaskLocked(Exception):
    """A tick/untick that would overwrite an automatic or later closure (HTTP 409)."""


def alert_lock(row) -> str | None:
    """Why a task may NOT be ticked any more, from the alert's CURRENT row.

    The inherited check-in computes a task's state for the viewed morning, so
    a task that was closed automatically on a LATER morning still shows as
    pending on earlier days. Ticking it there used to overwrite the automatic
    closure ("fixed" or "back to normal") with a manual inspection, and
    unticking then reopened it (D-09; this is how dev alert 8 was reopened).
    This guard keeps the original alert states and transitions; it only
    refuses the two writes that would destroy recorded information.
    """
    status, ack, closed = row["status"], row["acknowledged_ts"], row["closed_ts"]
    if status in ("open", "acknowledged"):
        return None
    if status == "dismissed":
        return "normal"           # closed automatically: readings back to normal
    if status == "resolved" and ack is None:
        return "fixed"            # closed automatically: component replaced
    if status == "resolved" and ack is not None and ack == closed:
        return "inspected"        # ticked by a technician (may be unticked)
    return "closed"


def annotate_evidence(conn, report: dict) -> dict:
    """Add the numbers behind each task (baseline, 24 h average, boundary from
    alert_rule) on the morning it was raised. Read-only; the task itself and
    its kind come unchanged from predictive.daily_report."""
    from industrial import thresholds
    ids = [t["alert_id"] for t in report.get("tasks", [])]
    if not ids:
        return report
    info = {r[0]: r for r in conn.execute(
        f"""SELECT a.alert_id, r.metric, r.rule_code, r.rule_type, a.telemetry_id, r.operator, r.threshold
            FROM alert a JOIN alert_rule r ON r.alert_rule_id = a.alert_rule_id
            WHERE a.alert_id IN ({','.join('?' * len(ids))})""", ids)}
    for t in report["tasks"]:
        a = info.get(t["alert_id"])
        if a is None:
            continue
        t["metric"] = a["metric"]
        # Origin of the alert row (see industrial/alerts.py): the T-15 trigger stores the triggering
        # reading, the daily check-in stores none. observed_value of an absolute rule is the reading
        # itself, not a percentage, so the interface must not print it as "change %".
        t["origin"] = "reading" if a["telemetry_id"] is not None else "checkin"
        t["rule_code"], t["rule_type"] = a["rule_code"], a["rule_type"]
        t["rule_condition"] = f"{a['operator']} {a['threshold']:g}" + (" %" if a["rule_type"] == "baseline_deviation" else "")
        # The 24 h / 7-day evidence belongs to the check-in's own rule; attach it only when that is
        # the rule of this alert (a reading-level or absolute-rule alert was decided differently).
        evidence = None
        if t["origin"] == "checkin":
            evidence = thresholds.task_evidence(conn, t["machine"]["machine_id"], t["metric"], t["raised"])
            if evidence and evidence.get("rule_code") != a["rule_code"]:
                evidence = None
        t["evidence"] = evidence
    return report


def annotate_locks(conn, report: dict) -> dict:
    """Add `locked` (and the real closure time) to tasks that look pending on
    the viewed morning but were closed later, so the UI does not offer a tick."""
    ids = [t["alert_id"] for t in report.get("tasks", [])]
    if not ids:
        return report
    cur = {r["alert_id"]: r for r in conn.execute(
        f"SELECT alert_id, status, acknowledged_ts, closed_ts FROM alert WHERE alert_id IN ({','.join('?' * len(ids))})", ids)}
    for t in report["tasks"]:
        r = cur.get(t["alert_id"])
        lock = alert_lock(r) if r is not None else None
        if t["state"] == "pending" and lock not in (None,):
            t["locked"] = lock
            t["closed_later"] = r["closed_ts"]
    return report


def api_set_inspected(conn, req):
    inspected = req.body.get("inspected")
    if not isinstance(inspected, bool):
        raise BadRequest('body needs "inspected": true or false')
    row = conn.execute("SELECT status, acknowledged_ts, closed_ts, telemetry_id FROM alert WHERE alert_id = ?",
                       (req.args[0],)).fetchone()
    if row is None:
        raise NotFound(f"task {req.args[0]} not found")
    if row["telemetry_id"] is not None:
        raise TaskLocked(f"alert {req.args[0]} is an immediate alert opened by the database trigger, not a check-in "
                         "task. Acknowledge or resolve it in Predictive maintenance -> Recorded alerts.")
    lock = alert_lock(row)
    if inspected and lock is not None:
        text = {"fixed": "it was closed automatically because the component was replaced",
                "normal": "it was closed automatically because the readings went back to normal",
                "inspected": "it is already marked as inspected",
                "closed": "it is already closed"}[lock]
        raise TaskLocked(f"task {req.args[0]} cannot be ticked: {text} (on {row['closed_ts']}). "
                         "Ticking it on an earlier morning would overwrite that record.")
    if not inspected and lock != "inspected":
        raise TaskLocked(f"task {req.args[0]} cannot be unticked: only a task a technician ticked can be unticked.")
    try:
        return predictive.set_inspected(conn, req.args[0], inspected, day_from(req.body.get("date")))
    except LookupError as e:
        raise NotFound(str(e))
    except ValueError as e:
        raise BadRequest(str(e))


# (method, regex, handler, needs a writable connection).
# Captured groups are digits only and passed as int in req.args.
ROUTES = [
    ("GET",  re.compile(r"^/api/health$"), api_health, False),
    ("GET",  re.compile(r"^/api/plants$"), api_plants, False),
    ("GET",  re.compile(r"^/api/plants/(\d+)/machines$"), api_plant_machines, False),
    ("GET",  re.compile(r"^/api/machines/(\d+)$"), api_machine, False),
    ("GET",  re.compile(r"^/api/daily-report$"), api_daily_report, False),
    ("POST", re.compile(r"^/api/daily-report/generate$"), api_generate_report, True),
    ("POST", re.compile(r"^/api/tasks/(\d+)/inspected$"), api_set_inspected, True),
    ("GET",  re.compile(r"^/api/daily-report/preview$"), api_report_preview, False,
     "READ-ONLY preview of the tasks POST /api/daily-report/generate would record"),
    ("GET",  re.compile(r"^/api/docs$"), api_docs, False, "This route list"),
] + [(m, re.compile(p), h, w, doc) for m, p, h, w, doc in industrial_routes.ROUTES]

MAX_BODY = 64_000

# ---------------------------------------------------------------------
# Access policy (deny by default)
# ---------------------------------------------------------------------
# Every route that opens a writable connection, and every non-GET route, needs
# a signed-in administrator, a valid CSRF token and a same-origin request.
# Exceptions are listed here explicitly: read-only POSTs and the login itself.
PUBLIC_NON_GET = {"/api/maintenance/plans/validate"}    # read-only connection (mode=ro)
ADMIN_GET = {"/api/auth/audit", "/api/technician/workload"}
# Routes a signed-in TECHNICIAN may also call (group feedback, local proposal). The handler itself
# restricts a technician to their own records: industrial/technician_tasks.py (own check-in only) and
# industrial/work_orders.api_change_status (own work orders, limited moves). Keys are route patterns.
STAFF_ROUTES = {("GET", r"/api/technician/check-in"), ("POST", r"/api/work-orders/(\d+)/status")}
ACCESS_TEXT = {"public": "public", "admin": "administrator",
               "staff": "administrator or the assigned technician (own records only)"}


def access_level(method: str, pattern: str, write: bool) -> str:
    """'public', 'staff' (administrator or technician) or 'admin'. Deny by default: every write and every
    non-GET outside PUBLIC_NON_GET needs a signed-in account."""
    if (method, pattern) in STAFF_ROUTES:
        return "staff"
    if write or (method != "GET" and pattern not in PUBLIC_NON_GET) or pattern in ADMIN_GET:
        return "admin"
    return "public"


def needs_admin(method: str, path: str, write: bool) -> bool:
    """True when the route needs a signed-in account (and, for non-GET, the CSRF token)."""
    return access_level(method, path, write) != "public"


def technician_identity(technician_id) -> dict | None:
    """The technician row a technician account is bound to, if it still exists and is active (app database)."""
    if not isinstance(technician_id, int):
        return None
    try:
        conn = connect(False)
        try:
            t = one(conn, "SELECT technician_id, full_name, specialty, is_active FROM technician WHERE technician_id = ?",
                    (technician_id,))
        finally:
            conn.close()
    except sqlite3.Error:
        return None
    return t if t and t["is_active"] else None


def session_view(s: dict) -> dict:
    """What /api/auth/session and the login answer say about a signed-in account (no secrets but the CSRF token)."""
    out = {"authenticated": True, "mode": s["role"], "role": s["role"], "username": s["username"],
           "csrf_token": s["csrf_token"], "expires_ts": s["expires_ts"]}
    if s["role"] == "technician":
        t = s.get("technician") or {}
        out["technician"] = {"technician_id": t.get("technician_id"), "full_name": t.get("full_name"),
                             "specialty": t.get("specialty")}
    return out


def _importmap_hash() -> str:
    """CSP hash of the inline import map in index.html (the only inline script)."""
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    m = re.search(r'<script type="importmap">(.*?)</script>', html, re.S)
    return "'sha256-" + base64.b64encode(hashlib.sha256(m.group(1).encode("utf-8")).digest()).decode() + "'" if m else ""


CSP = None


def csp() -> str:
    global CSP
    if CSP is None:
        CSP = ("default-src 'self'; "
               f"script-src 'self' {_importmap_hash()}; "
               "style-src 'self' 'unsafe-inline'; "         # chart libraries set inline styles
               "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; worker-src 'self' blob:; "
               "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
    return CSP


AUDIT_ACTION = {
    "/api/daily-report/generate": ("tasks_recorded", "alert"),
    "/api/tasks/{id}/inspected": ("task_inspected", "alert"),
    "/api/maintenance/plans": ("plan_created", "maintenance_plan"),
    "/api/maintenance/plans/{id}": ("plan_updated", "maintenance_plan"),
    "/api/scenarios/generate": ("scenario_generated", "operational_scenario"),
    "/api/scenarios/{id}/delete": ("scenario_deleted", "operational_scenario"),
    "/api/work-orders": ("work_order_created", "work_order"),
    "/api/work-orders/{id}/status": ("work_order_status_changed", "work_order"),
    "/api/alerts/{id}/status": ("alert_status_changed", "alert"),
}


class Handler(BaseHTTPRequestHandler):
    server_version = "MachineXUI/0.2"
    sys_version = ""        # the Server header names the app only, not the Python version

    def do_GET(self):
        url = urlparse(self.path)
        if url.path.startswith("/api/"):
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            self.handle_api("GET", url.path, query, {})
        else:
            self.handle_static(url.path)

    def do_HEAD(self):
        # Same status and headers as GET, no body (link previews, monitors, curl -I).
        self.do_GET()

    def _body(self, body: bytes):
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_POST(self):
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self.send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body too large"})
        # Writes only from this app: a JSON content type forces a CORS
        # preflight (which this server never approves), and a browser Origin,
        # when present, must be this server. Blocks cross-site form/text POSTs.
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            return self.send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Content-Type must be application/json"})
        # Every POST must name its origin (browsers always send Origin on fetch POSTs;
        # Referer as a fallback) and it must be this host: blocks cross-site requests.
        origin = self.headers.get("Origin") or self.headers.get("Referer")
        if not origin or urlparse(origin).netloc != (self.headers.get("Host") or ""):
            return self.send_json(HTTPStatus.FORBIDDEN, {"error": "cross-origin or origin-less requests are not allowed"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self.send_json(HTTPStatus.BAD_REQUEST, {"error": "body must be a JSON object"})
        self.handle_api("POST", url.path, {}, body)

    # ---- identity helpers -------------------------------------------------
    def client_address_text(self) -> str:
        """The visitor's address: nginx's X-Real-IP when the peer is the local proxy."""
        peer = self.client_address[0]
        if peer in ("127.0.0.1", "::1"):
            return (self.headers.get("X-Real-IP") or peer).strip()[:64]
        return peer

    def proxied(self) -> bool:
        return self.headers.get("X-Forwarded-Proto") is not None

    def https(self) -> bool:
        """HTTPS at the edge (nginx) or a direct loopback request during local development."""
        xfp = self.headers.get("X-Forwarded-Proto")
        if xfp is not None:
            return xfp == "https"
        return self.client_address[0] in ("127.0.0.1", "::1")

    def cookie_path(self) -> str:
        prefix = self.headers.get("X-Forwarded-Prefix") or ""
        return (prefix if re.fullmatch(r"/[A-Za-z0-9_-]+", prefix) else "") + "/"

    def session_token(self) -> str | None:
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == auth.COOKIE and v:
                return v
        return None

    def current_session(self) -> dict | None:
        """The live session of the request's cookie. A technician session also needs its technician row to
        exist and be active in the application database (checked on every request, not only at sign-in)."""
        s = auth.session_for(self.session_token())
        if s and s["role"] == "technician":
            s["technician"] = technician_identity(s["technician_id"])
            if s["technician"] is None:
                return None
        return s

    # ---- auth endpoints ---------------------------------------------------
    def handle_auth(self, method, path, body):
        secure = self.proxied()            # behind nginx always Secure; plain cookie only for local http
        if method == "GET" and path == "/api/auth/session":
            s = self.current_session()
            return self.send_json(HTTPStatus.OK, session_view(s) if s else {"authenticated": False, "mode": "public"})
        if method == "POST" and path == "/api/auth/login":
            if not self.https():
                return self.send_json(HTTPStatus.FORBIDDEN, {"error": "Sign-in requires HTTPS."})
            try:
                s = auth.login(str(body.get("username") or ""), str(body.get("password") or ""),
                               self.client_address_text(), self.session_token())
            except auth.Throttled as e:
                return self.send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": str(e)},
                                      headers=[("Retry-After", str(e.retry_after))])
            except auth.AuthError as e:
                return self.send_json(HTTPStatus.UNAUTHORIZED, {"error": str(e)})
            if s["role"] == "technician":
                s["technician"] = technician_identity(s["technician_id"])
                if s["technician"] is None:          # account bound to a missing or inactive technician
                    auth.logout(s["token"])
                    auth.record(s["username"], "login", "session", None, "denied", "technician missing or inactive")
                    return self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Invalid username or password."})
            return self.send_json(HTTPStatus.OK, session_view(s),
                                  headers=[("Set-Cookie", auth.cookie_header(s["token"], self.cookie_path(), secure))])
        if method == "POST" and path == "/api/auth/logout":
            auth.logout(self.session_token())
            return self.send_json(HTTPStatus.OK, {"authenticated": False, "mode": "public"},
                                  headers=[("Set-Cookie", auth.clear_cookie_header(self.cookie_path(), secure))])
        if method == "GET" and path == "/api/auth/audit":
            s = self.current_session()
            if not s:
                return self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Administrator sign-in required.", "code": "auth_required"})
            if s["role"] != "admin":
                return self.send_json(HTTPStatus.FORBIDDEN, {"error": "Administrator access required.", "code": "forbidden"})
            return self.send_json(HTTPStatus.OK, {"entries": auth.recent_audit(200)})
        return self.send_json(HTTPStatus.NOT_FOUND, {"error": f"no API route for {method} {path}"})

    # ---- dispatcher -------------------------------------------------------
    def handle_api(self, method, path, query, body):
        if path.startswith("/api/auth/"):
            return self.handle_auth(method, path, body)
        for route_method, pattern, handler, write, *_doc in ROUTES:
            m = pattern.match(path)
            if not m or route_method != method:
                continue
            req = Request(tuple(int(g) for g in m.groups()), query, body)
            level = access_level(method, pattern.pattern.strip("^$"), write)
            protected = level != "public"
            if protected:
                s = self.current_session()
                if not s:
                    return self.send_json(HTTPStatus.UNAUTHORIZED, {
                        "error": ("Sign-in required: this shows a technician's personal assigned tasks." if level == "staff" and method == "GET"
                                  else "Administrator access required. Public visitors can explore everything but not change shared records."),
                        "code": "auth_required"})
                if level == "admin" and s["role"] != "admin":
                    auth.record(s["username"], "forbidden", None, None, "denied", f"{method} {path}")
                    return self.send_json(HTTPStatus.FORBIDDEN, {
                        "error": "Administrator access required. A technician account can see its own tasks and move its own "
                                 "work orders, nothing else.", "code": "forbidden"})
                if method != "GET" and not auth.csrf_ok(s, self.headers.get("X-CSRF-Token")):
                    return self.send_json(HTTPStatus.FORBIDDEN, {"error": "Missing or invalid CSRF token.", "code": "csrf"})
                req.user, req.role = s["username"], s["role"]
                req.admin = s["username"] if s["role"] == "admin" else None
                req.technician_id = s["technician_id"] if s["role"] == "technician" else None
            status, data = HTTPStatus.OK, None
            try:
                conn = connect(write)
                try:
                    data = handler(conn, req)
                finally:
                    conn.close()
            except WorkOrderRejected as e:          # refused by the input checks or by the database
                status, data = (HTTPStatus.CONFLICT if e.db_message else HTTPStatus.BAD_REQUEST), e.payload()
            except NotFound as e:
                status, data = HTTPStatus.NOT_FOUND, {"error": str(e)}
            except BadRequest as e:
                status, data = HTTPStatus.BAD_REQUEST, {"error": str(e)}
            except TaskLocked as e:
                status, data = HTTPStatus.CONFLICT, {"error": str(e)}
            except Forbidden as e:                  # signed in, but another technician's records
                status, data = HTTPStatus.FORBIDDEN, {"error": str(e), "code": "forbidden"}
            except sqlite3.IntegrityError as e:     # only reachable by administrators (writes)
                status, data = HTTPStatus.CONFLICT, {"error": f"not allowed by the database rules: {e}"}
            except sqlite3.Error as e:
                self.log_error("database error in %s %s: %r", method, path, e)
                status, data = HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "database error (details are in the server log)"}
            except Exception as e:   # never drop the connection: report the failure as JSON
                self.log_error("unhandled error in %s %s: %r", method, path, e)
                status, data = HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal error (details are in the server log)"}
            if protected and method != "GET":
                self.audit_write(req, pattern.pattern, status, data)
            return self.send_json(status, data)
        self.send_json(HTTPStatus.NOT_FOUND, {"error": f"no API route for {method} {path}"})

    def audit_write(self, req, pattern, status, data):
        key = pattern.strip("^$").replace("(\\d+)", "{id}")
        action, entity = AUDIT_ACTION.get(key, (key, None))
        ident = req.args[0] if req.args else None
        if ident is None and isinstance(data, dict):
            ident = (data.get("plan_id") or data.get("scenario_id") or data.get("work_order_id")
                     or (data.get("plan") or {}).get("plan_id"))
        detail = None
        if action == "task_inspected":
            detail = f"inspected={req.body.get('inspected')} date={req.body.get('date')}"
        elif action == "tasks_recorded":
            detail = f"date={req.body.get('date')}"
        elif action == "work_order_status_changed" and status == HTTPStatus.OK:
            detail = f"{data.get('before')} -> {data.get('after')}"
        elif action == "alert_status_changed" and status == HTTPStatus.OK:
            # The alert table has no column for a reason, so a dismissal's reason is kept here.
            detail = f"{data.get('before')} -> {data.get('after')} at {data.get('at')}" + (
                f"; reason: {data.get('reason')}" if data.get("reason") else "")
        elif status != HTTPStatus.OK and isinstance(data, dict):
            detail = data.get("db_message") or data.get("error")
        try:
            auth.record(req.user or req.admin, action, entity, ident, "ok" if status == HTTPStatus.OK else f"error {int(status)}", detail)
        except sqlite3.Error as e:
            self.log_error("audit log write failed: %r", e)

    def handle_static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        target = (FRONTEND_DIR / path.lstrip("/")).resolve()
        # Refuse anything outside the frontend folder (e.g. /../backend/app.py).
        if FRONTEND_DIR.resolve() not in target.parents or not target.is_file():
            return self.send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
        body = target.read_bytes()
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.security_headers()
        self.end_headers()
        self._body(body)

    def security_headers(self):
        self.send_header("Content-Security-Policy", csp())
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")

    def send_json(self, status, data, headers=()):
        body = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        # Same origin only: no Access-Control-Allow-Origin header (credentials are cookies).
        self.send_header("Cache-Control", "no-store")
        self.security_headers()
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self._body(body)


def main() -> int:
    global DB_PATH
    ap = argparse.ArgumentParser(description="MachineX UI backend")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--db", type=Path, default=DB_PATH, help="path to machinex.db")
    ap.add_argument("--auth-db", type=Path, default=None,
                    help="administrator accounts and sessions (default: <db name>-auth.db next to --db)")
    ap.add_argument("--reset-alerts", action="store_true",
                    help="delete every alert (all daily-report tasks and ticks) before starting")
    args = ap.parse_args()

    DB_PATH = args.db.resolve()
    industrial_common.DB_PATH = DB_PATH
    auth.AUTH_DB = (args.auth_db or DB_PATH.with_name(DB_PATH.stem + "-auth.db")).resolve()
    auth.connect().close()                     # create the auth tables; no account is created here
    if not DB_PATH.exists():
        print(f"Database not found: {DB_PATH}\n"
              "Build it first:  cd MachineX-schema && uv run python ingest.py")
        return 1

    try:
        conn = connect(write=True)
        try:
            if args.reset_alerts:
                with conn:
                    n = conn.execute("DELETE FROM alert").rowcount
                print(f"Deleted {n} alerts")
            if added := predictive.ensure_rules(conn):
                print(f"Added {added} default alert rules to alert_rule")
            elif added := ensure_extension_rules(conn):
                print(f"Added {added} missing default alert rules to alert_rule (by rule_code)")
            if overlap := extension_rules.overlapping_baseline_rules(conn):
                extension_rules.align_extension_rules(conn)
                print(f"Switched off extension rules {overlap}: the team's baseline rule covers that sensor (T-13).")
            if changed := extension_rules.classify_rules(conn):
                print(f"Set the evaluation mode of {changed} (migration 007): check-in rules 'daily_average', "
                      "absolute rules 'reading'.")
            if (not extension_rules.has_evaluation_mode(conn)
                    and conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' "
                                     "AND name = 'trg_telemetry_check_alert_rules'").fetchone()
                    and conn.execute(f"""SELECT 1 FROM alert_rule WHERE is_active = 1 AND rule_code IN
                                         ({','.join('?' * len(extension_rules.EXTENSION_CODES))})""",
                                     extension_rules.EXTENSION_CODES).fetchone()):
                print("Warning: the database trigger (T-15) will also apply the check-in's 24-hour-average rules to "
                      "single readings. Apply migration 007 to a copy: "
                      "python UI/backend/industrial/migrate.py --db <database> --v7")
        finally:
            conn.close()
    except sqlite3.Error as e:
        print(f"Warning: could not prepare the database for the daily report: {e}")

    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"MachineX UI on http://{args.host}:{args.port}  (database: {DB_PATH})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
