"""
Regression tests on the full development database (the real 2015 dataset,
migrated to v5 or later; README "Setup" builds it). Opened READ-ONLY.
Skipped when the database is not there.

    set MACHINEX_DEV_DB=<path to the development database>     (Windows, optional)
    python -m unittest discover -s UI/backend/tests -v

Checks that the window-function drift (sensor_day) reproduces Rayan's
predictive.detect exactly, the README's 2015-03-31 example, and that the
migration left every original table intact.
"""
import os
import sqlite3
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import predictive  # noqa: E402
from industrial import risk  # noqa: E402

DEV_DB = Path(os.environ.get("MACHINEX_DEV_DB", Path(os.environ.get("LOCALAPPDATA", "")) / "MachineX" / "machinex-dev-v6.db"))
PRE_ALIGNMENT_DB = DEV_DB.with_name("machinex-dev-pre-alignment.db")
QUERIES = Path(__file__).resolve().parents[3] / "MachineX-schema" / "queries.sql"
MIGRATIONS = QUERIES.parent / "migrations"


def named_queries() -> dict:
    """{name: sql} from the team's queries.sql (blocks start with '-- name:')."""
    out, name, buf = {}, None, []
    for line in QUERIES.read_text(encoding="utf-8").splitlines():
        if line.startswith("-- name:"):
            if name:
                out[name] = chr(10).join(buf).strip().rstrip(";")
            name, buf = line.split(":", 1)[1].strip(), []
        elif name and not line.startswith("--"):
            buf.append(line)
    if name:
        out[name] = chr(10).join(buf).strip().rstrip(";")
    return out


@unittest.skipUnless(DEV_DB.is_file(), f"development database not found at {DEV_DB}")
class DevDatabaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = sqlite3.connect(f"{DEV_DB.resolve().as_uri()}?mode=ro", uri=True)
        cls.conn.row_factory = sqlite3.Row

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_schema_version_and_integrity(self):
        # The development copy may sit at any migrated version (v5 .. the newest file in migrations/); what must
        # hold is that user_version, the schema_migration ledger, the migration files and the schema agree.
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        files = {int(p.name[:3]): p.stem for p in MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql")}
        self.assertGreaterEqual(version, 5, "the regression tests below need at least migration 005")
        self.assertLessEqual(version, max(files), "user_version is newer than any migration file")
        ledger = [tuple(r) for r in self.conn.execute("SELECT version, name FROM schema_migration ORDER BY version")]
        self.assertEqual(ledger, [(v, files[v]) for v in range(4, version + 1)],
                         "schema_migration must list every migration from 004 up to user_version, by file name")
        objects = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master")}
        alert_rule_cols = {r[1] for r in self.conn.execute("PRAGMA table_info(alert_rule)")}
        expected = {6: "trg_work_order_status_transitions" in objects,
                    7: "evaluation_mode" in alert_rule_cols,
                    8: "ux_alert_one_active_per_rule_source" in objects and "ux_alert_one_active_per_rule" not in objects}
        for v, present in expected.items():
            with self.subTest(migration=v):
                self.assertEqual(present, version >= v, f"schema objects of migration {v:03d} vs user_version {version}")
        self.assertEqual(self.conn.execute("PRAGMA quick_check").fetchone()[0], "ok")
        self.assertEqual(self.conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_source_row_counts(self):
        counts = {t: self.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("machine", "telemetry", "error_event", "failure_event", "maintenance_event")}
        self.assertEqual(counts["machine"], 100)
        self.assertEqual(counts["telemetry"], 876100)
        self.assertGreater(counts["failure_event"], 0)

    def test_window_drift_equals_original_detect(self):
        days = [date(2015, 1, 20) + timedelta(days=17 * i) for i in range(20)] + [date(2015, 3, 31)]
        for d in days:
            with self.subTest(day=d.isoformat()):
                expected = {(f["machine_id"], f["rule"]["metric"]) for f in predictive.detect(self.conn, d)}
                frame = risk.risk_frame(self.conn, d, d)["frame"]
                got = {(mid, m) for (mid, _), r in frame.items() for m in r["breaches"]}
                self.assertEqual(got, expected)

    def test_task_kind_equals_original_rule(self):
        d = date(2015, 3, 31)
        findings = predictive.detect(self.conn, d)
        maint = {f["machine_id"] for f in findings if f["matching_errors"]}
        insp = {f["machine_id"] for f in findings} - maint
        frame = risk.risk_frame(self.conn, d, d)["frame"]
        self.assertEqual({m for (m, _), r in frame.items() if r["task_kind"] == "maintenance"}, maint)
        self.assertEqual({m for (m, _), r in frame.items() if r["task_kind"] == "inspection"}, insp)

    def test_readme_example_2015_03_31(self):
        frame = risk.risk_frame(self.conn, date(2015, 3, 31), date(2015, 3, 31))["frame"]
        maint = sorted(m for (m, _), r in frame.items() if r["task_kind"] == "maintenance")
        # T-13: vibration uses VIB_BASELINE_30, so machine 33 (+25.8 %) is no task
        self.assertEqual(maint, [17, 39, 51, 93])
        r17 = frame[(17, "2015-03-31")]
        self.assertEqual(r17["band"], "high")
        self.assertEqual(sorted(r17["breaches"]), ["rotate", "vibration"])

    def test_scenarios_valid(self):
        from industrial.generator import validate_scenario
        for (sid,) in self.conn.execute("SELECT scenario_id FROM operational_scenario WHERE status = 'ready'").fetchall():
            with self.subTest(scenario=sid):
                self.assertTrue(validate_scenario(self.conn, sid)["ok"])

    # ---- D-01 / D-02 / D-04 / D-16 / D-28 on the real data -----------------
    def test_approved_identities(self):
        self.assertEqual([tuple(r) for r in self.conn.execute("SELECT plant_id, city, state FROM plant ORDER BY 1")],
                         [(1, "Düsseldorf", "NRW"), (2, "Gütersloh", "NRW"), (3, "Bielefeld", "NRW"),
                          (4, "Cologne", "NRW"), (5, "Frankfurt", "Hesse")])
        self.assertEqual(self.conn.execute("SELECT full_name FROM technician WHERE technician_id = 1").fetchone()[0], "Tom Brown")
        self.assertEqual([tuple(r) for r in self.conn.execute("SELECT plant_id, COUNT(*) FROM machine GROUP BY 1 ORDER BY 1")],
                         [(1, 25), (2, 20), (3, 24), (4, 23), (5, 8)])
        self.assertEqual(self.conn.execute("SELECT machine_name FROM machine WHERE machine_id = 17").fetchone()[0], "Machining Centre 3")

    def test_q1_demo_moment_guetersloh(self):
        q = named_queries()
        rows = [dict(r) for r in self.conn.execute(q["q1_morning_risk_list"], {"as_of": "2015-03-31 06:00:00", "plant": "Gütersloh"})]
        self.assertTrue(rows, "Q1 with plant=Gütersloh must return rows")
        top = rows[0]
        self.assertEqual((top["machine_id"], top["machine_name"], top["plant"]), (17, "Machining Centre 3", "Gütersloh"))
        self.assertEqual(top["errors_24h"], 3)
        self.assertAlmostEqual(top["vibration_change_pct"], 31.9, places=1)
        self.assertTrue(all(r["plant"] == "Gütersloh" for r in rows))
        fleet = [r[3] for r in self.conn.execute(q["q1_morning_risk_list"], {"as_of": "2015-03-31 06:00:00", "plant": ""})]
        self.assertEqual(fleet[:5], [17, 51, 93, 39, 33])

    def test_all_ten_original_queries_run(self):
        params = {"as_of": "2015-03-31 06:00:00", "plant": "Gütersloh", "machine_id": 17}
        q = named_queries()
        self.assertEqual(len(q), 10)
        counts = {}
        for name, sql in q.items():
            with self.subTest(query=name):
                counts[name] = len(self.conn.execute(sql, params).fetchall())
        # Empty is legitimate only where the table is empty by design.
        self.assertEqual(counts["q5_open_work_orders_aging"], 0)      # work_order: 0 rows (T-18 not built)
        self.assertEqual(counts["q10_quarantine_report"], 0)          # quarantine: 0 rows (clean source)
        for name in ("q1_morning_risk_list", "q2_machine_history", "q3_component_overdue", "q4_errors_before_failure",
                     "q6_technician_workload", "q7_technicians_for_machine", "q8_supply_impact", "q9_plant_overview"):
            self.assertGreater(counts[name], 0, name)
        q8 = [dict(r) for r in self.conn.execute(q["q8_supply_impact"], params)]
        self.assertEqual(sorted({r["affected_plant"] for r in q8}), ["Bielefeld", "Cologne", "Düsseldorf"])

    def test_tasks_versus_machines_on_demo_morning(self):
        frame = risk.risk_frame(self.conn, date(2015, 3, 31), date(2015, 3, 31))["frame"].values()
        tasks_m = sum(r["task_counts"]["maintenance"] for r in frame)
        tasks_i = sum(r["task_counts"]["inspection"] for r in frame)
        found = predictive.detect(self.conn, date(2015, 3, 31))
        self.assertEqual(tasks_m, sum(1 for f in found if f["matching_errors"]))      # 5, as the check-in
        self.assertEqual(tasks_i, sum(1 for f in found if not f["matching_errors"]))  # 8
        self.assertEqual((tasks_m, tasks_i), (5, 8))

    def test_reliability_boundary_failure_is_reported_not_lost(self):
        # Failure 398 (machine 54, plant 2) is recorded exactly at the as_of reading.
        from industrial import operations
        r = operations.api_reliability(self.conn, {"as_of": "2015-03-31", "period": "7d", "scenario": "1", "plant": "2"})
        self.assertEqual(r["historical"]["failures"], 1)
        self.assertEqual(r["simulation"]["failure_stops"], 0)
        self.assertEqual(r["simulation"]["failures_at_as_of_boundary"], 1)
        nxt = operations.api_reliability(self.conn, {"as_of": "2015-04-07", "period": "7d", "scenario": "1", "plant": "2"})
        self.assertGreaterEqual(nxt["simulation"]["failed_components"], 1)    # counted in the next window

    # Compares the database with the backup taken just before migration 005
    # (story names) was applied to an existing v4 database. Only a machine that
    # upgraded such a database has that backup; a fresh install never was at v4,
    # so this one test is skipped there. It is not removed: it is the evidence
    # that 005 changed nothing but the approved names.
    @unittest.skipUnless(PRE_ALIGNMENT_DB.is_file(),
                         "no machinex-dev-pre-alignment.db next to the development database "
                         "(only exists where a v4 database was upgraded by migration 005)")
    def test_source_history_identical_to_pre_alignment_backup(self):
        from industrial.migrate import fingerprint
        old = sqlite3.connect(f"{PRE_ALIGNMENT_DB.resolve().as_uri()}?mode=ro", uri=True)
        try:
            for t in ("machine", "machine_type", "plant_machine_type", "product_series", "plant_supply", "component",
                      "technician_assignment", "alert_rule", "telemetry", "error_event", "failure_event",
                      "maintenance_event", "alert", "work_order", "quarantine"):
                with self.subTest(table=t):
                    self.assertEqual(fingerprint(self.conn, t), fingerprint(old, t))
            # plant / technician: only the approved names differ
            self.assertEqual(old.execute("SELECT plant_id, role, employees, site_area_m2 FROM plant ORDER BY 1").fetchall(),
                             [tuple(r) for r in self.conn.execute("SELECT plant_id, role, employees, site_area_m2 FROM plant ORDER BY 1")])
            self.assertEqual(old.execute("SELECT technician_id, specialty, is_active FROM technician ORDER BY 1").fetchall(),
                             [tuple(r) for r in self.conn.execute("SELECT technician_id, specialty, is_active FROM technician ORDER BY 1")])
        finally:
            old.close()


if __name__ == "__main__":
    unittest.main()
