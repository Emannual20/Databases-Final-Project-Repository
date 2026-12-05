"""
Integration tests for the industrial-intelligence extension on a small
synthetic database built from the team's schema.sql + seed.sql (no download):

  * migration 004: original tables unchanged, integrity, idempotence, triggers
  * scenario generator: determinism, coverage, anchors, validation, provenance
  * OEE endpoint consistency with the raw intervals (pooled, unclipped)
  * HTTP: every GET is read-only (database file hash unchanged), write guard
  * no future leakage: results for an as_of day do not change when data
    after that morning is deleted
  * maintenance-plan validation (double booking, machine conflict)

Run from the repository root:
    python -m unittest discover -s UI/backend/tests -v
"""
import hashlib
import json
import shutil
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
SCHEMA_DIR = BACKEND.parent.parent / "MachineX-schema"
sys.path.insert(0, str(BACKEND))

import app  # noqa: E402
import adminsession  # noqa: E402
import predictive  # noqa: E402
from industrial import rules  # noqa: E402
from industrial import common, generator, migrate, operations, risk  # noqa: E402
from industrial import oee_math as om  # noqa: E402

AS_OF = "2015-03-31 06:00:00"
MACHINES = [(1, "model1", 5, 2, "Machining Centre 1"), (2, "model1", 9, 2, "Machining Centre 2"),
            (3, "model2", 3, 2, "Test Bench 1"), (4, "model3", 7, 3, "Hydraulic Fixture 1"),
            (5, "model4", 2, 5, "Line Station 1"), (6, "model4", 4, 5, "Line Station 2")]


def build_v3(path: Path):
    """Schema v3 + seed + 6 machines with three months of hourly telemetry."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript((SCHEMA_DIR / "schema.sql").read_text(encoding="utf-8"))
    conn.executescript((SCHEMA_DIR / "seed.sql").read_text(encoding="utf-8"))
    # Like ingest.py's default historical bulk load (Persons 2, 5, 6): Person 5's
    # telemetry alert trigger (T-15), if the schema has it, is off during the
    # load of 2015 history and restored afterwards.
    alert_trigger = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' "
                                 "AND name = 'trg_telemetry_check_alert_rules'").fetchone()
    if alert_trigger:
        conn.execute("DROP TRIGGER trg_telemetry_check_alert_rules")
    conn.executemany("INSERT INTO machine VALUES (?, ?, ?, ?, ?)", [(m[0], m[1], m[2], m[3], m[4]) for m in MACHINES])
    rows, t = [], datetime(2015, 1, 1, 6)
    k = 0
    while t <= datetime(2015, 4, 3, 6):
        ts = t.strftime("%Y-%m-%d %H:%M:%S")
        for mid, *_ in MACHINES:
            w = ((k * 7 + mid * 13) % 17) / 17 - 0.5              # deterministic jitter
            spike = mid == 1 and datetime(2015, 3, 30, 6) < t <= datetime(2015, 3, 31, 6)
            rows.append((mid, ts, 170 + 4 * w, 450 + 10 * w, 100 + 3 * w, (56 if spike else 40) + 2 * w))
        k += 1
        t += timedelta(hours=1)
    conn.executemany("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (?, ?, ?, ?, ?, ?)", rows)
    conn.executemany("INSERT INTO error_event (machine_id, ts, error_code) VALUES (?, ?, ?)",
                     [(1, "2015-03-30 20:00:00", "error5"), (4, "2015-03-10 03:00:00", "error1"),
                      (2, "2015-04-01 02:00:00", "error4")])                       # the last one is after as_of
    conn.executemany("INSERT INTO failure_event (machine_id, ts, component_code) VALUES (?, ?, ?)",
                     [(1, "2015-02-15 06:00:00", "comp4"), (4, "2015-03-10 06:00:00", "comp1"),
                      (2, "2015-04-01 06:00:00", "comp3")])                        # after as_of
    conn.executemany("INSERT INTO maintenance_event (machine_id, ts, component_code) VALUES (?, ?, ?)",
                     [(1, "2015-02-15 06:00:00", "comp4"), (4, "2015-03-10 06:00:00", "comp1"),
                      (2, "2015-03-01 06:00:00", "comp2"), (2, "2015-04-01 06:00:00", "comp3")])
    conn.commit()
    if alert_trigger:
        conn.execute(alert_trigger[0])
        conn.commit()
    predictive.ensure_rules(conn)
    conn.close()


class Fixture:
    """One migrated database (with a generated scenario) shared by the tests."""
    tmp = None
    db = None
    v3 = None
    sid = None

    @classmethod
    def get(cls):
        if cls.db is None:
            cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
            cls.v3 = Path(cls.tmp.name) / "v3.db"
            build_v3(cls.v3)
            cls.db = Path(cls.tmp.name) / "v4.db"
            shutil.copy(cls.v3, cls.db)
            cls.report = migrate.migrate(cls.db, scenarios=False, log=lambda *a: None)
            cls.report_v5 = migrate.migrate_v5(cls.db, regenerate=False, log=lambda *a: None)
            conn = cls.connect()
            rules.align_extension_rules(conn)      # as migrate_v6 does next to Person 5's T-13 seed rules
            res = generator.generate(conn, code="test-march", name="Test March", profile="normal", seed=42,
                                     start_day="2015-03-02", end_day="2015-03-31")
            cls.sid = res["scenario_id"]
            cls.gen = res
            conn.close()
        return cls

    @classmethod
    def connect(cls, path=None):
        conn = sqlite3.connect(path or cls.db)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn


def tearDownModule():
    if Fixture.tmp:
        Fixture.tmp.cleanup()
        Fixture.tmp = Fixture.db = None      # another module (test_security) rebuilds it on demand


def file_hash(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class MigrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = Fixture.get()

    def test_original_tables_unchanged(self):
        self.assertEqual(self.f.report["original_tables_changed"], [])
        conn = self.f.connect(self.f.v3)
        try:
            for table, fp in self.f.report["original_tables"].items():
                if table == "alert_rule":
                    continue
                self.assertEqual(migrate.fingerprint(conn, table), fp, table)
        finally:
            conn.close()

    def test_version_integrity_and_foreign_keys(self):
        self.assertEqual(self.f.report["user_version"], 4)
        self.assertEqual(self.f.report_v5["user_version"], 5)
        self.assertEqual(self.f.report_v5["original_tables_changed"], [])
        self.assertEqual(self.f.report["integrity_check"], "ok")
        self.assertEqual(self.f.report["foreign_key_violations"], 0)

    def test_second_run_is_skipped(self):
        again = migrate.migrate(self.f.db, scenarios=False, log=lambda *a: None)
        self.assertTrue(again.get("skipped"))

    def test_sensor_day_matches_telemetry(self):
        conn = self.f.connect()
        try:
            n, s = conn.execute("SELECT SUM(readings), SUM(vibration_sum) FROM sensor_day").fetchone()
            n2, s2 = conn.execute("SELECT COUNT(*), SUM(vibration) FROM telemetry").fetchone()
            self.assertEqual(n, n2)
            self.assertAlmostEqual(s, s2, places=4)
        finally:
            conn.close()

    def test_overlap_trigger_rejects_overlapping_state(self):
        conn = self.f.connect()
        try:
            iv = conn.execute("SELECT * FROM state_interval WHERE scenario_id = ? AND state_code = 'RUN' LIMIT 1", (self.f.sid,)).fetchone()
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""INSERT INTO state_interval (scenario_id, machine_id, state_code, start_ts, end_ts, provenance)
                                VALUES (?, ?, 'IDLE', ?, ?, 'simulated')""", (self.f.sid, iv["machine_id"], iv["start_ts"], iv["end_ts"]))
            conn.rollback()
        finally:
            conn.close()

    def test_production_only_in_run(self):
        conn = self.f.connect()
        try:
            iv = conn.execute("SELECT interval_id FROM state_interval WHERE scenario_id = ? AND state_code = 'SETUP' LIMIT 1", (self.f.sid,)).fetchone()
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""INSERT INTO production_count (interval_id, product_code, total_count, reject_count)
                                VALUES (?, 'DRV-SHAFT', 5, 0)""", (iv[0],))
            conn.rollback()
        finally:
            conn.close()


class GeneratorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = Fixture.get()

    def rows_of(self, conn, sid):
        return conn.execute("""SELECT machine_id, state_code, start_ts, end_ts, shift_code
                               FROM state_interval WHERE scenario_id = ? ORDER BY machine_id, start_ts""", (sid,)).fetchall()

    def test_validation_passes(self):
        self.assertTrue(self.f.gen["validation"]["ok"], self.f.gen["validation"])

    def test_same_seed_same_rows_other_seed_differs(self):
        conn = self.f.connect()
        try:
            a = generator.generate(conn, code="again-42", name="Again 42", profile="normal", seed=42,
                                   start_day="2015-03-02", end_day="2015-03-31")["scenario_id"]
            b = generator.generate(conn, code="seed-43", name="Seed 43", profile="normal", seed=43,
                                   start_day="2015-03-02", end_day="2015-03-31")["scenario_id"]
            base = [tuple(r) for r in self.rows_of(conn, self.f.sid)]
            self.assertEqual([tuple(r) for r in self.rows_of(conn, a)], base)
            self.assertNotEqual([tuple(r) for r in self.rows_of(conn, b)], base)
            for sid in (a, b):
                operations.api_delete_scenario(conn, sid)
        finally:
            conn.close()

    def test_every_machine_fully_covered_without_overlap(self):
        conn = self.f.connect()
        try:
            span = (datetime(2015, 4, 1) - datetime(2015, 3, 2)).total_seconds()
            for mid, *_ in MACHINES:
                ivs = conn.execute("""SELECT julianday(start_ts), julianday(end_ts) FROM state_interval
                                      WHERE scenario_id = ? AND machine_id = ? ORDER BY start_ts""", (self.f.sid, mid)).fetchall()
                total = sum((b - a) * 86400 for a, b in ivs)
                self.assertAlmostEqual(total, span, delta=2, msg=f"machine {mid}")
                for (a1, b1), (a2, b2) in zip(ivs, ivs[1:]):
                    self.assertLessEqual(b1, a2 + 1e-9)
        finally:
            conn.close()

    def test_recorded_failure_anchors_a_fault_episode(self):
        conn = self.f.connect()
        try:
            ep = conn.execute("""SELECT kind, start_ts, anchor, component_code FROM stop_episode
                                 WHERE scenario_id = ? AND failure_event_id IS NOT NULL""", (self.f.sid,)).fetchall()
            self.assertEqual([tuple(e) for e in ep], [("FAULT", "2015-03-10 06:00:00", "historical_failure", "comp1")])
        finally:
            conn.close()

    def test_everything_generated_is_labelled_simulated(self):
        conn = self.f.connect()
        try:
            for table in ("state_interval", "stop_episode", "activity_interval"):
                bad = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE provenance <> 'simulated'").fetchone()[0]
                self.assertEqual(bad, 0, table)
        finally:
            conn.close()

    def test_profile_and_parameter_validation(self):
        conn = self.f.connect()
        try:
            with self.assertRaises(common.BadRequest):
                generator.generate(conn, code="x", name="Bad", profile="nope", seed=1, start_day="2015-03-02", end_day="2015-03-03")
            bad_shifts = {"2": [{"code": "MORNING", "name": "M", "start": "06:00", "minutes": 480, "weekdays": "12345", "breaks": []},
                                {"code": "AFTERNOON", "name": "A", "start": "13:00", "minutes": 480, "weekdays": "12345", "breaks": []}]}
            with self.assertRaises(common.BadRequest):
                generator.build_params("normal", {"shifts_by_plant": bad_shifts})
        finally:
            conn.close()


class OEEConsistencyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = Fixture.get()

    def test_oee_matches_raw_intervals(self):
        conn = self.f.connect()
        try:
            d = operations.api_oee(conn, {"scenario": str(self.f.sid), "as_of": "2015-03-31", "from": "2015-03-02", "to": "2015-03-30",
                                          "period": "custom", "group_by": "plant"})
            lo, hi = d["from"], d["to"]
            sec = """SUM((julianday(MIN(end_ts, :hi)) - julianday(MAX(start_ts, :lo))) * 86400)"""
            q = lambda where: conn.execute(f"""SELECT COALESCE({sec}, 0) FROM state_interval si JOIN machine_state ms USING (state_code)
                                              WHERE scenario_id = :sid AND end_ts > :lo AND start_ts < :hi AND shift_code IS NOT NULL AND {where}""",
                                           {"sid": self.f.sid, "lo": lo, "hi": hi}).fetchone()[0]
            run = q("state_code = 'RUN'")
            scheduled = q("1 = 1")
            excluded = q("ms.in_planned_time = 0")
            t = d["total"]
            self.assertAlmostEqual(t["run_s"], run, delta=1)
            self.assertAlmostEqual(t["scheduled_s"], scheduled, delta=1)
            self.assertAlmostEqual(t["excluded_s"], excluded, delta=1)
            self.assertAlmostEqual(t["availability"], run / (scheduled - excluded), places=5)
            self.assertAlmostEqual(t["oee"], t["availability"] * t["performance"] * t["quality"], places=5)
            # Pooled: group sums equal the total.
            self.assertAlmostEqual(sum(g["run_s"] for g in d["groups"]), t["run_s"], delta=1)
            self.assertAlmostEqual(sum(g["planned_s"] for g in d["groups"]), t["planned_s"], delta=1)
            pooled = om.pooled_oee([(g["scheduled_s"], g["excluded_s"], g["run_s"], []) for g in d["groups"]])
            self.assertAlmostEqual(pooled.availability, t["availability"], places=5)
        finally:
            conn.close()


class HTTPTest(unittest.TestCase):
    """The real request handler on a copy of the fixture database."""

    @classmethod
    def setUpClass(cls):
        f = Fixture.get()
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db = Path(cls.tmp.name) / "http.db"
        shutil.copy(f.db, cls.db)
        cls.sid = f.sid
        cls.saved = (app.DB_PATH, common.DB_PATH)
        app.DB_PATH = common.DB_PATH = cls.db
        class Quiet(app.Handler):
            def log_message(self, *args):
                pass
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.admin = adminsession.admin_headers(cls.base)    # writes need a signed-in administrator

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        app.DB_PATH, common.DB_PATH = cls.saved
        cls.tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=60) as r:
            return r.status, json.loads(r.read())

    def post(self, path, body, headers=None):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST",
                                     headers=headers if headers is not None else self.admin)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    GETS = [
        "/api/health", "/api/plants", "/api/machines/1?as_of=2015-03-31", "/api/daily-report?date=2015-03-31",
        "/api/daily-report/preview?date=2015-03-31", "/api/docs",
        "/api/analytics/overview?as_of=2015-03-31&period=30d", "/api/analytics/overview?as_of=2015-03-31&period=30d&scenario={sid}",
        "/api/machines?as_of=2015-03-31&sort=risk", "/api/machines/compare?ids=1,2&as_of=2015-03-31&period=30d",
        "/api/machines/1/telemetry?as_of=2015-03-31&period=7d", "/api/machines/1/telemetry?as_of=2015-03-31&period=90d",
        "/api/telemetry/compare?machines=1,2&metric=vibration&as_of=2015-03-31&period=7d",
        "/api/machines/1/lifecycle?as_of=2015-03-31&period=90d", "/api/machines/1/risk?as_of=2015-03-31",
        "/api/risk/overview?as_of=2015-03-31", "/api/risk/evaluation?as_of=2015-03-31&from=2015-02-01&to=2015-03-31&retrospective=1",
        "/api/states?scenario={sid}&as_of=2015-03-31&period=7d&machines=1,4", "/api/states/catalog",
        "/api/oee?scenario={sid}&as_of=2015-03-31&period=30d&group_by=machine", "/api/reliability?as_of=2015-03-31&period=30d&scenario={sid}",
        "/api/scenarios", "/api/scenarios/profiles", "/api/scenarios/{sid}",
        "/api/maintenance/calendar?as_of=2015-03-31&from=2015-03-01&to=2015-03-31&scenario={sid}",
        "/api/technicians?as_of=2015-03-31", "/api/technicians/suggest?machine=1&component=comp4",
        "/api/supply-network?as_of=2015-03-31", "/api/supply-network?as_of=2015-03-31&plant=2",
        "/api/plants/2/layout?as_of=2015-03-31&scenario={sid}", "/api/db/overview", "/api/db/integrity",
        "/api/db/query-plans?as_of=2015-03-31",
    ]

    def test_1_every_get_succeeds_and_writes_nothing(self):
        before = file_hash(self.db)
        for path in self.GETS:
            with self.subTest(path=path):
                status, _ = self.get(path.format(sid=self.sid))
                self.assertEqual(status, 200)
        self.assertEqual(file_hash(self.db), before, "a GET request changed the database file")

    def test_2_viewing_the_check_in_creates_no_task(self):
        _, rep = self.get("/api/daily-report?date=2015-03-31")
        _, prev = self.get("/api/daily-report/preview?date=2015-03-31")
        self.assertEqual(rep["counts"]["pending"], 0)
        self.assertTrue(any(t["machine_id"] == 1 for t in prev["new_tasks"]))
        _, rep2 = self.get("/api/daily-report?date=2015-03-31")
        self.assertEqual(rep2["counts"]["pending"], 0)

    def test_3_write_guard(self):
        status, _ = self.post("/api/daily-report/generate", {"date": "2015-03-31"}, headers={"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        status, _ = self.post("/api/daily-report/generate", {"date": "2015-03-31"},
                              headers={"Content-Type": "application/json", "Origin": "http://evil.example"})
        self.assertEqual(status, 403)
        status, _ = self.post("/api/daily-report/generate", {"date": "2015-03-31"},
                              headers={"Content-Type": "application/json", "Origin": self.base})
        self.assertEqual(status, 401)                  # same origin but not signed in
        status, _ = self.post("/api/daily-report/generate", {"date": "2015-03-31"})
        self.assertEqual(status, 200)                  # signed-in administrator

    def test_4_plan_validation(self):
        plan = {"machine_id": 1, "plan_type": "corrective", "component_code": "comp4", "title": "Replace comp4",
                "planned_start": "2015-03-31 08:00:00", "planned_end": "2015-03-31 10:00:00", "technician_id": 1}
        status, v = self.post("/api/maintenance/plans/validate", plan)
        self.assertEqual(status, 200)
        self.assertTrue(v["valid"], v)
        status, created = self.post("/api/maintenance/plans", plan)
        self.assertEqual(status, 200)
        clash = {**plan, "machine_id": 2, "title": "Other job", "planned_start": "2015-03-31 09:00:00", "planned_end": "2015-03-31 11:00:00"}
        _, v2 = self.post("/api/maintenance/plans/validate", clash)
        self.assertFalse(v2["valid"])
        self.assertIn("technician_double_booked", [e["code"] for e in v2["errors"]])
        _, v3 = self.post("/api/maintenance/plans/validate", {**plan, "technician_id": None})
        self.assertIn("machine_conflict", [e["code"] for e in v3["errors"]])
        status, _ = self.post("/api/maintenance/plans", {**plan, "planned_end": "2015-03-31 07:00:00"})
        self.assertEqual(status, 400)
        status, done = self.post(f"/api/maintenance/plans/{created['plan_id']}", {"status": "done"})
        self.assertEqual(status, 200)

    def test_5_bad_input_is_400_not_500(self):
        for path in ["/api/machines/1/telemetry?as_of=2015-13-40", "/api/oee?scenario=999&as_of=2015-03-31",
                     "/api/machines/compare?ids=1", "/api/maintenance/calendar?as_of=2015-03-31&from=2015-01-01&to=2015-06-01",
                     "/api/plants/2/layout?as_of=2015-03-31&scenario={sid}&at=2015-04-02%2010:00:00"]:
            with self.subTest(path=path):
                try:
                    self.get(path.format(sid=self.sid))
                    self.fail("expected an error")
                except urllib.error.HTTPError as e:
                    self.assertIn(e.code, (400, 404))


class NoFutureLeakageTest(unittest.TestCase):
    """Delete everything after the as_of morning: as_of results must not change."""

    @classmethod
    def setUpClass(cls):
        f = Fixture.get()
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.full = f.connect()
        cut = Path(cls.tmp.name) / "cut.db"
        shutil.copy(f.db, cut)
        cls.cut = f.connect(cut)
        with cls.cut:
            for t in ("telemetry", "error_event", "failure_event", "maintenance_event"):
                cls.cut.execute(f"DELETE FROM {t} WHERE ts > ?", (AS_OF,))
            cls.cut.execute("DELETE FROM sensor_day")
            cls.cut.execute(migrate.SENSOR_DAY_SQL)

    @classmethod
    def tearDownClass(cls):
        cls.full.close()
        cls.cut.close()
        cls.tmp.cleanup()

    def both(self, fn):
        a, b = fn(self.full), fn(self.cut)
        for d in (a, b):
            d.pop("elapsed_ms", None)
        return a, b

    def test_risk(self):
        a, b = self.both(lambda c: risk.api_machine_risk(c, common.machine_or_404(c, 1), AS_OF))
        self.assertEqual(a["current"], b["current"])
        self.assertEqual(a["current"]["task_kind"], "maintenance")

    def test_telemetry(self):
        from industrial import analytics
        a, b = self.both(lambda c: analytics.api_telemetry(c, 2, {"as_of": "2015-03-31", "period": "7d"}))
        self.assertEqual(a["series"], b["series"])
        self.assertEqual(a["stats"], b["stats"])
        self.assertLessEqual(a["series"][-1]["ts"], AS_OF)

    def test_overview(self):
        from industrial import analytics
        a, b = self.both(lambda c: analytics.api_overview(c, {"as_of": "2015-03-31", "period": "90d"}))
        self.assertEqual(a["kpis"], b["kpis"])

    def test_lifecycle(self):
        from industrial import analytics
        a, b = self.both(lambda c: analytics.api_lifecycle(c, 2, {"as_of": "2015-03-31", "period": "90d"}))
        self.assertEqual(a["items"], b["items"])

    def test_retrospective_flag_is_needed_to_see_the_future(self):
        from industrial import analytics
        d = analytics.api_telemetry(self.full, 2, {"as_of": "2015-03-31", "period": "custom", "from": "2015-03-29", "to": "2015-04-02"})
        self.assertLessEqual(d["to"], AS_OF)
        d = analytics.api_telemetry(self.full, 2, {"as_of": "2015-03-31", "period": "custom", "from": "2015-03-29", "to": "2015-04-02",
                                                   "retrospective": "1"})
        self.assertGreater(d["to"], AS_OF)
        self.assertTrue(d["retrospective"])

    def test_original_machine_endpoint(self):
        from types import SimpleNamespace
        req = SimpleNamespace(args=(2,), query={"as_of": "2015-03-31"}, body={})
        a, b = app.api_machine(self.full, req), app.api_machine(self.cut, req)
        self.assertEqual(a, b)
        self.assertEqual(a["failures"]["total"], 0)          # the 2015-04-01 failure is in the future
        full = app.api_machine(self.full, SimpleNamespace(args=(2,), query={}, body={}))
        self.assertEqual(full["failures"]["total"], 1)        # without as_of: original behaviour

if __name__ == "__main__":
    unittest.main()
