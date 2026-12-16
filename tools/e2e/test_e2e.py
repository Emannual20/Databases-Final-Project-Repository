"""
Browser end-to-end tests (Playwright, system Chrome, headless).

  * runs the real backend on a TEMPORARY COPY of the development database
    on a free 127.0.0.1 port (the dev database itself is never written)
  * every module route renders without console errors, page errors or
    failed requests
  * offline: any request to a host other than 127.0.0.1 fails the test
    (all libraries are vendored; no CDN, no telemetry)
  * opening the check-in / predictive pages sends no POST (audited defect)
  * shared selection, Simulation mode, 2D factory fallback, plan creation
    with conflict detection, theme switch
  * public read-only mode by default; a throw-away administrator (random
    password, temporary auth database) signs in through the real dialog
  * group feedback: the factory map is the home page, the public sees no
    daily check-in, a technician sees only their own assigned work, the
    top bar and the menu auto-hide with independent pins, Supply network
    and Machine lifecycle redirect, Risk & reliability is the ranking only.
    Older tests run with both bars pinned (the former always-visible layout).

    python tools/e2e/test_e2e.py            (needs: pip install playwright; Chrome)
"""
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DEV_DB = Path(os.environ.get("MACHINEX_DEV_DB", Path(os.environ.get("LOCALAPPDATA", "")) / "MachineX" / "machinex-dev-v5.db"))
APPROVED = ["Düsseldorf", "Gütersloh", "Bielefeld", "Cologne", "Frankfurt"]
OBSOLETE = ["Ahlen", "Warendorf", "Beckum", "Soest", "Lauingen", "Bavaria", "Stefan"]

ROUTES = ["#/overview", "#/reports", "#/", "#/site/2", "#/view", "#/explorer", "#/machine/17", "#/machine/17/sensors",
          "#/machine/17/risk", "#/factory3d", "#/sensors", "#/predictive",
          "#/risk", "#/planning", "#/oee", "#/scenarios", "#/database", "#/work-orders"]
# removed from the interface (group feedback); old links land here instead
REDIRECTS = {"#/network": "#/", "#/lifecycle": "#/machine/17", "#/machine/17/lifecycle": "#/machine/17", "": "#/"}
TECH_ID = 7          # Petra Lange: covers Gütersloh (plant 2), where machine 17 stands


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@unittest.skipUnless(DEV_DB.is_file(), f"development database not found at {DEV_DB}")
class E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db = cls.db = Path(cls.tmp.name) / "e2e.db"
        src = sqlite3.connect(f"{DEV_DB.resolve().as_uri()}?mode=ro", uri=True)
        dst = sqlite3.connect(db)
        src.backup(dst)
        dst.close()
        src.close()
        sys.path.insert(0, str(ROOT / "UI" / "backend"))
        import auth
        auth.AUTH_DB = Path(cls.tmp.name) / "e2e-auth.db"            # what app.py derives from --db
        cls.admin_pw = secrets.token_urlsafe(18)
        auth.set_password("e2e-admin", cls.admin_pw)
        cls.tech_pw = secrets.token_urlsafe(18)
        auth.set_technician_account("e2e-tech", cls.tech_pw, TECH_ID)
        auth.set_technician_account("e2e-tech-c", cls.tech_pw, 3)      # Anna Schulte: nothing assigned
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}/"
        cls.server = subprocess.Popen([sys.executable, str(ROOT / "UI" / "backend" / "app.py"), "--port", str(cls.port), "--db", str(db)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(cls.base + "api/health", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(channel="chrome", headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.terminate()
        cls.server.wait(10)
        cls.tmp.cleanup()

    AUTO_HIDE = ("test_18_", "test_19_")      # these start from the default (both bars auto-hide)

    def setUp(self):
        self.ctx = self.browser.new_context(viewport={"width": 1440, "height": 900})
        if not self._testMethodName.startswith(self.AUTO_HIDE):  # older tests: the former always-visible layout
            self.ctx.add_init_script("localStorage.getItem('machinex.pin.top') === null && localStorage.setItem('machinex.pin.top', '1');"
                                     "localStorage.getItem('machinex.pin.nav') === null && localStorage.setItem('machinex.pin.nav', '1');")
        self.page = self.ctx.new_page()
        self.errors, self.external, self.failed, self.posts = [], [], [], []
        self.page.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        self.page.on("pageerror", lambda e: self.errors.append(f"pageerror: {e}"))
        self.page.on("requestfailed", lambda r: not r.url.startswith(self.base) or self.failed.append(f"{r.url} {r.failure}"))
        self.page.on("request", lambda r: r.method == "POST" and self.posts.append(r.url))

        def guard(route):
            if route.request.url.startswith(self.base):
                route.continue_()
            else:
                self.external.append(route.request.url)
                route.abort()
        self.page.route("**/*", guard)

    def tearDown(self):
        self.ctx.close()

    def go(self, hash_, settle=1500):
        self.page.goto(self.base + hash_)
        self.page.wait_for_load_state("networkidle")
        self.page.wait_for_timeout(settle)

    def assertClean(self, where):
        self.assertEqual(self.errors, [], f"console errors on {where}")
        self.assertEqual(self.failed, [], f"failed requests on {where}")
        self.assertEqual(self.external, [], f"external requests on {where}")
        self.assertEqual(self.page.locator("#view .notice.err").count(), 0, f"error panel on {where}")

    def sign_in(self, user="e2e-admin", password=None, chip=".auth-chip.admin"):
        """Sign-in through the visible header button and the dialog, like a person."""
        self.page.locator('[data-auth="login"]:visible').first.click()
        self.page.fill('#login-form [name="username"]', user)
        self.page.fill('#login-form [name="password"]', password or self.admin_pw)
        self.page.click('#login-form [type="submit"]')
        self.page.locator(f"{chip}:visible").first.wait_for(timeout=15000)
        self.page.wait_for_timeout(800)
        self.posts.clear()                         # the login POST is not a data write

    def set_ctx(self, **kv):
        import json
        self.page.goto(self.base)
        self.page.evaluate("kv => localStorage.setItem('machinex.ctx', JSON.stringify(Object.assign({machine: 17, period: '7d', mode: 'historical'}, kv)))", kv)
        _ = json

    def test_01_every_route_renders_offline_and_clean(self):
        for mode in ({"mode": "historical"}, {"mode": "simulation", "scenario": 1}):
            self.set_ctx(**mode)
            for r in ROUTES:
                with self.subTest(route=r, mode=mode["mode"]):
                    self.errors.clear()
                    self.go(r)
                    self.assertGreater(len(self.page.locator("#view").inner_text()), 150, r)
                    self.assertClean(f"{r} ({mode['mode']})")

    def test_02_viewing_never_posts(self):
        self.set_ctx()
        for r in ["#/", "#/predictive", "#/site/2", "#/overview", "#/planning", "#/oee", "#/risk"]:
            self.go(r)
        self.assertEqual(self.posts, [], "a page sent a POST just by being viewed")

    def test_03_shared_selection_explorer_to_machine_page(self):
        self.set_ctx()
        self.go("#/explorer")
        self.page.locator(".tabulator-row", has_text="Line Station").first.dblclick()
        self.page.wait_for_url("**#/machine/*")
        mid = self.page.url.rsplit("/", 1)[-1]
        self.page.wait_for_timeout(800)
        self.assertEqual(self.page.locator("#c-machine").input_value(), mid)
        self.go("#/lifecycle")                                   # removed page: redirects to the selected machine
        self.assertEqual(self.page.evaluate("location.hash"), f"#/machine/{mid}")
        self.assertEqual(self.page.locator("#c-machine").input_value(), mid)
        self.assertClean("selection")

    def test_04_simulation_mode_shows_oee_and_historical_explains(self):
        self.set_ctx()
        self.go("#/oee")
        self.assertIn("cannot compute OEE", self.page.locator("#view").inner_text())
        self.page.click("#c-sim")
        self.page.wait_for_selector("#o-kpis .kpi-value", timeout=20000)
        txt = self.page.locator("#o-kpis").inner_text()
        self.assertIn("OEE", txt)
        self.assertRegex(txt, r"\d+\.\d %")
        self.assertClean("oee")

    def test_05_factory_2d_plan_selects_machine(self):
        self.set_ctx(plant=2)
        self.go("#/factory3d")
        self.page.check("#f-2d")
        self.page.wait_for_selector(".m2d")
        self.page.locator('.m2d[data-id="16"]').click()
        self.page.wait_for_timeout(500)
        self.assertEqual(self.page.locator("#c-machine").input_value(), "16")
        self.assertIn("Machining Centre 2", self.page.locator("#f-sel").inner_text())
        self.assertClean("factory")

    def test_06_3d_scene_renders(self):
        self.set_ctx(plant=2)
        self.go("#/factory3d", settle=2500)
        self.assertEqual(self.page.locator("#f-wrap canvas").count(), 1)
        self.assertIn("draw calls", self.page.locator("#f-perf").inner_text())
        self.assertClean("3d")

    def test_07_plan_create_and_conflict(self):
        self.set_ctx()
        self.go("#/planning", settle=2500)
        self.sign_in()
        f = self.page.locator("#pl-f")
        f.locator('[name="machine_id"]').select_option("17")
        f.locator('[name="component_code"]').select_option("comp2")
        f.locator('[name="title"]').fill("E2E spindle check")
        f.locator('[name="planned_start"]').fill("2015-04-02T09:00")
        f.locator('[name="planned_end"]').fill("2015-04-02T11:00")
        self.page.wait_for_timeout(600)
        self.page.click("#pl-validate")
        self.page.wait_for_selector("#pl-check .notice")
        self.assertFalse(self.page.locator("#pl-save").is_disabled())
        self.page.click("#pl-save")
        self.page.wait_for_timeout(1200)
        self.assertIn("saved", self.page.locator("#toast").inner_text())
        # Same machine, overlapping time: blocked.
        f.locator('[name="title"]').fill("E2E overlapping job")
        f.locator('[name="planned_start"]').fill("2015-04-02T10:00")
        self.page.click("#pl-validate")
        self.page.wait_for_selector("#pl-check .notice.err")
        self.assertTrue(self.page.locator("#pl-save").is_disabled())
        self.assertIn("already has", self.page.locator("#pl-check").inner_text())
        self.assertEqual(self.errors, [])          # the conflict notice above is the expected result

    def test_08_dark_theme(self):
        self.set_ctx()
        self.go("#/overview")
        self.page.click("#c-theme")
        self.page.wait_for_timeout(1500)
        self.assertEqual(self.page.evaluate("document.documentElement.dataset.theme"), "dark")
        bg = self.page.evaluate("getComputedStyle(document.body).backgroundColor")
        self.assertEqual(bg, "rgb(11, 15, 20)")
        self.assertClean("dark theme")

    def test_09_record_tasks_is_explicit(self):
        self.set_ctx()
        self.page.evaluate("localStorage.setItem('machinex.day', '2015-04-20')")
        self.go("#/predictive")
        self.sign_in()
        before = self.page.locator("#pd-kpis").inner_text()
        if self.page.locator("#record-tasks").count():
            self.assertEqual(self.posts, [])
            self.page.click("#record-tasks")
            self.page.wait_for_timeout(1500)
            self.assertTrue(any(p.endswith("/api/daily-report/generate") for p in self.posts))
            self.assertNotEqual(before, self.page.locator("#pd-kpis").inner_text())
        self.assertClean("record tasks")

    # ---- alignment (D-01, D-02, D-03, D-08, 3D selection) --------------
    def _hash(self):
        import hashlib
        return hashlib.sha256(self.db.read_bytes()).hexdigest()

    def test_10_real_webgl_click_selects_the_right_machine(self):
        """Clicks the WebGL canvas itself (raycast picking), not the 2D fallback."""
        for plant, mid, name in ((2, 17, "Machining Centre 3"), (5, None, None), (1, None, None)):
            with self.subTest(plant=plant):
                self.set_ctx(plant=plant, machine=None)
                # requests of the previous page cancelled by THIS deliberate navigation are not failures
                self.failed[:] = [f for f in self.failed if "ERR_ABORTED" not in f]
                self.go(f"?r=3d{plant}#/factory3d", settle=2500)    # full reload: hash-only navigation keeps the old context
                self.failed[:] = [f for f in self.failed if "ERR_ABORTED" not in f]
                self.assertEqual(self.page.locator("#f-wrap canvas").count(), 1, "WebGL canvas missing (2D fallback?)")
                self.page.wait_for_function("window.__mx3d && window.__mx3d.plantId === %d" % plant, timeout=15000)
                machines = self.page.evaluate("p => fetch(`/api/plants/${p}/machines`).then(r => r.json())", plant)["machines"]
                if mid is None:
                    mid, name = machines[len(machines) // 2]["machine_id"], machines[len(machines) // 2]["machine_name"]
                self.page.locator('#f-wrap [data-v="top"]').click()
                self.page.wait_for_timeout(600)
                pos = self.page.evaluate("id => window.__mx3d.screenPos(id)", mid)
                self.assertTrue(pos and pos["visible"], pos)
                self.page.mouse.click(pos["x"], pos["y"])
                self.page.wait_for_timeout(700)
                self.assertEqual(self.page.locator("#c-machine").input_value(), str(mid))
                self.assertIn(name, self.page.locator("#f-sel").inner_text())
                plants = self.page.evaluate("() => fetch('/api/plants').then(r => r.json())")
                city = next(p["city"] for p in plants if p["plant_id"] == plant)
                self.assertIn(city, self.page.locator("h1").inner_text())
                mid = name = None
        self.assertClean("3d selection")

    def test_11_approved_names_on_screen(self):
        self.set_ctx()
        self.page.evaluate("localStorage.setItem('machinex.day', '2015-03-31')")
        seen = ""
        for r in ("#/", "#/network", "#/overview", "#/explorer", "#/planning", "#/factory3d", "#/predictive", "#/reports"):
            self.go(r, settle=1800)
            txt = self.page.locator("body").inner_text()
            for old in OBSOLETE:
                self.assertNotIn(old, txt, f"{old} on {r}")
            seen += txt
        for city in APPROVED:
            self.assertIn(city, seen)
        self.go("#/", settle=2000)
        self.assertEqual(self.page.locator("#daily").count(), 0)          # the public sees no check-in
        self.sign_in()                                                    # the administrator's "All tasks" view
        self.page.wait_for_selector("#daily .daily-counts", timeout=20000)
        # signing in re-renders the map with the check-in; the app cancels the superseded page's requests itself
        self.failed[:] = [f for f in self.failed if "ERR_ABORTED" not in f]
        if self.page.locator("#daily #record-tasks").count():   # a freshly built database: 31 March not recorded yet
            self.page.click("#daily #record-tasks")             # (this suite works on a temporary copy)
            self.page.wait_for_timeout(1500)
            self.go("#/", settle=2000)
            self.failed[:] = [f for f in self.failed if "ERR_ABORTED" not in f]   # same: a deliberate re-render
        daily = self.page.locator("#daily").inner_text()
        self.assertIn("Tom Brown", daily)                      # Gütersloh's mechanical technician
        self.assertEqual(self.page.locator("#map .site").count(), 5)
        self.page.locator('#map .site[data-id="5"]').click()     # Frankfurt node is selectable
        self.page.wait_for_url("**#/site/5")
        self.assertClean("names")

    def test_12_browsing_never_changes_the_database_file(self):
        h = self._hash()
        self.set_ctx()
        for r in ("#/", "#/predictive", "#/overview", "#/machine/17", "#/machine/17/lifecycle", "#/site/2", "#/risk", "#/oee"):
            self.go(r, settle=900)
        self.page.evaluate("localStorage.setItem('machinex.day', '2015-04-01')")
        self.go("#/", settle=1200)
        self.page.reload()
        self.page.wait_for_load_state("networkidle")
        self.page.wait_for_timeout(1200)
        self.assertEqual(self.posts, [])
        self.assertEqual(self._hash(), h, "viewing pages modified the database")

    # ---- public demo mode / administrator mode -------------------------
    def test_13_public_mode_disables_every_write_control(self):
        h = self._hash()
        self.set_ctx()
        self.go("#/", settle=2000)
        self.assertEqual(self.page.locator(".auth-chip:visible").inner_text().strip(), "Public Demo — Read Only")
        for route in ("#/", "#/predictive", "#/planning", "#/scenarios"):
            self.go(route, settle=2200)
            gated = self.page.locator("[data-admin]")
            for i in range(gated.count()):
                el = gated.nth(i)
                with self.subTest(route=route, i=i):
                    self.assertTrue(el.is_disabled())
                    self.assertTrue((el.get_attribute("title") or "").startswith("Administrator access required"))
        self.assertEqual(self.posts, [])
        self.assertEqual(self._hash(), h)
        self.assertClean("public mode")

    def test_14_admin_login_enables_and_logout_disables(self):
        self.set_ctx()
        self.go("#/scenarios", settle=2200)
        self.assertTrue(self.page.locator("#sc-go").is_disabled())
        self.sign_in()
        self.assertEqual(self.page.locator(".auth-chip:visible").inner_text().strip(), "● Administrator Mode")
        self.assertFalse(self.page.locator("#sc-go").is_disabled())
        cookies = [c for c in self.ctx.cookies() if c["name"] == "machinex_session"]
        self.assertEqual(len(cookies), 1)
        self.assertTrue(cookies[0]["httpOnly"])
        self.assertEqual(cookies[0]["sameSite"], "Strict")
        self.assertNotIn("machinex_session", self.page.evaluate("document.cookie"))
        self.assertEqual(self.page.evaluate("Object.keys(localStorage).filter(k => /csrf|session|token/i.test(k))"), [])
        self.page.locator('[data-auth="logout"]:visible').first.click()
        self.page.wait_for_selector(".auth-chip.public", timeout=10000)
        self.page.wait_for_timeout(800)
        self.assertTrue(self.page.locator("#sc-go").is_disabled())
        self.assertClean("login / logout")

    def test_15_wrong_password_shows_a_generic_message(self):
        self.set_ctx()
        self.go("#/overview")
        self.page.locator('[data-auth="login"]:visible').first.click()
        self.page.fill('#login-form [name="username"]', "e2e-admin")
        self.page.fill('#login-form [name="password"]', "not-the-password-0")
        self.page.click('#login-form [type="submit"]')
        # scrypt makes a refused login deliberately slow: wait (up to 10 s) for the answer instead of a fixed time.
        # Polled from Python: the page's CSP forbids the eval that wait_for_function would need.
        for _ in range(40):
            if self.page.locator(".login-msg").inner_text().strip() not in ("", "Signing in…"):
                break
            self.page.wait_for_timeout(250)
        self.assertEqual(self.page.locator(".login-msg").inner_text().strip(), "Invalid username or password.")
        self.assertEqual(self.page.locator(".auth-chip.public").count(), 1)
        self.errors = [e for e in self.errors if "401" not in e]     # the browser logs the refused request itself

    # ---- group feedback: home map, personal check-in, auto-hiding bars, removed pages -----------
    def api(self, path, body=None, session=None):
        import json
        h = {"Content-Type": "application/json", "Origin": self.base.rstrip("/")}
        if session:
            h.update({"Cookie": f"machinex_session={session[0]}", "X-CSRF-Token": session[1]})
        req = urllib.request.Request(self.base + path.lstrip("/"), data=None if body is None else json.dumps(body).encode(),
                                     headers=h, method="GET" if body is None else "POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read()), r.headers.get("Set-Cookie") or ""
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}"), ""

    def api_login(self, user, password):
        s, body, raw = self.api("api/auth/login", {"username": user, "password": password})
        self.assertEqual(s, 200, body)
        return raw.split(";", 1)[0].partition("=")[2], body["csrf_token"]

    def assign_work_order(self, title, machine_id=17, technician_id=TECH_ID):
        admin = self.api_login("e2e-admin", self.admin_pw)
        s, r, _ = self.api("api/work-orders", {"machine_id": machine_id, "title": title, "technician_id": technician_id,
                                               "request_source": "operator_report", "requested_ts": "2015-03-31 06:00:00"}, admin)
        self.assertEqual(s, 200, r)
        wid = r["work_order_id"]
        s, r, _ = self.api(f"api/work-orders/{wid}/status", {"status": "planned", "event_ts": "2015-03-31 06:00:00",
                                                             "technician_id": technician_id}, admin)
        self.assertEqual(s, 200, r)
        self.api("api/auth/logout", {}, admin)
        return wid

    def reload_to(self, url=None):
        """A deliberate full reload: requests it cancels on the old page are not failures (as in test_10)."""
        self.failed[:] = [f for f in self.failed if "ERR_ABORTED" not in f]
        self.page.reload() if url is None else self.page.goto(url)
        self.page.wait_for_load_state("networkidle")
        self.failed[:] = [f for f in self.failed if "ERR_ABORTED" not in f]

    def body_classes(self):
        return set(self.page.evaluate("document.body.className").split())

    def test_16_public_home_is_the_full_width_map_without_check_in(self):
        seen = []
        self.page.on("request", lambda r: seen.append(r.url))
        self.set_ctx()
        self.go("", settle=2000)                                     # the bare address opens the map
        self.assertEqual(self.page.evaluate("location.hash"), "#/")
        self.page.wait_for_selector("#map .site")
        self.assertEqual(self.page.locator("#map .site").count(), 5)
        self.assertEqual(self.page.locator(".map-page.map-only").count(), 1)
        self.assertEqual(self.page.locator("#daily, .daily, #record-tasks, .day-picker, .daily-counts").count(), 0)
        view = self.page.locator("#view").inner_text()
        for gone in ("Daily check-in", "Record tasks", "INSPECTED", "Suggested", "No assigned tasks"):
            self.assertNotIn(gone, view)
        for city in APPROVED:
            self.assertIn(city, view)
        self.assertEqual(self.page.locator("#nav-map-label").inner_text().strip(), "Factory map")
        nav = self.page.locator("#sidenav").inner_text()
        self.assertNotIn("Supply network", nav)
        self.assertNotIn("Machine lifecycle", nav)
        for kept in ("Management overview", "Reports", "Risk & reliability", "Work orders"):
            self.assertIn(kept, nav)
        self.assertFalse([u for u in seen if "/api/technician/" in u or "/api/daily-report" in u])
        page_w, view_w = self.page.evaluate("[document.querySelector('#view .map-page').getBoundingClientRect().width,"
                                            " document.querySelector('#view').clientWidth]")
        self.assertGreater(page_w, 0.9 * view_w)
        self.page.locator('#map .site[data-id="2"]').click()
        self.page.wait_for_url("**#/site/2")
        self.page.wait_for_timeout(800)
        self.page.click("a.brand")                                    # logo = home
        self.page.wait_for_url("**#/")
        self.reload_to()                                              # a refresh stays on the map
        self.page.wait_for_selector("#map .site")
        self.assertEqual(self.page.evaluate("location.hash"), "#/")
        self.assertClean("public home")

    def test_17_removed_pages_redirect_and_deep_links_survive_refresh(self):
        self.set_ctx()
        for old, new in REDIRECTS.items():
            with self.subTest(old=old):
                self.reload_to(self.base + "?r=redirect" + old)
                self.page.wait_for_timeout(900)
                self.assertEqual(self.page.evaluate("location.hash"), new)
        for deep in ("#/machine/17/sensors", "#/site/5", "#/risk", "#/work-orders"):
            with self.subTest(deep=deep):
                self.go(deep)
                self.reload_to()
                self.page.wait_for_timeout(900)
                self.assertEqual(self.page.evaluate("location.hash"), deep)
        self.assertClean("redirects")

    def test_18_top_bar_and_menu_auto_hide_and_pin_independently(self):
        self.set_ctx()
        self.go("#/overview", settle=1500)
        c = self.body_classes()
        self.assertTrue({"top-auto", "nav-auto"} <= c and not {"top-shown", "nav-shown"} & c, c)   # default: auto-hide
        box = self.page.locator("#ctxbar").bounding_box()
        self.assertLessEqual(box["y"] + box["height"], 2, "top bar not hidden")
        self.assertTrue(self.page.locator("#top-handle").is_visible())
        self.assertTrue(self.page.locator("#nav-handle").is_visible())
        self.assertGreaterEqual(self.page.locator('[data-auth="login"]:visible').count(), 1)   # sign-in stays reachable
        # pointer at the top edge reveals, leaving hides again
        self.page.mouse.move(700, 2)
        self.page.wait_for_timeout(500)
        self.assertIn("top-shown", self.body_classes())
        self.page.mouse.move(700, 650)
        self.page.wait_for_timeout(1400)
        self.assertNotIn("top-shown", self.body_classes())
        # keyboard: the handle opens it, a focused control keeps it, Escape closes and returns focus
        self.page.focus("#top-handle")
        self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(400)
        self.assertIn("top-shown", self.body_classes())
        self.assertEqual(self.page.get_attribute("#top-handle", "aria-expanded"), "true")
        self.page.focus("#c-machine")
        self.page.mouse.move(700, 650)
        self.page.wait_for_timeout(1400)
        self.assertIn("top-shown", self.body_classes(), "hid while a control was in use")
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(400)
        self.assertNotIn("top-shown", self.body_classes())
        self.assertEqual(self.page.evaluate("document.activeElement.id"), "top-handle")
        # pins: saved per bar, survive a reload
        self.page.click("#top-handle")
        self.page.click('[data-pin="top"]')
        self.page.wait_for_timeout(400)
        self.assertIn("top-pinned", self.body_classes())
        self.assertEqual(self.page.evaluate("localStorage.getItem('machinex.pin.top')"), "1")
        self.page.click("#nav-handle")
        self.page.wait_for_timeout(300)
        self.assertIn("nav-shown", self.body_classes())
        self.page.click('[data-pin="nav"]')
        self.page.wait_for_timeout(400)
        self.assertEqual(self.page.evaluate("localStorage.getItem('machinex.pin.nav')"), "1")
        self.reload_to()
        self.assertTrue({"top-pinned", "nav-pinned"} <= self.body_classes())
        self.page.mouse.move(900, 700)
        self.page.wait_for_timeout(1200)
        self.assertGreaterEqual(self.page.locator("#ctxbar").bounding_box()["y"], 0)
        self.assertEqual(self.page.get_attribute('[data-pin="top"]', "aria-pressed"), "true")
        self.assertClean("bars")

    def test_19_all_four_pin_combinations_fit_without_overflow(self):
        self.set_ctx()
        for width in (1440, 1024, 390):
            self.page.set_viewport_size({"width": width, "height": 900})
            for top in ("0", "1"):
                for nav in ("0", "1"):
                    with self.subTest(width=width, top=top, nav=nav):
                        self.page.evaluate("([t, n]) => { localStorage.setItem('machinex.pin.top', t); localStorage.setItem('machinex.pin.nav', n); }",
                                           [top, nav])
                        self.reload_to(self.base + f"?r=pin{width}{top}{nav}#/risk")
                        self.page.wait_for_selector("#r-rank-chart canvas", timeout=30000)
                        self.page.wait_for_timeout(900)
                        over = self.page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                        self.assertLessEqual(over, 0, "horizontal overflow")
                        left = self.page.locator("#view").bounding_box()["x"]
                        nav_w = self.page.locator("#sidenav").bounding_box()["width"]
                        if nav == "1":                    # pinned: in the layout (a 64 px icon rail on a phone, as before)
                            self.assertGreaterEqual(left, nav_w - 2, "content under the pinned menu")
                            self.assertLessEqual(left, nav_w + 30, "empty space beside the pinned menu")
                        else:
                            self.assertLess(left, 40, "empty space where the hidden menu was")
                        chart_w, host_w = self.page.evaluate("[document.querySelector('#r-rank-chart canvas').getBoundingClientRect().width,"
                                                             " document.querySelector('#r-rank-chart').clientWidth]")
                        self.assertLess(abs(chart_w - host_w), 4, "chart did not resize")
                        if width <= 820:
                            self.assertTrue(self.page.locator("#nav-handle").is_visible() or nav == "1")
        self.assertClean("pin combinations")

    def test_20_technician_sees_own_tasks_opens_a_card_and_logout_clears_it(self):
        wid = self.assign_work_order("E2E: check the spindle bearing")
        other = self.assign_work_order("E2E: not Petra's job", technician_id=1)        # Tom Brown, same machine
        self.set_ctx()
        self.page.evaluate("localStorage.setItem('machinex.day', '2015-03-31')")
        self.go("#/", settle=1500)
        self.sign_in("e2e-tech", self.tech_pw, ".auth-chip.tech")
        self.page.wait_for_selector("#daily .ttask", timeout=20000)
        daily = self.page.locator("#daily").inner_text()
        self.assertIn("Petra Lange", daily)
        self.assertIn(f"Work order #{wid}", daily)
        self.assertNotIn(f"Work order #{other}", daily)
        self.assertNotIn("not Petra's job", daily)
        cards = self.page.locator("#daily .ttask")
        self.assertEqual(cards.count(), self.page.locator("#daily .ttask", has_text="Assigned Petra Lange").count())
        self.assertEqual(self.page.locator("#nav-map-label").inner_text().strip(), "Factory map & check-in")
        card = self.page.locator(f'#daily .ttask[data-task="wo-{wid}"]')
        for link in ("Machine", "Sensor analytics", "Thresholds", f"Work order #{wid}"):
            self.assertEqual(card.locator(".ttask-actions a", has_text=link).count(), 1, link)
        card.locator(".ttask-main").focus()
        self.page.keyboard.press("Enter")                                     # keyboard opens the card
        self.page.wait_for_url(f"**#/work-orders/{wid}")
        self.page.wait_for_selector("#wo-s")
        self.assertEqual(self.page.locator("#c-machine").input_value(), "17")
        self.assertIn("assigned to you", self.page.locator("#view").inner_text())
        self.assertFalse(self.page.locator('#wo-s [type="submit"]').is_disabled())
        self.page.select_option('#wo-s [name="status"]', "in_progress")
        self.page.fill('#wo-s [name="event_ts"]', "2015-03-31 07:30:00")
        self.page.click('#wo-s [type="submit"]')
        self.page.wait_for_selector("#view .notice.ok", timeout=15000)
        self.assertIn("to in_progress", self.page.locator("#view .notice.ok").inner_text())
        self.go(f"#/work-orders/{other}")
        self.page.wait_for_selector("#wo-s")
        self.assertIn("not assigned to you", self.page.locator("#view").inner_text())
        self.assertTrue(self.page.locator('#wo-s [type="submit"]').is_disabled())
        self.go("#/", settle=1200)
        self.page.locator('[data-auth="logout"]:visible').first.click()
        self.page.wait_for_selector(".auth-chip.public", state="attached", timeout=10000)
        self.page.wait_for_timeout(1200)
        self.assertEqual(self.page.locator("#daily").count(), 0)
        self.assertNotIn("spindle bearing", self.page.locator("body").inner_text())
        self.assertEqual(self.page.locator("#nav-map-label").inner_text().strip(), "Factory map")
        self.assertClean("technician")

    def test_21_technician_without_work_sees_no_assigned_tasks(self):
        self.set_ctx()
        self.page.evaluate("localStorage.setItem('machinex.day', '2015-03-31')")
        self.go("#/", settle=1500)
        self.sign_in("e2e-tech-c", self.tech_pw, ".auth-chip.tech")
        self.page.wait_for_selector("#daily .daily-counts", timeout=20000)
        self.page.wait_for_timeout(600)
        self.assertIn("No assigned tasks", self.page.locator("#daily").inner_text())
        self.assertEqual(self.page.locator("#daily .ttask").count(), 0)
        self.assertEqual(self.page.locator("#daily [data-admin]:not([disabled]), #daily #record-tasks").count(), 0)
        self.assertClean("technician without work")

    def test_22_risk_page_is_the_machine_ranking_only(self):
        self.set_ctx()
        self.go("#/risk", settle=2000)
        self.page.wait_for_selector("#r-rank-chart canvas", timeout=30000)
        self.assertEqual(self.page.locator("#view .panel").count(), 1)
        self.assertIn("Machine ranking", self.page.locator("#view .panel").inner_text())
        txt = self.page.locator("#view").inner_text()
        for gone in ("Risk matrix", "Reliability", "Evaluation", "Machine lifecycle"):
            self.assertNotIn(gone, txt)
        pw_, vw = self.page.evaluate("[document.querySelector('#view .panel').getBoundingClientRect().width, document.querySelector('#view').clientWidth]")
        self.assertGreater(pw_, 0.9 * vw)
        with self.page.expect_download() as dl:
            self.page.click("#r-csv")
        rows = Path(dl.value.path()).read_text(encoding="utf-8-sig").strip().splitlines()
        self.assertGreater(len(rows), 2)
        self.set_ctx(plant=5)                                              # factory filter
        self.reload_to(self.base + "?r=risk5#/risk")
        self.page.wait_for_selector("#r-rank-chart canvas", timeout=30000)
        with self.page.expect_download() as dl:
            self.page.click("#r-csv")
        rows5 = Path(dl.value.path()).read_text(encoding="utf-8-sig").strip().splitlines()
        self.assertLess(len(rows5), len(rows))
        self.assertTrue(all("Frankfurt" in r for r in rows5[1:]), rows5[:3])
        self.assertClean("risk")


if __name__ == "__main__":
    unittest.main(verbosity=2)
