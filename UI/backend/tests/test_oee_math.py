"""
OEE and reliability formulas (UI/backend/industrial/oee_math.py).

The reference fixture is the one from the development brief:
  480 min shift, 30 min break, 25 min setup, 45 min fault, 380 min run,
  342 parts, 9 rejects, ideal cycle 60 s
  -> planned 450 min, A 84.4444 %, P 90.0000 %, Q 97.3684 %, OEE 74.0000 %.

Run from the repository root:
    python -m unittest discover -s UI/backend/tests -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from industrial import oee_math as om  # noqa: E402
from industrial.oee_math import ProductionLine as L  # noqa: E402


class ReferenceFixture(unittest.TestCase):
    def setUp(self):
        # Times are derived from the intervals, not typed in: the shift is
        # 480 min; break 30, setup 25 and fault 45 leave 380 min of RUN.
        shift, brk, setup, fault = 480, 30, 25, 45
        self.run = shift - brk - setup - fault
        self.r = om.oee_from_minutes(shift, brk, self.run, total=342, reject=9, ideal_cycle_s=60)

    def test_run_time_is_380(self):
        self.assertEqual(self.run, 380)

    def test_planned_time(self):
        self.assertAlmostEqual(self.r.planned_s / 60, 450.0)

    def test_availability(self):
        self.assertAlmostEqual(round(self.r.availability * 100, 4), 84.4444)

    def test_performance(self):
        self.assertAlmostEqual(round(self.r.performance * 100, 4), 90.0000)

    def test_quality(self):
        self.assertAlmostEqual(round(self.r.quality * 100, 4), 97.3684)

    def test_oee(self):
        self.assertAlmostEqual(round(self.r.oee * 100, 4), 74.0000)
        self.assertAlmostEqual(self.r.oee, self.r.availability * self.r.performance * self.r.quality)

    def test_status_ok(self):
        self.assertEqual(self.r.status, "ok")
        self.assertEqual(self.r.issues, [])

    def test_good_count(self):
        self.assertEqual(self.r.good, 333)


class EdgeCases(unittest.TestCase):
    def test_performance_above_100_is_flagged_not_capped(self):
        r = om.compute_oee(3600, 0, 3600, [L(60, 70, 0)])   # 70 parts of 60 s in one hour
        self.assertAlmostEqual(r.performance, 70 / 60)
        self.assertGreater(r.oee, 1.0)                       # reported as calculated
        self.assertEqual(r.status, "suspect")
        self.assertIn("performance_above_100", [i["code"] for i in r.issues])

    def test_zero_planned_time(self):
        r = om.compute_oee(1800, 1800, 0, [])
        self.assertIsNone(r.availability)
        self.assertIsNone(r.oee)
        self.assertEqual(r.status, "unavailable")

    def test_zero_run_time(self):
        r = om.compute_oee(3600, 0, 0, [])
        self.assertEqual(r.availability, 0)
        self.assertIsNone(r.performance)
        self.assertIsNone(r.oee)

    def test_missing_ideal_cycle(self):
        r = om.compute_oee(3600, 0, 3000, [L(None, 10, 0)])
        self.assertIsNone(r.performance)
        self.assertEqual(r.status, "invalid")

    def test_missing_reject_count(self):
        r = om.compute_oee(3600, 0, 3000, [L(60, 40, None)])
        self.assertIsNone(r.quality)
        self.assertIn("missing_reject_count", [i["code"] for i in r.issues])

    def test_reject_exceeds_total(self):
        r = om.compute_oee(3600, 0, 3000, [L(60, 10, 12)])
        self.assertIsNone(r.quality)
        self.assertEqual(r.status, "invalid")

    def test_negative_input(self):
        r = om.compute_oee(3600, -1, 3000, [L(60, 10, 0)])
        self.assertEqual(r.status, "invalid")
        self.assertIsNone(r.oee)

    def test_run_exceeding_planned_is_flagged(self):
        r = om.compute_oee(3600, 600, 3300, [L(30, 50, 0)])
        self.assertIn("run_exceeds_planned", [i["code"] for i in r.issues])
        self.assertGreater(r.availability, 1.0)              # not capped

    def test_excluded_exceeding_scheduled(self):
        r = om.compute_oee(600, 900, 0, [])
        self.assertIn("excluded_exceeds_scheduled", [i["code"] for i in r.issues])

    def test_mixed_products_use_their_own_cycle_times(self):
        r = om.compute_oee(3600, 0, 3600, [L(30, 40, 0), L(120, 10, 1)])
        self.assertAlmostEqual(r.ideal_output_s, 30 * 40 + 120 * 10)
        self.assertAlmostEqual(r.performance, 2400 / 3600)
        self.assertAlmostEqual(r.quality, 49 / 50)


class Pooling(unittest.TestCase):
    def test_pooled_is_not_the_mean_of_percentages(self):
        a = (8 * 3600, 0, 8 * 3600, [L(60, 480, 0)])   # A 100 %
        b = (1 * 3600, 0, 0, [])                        # A 0 %, short
        pooled = om.pooled_oee([a, b])
        self.assertAlmostEqual(pooled.availability, 8 / 9)   # sum of run / sum of planned
        self.assertNotAlmostEqual(pooled.availability, 0.5)

    def test_pooled_counts_sum(self):
        p = om.pooled_oee([(3600, 0, 3600, [L(60, 50, 2)]), (3600, 0, 1800, [L(60, 25, 1)])])
        self.assertEqual(p.total, 75)
        self.assertEqual(p.reject, 3)
        self.assertAlmostEqual(p.availability, 5400 / 7200)


class Intervals(unittest.TestCase):
    def test_clip(self):
        self.assertEqual(om.clip(0, 10, 5, 20), 5)
        self.assertEqual(om.clip(0, 10, 10, 20), 0)
        self.assertEqual(om.clip(12, 18, 10, 20), 6)

    def test_union_length_merges_overlaps(self):
        self.assertEqual(om.union_length([(0, 10), (5, 15), (20, 25)]), 20)

    def test_find_overlaps(self):
        self.assertTrue(om.find_overlaps([(0, 10, "RUN"), (9, 12, "FAULT")]))
        self.assertFalse(om.find_overlaps([(0, 10, "RUN"), (10, 12, "FAULT")]))

    def test_durations_by_state_clips_to_window(self):
        d = om.durations_by_state([(0, 100, "RUN"), (100, 160, "FAULT"), (160, 300, "RUN")], 50, 200)
        self.assertEqual(d["RUN"], 50 + 40)
        self.assertEqual(d["FAULT"], 60)

    def test_restarts(self):
        self.assertEqual(om.count_restarts(["RUN", "FAULT", "RUN", "SETUP", "RUN", "BREAK", "RUN"]), 2)


class Reliability(unittest.TestCase):
    def test_mtbf(self):
        self.assertEqual(om.mtbf(1000 * 3600, 4), 250 * 3600)
        self.assertIsNone(om.mtbf(1000 * 3600, 0))          # not infinite

    def test_mttr_is_mean_active_repair(self):
        self.assertEqual(om.mttr([3600, 7200, None]), 5400)
        self.assertIsNone(om.mttr([]))

    def test_failure_rate(self):
        self.assertAlmostEqual(om.failure_rate_per_1000h(2, 500 * 3600), 4.0)

    def test_mean_elapsed_between_is_calendar_time(self):
        self.assertEqual(om.mean_elapsed_between([0, 100, 400]), 200)
        self.assertIsNone(om.mean_elapsed_between([5]))

    def test_operational_availability(self):
        self.assertAlmostEqual(om.operational_availability(90, 10), 0.9)
        self.assertIsNone(om.operational_availability(0, 0))


if __name__ == "__main__":
    unittest.main()
