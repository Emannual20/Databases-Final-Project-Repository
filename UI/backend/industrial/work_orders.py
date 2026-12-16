"""
Work orders in the extended MachineX application (Person 7, backlog T-18/T-27).

The same workflow as the group's Datasette interface (branch
feature/p7-interface-work-orders), on the same work_order table:

  * Every statement comes from MachineX-schema/work_orders.sql, a verbatim
    copy of the group branch's file, and runs with bound parameters.
  * Person 5's trigger trg_work_order_status_transitions (migration 006)
    decides which status changes are legal; nothing here repeats its list.
  * The CHECK constraints and foreign keys of work_order decide which
    fields a status needs.
  * Q7's rule (only technicians covering the machine's plant) is checked on
    the server inside the write transaction, because the schema does not
    enforce it.

GET routes receive a read-only connection (app.connect(False)). To show
which moves the trigger allows without writing to the real database, the
work_order DDL, the trigger DDL and the one row are copied from the real
database into a private in-memory database and each move is tried there
(legal_next_statuses). The trigger text that decides is the live one.

Writes are only reachable by a signed-in administrator (app.needs_admin,
X-CSRF-Token, same Origin) and are recorded in the audit log by app.py.
"""
import re
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from .common import BadRequest, NotFound
from .technician_tasks import Forbidden

SQL_FILE = Path(__file__).resolve().parents[3] / "MachineX-schema" / "work_orders.sql"
STATUS_TRIGGER = "trg_work_order_status_transitions"
STATUSES = ("requested", "planned", "in_progress", "waiting_parts", "done", "closed")
TITLE_MAX = 200
TEXT_MAX = 2000
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
NAME_RE = re.compile(r"^--\s*name:\s*(\w+)\s*$")


def load_statements(path: Path = SQL_FILE) -> dict:
    """{name: sql} from work_orders.sql (the "-- name:" format of queries.sql)."""
    out, name, lines = {}, None, []
    for line in path.read_text(encoding="utf-8").splitlines() + ["-- name: _end"]:
        m = NAME_RE.match(line)
        if m:
            if name:
                out[name] = "\n".join(lines).strip().rstrip(";")
            name, lines = m.group(1), []
        elif name and not line.lstrip().startswith("--"):
            lines.append(line)
    out.pop("_end", None)
    return out


SQL = load_statements()


class Rejected(Exception):
    """A request that was not carried out. message is for the person;
    db_message is SQLite's own text when the database refused it."""

    def __init__(self, message, db_message=None, field=None):
        super().__init__(message)
        self.message, self.db_message, self.field = message, db_message, field

    def payload(self) -> dict:
        out = {"error": self.message, "field": self.field}
        if self.db_message:
            out["db_message"] = self.db_message
            out["explanation"] = explain(self.db_message)
        return out


def explain(db_message: str) -> str:
    """A plain-language line under the database's own message (shown unchanged)."""
    m = db_message or ""
    if m.startswith("illegal status change"):
        return ("The status trigger allows: requested → planned → in_progress, in_progress ↔ waiting_parts, "
                "in_progress → done → closed. Please complete the required preceding status before trying again.")
    if m.startswith("CHECK constraint failed"):
        return ("The row would break a rule of the work_order table: a planned or later work order needs a "
                "technician, done and closed need a completion time and a technician note, closed needs a "
                "closing time, and no time may be earlier than the request time.")
    if m.startswith("FOREIGN KEY constraint failed"):
        return "The machine, technician or alert does not exist, or the alert belongs to another machine."
    if m.startswith("NOT NULL constraint failed"):
        return "A required field is missing."
    return "The database refused the change; nothing was saved."


def rows(conn, sql, params=None):
    cur = conn.execute(sql, params or {})
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def trigger_installed(conn) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = :n",
                        {"n": STATUS_TRIGGER}).fetchone() is not None


_period_cache, _period_lock = {}, threading.Lock()


def data_period(conn) -> tuple:
    """(first, last) telemetry timestamp; read once per database file."""
    key = conn.execute("PRAGMA database_list").fetchone()[2]
    with _period_lock:
        if key not in _period_cache:
            _period_cache[key] = tuple(conn.execute("SELECT MIN(ts), MAX(ts) FROM telemetry").fetchone())
        return _period_cache[key]


def parse_timestamp(conn, value, field: str) -> str:
    raw = (value or "").strip() if isinstance(value, str) else ""
    hint = "YYYY-MM-DD HH:MM:SS, for example 2015-03-31 06:00:00"
    if not raw:
        raise Rejected(f"Enter the time as {hint}.", field=field)
    if not DATE_RE.fullmatch(raw):
        raise Rejected(f"Invalid date format: '{raw[:40]}'. Please enter the time as {hint}.", field=field)
    try:
        datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        raise Rejected(f"'{raw}' is not a real calendar date or time. Please check the day, month and time "
                       "(for example, February has no 30th).", field=field) from None
    first, last = data_period(conn)
    if first and not (first <= raw <= last):
        raise Rejected(f"{raw} is outside the period the data covers. The sensor data runs from {first} to "
                       f"{last}; please choose a date in that period.", field=field)
    return raw


def _int(value, field, label, required=True):
    if isinstance(value, bool):
        value = None
    if isinstance(value, int):
        return value
    value = (value or "").strip() if isinstance(value, str) else value
    if value in (None, ""):
        if required:
            raise Rejected(f"Please choose {label}.", field=field)
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{1,9}", value):
        raise Rejected(f"'{str(value)[:40]}' is not a valid {label}: it must be a whole number.", field=field)
    return int(value)


def _text(value, field, label, required, limit):
    value = (value or "").strip() if isinstance(value, str) else ""
    if required and not value:
        raise Rejected(f"Please enter {label}.", field=field)
    if len(value) > limit:
        raise Rejected(f"{label[0].upper() + label[1:]} is too long ({len(value)} characters, at most {limit}).",
                       field=field)
    return value or None


def _run(conn, fn):
    """fn(conn) in one transaction; any error rolls back. A database refusal
    becomes Rejected carrying SQLite's own message."""
    if not trigger_installed(conn):
        raise Rejected("Work orders cannot be changed: the database does not have Person 5's status trigger "
                       f"({STATUS_TRIGGER}). Apply migration 006 first: "
                       "python UI/backend/industrial/migrate.py --db <database> --v6")
    old = conn.isolation_level
    conn.isolation_level = None                       # explicit BEGIN/COMMIT below
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            result = fn(conn)
            conn.execute("COMMIT")
            return result
        except (Rejected, NotYours):
            conn.execute("ROLLBACK")
            raise
        except sqlite3.Error as e:
            conn.execute("ROLLBACK")
            raise Rejected("The database refused the change, so nothing was saved.", db_message=str(e)) from None
    finally:
        conn.isolation_level = old


def _covers(conn, machine_id, technician_id) -> bool:
    return conn.execute(SQL["wo_technician_covers"],
                        {"machine_id": machine_id, "technician_id": technician_id}).fetchone()[0] > 0


def _check_coverage(c, machine_id, technician_id):
    tech = c.execute("SELECT full_name, is_active FROM technician WHERE technician_id = :id",
                     {"id": technician_id}).fetchone()
    if tech is None:
        raise Rejected(f"No technician exists with ID {technician_id}.", field="technician_id")
    if not _covers(c, machine_id, technician_id):
        plant = c.execute("SELECT p.city FROM machine m JOIN plant p ON p.plant_id = m.plant_id "
                          "WHERE m.machine_id = :id", {"id": machine_id}).fetchone()[0]
        why = "is not active" if not tech[1] else f"does not cover {plant}"
        raise Rejected(f"{tech[0]} {why}, so they cannot be assigned to this machine. Only technicians listed "
                       "by Q7 for the machine's plant can be assigned.", field="technician_id")


def legal_next_statuses(conn, work_order_id: int):
    """{status: allowed} as decided by the live trigger, or None without it.

    The real database is only read: its work_order DDL, the trigger DDL and
    the row are copied into a private :memory: database where each status is
    tried. CHECK constraints are ignored there, so only the trigger decides
    (a CHECK failure on the real write means "allowed, but needs fields")."""
    trig = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = :n",
                        {"n": STATUS_TRIGGER}).fetchone()
    if trig is None:
        return None
    table = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'work_order'").fetchone()[0]
    cur = conn.execute("SELECT * FROM work_order WHERE work_order_id = :id", {"id": work_order_id})
    row = cur.fetchone()
    if row is None:
        return {}
    cols = [d[0] for d in cur.description]
    mem = sqlite3.connect(":memory:", isolation_level=None)
    try:
        mem.execute("PRAGMA ignore_check_constraints = ON")
        mem.execute(table)
        mem.execute(trig[0])
        mem.execute(f"INSERT INTO work_order ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(row))
        current, result = row[cols.index("status")], {}
        for status in STATUSES:
            if status == current:
                continue
            mem.execute("SAVEPOINT probe")
            try:
                mem.execute(SQL["wo_set_status_only"], {"status": status, "work_order_id": work_order_id})
                result[status] = True
            except sqlite3.Error as e:
                result[status] = not str(e).startswith("illegal status change")
            finally:
                mem.execute("ROLLBACK TO probe")
                mem.execute("RELEASE probe")
        return result
    finally:
        mem.close()


# ---- API handlers (conn, req) ---------------------------------------------

def api_list(conn, req):
    status = (req.query.get("status") or "").strip()
    if status and status not in STATUSES:
        raise BadRequest(f"Unknown status '{status[:30]}'. Choose one of: {', '.join(STATUSES)}, or none for all.")
    counts = {s: 0 for s in STATUSES}
    for s, n in conn.execute("SELECT status, COUNT(*) FROM work_order GROUP BY status"):
        counts[s] = n
    return {"work_orders": rows(conn, SQL["wo1_work_orders"], {"status": status}), "status": status or None,
            "counts": counts, "statuses": list(STATUSES), "trigger_installed": trigger_installed(conn),
            "source": "work_order table (official schema); statements from MachineX-schema/work_orders.sql"}


def api_form(conn, req):
    machines = rows(conn, """
        SELECT m.machine_id, m.machine_name, p.plant_id, p.city AS plant, mt.name AS machine_type
        FROM machine m JOIN plant p ON p.plant_id = m.plant_id
        JOIN machine_type mt ON mt.source_model = m.model
        ORDER BY p.plant_id, m.machine_name""")
    out = {"machines": machines, "period": list(data_period(conn)), "default_requested_ts": "2015-03-31 06:00:00",
           "trigger_installed": trigger_installed(conn)}
    raw = req.query.get("machine_id")
    if raw not in (None, ""):
        if not re.fullmatch(r"\d{1,9}", raw):
            raise BadRequest(f"'{raw[:40]}' is not a machine id. A machine id is a whole number, for example 17.")
        mid = int(raw)
        machine = next((m for m in machines if m["machine_id"] == mid), None)
        if machine is None:
            raise NotFound(f"No machine exists with ID {mid}. Please select a valid machine "
                           f"(the database has {len(machines)} machines).")
        alerts = rows(conn, SQL["wo_machine_alerts"], {"machine_id": mid})
        # Source of each alert (the shared SQL above is unchanged): telemetry_id set = immediate alert of the
        # database trigger, NULL = the daily check-in. One machine may have one of each for the same rule;
        # a work order still references ONE alert (work_order.alert_id), and nothing is created automatically.
        src = {r["alert_id"]: r for r in rows(conn, """
            SELECT a.alert_id, r.rule_code, CASE WHEN a.telemetry_id IS NULL THEN 'checkin' ELSE 'reading' END AS origin
            FROM alert a JOIN alert_rule r ON r.alert_rule_id = a.alert_rule_id WHERE a.machine_id = :machine_id""",
            {"machine_id": mid})}
        for a in alerts:
            a.update(rule_code=src[a["alert_id"]]["rule_code"], origin=src[a["alert_id"]]["origin"])
        out.update(machine=machine, technicians=rows(conn, SQL["wo3_eligible_technicians"], {"machine_id": mid}),
                   alerts=alerts)
    return out


def api_detail(conn, req):
    wid = req.args[0]
    found = rows(conn, SQL["wo2_work_order"], {"work_order_id": wid})
    if not found:
        raise NotFound(f"No work order exists with ID {wid}.")
    wo = found[0]
    legal = legal_next_statuses(conn, wid)
    times = [wo[k] for k in ("requested_ts", "planned_ts", "started_ts", "completed_ts", "closed_ts") if wo[k]]
    return {"work_order": wo, "trigger_installed": legal is not None,
            "allowed": [s for s, ok in (legal or {}).items() if ok],
            "refused": [s for s, ok in (legal or {}).items() if not ok],
            "technicians": rows(conn, SQL["wo3_eligible_technicians"], {"machine_id": wo["machine_id"]}),
            "last_ts": max(times), "period": list(data_period(conn))}


def api_create(conn, req):
    b = req.body
    machine_id = _int(b.get("machine_id"), "machine_id", "a machine")
    source = (b.get("request_source") or "operator_report")
    if source not in ("operator_report", "alert"):
        raise Rejected("The request source must be an operator report or an alert.", field="request_source")
    alert_id = _int(b.get("alert_id"), "alert_id", "an alert", required=(source == "alert")) if source == "alert" else None
    title = _text(b.get("title"), "title", "a title (what needs to be done)", True, TITLE_MAX)
    description = _text(b.get("description"), "description", "the description", False, TEXT_MAX)
    technician_id = _int(b.get("technician_id"), "technician_id", "a technician", required=False)
    requested_ts = parse_timestamp(conn, b.get("requested_ts"), "requested_ts")

    def write(c):
        if c.execute("SELECT 1 FROM machine WHERE machine_id = :id", {"id": machine_id}).fetchone() is None:
            raise Rejected(f"No machine exists with ID {machine_id}. Please select a valid machine.", field="machine_id")
        if technician_id is not None:
            _check_coverage(c, machine_id, technician_id)
        return c.execute(SQL["wo_create"], {
            "machine_id": machine_id, "alert_id": alert_id, "request_source": source, "title": title,
            "description": description, "technician_id": technician_id, "requested_ts": requested_ts}).lastrowid
    wid = _run(conn, write)
    return {"work_order_id": wid, "status": "requested",
            "message": f"Work order #{wid} was created with status requested."}


# What a signed-in technician may do with a work order assigned to them (group feedback, local proposal).
# Assigning work to someone else and the final sign-off (closed) stay with the administrator. The trigger and
# the CHECK constraints still decide whether a move is legal: a technician sees the same database errors.
TECHNICIAN_TARGETS = ("planned", "in_progress", "waiting_parts", "done")


class NotYours(Forbidden):
    """403: a technician acting on a work order that is not assigned to them, or a move reserved to administrators."""


def _technician_guard(req, before, target, body):
    """Called inside the write transaction, on the row as it is now (no time-of-check gap)."""
    if getattr(req, "role", None) != "technician":
        return
    if before["technician_id"] != req.technician_id:
        raise NotYours(f"Work order #{before['work_order_id']} is not assigned to you. A technician can only change "
                       "the status of their own work orders.")
    if target not in TECHNICIAN_TARGETS:
        raise NotYours(f"Moving a work order to {target} is reserved to an administrator (sign-off). "
                       f"A technician can move their own work orders to: {', '.join(TECHNICIAN_TARGETS)}.")
    other = body.get("technician_id")
    if other not in (None, "") and str(other).strip() != str(req.technician_id):
        raise NotYours("A technician cannot assign a work order to someone else.")


def api_change_status(conn, req):
    wid, b = req.args[0], req.body
    target = b.get("status") if isinstance(b.get("status"), str) else ""
    if target not in STATUSES:
        raise Rejected("Please choose the new status.", field="status")

    def write(c):
        before = rows(c, SQL["wo2_work_order"], {"work_order_id": wid})
        if not before:
            if getattr(req, "role", None) == "technician":       # same answer as "not yours": no probing of ids
                raise NotYours(f"Work order #{wid} is not assigned to you. A technician can only change the status "
                               "of their own work orders.")
            raise Rejected(f"No work order exists with ID {wid}.")
        before = before[0]
        _technician_guard(req, before, target, b)
        if target == before["status"]:
            raise Rejected(f"The work order is already {target}.", field="status")
        params = {"work_order_id": wid}
        if target == "planned":
            tech = _int(b.get("technician_id") or before["technician_id"], "technician_id",
                        "a technician (a planned work order needs one)")
            _check_coverage(c, before["machine_id"], tech)
            params.update(technician_id=tech, event_ts=parse_timestamp(c, b.get("event_ts"), "event_ts"))
            sql = SQL["wo_set_planned"]
        elif target == "in_progress":
            params["event_ts"] = parse_timestamp(c, b.get("event_ts"), "event_ts")
            sql = SQL["wo_set_in_progress"]
        elif target == "waiting_parts":
            sql = SQL["wo_set_waiting_parts"]
        elif target == "done":
            params["event_ts"] = parse_timestamp(c, b.get("event_ts"), "event_ts")
            # An empty note goes to the database as NULL: its CHECK refuses it with its own message.
            params["technician_note"] = _text(b.get("technician_note"), "technician_note", "the technician note",
                                              False, TEXT_MAX)
            sql = SQL["wo_set_done"]
        elif target == "closed":
            params["event_ts"] = parse_timestamp(c, b.get("event_ts"), "event_ts")
            sql = SQL["wo_set_closed"]
        else:                              # 'requested': never legal after creation; the trigger says so
            params["status"] = target
            sql = SQL["wo_set_status_only"]
        if c.execute(sql, params).rowcount != 1:
            raise Rejected("The work order was not changed.")
        return before["status"]
    previous = _run(conn, write)
    return {"work_order_id": wid, "before": previous, "after": target,
            "message": f"Work order #{wid} moved from {previous} to {target}."}
