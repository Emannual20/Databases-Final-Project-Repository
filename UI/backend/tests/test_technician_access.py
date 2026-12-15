"""
Technician sign-in and the personal daily check-in (group feedback, local proposal).

Runs on temporary copies of the fixture database (migration 006 applied) and
a temporary auth database. Work is assigned through the real HTTP API as an
administrator, then three technicians are checked over HTTP like the browser:

  A  Petra Lange   two work orders (one from a check-in alert) and one inspection plan
  B  Thomas Huber  one work order on another plant
  C  Anna Schulte  nothing assigned (the empty check-in must stay empty)

Covers: public access refused, own tasks only, other technicians' ids refused
(403, also for work orders), admin-only routes refused for technicians,
legal and illegal status moves, CSRF, the historical date rules (no future
records), suggestions never shown as assignments, inactive technicians,
session expiry, logout, the auth database migration and bound parameters.
"""
import json
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(HERE))

import app  # noqa: E402
import auth  # noqa: E402
import adminsession  # noqa: E402
import predictive  # noqa: E402
from industrial import migrate, technician_tasks  # noqa: E402
from test_industrial import Fixture  # noqa: E402
from test_work_orders import Server  # noqa: E402

DAY = "2015-03-31"
PW = "correct-horse-battery-9"
A, B, C = 7, 6, 3                     # Petra Lange (plants 1-4), Thomas Huber (5), Anna Schulte (1: no machine)


class Client:
    """A browser-like session: cookie, CSRF token, same-origin JSON POSTs."""

    def __init__(self, base):
        self.base, self.cookie, self.csrf = base, None, None

    def call(self, path, body=None, csrf=True, origin=True):
        h = {}
        if body is not None:
            h["Content-Type"] = "application/json"
            if origin:
                h["Origin"] = self.base
            if csrf and self.csrf:
                h["X-CSRF-Token"] = self.csrf
        if self.cookie:
            h["Cookie"] = f"{auth.COOKIE}={self.cookie}"
        req = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(),
                                     method="GET" if body is None else "POST", headers=h)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def login(self, user, password=PW):
        status, body, token, _ = adminsession.login(self.base, user, password)
        if status == 200:
            self.cookie, self.csrf = token, body["csrf_token"]
        return status, body

    def checkin(self, day=DAY, **q):
        qs = "&".join([f"date={day}"] + [f"{k}={v}" for k, v in q.items()])
        return self.call(f"/api/technician/check-in?{qs}")


class TechnicianAccessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = Fixture.get()
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db = Path(cls.tmp.name) / "tech.db"
        shutil.copy(f.db, cls.db)
        migrate.migrate_v6(cls.db, log=lambda *a: None)
        c = sqlite3.connect(cls.db)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        predictive.generate(c, predictive.parse_day(DAY))          # the 06:00 check-in records its alert(s)
        cls.alert = c.execute("SELECT alert_id, machine_id FROM alert WHERE telemetry_id IS NULL ORDER BY alert_id").fetchone()
        cls.suggested = [t["technician"]["name"] for t in predictive.daily_report(c, predictive.parse_day(DAY))["tasks"]
                         if t["technician"]]
        c.close()
        cls.server = Server(cls.db)
        cls.base = cls.server.base
        cls.admin = Client(cls.base)
        assert cls.admin.login("owner", adminsession.create_admin("owner"))[0] == 200
        for user, tid in (("petra", A), ("thomas", B), ("anna", C)):
            auth.set_technician_account(user, PW, tid)
        # Assignments, created like the browser does (Q7 is checked by the server).
        cls.wo_alert = cls.create_wo(cls.alert["machine_id"], A, alert_id=cls.alert["alert_id"], title="From the check-in alert")
        cls.wo_a2 = cls.create_wo(4, A, title="Operator report on Hydraulic Fixture 1")
        cls.wo_b = cls.create_wo(5, B, title="Thomas's job in Frankfurt")
        for wid, tid in ((cls.wo_alert, A), (cls.wo_a2, A), (cls.wo_b, B)):
            s, r = cls.admin.call(f"/api/work-orders/{wid}/status", {"status": "planned", "event_ts": f"{DAY} 06:00:00",
                                                                      "technician_id": tid})
            assert s == 200, r
        s, r = cls.admin.call("/api/maintenance/plans", {"machine_id": 2, "technician_id": A, "plan_type": "inspection",
                                                         "component_code": "comp4", "title": "Inspect spindle",
                                                         "planned_start": f"{DAY} 08:00:00", "planned_end": f"{DAY} 09:00:00"})
        assert s == 200, r
        cls.plan_a = r["plan_id"]

    @classmethod
    def create_wo(cls, machine_id, technician_id, alert_id=None, title="job", requested=f"{DAY} 06:00:00"):
        s, r = cls.admin.call("/api/work-orders", {"machine_id": machine_id, "title": title, "technician_id": technician_id,
                                                   "request_source": "alert" if alert_id else "operator_report",
                                                   "alert_id": alert_id, "requested_ts": requested})
        assert s == 200, r
        return r["work_order_id"]

    @classmethod
    def tearDownClass(cls):
        cls.server.close()
        cls.tmp.cleanup()

    def setUp(self):
        a = sqlite3.connect(auth.db_path())
        with a:
            a.execute("DELETE FROM login_attempt")
        a.close()

    def db_row(self, sql, params=()):
        c = sqlite3.connect(self.db)
        try:
            return c.execute(sql, params).fetchone()
        finally:
            c.close()

    # ---- public reader ------------------------------------------------------------
    def test_01_public_cannot_reach_personal_tasks(self):
        anon = Client(self.base)
        self.assertEqual(anon.checkin()[0], 401)
        self.assertEqual(anon.checkin(technician_id=A)[0], 401)
        self.assertEqual(anon.call(f"/api/technician/workload?date={DAY}")[0], 401)
        self.assertEqual(anon.call(f"/api/work-orders/{self.wo_b}/status", {"status": "in_progress",
                                                                             "event_ts": f"{DAY} 07:00:00"})[0], 401)
        self.assertEqual(anon.call("/api/auth/session"), (200, {"authenticated": False, "mode": "public"}))

    # ---- identity -----------------------------------------------------------------
    def test_02_session_is_bound_to_the_technician_row(self):
        c = Client(self.base)
        status, body = c.login("petra")
        self.assertEqual(status, 200)
        self.assertEqual((body["role"], body["technician"]["technician_id"], body["technician"]["full_name"]),
                         ("technician", A, "Petra Lange"))
        s, sess = c.call("/api/auth/session")
        self.assertEqual((sess["role"], sess["technician"]["technician_id"]), ("technician", A))
        self.assertNotIn("password", json.dumps(sess))

    def test_03_technician_a_sees_exactly_their_assigned_work(self):
        c = Client(self.base)
        c.login("petra")
        s, d = c.checkin()
        self.assertEqual(s, 200, d)
        self.assertEqual(sorted(t["task_key"] for t in d["tasks"]),
                         sorted([f"wo-{self.wo_alert}", f"wo-{self.wo_a2}", f"plan-{self.plan_a}"]))
        self.assertTrue(all(t["technician"]["technician_id"] == A for t in d["tasks"]))
        self.assertEqual(d["counts"]["tasks"], 3)
        self.assertEqual(d["counts"]["inspection"] + d["counts"]["maintenance"], 3)
        wo = next(t for t in d["tasks"] if t["task_key"] == f"wo-{self.wo_alert}")
        self.assertEqual(wo["alert"]["alert_id"], self.alert["alert_id"])
        self.assertEqual(wo["alert"]["origin"], "checkin")
        self.assertIn(wo["category"], ("maintenance", "inspection"))
        self.assertEqual(wo["links"]["work_order"], f"#/work-orders/{self.wo_alert}")
        self.assertEqual(wo["links"]["machine"], f"#/machine/{self.alert['machine_id']}")
        self.assertIsNotNone(wo["alert"]["evidence"])                       # baseline, 24 h average, threshold
        plan = next(t for t in d["tasks"] if t["task_type"] == "maintenance_plan")
        self.assertEqual((plan["category"], plan["plan"]["plan_type"]), ("inspection", "inspection"))
        op = next(t for t in d["tasks"] if t["task_key"] == f"wo-{self.wo_a2}")
        self.assertEqual((op["category"], op["alert"]), ("maintenance", None))   # operator report: no alert invented

    def test_04_technician_b_sees_only_their_own(self):
        c = Client(self.base)
        c.login("thomas")
        s, d = c.checkin()
        self.assertEqual([t["task_key"] for t in d["tasks"]], [f"wo-{self.wo_b}"])

    def test_05_technician_c_with_no_work_gets_no_fallback(self):
        c = Client(self.base)
        c.login("anna")
        s, d = c.checkin()
        self.assertEqual((s, d["tasks"], d["counts"]["tasks"]), (200, [], 0))

    def test_06_other_technicians_ids_are_refused(self):
        c = Client(self.base)
        c.login("thomas")
        for other in (A, C, 999999):
            self.assertEqual(c.checkin(technician_id=other)[0], 403, other)
        self.assertEqual(c.checkin(technician_id=B)[0], 200)
        for bad in ("abc", "1%20OR%201=1", "-1", "7;DROP%20TABLE%20work_order"):
            self.assertEqual(c.checkin(technician_id=bad)[0], 400, bad)
        self.assertEqual(c.checkin(day="2015-02-30")[0], 400)
        self.assertEqual(c.checkin(day="'%20OR%201=1--")[0], 400)
        self.assertEqual(self.db_row("SELECT COUNT(*) FROM work_order")[0], 3)

    def test_07_admin_only_routes_refuse_technicians(self):
        c = Client(self.base)
        c.login("petra")
        self.assertEqual(c.call(f"/api/technician/workload?date={DAY}")[0], 403)
        self.assertEqual(c.call("/api/auth/audit")[0], 403)
        n = self.db_row("SELECT COUNT(*) FROM work_order")[0]
        for path, body in [("/api/work-orders", {"machine_id": 1, "title": "x", "requested_ts": f"{DAY} 06:00:00"}),
                           ("/api/daily-report/generate", {"date": DAY}),
                           (f"/api/tasks/{self.alert['alert_id']}/inspected", {"inspected": True, "date": DAY}),
                           ("/api/maintenance/plans", {"machine_id": 1, "plan_type": "inspection", "title": "x",
                                                       "planned_start": f"{DAY} 12:00:00", "planned_end": f"{DAY} 13:00:00"}),
                           (f"/api/maintenance/plans/{self.plan_a}", {"status": "cancelled"}),
                           ("/api/scenarios/generate", {"name": "x", "start": "2015-03-01", "days": 1}),
                           (f"/api/alerts/{self.alert['alert_id']}/status", {"status": "resolved", "at": f"{DAY} 07:00:00"})]:
            with self.subTest(path=path):
                self.assertEqual(c.call(path, body)[0], 403)
        self.assertEqual(self.db_row("SELECT COUNT(*) FROM work_order")[0], n)
        self.assertEqual(self.db_row("SELECT status FROM maintenance_plan WHERE plan_id = ?", (self.plan_a,))[0], "planned")

    # ---- work-order moves ------------------------------------------------------------
    def test_10_own_work_order_legal_and_illegal_moves(self):
        wid = self.create_wo(4, A, title="Moves test")                       # requested, assigned to A
        c = Client(self.base)
        c.login("petra")
        # requested -> in_progress: the trigger refuses it with its own message
        s, r = c.call(f"/api/work-orders/{wid}/status", {"status": "in_progress", "event_ts": f"{DAY} 07:00:00"})
        self.assertEqual(s, 409, r)
        self.assertTrue(r["db_message"].startswith("illegal status change"), r)
        # requested -> planned (to herself) -> in_progress -> waiting_parts -> in_progress
        for target in ("planned", "in_progress", "waiting_parts", "in_progress"):
            s, r = c.call(f"/api/work-orders/{wid}/status", {"status": target, "event_ts": f"{DAY} 07:00:00"})
            self.assertEqual(s, 200, (target, r))
        # done without a note: the CHECK constraint refuses it
        s, r = c.call(f"/api/work-orders/{wid}/status", {"status": "done", "event_ts": f"{DAY} 08:00:00"})
        self.assertEqual(s, 409, r)
        self.assertIn("CHECK constraint failed", r["db_message"])
        s, r = c.call(f"/api/work-orders/{wid}/status", {"status": "done", "event_ts": f"{DAY} 08:00:00",
                                                         "technician_note": "Replaced comp4, vibration normal."})
        self.assertEqual(s, 200, r)
        # closing is the administrator's sign-off
        s, r = c.call(f"/api/work-orders/{wid}/status", {"status": "closed", "event_ts": f"{DAY} 09:00:00"})
        self.assertEqual(s, 403, r)
        self.assertEqual(self.db_row("SELECT status FROM work_order WHERE work_order_id = ?", (wid,))[0], "done")
        s, r = self.admin.call(f"/api/work-orders/{wid}/status", {"status": "closed", "event_ts": f"{DAY} 09:00:00"})
        self.assertEqual(s, 200, r)

    def test_11_another_technicians_work_order_cannot_be_changed(self):
        c = Client(self.base)
        c.login("thomas")
        before = self.db_row("SELECT * FROM work_order WHERE work_order_id = ?", (self.wo_alert,))
        for body in ({"status": "in_progress", "event_ts": f"{DAY} 07:00:00"},
                     {"status": "planned", "event_ts": f"{DAY} 07:00:00", "technician_id": B}):
            s, r = c.call(f"/api/work-orders/{self.wo_alert}/status", body)
            self.assertEqual(s, 403, r)
        self.assertEqual(c.call("/api/work-orders/999999/status", {"status": "in_progress"})[0], 403)   # no probing
        self.assertEqual(self.db_row("SELECT * FROM work_order WHERE work_order_id = ?", (self.wo_alert,)), before)

    def test_12_a_technician_cannot_reassign(self):
        wid = self.create_wo(1, A, title="Reassign test")
        c = Client(self.base)
        c.login("petra")
        s, r = c.call(f"/api/work-orders/{wid}/status", {"status": "planned", "event_ts": f"{DAY} 07:00:00",
                                                         "technician_id": 1})
        self.assertEqual(s, 403, r)
        self.assertEqual(self.db_row("SELECT technician_id, status FROM work_order WHERE work_order_id = ?", (wid,)),
                         (A, "requested"))

    def test_13_csrf_and_origin_still_required(self):
        c = Client(self.base)
        c.login("petra")
        s, r = c.call(f"/api/work-orders/{self.wo_a2}/status", {"status": "in_progress", "event_ts": f"{DAY} 07:00:00"},
                      csrf=False)
        self.assertEqual((s, r.get("code")), (403, "csrf"))
        self.assertEqual(c.call(f"/api/work-orders/{self.wo_a2}/status", {"status": "in_progress"}, origin=False)[0], 403)
        self.assertEqual(self.db_row("SELECT status FROM work_order WHERE work_order_id = ?", (self.wo_a2,))[0], "planned")

    def test_14_writes_are_audited_with_the_technician_name(self):
        c = Client(self.base)
        c.login("thomas")
        c.call(f"/api/work-orders/{self.wo_alert}/status", {"status": "in_progress", "event_ts": f"{DAY} 07:00:00"})
        rows = [r for r in auth.recent_audit(50) if r["actor"] == "thomas" and r["action"] == "work_order_status_changed"]
        self.assertTrue(rows)
        self.assertTrue(rows[0]["result"].startswith("error 403"))

    # ---- history ------------------------------------------------------------------------
    def test_20_no_future_records(self):
        c = Client(self.base)
        c.login("petra")
        self.assertEqual(c.checkin(day="2015-03-30")[1]["tasks"], [])      # requested on the 31st
        later = self.create_wo(1, A, title="Requested later", requested="2015-04-02 06:00:00")
        keys = [t["task_key"] for t in c.checkin(day="2015-04-01")[1]["tasks"]]
        self.assertNotIn(f"wo-{later}", keys)
        self.assertIn(f"wo-{later}", [t["task_key"] for t in c.checkin(day="2015-04-02")[1]["tasks"]])
        # the plan of the 31st is a plan of that day only
        self.assertNotIn(f"plan-{self.plan_a}", [t["task_key"] for t in c.checkin(day="2015-04-01")[1]["tasks"]])

    def test_21_status_on_the_morning_is_rebuilt_from_timestamps(self):
        wid = self.create_wo(2, A, title="History test", requested="2015-04-01 06:00:00")
        for target, ts in (("planned", "2015-04-01 07:00:00"), ("in_progress", "2015-04-02 08:00:00")):
            self.assertEqual(self.admin.call(f"/api/work-orders/{wid}/status", {"status": target, "event_ts": ts})[0], 200)
        c = Client(self.base)
        c.login("petra")
        # 1 April 06:00: requested, planned only later that day -> the assignment is not shown yet
        self.assertNotIn(f"wo-{wid}", [t["task_key"] for t in c.checkin(day="2015-04-01")[1]["tasks"]])
        t = next(t for t in c.checkin(day="2015-04-02")[1]["tasks"] if t["task_key"] == f"wo-{wid}")
        self.assertEqual((t["status_on_day"], t["current_status"], t["changed_later"]), ("planned", "in_progress", True))
        self.assertEqual(self.admin.call(f"/api/work-orders/{wid}/status", {"status": "done", "event_ts": "2015-04-02 09:00:00",
                                                                             "technician_note": "ok"})[0], 200)
        self.assertIn(f"wo-{wid}", [t["task_key"] for t in c.checkin(day="2015-04-02")[1]["tasks"]])     # done after 06:00
        self.assertNotIn(f"wo-{wid}", [t["task_key"] for t in c.checkin(day="2015-04-03")[1]["tasks"]])  # done before

    def test_22_cancelled_and_simulated_plans_are_not_tasks(self):
        cx = sqlite3.connect(self.db)
        with cx:
            cx.execute("""INSERT INTO maintenance_plan (machine_id, technician_id, plan_type, title, planned_start, planned_end,
                          status, provenance, created_at) VALUES (2, ?, 'inspection', 'cancelled one', ?, ?, 'cancelled',
                          'user_entered', '2026-12-15 00:00:00')""", (A, f"{DAY} 13:00:00", f"{DAY} 14:00:00"))
            sim = cx.execute("""INSERT INTO maintenance_plan (machine_id, technician_id, plan_type, title, planned_start,
                                planned_end, status, provenance, created_at) VALUES (2, ?, 'inspection', 'simulated one', ?, ?,
                                'planned', 'simulated', '2026-12-15 00:00:00')""", (A, f"{DAY} 15:00:00", f"{DAY} 16:00:00")).lastrowid
        cx.close()
        c = Client(self.base)
        c.login("petra")
        titles = [t["title"] for t in c.checkin()[1]["tasks"]]
        self.assertNotIn("cancelled one", titles)
        self.assertNotIn("simulated one", titles)
        self.assertTrue(sim)

    def test_23_a_suggested_technician_is_not_an_assigned_one(self):
        """The check-in suggests a technician for its alert; only the work order makes it Petra's task."""
        self.assertTrue(self.suggested)
        c = sqlite3.connect(self.db)
        names = dict(c.execute("SELECT full_name, technician_id FROM technician").fetchall())
        c.close()
        for name in self.suggested:
            tid = names[name]
            if tid == A:
                continue
            s, d = self.admin.call(f"/api/technician/check-in?date={DAY}&technician_id={tid}")
            self.assertEqual(s, 200)
            self.assertNotIn(self.alert["alert_id"], [t["alert"]["alert_id"] for t in d["tasks"] if t["alert"]])

    # ---- administrator ---------------------------------------------------------------------
    def test_30_administrator_sees_any_workload(self):
        s, d = self.admin.call(f"/api/technician/check-in?date={DAY}&technician_id={A}")
        self.assertEqual(s, 200)
        self.assertIn(f"wo-{self.wo_alert}", [t["task_key"] for t in d["tasks"]])
        self.assertEqual(self.admin.call(f"/api/technician/check-in?date={DAY}")[0], 400)     # choose a technician
        self.assertEqual(self.admin.call(f"/api/technician/check-in?date={DAY}&technician_id=999999")[0], 404)
        s, w = self.admin.call(f"/api/technician/workload?date={DAY}")
        self.assertEqual(s, 200)
        per = {t["technician_id"]: t["tasks"] for t in w["technicians"]}
        self.assertEqual(per[C], 0)
        self.assertGreaterEqual(per[A], 3)

    # ---- sessions ----------------------------------------------------------------------------
    def test_40_inactive_technician_loses_access_immediately(self):
        c = Client(self.base)
        c.login("anna")
        cx = sqlite3.connect(self.db)
        try:
            with cx:
                cx.execute("UPDATE technician SET is_active = 0 WHERE technician_id = ?", (C,))
            self.assertEqual(c.checkin()[0], 401)
            self.assertEqual(Client(self.base).login("anna")[0], 401)
        finally:
            with cx:
                cx.execute("UPDATE technician SET is_active = 1 WHERE technician_id = ?", (C,))
            cx.close()
        self.assertEqual(Client(self.base).login("anna")[0], 200)

    def test_41_session_expiry_and_logout(self):
        c = Client(self.base)
        c.login("thomas")
        self.assertEqual(c.checkin()[0], 200)
        a = sqlite3.connect(auth.db_path())
        with a:
            a.execute("UPDATE session SET last_seen_ts = ? WHERE username = 'thomas' AND revoked = 0",
                      (time.time() - auth.IDLE_SECONDS - 5,))
        a.close()
        self.assertEqual(c.checkin()[0], 401)                                  # idle timeout
        c.login("thomas")
        self.assertEqual(c.call("/api/auth/logout", {})[0], 200)
        self.assertEqual(c.checkin()[0], 401)

    def test_42_switching_technicians_by_logout_and_login(self):
        c = Client(self.base)
        c.login("petra")
        first = {t["task_key"] for t in c.checkin()[1]["tasks"]}
        c.call("/api/auth/logout", {})
        c.login("thomas")
        second = {t["task_key"] for t in c.checkin()[1]["tasks"]}
        self.assertFalse(first & second)
        self.assertEqual(second, {f"wo-{self.wo_b}"})

    # ---- auth database ---------------------------------------------------------------------------
    def test_50_old_auth_database_is_migrated_in_place(self):
        tmp = Path(self.tmp.name) / "old-auth.db"
        old = sqlite3.connect(tmp)
        old.executescript("""CREATE TABLE admin_user (
            username TEXT PRIMARY KEY CHECK (length(username) BETWEEN 3 AND 64 AND username NOT GLOB '*[^A-Za-z0-9._-]*'),
            password_hash TEXT NOT NULL CHECK (password_hash LIKE 'scrypt$%'),
            is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
            created_ts TEXT NOT NULL, updated_ts TEXT NOT NULL);
            INSERT INTO admin_user VALUES ('hsbi', 'scrypt$17$8$1$AAAA$BBBB', 1, 'x', 'x');""")
        old.close()
        saved = auth.AUTH_DB
        auth.AUTH_DB = tmp
        try:
            auth.connect().close()
            auth.connect().close()                                             # idempotent
            users = auth.list_users()
            self.assertEqual([(u["username"], u["role"], u["technician_id"]) for u in users], [("hsbi", "admin", None)])
            with self.assertRaises(ValueError):
                auth.set_technician_account("hsbi", PW, A)                     # never turns an admin into a technician
            auth.set_technician_account("tech.one", PW, A)
            with self.assertRaises(sqlite3.IntegrityError):
                auth.set_technician_account("tech.two", PW, A)                 # one account per technician
            conn = auth.connect()
            with self.assertRaises(sqlite3.IntegrityError):
                with conn:
                    conn.execute("UPDATE admin_user SET technician_id = NULL WHERE username = 'tech.one'")
            row = conn.execute("SELECT password_hash FROM admin_user WHERE username = 'tech.one'").fetchone()
            conn.close()
            self.assertTrue(row[0].startswith("scrypt$"))
            self.assertNotIn(PW, row[0])
        finally:
            auth.AUTH_DB = saved

    def test_51_docs_list_the_staff_routes(self):
        _, d = Client(self.base).call("/api/docs")
        access = {(r["method"], r["path"]): r["access"] for r in d["routes"]}
        self.assertEqual(access[("GET", "/api/technician/check-in")], app.ACCESS_TEXT["staff"])
        self.assertEqual(access[("POST", "/api/work-orders/{id}/status")], app.ACCESS_TEXT["staff"])
        self.assertEqual(access[("GET", "/api/technician/workload")], "administrator")
        self.assertEqual(access[("POST", "/api/work-orders")], "administrator")

    def test_52_check_in_module_reads_only(self):
        """The handler runs on a read-only connection: calling it directly on mode=ro must work."""
        ro = sqlite3.connect(f"{self.db.as_uri()}?mode=ro", uri=True)
        ro.row_factory = sqlite3.Row
        try:
            req = app.Request((), {"date": DAY})
            req.role, req.technician_id = "technician", B
            d = technician_tasks.api_check_in(ro, req)
            self.assertEqual([t["task_key"] for t in d["tasks"]], [f"wo-{self.wo_b}"])
            req.query = {"date": DAY, "technician_id": str(A)}
            with self.assertRaises(technician_tasks.Forbidden):
                technician_tasks.api_check_in(ro, req)
        finally:
            ro.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
