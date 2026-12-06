"""
Tests for UI/backend/predictive.py on a tiny synthetic database built from
the team's schema.sql and seed.sql (no download needed).

Run from the repository root:
    python -m unittest discover -s UI/backend/tests -v
"""
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
SCHEMA_DIR = BACKEND.parent.parent / "MachineX-schema"
sys.path.insert(0, str(BACKEND))

import predictive  # noqa: E402
from industrial import rules as extension_rules  # noqa: E402

DAY = date(2015, 3, 31)        # report morning: 2015-03-31 06:00
NEXT = date(2015, 4, 1)


def build_db(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript((SCHEMA_DIR / "schema.sql").read_text(encoding="utf-8"))
    conn.executescript((SCHEMA_DIR / "seed.sql").read_text(encoding="utf-8"))
    conn.executemany("INSERT INTO machine VALUES (?, 'model1', 5, 2, ?)",
                     [(1, "Machining Centre 1"), (2, "Machining Centre 2")])

    # Load history the way ingest.py does: the live alert trigger (Person 5,
    # T-15) is switched off during the bulk load and restored afterwards, so
    # the readings below do not open alerts before the predictive report runs.
    trigger_sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' "
                               "AND name = 'trg_telemetry_check_alert_rules'").fetchone()
    if trigger_sql:
        conn.execute("DROP TRIGGER trg_telemetry_check_alert_rules")

    # Hourly readings 2015-03-20 06:00 .. 2015-04-02 06:00. In the 24 h before
    # the report morning, machine 1 vibrates +37.5 % and machine 2 rotates
    # -15.6 %; everything else is flat.
    spike_from, spike_to = datetime(2015, 3, 30, 6), datetime(2015, 3, 31, 6)
    t, rows = datetime(2015, 3, 20, 6), []
    while t <= datetime(2015, 4, 2, 6):
        in_spike = spike_from < t <= spike_to
        ts = t.strftime("%Y-%m-%d %H:%M:%S")
        rows.append((1, ts, 170.0, 450.0, 100.0, 55.0 if in_spike else 40.0))
        rows.append((2, ts, 170.0, 380.0 if in_spike else 450.0, 100.0, 40.0))
        t += timedelta(hours=1)
    conn.executemany("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) "
                     "VALUES (?, ?, ?, ?, ?, ?)", rows)
    # Machine 1 also logs error5 (the vibration / comp4 error): a maintenance task.
    conn.execute("INSERT INTO error_event (machine_id, ts, error_code) VALUES (1, '2015-03-30 20:00:00', 'error5')")
    if trigger_sql:
        conn.execute(trigger_sql[0])
    conn.commit()
    # Same start-up steps as app.py: the team's seed already has a baseline rule
    # (Person 5, T-13), so the four per-sensor drift rules are added by rule_code.
    predictive.ensure_rules(conn)
    extension_rules.ensure_extension_rules(conn)
    return conn


class PredictiveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = build_db(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def task(self, report, machine_id):
        [t] = [t for t in report["tasks"] if t["machine"]["machine_id"] == machine_id]
        return t

    def test_rules_are_seeded_once(self):
        """T-13: exactly one active baseline rule per sensor, and a second start adds nothing"""
        self.assertEqual(predictive.ensure_rules(self.conn), 0)
        self.assertEqual(extension_rules.ensure_extension_rules(self.conn), 0)
        metrics = [r[0] for r in self.conn.execute(
            "SELECT metric FROM alert_rule WHERE rule_type = 'baseline_deviation' AND is_active = 1")]
        self.assertEqual(sorted(metrics), ["pressure", "rotate", "vibration", "volt"])

    def test_drift_with_error_is_maintenance_drift_alone_is_inspection(self):
        self.assertEqual(predictive.generate(self.conn, DAY)["created"], 2)
        r = predictive.daily_report(self.conn, DAY)
        m1, m2 = self.task(r, 1), self.task(r, 2)
        self.assertEqual((m1["kind"], m1["component"], m1["change_pct"]), ("maintenance", "comp4", 37.5))
        self.assertEqual((m2["kind"], m2["component"]), ("inspection", "comp2"))
        self.assertIn("error5", m1["problem"])
        self.assertIsNotNone(m1["technician"])
        self.assertEqual(r["counts"]["pending"], 2)

    def test_generate_is_idempotent(self):
        predictive.generate(self.conn, DAY)
        again = predictive.generate(self.conn, DAY)
        self.assertEqual((again["created"], again["already_known"]), (0, 2))

    def test_tick_untick_and_no_recreate_after_tick(self):
        predictive.generate(self.conn, DAY)
        aid = self.task(predictive.daily_report(self.conn, DAY), 2)["alert_id"]

        predictive.set_inspected(self.conn, aid, True, DAY)
        self.assertEqual(self.task(predictive.daily_report(self.conn, DAY), 2)["state"], "inspected")
        self.assertEqual(predictive.generate(self.conn, DAY)["created"], 0)

        predictive.set_inspected(self.conn, aid, False, DAY)
        self.assertEqual(self.task(predictive.daily_report(self.conn, DAY), 2)["state"], "pending")
        with self.assertRaises(ValueError):           # it is no longer ticked
            predictive.set_inspected(self.conn, aid, False, DAY)

    def test_next_day_closes_fixed_and_back_to_normal_tasks(self):
        predictive.generate(self.conn, DAY)
        # comp4 on machine 1 is replaced the next morning.
        self.conn.execute("INSERT INTO maintenance_event (machine_id, ts, component_code) "
                          "VALUES (1, '2015-04-01 06:00:00', 'comp4')")
        self.conn.commit()

        result = predictive.generate(self.conn, NEXT)
        self.assertEqual((result["closed_fixed"], result["closed_back_to_normal"]), (1, 1))
        r = predictive.daily_report(self.conn, NEXT)
        self.assertEqual(self.task(r, 1)["state"], "fixed")     # repaired
        self.assertEqual(self.task(r, 2)["state"], "normal")    # rotation recovered
        self.assertEqual(r["counts"]["pending"], 0)
        # Seen from the first morning, both were still pending.
        self.assertEqual(predictive.daily_report(self.conn, DAY)["counts"]["pending"], 2)

    def test_dates_outside_the_data_are_refused(self):
        for bad in ("2014-12-31", "2016-01-02", "31.03.2015"):
            with self.assertRaises(ValueError):
                predictive.parse_day(bad)
        self.assertEqual(predictive.parse_day(""), predictive.DEFAULT_DAY)


if __name__ == "__main__":
    unittest.main()
