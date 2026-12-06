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


def add_machine(conn, machine_id=1, model="model3", plant_id=1):
    """A hydraulic fixture (model3) in Plant 1 Düsseldorf unless told otherwise."""
    conn.execute(
        "INSERT INTO machine (machine_id, model, age_years, plant_id, machine_name) "
        "VALUES (?, ?, 18, ?, ?)",
        (machine_id, model, plant_id, f"Test Machine {machine_id}"),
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
        """schema.sql creates all 17 tables in an empty database"""
        conn = fresh_db()
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        self.assertEqual(tables, {"plant", "machine_type", "plant_machine_type", "product_series",
                                  "plant_supply", "machine", "component", "technician",
                                  "technician_assignment", "alert_rule", "telemetry",
                                  "error_event", "failure_event", "maintenance_event",
                                  "alert", "work_order", "quarantine"})

    def test_schema_version_recorded(self):
        """schema version is stored in the database (user_version = 3)"""
        conn = fresh_db()
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 3)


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
        """uniqueness is per machine: two machines may report at the same hour"""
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

    def test_unknown_error_code_rejected(self):
        """CHECK: only error1..error5 are valid error codes"""
        conn = fresh_db()
        add_machine(conn)
        with self.assertRaises(sqlite3.IntegrityError):
            add_error(conn, code="error9")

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
            conn.execute("INSERT INTO machine (machine_id, model, age_years, plant_id, machine_name) "
                         "VALUES (1, 'model3', -5, 1, 'Hydraulic Fixture 1')")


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


class RiceAndShineCompanyTests(unittest.TestCase):
    """v3: the RICE & SHINE company facts and the rules that tie machines to plants."""

    def setUp(self):
        self.conn = fresh_db()

    def count(self, table):
        return self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_company_facts_are_seeded(self):
        """the five plants, four machine types and five product series exist after the build"""
        self.assertEqual(self.count("plant"), 5)
        self.assertEqual(self.count("machine_type"), 4)
        self.assertEqual(self.count("product_series"), 5)
        self.assertEqual(self.count("plant_supply"), 5)
        cities = [r[0] for r in self.conn.execute("SELECT city FROM plant ORDER BY plant_id")]
        self.assertEqual(cities, ["Düsseldorf", "Gütersloh", "Bielefeld", "Cologne", "Frankfurt"])

    def test_only_lauingen_is_outside_nrw(self):
        """four plants in NRW, one in Hesse, as in the case brief"""
        rows = self.conn.execute("SELECT city FROM plant WHERE state <> 'NRW'").fetchall()
        self.assertEqual(rows, [("Frankfurt",)])

    def test_warendorf_supplies_three_plants(self):
        """plant_supply: a stop in Gütersloh affects Düsseldorf, Bielefeld and Cologne"""
        rows = self.conn.execute(
            "SELECT p.city FROM plant_supply s JOIN plant p ON p.plant_id = s.receiver_plant_id "
            "WHERE s.supplier_plant_id = 2 ORDER BY p.plant_id").fetchall()
        self.assertEqual([r[0] for r in rows], ["Düsseldorf", "Bielefeld", "Cologne"])

    def test_machine_must_stand_in_a_plant_that_hosts_its_type(self):
        """composite FK: a CNC machining centre (model1) cannot be registered in Frankfurt"""
        with self.assertRaises(sqlite3.IntegrityError) as ctx:
            add_machine(self.conn, 1, model="model1", plant_id=5)
        self.assertIn("FOREIGN KEY", str(ctx.exception))

    def test_machine_in_hosting_plant_accepted(self):
        """a CNC machining centre (model1) in Gütersloh is accepted"""
        add_machine(self.conn, 1, model="model1", plant_id=2)
        self.assertEqual(self.count("machine"), 1)

    def test_unknown_machine_type_rejected(self):
        """FK: a model code that is not a known machine type is rejected"""
        with self.assertRaises(sqlite3.IntegrityError):
            add_machine(self.conn, 1, model="model9", plant_id=1)

    def test_unknown_plant_rejected(self):
        """FK: a machine in plant 6 (which does not exist) is rejected"""
        with self.assertRaises(sqlite3.IntegrityError):
            add_machine(self.conn, 1, plant_id=6)

    def test_machine_names_unique_per_plant(self):
        """UNIQUE (plant_id, machine_name): no two 'Machining Centre 3' in Gütersloh"""
        sql = ("INSERT INTO machine (machine_id, model, age_years, plant_id, machine_name) "
               "VALUES (?, 'model1', 5, 2, 'Machining Centre 3')")
        self.conn.execute(sql, (1,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(sql, (2,))

    def test_plant_cannot_supply_itself(self):
        """CHECK: a supply link from a plant to itself is rejected"""
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO plant_supply VALUES (1, 1, 'nothing')")

    def test_product_line_must_be_rice_or_grain(self):
        """CHECK: product_line accepts only RICE, GRAIN or NULL (spare parts)"""
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO product_series (series_code, category, product_line, "
                              "assembly_plant_id) VALUES ('RS-X', 'Test', 'CORN', 1)")

    def test_cannot_delete_plant_with_machines(self):
        """ON DELETE RESTRICT: a plant with machines cannot be deleted"""
        add_machine(self.conn, 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM plant WHERE plant_id = 1")

    def test_technician_has_at_most_one_home_plant(self):
        """partial unique index: a technician cannot have two home plants"""
        tech = add_technician(self.conn, "Tom")
        self.conn.execute("INSERT INTO technician_assignment VALUES (?, 2, 1)", (tech,))
        self.conn.execute("INSERT INTO technician_assignment VALUES (?, 3, 0)", (tech,))  # covers Bielefeld too
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO technician_assignment VALUES (?, 1, 1)", (tech,))

    def test_assignment_needs_existing_plant(self):
        """FK: a technician cannot be assigned to a plant that does not exist"""
        tech = add_technician(self.conn)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO technician_assignment VALUES (?, 9, 0)", (tech,))


class QuarantineTests(unittest.TestCase):
    def test_same_bad_line_quarantined_once(self):
        """UNIQUE (source_file, line_no) + ON CONFLICT DO NOTHING: re-loading keeps one copy"""
        conn = fresh_db()
        sql = ("INSERT INTO quarantine (source_file, line_no, raw_line, reason) "
               "VALUES ('PdM_telemetry.csv', 7, 'x,y', 'bad number') "
               "ON CONFLICT (source_file, line_no) DO NOTHING")
        conn.execute(sql)
        conn.execute(sql)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0], 1)

    def test_quarantine_needs_a_reason(self):
        """CHECK: a quarantined row must say why it was rejected"""
        conn = fresh_db()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO quarantine (source_file, line_no, raw_line, reason) "
                         "VALUES ('PdM_errors.csv', 3, 'x', '  ')")


class ForeignKeyGotchaDemo(unittest.TestCase):
    def test_without_pragma_bad_data_gets_in(self):
        """DEMO: with foreign keys switched OFF, SQLite silently accepts a bad machine_id"""
        conn = fresh_db(foreign_keys=False)
        add_reading(conn, machine_id=999)  # no machine 999 exists, yet no error!
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0], 1)


class TelemetryAlertTriggerTests(unittest.TestCase):
    """T-15: AFTER INSERT ON telemetry trigger opens one alert on breach and avoids duplicates."""

    def setUp(self):
        self.conn = fresh_db()
        add_machine(self.conn, machine_id=1)
        self.rule_id = add_rule(
            self.conn,
            code="VIB_HIGH",
            rule_type="absolute_threshold",
            metric="vibration",
            operator=">",
            threshold=50.0,
            severity="critical",
            is_active=1,
        )

    def test_non_breaching_reading_creates_no_alert(self):
        """a telemetry reading within threshold opens no alert"""
        add_reading(self.conn, machine_id=1, ts="2015-01-01 06:00:00", vibration=42.0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM alert").fetchone()[0], 0)

    def test_breaching_reading_creates_exactly_one_open_alert(self):
        """one breaching reading creates exactly one open alert referencing that reading"""
        add_reading(self.conn, machine_id=1, ts="2015-01-01 06:00:00", vibration=58.5)
        rows = self.conn.execute(
            "SELECT machine_id, alert_rule_id, telemetry_id, triggered_ts, observed_value, status "
            "FROM alert"
        ).fetchall()
        self.assertEqual(len(rows), 1)
        tid = self.conn.execute("SELECT telemetry_id FROM telemetry").fetchone()[0]
        self.assertEqual(rows[0], (1, self.rule_id, tid, "2015-01-01 06:00:00", 58.5, "open"))

    def test_second_breaching_reading_does_not_create_duplicate_active_alert(self):
        """partial unique index + INSERT OR IGNORE prevents a second active alert for same rule"""
        add_reading(self.conn, machine_id=1, ts="2015-01-01 06:00:00", vibration=58.5)
        add_reading(self.conn, machine_id=1, ts="2015-01-01 07:00:00", vibration=64.0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM alert").fetchone()[0], 1)

    def test_inactive_rule_does_not_fire_trigger(self):
        """an alert_rule with is_active = 0 is ignored by the trigger"""
        self.conn.execute("UPDATE alert_rule SET is_active = 0 WHERE alert_rule_id = ?", (self.rule_id,))
        add_reading(self.conn, machine_id=1, ts="2015-01-01 06:00:00", vibration=99.0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM alert").fetchone()[0], 0)

    def test_new_alert_created_after_previous_alert_resolved(self):
        """resolving the first open alert allows a subsequent breaching reading to open a new alert"""
        add_reading(self.conn, machine_id=1, ts="2015-01-01 06:00:00", vibration=58.5)
        aid = self.conn.execute("SELECT alert_id FROM alert").fetchone()[0]
        self.conn.execute(
            "UPDATE alert SET status = 'resolved', closed_ts = '2015-01-01 06:30:00' WHERE alert_id = ?",
            (aid,),
        )
        add_reading(self.conn, machine_id=1, ts="2015-01-01 07:00:00", vibration=62.0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM alert").fetchone()[0], 2)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM alert WHERE status = 'open'").fetchone()[0], 1
        )

    def test_baseline_deviation_rule_triggers_when_spike_exceeds_percent(self):
        """baseline_deviation rule compares NEW reading against preceding 7-day average"""
        self.conn.execute("UPDATE alert_rule SET is_active = 0")
        b_rule = add_rule(
            self.conn,
            code="VIB_BASE_30",
            rule_type="baseline_deviation",
            metric="vibration",
            operator=">",
            threshold=30.0,
            severity="critical",
            is_active=1,
        )
        add_reading(self.conn, machine_id=1, ts="2015-01-01 06:00:00", vibration=40.0)
        add_reading(self.conn, machine_id=1, ts="2015-01-02 06:00:00", vibration=40.0)
        # +20% (48.0) -> below +30% threshold, no alert
        add_reading(self.conn, machine_id=1, ts="2015-01-03 06:00:00", vibration=48.0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM alert").fetchone()[0], 0)
        # +40% (56.0) -> exceeds +30% threshold, opens 1 alert
        add_reading(self.conn, machine_id=1, ts="2015-01-03 07:00:00", vibration=56.0)
        row = self.conn.execute("SELECT alert_rule_id, status FROM alert").fetchone()
        self.assertEqual(row, (b_rule, "open"))


class WorkOrderStatusTransitionTriggerTests(unittest.TestCase):
    """T-14: BEFORE UPDATE OF status ON work_order enforces legal status transitions."""

    def setUp(self):
        self.conn = fresh_db()
        add_machine(self.conn, machine_id=1)
        self.tech = add_technician(self.conn, name="Tom Brown")
        self.wo_id = add_work_order(
            self.conn,
            machine_id=1,
            request_source="operator_report",
            title="Inspect spindle vibration",
            requested_ts="2015-01-05 11:00:00",
        )

    def test_full_legal_lifecycle_including_waiting_parts_loop(self):
        """legal path requested -> planned -> in_progress <-> waiting_parts -> done -> closed succeeds"""
        # requested -> planned
        self.conn.execute(
            "UPDATE work_order SET status = 'planned', technician_id = ?, planned_ts = '2015-01-05 12:00:00' "
            "WHERE work_order_id = ?",
            (self.tech, self.wo_id),
        )
        # planned -> in_progress
        self.conn.execute(
            "UPDATE work_order SET status = 'in_progress', started_ts = '2015-01-05 13:00:00' "
            "WHERE work_order_id = ?",
            (self.wo_id,),
        )
        # in_progress -> waiting_parts
        self.conn.execute(
            "UPDATE work_order SET status = 'waiting_parts' WHERE work_order_id = ?",
            (self.wo_id,),
        )
        # waiting_parts -> in_progress
        self.conn.execute(
            "UPDATE work_order SET status = 'in_progress' WHERE work_order_id = ?",
            (self.wo_id,),
        )
        # in_progress -> done
        self.conn.execute(
            "UPDATE work_order SET status = 'done', completed_ts = '2015-01-05 15:00:00', "
            "technician_note = 'Replaced worn bearing.' WHERE work_order_id = ?",
            (self.wo_id,),
        )
        # done -> closed
        self.conn.execute(
            "UPDATE work_order SET status = 'closed', closed_ts = '2015-01-05 16:00:00' "
            "WHERE work_order_id = ?",
            (self.wo_id,),
        )
        status = self.conn.execute(
            "SELECT status FROM work_order WHERE work_order_id = ?", (self.wo_id,)
        ).fetchone()[0]
        self.assertEqual(status, "closed")

    def test_requested_to_closed_rejected_with_exact_error(self):
        """illegal jump requested -> closed is rejected with exact RAISE(ABORT) message"""
        with self.assertRaises(sqlite3.IntegrityError) as ctx:
            self.conn.execute(
                "UPDATE work_order SET status = 'closed', technician_id = ?, "
                "completed_ts = '2015-01-05 15:00:00', closed_ts = '2015-01-05 16:00:00', "
                "technician_note = 'Skipped steps.' WHERE work_order_id = ?",
                (self.tech, self.wo_id),
            )
        self.assertIn("illegal status change: requested -> closed", str(ctx.exception))

    def test_requested_to_in_progress_rejected(self):
        """illegal jump requested -> in_progress (skipping planned) is rejected"""
        with self.assertRaises(sqlite3.IntegrityError) as ctx:
            self.conn.execute(
                "UPDATE work_order SET status = 'in_progress', technician_id = ?, "
                "started_ts = '2015-01-05 13:00:00' WHERE work_order_id = ?",
                (self.tech, self.wo_id),
            )
        self.assertIn("illegal status change: requested -> in_progress", str(ctx.exception))

    def test_closed_back_to_in_progress_rejected(self):
        """illegal backward transition closed -> in_progress is rejected"""
        self.conn.execute(
            "UPDATE work_order SET status = 'planned', technician_id = ?, planned_ts = '2015-01-05 12:00:00' "
            "WHERE work_order_id = ?",
            (self.tech, self.wo_id),
        )
        self.conn.execute(
            "UPDATE work_order SET status = 'in_progress', started_ts = '2015-01-05 13:00:00' "
            "WHERE work_order_id = ?",
            (self.wo_id,),
        )
        self.conn.execute(
            "UPDATE work_order SET status = 'done', completed_ts = '2015-01-05 15:00:00', "
            "technician_note = 'Done.' WHERE work_order_id = ?",
            (self.wo_id,),
        )
        self.conn.execute(
            "UPDATE work_order SET status = 'closed', closed_ts = '2015-01-05 16:00:00' "
            "WHERE work_order_id = ?",
            (self.wo_id,),
        )
        with self.assertRaises(sqlite3.IntegrityError) as ctx:
            self.conn.execute(
                "UPDATE work_order SET status = 'in_progress' WHERE work_order_id = ?",
                (self.wo_id,),
            )
        self.assertIn("illegal status change: closed -> in_progress", str(ctx.exception))

    def test_waiting_parts_to_done_rejected(self):
        """illegal jump waiting_parts -> done (must return to in_progress first) is rejected"""
        self.conn.execute(
            "UPDATE work_order SET status = 'planned', technician_id = ?, planned_ts = '2015-01-05 12:00:00' "
            "WHERE work_order_id = ?",
            (self.tech, self.wo_id),
        )
        self.conn.execute(
            "UPDATE work_order SET status = 'in_progress', started_ts = '2015-01-05 13:00:00' "
            "WHERE work_order_id = ?",
            (self.wo_id,),
        )
        self.conn.execute(
            "UPDATE work_order SET status = 'waiting_parts' WHERE work_order_id = ?",
            (self.wo_id,),
        )
        with self.assertRaises(sqlite3.IntegrityError) as ctx:
            self.conn.execute(
                "UPDATE work_order SET status = 'done', completed_ts = '2015-01-05 15:00:00', "
                "technician_note = 'Done.' WHERE work_order_id = ?",
                (self.wo_id,),
            )
        self.assertIn("illegal status change: waiting_parts -> done", str(ctx.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
