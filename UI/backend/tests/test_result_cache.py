"""
The result cache of the expensive public GETs (industrial.common.cached):
risk evaluation, OEE and the integrity check.

    python -m unittest discover -s UI/backend/tests -p test_result_cache.py -v
"""
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from industrial import common  # noqa: E402


class ResultCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = Path(self.tmp.name) / "cache.db"
        c = sqlite3.connect(self.db)
        c.execute("CREATE TABLE t (x)")
        c.commit()
        c.close()
        common._CACHE.clear()
        self.calls = 0

    def tearDown(self):
        common._CACHE.clear()
        self.tmp.cleanup()

    def compute(self):
        self.calls += 1
        time.sleep(0.2)
        return {"value": self.calls}

    def test_repeat_request_is_served_from_the_cache(self):
        a = common.cached("t1", ("x",), self.compute, self.db)
        b = common.cached("t1", ("x",), self.compute, self.db)
        self.assertEqual((a["cached"], b["cached"], self.calls), (False, True, 1))
        self.assertEqual(a["value"], b["value"])
        common.cached("t1", ("other",), self.compute, self.db)       # other arguments: own entry
        self.assertEqual(self.calls, 2)

    def test_simultaneous_identical_requests_compute_once(self):
        out = []
        threads = [threading.Thread(target=lambda: out.append(common.cached("t2", (), self.compute, self.db)))
                   for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(self.calls, 1)
        self.assertEqual(sum(not r["cached"] for r in out), 1)

    def test_a_committed_write_invalidates(self):
        common.cached("t3", (), self.compute, self.db)
        time.sleep(0.05)
        c = sqlite3.connect(self.db)
        c.execute("INSERT INTO t VALUES (1)")
        c.commit()
        c.close()
        r = common.cached("t3", (), self.compute, self.db)
        self.assertFalse(r["cached"])
        self.assertEqual(self.calls, 2)

    def test_errors_are_not_cached(self):
        def bad():
            self.calls += 1
            raise common.BadRequest("no")
        for _ in range(2):
            with self.assertRaises(common.BadRequest):
                common.cached("t4", (), bad, self.db)
        self.assertEqual(self.calls, 2)

    def test_size_is_bounded(self):
        for i in range(common.CACHE_MAX + 10):
            common.cached("t5", (i,), lambda: {"i": i}, self.db)
        self.assertLessEqual(len(common._CACHE), common.CACHE_MAX)


if __name__ == "__main__":
    unittest.main()
