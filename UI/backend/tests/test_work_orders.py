"""
Work orders in the extended application (Person 7, T-18/T-27).

Runs against temporary copies of the fixture database: migration 006 is
applied to a copy, the API is driven over HTTP like the browser, and the
database is read back from a second connection. Nothing touches a real
deployment.
"""
import json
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
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(HERE))

import app  # noqa: E402
import auth  # noqa: E402
import adminsession  # noqa: E402
from industrial import common, migrate, work_orders  # noqa: E402
from test_industrial import Fixture  # noqa: E402

OFFICIAL_SQL = BACKEND.parents[1] / "MachineX-schema" / "work_orders.sql"
MIGRATION = BACKEND.parents[1] / "MachineX-schema" / "migrations" / "006_work_order_transitions.sql"


class Server:
    def __init__(self, db: Path):
        self.saved = (app.DB_PATH, common.DB_PATH, auth.AUTH_DB)
        app.DB_PATH = common.DB_PATH = db
        auth.AUTH_DB = None

        class Quiet(app.Handler):
            def log_message(self, *a):
                pass

            def log_error(self, *a):
                pass
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
        app.DB_PATH, common.DB_PATH, auth.AUTH_DB = self.saved


def call(base, path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method="POST" if body is not None else "GET",
                                 headers=headers or ({"Content-Type": "application/json", "Origin": base}
                                                     if body is not None else {}))
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


class WorkOrderApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = Fixture.get()
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db = Path(cls.tmp.name) / "wo.db"
        shutil.copy(f.db, cls.db)
        cls.migration = migrate.migrate_v6(cls.db, log=lambda *a: None)
        c = sqlite3.connect(cls.db)
        cls.first_ts = c.execute("SELECT MIN(ts) FROM telemetry").fetchone()[0]
        # a machine, a technician who covers its plant and one who does not
        cls.machine, cls.tech_ok = c.execute("""
            SELECT m.machine_id, a.technician_id FROM machine m
            JOIN technician_assignment a ON a.plant_id = m.plant_id
            JOIN technician t ON t.technician_id = a.technician_id AND t.is_active = 1
            ORDER BY m.machine_id, a.technician_id LIMIT 1""").fetchone()
        cls.tech_bad = c.execute("""
            SELECT t.technician_id FROM technician t WHERE t.is_active = 1 AND t.technician_id NOT IN (
              SELECT a.technician_id FROM technician_assignment a JOIN machine m ON m.plant_id = a.plant_id
              WHERE m.machine_id = ?) ORDER BY 1 LIMIT 1""", (cls.machine,)).fetchone()[0]
        c.close()
        cls.server = Server(cls.db)
        cls.base = cls.server.base
        cls.admin = adminsession.admin_headers(cls.base)

    @classmethod
    def tearDownClass(cls):
        cls.server.close()
        cls.tmp.cleanup()

    def ts(self, hours):
        from datetime import datetime, timedelta
        return (datetime.strptime(self.first_ts, "%Y-%m-%d %H:%M:%S") + timedelta(days=60, hours=hours)
                ).strftime("%Y-%m-%d %H:%M:%S")

    def create(self, **extra):
        body = {"machine_id": self.machine, "title": "Inspect spindle vibration", "requested_ts": self.ts(0), **extra}
        return call(self.base, "/api/work-orders", body, self.admin)

    def row(self, wid):
        c = sqlite3.connect(self.db)
        try:
            return c.execute("SELECT status, technician_id, planned_ts, started_ts, completed_ts, closed_ts, "
                             "technician_note FROM work_order WHERE work_order_id = ?", (wid,)).fetchone()
        finally:
            c.close()

    def count(self):
        c = sqlite3.connect(self.db)
        try:
            return c.execute("SELECT COUNT(*) FROM work_order").fetchone()[0]
        finally:
            c.close()

    def move(self, wid, **body):
        return call(self.base, f"/api/work-orders/{wid}/status", body, self.admin)

    # ---- migration ------------------------------------------------------
    def test_migration_adds_only_the_trigger_verbatim(self):
        self.assertEqual(self.migration["tables_changed"], [])
        self.assertTrue(self.migration["trigger_installed"])
        self.assertEqual(self.migration["user_version"], 6)
        c = sqlite3.connect(self.db)
        live = c.execute("SELECT sql FROM sqlite_master WHERE name = ?", (work_orders.STATUS_TRIGGER,)).fetchone()[0]
        c.close()
        text = MIGRATION.read_text(encoding="utf-8")
        self.assertIn(live, text)                     # stored exactly as written in 006
        self.assertEqual(migrate.migrate_v6(self.db, log=lambda *a: None).get("skipped"), True)

    def test_statements_are_the_official_file(self):
        self.assertEqual(set(work_orders.SQL), {
            "wo1_work_orders", "wo2_work_order", "wo3_eligible_technicians", "wo_technician_covers",
            "wo_machine_alerts", "wo_create", "wo_set_planned", "wo_set_in_progress", "wo_set_waiting_parts",
            "wo_set_done", "wo_set_closed", "wo_set_status_only"})
        self.assertIn("'requested'", work_orders.SQL["wo_create"])

    # ---- public read-only -----------------------------------------------
    def test_public_can_read_but_not_write(self):
        status, data = call(self.base, "/api/work-orders")
        self.assertEqual(status, 200)
        self.assertTrue(data["trigger_installed"])
        n = self.count()
        for path, body in (("/api/work-orders", {"machine_id": self.machine, "title": "x", "requested_ts": self.ts(0)}),
                           ("/api/work-orders/1/status", {"status": "planned"})):
            status, data = call(self.base, path, body)
            self.assertEqual(status, 401, path)
            self.assertEqual(data["code"], "auth_required")
        self.assertEqual(self.count(), n)

    def test_signed_in_without_csrf_is_refused(self):
        headers = {k: v for k, v in self.admin.items() if k != "X-CSRF-Token"}
        n = self.count()
        status, data = call(self.base, "/api/work-orders",
                            {"machine_id": self.machine, "title": "x", "requested_ts": self.ts(0)}, headers)
        self.assertEqual(status, 403)
        self.assertEqual(self.count(), n)

    # ---- workflow -------------------------------------------------------
    def test_full_path_and_the_trigger_refusal(self):
        status, data = self.create(technician_id=self.tech_ok)
        self.assertEqual(status, 200, data)
        wid = data["work_order_id"]
        self.assertEqual(self.row(wid)[0], "requested")
        status, d = call(self.base, f"/api/work-orders/{wid}")
        self.assertEqual((status, d["allowed"]), (200, ["planned"]))
        self.assertIn("closed", d["refused"])

        status, data = self.move(wid, status="closed", event_ts=self.ts(1))
        self.assertEqual(status, 409)
        self.assertEqual(data["db_message"], "illegal status change: requested -> closed")
        self.assertIn("preceding status", data["explanation"])
        self.assertEqual(self.row(wid)[0], "requested")

        for st, body in (("planned", {"technician_id": self.tech_ok, "event_ts": self.ts(1)}),
                         ("in_progress", {"event_ts": self.ts(2)}), ("waiting_parts", {}),
                         ("in_progress", {"event_ts": self.ts(4)})):
            status, data = self.move(wid, status=st, **body)
            self.assertEqual(status, 200, (st, data))
        self.assertEqual(self.row(wid)[3], self.ts(2))          # first start kept

        status, data = self.move(wid, status="done", event_ts=self.ts(5), technician_note="  ")
        self.assertEqual(status, 409)
        self.assertTrue(data["db_message"].startswith("CHECK constraint failed"))
        self.assertEqual(self.row(wid)[0], "in_progress")

        self.assertEqual(self.move(wid, status="done", event_ts=self.ts(5), technician_note="Bearing replaced")[0], 200)
        self.assertEqual(self.move(wid, status="closed", event_ts=self.ts(6))[0], 200)
        self.assertEqual(self.row(wid), ("closed", self.tech_ok, self.ts(1), self.ts(2), self.ts(5), self.ts(6),
                                         "Bearing replaced"))
        status, d = call(self.base, f"/api/work-orders/{wid}")
        self.assertEqual(d["allowed"], [])

    def test_check_refuses_time_before_request(self):
        wid = self.create()[1]["work_order_id"]
        status, data = self.move(wid, status="planned", technician_id=self.tech_ok, event_ts=self.ts(-5))
        self.assertEqual(status, 409)
        self.assertIn("planned_ts", data["db_message"])
        self.assertEqual(self.row(wid)[0], "requested")

    def test_q7_coverage_on_create_and_on_planning(self):
        n = self.count()
        status, data = self.create(technician_id=self.tech_bad)
        self.assertEqual(status, 400)
        self.assertIn("does not cover", data["error"])
        self.assertEqual(self.count(), n)
        wid = self.create()[1]["work_order_id"]
        status, data = self.move(wid, status="planned", technician_id=self.tech_bad, event_ts=self.ts(1))
        self.assertEqual(status, 400)
        self.assertIn("does not cover", data["error"])
        self.assertEqual(self.row(wid)[0], "requested")
        _, form = call(self.base, f"/api/work-orders/form?machine_id={self.machine}")
        ids = {t["technician_id"] for t in form["technicians"]}
        self.assertIn(self.tech_ok, ids)
        self.assertNotIn(self.tech_bad, ids)

    def test_bad_input_saves_nothing(self):
        n = self.count()
        cases = [({"title": ""}, "title"), ({"requested_ts": "31.03.2015"}, "requested_ts"),
                 ({"requested_ts": "2015-02-30 06:00:00"}, "requested_ts"),
                 ({"requested_ts": "2014-12-31 06:00:00"}, "requested_ts"),
                 ({"machine_id": 999999}, "machine_id"), ({"machine_id": "17 OR 1=1"}, "machine_id"),
                 ({"technician_id": 999}, "technician_id"), ({"request_source": "alert"}, "alert_id")]
        for extra, field in cases:
            status, data = self.create(**extra)
            self.assertEqual(status, 400, (extra, data))
            self.assertEqual(data["field"], field, extra)
        self.assertEqual(self.count(), n)
        status, data = self.create(request_source="alert", alert_id=99999999)
        self.assertEqual(status, 409)
        self.assertTrue(data["db_message"].startswith("FOREIGN KEY"))
        self.assertEqual(self.count(), n)

    def test_injection_text_is_stored_as_text(self):
        title = "x'); DROP TABLE work_order; --"
        wid = self.create(title=title)[1]["work_order_id"]
        c = sqlite3.connect(self.db)
        self.assertEqual(c.execute("SELECT title FROM work_order WHERE work_order_id = ?", (wid,)).fetchone()[0], title)
        c.close()
        self.assertEqual(call(self.base, "/api/work-orders?status=requested%27%20OR%20%271%27%3D%271")[0], 400)

    def test_unknown_machine_and_work_order_are_named(self):
        status, data = call(self.base, "/api/work-orders/form?machine_id=999999")
        self.assertEqual(status, 404)
        self.assertIn("No machine exists with ID 999999", data["error"])
        status, data = call(self.base, "/api/work-orders/987654")
        self.assertEqual(status, 404)

    def test_writes_are_in_the_audit_log(self):
        wid = self.create()[1]["work_order_id"]
        self.move(wid, status="closed", event_ts=self.ts(1))
        a = sqlite3.connect(auth.db_path())
        got = a.execute("SELECT action, entity, entity_id, result, detail FROM audit_log "
                        "WHERE entity = 'work_order' AND entity_id = ? ORDER BY 1", (str(wid),)).fetchall()
        a.close()
        self.assertEqual(got[0][:4], ("work_order_created", "work_order", str(wid), "ok"))
        self.assertEqual(got[1][0], "work_order_status_changed")
        self.assertTrue(got[1][3].startswith("error"))
        self.assertIn("illegal status change", got[1][4])

    def test_get_never_writes(self):
        wid = self.create()[1]["work_order_id"]
        before = (self.db.stat().st_mtime_ns, self.count())
        for p in ("/api/work-orders", f"/api/work-orders/{wid}", f"/api/work-orders/form?machine_id={self.machine}"):
            self.assertEqual(call(self.base, p)[0], 200)
        self.assertEqual((self.db.stat().st_mtime_ns, self.count()), before)


class WithoutTriggerTest(unittest.TestCase):
    """A v5 database without migration 006 shows work orders but refuses changes."""

    @classmethod
    def setUpClass(cls):
        f = Fixture.get()
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db = Path(cls.tmp.name) / "v5.db"
        shutil.copy(f.db, cls.db)
        c = sqlite3.connect(cls.db)                    # a database built before Person 5's T-14
        c.execute(f"DROP TRIGGER IF EXISTS {work_orders.STATUS_TRIGGER}")
        c.commit()
        c.close()
        cls.server = Server(cls.db)
        cls.admin = adminsession.admin_headers(cls.server.base)

    @classmethod
    def tearDownClass(cls):
        cls.server.close()
        cls.tmp.cleanup()

    def test_refuses_writes_and_says_why(self):
        base = self.server.base
        self.assertFalse(call(base, "/api/work-orders")[1]["trigger_installed"])
        status, data = call(base, "/api/work-orders",
                            {"machine_id": 1, "title": "x", "requested_ts": "2015-03-31 06:00:00"}, self.admin)
        self.assertEqual(status, 400)
        self.assertIn("migration 006", data["error"])
        c = sqlite3.connect(self.db)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM work_order").fetchone()[0], 0)
        c.close()


class ExtensionRulesTest(unittest.TestCase):
    """A database built from Person 5's branch already has a baseline_deviation
    rule; the extension's rules are added by rule_code only for sensors the team's
    rules do not cover (T-13: VIB_BASELINE_30 keeps vibration), nothing else changes."""

    def test_missing_rules_added_by_code_and_existing_rows_kept(self):
        f = Fixture.get()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = Path(tmp) / "rules.db"
            shutil.copy(f.db, db)
            c = sqlite3.connect(db)
            with c:
                c.execute("DELETE FROM alert_rule")
                c.execute("""INSERT INTO alert_rule (rule_code, description, rule_type, metric, operator, threshold, severity)
                             VALUES ('VIB_BASELINE_30', 'P5 seed', 'baseline_deviation', 'vibration', '>', 30.0, 'critical')""")
            self.assertEqual(app.predictive.ensure_rules(c), 0)      # Rayan's helper sees a rule and adds none
            self.assertEqual(app.ensure_extension_rules(c), 3)
            self.assertEqual(app.ensure_extension_rules(c), 0)
            codes = [r[0] for r in c.execute("SELECT rule_code FROM alert_rule ORDER BY alert_rule_id")]
            c.close()
            self.assertEqual(codes, ["VIB_BASELINE_30", "VOLT_DRIFT", "ROTATE_DROP", "PRESSURE_DRIFT"])


if __name__ == "__main__":
    unittest.main()
