"""
Source-aware duplicate prevention (migration 008, local proposal;
docs/SOURCE-AWARE-ALERT-INTEGRATION-REPORT.md).

One active alert per machine, per rule, per SOURCE:
  * source "telemetry trigger"  = alert.telemetry_id IS NOT NULL (Person 5's T-15 trigger);
  * source "historical analysis" = alert.telemetry_id IS NULL (the daily check-in, predictive.py).

The shared rule is VIB_BASELINE_30 (evaluation_mode 'both'). Machine 1 of the
coexistence fixtures gets 24 hourly vibration readings of 54 before the morning
of 2015-03-31 on a 7-day baseline of 40: every reading is +35 % (the trigger's
per-reading rule) and so is the 24-hour average (the check-in's rule). The real
trigger and the real predictive.generate write every alert. No threshold or
calculation is changed.

    python -m unittest discover -s UI/backend/tests -p test_alert_source_uniqueness.py -v
"""
import sqlite3
import sys
import tempfile
import threading
import unittest
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import app  # noqa: E402
import predictive  # noqa: E402
import test_alert_coexistence as tac  # noqa: E402  (module import: its classes are not collected twice)
from industrial import migrate, work_orders  # noqa: E402
from industrial.work_orders import Rejected  # noqa: E402

RULE = "VIB_BASELINE_30"
INSERT = "INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (?, ?, 200, 450, 100, ?)"


def shared_readings(conn, vibration=54.0, trigger_on=True):
    """Replace machine 1's last 24 hourly readings with `vibration` (optionally with the trigger off, as ingest.py)."""
    trig = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?", (tac.TRIGGER,)).fetchone()[0]
    with conn:
        conn.execute("DELETE FROM telemetry WHERE machine_id = 1 AND ts > ?", (tac.ts(tac.MORNING - timedelta(hours=24)),))
        if not trigger_on:
            conn.execute(f"DROP TRIGGER {tac.TRIGGER}")
        for i in range(24):
            conn.execute(INSERT, (1, tac.ts(tac.MORNING - timedelta(hours=23 - i)), vibration))
        if not trigger_on:
            conn.execute(trig)


class SourceBase(tac.Base):
    with_008 = True

    def active(self, machine=1, rule=RULE):
        return [a for a in self.alerts(machine) if a["rule_code"] == rule and a["status"] in ("open", "acknowledged")]

    def by_source(self, machine=1, rule=RULE):
        out = {"trigger": [], "checkin": []}
        for a in self.active(machine, rule):
            out["checkin" if a["telemetry_id"] is None else "trigger"].append(a)
        return out

    def insert_alert(self, conn, source, status="open"):
        """A direct INSERT, as a faulty writer would do it: only the database stops a duplicate."""
        tid = conn.execute("SELECT MAX(telemetry_id) FROM telemetry WHERE machine_id = 1").fetchone()[0]
        rid = conn.execute("SELECT alert_rule_id FROM alert_rule WHERE rule_code = ?", (RULE,)).fetchone()[0]
        conn.execute("""INSERT INTO alert (machine_id, alert_rule_id, telemetry_id, triggered_ts, observed_value, message,
                                           status, acknowledged_ts)
                        VALUES (1, ?, ?, '2015-03-31 06:00:00', 35.0, 'direct insert', ?, ?)""",
                     (rid, tid if source == "trigger" else None, status,
                      "2015-03-31 06:00:00" if status == "acknowledged" else None))


class SourceAwareTest(SourceBase):
    """Tests 1-12, 15, 16 and 18 of the brief."""

    def test_01_trigger_creates_the_first_alert(self):
        shared_readings(self.conn)
        s = self.by_source()
        self.assertEqual((len(s["trigger"]), len(s["checkin"])), (1, 0))

    def test_02_checkin_creates_its_own_alert_for_the_same_machine_and_rule(self):
        shared_readings(self.conn)
        res = predictive.generate(self.conn, tac.DAY)
        self.assertEqual(res["held_by_immediate_alert"], 0)
        s = self.by_source()
        self.assertEqual((len(s["trigger"]), len(s["checkin"])), (1, 1))
        self.assertNotEqual(s["trigger"][0]["alert_id"], s["checkin"][0]["alert_id"])
        tasks = predictive.daily_report(self.conn, tac.DAY)["tasks"]
        ids = [t["alert_id"] for t in tasks]
        self.assertIn(s["checkin"][0]["alert_id"], ids)               # the check-in's own alert is its task
        self.assertNotIn(s["trigger"][0]["alert_id"], ids)            # the trigger's alert is not

    def test_03_reverse_order_checkin_first_then_trigger(self):
        shared_readings(self.conn, trigger_on=False)                  # history loaded without the trigger
        self.assertEqual(self.active(), [])
        predictive.generate(self.conn, tac.DAY)
        self.assertEqual(len(self.by_source()["checkin"]), 1)
        with self.conn:                                               # a new live reading: 60 vs a 7-day mean of 42
            self.conn.execute(INSERT, (1, "2015-03-31 07:00:00", 60.0))
        s = self.by_source()
        self.assertEqual((len(s["trigger"]), len(s["checkin"])), (1, 1))

    def test_04_repeated_breaching_readings_keep_one_trigger_alert(self):
        shared_readings(self.conn)                                    # 24 breaching readings
        with self.conn:
            for h in (7, 8, 9):
                self.conn.execute(INSERT, (1, f"2015-03-31 0{h}:00:00", 60.0))
        self.assertEqual(len(self.by_source()["trigger"]), 1)
        self.assertEqual(len(self.active(rule="VIB_HIGH_ABS")), 1)

    def test_05_repeated_record_tasks_keep_one_checkin_alert(self):
        shared_readings(self.conn)
        first = predictive.generate(self.conn, tac.DAY)
        again = [predictive.generate(self.conn, tac.DAY) for _ in range(3)]
        self.assertGreaterEqual(first["created"], 1)
        self.assertTrue(all(g["created"] == 0 for g in again))
        self.assertEqual(len(self.by_source()["checkin"]), 1)

    def test_06_closing_the_checkin_alert_leaves_the_trigger_alert(self):
        shared_readings(self.conn)
        predictive.generate(self.conn, tac.DAY)
        before = self.by_source()
        with self.conn:                                               # the next 24 hours are normal again
            for i in range(1, 25):
                self.conn.execute(INSERT, (1, tac.ts(tac.MORNING + timedelta(hours=i)), 40.0))
        res = predictive.generate(self.conn, predictive.parse_day("2015-04-01"))
        self.assertGreaterEqual(res["closed_back_to_normal"], 1)
        rows = {a["alert_id"]: a for a in self.alerts(1)}
        self.assertEqual(rows[before["checkin"][0]["alert_id"]]["status"], "dismissed")
        self.assertEqual(rows[before["trigger"][0]["alert_id"]], before["trigger"][0])   # unchanged

    def test_07_resolving_the_trigger_alert_leaves_the_checkin_alert(self):
        shared_readings(self.conn)
        predictive.generate(self.conn, tac.DAY)
        s = self.by_source()
        imm, task = s["trigger"][0]["alert_id"], s["checkin"][0]
        self.assertEqual(self.change(imm, status="acknowledged", at="2015-03-30 20:00:00")["after"], "acknowledged")
        self.assertEqual(self.change(imm, status="resolved", at="2015-03-31 06:00:00")["after"], "resolved")
        self.assertEqual([a for a in self.alerts(1) if a["alert_id"] == task["alert_id"]][0], task)
        with self.assertRaises(Rejected):                             # the status route never manages a check-in alert
            self.change(task["alert_id"], status="resolved", at="2015-03-31 06:00:00")
        predictive.set_inspected(self.conn, task["alert_id"], True, tac.DAY)   # the technician ticks the check-in task
        self.assertEqual([a for a in self.alerts(1) if a["alert_id"] == imm][0]["status"], "resolved")

    def test_08_acknowledged_alerts_still_count_as_active(self):
        shared_readings(self.conn)
        predictive.generate(self.conn, tac.DAY)
        imm = self.by_source()["trigger"][0]["alert_id"]
        self.change(imm, status="acknowledged", at="2015-03-30 20:00:00")
        for source in ("trigger", "checkin"):
            with self.assertRaises(sqlite3.IntegrityError, msg=source):
                with self.conn:
                    self.insert_alert(self.conn, source)
            with self.assertRaises(sqlite3.IntegrityError, msg=source):
                with self.conn:
                    self.insert_alert(self.conn, source, status="acknowledged")
        with self.conn:
            self.conn.execute(INSERT, (1, "2015-03-31 07:00:00", 60.0))     # INSERT OR IGNORE: no second trigger alert
        self.assertEqual(len(self.by_source()["trigger"]), 1)

    def test_09_a_new_alert_after_the_previous_one_is_closed(self):
        shared_readings(self.conn)
        first = self.by_source()["trigger"][0]["alert_id"]
        self.change(first, status="resolved", at="2015-03-31 06:00:00")
        with self.conn:
            self.conn.execute(INSERT, (1, "2015-03-31 07:00:00", 60.0))
        trig = [a for a in self.alerts(1) if a["rule_code"] == RULE and a["telemetry_id"] is not None]
        self.assertEqual([a["status"] for a in trig], ["resolved", "open"])

    def test_10_uniqueness_is_enforced_by_sqlite_across_connections(self):
        shared_readings(self.conn)                                    # the trigger holds its slot
        a = sqlite3.connect(self.db, timeout=0.2, isolation_level=None)
        b = sqlite3.connect(self.db, timeout=0.2, isolation_level=None)
        try:
            a.execute("BEGIN IMMEDIATE")
            self.insert_alert(a, "checkin")                           # the other source: allowed
            with self.assertRaises(sqlite3.OperationalError):         # b waits for a's write lock
                self.insert_alert(b, "checkin")
            a.execute("COMMIT")
            with self.assertRaises(sqlite3.IntegrityError):           # then the unique index refuses it
                self.insert_alert(b, "checkin")
        finally:
            a.close()
            b.close()
        self.assertEqual({k: len(v) for k, v in self.by_source().items()}, {"trigger": 1, "checkin": 1})

    def test_10b_two_record_tasks_at_once_cannot_duplicate(self):
        shared_readings(self.conn)
        errors, results = [], []
        start = threading.Barrier(2)

        def run():
            c = sqlite3.connect(self.db, timeout=10)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys = ON")
            try:
                start.wait()
                results.append(predictive.generate(c, tac.DAY))
            except (sqlite3.IntegrityError, sqlite3.OperationalError) as e:
                errors.append(e)
            finally:
                c.close()
        threads = [threading.Thread(target=run) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(len(results) + len(errors), 2)
        self.assertGreaterEqual(len(results), 1)
        per_pair = self.conn.execute("""SELECT machine_id, alert_rule_id, telemetry_id IS NULL, COUNT(*) FROM alert
                                        WHERE status IN ('open', 'acknowledged')
                                        GROUP BY 1, 2, 3 HAVING COUNT(*) > 1""").fetchall()
        self.assertEqual(per_pair, [])
        self.assertEqual(len(self.by_source()["checkin"]), 1)

    def test_11_ownership_and_uniqueness_survive_a_restart(self):
        shared_readings(self.conn)
        predictive.generate(self.conn, tac.DAY)
        before = self.by_source()
        self.conn.close()
        self.conn = self.connect()
        self.assertEqual(self.by_source(), before)
        self.assertTrue(predictive.alerts_unique_per_source(self.conn))
        with self.assertRaises(sqlite3.IntegrityError):
            with self.conn:
                self.insert_alert(self.conn, "checkin")
        origin = {a["alert_id"]: a["origin"] for a in self.register(all=1, machine=1)["alerts"]}
        self.assertEqual(origin[before["trigger"][0]["alert_id"]], "reading")
        self.assertEqual(origin[before["checkin"][0]["alert_id"]], "checkin")

    def test_11b_an_alert_cannot_change_its_source(self):
        shared_readings(self.conn)
        predictive.generate(self.conn, tac.DAY)
        s = self.by_source()
        for a, value in ((s["trigger"][0], None), (s["checkin"][0], s["trigger"][0]["telemetry_id"])):
            with self.assertRaises(sqlite3.IntegrityError):
                with self.conn:
                    self.conn.execute("UPDATE alert SET telemetry_id = ? WHERE alert_id = ?", (value, a["alert_id"]))
        self.assertEqual(self.by_source(), s)

    def test_12_thresholds_and_the_trigger_are_unchanged(self):
        got = {r["rule_code"]: (r["operator"], r["threshold"]) for r in
               self.conn.execute("SELECT rule_code, operator, threshold FROM alert_rule")}
        self.assertEqual(got, tac.SEED_THRESHOLDS)
        trig = self.conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (tac.TRIGGER,)).fetchone()[0]
        self.assertEqual(migrate._norm(trig), migrate._norm(migrate.v7_parts()[1]))   # 008 does not touch it

    def test_15_drift_rules_are_still_not_evaluated_per_reading(self):
        self.assertEqual(self.codes(3, "trigger"), [])                # 218 V: drift only
        self.assertEqual(self.codes(4, "trigger"), ["VOLT_HIGH_ABS"])  # 230 V: no VOLT_DRIFT from single readings

    def test_16_two_alert_records_count_as_one_affected_machine(self):
        shared_readings(self.conn)
        predictive.generate(self.conn, tac.DAY)
        d = self.register(as_of="2015-03-31", rule=RULE, state="active")
        self.assertEqual((d["summary"]["active"], d["summary"]["active_machines"]), (2, 1))
        self.assertEqual(d["summary"]["active_same_rule_both_sources"],
                         [{"machine_id": 1, "rule_code": RULE, "alert_ids": sorted(a["alert_id"] for a in d["alerts"])}])
        comp = {a["alert_id"]: a["companion"]["alert_id"] for a in d["alerts"]}
        x, y = sorted(comp)
        self.assertEqual(comp, {x: y, y: x})
        self.assertEqual(sorted(a["origin"] for a in self.register(as_of="2015-03-31", rule=RULE, origin="checkin")["alerts"]),
                         ["checkin"])

    def test_18_shared_rule_preview_and_work_order_form(self):
        shared_readings(self.conn)
        prev = app.api_report_preview(self.conn, app.Request((), {"date": "2015-03-31"}))
        self.assertTrue(prev["alerts_unique_per_source"])
        self.assertEqual(prev["held_by_immediate_alert"], [])
        self.assertIn({"machine_id": 1, "rule": RULE, "immediate_alert_same_rule": True},
                      [{k: t.get(k) for k in ("machine_id", "rule", "immediate_alert_same_rule")} for t in prev["new_tasks"]])
        predictive.generate(self.conn, tac.DAY)
        form = work_orders.api_form(self.conn, app.Request((), {"machine_id": "1"}))
        self.assertEqual(sorted(a["origin"] for a in form["alerts"] if a["rule_code"] == RULE), ["checkin", "reading"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM work_order").fetchone()[0], 0)   # nothing automatic


class SourceMigrationTest(unittest.TestCase):
    """Test 13 and 17: migration of an existing v7 database, re-run, failure, rollback and reconciliation."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = Path(self.tmp.name) / "m.db"
        tac.base_db(self.db, with_007=False, v6_meta=True)
        tac.load_scenarios(self.db)
        migrate.migrate_v7(self.db, log=lambda *_: None)
        self.quiet = lambda *_: None

    def tearDown(self):
        self.tmp.cleanup()

    def connect(self):
        c = sqlite3.connect(self.db)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def sql(self, c, name):
        r = c.execute("SELECT sql FROM sqlite_master WHERE name = ?", (name,)).fetchone()
        return r[0] if r else None

    def legacy_pairs(self, c):
        """Trigger alerts for 24-hour rules opened BEFORE 007 (this fixture ran schema.sql's trigger while loading,
        as any database built before 007 with the trigger on): VOLT_DRIFT on machines 2-5. The check-in
        also finds VOLT_DRIFT on 3 and 4 (2: normal average; 5: maintained, skipped)."""
        return sorted((r[0], r[1]) for r in c.execute("""
            SELECT a.machine_id, r.rule_code FROM alert a JOIN alert_rule r USING (alert_rule_id)
            WHERE a.telemetry_id IS NOT NULL AND r.evaluation_mode = 'daily_average'"""))

    def test_13_17_existing_database_migrates_without_changing_a_row(self):
        c = self.connect()
        self.assertEqual(self.legacy_pairs(c), [(m, "VOLT_DRIFT") for m in (2, 3, 4, 5)])
        shared_readings(c)
        held = predictive.generate(c, tac.DAY)
        self.assertEqual(held["held_by_immediate_alert"], 3)          # v7: shared rule (machine 1) + the 2 legacy alerts
        rows_before = c.execute("SELECT * FROM alert ORDER BY alert_id").fetchall()
        c.close()
        rep = migrate.migrate_v8(self.db, log=self.quiet)
        self.assertEqual((rep["user_version"], rep["tables_changed"], rep["integrity_check"]), (8, [], "ok"))
        self.assertTrue(migrate.migrate_v8(self.db, log=self.quiet)["skipped"])         # repeated run
        c = self.connect()
        self.assertEqual(c.execute("SELECT * FROM alert ORDER BY alert_id").fetchall(), rows_before)
        self.assertIsNone(self.sql(c, migrate.TEAM_ALERT_INDEX))
        self.assertIn("telemetry_id IS NULL", self.sql(c, migrate.SOURCE_ALERT_INDEX))
        self.assertEqual(c.execute("SELECT name FROM schema_migration WHERE version = 8").fetchone()[0],
                         "008_alert_source_aware_uniqueness")
        now = predictive.generate(c, tac.DAY)                         # v8: the held findings are recorded
        self.assertEqual((now["created"], now["held_by_immediate_alert"]), (3, 0))
        self.assertEqual(c.execute("SELECT * FROM alert WHERE telemetry_id IS NOT NULL ORDER BY alert_id").fetchall(),
                         [r for r in rows_before if r["telemetry_id"] is not None])   # trigger alerts untouched
        c.close()

    def test_17b_rollback_refused_while_both_sources_are_active_then_allowed(self):
        c = self.connect()
        shared_readings(c)
        c.close()
        migrate.migrate_v8(self.db, log=self.quiet)
        c = self.connect()
        predictive.generate(c, tac.DAY)
        snapshot = c.execute("SELECT * FROM alert ORDER BY alert_id").fetchall()
        c.close()
        with self.assertRaises(RuntimeError) as e:
            migrate.migrate_v8(self.db, log=self.quiet, rollback=True)
        for m, code in [(1, RULE), (3, "VOLT_DRIFT"), (4, "VOLT_DRIFT")]:
            self.assertIn(f"machine {m} {code}", str(e.exception))
        self.assertIn("Nothing is deleted automatically", str(e.exception))
        c = self.connect()
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 8)
        self.assertEqual(c.execute("SELECT * FROM alert ORDER BY alert_id").fetchall(), snapshot)   # no row touched
        from industrial import alert_lifecycle                        # reconcile through the owner's own route
        for m, code, ids in migrate.source_conflicts(c):
            imm = [i for i in map(int, ids.split(", "))
                   if c.execute("SELECT telemetry_id FROM alert WHERE alert_id = ?", (i,)).fetchone()[0] is not None][0]
            alert_lifecycle.api_change_status(c, app.Request((imm,), body={"status": "resolved", "at": "2015-03-31 06:00:00"}))
        self.assertEqual(migrate.source_conflicts(c), [])
        c.close()
        back = migrate.migrate_v8(self.db, log=self.quiet, rollback=True)
        self.assertEqual((back["user_version"], back["tables_changed"]), (7, []))
        c = self.connect()
        self.assertEqual(self.sql(c, migrate.TEAM_ALERT_INDEX), migrate.team_alert_index())   # byte for byte
        self.assertIsNone(self.sql(c, migrate.SOURCE_ALERT_INDEX))
        self.assertIsNone(self.sql(c, migrate.SOURCE_GUARD_TRIGGER))
        c.close()
        self.assertEqual(migrate.migrate_v8(self.db, log=self.quiet)["user_version"], 8)        # and forward again

    def test_17c_a_failure_during_the_migration_leaves_v7_intact(self):
        with self.assertRaises(RuntimeError):
            migrate.migrate_v8(self.db, log=self.quiet, _fail_after_install=True)
        c = self.connect()
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 7)
        self.assertEqual(self.sql(c, migrate.TEAM_ALERT_INDEX), migrate.team_alert_index())
        self.assertIsNone(self.sql(c, migrate.SOURCE_ALERT_INDEX))
        self.assertIsNone(self.sql(c, migrate.SOURCE_GUARD_TRIGGER))
        self.assertIsNone(c.execute("SELECT 1 FROM schema_migration WHERE version = 8").fetchone())
        c.close()
        self.assertEqual(migrate.migrate_v8(self.db, log=self.quiet)["user_version"], 8)        # recovery: just run it again

    def test_17d_refuses_a_modified_team_index(self):
        c = self.connect()
        c.execute(f"DROP INDEX {migrate.TEAM_ALERT_INDEX}")
        c.execute(f"CREATE UNIQUE INDEX {migrate.TEAM_ALERT_INDEX} ON alert (machine_id, alert_rule_id)")
        c.commit()
        c.close()
        with self.assertRaises(RuntimeError):
            migrate.migrate_v8(self.db, log=self.quiet)
        c = self.connect()
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 7)
        self.assertIsNone(self.sql(c, migrate.SOURCE_ALERT_INDEX))
        c.close()

    def test_17e_fresh_database(self):
        db = Path(self.tmp.name) / "fresh.db"
        tac.base_db(db, with_007=True, with_008=True)
        c = sqlite3.connect(db)
        self.assertTrue(predictive.alerts_unique_per_source(c))
        self.assertIsNone(c.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (migrate.TEAM_ALERT_INDEX,)).fetchone())
        self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        c.close()


class SourceHttpTest(tac.HttpTest):
    """Test 14 (and the inherited HTTP tests 10, 14, 15) on a v8 database."""
    with_008 = True

    def test_14b_public_cannot_change_either_alert_of_a_pair(self):
        shared_readings(self.conn)
        predictive.generate(self.conn, tac.DAY)
        pair = [a for a in self.alerts(1) if a["rule_code"] == RULE]
        self.assertEqual(len(pair), 2)
        for a in pair:
            status, _ = self.call(f"/api/alerts/{a['alert_id']}/status", {"status": "resolved", "at": "2015-03-31 06:00:00"})
            self.assertEqual(status, 401)
            status, _ = self.call(f"/api/tasks/{a['alert_id']}/inspected", {"inspected": True, "date": "2015-03-31"})
            self.assertEqual(status, 401)
        self.assertEqual([a for a in self.alerts(1) if a["rule_code"] == RULE], pair)


if __name__ == "__main__":
    unittest.main()
