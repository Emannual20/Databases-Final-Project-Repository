"""
The group's official queries inside the extended application (Person 7).

Checks that the forms come from MachineX-schema/queries.sql (not a copy),
use the Datasette interface's input checks, run with bound parameters on a
read-only connection, and are open to public visitors without letting them
run any other SQL. Runs on a temporary copy of the fixture database.
"""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from industrial import official_queries as oq  # noqa: E402
from test_industrial import Fixture  # noqa: E402
from test_work_orders import Server  # noqa: E402


def get(base, path, **params):
    q = urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(f"{base}{path}{'?' + q if q else ''}", timeout=60) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


class OfficialQueryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db = Path(cls.tmp.name) / "oq.db"
        shutil.copy(Fixture.get().db, cls.db)
        cls.server = Server(cls.db)
        cls.base = cls.server.base
        c = sqlite3.connect(cls.db)
        cls.first, cls.last = c.execute("SELECT MIN(ts), MAX(ts) FROM telemetry").fetchone()
        cls.machine = c.execute("SELECT MIN(machine_id) FROM machine").fetchone()[0]
        cls.plant = c.execute("SELECT city FROM plant ORDER BY plant_id LIMIT 1").fetchone()[0]
        c.close()

    @classmethod
    def tearDownClass(cls):
        cls.server.close()
        cls.tmp.cleanup()

    def run_q(self, name, **params):
        return get(self.base, "/api/official-queries/run", query=name, **params)

    def test_catalog_is_queries_sql(self):
        status, d = get(self.base, "/api/official-queries")
        self.assertEqual(status, 200)
        text = oq.QUERIES_FILE.read_text(encoding="utf-8")
        names = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.startswith("-- name:")]
        self.assertEqual([q["name"] for q in d["queries"]], names)
        q1 = next(q for q in d["queries"] if q["name"] == "q1_morning_risk_list")
        self.assertEqual([(p["name"], p["required"]) for p in q1["params"]], [("as_of", True), ("plant", False)])
        q8 = next(q for q in d["queries"] if q["name"] == "q8_supply_impact")
        self.assertTrue(q8["params"][0]["required"])
        self.assertIn(q1["sql"].strip()[:40], text)

    def test_every_query_runs_with_valid_input(self):
        _, d = get(self.base, "/api/official-queries")
        as_of = "2015-03-31 06:00:00"
        for q in d["queries"]:
            values = {"as_of": as_of, "plant": self.plant if q["name"] == "q8_supply_impact" else "",
                      "machine_id": str(self.machine)}
            status, r = self.run_q(q["name"], **{p["name"]: values[p["name"]] for p in q["params"]})
            self.assertEqual(status, 200, q["name"])
            self.assertTrue(r["ran"], (q["name"], r["problems"]))
            if not r["row_count"]:
                self.assertTrue(r["empty_message"], q["name"])

    def test_q1_empty_plant_means_all_plants(self):
        _, r = self.run_q("q1_morning_risk_list", as_of="2015-03-31 06:00:00", plant="")
        self.assertTrue(r["ran"])
        c = sqlite3.connect(self.db)
        sql = oq.queries()["q1_morning_risk_list"]["sql"]
        expect = c.execute(sql, {"as_of": "2015-03-31 06:00:00", "plant": ""}).fetchall()
        c.close()
        self.assertEqual([tuple(x) for x in r["rows"]], [tuple(x) for x in expect])

    def test_bad_inputs_are_explained_and_not_run(self):
        cases = [("q1_morning_risk_list", {"as_of": "31.03.2015", "plant": ""}, "as_of", "Invalid date format"),
                 ("q1_morning_risk_list", {"as_of": "2014-12-31 06:00:00", "plant": ""}, "as_of", "outside the period"),
                 ("q1_morning_risk_list", {"as_of": "2017-01-01 06:00:00", "plant": ""}, "as_of", "outside the period"),
                 ("q1_morning_risk_list", {"as_of": "2015-02-30 06:00:00", "plant": ""}, "as_of", "not a real calendar date"),
                 ("q1_morning_risk_list", {"as_of": "2015-03-31 06:00:00", "plant": "Unknown-Test-Plant"}, "plant",
                  "could not be found"),
                 ("q2_machine_history", {"machine_id": "999999", "as_of": "2015-03-31 06:00:00"}, "machine_id",
                  "No machine exists with ID 999999"),
                 ("q2_machine_history", {"machine_id": str(self.machine), "as_of": "31.03.2015"}, "as_of",
                  "Invalid date format"),
                 ("q8_supply_impact", {"plant": ""}, "plant", "Enter a plant")]
        for name, params, field, text in cases:
            status, r = self.run_q(name, **params)
            self.assertEqual(status, 200)
            self.assertFalse(r["ran"], (name, params))
            self.assertEqual(r["rows"], [])
            err = [p for p in r["problems"] if p["level"] == "error"]
            self.assertEqual(err[0]["field"], field, params)
            self.assertIn(text, err[0]["message"])

    def test_injection_is_a_value_not_sql(self):
        n = sqlite3.connect(self.db).execute("SELECT COUNT(*) FROM machine").fetchone()[0]
        _, r = self.run_q("q1_morning_risk_list", as_of="2015-03-31 06:00:00", plant="x' OR '1'='1")
        self.assertFalse(r["ran"])
        self.assertIn("could not be found", r["problems"][0]["message"])
        _, r = self.run_q("q2_machine_history", machine_id="17 OR 1=1", as_of="2015-03-31 06:00:00")
        self.assertFalse(r["ran"])
        _, r = self.run_q("q4_errors_before_failure", sql="DELETE FROM machine")      # extra parameters are ignored
        self.assertTrue(r["ran"])
        self.assertEqual(sqlite3.connect(self.db).execute("SELECT COUNT(*) FROM machine").fetchone()[0], n)

    def test_unknown_query_and_no_writes(self):
        status, r = self.run_q("drop_everything")
        self.assertEqual(status, 400)
        before = self.db.stat().st_mtime_ns
        for name in ("q1_morning_risk_list", "q5_open_work_orders_aging", "q10_quarantine_report"):
            self.run_q(name, as_of="2015-03-31 06:00:00", plant="")
        self.assertEqual(self.db.stat().st_mtime_ns, before)

    def test_routes_are_read_only_routes(self):
        import app
        for method, pattern, _h, write, *_ in app.ROUTES:
            if "official-queries" in pattern.pattern:
                self.assertEqual((method, write), ("GET", False))


if __name__ == "__main__":
    unittest.main()
