"""
Recorded alerts in the extended application (industrial/alerts.py) and the
behaviour of Person 5's live alert trigger (T-15) that the interface shows.

Every test builds a small throw-away database from the team's schema.sql and
seed.sql, loads history the way ingest.py does (alert trigger off during the
load, restored afterwards) and then INSERTs readings, so every alert here is
opened by the real trigger, never by test code. Expectations follow
schema.sql and seed.sql as they are on main; nothing in them is changed.

    python -m unittest discover -s UI/backend/tests -p test_alerts.py -v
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

import app  # noqa: E402
import auth  # noqa: E402
import predictive  # noqa: E402
from industrial import alerts, common, rules  # noqa: E402
from industrial.common import BadRequest, NotFound  # noqa: E402

SCHEMA_DIR = BACKEND.parents[1] / "MachineX-schema"
TRIGGER = "trg_telemetry_check_alert_rules"
HISTORY_END = datetime(2015, 3, 31, 6)
FLAT = {"volt": 170.0, "rotate": 450.0, "pressure": 100.0, "vibration": 40.0}


def build_db(path: Path, extension_rules: bool = False) -> None:
    """Machines 1, 2 (plant 2 Guetersloh) and 3 (plant 1 Duesseldorf); flat hourly history
    2015-03-20 06:00 .. 2015-03-31 06:00 loaded with the trigger off, as ingest.py does.
    Machine 3 (model2) vibrates at 60 in the last 24 h, so the daily check-in finds a drift there."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript((SCHEMA_DIR / "schema.sql").read_text(encoding="utf-8"))
    conn.executescript((SCHEMA_DIR / "seed.sql").read_text(encoding="utf-8"))
    conn.executemany("INSERT INTO machine VALUES (?, ?, 5, ?, ?)",       # model1 is hosted only in plant 2
                     [(1, "model1", 2, "Machining Centre 1"), (2, "model1", 2, "Machining Centre 2"),
                      (3, "model2", 1, "Press 3")])
    trigger_sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?",
                               (TRIGGER,)).fetchone()[0]
    conn.execute(f"DROP TRIGGER {TRIGGER}")
    t, out = datetime(2015, 3, 20, 6), []
    while t <= HISTORY_END:
        ts = t.strftime("%Y-%m-%d %H:%M:%S")
        for mid in (1, 2, 3):
            vib = 60.0 if (mid == 3 and t > HISTORY_END - timedelta(hours=24)) else FLAT["vibration"]
            out.append((mid, ts, FLAT["volt"], FLAT["rotate"], FLAT["pressure"], vib))
        t += timedelta(hours=1)
    conn.executemany("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (?, ?, ?, ?, ?, ?)", out)
    conn.execute(trigger_sql)
    conn.commit()
    if extension_rules:
        conn.row_factory = sqlite3.Row
        rules.align_extension_rules(conn)
    conn.close()


class Base(unittest.TestCase):
    extension_rules = False

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = Path(self.tmp.name) / "alerts.db"
        build_db(self.db, self.extension_rules)
        self.conn = sqlite3.connect(self.db)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def read(self, machine_id, ts, **values):
        """INSERT one live reading (a plain INSERT, exactly what fires the T-15 trigger)."""
        v = {**FLAT, **values}
        with self.conn:
            self.conn.execute("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (?, ?, ?, ?, ?, ?)",
                              (machine_id, ts, v["volt"], v["rotate"], v["pressure"], v["vibration"]))

    def codes(self, machine_id=None):
        return sorted(r[0] for r in self.conn.execute(
            """SELECT r.rule_code FROM alert a JOIN alert_rule r ON r.alert_rule_id = a.alert_rule_id
               WHERE ? IS NULL OR a.machine_id = ?""", (machine_id, machine_id)))

    def register(self, **query):
        ro = sqlite3.connect(f"{self.db.as_uri()}?mode=ro", uri=True)
        ro.row_factory = sqlite3.Row
        try:
            return alerts.api_alerts(ro, app.Request((), {k: str(v) for k, v in query.items()}))
        finally:
            ro.close()


class TriggerBehaviourTest(Base):
    """What the T-15 trigger does, as the interface has to present it (team rules only)."""

    def test_history_load_opened_no_alert(self):
        self.assertEqual(self.codes(), [])

    def test_normal_reading_opens_nothing(self):
        self.read(1, "2015-03-31 07:00:00")
        self.assertEqual(self.codes(), [])

    def test_voltage_absolute_boundary(self):
        self.read(1, "2015-03-31 07:00:00", volt=220.0)           # operator '>': equal is not a breach
        self.assertEqual(self.codes(), [])
        self.read(1, "2015-03-31 08:00:00", volt=220.01)
        self.assertEqual(self.codes(), ["VOLT_HIGH_ABS"])

    def test_pressure_absolute_boundary(self):
        self.read(1, "2015-03-31 07:00:00", pressure=65.0)        # operator '<'
        self.assertEqual(self.codes(), [])
        self.read(1, "2015-03-31 08:00:00", pressure=64.99)
        self.assertEqual(self.codes(), ["PRESSURE_LOW_ABS"])

    def test_vibration_absolute_and_baseline_boundaries(self):
        # baseline 40: 52.0 is exactly +30 %, not above it (operator '>')
        self.read(1, "2015-03-31 07:00:00", vibration=52.0)
        self.assertEqual(self.codes(), [])
        # the 52.0 reading is now part of the next reading's 7-day baseline (mean 40.0714...):
        # 52.08 is +29.97 % (no alert); then 52.2 against the new mean 40.1433 is +30.03 % (alert)
        self.read(1, "2015-03-31 08:00:00", vibration=52.08)
        self.assertEqual(self.codes(), [])
        self.read(1, "2015-03-31 09:00:00", vibration=52.2)
        self.assertEqual(self.codes(), ["VIB_BASELINE_30"])
        self.read(2, "2015-03-31 07:00:00", vibration=55.0)       # '>' 55: not absolute, but +37.5 %
        self.assertEqual(self.codes(2), ["VIB_BASELINE_30"])
        self.read(2, "2015-03-31 08:00:00", vibration=55.01)
        self.assertEqual(self.codes(2), ["VIB_BASELINE_30", "VIB_HIGH_ABS"])

    def test_baseline_alert_stores_percent_not_reading(self):
        self.read(1, "2015-03-31 07:00:00", vibration=60.0)
        obs, msg = self.conn.execute("""SELECT a.observed_value, a.message FROM alert a JOIN alert_rule r
                                        ON r.alert_rule_id = a.alert_rule_id WHERE r.rule_code = 'VIB_BASELINE_30'""").fetchone()
        self.assertAlmostEqual(obs, 50.0)                          # (60 - 40) / 40, not 60
        self.assertIn("vibration 50.00 > 30.00", msg)

    def test_rotation_has_no_team_rule(self):
        # seed.sql has no rotation rule; only the extension's ROTATE_DROP (see the next class) covers it
        self.read(1, "2015-03-31 07:00:00", rotate=100.0)
        self.assertEqual(self.codes(), [])

    def test_multiple_sensors_in_one_reading_open_one_alert_per_rule(self):
        self.read(1, "2015-03-31 07:00:00", volt=230.0, pressure=50.0, vibration=70.0)
        self.assertEqual(self.codes(), ["PRESSURE_LOW_ABS", "VIB_BASELINE_30", "VIB_HIGH_ABS", "VOLT_HIGH_ABS"])
        self.assertEqual({r[0] for r in self.conn.execute("SELECT telemetry_id FROM alert")},
                         {self.conn.execute("SELECT MAX(telemetry_id) FROM telemetry").fetchone()[0]})

    def test_consecutive_breaches_do_not_duplicate_and_reopen_after_resolve(self):
        self.read(1, "2015-03-31 07:00:00", volt=230.0)
        self.read(1, "2015-03-31 08:00:00", volt=240.0)
        self.assertEqual(self.codes(), ["VOLT_HIGH_ABS"])
        first = self.conn.execute("SELECT alert_id, observed_value FROM alert").fetchone()
        self.assertEqual(first[1], 230.0)                          # the first breach is kept
        with self.conn:
            self.conn.execute("UPDATE alert SET status = 'resolved', closed_ts = '2015-03-31 09:00:00' WHERE alert_id = ?",
                              (first[0],))
        self.read(1, "2015-03-31 10:00:00", volt=231.0)
        self.assertEqual(self.codes(), ["VOLT_HIGH_ABS", "VOLT_HIGH_ABS"])

    def test_acknowledged_alert_also_blocks_a_duplicate(self):
        self.read(1, "2015-03-31 07:00:00", volt=230.0)
        with self.conn:
            self.conn.execute("UPDATE alert SET status = 'acknowledged', acknowledged_ts = '2015-03-31 07:30:00'")
        self.read(1, "2015-03-31 08:00:00", volt=230.0)
        self.assertEqual(self.codes(), ["VOLT_HIGH_ABS"])

    def test_missing_baseline_only_absolute_rules_apply(self):
        with self.conn:
            self.conn.execute("INSERT INTO machine VALUES (4, 'model2', 5, 1, 'Press 4')")
        self.read(4, "2015-03-31 07:00:00", vibration=70.0)       # no earlier reading: AVG is NULL
        self.assertEqual(self.codes(4), ["VIB_HIGH_ABS"])
        self.read(4, "2015-03-31 08:00:00", vibration=95.0)       # baseline = ONE reading (70): +35.7 %
        self.assertEqual(self.codes(4), ["VIB_BASELINE_30", "VIB_HIGH_ABS"])

    def test_unknown_machine_is_refused_and_opens_nothing(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.read(999, "2015-03-31 07:00:00", volt=300.0)
        self.assertEqual(self.codes(), [])

    def test_recent_maintenance_does_not_suppress_the_trigger(self):
        with self.conn:
            self.conn.execute("INSERT INTO maintenance_event (machine_id, ts, component_code) VALUES (1, '2015-03-30 06:00:00', 'comp4')")
        self.read(1, "2015-03-31 07:00:00", vibration=70.0)
        self.assertEqual(self.codes(), ["VIB_BASELINE_30", "VIB_HIGH_ABS"])


class ExtensionRulesInTriggerTest(Base):
    """The extended application's migration adds VOLT_DRIFT, ROTATE_DROP and PRESSURE_DRIFT to
    alert_rule (industrial/rules.py). The trigger reads every active row, so it applies them to
    single readings too: documented here because it is a group decision (see the report)."""
    extension_rules = True

    def test_extension_rules_present_and_vibration_kept_for_the_team(self):
        active = {r[0] for r in self.conn.execute("SELECT rule_code FROM alert_rule WHERE is_active = 1")}
        self.assertTrue({"VOLT_DRIFT", "ROTATE_DROP", "PRESSURE_DRIFT", "VIB_BASELINE_30"} <= active)
        self.assertNotIn("VIBRATION_DRIFT", active)

    def test_single_reading_rotation_drop_opens_extension_alert(self):
        self.read(1, "2015-03-31 07:00:00", rotate=400.0)          # -11.1 % vs 450
        self.assertEqual(self.codes(), ["ROTATE_DROP"])

    def test_single_reading_voltage_drift_opens_extension_alert(self):
        # 183.6 is +8 % in decimal, but 183.6 - 170 = 13.5999... in binary floating point,
        # so the trigger's '>=' 8.0 does not fire at the nominal boundary (documented in the report).
        self.read(1, "2015-03-31 07:00:00", volt=183.6)
        self.assertEqual(self.codes(), [])
        self.read(2, "2015-03-31 07:00:00", volt=184.0)            # +8.24 %
        self.assertEqual(self.codes(), ["VOLT_DRIFT"])


class RegisterApiTest(Base):
    def setUp(self):
        super().setUp()
        # a check-in alert (telemetry_id NULL) recorded by the daily check-in for machine 3
        result = predictive.generate(self.conn, predictive.parse_day("2015-03-31"))
        self.assertEqual(result["created"], 1)
        # reading-level alerts from the trigger: one inside the data period, one after it
        self.read(1, "2015-03-31 07:00:00", volt=230.0)
        self.read(2, "2016-01-01 07:00:00", pressure=50.0)

    def test_origin_comes_from_telemetry_id(self):
        d = self.register(all=1, state="all")
        by = {a["rule"]["rule_code"]: a for a in d["alerts"]}
        self.assertEqual(by["VIB_BASELINE_30"]["origin"], "checkin")
        self.assertEqual(by["VOLT_HIGH_ABS"]["origin"], "reading")
        self.assertEqual(by["PRESSURE_LOW_ABS"]["origin"], "reading")
        self.assertEqual(d["summary"]["recorded_by_origin"], {"checkin": 1, "reading": 2})
        self.assertTrue(by["PRESSURE_LOW_ABS"]["after_history"])    # 2016-01-01 07:00: after the 2015 data
        self.assertFalse(by["VOLT_HIGH_ABS"]["after_history"])

    def test_reading_value_and_margin_for_absolute_rule(self):
        a = next(x for x in self.register(all=1)["alerts"] if x["rule"]["rule_code"] == "VOLT_HIGH_ABS")
        self.assertEqual(a["observed_kind"], "reading")
        self.assertEqual(a["observed_value"], 230.0)
        self.assertAlmostEqual(a["margin"], 10.0)
        self.assertEqual(a["reading"]["ts"], "2015-03-31 07:00:00")
        self.assertEqual(a["reading"]["value"], 230.0)
        self.assertIsNone(a["baseline"])

    def test_baseline_evidence_recomputed_with_trigger_formula(self):
        self.read(1, "2015-03-31 09:00:00", vibration=60.0)
        a = next(x for x in self.register(machine=1, state="all", all=1)["alerts"] if x["rule"]["rule_code"] == "VIB_BASELINE_30")
        b = a["baseline"]
        self.assertEqual(a["observed_kind"], "deviation_pct")
        self.assertAlmostEqual(b["mean"], 40.0 * (b["readings"] - 0) / b["readings"], places=6)
        self.assertAlmostEqual(100.0 * (a["reading"]["value"] - b["mean"]) / b["mean"], a["observed_value"], places=6)
        self.assertAlmostEqual(b["boundary"], b["mean"] * 1.30)
        self.assertEqual(b["from"], "2015-03-24 09:00:00")

    def test_as_of_hides_later_alerts_and_counts_them(self):
        d = self.register(as_of="2015-03-31", state="all")
        self.assertEqual(sorted(a["rule"]["rule_code"] for a in d["alerts"]), ["VIB_BASELINE_30"])
        self.assertEqual(d["raised_after_as_of"], 2)
        d = self.register(as_of="2016-01-01", state="all")
        self.assertEqual(len(d["alerts"]), 2)                       # 2016-01-01 07:00 is after 06:00
        self.assertEqual(len(self.register(all=1, state="all")["alerts"]), 3)

    def test_machine_filter_returns_only_that_machine(self):
        for mid in (1, 2, 3):
            d = self.register(machine=mid, all=1, state="all")
            self.assertTrue(d["alerts"])
            self.assertEqual({a["machine"]["machine_id"] for a in d["alerts"]}, {mid})

    def test_plant_filter_and_summary_do_not_double_count(self):
        d = self.register(plant=2, all=1, state="all")
        self.assertEqual({a["plant"]["plant_id"] for a in d["alerts"]}, {2})
        self.assertEqual(d["summary"]["recorded"], 2)
        self.assertEqual(d["summary"]["active"], 2)
        self.assertEqual(d["summary"]["active_machines"], 2)

    def test_closed_alert_is_active_on_an_earlier_date_only(self):
        with self.conn:
            self.conn.execute("UPDATE alert SET status = 'resolved', closed_ts = '2015-04-02 06:00:00' WHERE telemetry_id IS NULL")
        early = self.register(as_of="2015-04-01", state="active", origin="checkin")
        self.assertEqual(len(early["alerts"]), 1)
        self.assertTrue(early["alerts"][0]["active"])
        late = self.register(as_of="2015-04-03", state="active", origin="checkin")
        self.assertEqual(late["alerts"], [])
        self.assertEqual(len(self.register(as_of="2015-04-03", state="closed", origin="checkin")["alerts"]), 1)

    def test_bad_input(self):
        with self.assertRaises(NotFound):
            self.register(machine=999)
        with self.assertRaises(NotFound):
            self.register(plant=99)
        with self.assertRaises(BadRequest):
            self.register(state="maybe")
        with self.assertRaises(BadRequest):
            self.register(origin="manual")
        with self.assertRaises(BadRequest):
            self.register(as_of="2015-02-30")
        with self.assertRaises(BadRequest):
            self.register(as_of="2014-12-31")
        with self.assertRaises(BadRequest):
            self.register(machine="1; DROP TABLE alert")

    def test_rules_list_every_rule_and_evaluator(self):
        ro = sqlite3.connect(f"{self.db.as_uri()}?mode=ro", uri=True)
        ro.row_factory = sqlite3.Row
        try:
            r = alerts.api_alert_rules(ro, app.Request(()))
        finally:
            ro.close()
        by = {x["rule_code"]: x for x in r["rules"]}
        self.assertEqual(set(by), {"VIB_HIGH_ABS", "VOLT_HIGH_ABS", "PRESSURE_LOW_ABS", "VIB_BASELINE_30"})
        self.assertEqual(by["VOLT_HIGH_ABS"]["evaluated_by"], ["trigger"])
        self.assertEqual(by["VIB_BASELINE_30"]["evaluated_by"], ["trigger", "checkin"])
        self.assertTrue(all(x["owner"] == "team" for x in r["rules"]))
        self.assertTrue(r["trigger_installed"])

    def test_daily_report_lists_only_checkin_tasks_and_keeps_their_evidence(self):
        # Changed with the coexistence proposal (docs/ALERT-SYSTEM-COEXISTENCE-REPORT.md): the check-in's task list
        # holds only its own alerts (telemetry_id NULL). Before, the trigger's VOLT_HIGH_ABS alert appeared there as
        # a check-in task (labelled "reading"); it is now shown only in Recorded alerts as an immediate alert.
        report = app.annotate_evidence(self.conn, predictive.daily_report(self.conn, predictive.parse_day("2015-04-01")))
        by = {t["rule_code"]: t for t in report["tasks"]}
        self.assertNotIn("VOLT_HIGH_ABS", by)
        self.assertEqual(set(by), {"VIB_BASELINE_30"})
        self.assertEqual(by["VIB_BASELINE_30"]["origin"], "checkin")
        self.assertEqual(by["VIB_BASELINE_30"]["evidence"]["rule_code"], "VIB_BASELINE_30")


class PublicAccessTest(Base):
    """Over HTTP, as a public visitor: the alert routes read, nothing writes."""

    def setUp(self):
        super().setUp()
        self.read(1, "2015-03-31 07:00:00", volt=230.0)
        self.saved = (app.DB_PATH, common.DB_PATH, auth.AUTH_DB)
        app.DB_PATH = common.DB_PATH = self.db
        auth.AUTH_DB = Path(self.tmp.name) / "auth.db"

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

    def call(self, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method="POST" if body is not None else "GET",
                                     headers={"Content-Type": "application/json", "Origin": self.base} if body is not None else {})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def digest(self):
        return hashlib.sha256(self.db.read_bytes()).hexdigest()

    def test_reading_the_register_never_writes(self):
        before = self.digest()
        for path in ("/api/alerts?as_of=2015-04-01", "/api/alerts?all=1&state=all", "/api/alerts?machine=1&as_of=2015-04-01",
                     "/api/alert-rules", "/api/daily-report?date=2015-04-01", "/api/machines/1?as_of=2015-04-01"):
            status, _ = self.call(path)
            self.assertEqual(status, 200, path)
        self.assertEqual(self.digest(), before)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM alert").fetchone()[0], 1)

    def test_errors_are_json_and_reveal_nothing(self):
        status, body = self.call("/api/alerts?machine=999")
        self.assertEqual(status, 404)
        status, body = self.call("/api/alerts?state=x")
        self.assertEqual(status, 400)
        self.assertNotIn(str(self.db), json.dumps(body))

    def test_public_cannot_write_alerts_or_telemetry(self):
        for path in ("/api/alerts", "/api/alert-rules", "/api/telemetry", "/api/tasks/1/inspected",
                     "/api/daily-report/generate", "/api/work-orders"):
            status, _ = self.call(path, {"inspected": True, "date": "2015-04-01"})
            self.assertIn(status, (401, 404), path)
        self.assertEqual(self.conn.execute("SELECT status FROM alert").fetchone()[0], "open")

    def test_no_route_inserts_telemetry(self):
        # Changed with the coexistence proposal: one write route on alerts now exists, the administrator's
        # status change of an immediate alert (industrial/alert_lifecycle.py). It updates status and its
        # timestamps only; no route writes telemetry, alert rules, or creates alerts.
        writes_on_alerts = []
        for method, pattern, handler, write, *_ in app.ROUTES:
            if write:
                self.assertNotIn("telemetry", pattern.pattern)
                self.assertNotIn("alert-rules", pattern.pattern)
                if "alerts" in pattern.pattern:
                    writes_on_alerts.append(pattern.pattern)
            elif "alert" in pattern.pattern:
                self.assertEqual(method, "GET")
        self.assertEqual(writes_on_alerts, [r"^/api/alerts/(\d+)/status$"])


if __name__ == "__main__":
    unittest.main()
