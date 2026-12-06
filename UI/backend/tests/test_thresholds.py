"""
Sensor anomaly thresholds (industrial/thresholds.py).

  * formulas: boundary = B x (1 + t/100), illustrative fixtures (test data only)
  * inclusive / exclusive comparisons at, below and above both kinds of boundary
  * equivalence with the percentage detector away from exact ties
  * missing, zero, negative and non-finite baselines; insufficient windows
  * a synthetic database with exactly controlled windows: simultaneous breaches,
    maintenance suppression, matching errors, window edges, no future leakage,
    configuration changes in alert_rule, invalid machine ids, HTTP, task evidence
  * the development database (read-only, skipped if absent): machine 17 on the
    demo morning, and identical decisions to Rayan's predictive.detect() for
    every machine and every morning of 2015

Run from the repository root:
    python -m unittest discover -s UI/backend/tests -v
"""
import hashlib
import json
import math
import os
import random
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
SCHEMA_DIR = BACKEND.parent.parent / "MachineX-schema"
sys.path.insert(0, str(BACKEND))

import app  # noqa: E402
import predictive  # noqa: E402
from industrial import analytics, common, migrate, risk, rules, thresholds as th  # noqa: E402
from industrial.common import BadRequest, NotFound  # noqa: E402

DEV_DB = Path(os.environ.get("MACHINEX_DEV_DB", Path(os.environ.get("LOCALAPPDATA", "")) / "MachineX" / "machinex-dev-v5.db"))
AS_OF = "2015-03-31 06:00:00"
UP = {"rule_code": "UP", "operator": ">=", "threshold": 15.0}
UP_X = {"rule_code": "UPX", "operator": ">", "threshold": 15.0}
LOW = {"rule_code": "LOW", "operator": "<=", "threshold": -10.0}
LOW_X = {"rule_code": "LOWX", "operator": "<", "threshold": -10.0}


class FormulaTest(unittest.TestCase):
    def test_illustrative_fixtures(self):
        # Test data only (the production code never contains these baselines).
        for base, t, expected in ((170, 8, 183.6), (450, -10, 405), (100, 15, 115), (40, 15, 46)):
            self.assertAlmostEqual(th.boundary(base, t), expected, places=9)

    def test_rules_as_seeded_give_the_documented_factors(self):
        rules = {r[2]: (r[3], r[4]) for r in predictive.DEFAULT_RULES}
        self.assertAlmostEqual(th.boundary(1.0, rules["volt"][1]), 1.08)
        self.assertAlmostEqual(th.boundary(1.0, rules["rotate"][1]), 0.90)
        self.assertAlmostEqual(th.boundary(1.0, rules["pressure"][1]), 1.15)
        self.assertAlmostEqual(th.boundary(1.0, rules["vibration"][1]), 1.15)
        self.assertEqual(th.direction(rules["rotate"][0]), "lower")
        self.assertEqual(th.direction(rules["vibration"][0]), "upper")

    def test_upper_rule_below_equal_above(self):
        b = th.boundary(40, 15)
        self.assertEqual(th.evaluate(b - 0.01, 40, UP)["status"], "no_breach")
        self.assertEqual(th.evaluate(b, 40, UP)["status"], "breach_upper")          # ">=" is inclusive
        self.assertEqual(th.evaluate(b + 0.01, 40, UP)["status"], "breach_upper")
        self.assertFalse(th.evaluate(b, 40, UP_X)["breached"])                       # ">" is exclusive
        self.assertTrue(th.evaluate(b + 0.01, 40, UP_X)["breached"])

    def test_lower_rule_above_equal_below(self):
        b = th.boundary(450, -10)
        self.assertEqual(th.evaluate(b + 0.01, 450, LOW)["status"], "no_breach")
        self.assertEqual(th.evaluate(b, 450, LOW)["status"], "breach_lower")         # "<=" is inclusive
        self.assertEqual(th.evaluate(b - 0.01, 450, LOW)["status"], "breach_lower")
        self.assertFalse(th.evaluate(b, 450, LOW_X)["breached"])                     # "<" is exclusive
        self.assertTrue(th.evaluate(b - 0.01, 450, LOW_X)["breached"])

    def test_exact_ties_on_awkward_floats(self):
        # 100 * (R - B) / B can land 1e-14 under t when R is exactly the boundary.
        for base in (170, 100, 453.893047, 39.313787, 0.1, 123.456, 1e-3, 9999.99):
            for rule in (UP, LOW, {**UP, "threshold": 8.0}):
                self.assertTrue(th.evaluate(th.boundary(base, rule["threshold"]), base, rule)["breached"], (base, rule))

    def test_equivalent_to_percentage_detector_away_from_ties(self):
        rnd = random.Random(7)
        for _ in range(20000):
            base = rnd.uniform(0.01, 1000)
            rule = rnd.choice((UP, UP_X, LOW, LOW_X, {**UP, "threshold": 8.0}))
            recent = base * rnd.uniform(0.6, 1.4)
            b = th.boundary(base, rule["threshold"])
            if abs(recent - b) <= 1e-9 * base:
                continue
            ev = th.evaluate(recent, base, rule)
            value_form = recent >= b if rule["operator"] in (">=", ">") else recent <= b
            pct_form = predictive.OPS[rule["operator"]](100 * (recent - base) / base, rule["threshold"])
            self.assertEqual(ev["breached"], value_form)
            self.assertEqual(ev["breached"], pct_form)
            self.assertAlmostEqual(ev["beyond_boundary"], (recent - b) if ev["direction"] == "upper" else (b - recent))

    def test_missing_zero_negative_nonfinite(self):
        self.assertEqual(th.evaluate(None, 40, UP)["status"], "insufficient_data")
        self.assertEqual(th.evaluate(45, None, UP)["status"], "insufficient_data")
        for bad in (0, 0.0, -5.0, float("nan"), float("inf")):
            ev = th.evaluate(45, bad, UP)
            self.assertEqual(ev["status"], "invalid_baseline", bad)
            self.assertFalse(ev["breached"])
            self.assertIsNone(ev["boundary"])
        self.assertEqual(th.evaluate(float("nan"), 40, UP)["status"], "invalid_baseline")
        self.assertEqual(th.evaluate(45, 40, None)["status"], "no_rule")

    def test_direction_comes_from_the_operator_only(self):
        self.assertEqual(th.evaluate(10, 40, UP)["direction"], "upper")
        self.assertEqual(th.evaluate(10, 40, LOW)["direction"], "lower")
        with self.assertRaises(BadRequest):
            th.direction("==")
        with self.assertRaises(BadRequest):
            th.evaluate(10, 40, {"operator": "!=", "threshold": 5})

    def test_percentile(self):
        vals = sorted(float(i) for i in range(1, 101))
        self.assertAlmostEqual(th._percentile(vals, 50), 50.5)
        self.assertAlmostEqual(th._percentile(vals, 5), 5.95)
        self.assertAlmostEqual(th._percentile(vals, 95), 95.05)
        self.assertIsNone(th._percentile([], 50))


# ---------------------------------------------------------------------
# Synthetic database with exactly controlled windows
# ---------------------------------------------------------------------
B = {"volt": 170.0, "rotate": 450.0, "pressure": 100.0, "vibration": 40.0}
# machine -> recent-window values (baseline is B unless overridden)
RECENT = {
    1: dict(B),                                                                     # all normal
    2: {**B, "volt": th.boundary(170, 8), "rotate": th.boundary(450, -10), "vibration": 48.0},   # 3 breaches, 2 exact ties
    3: {**B, "vibration": th.boundary(40, 15) * (1 - 1e-6), "rotate": th.boundary(450, -10) * (1 + 1e-6)},  # just inside
    4: {**B, "vibration": 50.0},                                                    # breach, but maintained 3 days ago
    6: {**B, "pressure": 20.0},                                                     # zero pressure baseline
}
BASE_OVERRIDE = {6: {"pressure": 0.0}}
MACHINES = [(1, "model1", 5, 2, "Machining Centre 1"), (2, "model1", 9, 2, "Machining Centre 2"),
            (3, "model2", 3, 3, "Test Bench 1"), (4, "model3", 7, 3, "Hydraulic Fixture 1"),
            (5, "model4", 2, 5, "Line Station 1"), (6, "model4", 4, 5, "Line Station 2")]


def build_db(path: Path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript((SCHEMA_DIR / "schema.sql").read_text(encoding="utf-8"))
    conn.executescript((SCHEMA_DIR / "seed.sql").read_text(encoding="utf-8"))
    # As ingest.py's default bulk load: Person 5's alert trigger (T-15), if
    # present, is off while the history is loaded and restored afterwards.
    alert_trigger = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' "
                                 "AND name = 'trg_telemetry_check_alert_rules'").fetchone()
    if alert_trigger:
        conn.execute("DROP TRIGGER trg_telemetry_check_alert_rules")
    conn.executemany("INSERT INTO machine VALUES (?, ?, ?, ?, ?)", MACHINES)
    rows, t = [], datetime(2015, 3, 15, 7)
    end = datetime(2015, 4, 2, 6)
    t_now, t_24 = datetime(2015, 3, 31, 6), datetime(2015, 3, 30, 6)
    while t <= end:
        ts = t.strftime("%Y-%m-%d %H:%M:%S")
        for mid, *_ in MACHINES:
            if mid == 5 and t > t_24:            # machine 5: no readings in the recent window or later
                continue
            if t_24 < t <= t_now:
                v = RECENT.get(mid, B)
            elif t > t_now:
                v = {m: 999.0 for m in B}         # after as_of: must never be used
            else:
                v = {**B, **BASE_OVERRIDE.get(mid, {})}
            rows.append((mid, ts, v["volt"], v["rotate"], v["pressure"], v["vibration"]))
        t += timedelta(hours=1)
    conn.executemany("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (?, ?, ?, ?, ?, ?)", rows)
    conn.executemany("INSERT INTO error_event (machine_id, ts, error_code) VALUES (?, ?, ?)",
                     [(2, "2015-03-30 22:00:00", "error5"),        # matches vibration (comp4): maintenance
                      (2, "2015-03-29 22:00:00", "error1"),        # 32 h before as_of: outside the 24 h window
                      (1, "2015-03-31 07:00:00", "error5")])       # after as_of
    conn.execute("INSERT INTO maintenance_event (machine_id, ts, component_code) VALUES (4, '2015-03-28 06:00:00', 'comp1')")
    conn.commit()
    if alert_trigger:
        conn.execute(alert_trigger[0])
        conn.commit()
    predictive.ensure_rules(conn)
    # These tests check the threshold engine with the extension's four per-sensor
    # rules (vibration +15 %), so the seed's baseline rule is switched off here.
    # The team's own rule set (T-13: vibration stays with VIB_BASELINE_30) is
    # tested in test_predictive.py and test_work_orders.py.
    with conn:
        conn.execute("UPDATE alert_rule SET is_active = 0 WHERE rule_type = 'baseline_deviation'")
    rules.ensure_extension_rules(conn)
    conn.close()
    migrate.migrate(path, scenarios=False, log=lambda *a, **k: None)     # derived sensor_day for the per-morning history


class SyntheticDb:
    tmp = db = None

    @classmethod
    def get(cls):
        if cls.db is None:
            cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
            path = Path(cls.tmp.name) / "thr.db"
            build_db(path)
            cls.db = path
        return cls.db


def ro(path):
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def sensors(conn, mid):
    return {s["metric"]: s for s in th.machine_thresholds(conn, mid, AS_OF)["sensors"]}


class SyntheticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = ro(SyntheticDb.get())

    def test_windows_counts_and_no_future_leakage(self):
        s = sensors(self.c, 1)
        for m in B:
            self.assertEqual(s[m]["baseline_readings"], 168)
            self.assertEqual(s[m]["recent_readings"], 24)
            self.assertEqual(s[m]["baseline_7d"], B[m])
            self.assertEqual(s[m]["recent_24h"], B[m])                 # the 999 rows after as_of are ignored
            self.assertEqual(s[m]["status"], "no_breach")
            self.assertEqual(s[m]["latest"]["ts"], AS_OF)
        w = th.windows(AS_OF)
        self.assertEqual((w["recent"]["from"], w["recent"]["to"]), ("2015-03-30 06:00:00", AS_OF))
        self.assertEqual((w["baseline"]["from"], w["baseline"]["to"]), ("2015-03-23 06:00:00", "2015-03-30 06:00:00"))

    def test_simultaneous_breaches_ties_and_task_kinds(self):
        d = th.machine_thresholds(self.c, 2, AS_OF)
        s = {x["metric"]: x for x in d["sensors"]}
        self.assertEqual(d["summary"]["breaches"], ["volt", "rotate", "vibration"])
        self.assertEqual(s["volt"]["status"], "breach_upper")            # exactly B x 1.08
        self.assertEqual(s["rotate"]["status"], "breach_lower")          # exactly B x 0.90
        self.assertAlmostEqual(s["rotate"]["lower_threshold"], 405.0)
        self.assertIsNone(s["rotate"]["upper_threshold"])                # no upper boundary for a lower rule
        self.assertAlmostEqual(s["vibration"]["upper_threshold"], 46.0)
        self.assertIsNone(s["vibration"]["lower_threshold"])
        self.assertAlmostEqual(s["vibration"]["beyond_boundary"], 2.0)
        self.assertAlmostEqual(s["vibration"]["deviation_pct"], 20.0)
        self.assertEqual(s["vibration"]["outcome"], "maintenance")       # error5 within 24 h
        self.assertEqual(s["volt"]["outcome"], "inspection")             # error1 was 32 h ago: outside the window
        self.assertEqual(s["rotate"]["outcome"], "inspection")
        self.assertEqual(s["pressure"]["outcome"], "none")
        self.assertIn("46.00", s["vibration"]["explanation"])
        self.assertIn("maintenance recommended", s["vibration"]["explanation"])

    def test_just_inside_the_boundaries(self):
        s = sensors(self.c, 3)
        self.assertEqual(s["vibration"]["status"], "no_breach")
        self.assertEqual(s["rotate"]["status"], "no_breach")
        self.assertLess(s["vibration"]["beyond_boundary"], 0)
        self.assertIn("not proof", s["vibration"]["explanation"])

    def test_recent_maintenance_suppresses_the_task_not_the_breach(self):
        d = th.machine_thresholds(self.c, 4, AS_OF)
        v = {x["metric"]: x for x in d["sensors"]}["vibration"]
        self.assertTrue(v["breached"])
        self.assertEqual(v["outcome"], "suppressed")
        self.assertTrue(d["baseline_disturbed"])
        tel = analytics.api_telemetry(self.c, 4, {"as_of": "2015-03-31", "period": "7d"})["stats"]["vibration"]
        self.assertTrue(tel["breached"])
        self.assertFalse(tel["task_raised"])
        self.assertTrue(tel["suppressed_by_maintenance"])

    def test_missing_recent_data_and_zero_baseline(self):
        s5 = sensors(self.c, 5)
        self.assertTrue(all(x["status"] == "insufficient_data" and x["recent_readings"] == 0 for x in s5.values()))
        self.assertTrue(all(x["latest"]["ts"] == "2015-03-30 06:00:00" for x in s5.values()))
        s6 = sensors(self.c, 6)
        self.assertEqual(s6["pressure"]["status"], "invalid_baseline")
        self.assertIsNone(s6["pressure"]["boundary"])
        self.assertEqual(s6["volt"]["status"], "no_breach")

    def test_agrees_with_original_detector(self):
        # Machine 2's two exact ties are excluded: the original percentage test may
        # land a rounding error short of an exact tie (documented; see thresholds.py).
        found = {(f["machine_id"], f["rule"]["metric"]) for f in predictive.detect(self.c, date(2015, 3, 31))}
        ours = set()
        for mid, *_ in MACHINES:
            for x in th.machine_thresholds(self.c, mid, AS_OF)["sensors"]:
                if x["outcome"] in ("maintenance", "inspection"):
                    ours.add((mid, x["metric"]))
        ties = {(2, "volt"), (2, "rotate")}
        self.assertEqual(found - ties, ours - ties)
        self.assertIn((2, "vibration"), found)
        self.assertNotIn((4, "vibration"), found)

    def test_per_morning_history_uses_only_data_known_then(self):
        tel = analytics.api_telemetry(self.c, 2, {"as_of": "2015-03-31", "period": "7d"})
        h = {x["ts"]: x for x in tel["threshold_history"]}
        self.assertEqual(max(h), AS_OF)                                   # nothing after as_of
        self.assertAlmostEqual(h[AS_OF]["vibration"]["boundary"], 46.0)
        self.assertTrue(h[AS_OF]["vibration"]["task"])
        prev = h["2015-03-30 06:00:00"]["vibration"]
        self.assertAlmostEqual(prev["recent"], 40.0)                     # the spike is not yet known the morning before
        self.assertFalse(prev["breached"])
        retro = analytics.api_telemetry(self.c, 2, {"as_of": "2015-03-31", "period": "7d", "retrospective": "1"})
        self.assertGreater(max(x["ts"] for x in retro["threshold_history"]), AS_OF)   # only when explicitly asked

    def test_invalid_machine(self):
        with self.assertRaises(NotFound):
            th.machine_thresholds(self.c, 999, AS_OF)

    def test_rule_configuration_changes_are_followed(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = Path(tmp) / "cfg.db"
            shutil.copy(SyntheticDb.get(), db)
            w = sqlite3.connect(db)
            w.execute("UPDATE alert_rule SET threshold = 25 WHERE metric = 'vibration'")
            w.execute("UPDATE alert_rule SET is_active = 0 WHERE metric = 'pressure'")
            w.commit()
            w.close()
            c = ro(db)
            s = sensors(c, 2)
            self.assertAlmostEqual(s["vibration"]["upper_threshold"], 50.0)   # 40 x 1.25
            self.assertFalse(s["vibration"]["breached"])                       # 48 < 50 now
            self.assertEqual(s["pressure"]["status"], "no_rule")
            self.assertEqual(analytics.api_telemetry(c, 2, {"as_of": "2015-03-31"})["stats"]["vibration"]["rule"]["threshold_value"],
                             s["vibration"]["upper_threshold"])
            c.close()

    def test_task_evidence_matches(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = Path(tmp) / "ev.db"
            shutil.copy(SyntheticDb.get(), db)
            c = sqlite3.connect(db)
            c.row_factory = sqlite3.Row
            predictive.generate(c, date(2015, 3, 31))
            rep = app.annotate_evidence(c, predictive.daily_report(c, date(2015, 3, 31)))
            vib = [t for t in rep["tasks"] if t["machine"]["machine_id"] == 2 and t["metric"] == "vibration"][0]
            self.assertEqual(vib["kind"], "maintenance")
            self.assertAlmostEqual(vib["evidence"]["boundary"], 46.0)
            self.assertAlmostEqual(vib["evidence"]["recent_24h"], 48.0)
            self.assertEqual(vib["evidence"]["baseline_7d"], 40.0)
            c.close()


class HttpThresholdTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db = Path(cls.tmp.name) / "http.db"
        shutil.copy(SyntheticDb.get(), cls.db)
        cls.saved = (app.DB_PATH, common.DB_PATH)
        app.DB_PATH = common.DB_PATH = cls.db
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        app.DB_PATH, common.DB_PATH = cls.saved
        cls.tmp.cleanup()

    def code(self, path):
        try:
            with urllib.request.urlopen(self.base + path) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, None

    def test_endpoint_status_codes_and_read_only(self):
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        s, d = self.code("/api/machines/2/thresholds?as_of=2015-03-31")
        self.assertEqual(s, 200)
        self.assertEqual(len(d["sensors"]), 4)
        self.assertEqual(d["rules_source"], th.SOURCE)
        self.assertEqual(self.code("/api/machines/999/thresholds?as_of=2015-03-31")[0], 404)
        self.assertEqual(self.code("/api/machines/abc/thresholds")[0], 404)
        self.assertEqual(self.code("/api/machines/2/thresholds?as_of=2015-13-40")[0], 400)
        self.assertEqual(self.code("/api/machines/2/thresholds?as_of=2015-03-31%27%20OR%201%3D1--")[0], 400)
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(), before)


@unittest.skipUnless(DEV_DB.is_file(), f"development database not found at {DEV_DB}")
class DevDbThresholdTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = ro(DEV_DB)

    def test_machine_17_demo_morning(self):
        s = sensors(self.c, 17)
        r, v = s["rotate"], s["vibration"]
        self.assertAlmostEqual(r["baseline_7d"], 453.893047, places=5)
        self.assertAlmostEqual(r["recent_24h"], 366.594186, places=5)
        self.assertAlmostEqual(r["deviation_pct"], -19.23, places=2)
        self.assertAlmostEqual(r["lower_threshold"], 408.503742, places=5)
        self.assertAlmostEqual(v["baseline_7d"], 39.313787, places=5)
        self.assertAlmostEqual(v["recent_24h"], 51.859121, places=5)
        self.assertAlmostEqual(v["deviation_pct"], 31.91, places=2)
        self.assertAlmostEqual(v["upper_threshold"], 51.107923, places=5)   # x 1.30 (T-13: VIB_BASELINE_30)
        self.assertLess(r["recent_24h"], r["lower_threshold"])
        self.assertGreater(v["recent_24h"], v["upper_threshold"])
        self.assertEqual((r["outcome"], v["outcome"]), ("maintenance", "maintenance"))
        self.assertEqual((r["baseline_readings"], r["recent_readings"]), (168, 24))
        tel = analytics.api_telemetry(self.c, 17, {"as_of": "2015-03-31", "period": "7d"})
        self.assertAlmostEqual(tel["stats"]["vibration"]["rule"]["threshold_value"], v["upper_threshold"], places=9)
        h = tel["threshold_history"][-1]
        self.assertEqual(h["ts"], AS_OF)
        self.assertAlmostEqual(h["vibration"]["boundary"], v["upper_threshold"], places=9)

    def test_every_machine_every_sensor_on_the_demo_morning(self):
        for mid in range(1, 101):
            for x in th.machine_thresholds(self.c, mid, AS_OF)["sensors"]:
                self.assertIn(x["status"], ("breach_upper", "breach_lower", "no_breach"), (mid, x["metric"]))
                self.assertEqual(x["recent_readings"], 24)
                self.assertEqual(x["baseline_readings"], 168)
                self.assertGreater(x["boundary"], 0)
                self.assertEqual(x["breached"], x["recent_24h"] >= x["boundary"] if x["direction"] == "upper"
                                 else x["recent_24h"] <= x["boundary"])

    def test_identical_to_original_detector_for_all_of_2015(self):
        """Every machine, every morning 2015-01-09 .. 2016-01-01: same (machine, sensor) tasks."""
        df = risk.drift_frame(self.c, "2015-01-09", "2016-01-01")["frame"]
        maint = {}
        for mid, ts, comp in self.c.execute("SELECT machine_id, ts, component_code FROM maintenance_event ORDER BY ts"):
            maint.setdefault(mid, []).append((ts, comp))
        day, last, mornings = date(2015, 1, 9), date(2016, 1, 1), 0
        rules = th.active_rules(self.c)
        hist = {mid: th.history(df, rules, maint, mid) for mid in range(1, 101)}
        while day <= last:
            found = {(f["machine_id"], f["rule"]["metric"]) for f in predictive.detect(self.c, day)}
            ts = predictive.as_of(day)
            ours = {(mid, m) for mid in range(1, 101) for h in hist[mid] if h["ts"] == ts
                    for m in ("volt", "rotate", "pressure", "vibration") if h[m]["task"]}
            self.assertEqual(found, ours, day)
            mornings += 1
            day += timedelta(days=1)
        self.assertEqual(mornings, 358)


if __name__ == "__main__":
    unittest.main()
