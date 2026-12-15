"""
Security tests: public read-only mode, administrator sign-in, CSRF, session
lifecycle, throttling, audit trail and information disclosure. Every test
runs against a temporary copy of the fixture database and a temporary auth
database; nothing touches a real deployment.
"""
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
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
from industrial import common  # noqa: E402
from test_industrial import Fixture  # noqa: E402

WRITES = [
    ("/api/daily-report/generate", {"date": "2015-03-31"}),
    ("/api/tasks/1/inspected", {"inspected": True, "date": "2015-03-31"}),
    ("/api/maintenance/plans", {"machine_id": 1, "plan_type": "corrective", "component_code": "comp4", "title": "x",
                                "planned_start": "2015-03-31 08:00:00", "planned_end": "2015-03-31 10:00:00"}),
    ("/api/maintenance/plans/1", {"status": "cancelled"}),
    ("/api/scenarios/generate", {"name": "anon", "start": "2015-03-01", "days": 1}),
    ("/api/scenarios/1/delete", {}),
]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SecurityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = Fixture.get()
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db = Path(cls.tmp.name) / "sec.db"
        shutil.copy(f.db, cls.db)
        cls.saved = (app.DB_PATH, common.DB_PATH, auth.AUTH_DB)
        app.DB_PATH = common.DB_PATH = cls.db
        auth.AUTH_DB = None                                    # -> sec-auth.db in the temp folder
        cls.auth_db = auth.db_path()

        class Quiet(app.Handler):
            def log_message(self, *args):
                pass

            def log_error(self, *args):
                pass
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.password = adminsession.create_admin("owner")

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        app.DB_PATH, common.DB_PATH, auth.AUTH_DB = cls.saved
        cls.tmp.cleanup()

    def setUp(self):
        a = sqlite3.connect(self.auth_db)
        with a:
            a.execute("DELETE FROM login_attempt")             # throttling state must not leak between tests
        a.close()

    # ---- helpers ----------------------------------------------------------
    def req(self, method, path, body=None, headers=None):
        data = None if body is None else json.dumps(body).encode()
        r = urllib.request.Request(self.base + path, data=data, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(r, timeout=60) as res:
                return res.status, json.loads(res.read() or b"{}"), res.headers
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}"), e.headers

    def anon(self, extra=None):
        return {"Content-Type": "application/json", "Origin": self.base, **(extra or {})}

    def sign_in(self, extra=None):
        status, body, token, raw = adminsession.login(self.base, "owner", self.password, extra)
        self.assertEqual(status, 200, body)
        return token, body["csrf_token"], raw

    def admin(self, token, csrf):
        return self.anon({"Cookie": f"{auth.COOKIE}={token}", "X-CSRF-Token": csrf})

    # ---- public mode ------------------------------------------------------
    def test_01_anonymous_writes_are_refused_and_change_nothing(self):
        before = sha(self.db)
        for path, body in WRITES:
            with self.subTest(path=path):
                status, data, _ = self.req("POST", path, body, self.anon())
                self.assertEqual(status, 401, data)
                self.assertEqual(data.get("code"), "auth_required")
        self.assertEqual(sha(self.db), before, "an anonymous request changed the database")

    def test_02_reads_stay_public_and_do_not_write(self):
        before = sha(self.db)
        for path in ["/api/health", "/api/plants", "/api/daily-report?date=2015-03-31",
                     "/api/daily-report/preview?date=2015-03-31", "/api/machines/1/thresholds?as_of=2015-03-31",
                     "/api/scenarios", "/api/db/overview", "/api/docs"]:
            with self.subTest(path=path):
                self.assertEqual(self.req("GET", path)[0], 200)
        status, v, _ = self.req("POST", "/api/maintenance/plans/validate", WRITES[2][1], self.anon())
        self.assertEqual(status, 200, v)                       # read-only POST stays public
        self.assertEqual(sha(self.db), before)

    def test_03_session_endpoint_reports_public_mode(self):
        status, s, _ = self.req("GET", "/api/auth/session")
        self.assertEqual((status, s), (200, {"authenticated": False, "mode": "public"}))

    def test_04_docs_mark_every_write_as_administrator_only(self):
        # Group feedback (local proposal): the one exception is the work-order status change, which the
        # technician the work order is assigned to may also make (handler-checked, see test_technician_access).
        staff_writes = {("POST", "/api/work-orders/{id}/status")}
        _, d, _ = self.req("GET", "/api/docs")
        for r in d["routes"]:
            if r["writes"]:
                expected = app.ACCESS_TEXT["staff"] if (r["method"], r["path"]) in staff_writes else "administrator"
                self.assertEqual(r["access"], expected, r)
        self.assertEqual({(m, p.replace("(\\d+)", "{id}")) for m, p in app.STAFF_ROUTES if m != "GET"}, staff_writes)

    def test_05_every_writable_route_is_covered_by_the_policy(self):
        for method, pattern, _h, write, *_ in app.ROUTES:
            if write:
                self.assertTrue(app.needs_admin(method, pattern.pattern.strip("^$"), write), pattern.pattern)
            if method != "GET" and pattern.pattern.strip("^$") not in app.PUBLIC_NON_GET:
                self.assertTrue(app.needs_admin(method, pattern.pattern.strip("^$"), write))
        for path in app.PUBLIC_NON_GET:                        # public POSTs must use a read-only connection
            self.assertFalse([w for m, p, _h, w, *_ in app.ROUTES if p.pattern.strip("^$") == path and w])

    # ---- sign-in ----------------------------------------------------------
    def test_10_wrong_password_and_unknown_user_get_the_same_generic_answer(self):
        s1, b1, t1, _ = adminsession.login(self.base, "owner", "wrong-password-123")
        s2, b2, t2, _ = adminsession.login(self.base, "nobody", "wrong-password-123")
        self.assertEqual((s1, s2), (401, 401))
        self.assertEqual(b1, b2)
        self.assertIsNone(t1)
        self.assertIsNone(t2)

    def test_11_cookie_flags_locally_and_behind_the_proxy(self):
        _, _, raw = self.sign_in()
        self.assertIn("HttpOnly", raw)
        self.assertIn("SameSite=Strict", raw)
        self.assertIn("Path=/;", raw)
        self.assertNotIn("Domain=", raw)
        _, _, raw = self.sign_in({"X-Forwarded-Proto": "https", "X-Forwarded-Prefix": "/machinex", "X-Real-IP": "203.0.113.9"})
        self.assertTrue(raw.startswith(f"{auth.COOKIE}="))
        for flag in ("HttpOnly", "SameSite=Strict", "Secure", "Path=/machinex/", f"Max-Age={auth.ABSOLUTE_SECONDS}"):
            self.assertIn(flag, raw)

    def test_12_sign_in_over_plain_http_behind_the_proxy_is_refused(self):
        status, _, token, _ = adminsession.login(self.base, "owner", self.password, {"X-Forwarded-Proto": "http"})
        self.assertEqual(status, 403)
        self.assertIsNone(token)

    def test_13_throttling_after_repeated_failures(self):
        ip = {"X-Real-IP": "198.51.100.7"}
        for _ in range(auth.MAX_FAIL_CLIENT):
            self.assertEqual(adminsession.login(self.base, "owner", "nope-nope-nope", ip)[0], 401)
        status, body, _, _ = adminsession.login(self.base, "owner", self.password, ip)   # even the right password
        self.assertEqual(status, 429, body)
        status, _, _, _ = adminsession.login(self.base, "owner", self.password, {"X-Real-IP": "198.51.100.8"})
        self.assertEqual(status, 200)                          # other clients are not locked out

    def test_14_typed_usernames_are_not_stored_but_the_per_user_throttle_still_works(self):
        typed = "Secret-typed-in-the-wrong-field-42"            # e.g. a password typed into the username box
        self.assertEqual(adminsession.login(self.base, typed, "x" * 12, {"X-Real-IP": "198.51.100.20"})[0], 401)
        a = sqlite3.connect(self.auth_db)
        try:
            stored = [r[0] for r in a.execute("SELECT username FROM login_attempt")]
            self.assertTrue(stored and all(u.startswith("u:") for u in stored), stored)
            self.assertFalse(any(typed in u for u in stored))
            self.assertNotIn(typed, self.auth_db.read_bytes().decode("latin-1"))
        finally:
            a.close()
        # per-user limit across many client addresses
        for i in range(auth.MAX_FAIL_USER - 1):
            adminsession.login(self.base, "owner", "nope-nope-nope", {"X-Real-IP": f"203.0.113.{i + 1}"})
        self.assertEqual(adminsession.login(self.base, "owner", "nope-nope-nope", {"X-Real-IP": "203.0.113.200"})[0], 401)
        status, _, _, _ = adminsession.login(self.base, "owner", self.password, {"X-Real-IP": "203.0.113.201"})
        self.assertEqual(status, 429, "20 failures for one user lock that user, whatever the address")

    def test_15_public_responses_reveal_no_server_paths_or_python_version(self):
        status, body, headers = self.req("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertNotIn("database", body)
        self.assertNotIn(str(self.db.parent), json.dumps(body))
        self.assertIsInstance(body["schema_version"], int)
        self.assertNotIn("Python", headers.get("Server", ""))

    # ---- authorised writes -------------------------------------------------
    def test_20_admin_write_needs_the_csrf_token(self):
        token, csrf, _ = self.sign_in()
        before = sha(self.db)
        h = self.admin(token, csrf)
        self.assertEqual(self.req("POST", WRITES[0][0], WRITES[0][1], {**h, "X-CSRF-Token": ""})[0], 403)
        self.assertEqual(self.req("POST", WRITES[0][0], WRITES[0][1], {**h, "X-CSRF-Token": "x" * 43})[0], 403)
        no_csrf = {k: v for k, v in h.items() if k != "X-CSRF-Token"}
        self.assertEqual(self.req("POST", WRITES[0][0], WRITES[0][1], no_csrf)[0], 403)
        self.assertEqual(sha(self.db), before)
        self.assertEqual(self.req("POST", WRITES[0][0], WRITES[0][1], h)[0], 200)

    def test_21_cross_origin_and_origin_less_requests_are_refused_even_with_a_session(self):
        token, csrf, _ = self.sign_in()
        h = self.admin(token, csrf)
        self.assertEqual(self.req("POST", WRITES[0][0], WRITES[0][1], {**h, "Origin": "https://evil.example"})[0], 403)
        no_origin = {k: v for k, v in h.items() if k != "Origin"}
        self.assertEqual(self.req("POST", WRITES[0][0], WRITES[0][1], no_origin)[0], 403)
        self.assertEqual(self.req("POST", WRITES[0][0], WRITES[0][1], {**h, "Content-Type": "text/plain"})[0], 415)

    def test_22_business_rules_still_apply_to_the_administrator(self):
        token, csrf, _ = self.sign_in()
        h = self.admin(token, csrf)
        status, d, _ = self.req("POST", "/api/maintenance/plans", {**WRITES[2][1], "planned_end": "2015-03-31 07:00:00"}, h)
        self.assertEqual(status, 400, d)                       # end before start
        from industrial import operations
        code = sqlite3.connect(self.db).execute("SELECT code FROM operational_scenario ORDER BY scenario_id LIMIT 1").fetchone()
        sid = sqlite3.connect(self.db).execute("SELECT scenario_id FROM operational_scenario ORDER BY scenario_id LIMIT 1").fetchone()
        saved = (operations.PUBLIC_MODE, operations._builtin_codes)
        operations.PUBLIC_MODE, operations._builtin_codes = True, (lambda: {code[0]})   # as on Azure (MACHINEX_PUBLIC=1)
        try:
            before = sha(self.db)
            status, d, _ = self.req("POST", f"/api/scenarios/{sid[0]}/delete", {}, h)
            self.assertEqual(status, 400, d)                   # built-in scenario stays undeletable, even for the admin
            self.assertEqual(sha(self.db), before)
        finally:
            operations.PUBLIC_MODE, operations._builtin_codes = saved
        status, d, _ = self.req("POST", "/api/tasks/999999/inspected", {"inspected": True, "date": "2015-03-31"}, h)
        self.assertEqual(status, 404)

    # ---- session lifecycle ---------------------------------------------------
    def test_30_logout_revokes_the_session(self):
        token, csrf, _ = self.sign_in()
        h = self.admin(token, csrf)
        self.assertTrue(self.req("GET", "/api/auth/session", headers=h)[1]["authenticated"])
        status, _, headers = self.req("POST", "/api/auth/logout", {}, h)
        self.assertEqual(status, 200)
        self.assertIn("Max-Age=0", headers.get("Set-Cookie"))
        self.assertFalse(self.req("GET", "/api/auth/session", headers=h)[1]["authenticated"])
        self.assertEqual(self.req("POST", WRITES[0][0], WRITES[0][1], h)[0], 401)

    def test_31_a_new_login_rotates_the_token_and_revokes_the_presented_one(self):
        old, _, _ = self.sign_in()
        new, csrf, _ = self.sign_in({"Cookie": f"{auth.COOKIE}={old}"})
        self.assertNotEqual(old, new)
        self.assertFalse(self.req("GET", "/api/auth/session", headers={"Cookie": f"{auth.COOKIE}={old}"})[1]["authenticated"])
        self.assertTrue(self.req("GET", "/api/auth/session", headers={"Cookie": f"{auth.COOKIE}={new}"})[1]["authenticated"])

    def test_32_idle_and_absolute_expiry(self):
        for column, delta in (("last_seen_ts", auth.IDLE_SECONDS + 5), ("expires_ts", 0)):
            token, csrf, _ = self.sign_in()
            a = sqlite3.connect(self.auth_db)
            with a:
                value = time.time() - delta if column == "last_seen_ts" else time.time() - 1
                a.execute(f"UPDATE session SET {column} = ? WHERE token_hash = ?", (value, hashlib.sha256(token.encode()).hexdigest()))
            a.close()
            with self.subTest(column=column):
                self.assertEqual(self.req("POST", WRITES[0][0], WRITES[0][1], self.admin(token, csrf))[0], 401)

    def test_33_forged_or_oversized_cookies_are_just_public(self):
        for v in ("forged", "x" * 500):
            self.assertFalse(self.req("GET", "/api/auth/session", headers={"Cookie": f"{auth.COOKIE}={v}"})[1]["authenticated"])

    def test_34_password_change_signs_out_every_session(self):
        token, csrf, _ = self.sign_in()
        type(self).password = adminsession.create_admin("owner")
        self.assertFalse(self.req("GET", "/api/auth/session", headers={"Cookie": f"{auth.COOKIE}={token}"})[1]["authenticated"])

    # ---- storage, audit, disclosure ------------------------------------------
    def test_40_no_plaintext_secrets_are_stored(self):
        token, csrf, _ = self.sign_in()
        raw = self.auth_db.read_bytes()
        for secret in (self.password, token):
            self.assertNotIn(secret.encode(), raw)
        a = sqlite3.connect(self.auth_db)
        h = a.execute("SELECT password_hash FROM admin_user WHERE username = 'owner'").fetchone()[0]
        a.close()
        self.assertTrue(h.startswith("scrypt$17$8$1$"))
        self.assertTrue(auth.verify_password(self.password, h))
        self.assertFalse(auth.verify_password(self.password + "x", h))

    def test_41_audit_trail_records_actions_without_secrets(self):
        token, csrf, _ = self.sign_in()
        adminsession.login(self.base, "owner", "definitely-wrong-1")
        self.req("POST", WRITES[0][0], WRITES[0][1], self.admin(token, csrf))
        self.req("POST", "/api/auth/logout", {}, self.admin(token, csrf))
        entries = auth.recent_audit(50)
        actions = {(e["action"], e["result"]) for e in entries}
        for want in (("login", "ok"), ("login", "denied"), ("tasks_recorded", "ok"), ("logout", "ok")):
            self.assertIn(want, actions)
        rec = next(e for e in entries if e["action"] == "tasks_recorded")
        self.assertEqual((rec["actor"], rec["entity"]), ("owner", "alert"))
        blob = json.dumps(entries)
        for secret in (self.password, token, csrf, "definitely-wrong-1"):
            self.assertNotIn(secret, blob)

    def test_42_audit_log_is_not_public(self):
        self.assertEqual(self.req("GET", "/api/auth/audit")[0], 401)
        token, csrf, _ = self.sign_in()
        self.assertEqual(self.req("GET", "/api/auth/audit", headers=self.admin(token, csrf))[0], 200)

    def test_43_database_analytics_expose_no_paths_or_security_tables(self):
        _, d, _ = self.req("GET", "/api/db/overview")
        self.assertEqual(d["database"], self.db.name)
        names = {t["name"] for t in d["tables"]}
        self.assertFalse(names & {"admin_user", "session", "login_attempt", "audit_log"})
        blob = json.dumps(d)
        self.assertNotIn(str(self.tmp.name), blob)
        self.assertNotIn("password", blob.lower())
        self.assertEqual(self.req("GET", "/" + self.auth_db.name)[0], 404)

    def test_44_server_errors_hide_internal_details(self):
        def boom(conn, req):
            raise sqlite3.OperationalError("unable to open /secret/path/machinex.db")
        saved = list(app.ROUTES)
        m, p, _h, w, *rest = next(r for r in app.ROUTES if r[1].pattern == "^/api/health$")
        app.ROUTES.insert(0, (m, p, boom, w, *rest))
        try:
            status, d, _ = self.req("GET", "/api/health")
        finally:
            app.ROUTES[:] = saved
        self.assertEqual(status, 500)
        self.assertNotIn("/secret", json.dumps(d))

    def test_45_security_headers_and_no_wildcard_cors(self):
        for path in ("/", "/api/health"):
            _, _, h = (lambda r: (None, None, r.headers))(urllib.request.urlopen(self.base + path, timeout=30))
            self.assertIsNone(h.get("Access-Control-Allow-Origin"))
            csp = h.get("Content-Security-Policy")
            self.assertIn("default-src 'self'", csp)
            self.assertIn("frame-ancestors 'none'", csp)
            self.assertNotIn("unsafe-eval", csp)
            self.assertIn("'sha256-", csp)                     # the inline import map, nothing else inline
            self.assertEqual(h.get("X-Content-Type-Options"), "nosniff")

    def test_46_admin_cli_refuses_a_password_without_a_terminal(self):
        r = subprocess.run([sys.executable, str(BACKEND / "admin_cli.py"), "--auth-db", str(self.auth_db), "set-password", "owner"],
                           input="x\n", capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 2)
        self.assertIn("interactive", r.stdout)

    def test_47_no_account_exists_until_one_is_created(self):
        fresh = Path(self.tmp.name) / "fresh-auth.db"
        saved, auth.AUTH_DB = auth.AUTH_DB, fresh
        try:
            auth.connect().close()
            self.assertEqual(auth.list_users(), [])            # no default administrator
        finally:
            auth.AUTH_DB = saved


if __name__ == "__main__":
    unittest.main()
