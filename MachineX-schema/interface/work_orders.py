"""
interface/work_orders.py  |  Owner: Person 7 (backlog item T-18)

Creates work orders and moves them through their statuses. Every
statement comes from work_orders.sql and runs with bound parameters.

What is checked where:
  * Here, before writing: the form is complete, the machine exists, the
    technician covers the machine's plant (Q7's rule, which the schema does
    not enforce on its own), timestamps are real dates in the data period.
    These checks exist for clear messages and for the Q7 rule.
  * In the database, always: Person 5's trigger refuses illegal status
    changes, the CHECK constraints refuse incomplete rows, the foreign keys
    refuse unknown machines, technicians and alerts. When the database
    refuses, the transaction is rolled back and its own message is shown.

Each change runs in one transaction (BEGIN IMMEDIATE ... COMMIT); any
error rolls it back, so a refused request leaves no partial row.
"""
import re
import sqlite3
from pathlib import Path

from . import validation as v

SQL_FILE = Path(__file__).resolve().parent.parent / "work_orders.sql"
STATUS_TRIGGER = "trg_work_order_status_transitions"
STATUSES = v.STATUSES
TITLE_MAX = 200
TEXT_MAX = 2000


def load_statements(path: Path = SQL_FILE) -> dict:
    """{name: sql} from work_orders.sql (same parser as serve.py)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_mx_serve", path.parent / "serve.py")
    serve = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(serve)
    return {name: q["sql"] for name, q in serve.load_queries(path).items()}


SQL = load_statements()


class Rejected(Exception):
    """A request that was not carried out. message is for the person;
    db_message is SQLite's own text when the database refused it."""

    def __init__(self, message, db_message=None, field=None):
        super().__init__(message)
        self.message = message
        self.db_message = db_message
        self.field = field


def rows(conn, sql, params=None):
    cur = conn.execute(sql, params or {})
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def trigger_installed(conn) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = :n",
                        {"n": STATUS_TRIGGER}).fetchone() is not None


def get(conn, work_order_id: int):
    found = rows(conn, SQL["wo2_work_order"], {"work_order_id": work_order_id})
    return found[0] if found else None


def eligible_technicians(conn, machine_id: int) -> list:
    return rows(conn, SQL["wo3_eligible_technicians"], {"machine_id": machine_id})


def machine_alerts(conn, machine_id: int) -> list:
    return rows(conn, SQL["wo_machine_alerts"], {"machine_id": machine_id})


def machines(conn) -> list:
    return rows(conn, """
        SELECT m.machine_id, m.machine_name, p.city AS plant, mt.name AS machine_type
        FROM machine m JOIN plant p ON p.plant_id = m.plant_id
        JOIN machine_type mt ON mt.source_model = m.model
        ORDER BY p.plant_id, m.machine_name""")


def covers(conn, machine_id: int, technician_id: int) -> bool:
    return conn.execute(SQL["wo_technician_covers"],
                        {"machine_id": machine_id, "technician_id": technician_id}).fetchone()[0] > 0


def explain(db_message: str) -> str:
    """A plain-language line under the database's own message. The
    database text is always shown as it is; this only helps to read it."""
    m = db_message or ""
    if m.startswith("illegal status change"):
        return ("The status trigger allows: requested → planned → in_progress, in_progress ↔ "
                "waiting_parts, in_progress → done → closed. Please complete the required "
                "preceding status before trying again.")
    if m.startswith("CHECK constraint failed"):
        return ("The row would break a rule of the work_order table: a planned or later work "
                "order needs a technician, done and closed need a completion time and a "
                "technician note, closed needs a closing time, and no time may be earlier than "
                "the request time.")
    if m.startswith("FOREIGN KEY constraint failed"):
        return "The machine, technician or alert does not exist, or the alert belongs to another machine."
    if m.startswith("NOT NULL constraint failed"):
        return "A required field is missing."
    return "The database refused the change; nothing was saved."


def _int(value, field, label, required=True):
    value = (value or "").strip() if isinstance(value, str) else value
    if value in (None, ""):
        if required:
            raise Rejected(f"Please choose {label}.", field=field)
        return None
    if isinstance(value, int):
        return value
    if not re.fullmatch(r"\d{1,9}", value):
        raise Rejected(f"'{value}' is not a valid {label}: it must be a whole number.", field=field)
    return int(value)


def _ts(conn, value, field):
    norm, problems = v.parse_timestamp(value, field, v.data_period(conn))
    if problems:
        raise Rejected(problems[0]["message"], field=field)
    return norm


def _text(value, field, label, required, limit):
    value = (value or "").strip()
    if required and not value:
        raise Rejected(f"Please enter {label}.", field=field)
    if len(value) > limit:
        raise Rejected(f"{label[0].upper() + label[1:]} is too long ({len(value)} characters, at most {limit}).",
                       field=field)
    return value or None


def _run(conn, fn):
    """Run fn(conn) in one transaction; roll back on any error and turn a
    database refusal into Rejected with the database's own message."""
    conn.execute("PRAGMA foreign_keys = ON")      # must be set outside a transaction
    if conn.in_transaction:
        conn.rollback()
    conn.execute("BEGIN IMMEDIATE")
    try:
        result = fn(conn)
        conn.commit()
        return result
    except Rejected:
        conn.rollback()
        raise
    except sqlite3.Error as e:
        conn.rollback()
        raise Rejected("The database refused the change, so nothing was saved.", db_message=str(e)) from None


def create(conn, form: dict) -> int:
    """Create a work order in status 'requested'; return its id."""
    machine_id = _int(form.get("machine_id"), "machine_id", "a machine")
    source = (form.get("request_source") or "operator_report").strip()
    if source not in ("operator_report", "alert"):
        raise Rejected("The request source must be an operator report or an alert.", field="request_source")
    alert_id = _int(form.get("alert_id"), "alert_id", "an alert", required=(source == "alert"))
    if source == "operator_report":
        alert_id = None
    title = _text(form.get("title"), "title", "a title (what needs to be done)", True, TITLE_MAX)
    description = _text(form.get("description"), "description", "the description", False, TEXT_MAX)
    technician_id = _int(form.get("technician_id"), "technician_id", "a technician", required=False)
    requested_ts = _ts(conn, form.get("requested_ts"), "requested_ts")

    def write(c):
        if c.execute("SELECT 1 FROM machine WHERE machine_id = :id", {"id": machine_id}).fetchone() is None:
            raise Rejected(f"No machine exists with ID {machine_id}. Please select a valid machine.",
                           field="machine_id")
        if technician_id is not None:
            _check_coverage(c, machine_id, technician_id)
        cur = c.execute(SQL["wo_create"], {
            "machine_id": machine_id, "alert_id": alert_id, "request_source": source,
            "title": title, "description": description, "technician_id": technician_id,
            "requested_ts": requested_ts})
        return cur.lastrowid
    return _run(conn, write)


def _check_coverage(c, machine_id, technician_id):
    """Q7's rule, checked inside the same transaction as the write."""
    tech = c.execute("SELECT full_name, is_active FROM technician WHERE technician_id = :id",
                     {"id": technician_id}).fetchone()
    if tech is None:
        raise Rejected(f"No technician exists with ID {technician_id}.", field="technician_id")
    if not covers(c, machine_id, technician_id):
        plant = c.execute("SELECT p.city FROM machine m JOIN plant p ON p.plant_id = m.plant_id "
                          "WHERE m.machine_id = :id", {"id": machine_id}).fetchone()[0]
        why = "is not active" if not tech[1] else f"does not cover {plant}"
        raise Rejected(f"{tech[0]} {why}, so they cannot be assigned to this machine. Only "
                       f"technicians listed by Q7 for the machine's plant can be assigned.",
                       field="technician_id")


def legal_next_statuses(conn, work_order_id: int) -> dict:
    """Ask the database which status changes its trigger allows from the
    current status, by trying each one inside a savepoint that is always
    rolled back. Returns {status: True/False}. Nothing is changed. If the
    trigger is not installed, every status looks legal (see trigger_installed)."""
    result = {}
    current = conn.execute("SELECT status FROM work_order WHERE work_order_id = :id",
                           {"id": work_order_id}).fetchone()
    if current is None:
        return result
    if conn.in_transaction:
        conn.rollback()
    for status in STATUSES:
        if status == current[0]:
            continue
        conn.execute("SAVEPOINT probe")
        try:
            conn.execute(SQL["wo_set_status_only"], {"status": status, "work_order_id": work_order_id})
            result[status] = True
        except sqlite3.Error as e:
            # The trigger runs BEFORE the row's CHECKs: a CHECK failure means
            # the move itself is legal and only needs more fields.
            result[status] = not str(e).startswith("illegal status change")
        finally:
            conn.execute("ROLLBACK TO probe")
            conn.execute("RELEASE probe")
    if conn.in_transaction:
        conn.rollback()
    return result


def change_status(conn, work_order_id, form: dict) -> dict:
    """Move a work order to form['status'] with the fields that status
    needs. The database decides whether the move is legal."""
    work_order_id = _int(work_order_id, "work_order_id", "a work order")
    target = (form.get("status") or "").strip()
    if target not in STATUSES:
        raise Rejected("Please choose the new status.", field="status")

    def write(c):
        before = get(c, work_order_id)
        if before is None:
            raise Rejected(f"No work order exists with ID {work_order_id}.")
        if target == before["status"]:
            raise Rejected(f"The work order is already {target}.", field="status")
        params = {"work_order_id": work_order_id}
        if target == "planned":
            tech = _int(form.get("technician_id") or before["technician_id"], "technician_id",
                        "a technician (a planned work order needs one)")
            _check_coverage(c, before["machine_id"], tech)
            params.update(technician_id=tech, event_ts=_ts(c, form.get("event_ts"), "event_ts"))
            sql = SQL["wo_set_planned"]
        elif target == "in_progress":
            params["event_ts"] = _ts(c, form.get("event_ts"), "event_ts")
            sql = SQL["wo_set_in_progress"]
        elif target == "waiting_parts":
            sql = SQL["wo_set_waiting_parts"]
        elif target == "done":
            params["event_ts"] = _ts(c, form.get("event_ts"), "event_ts")
            # Not required here on purpose: an empty note is passed on as
            # NULL and the CHECK constraint refuses it with its own message.
            params["technician_note"] = _text(form.get("technician_note"), "technician_note",
                                              "the technician note", False, TEXT_MAX)
            sql = SQL["wo_set_done"]
        elif target == "closed":
            params["event_ts"] = _ts(c, form.get("event_ts"), "event_ts")
            sql = SQL["wo_set_closed"]
        else:  # 'requested': never legal after creation; the trigger says so
            params["status"] = target
            sql = SQL["wo_set_status_only"]
        cur = c.execute(sql, params)
        if cur.rowcount != 1:
            raise Rejected("The work order was not changed.")
        return {"before": before["status"], "after": target}
    return _run(conn, write)
