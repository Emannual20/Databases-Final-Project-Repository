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

import predictive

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


def api_health(conn, req):
    tables = ["plant", "machine", "telemetry", "error_event",
              "failure_event", "maintenance_event", "alert", "work_order"]
    # Table names come from the fixed list above, not from the request.
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
    return {"status": "ok", "database": str(DB_PATH), "row_counts": counts}


def api_plants(conn, req):
    return rows(conn, """
        SELECT p.plant_id, p.city, p.state, p.role, p.employees, p.site_area_m2,
               COUNT(m.machine_id) AS machine_count
        FROM plant p
        LEFT JOIN machine m ON m.plant_id = p.plant_id
        GROUP BY p.plant_id
        ORDER BY p.plant_id
    """)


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
    machine_id = req.args[0]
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
        FROM telemetry WHERE machine_id = ?
    """, (machine_id,))
    latest = one(conn, """
        SELECT ts, volt, rotate, pressure, vibration
        FROM telemetry WHERE machine_id = ? ORDER BY ts DESC LIMIT 1
    """, (machine_id,))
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
        FROM error_event WHERE machine_id = ?
        GROUP BY error_code ORDER BY error_code
    """, (machine_id,))
    failures_by_component = rows(conn, """
        SELECT component_code, COUNT(*) AS count, MAX(ts) AS last_ts
        FROM failure_event WHERE machine_id = ?
        GROUP BY component_code ORDER BY component_code
    """, (machine_id,))
    maintenance_by_component = rows(conn, """
        SELECT component_code, COUNT(*) AS count, MAX(ts) AS last_ts
        FROM maintenance_event WHERE machine_id = ?
        GROUP BY component_code ORDER BY component_code
    """, (machine_id,))

    recent_events = rows(conn, """
        SELECT * FROM (
            SELECT 'error' AS kind, ts, error_code AS detail
              FROM error_event WHERE machine_id = :id
            UNION ALL
            SELECT 'failure', ts, component_code
              FROM failure_event WHERE machine_id = :id
            UNION ALL
            SELECT 'maintenance', ts, component_code
              FROM maintenance_event WHERE machine_id = :id
        ) ORDER BY ts DESC LIMIT 25
    """, {"id": machine_id})

    alerts = one(conn, """
        SELECT COUNT(*) AS total,
               SUM(status IN ('open', 'acknowledged')) AS active
        FROM alert WHERE machine_id = ?
    """, (machine_id,))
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
        "alerts": {"total": alerts["total"], "active": alerts["active"] or 0},
        "work_orders": {"total": work_orders["total"], "open": work_orders["open"] or 0},
        "recent_events": recent_events,
    }


# ---------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------

class NotFound(Exception):
    pass


class BadRequest(Exception):
    pass


@dataclass
class Request:
    args: tuple                                 # integers captured from the URL
    query: dict = field(default_factory=dict)   # ?key=value
    body: dict = field(default_factory=dict)    # JSON body of a POST


def day_from(value):
    try:
        return predictive.parse_day(value)
    except ValueError as e:
        raise BadRequest(f"bad date {value!r}: {e}")


def api_daily_report(conn, req):
    return predictive.daily_report(conn, day_from(req.query.get("date")))


def api_generate_report(conn, req):
    day = day_from(req.body.get("date"))
    result = predictive.generate(conn, day)
    return {"generated": result, **predictive.daily_report(conn, day)}


def api_set_inspected(conn, req):
    inspected = req.body.get("inspected")
    if not isinstance(inspected, bool):
        raise BadRequest('body needs "inspected": true or false')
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
]

MAX_BODY = 10_000


class Handler(BaseHTTPRequestHandler):
    server_version = "MachineXUI/0.2"

    def do_GET(self):
        url = urlparse(self.path)
        if url.path.startswith("/api/"):
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            self.handle_api("GET", url.path, query, {})
        else:
            self.handle_static(url.path)

    def do_POST(self):
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self.send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body too large"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self.send_json(HTTPStatus.BAD_REQUEST, {"error": "body must be a JSON object"})
        self.handle_api("POST", url.path, {}, body)

    def handle_api(self, method, path, query, body):
        for route_method, pattern, handler, write in ROUTES:
            m = pattern.match(path)
            if not m or route_method != method:
                continue
            req = Request(tuple(int(g) for g in m.groups()), query, body)
            try:
                conn = connect(write)
                try:
                    data = handler(conn, req)
                finally:
                    conn.close()
                return self.send_json(HTTPStatus.OK, data)
            except NotFound as e:
                return self.send_json(HTTPStatus.NOT_FOUND, {"error": str(e)})
            except BadRequest as e:
                return self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            except sqlite3.IntegrityError as e:
                return self.send_json(HTTPStatus.CONFLICT, {"error": f"not allowed by the database rules: {e}"})
            except sqlite3.Error as e:
                return self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"database error: {e}"})
        self.send_json(HTTPStatus.NOT_FOUND, {"error": f"no API route for {method} {path}"})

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
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, data):
        body = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        # Lets a frontend served from another port (e.g. a dev server) call the API.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main() -> int:
    global DB_PATH
    ap = argparse.ArgumentParser(description="MachineX UI backend")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--db", type=Path, default=DB_PATH, help="path to machinex.db")
    ap.add_argument("--reset-alerts", action="store_true",
                    help="delete every alert (all daily-report tasks and ticks) before starting")
    args = ap.parse_args()

    DB_PATH = args.db.resolve()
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
