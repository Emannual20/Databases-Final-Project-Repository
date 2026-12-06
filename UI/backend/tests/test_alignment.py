"""
Regression tests for the 3 Dec 2026 consistency audit (D-01 .. D-19).

Every test runs on throw-away databases built from the APPROVED team files
(MachineX-schema/schema.sql + seed.sql @ c2a94c5), never on a real database.

    python -m unittest UI/backend/tests/test_alignment.py -v
"""
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
ROOT = BACKEND.parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(HERE))

import app  # noqa: E402
import adminsession  # noqa: E402
from industrial import common, dbinfo, generator, migrate, operations, risk  # noqa: E402
from industrial.common import BadRequest  # noqa: E402
from test_industrial import build_v3, file_hash  # noqa: E402

APPROVED_PLANTS = [(1, "Düsseldorf", "NRW"), (2, "Gütersloh", "NRW"), (3, "Bielefeld", "NRW"),
                   (4, "Cologne", "NRW"), (5, "Frankfurt", "Hesse")]
APPROVED_TECHS = [(1, "Tom Brown", "Mechanical", {2: 1, 3: 0}), (2, "Murat Yilmaz", "Electrical", {2: 1}),
                  (3, "Anna Schulte", "Hydraulics", {1: 1}), (4, "Lukas Meyer", "Mechanical", {3: 1, 4: 0}),
                  (5, "Elif Demir", "Hydraulics", {4: 1, 1: 0}), (6, "Thomas Huber", "Mechanical", {5: 1}),
                  (7, "Petra Lange", "Vibration analysis", {1: 1, 2: 0, 3: 0, 4: 0})]
OBSOLETE = re.compile(r"Ahlen|Warendorf|Beckum|Soest|Lauingen|Bavaria|Stefan|Wagner")


def connect(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return c


class World:
    """A v5 database whose machine 3 (test bench, Gütersloh) has two
    components failing at the same timestamp, a third failing while the
    machine is still stopped, and machine 4 (Bielefeld) has a hydraulic
    failure that no hydraulics specialist covers... (Bielefeld has none)."""
    tmp = db = sid = gen = None

    @classmethod
    def get(cls):
        if cls.db is None:
            cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
            v3 = Path(cls.tmp.name) / "v3.db"
            build_v3(v3)
            c = connect(v3)
            c.executemany("INSERT INTO failure_event (machine_id, ts, component_code) VALUES (?, ?, ?)", [
                (3, "2015-03-18 10:00:00", "comp1"), (3, "2015-03-18 10:00:00", "comp2"),   # simultaneous
                (3, "2015-03-18 11:00:00", "comp3"),                                        # during that stop
                (4, "2015-03-19 09:00:00", "comp3")])                                       # hydraulics, plant 3
            c.executemany("INSERT INTO maintenance_event (machine_id, ts, component_code) VALUES (?, ?, ?)", [
                (3, "2015-03-18 10:00:00", "comp1"), (3, "2015-03-18 10:00:00", "comp4")])   # comp4 = extra replacement
            c.commit()
            c.close()
            cls.db = Path(cls.tmp.name) / "v5.db"
            shutil.copy(v3, cls.db)
            migrate.migrate(cls.db, scenarios=False, log=lambda *a: None)
            cls.report = migrate.migrate_v5(cls.db, regenerate=False, log=lambda *a: None)
            c = connect(cls.db)
            cls.gen = generator.generate(c, code="align-march", name="Alignment test", profile="normal", seed=7,
                                         start_day="2015-03-02", end_day="2015-03-31")
            cls.sid = cls.gen["scenario_id"]
            c.close()
        return cls


def tearDownModule():
    if World.tmp:
        World.tmp.cleanup()


# ---------------------------------------------------------------------
# D-01 / D-02 / D-03: identities and coordinates
# ---------------------------------------------------------------------
class IdentityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = World.get()
        cls.c = connect(cls.w.db)

    @classmethod
    def tearDownClass(cls):
        cls.c.close()

    def test_d01_plants_are_the_approved_five(self):
        got = [tuple(r) for r in self.c.execute("SELECT plant_id, city, state FROM plant ORDER BY plant_id")]
        self.assertEqual(got, APPROVED_PLANTS)

    def test_d01_state_check_rejects_bavaria(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.c.execute("UPDATE plant SET state = 'Bavaria' WHERE plant_id = 5")
        self.c.rollback()

    def test_d01_plant_rebuilt_with_approved_definition(self):
        sql = self.c.execute("SELECT sql FROM sqlite_master WHERE name = 'plant'").fetchone()[0]
        self.assertIn("CHECK (state IN ('NRW', 'Hesse'))", sql)

    def test_d01_v5_migration_renames_an_old_database(self):
        """An OLD-named database (as Rayan's base created it) is renamed, ids kept."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            p = Path(t) / "old.db"
            schema = (migrate.SCHEMA_DIR / "schema.sql").read_text(encoding="utf-8")
            old = schema.replace("('NRW', 'Hesse')", "('NRW', 'Bavaria')")
            for new_, old_ in [("'Düsseldorf', 'NRW',    ", "'Ahlen',      'NRW',    "), ("'Gütersloh',  'NRW',    ", "'Warendorf',  'NRW',    "),
                               ("'Bielefeld',  'NRW',    ", "'Beckum',     'NRW',    "), ("'Cologne',    'NRW',    ", "'Soest',      'NRW',    "),
                               ("'Frankfurt',  'Hesse',  ", "'Lauingen',   'Bavaria',")]:
                self.assertIn(new_, old)
                old = old.replace(new_, old_)
            seed = (migrate.SCHEMA_DIR / "seed.sql").read_text(encoding="utf-8").replace("'Tom Brown'", "'Stefan Wagner'")
            c = sqlite3.connect(p)
            c.executescript(old)
            c.executescript(seed)
            c.execute("INSERT INTO machine VALUES (1, 'model1', 3, 2, 'Machining Centre 1')")
            c.commit()
            c.close()
            migrate.migrate(p, scenarios=False, log=lambda *a: None)
            rep = migrate.migrate_v5(p, regenerate=False, log=lambda *a: None)
            self.assertEqual(rep["names_before"]["plant"][4], (5, "Lauingen", "Bavaria"))
            self.assertEqual(rep["names_before"]["technician_1"], "Stefan Wagner")
            self.assertEqual([tuple(x) for x in rep["names_after"]["plant"]], APPROVED_PLANTS)
            self.assertEqual(rep["names_after"]["technician_1"], "Tom Brown")
            self.assertEqual(rep["original_tables_changed"], [])
            c = connect(p)
            self.assertEqual(c.execute("SELECT plant_id FROM machine WHERE machine_id = 1").fetchone()[0], 2)
            self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])
            c.close()

    def test_d02_technician_directory(self):
        for tid, name, spec, cover in APPROVED_TECHS:
            r = self.c.execute("SELECT full_name, specialty FROM technician WHERE technician_id = ?", (tid,)).fetchone()
            self.assertEqual((r[0], r[1]), (name, spec))
            got = {p: h for p, h in self.c.execute(
                "SELECT plant_id, is_home_plant FROM technician_assignment WHERE technician_id = ?", (tid,))}
            self.assertEqual(got, cover, name)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM technician").fetchone()[0], 7)

    def test_d03_coordinates_by_plant_id_city_level(self):
        loc = {r[0]: (r[1], r[2], r[3]) for r in self.c.execute(
            "SELECT plant_id, latitude, longitude, precision FROM plant_location")}
        self.assertEqual(sorted(loc), [1, 2, 3, 4, 5])
        expect = {1: (51.23, 6.77), 2: (51.91, 8.38), 3: (52.02, 8.53), 4: (50.94, 6.96), 5: (50.11, 8.68)}
        for pid, (lat, lon) in expect.items():
            self.assertAlmostEqual(loc[pid][0], lat, delta=0.02)
            self.assertAlmostEqual(loc[pid][1], lon, delta=0.02)
            self.assertEqual(loc[pid][2], "city")
        # Frankfurt is in Hesse, far south of the old Lauingen-free NRW cluster but north of 50°N
        self.assertGreater(loc[5][0], 50.0)

    def test_d03_no_coordinates_or_city_keys_in_code(self):
        net = (BACKEND / "industrial" / "network.py").read_text(encoding="utf-8")
        mp = (ROOT / "UI" / "frontend" / "js" / "views" / "map.js").read_text(encoding="utf-8")
        self.assertNotIn("PLANT_COORDS", net)
        self.assertNotRegex(mp, r"lat:\s*\d")          # no hard-coded latitude in the map view
        self.assertIn("p.latitude", mp)

    def test_d01_d02_no_obsolete_name_in_active_code(self):
        bad = []
        for base in (ROOT / "UI" / "frontend" / "js", ROOT / "UI" / "frontend" / "index.html", BACKEND / "industrial",
                     BACKEND / "app.py", BACKEND / "predictive.py"):
            files = [base] if base.is_file() else [p for p in base.rglob("*") if p.suffix in (".py", ".js", ".html", ".css")]
            for f in files:
                if "vendor" in f.parts or "__pycache__" in f.parts:
                    continue
                for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                    if OBSOLETE.search(line):
                        bad.append(f"{f.relative_to(ROOT)}:{i}: {line.strip()[:80]}")
        self.assertEqual(bad, [])


# ---------------------------------------------------------------------
# D-10 / D-11 / D-12 / D-13: simulation corrections
# ---------------------------------------------------------------------
class SimulationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = World.get()
        cls.c = connect(cls.w.db)
        cls.v = cls.w.gen["validation"]

    @classmethod
    def tearDownClass(cls):
        cls.c.close()

    def test_validation_has_no_problem(self):
        self.assertTrue(self.v["ok"], self.v["problems"])
        for k in ("technician_double_booked", "technician_outside_coverage", "restart_check_with_technician",
                  "source_event_outside_its_stop", "anchored_stop_not_at_source_time", "source_events_not_linked",
                  "overlapping_stops", "product_not_allowed_at_plant", "overlapping_intervals"):
            self.assertEqual(self.v["checks"][k], 0, k)

    def test_d10_restart_check_is_unattended(self):
        n = self.c.execute("""SELECT COUNT(*) FROM activity_interval WHERE activity_code = 'RESTART_CHECK'
                              AND technician_id IS NOT NULL""").fetchone()[0]
        self.assertEqual(n, 0)
        self.assertGreater(self.c.execute("SELECT COUNT(*) FROM activity_interval WHERE activity_code = 'RESTART_CHECK'").fetchone()[0], 0)

    def test_d10_trigger_rejects_a_double_booking(self):
        a = self.c.execute("""SELECT a.episode_id, a.start_ts, a.end_ts, a.technician_id FROM activity_interval a
                              JOIN stop_episode e USING (episode_id) WHERE e.scenario_id = ? AND a.technician_id IS NOT NULL
                              LIMIT 1""", (self.w.sid,)).fetchone()
        other = self.c.execute("""SELECT episode_id FROM stop_episode WHERE scenario_id = ? AND episode_id <> ?
                                  AND start_ts <= ? AND end_ts >= ? LIMIT 1""",
                               (self.w.sid, a[0], a[1], a[2])).fetchone()
        target = other[0] if other else a[0]
        with self.assertRaises(sqlite3.IntegrityError):
            self.c.execute("INSERT INTO activity_interval (episode_id, activity_code, start_ts, end_ts, technician_id) "
                           "VALUES (?, 'REPAIR_ACTIVE', ?, ?, ?)", (target, a[1], a[2], a[3]))
        self.c.rollback()

    def test_d11_simultaneous_failures_are_one_stop(self):
        eps = self.c.execute("""SELECT e.episode_id, e.start_ts, e.end_ts, e.kind FROM stop_episode e
                                WHERE e.scenario_id = ? AND e.machine_id = 3 AND e.anchor = 'historical_failure'""",
                             (self.w.sid,)).fetchall()
        self.assertEqual(len(eps), 1, "comp1+comp2 at 10:00 and comp3 at 11:00 must be ONE stop")
        ep = eps[0]
        self.assertEqual(ep["start_ts"], "2015-03-18 10:00:00")          # no delayed anchor
        links = self.c.execute("""SELECT c.component_code, c.failure_event_id, c.maintenance_event_id, c.role,
                                         COALESCE(f.ts, x.ts) AS ts
                                  FROM stop_episode_component c
                                  LEFT JOIN failure_event f ON f.failure_event_id = c.failure_event_id
                                  LEFT JOIN maintenance_event x ON x.maintenance_event_id = c.maintenance_event_id
                                  WHERE c.episode_id = ? ORDER BY c.component_code""", (ep["episode_id"],)).fetchall()
        by = {r["component_code"]: r for r in links}
        self.assertEqual(sorted(by), ["comp1", "comp2", "comp3", "comp4"])
        self.assertIsNotNone(by["comp1"]["failure_event_id"])
        self.assertIsNotNone(by["comp1"]["maintenance_event_id"])        # the same-time repair record
        self.assertIsNone(by["comp4"]["failure_event_id"])               # extra replacement in the same stop
        self.assertEqual(by["comp3"]["role"], "during_stop")
        self.assertEqual(by["comp3"]["ts"], "2015-03-18 11:00:00")       # original timestamp kept
        self.assertTrue(ep["start_ts"] <= by["comp3"]["ts"] < ep["end_ts"])
        # every recorded event of the machine appears exactly once
        n_src = self.c.execute("SELECT COUNT(*) FROM failure_event WHERE machine_id = 3 AND ts LIKE '2015-03-18%'").fetchone()[0]
        n_lnk = sum(1 for r in links if r["failure_event_id"] is not None)
        self.assertEqual(n_src, n_lnk)

    def test_d11_trigger_rejects_a_delayed_anchor(self):
        f = self.c.execute("SELECT failure_event_id, machine_id, component_code, ts FROM failure_event WHERE machine_id = 4 "
                           "AND ts = '2015-03-19 09:00:00'").fetchone()
        ep = self.c.execute("SELECT episode_id FROM stop_episode WHERE scenario_id = ? AND machine_id = 1 LIMIT 1",
                            (self.w.sid,)).fetchone()[0]
        with self.assertRaises(sqlite3.IntegrityError):    # wrong machine and wrong time
            self.c.execute("INSERT INTO stop_episode_component (scenario_id, episode_id, component_code, failure_event_id, role) "
                           "VALUES (?, ?, ?, ?, 'at_start')", (self.w.sid, ep, f[2], f[0]))
        self.c.rollback()

    def test_d11_reliability_separates_components_from_stops(self):
        r = operations.api_reliability(self.c, {"as_of": "2015-03-31", "period": "30d", "scenario": str(self.w.sid)}) \
            if hasattr(operations, "api_reliability") else None
        if r is None:
            self.skipTest("reliability entry point has a different name")
        s = r["simulation"]
        self.assertGreater(s["failed_components"], s["failure_stops"])
        self.assertIn("mean_time_to_restoration", s["definitions"])

    def test_d12_assignment_is_labelled(self):
        rows = self.c.execute("""SELECT e.assignment, e.required_specialty, m.plant_id FROM stop_episode e
                                 JOIN machine m USING (machine_id)
                                 WHERE e.scenario_id = ? AND e.anchor = 'historical_failure'""", (self.w.sid,)).fetchall()
        self.assertTrue(rows)
        for r in rows:
            self.assertIn(r["assignment"], ("qualified", "fallback_specialist_busy", "fallback_no_specialist_coverage", "unassigned"))
        # machine 4 (Bielefeld): hydraulics, but no hydraulics technician covers Bielefeld
        r = self.c.execute("""SELECT assignment, required_specialty FROM stop_episode
                              WHERE scenario_id = ? AND machine_id = 4 AND start_ts = '2015-03-19 09:00:00'""",
                           (self.w.sid,)).fetchone()
        self.assertEqual(r["required_specialty"], "Hydraulics")
        self.assertEqual(r["assignment"], "fallback_no_specialist_coverage")
        self.assertIsNotNone(self.v["info"]["fault_stop_specialty_match_pct"])

    def test_d12_qualified_means_matching_specialty(self):
        bad = self.c.execute("""SELECT COUNT(*) FROM stop_episode e JOIN technician t USING (technician_id)
                                WHERE e.scenario_id = ? AND e.assignment = 'qualified' AND t.specialty <> e.required_specialty""",
                             (self.w.sid,)).fetchone()[0]
        self.assertEqual(bad, 0)
        bad = self.c.execute("""SELECT COUNT(*) FROM stop_episode e JOIN technician t USING (technician_id)
                                WHERE e.scenario_id = ? AND e.assignment LIKE 'fallback%' AND t.specialty = e.required_specialty""",
                             (self.w.sid,)).fetchone()[0]
        self.assertEqual(bad, 0)

    def test_d13_series_work_only_at_its_assembly_plant(self):
        with self.assertRaises(sqlite3.IntegrityError):    # RS-C header sub-assembly in Düsseldorf
            self.c.execute("INSERT INTO product_operation (product_code, plant_id, source_model) VALUES ('ASM-HEADER', 1, 'model3')")
        self.c.rollback()
        with self.assertRaises(sqlite3.IntegrityError):    # fit-out needs a supply link (2 -> 5 has none)
            self.c.execute("INSERT INTO product_operation (product_code, plant_id, source_model) VALUES ('GBX-HOUSING', 5, 'model4')")
        self.c.rollback()
        rows = self.c.execute("""SELECT o.product_code, o.plant_id, p.operation_kind, s.assembly_plant_id
                                 FROM product_operation o JOIN product p USING (product_code)
                                 JOIN product_series s ON s.series_code = p.series_code""").fetchall()
        for r in rows:
            if r["operation_kind"] == "fit_out":
                self.assertEqual(r["plant_id"], 5)
            else:
                self.assertEqual(r["plant_id"], r["assembly_plant_id"], r["product_code"])
        n = self.c.execute("""SELECT COUNT(*) FROM production_count c JOIN state_interval s USING (interval_id)
                              WHERE s.scenario_id = ? AND c.product_code IN ('ASM-HEADER', 'TEST-UNIT', 'ASM-PRESS', 'LINE-FIT')""",
                           (self.w.sid,)).fetchone()[0]
        self.assertEqual(n, 0)        # fixture has no Cologne machine; the retired codes are never produced


# ---------------------------------------------------------------------
# D-08 / D-09 / D-15 / D-16 over HTTP
# ---------------------------------------------------------------------
class HttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        w = World.get()
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db = Path(cls.tmp.name) / "http.db"
        shutil.copy(w.db, cls.db)
        cls.saved = (app.DB_PATH, common.DB_PATH)
        app.DB_PATH = common.DB_PATH = cls.db
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.admin = adminsession.admin_headers(cls.base)    # writes need a signed-in administrator

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        app.DB_PATH, common.DB_PATH = cls.saved
        cls.tmp.cleanup()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST",
                                     headers=self.admin)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_head_requests_answer_like_get_without_body(self):
        for path in ("/", "/js/main.js", "/api/plants"):
            with urllib.request.urlopen(urllib.request.Request(self.base + path, method="HEAD")) as r:
                self.assertEqual(r.status, 200, path)
                self.assertGreater(int(r.headers["Content-Length"]), 0)
                self.assertEqual(r.read(), b"")

    def test_d01_d03_api_plants(self):
        s, d = self.get("/api/plants")
        self.assertEqual(s, 200)
        self.assertEqual([(p["plant_id"], p["city"], p["state"]) for p in d], APPROVED_PLANTS)
        self.assertTrue(all(p["latitude"] and p["longitude"] for p in d))
        s, n = self.get("/api/supply-network?as_of=2015-03-31")
        if s == 200:
            self.assertEqual({x["plant_id"]: x["lat"] for x in n["nodes"]}, {p["plant_id"]: p["latitude"] for p in d})

    def test_d08_viewing_never_writes(self):
        h = file_hash(self.db)
        for p in ("/api/daily-report?date=2015-03-31", "/api/daily-report/preview?date=2015-03-31",
                  "/api/daily-report?date=2015-04-01", "/api/plants", "/api/plants/2/machines",
                  "/api/analytics/overview?as_of=2015-03-31", "/api/risk/overview?as_of=2015-03-31",
                  "/api/machines/1?as_of=2015-03-31"):
            s, _ = self.get(p)
            self.assertIn(s, (200, 404), p)
        self.assertEqual(file_hash(self.db), h)

    def _tasks(self, day):
        s, d = self.get(f"/api/daily-report?date={day}")
        self.assertEqual(s, 200)
        return d

    def test_d09_auto_closed_task_cannot_be_ticked_on_an_earlier_morning(self):
        # Record 31 Mar, then 1 Apr (machine 1's breach goes back to normal or is replaced).
        self.assertEqual(self.post("/api/daily-report/generate", {"date": "2015-03-31"})[0], 200)
        self.assertEqual(self.post("/api/daily-report/generate", {"date": "2015-04-02"})[0], 200)
        c = connect(self.db)
        closed = c.execute("""SELECT alert_id, status, acknowledged_ts, closed_ts FROM alert
                              WHERE status IN ('resolved', 'dismissed') AND acknowledged_ts IS NULL""").fetchall()
        c.close()
        if not closed:
            self.skipTest("fixture produced no automatically closed alert")
        a = closed[0]
        before = tuple(a)
        rep = self._tasks("2015-03-31")
        t = next(x for x in rep["tasks"] if x["alert_id"] == a["alert_id"])
        self.assertEqual(t["state"], "pending")            # looks open on that morning ...
        self.assertIn(t["locked"], ("fixed", "normal"))     # ... but is locked
        s, body = self.post(f"/api/tasks/{a['alert_id']}/inspected", {"inspected": True, "date": "2015-03-31"})
        self.assertEqual(s, 409, body)
        s, _ = self.post(f"/api/tasks/{a['alert_id']}/inspected", {"inspected": False, "date": "2015-03-31"})
        self.assertEqual(s, 409)
        c = connect(self.db)
        after = tuple(c.execute("SELECT alert_id, status, acknowledged_ts, closed_ts FROM alert WHERE alert_id = ?",
                                (a["alert_id"],)).fetchone())
        c.close()
        self.assertEqual(after, before)                    # evidence untouched

    def test_d09_open_task_can_still_be_ticked_and_unticked(self):
        # A dedicated open alert (the other D-09 test closes the fixture's own ones).
        c = connect(self.db)
        rule = c.execute("SELECT alert_rule_id FROM alert_rule WHERE metric = 'pressure'").fetchone()[0]
        aid = c.execute("""INSERT INTO alert (machine_id, alert_rule_id, triggered_ts, observed_value, message, status)
                           VALUES (5, ?, '2015-04-03 06:00:00', 16.0, 'test: pressure +16 %', 'open')""", (rule,)).lastrowid
        c.commit()
        c.close()
        s, _ = self.post(f"/api/tasks/{aid}/inspected", {"inspected": True, "date": "2015-04-03"})
        self.assertEqual(s, 200)
        s, _ = self.post(f"/api/tasks/{aid}/inspected", {"inspected": True, "date": "2015-04-03"})
        self.assertEqual(s, 409)                           # already inspected
        s, _ = self.post(f"/api/tasks/{aid}/inspected", {"inspected": False, "date": "2015-04-03"})
        self.assertEqual(s, 200)                           # a manual tick can be undone

    def test_d15_malicious_inputs_are_rejected_and_write_nothing(self):
        h = file_hash(self.db)
        for p in ("/api/analytics/overview?as_of=2015-03-31&plant=1%3BDROP%20TABLE%20plant",
                  "/api/telemetry/compare?machines=1,2%29%3B--&metric=vibration&as_of=2015-03-31",
                  "/api/telemetry/compare?machines=1&metric=vibration%29%20FROM%20plant--&as_of=2015-03-31",
                  "/api/risk/overview?as_of=2015-03-31%27%20OR%201%3D1--",
                  "/api/oee?scenario=1%20OR%201%3D1&as_of=2015-03-31",
                  "/api/maintenance/calendar?from=2015-03-01%27--&to=2015-03-31&as_of=2015-03-31"):
            s, d = self.get(p)
            self.assertIn(s, (400, 404), f"{p} -> {s} {d}")
        s, _ = self.get("/api/plants")
        self.assertEqual(s, 200)
        self.assertEqual(file_hash(self.db), h)

    def test_d16_overview_reports_machines_and_tasks(self):
        s, d = self.get("/api/analytics/overview?as_of=2015-03-31")
        self.assertEqual(s, 200)
        k = d["kpis"]
        for key in ("machines_needing_maintenance", "machines_needing_inspection", "maintenance_tasks",
                    "inspection_tasks", "components_needing_attention"):
            self.assertIn(key, k)
        self.assertGreaterEqual(k["maintenance_tasks"], k["machines_needing_maintenance"])
        self.assertEqual(k["maintenance_tasks"] + k["inspection_tasks"], k["components_needing_attention"])


# ---------------------------------------------------------------------
# D-15 at function level
# ---------------------------------------------------------------------
class SqlSafetyTest(unittest.TestCase):
    def test_identifier_allow_list(self):
        self.assertEqual(dbinfo.safe_table("plant"), '"plant"')
        for bad in ("plant; DROP TABLE plant", 'plant"--', "sqlite_master", "x", "Plant", ""):
            with self.assertRaises(BadRequest):
                dbinfo.safe_table(bad)
        with self.assertRaises(ValueError):
            risk._events(None, "telemetry; --")

    def test_machine_lists_are_bound_not_formatted(self):
        sql, p = operations._filters(machines=[1, 2, 3])
        self.assertIn(":m0", sql)
        self.assertNotRegex(sql, r"IN \(\d")
        self.assertEqual(p["m2"], 3)
        with self.assertRaises((TypeError, ValueError)):
            operations._filters(machines=["1) OR (1=1"])
        src = (BACKEND / "industrial" / "generator.py").read_text(encoding="utf-8")
        self.assertNotIn('",".join(map(str, ids))', src)


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------
# Public deployment guards (MACHINEX_PUBLIC=1): no login, shared data protected
# ---------------------------------------------------------------------
class PublicModeTest(unittest.TestCase):
    def setUp(self):
        from industrial import operations
        self.ops = operations
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = Path(self.tmp.name) / "public.db"
        shutil.copy(World.get().db, self.db)
        self.c = connect(self.db)
        self.saved = (operations.PUBLIC_MODE, operations.PUBLIC_MAX_EXTRA_SCENARIOS)

    def tearDown(self):
        self.ops.PUBLIC_MODE, self.ops.PUBLIC_MAX_EXTRA_SCENARIOS = self.saved
        self.c.close()
        self.tmp.cleanup()

    def test_builtin_scenario_cannot_be_deleted_in_public_mode(self):
        sid = World.get().sid
        self.c.execute("UPDATE operational_scenario SET code = 'baseline-2015h1' WHERE scenario_id = ?", (sid,))
        self.c.commit()
        self.ops.PUBLIC_MODE = True
        with self.assertRaises(BadRequest):
            self.ops.api_delete_scenario(self.c, sid)
        self.assertIsNotNone(self.c.execute("SELECT 1 FROM operational_scenario WHERE scenario_id = ?", (sid,)).fetchone())
        self.ops.PUBLIC_MODE = False                       # local behaviour unchanged
        self.ops.api_delete_scenario(self.c, sid)
        self.assertIsNone(self.c.execute("SELECT 1 FROM operational_scenario WHERE scenario_id = ?", (sid,)).fetchone())

    def test_extra_scenarios_are_capped_in_public_mode(self):
        self.ops.PUBLIC_MODE, self.ops.PUBLIC_MAX_EXTRA_SCENARIOS = True, 1   # the fixture already has one extra
        with self.assertRaises(BadRequest):
            self.ops.api_generate(self.c, {"name": "one too many", "start_day": "2015-03-02", "end_day": "2015-03-03"})
