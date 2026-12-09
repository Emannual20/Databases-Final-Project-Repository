"""
Coexistence of the two alert systems (docs/ALERT-SYSTEM-COEXISTENCE-REPORT.md):

  * immediate condition monitoring: Person 5's trigger trg_telemetry_check_alert_rules
    (T-15), each inserted reading against the rules for single readings;
  * predictive maintenance: the daily check-in (predictive.py), the 24-hour
    average against the 7-day baseline at 06:00.

Every test builds a small throw-away database from the team's schema.sql and
seed.sql, adds the extension's rules (industrial/rules.py) and applies
migration 007 (industrial/migrate.py). History is loaded the way ingest.py does
(trigger off); the 24 hours before the morning are inserted with the trigger
on, so every immediate alert is opened by the real trigger and every check-in
alert by the real predictive.generate. No algorithm or threshold is changed.

The scenarios use a voltage baseline of 200: the check-in's VOLT_DRIFT boundary
is 200 x 1.08 = 216, the trigger's VOLT_HIGH_ABS limit is 220. The human
four-reading examples become 24 hourly readings here, so that the real
windows are used (recent: ts in (06:00 - 24 h, 06:00]; baseline: the 7 days
before that).

    python -m unittest discover -s UI/backend/tests -p test_alert_coexistence.py -v
"""
import hashlib
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import adminsession  # noqa: E402
import app  # noqa: E402
import auth  # noqa: E402
import predictive  # noqa: E402
from industrial import alert_lifecycle, alerts, common, migrate, rules  # noqa: E402
from industrial.common import NotFound  # noqa: E402
from industrial.work_orders import Rejected  # noqa: E402

SCHEMA_DIR = BACKEND.parents[1] / "MachineX-schema"
TRIGGER = "trg_telemetry_check_alert_rules"
MORNING = datetime(2015, 3, 31, 6)
DAY = predictive.parse_day("2015-03-31")
NORMAL = {"volt": 200.0, "rotate": 450.0, "pressure": 100.0, "vibration": 40.0}
# machine -> (name, model, plant, 24 voltage readings of the last 24 hours)
SCENARIOS = {
    1: ("S1 both normal", "model1", 2, [200.0] * 24),
    2: ("S2 immediate only", "model1", 2, [200.0] * 11 + [235.0] + [200.0] * 12),
    3: ("S3 drift only", "model2", 1, [218.0] * 24),
    4: ("S4 both", "model2", 1, [230.0] * 24),
    5: ("S7 maintained", "model2", 1, [230.0] * 24),
}
SEED_THRESHOLDS = {"VIB_HIGH_ABS": (">", 55.0), "VOLT_HIGH_ABS": (">", 220.0), "PRESSURE_LOW_ABS": ("<", 65.0),
                   "VIB_BASELINE_30": (">", 30.0), "VOLT_DRIFT": (">=", 8.0), "ROTATE_DROP": ("<=", -10.0),
                   "PRESSURE_DRIFT": (">=", 15.0)}


def ts(t: datetime) -> str:
    return t.strftime("%Y-%m-%d %H:%M:%S")


def base_db(path: Path, with_007=True, v6_meta=False, with_008=False) -> None:
    """schema.sql + seed.sql + the extension's rules (+ 007, + 008). Five machines, no telemetry yet."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript((SCHEMA_DIR / "schema.sql").read_text(encoding="utf-8"))
    conn.executescript((SCHEMA_DIR / "seed.sql").read_text(encoding="utf-8"))
    conn.executemany("INSERT INTO machine VALUES (?, ?, 5, ?, ?)",
                     [(m, model, plant, name) for m, (name, model, plant, _) in SCENARIOS.items()])
    rules.align_extension_rules(conn)
    if v6_meta:   # what migrate.py --v6 leaves behind, so migrate_v7 accepts the file
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migration (version INTEGER PRIMARY KEY, name TEXT NOT NULL, "
                     "checksum TEXT NOT NULL, applied_at TEXT NOT NULL)")
        conn.execute("PRAGMA user_version = 6")
    if with_007:
        with conn:
            migrate.install_evaluation_modes(conn)
    if with_008:
        with conn:
            migrate.install_source_aware_index(conn)
    conn.commit()
    conn.close()


def load_scenarios(path: Path) -> None:
    """History 2015-03-22 07:00 .. 2015-03-30 06:00 at the normal values with the trigger OFF (as ingest.py does),
    then the scenario readings of the last 24 hours with the trigger ON."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    trig = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?", (TRIGGER,)).fetchone()[0]
    conn.execute(f"DROP TRIGGER {TRIGGER}")
    t, hist = MORNING - timedelta(days=9) + timedelta(hours=1), []
    while t <= MORNING - timedelta(hours=24):
        hist += [(m, ts(t), *NORMAL.values()) for m in SCENARIOS]
        t += timedelta(hours=1)
    conn.executemany("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (?, ?, ?, ?, ?, ?)", hist)
    conn.execute(trig)
    conn.execute("INSERT INTO maintenance_event (machine_id, ts, component_code) VALUES (5, '2015-03-28 06:00:00', 'comp1')")
    conn.commit()
    for i in range(24):
        t = MORNING - timedelta(hours=23 - i)
        for m, (_, _, _, volts) in SCENARIOS.items():
            conn.execute("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (?, ?, ?, ?, ?, ?)",
                         (m, ts(t), volts[i], NORMAL["rotate"], NORMAL["pressure"], NORMAL["vibration"]))
        conn.commit()
    conn.close()


class Base(unittest.TestCase):
    with_007 = True
    with_008 = False

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = Path(self.tmp.name) / "coexist.db"
        base_db(self.db, self.with_007, with_008=self.with_008)
        load_scenarios(self.db)
        self.conn = self.connect()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def connect(self):
        c = sqlite3.connect(self.db)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def alerts(self, machine=None):
        return [dict(r) for r in self.conn.execute(
            """SELECT a.alert_id, a.machine_id, r.rule_code, a.status, a.telemetry_id, a.triggered_ts, a.closed_ts
               FROM alert a JOIN alert_rule r ON r.alert_rule_id = a.alert_rule_id
               WHERE ? IS NULL OR a.machine_id = ? ORDER BY a.alert_id""", (machine, machine))]

    def codes(self, machine, origin):
        want_trigger = origin == "trigger"
        return sorted(a["rule_code"] for a in self.alerts(machine) if (a["telemetry_id"] is not None) == want_trigger)

    def register(self, **q):
        ro = sqlite3.connect(f"{self.db.as_uri()}?mode=ro", uri=True)
        ro.row_factory = sqlite3.Row
        try:
            return alerts.api_alerts(ro, app.Request((), {k: str(v) for k, v in q.items()}))
        finally:
            ro.close()

    def change(self, alert_id, **body):
        return alert_lifecycle.api_change_status(self.conn, app.Request((alert_id,), body=body))


class ScenarioTest(Base):
    """Scenarios 1-7 of the brief, with the real calculations."""

    def test_s1_both_systems_normal(self):
        self.assertEqual(self.alerts(1), [])
        self.assertNotIn(1, {f["machine_id"] for f in predictive.detect(self.conn, DAY)})

    def test_s2_immediate_only_and_record_tasks_does_not_dismiss_it(self):
        self.assertEqual(self.codes(2, "trigger"), ["VOLT_HIGH_ABS"])     # 235 > 220
        f = [x for x in predictive.detect(self.conn, DAY) if x["machine_id"] == 2]
        self.assertEqual(f, [])                                           # 24 h average 201.46 < 216
        res = predictive.generate(self.conn, DAY)
        self.assertEqual(res["closed_back_to_normal"], 0)
        self.assertEqual([a["status"] for a in self.alerts(2)], ["open"])

    def test_s3_drift_only(self):
        self.assertEqual(self.alerts(3), [])                               # no reading > 220; 218 is no immediate breach
        f = {x["rule"]["rule_code"]: x for x in predictive.detect(self.conn, DAY) if x["machine_id"] == 3}
        self.assertEqual(set(f), {"VOLT_DRIFT"})
        self.assertAlmostEqual(f["VOLT_DRIFT"]["change_pct"], 9.0, places=1)
        predictive.generate(self.conn, DAY)
        self.assertEqual(self.codes(3, "checkin"), ["VOLT_DRIFT"])

    def test_s4_both_findings_coexist_and_stay_distinguishable(self):
        predictive.generate(self.conn, DAY)
        self.assertEqual(self.codes(4, "trigger"), ["VOLT_HIGH_ABS"])
        self.assertEqual(self.codes(4, "checkin"), ["VOLT_DRIFT"])
        d = self.register(machine=4, as_of="2015-03-31")
        systems = {a["rule"]["rule_code"]: a["system"] for a in d["alerts"]}
        self.assertEqual(systems, {"VOLT_HIGH_ABS": "immediate", "VOLT_DRIFT": "predictive"})
        self.assertEqual(d["summary"]["active"], 2)
        self.assertEqual(d["summary"]["active_by_origin"], {"reading": 1, "checkin": 1})

    def test_s5_repeated_abnormal_readings_open_one_alert(self):
        self.assertEqual(len([a for a in self.alerts(4) if a["rule_code"] == "VOLT_HIGH_ABS"]), 1)   # 24 readings at 230
        first = predictive.generate(self.conn, DAY)
        again = predictive.generate(self.conn, DAY)
        self.assertGreater(first["created"], 0)
        self.assertEqual(again["created"], 0)
        self.assertEqual(len(self.alerts()), len({(a["machine_id"], a["rule_code"], a["telemetry_id"] is None)
                                                   for a in self.alerts()}))

    def test_s6_recovery_is_evidence_only_until_an_administrator_resolves(self):
        # normal readings until the next morning, then the check-in of 2015-04-01
        for i in range(1, 25):
            self.conn.execute("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (2, ?, 200, 450, 100, 40)",
                              (ts(MORNING + timedelta(hours=i)),))
        self.conn.commit()
        predictive.generate(self.conn, predictive.parse_day("2015-04-01"))
        imm = [a for a in self.register(machine=2, all=1)["alerts"] if a["system"] == "immediate"][0]
        self.assertEqual(imm["status"], "open")
        self.assertFalse(imm["recovery"]["still_breaching"])
        self.assertEqual(imm["recovery"]["latest"]["value"], 200.0)
        out = self.change(imm["alert_id"], status="resolved", at="2015-04-01 06:00:00")
        self.assertEqual((out["before"], out["after"]), ("open", "resolved"))
        # a new breach afterwards opens a NEW immediate alert (the old one is history)
        self.conn.execute("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (2, '2015-04-01 09:00:00', 240, 450, 100, 40)")
        self.conn.commit()
        self.assertEqual([a["status"] for a in self.alerts(2) if a["rule_code"] == "VOLT_HIGH_ABS"], ["resolved", "open"])

    def test_s7_recent_maintenance_suppresses_the_checkin_not_the_trigger(self):
        self.assertNotIn(5, {f["machine_id"] for f in predictive.detect(self.conn, DAY)})   # comp1 replaced 3 days before
        self.assertEqual(self.codes(5, "trigger"), ["VOLT_HIGH_ABS"])
        predictive.generate(self.conn, DAY)
        self.assertEqual(self.codes(5, "checkin"), [])
        self.assertEqual([a["status"] for a in self.alerts(5)], ["open"])


class RequirementTest(Base):
    """The 15 regression requirements of the brief (numbers in the test names)."""

    def test_01_immediate_rules_only_by_the_trigger(self):
        modes = dict(self.conn.execute("SELECT rule_code, evaluation_mode FROM alert_rule").fetchall())
        self.assertEqual({k for k, v in modes.items() if v == "reading"}, {"VIB_HIGH_ABS", "VOLT_HIGH_ABS", "PRESSURE_LOW_ABS"})
        checkin_codes = {r["rule_code"] for r in predictive.detect(self.conn, DAY) for r in [r["rule"]]}
        self.assertFalse(checkin_codes & {"VIB_HIGH_ABS", "VOLT_HIGH_ABS", "PRESSURE_LOW_ABS"})
        self.assertTrue(all(a["telemetry_id"] is not None for a in self.alerts() if a["rule_code"] == "VOLT_HIGH_ABS"))

    def test_02_drift_rules_only_by_the_checkin(self):
        trigger_codes = {a["rule_code"] for a in self.alerts()}
        self.assertFalse(trigger_codes & {"VOLT_DRIFT", "ROTATE_DROP", "PRESSURE_DRIFT"})   # 218 and 230 are +9 % / +15 %
        found = {(f["machine_id"], f["rule"]["rule_code"]) for f in predictive.detect(self.conn, DAY)}
        self.assertEqual(found, {(3, "VOLT_DRIFT"), (4, "VOLT_DRIFT")})
        sql = self.conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (TRIGGER,)).fetchone()[0]
        self.assertIn("evaluation_mode IN ('reading', 'both')", sql)

    def test_03_historical_calculation_never_closes_an_immediate_alert(self):
        before = {a["alert_id"]: a["status"] for a in self.alerts() if a["telemetry_id"] is not None}
        for day in ("2015-03-31", "2015-03-31"):
            predictive.generate(self.conn, predictive.parse_day(day))
        after = {a["alert_id"]: a["status"] for a in self.alerts() if a["telemetry_id"] is not None}
        self.assertEqual(before, after)
        self.assertTrue(all(s == "open" for s in after.values()))

    def test_04_trigger_alerts_are_never_adopted(self):
        # a shared rule (VIB_BASELINE_30, 'both'): the trigger's alert holds machine 1; the check-in finds the same breach
        with self.conn:
            self.conn.execute("DELETE FROM telemetry WHERE machine_id = 1 AND ts > '2015-03-30 06:00:00'")
        trig = self.conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (TRIGGER,)).fetchone()[0]
        for i in range(24):
            self.conn.execute("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (1, ?, 200, 450, 100, 54)",
                              (ts(MORNING - timedelta(hours=23 - i)),))
        self.conn.commit()
        self.assertIn("VIB_BASELINE_30", self.codes(1, "trigger"))       # 54 is +35 % per reading
        held = [a for a in self.alerts(1) if a["rule_code"] == "VIB_BASELINE_30"][0]
        res = predictive.generate(self.conn, DAY)
        self.assertEqual(res["held_by_immediate_alert"], 1)
        self.assertEqual(res["already_known"], 0)
        again = [a for a in self.alerts(1) if a["rule_code"] == "VIB_BASELINE_30"]
        self.assertEqual(again, [held])                                   # unchanged, no second alert
        tasks = predictive.daily_report(self.conn, DAY)["tasks"]
        self.assertNotIn(held["alert_id"], [t["alert_id"] for t in tasks])
        prev = app.api_report_preview(self.conn, app.Request((), {"date": "2015-03-31"}))
        self.assertIn({"machine_id": 1, "rule": "VIB_BASELINE_30"},
                      [{"machine_id": h["machine_id"], "rule": h["rule"]} for h in prev["held_by_immediate_alert"]])
        self.assertTrue(trig)

    def test_05_repeated_telemetry_no_duplicate_active_alert(self):
        for _ in range(3):
            with self.assertRaises(sqlite3.IntegrityError):              # same machine and time: refused by UNIQUE
                self.conn.execute("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (4, ?, 300, 450, 100, 40)",
                                  (ts(MORNING),))
        self.conn.execute("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (4, '2015-03-31 07:00:00', 300, 450, 100, 40)")
        self.conn.commit()
        self.assertEqual(self.codes(4, "trigger"), ["VOLT_HIGH_ABS"])

    def test_06_both_kinds_coexist_on_one_machine(self):
        predictive.generate(self.conn, DAY)
        active = [a for a in self.alerts(4) if a["status"] == "open"]
        self.assertEqual(sorted((a["rule_code"], a["telemetry_id"] is None) for a in active),
                         [("VOLT_DRIFT", True), ("VOLT_HIGH_ABS", False)])

    def test_07_ownership_survives_persistence_and_restart(self):
        predictive.generate(self.conn, DAY)
        origin = {a["alert_id"]: a["origin"] for a in self.register(all=1)["alerts"]}
        self.conn.close()
        self.conn = self.connect()                                       # a new process would see the same file
        again = {a["alert_id"]: a["origin"] for a in self.register(all=1)["alerts"]}
        self.assertEqual(origin, again)
        self.assertEqual(set(origin.values()), {"reading", "checkin"})

    def test_08_status_changes_follow_the_lifecycle_and_the_constraints(self):
        predictive.generate(self.conn, DAY)
        imm = [a for a in self.alerts(4) if a["telemetry_id"] is not None][0]["alert_id"]
        task = [a for a in self.alerts(4) if a["telemetry_id"] is None][0]["alert_id"]
        with self.assertRaises(Rejected):
            self.change(task, status="resolved", at="2015-03-31 05:00:00")          # a check-in task: not here
        with self.assertRaises(Rejected):
            self.change(imm, status="dismissed", at="2015-03-31 05:00:00")          # no reason
        with self.assertRaises(Rejected):
            self.change(imm, status="acknowledged", at="2015-03-30 06:00:00")       # before it was raised
        with self.assertRaises(Rejected):
            self.change(imm, status="acknowledged", at="2016-02-01 08:00:00")       # outside the data
        with self.assertRaises(Rejected):
            self.change(imm, status="open", at="2015-03-31 05:00:00")
        self.assertEqual(self.change(imm, status="acknowledged", at="2015-03-30 20:00:00")["after"], "acknowledged")
        with self.assertRaises(Rejected):
            self.change(imm, status="resolved", at="2015-03-30 19:00:00")           # before the acknowledgement
        out = self.change(imm, status="dismissed", at="2015-03-31 05:00:00", reason="sensor recalibrated by the line lead")
        self.assertEqual(out["after"], "dismissed")
        with self.assertRaises(Rejected):
            self.change(imm, status="resolved", at="2015-03-31 06:00:00")           # final
        with self.assertRaises(NotFound):
            self.change(99999, status="resolved", at="2015-03-31 06:00:00")
        with self.assertRaises(sqlite3.IntegrityError):                               # the team's CHECK constraints
            with self.conn:
                self.conn.execute("UPDATE alert SET status = 'resolved', closed_ts = NULL WHERE alert_id = ?", (task,))
        row = self.conn.execute("SELECT status, acknowledged_ts, closed_ts FROM alert WHERE alert_id = ?", (imm,)).fetchone()
        self.assertEqual(tuple(row), ("dismissed", "2015-03-30 20:00:00", "2015-03-31 05:00:00"))

    def test_09_history_never_uses_future_readings(self):
        before = predictive.detect(self.conn, DAY)
        for i in range(1, 30):
            self.conn.execute("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (1, ?, 400, 300, 300, 90)",
                              (ts(MORNING + timedelta(hours=i)),))
        self.conn.commit()
        self.assertEqual(predictive.detect(self.conn, DAY), before)
        self.assertEqual(len(self.register(as_of="2015-03-31")["alerts"]), len([a for a in self.alerts() if a["triggered_ts"] <= ts(MORNING)]))

    def test_11_thresholds_unchanged(self):
        got = {r[0]: (r[1], r[2]) for r in self.conn.execute("SELECT rule_code, operator, threshold FROM alert_rule WHERE is_active = 1")}
        self.assertEqual(got, SEED_THRESHOLDS)

    def test_checkin_tick_refuses_an_immediate_alert(self):
        imm = [a for a in self.alerts(2)][0]["alert_id"]
        with self.assertRaises(app.TaskLocked):
            app.api_set_inspected(self.conn, app.Request((imm,), body={"inspected": True, "date": "2015-03-31"}))
        self.assertEqual(self.alerts(2)[0]["status"], "open")

    def test_rules_api_reports_the_real_evaluator(self):
        ro = sqlite3.connect(f"{self.db.as_uri()}?mode=ro", uri=True)
        ro.row_factory = sqlite3.Row
        try:
            r = alerts.api_alert_rules(ro, app.Request(()))
        finally:
            ro.close()
        by = {x["rule_code"]: x["evaluated_by"] for x in r["rules"]}
        self.assertEqual(by["VOLT_HIGH_ABS"], ["trigger"])
        self.assertEqual(by["VOLT_DRIFT"], ["checkin"])
        self.assertEqual(by["VIB_BASELINE_30"], ["trigger", "checkin"])
        self.assertTrue(r["evaluation_modes"] and r["trigger_respects_modes"])


class WithoutMigrationTest(Base):
    """Without 007 nothing changes in rule selection: the trigger still applies every active rule (the documented
    conflict). The ownership rules of the check-in apply anyway, because they only read alert.telemetry_id."""
    with_007 = False

    def test_trigger_still_applies_checkin_rules_and_rules_api_says_so(self):
        self.assertIn("VOLT_DRIFT", self.codes(3, "trigger"))
        ro = sqlite3.connect(f"{self.db.as_uri()}?mode=ro", uri=True)
        ro.row_factory = sqlite3.Row
        try:
            r = alerts.api_alert_rules(ro, app.Request(()))
        finally:
            ro.close()
        self.assertFalse(r["evaluation_modes"])
        self.assertIn("not classified", r["classification"])
        self.assertEqual({x["rule_code"]: x["evaluated_by"] for x in r["rules"]}["VOLT_DRIFT"], ["trigger", "checkin"])

    def test_checkin_still_leaves_trigger_alerts_alone(self):
        before = {a["alert_id"]: a["status"] for a in self.alerts()}
        predictive.generate(self.conn, DAY)
        self.assertEqual({k: s for k, s in ((a["alert_id"], a["status"]) for a in self.alerts()) if k in before}, before)


class MigrationTest(unittest.TestCase):
    """12-13: fresh initialisation and migration of an existing database, and the rollback."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = Path(self.tmp.name) / "m.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_12_fresh_database(self):
        base_db(self.db, with_007=True)
        c = sqlite3.connect(self.db)
        modes = dict(c.execute("SELECT rule_code, evaluation_mode FROM alert_rule"))
        self.assertEqual(modes, {"VIB_HIGH_ABS": "reading", "VOLT_HIGH_ABS": "reading", "PRESSURE_LOW_ABS": "reading",
                                 "VIB_BASELINE_30": "both", "VOLT_DRIFT": "daily_average", "ROTATE_DROP": "daily_average",
                                 "PRESSURE_DRIFT": "daily_average"})
        self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        with self.assertRaises(sqlite3.IntegrityError):
            c.execute("UPDATE alert_rule SET evaluation_mode = 'sometimes' WHERE rule_code = 'VOLT_DRIFT'")
        c.close()

    def test_12b_rules_inserted_without_a_mode_are_classified_at_start_up(self):
        # an empty alert_rule after 007: predictive.ensure_rules (Rayan) inserts its four rules with the default 'both'
        c = sqlite3.connect(self.db)
        c.row_factory = sqlite3.Row
        c.executescript((SCHEMA_DIR / "schema.sql").read_text(encoding="utf-8"))
        with c:
            migrate.install_evaluation_modes(c)
        self.assertEqual(predictive.ensure_rules(c), 4)
        self.assertEqual(sorted(rules.classify_rules(c)), sorted(rules.EXTENSION_CODES))
        self.assertEqual({r[0] for r in c.execute("SELECT DISTINCT evaluation_mode FROM alert_rule")}, {"daily_average"})
        c.close()

    def test_13_existing_database_migrates_and_rolls_back(self):
        base_db(self.db, with_007=False, v6_meta=True)
        load_scenarios(self.db)
        c = sqlite3.connect(self.db)
        trig_before = c.execute("SELECT sql FROM sqlite_master WHERE name = ?", (TRIGGER,)).fetchone()[0]
        alerts_before = c.execute("SELECT * FROM alert ORDER BY alert_id").fetchall()
        c.close()
        rep = migrate.migrate_v7(self.db, log=lambda *_: None)
        self.assertEqual(rep["user_version"], 7)
        self.assertEqual(rep["tables_changed"], [])
        self.assertTrue(rep["alert_rule_original_columns_unchanged"])
        self.assertTrue(rep["trigger"].startswith("replaced"))
        self.assertTrue(migrate.migrate_v7(self.db, log=lambda *_: None)["skipped"])
        back = migrate.migrate_v7(self.db, log=lambda *_: None, rollback=True)
        self.assertEqual(back["user_version"], 6)
        c = sqlite3.connect(self.db)
        self.assertEqual(c.execute("SELECT sql FROM sqlite_master WHERE name = ?", (TRIGGER,)).fetchone()[0], trig_before)
        self.assertFalse(migrate.has_evaluation_mode(c))
        self.assertEqual(c.execute("SELECT * FROM alert ORDER BY alert_id").fetchall(), alerts_before)
        c.close()
        self.assertEqual(migrate.migrate_v7(self.db, log=lambda *_: None)["user_version"], 7)

    def test_13b_refuses_a_modified_trigger(self):
        base_db(self.db, with_007=False, v6_meta=True)
        c = sqlite3.connect(self.db)
        c.execute(f"DROP TRIGGER {TRIGGER}")
        c.execute(f"CREATE TRIGGER {TRIGGER} AFTER INSERT ON telemetry BEGIN SELECT 1; END")
        c.commit()
        c.close()
        with self.assertRaises(RuntimeError):
            migrate.migrate_v7(self.db, log=lambda *_: None)
        c = sqlite3.connect(self.db)
        self.assertFalse(migrate.has_evaluation_mode(c))                 # rolled back, nothing half-done
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 6)
        c.close()


class HttpTest(Base):
    """10, 14, 15 over HTTP: reads never write, the public cannot change an alert, an administrator can."""

    def setUp(self):
        super().setUp()
        self.saved = (app.DB_PATH, common.DB_PATH, auth.AUTH_DB)
        app.DB_PATH = common.DB_PATH = self.db
        auth.AUTH_DB = Path(self.tmp.name) / "auth.db"
        auth.connect().close()

        class Quiet(app.Handler):
            def log_message(self, *a):
                pass

            def log_error(self, *a):
                pass
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        app.DB_PATH, common.DB_PATH, auth.AUTH_DB = self.saved
        super().tearDown()

    def call(self, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        h = headers or ({"Content-Type": "application/json", "Origin": self.base} if body is not None else {})
        req = urllib.request.Request(self.base + path, data=data, method="POST" if body is not None else "GET", headers=h)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def digest(self):
        return hashlib.sha256(self.db.read_bytes()).hexdigest()

    def test_10_reads_never_write(self):
        before = self.digest()
        for path in ("/api/alerts?as_of=2015-03-31", "/api/alerts?all=1&state=all&origin=reading", "/api/alert-rules",
                     "/api/daily-report?date=2015-03-31", "/api/daily-report/preview?date=2015-03-31",
                     "/api/machines/4?as_of=2015-03-31"):
            status, _ = self.call(path)
            self.assertEqual(status, 200, path)
        self.assertEqual(self.digest(), before)

    def test_14_public_cannot_change_an_alert(self):
        imm = self.alerts(2)[0]["alert_id"]
        status, _ = self.call(f"/api/alerts/{imm}/status", {"status": "resolved", "at": "2015-03-31 08:00:00"})
        self.assertEqual(status, 401)
        status, _ = self.call("/api/daily-report/generate", {"date": "2015-03-31"})
        self.assertEqual(status, 401)
        self.assertEqual(self.alerts(2)[0]["status"], "open")
        self.assertEqual(self.codes(3, "checkin"), [])

    def test_15_administrator_can_manage_and_is_audited(self):
        h = adminsession.admin_headers(self.base)
        imm = self.alerts(2)[0]["alert_id"]
        status, body = self.call(f"/api/alerts/{imm}/status", {"status": "acknowledged", "at": "2015-03-30 20:00:00"}, h)
        self.assertEqual((status, body["after"]), (200, "acknowledged"))
        status, body = self.call(f"/api/alerts/{imm}/status", {"status": "dismissed", "at": "2015-03-31 05:00:00"}, h)
        self.assertEqual(status, 400)                                     # no reason
        status, body = self.call(f"/api/alerts/{imm}/status",
                                 {"status": "dismissed", "at": "2015-03-31 05:00:00", "reason": "spike during a supply switch"}, h)
        self.assertEqual((status, body["after"]), (200, "dismissed"))
        status, body = self.call("/api/daily-report/generate", {"date": "2015-03-31"}, h)
        self.assertEqual(status, 200)
        self.assertEqual(body["generated"]["closed_back_to_normal"], 0)
        status, body = self.call(f"/api/tasks/{imm}/inspected", {"inspected": True, "date": "2015-03-31"}, h)
        self.assertEqual(status, 409)
        audit = [e for e in auth.recent_audit(50) if e["action"] == "alert_status_changed"]
        self.assertTrue(any("reason: spike during a supply switch" in (e["detail"] or "") for e in audit))
        self.assertTrue(any(e["result"].startswith("error 400") for e in audit))
        bad = dict(h, **{"X-CSRF-Token": "wrong"})
        status, _ = self.call(f"/api/alerts/{imm}/status", {"status": "resolved", "at": "2015-03-31 06:00:00"}, bad)
        self.assertEqual(status, 403)


if __name__ == "__main__":
    unittest.main()
