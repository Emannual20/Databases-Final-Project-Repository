"""
Factory-floor status colours (story "What the user sees", P8 idea, Person 7).

The colour of every machine must agree with the check-in's own task
detection (Rayan's predictive.detect): red exactly when a breached sensor
has its matching error, yellow when there is a breach without one, never
green without data. Checked on the fixture and, if present, on the full
development database for all 100 machines over several mornings.
"""
import os
import sqlite3
import sys
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import predictive  # noqa: E402
from industrial import network  # noqa: E402
from test_industrial import Fixture  # noqa: E402

DEV_DB = Path(os.environ.get("MACHINEX_DEV_DB", Path(os.environ.get("LOCALAPPDATA", "")) / "MachineX" / "machinex-dev-v6.db"))


def expected(findings, machine_id):
    mine = [f for f in findings if f["machine_id"] == machine_id]
    if any(f["matching_errors"] for f in mine):
        return "maintenance"
    return "inspection" if mine else None


class FloorStatusTest(unittest.TestCase):
    def check(self, conn, days):
        ids = [r[0] for r in conn.execute("SELECT machine_id FROM machine ORDER BY machine_id")]
        seen = set()
        for day in days:
            findings = predictive.detect(conn, day)
            for mid in ids:
                st = network.machine_status(conn, mid, predictive.as_of(day))
                seen.add(st["status"])
                want = expected(findings, mid)
                if want:
                    self.assertEqual(st["status"], want, (day, mid, st))
                else:
                    self.assertIn(st["status"], ("normal", "repaired", "no_data", "partial_baseline"), (day, mid, st))
                if st["status"] == "normal":
                    self.assertEqual(st["unjudged"], [], (day, mid))
        return seen

    def test_fixture_agrees_with_check_in(self):
        conn = Fixture.get().connect()
        try:
            seen = self.check(conn, [date(2015, 3, 31), date(2015, 3, 15), date(2015, 1, 5)])
        finally:
            conn.close()
        self.assertIn("partial_baseline", seen)     # early January: fewer than 7 days of history, so not green

    @unittest.skipUnless(DEV_DB.exists(), "development database not present")
    def test_all_100_machines_agree_on_the_real_data(self):
        conn = sqlite3.connect(f"{DEV_DB.as_uri()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            seen = self.check(conn, [date(2015, 3, 31), date(2015, 6, 15), date(2015, 10, 1)])
        finally:
            conn.close()
        self.assertTrue({"normal", "inspection", "maintenance"} <= seen)

    def test_plant_status_route_covers_every_machine(self):
        conn = Fixture.get().connect()
        try:
            for (pid,) in conn.execute("SELECT DISTINCT plant_id FROM machine").fetchall():
                d = network.api_plant_status(conn, pid, "2015-03-31 06:00:00")
                n = conn.execute("SELECT COUNT(*) FROM machine WHERE plant_id = ?", (pid,)).fetchone()[0]
                self.assertEqual(len(d["machines"]), n)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
