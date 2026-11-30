"""
tests/test_schema.py  |  Owner: Person 1 (Schema architect)

Proves that schema.sql builds from an empty database and that its rules
reject bad data. Uses only Python's standard library.

Run from the project root:
    python tests/test_schema.py
"""
import sqlite3
import unittest
from pathlib import Path

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "schema.sql"


def fresh_db(foreign_keys=True):
    """Create an empty in-memory database and apply schema.sql to it."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    # The PRAGMA inside schema.sql only covers that script; every connection
    # must switch foreign keys on itself, so we set it explicitly here.
    conn.execute(f"PRAGMA foreign_keys = {'ON' if foreign_keys else 'OFF'}")
    return conn


def add_machine(conn, machine_id=1):
    conn.execute(
        "INSERT INTO machine (machine_id, model, age_years) VALUES (?, 'model3', 18)",
        (machine_id,),
    )


def add_reading(conn, machine_id=1, ts="2015-01-01 06:00:00",
                volt=170.5, rotate=440.1, pressure=100.2, vibration=40.3):
    conn.execute(
        "INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (machine_id, ts, volt, rotate, pressure, vibration),
    )


def add_error(conn, machine_id=1, ts="2015-01-03 07:00:00", code="error1"):
    conn.execute(
        "INSERT INTO error_event (machine_id, ts, error_code) VALUES (?, ?, ?)",
        (machine_id, ts, code),
    )


def add_rule(conn, code="VIB_HIGH", **over):
    row = dict(rule_code=code, description="Vibration too high", rule_type="absolute_threshold",
               metric="vibration", operator=">", threshold=50.0, severity="warning")
    row.update(over)
    cols = ", ".join(row)
    conn.execute(f"INSERT INTO alert_rule ({cols}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    return conn.execute("SELECT alert_rule_id FROM alert_rule WHERE rule_code = ?", (code,)).fetchone()[0]


def add_alert(conn, rule_id=1, machine_id=1, **over):
    row = dict(machine_id=machine_id, alert_rule_id=rule_id, triggered_ts="2015-01-05 10:00:00",
               observed_value=55.0, message="vibration above threshold")
    row.update(over)
    cols = ", ".join(row)
    cur = conn.execute(f"INSERT INTO alert ({cols}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    return cur.lastrowid


def add_technician(conn, name="A. Technician"):
    return conn.execute("INSERT INTO technician (full_name) VALUES (?)", (name,)).lastrowid


def add_work_order(conn, machine_id=1, **over):
    row = dict(machine_id=machine_id, request_source="operator_report", title="Check bearing",
               requested_ts="2015-01-05 11:00:00")
    row.update(over)
    cols = ", ".join(row)
    cur = conn.execute(f"INSERT INTO work_order ({cols}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    return cur.lastrowid


class SchemaBuildTests(unittest.TestCase):
    def test_builds_from_empty_database(self):
        """schema.sql creates all 10 tables in an empty database"""
        conn = fresh_db()
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        self.assertEqual(tables, {"machine", "component", "technician", "alert_rule", "telemetry",
                                  "error_event", "failure_event", "maintenance_event",
                                  "alert", "work_order"})

    def test_schema_version_recorded(self):
        """schema version is stored in the database (user_version = 2)"""
        conn = fresh_db()
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 2)


class TelemetryTests(unittest.TestCase):
    def test_valid_insert_succeeds(self):
        """a valid machine and a valid reading are accepted"""
        conn = fresh_db()
        add_machine(conn)
        add_reading(conn)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0], 1)

    def test_nonexistent_machine_rejected(self):
        """foreign key: reading for a machine_id that does not exist is rejected"""
        conn = fresh_db()
        add_machine(conn, 1)
        with self.assertRaises(sqlite3.IntegrityError) as ctx:
            add_reading(conn, machine_id=999)
        self.assertIn("FOREIGN KEY", str(ctx.exception))

    def test_duplicate_machine_timestamp_rejected(self):
        """unique (machine_id, ts): a second reading at the same time is rejected"""
        conn = fresh_db()
        add_machine(conn)
        add_reading(conn)
        with self.assertRaises(sqlite3.IntegrityError) as ctx:
            add_reading(conn, vibration=99.9)
        self.assertIn("UNIQUE", str(ctx.exception))

    def test_upsert_makes_reload_idempotent(self):
        """INSERT ... ON CONFLICT DO NOTHING: loading the same row twice keeps one row"""
        conn = fresh_db()
        add_machine(conn)
        sql = ("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) "
               "VALUES (1, '2015-01-01 06:00:00', 1, 2, 3, 4) "
               "ON CONFLICT (machine_id, ts) DO NOTHING")
        conn.execute(sql)
        conn.execute(sql)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0], 1)

    def test_same_timestamp_allowed_for_a_different_machine(self):
        """uniqueness is per machine: expansion-ready (tested in memory only)"""
        conn = fresh_db()
        add_machine(conn, 1)
        add_machine(conn, 2)
        add_reading(conn, machine_id=1)
        add_reading(conn, machine_id=2)  # same ts, different machine: allowed
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0], 2)

    def test_bad_timestamps_rejected(self):
        """CHECK: timestamps must be real dates in 'YYYY-MM-DD HH:MM:SS' format"""
        conn = fresh_db()
        add_machine(conn)
        for bad in ["not a date", "2015-13-45 00:00:00", "2015-01-01T06:00:00",
                    "01/01/2015 06:00", "2015-01-01", ""]:
            with self.subTest(ts=bad):
                with self.assertRaises(sqlite3.IntegrityError):
                    add_reading(conn, ts=bad)

    def test_negative_sensor_value_rejected(self):
        """CHECK: sensor values cannot be negative"""
        conn = fresh_db()
        add_machine(conn)
        for column in ["volt", "rotate", "pressure", "vibration"]:
            with self.subTest(column=column):
                with self.assertRaises(sqlite3.IntegrityError):
                    add_reading(conn, **{column: -1.0})

    def test_text_in_numeric_column_rejected(self):
        """CHECK typeof(): text such as 'abc' cannot hide in a numeric column"""
        conn = fresh_db()
        add_machine(conn)
        with self.assertRaises(sqlite3.IntegrityError):
            add_reading(conn, vibration="abc")

    def test_missing_value_rejected(self):
        """NOT NULL: a reading without a vibration value is rejected"""
        conn = fresh_db()
        add_machine(conn)
        with self.assertRaises(sqlite3.IntegrityError):
            add_reading(conn, vibration=None)


class ErrorEventTests(unittest.TestCase):
    def test_valid_error_accepted(self):
        """a valid error event is accepted"""
        conn = fresh_db()
        add_machine(conn)
        add_error(conn)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM error_event").fetchone()[0], 1)

    def test_two_different_errors_same_timestamp_allowed(self):
        """two different error codes at the same moment are both stored"""
        conn = fresh_db()
        add_machine(conn)
        add_error(conn, code="error1")
        add_error(conn, code="error3")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM error_event").fetchone()[0], 2)

    def test_duplicate_error_rejected(self):
        """the same error code twice at the same moment is rejected"""
        conn = fresh_db()
        add_machine(conn)
        add_error(conn)
        with self.assertRaises(sqlite3.IntegrityError):
            add_error(conn)

    def test_error_for_nonexistent_machine_rejected(self):
        """foreign key: error for an unknown machine is rejected"""
        conn = fresh_db()
        add_machine(conn)
        with self.assertRaises(sqlite3.IntegrityError):
            add_error(conn, machine_id=999)

    def test_empty_error_code_rejected(self):
        """CHECK: an error code cannot be blank"""
        conn = fresh_db()
        add_machine(conn)
        with self.assertRaises(sqlite3.IntegrityError):
            add_error(conn, code="   ")


class MachineTests(unittest.TestCase):
    def test_cannot_delete_machine_that_has_readings(self):
        """ON DELETE RESTRICT: history cannot be orphaned by deleting its machine"""
        conn = fresh_db()
        add_machine(conn)
        add_reading(conn)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM machine WHERE machine_id = 1")

    def test_duplicate_machine_id_rejected(self):
        """primary key: two machines cannot share an ID"""
        conn = fresh_db()
        add_machine(conn, 1)
        with self.assertRaises(sqlite3.IntegrityError):
            add_machine(conn, 1)

    def test_negative_age_rejected(self):
        """CHECK: machine age cannot be negative"""
        conn = fresh_db()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO machine VALUES (1, 'model3', -5)")


class ComponentFailureMaintenanceTests(unittest.TestCase):
    def test_components_are_seeded(self):
        """component lookup contains comp1..comp4 after the build"""
        conn = fresh_db()
        codes = [r[0] for r in conn.execute("SELECT component_code FROM component ORDER BY 1")]
        self.assertEqual(codes, ["comp1", "comp2", "comp3", "comp4"])

    def test_valid_failure_accepted(self):
        """a valid failure event is accepted"""
        conn = fresh_db(); add_machine(conn)
        conn.execute("INSERT INTO failure_event (machine_id, ts, component_code) VALUES (1, '2015-02-01 06:00:00', 'comp2')")

    def test_unknown_component_rejected_in_failure(self):
        """foreign key: failure for a component not in the lookup is rejected"""
        conn = fresh_db(); add_machine(conn)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO failure_event (machine_id, ts, component_code) VALUES (1, '2015-02-01 06:00:00', 'comp9')")

    def test_duplicate_failure_rejected(self):
        """unique: the same failure cannot be recorded twice"""
        conn = fresh_db(); add_machine(conn)
        sql = "INSERT INTO failure_event (machine_id, ts, component_code) VALUES (1, '2015-02-01 06:00:00', 'comp2')"
        conn.execute(sql)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(sql)

    def test_failure_for_unknown_machine_rejected(self):
        """foreign key: failure for an unknown machine is rejected"""
        conn = fresh_db()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO failure_event (machine_id, ts, component_code) VALUES (7, '2015-02-01 06:00:00', 'comp1')")

    def test_valid_maintenance_accepted(self):
        """a historical maintenance record (no work order) is accepted"""
        conn = fresh_db(); add_machine(conn)
        conn.execute("INSERT INTO maintenance_event (machine_id, ts, component_code) VALUES (1, '2015-03-01 06:00:00', 'comp1')")

    def test_duplicate_maintenance_rejected(self):
        """unique: the same maintenance record cannot be loaded twice"""
        conn = fresh_db(); add_machine(conn)
        sql = "INSERT INTO maintenance_event (machine_id, ts, component_code) VALUES (1, '2015-03-01 06:00:00', 'comp1')"
        conn.execute(sql)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(sql)

    def test_maintenance_cannot_link_to_other_machines_work_order(self):
        """composite FK: maintenance and its work order must belong to the same machine"""
        conn = fresh_db(); add_machine(conn, 1); add_machine(conn, 2)
        wo = add_work_order(conn, machine_id=2)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO maintenance_event (machine_id, ts, component_code, work_order_id) "
                         "VALUES (1, '2015-03-01 06:00:00', 'comp1', ?)", (wo,))

    def test_maintenance_can_link_to_own_work_order(self):
        """maintenance linked to a work order of the same machine is accepted"""
        conn = fresh_db(); add_machine(conn)
        wo = add_work_order(conn)
        conn.execute("INSERT INTO maintenance_event (machine_id, ts, component_code, work_order_id) "
                     "VALUES (1, '2015-03-01 06:00:00', 'comp1', ?)", (wo,))


class AlertRuleTests(unittest.TestCase):
    def test_valid_rule_accepted(self):
        """a valid alert rule is stored as data"""
        conn = fresh_db()
        self.assertEqual(add_rule(conn), 1)

    def test_bad_metric_rejected(self):
        """CHECK: a rule can only target a known sensor"""
        conn = fresh_db()
        with self.assertRaises(sqlite3.IntegrityError):
            add_rule(conn, metric="temperature")

    def test_bad_operator_rejected(self):
        """CHECK: operator must be one of > >= < <="""
        conn = fresh_db()
        with self.assertRaises(sqlite3.IntegrityError):
            add_rule(conn, operator="LIKE")

    def test_duplicate_rule_code_rejected(self):
        """unique: rule codes are unique"""
        conn = fresh_db(); add_rule(conn)
        with self.assertRaises(sqlite3.IntegrityError):
            add_rule(conn)

    def test_bad_is_active_rejected(self):
        """CHECK: is_active is 0 or 1"""
        conn = fresh_db()
        with self.assertRaises(sqlite3.IntegrityError):
            add_rule(conn, is_active=2)


class AlertTests(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_db()
        add_machine(self.conn)
        add_rule(self.conn)

    def test_new_alert_defaults_to_open(self):
        """a new alert starts as 'open'"""
        aid = add_alert(self.conn)
        self.assertEqual(self.conn.execute("SELECT status FROM alert WHERE alert_id=?", (aid,)).fetchone()[0], "open")

    def test_invalid_status_rejected(self):
        """CHECK: alert status must be one of the four allowed values"""
        with self.assertRaises(sqlite3.IntegrityError):
            add_alert(self.conn, status="bogus")

    def test_second_active_alert_for_same_rule_rejected(self):
        """partial unique index: only one open/acknowledged alert per machine per rule"""
        add_alert(self.conn)
        with self.assertRaises(sqlite3.IntegrityError):
            add_alert(self.conn, triggered_ts="2015-01-05 11:00:00")

    def test_new_alert_allowed_after_previous_one_resolved(self):
        """once the earlier alert is resolved, the rule can alert again"""
        aid = add_alert(self.conn)
        self.conn.execute("UPDATE alert SET status='resolved', closed_ts='2015-01-05 12:00:00' WHERE alert_id=?", (aid,))
        add_alert(self.conn, triggered_ts="2015-01-06 10:00:00")

    def test_resolved_without_closing_time_rejected(self):
        """CHECK: a resolved alert must have closed_ts"""
        aid = add_alert(self.conn)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE alert SET status='resolved' WHERE alert_id=?", (aid,))

    def test_acknowledged_without_time_rejected(self):
        """CHECK: an acknowledged alert must have acknowledged_ts"""
        aid = add_alert(self.conn)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE alert SET status='acknowledged' WHERE alert_id=?", (aid,))

    def test_alert_can_reference_own_reading(self):
        """an alert may point at the reading that triggered it"""
        add_reading(self.conn)
        tid = self.conn.execute("SELECT telemetry_id FROM telemetry").fetchone()[0]
        add_alert(self.conn, telemetry_id=tid)

    def test_alert_cannot_reference_other_machines_reading(self):
        """composite FK: the triggering reading must belong to the alert's machine"""
        add_machine(self.conn, 2)
        add_reading(self.conn, machine_id=2)
        tid = self.conn.execute("SELECT telemetry_id FROM telemetry").fetchone()[0]
        with self.assertRaises(sqlite3.IntegrityError):
            add_alert(self.conn, telemetry_id=tid)  # alert is for machine 1

    def test_alert_for_unknown_rule_rejected(self):
        """foreign key: alert must reference an existing rule"""
        with self.assertRaises(sqlite3.IntegrityError):
            add_alert(self.conn, rule_id=99)


class WorkOrderTests(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_db()
        add_machine(self.conn)
        add_rule(self.conn)
        self.alert_id = add_alert(self.conn)
        self.tech = add_technician(self.conn)

    def test_work_order_from_alert_accepted(self):
        """a work order can be created from an alert"""
        add_work_order(self.conn, request_source="alert", alert_id=self.alert_id)

    def test_work_order_from_operator_report_accepted(self):
        """a work order can be created from an operator report (no alert)"""
        add_work_order(self.conn)

    def test_alert_source_without_alert_id_rejected(self):
        """CHECK: source 'alert' requires an alert_id"""
        with self.assertRaises(sqlite3.IntegrityError):
            add_work_order(self.conn, request_source="alert")

    def test_work_order_cannot_use_other_machines_alert(self):
        """composite FK: work order and its alert must belong to the same machine"""
        add_machine(self.conn, 2)
        with self.assertRaises(sqlite3.IntegrityError):
            add_work_order(self.conn, machine_id=2, request_source="alert", alert_id=self.alert_id)

    def test_invalid_status_rejected(self):
        """CHECK: work-order status must be a known value"""
        with self.assertRaises(sqlite3.IntegrityError):
            add_work_order(self.conn, status="finished")

    def test_planned_without_technician_rejected(self):
        """CHECK: beyond 'requested', a technician must be assigned"""
        with self.assertRaises(sqlite3.IntegrityError):
            add_work_order(self.conn, status="planned", planned_ts="2015-01-06 08:00:00")

    def test_done_without_note_rejected(self):
        """CHECK: completing a job requires a technician note"""
        with self.assertRaises(sqlite3.IntegrityError):
            add_work_order(self.conn, status="done", technician_id=self.tech,
                           completed_ts="2015-01-07 09:00:00")

    def test_done_with_note_accepted(self):
        """a completed job with note, technician and timestamp is accepted"""
        add_work_order(self.conn, status="done", technician_id=self.tech,
                       completed_ts="2015-01-07 09:00:00", technician_note="Replaced bearing.")

    def test_closed_without_closing_time_rejected(self):
        """CHECK: a closed job must have closed_ts"""
        with self.assertRaises(sqlite3.IntegrityError):
            add_work_order(self.conn, status="closed", technician_id=self.tech,
                           completed_ts="2015-01-07 09:00:00", technician_note="Done.")

    def test_planned_before_requested_rejected(self):
        """CHECK: timestamps cannot run backwards"""
        with self.assertRaises(sqlite3.IntegrityError):
            add_work_order(self.conn, status="planned", technician_id=self.tech,
                           planned_ts="2015-01-01 08:00:00")

    def test_cannot_delete_technician_with_work_orders(self):
        """ON DELETE RESTRICT: assigned technicians cannot be deleted"""
        add_work_order(self.conn, status="planned", technician_id=self.tech,
                       planned_ts="2015-01-06 08:00:00")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM technician WHERE technician_id=?", (self.tech,))

    def test_cannot_delete_alert_with_work_order(self):
        """ON DELETE RESTRICT: an alert behind a work order cannot be deleted"""
        add_work_order(self.conn, request_source="alert", alert_id=self.alert_id)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM alert WHERE alert_id=?", (self.alert_id,))


class ForeignKeyGotchaDemo(unittest.TestCase):
    def test_without_pragma_bad_data_gets_in(self):
        """DEMO: with foreign keys switched OFF, SQLite silently accepts a bad machine_id"""
        conn = fresh_db(foreign_keys=False)
        add_reading(conn, machine_id=999)  # no machine 999 exists, yet no error!
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
