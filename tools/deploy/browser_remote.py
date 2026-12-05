"""
Read-only real-browser test of the DEPLOYED MachineX (Playwright + system Chrome).

The whole deployed stack is exercised (VM nginx with the real TLS certificate ->
proxy -> Python backend -> SQLite on the VM) through an SSH tunnel:

    ssh -i ~/.ssh/azure_n8n_ed25519 -N -L 18443:127.0.0.1:443 azureuser@<vm>
    python tools/deploy/browser_remote.py https://<host>/machinex/ 18443
    python tools/deploy/browser_remote.py https://<host>/machinex/ direct   (public site: real internet path)

Chrome maps <host>:443 to 127.0.0.1:18443, so the URL and certificate are the
real ones, and the request reaches nginx from 127.0.0.1 on the VM (the
documented localhost exception), so no password is needed or used. No POST is
sent: the test fails if any page sends one.
"""
import sys
import unittest
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "https://buddybikes-hsbi.swedencentral.cloudapp.azure.com/machinex/"
# "direct" (default since the site is public): the real internet path, no tunnel.
LPORT = None if len(sys.argv) < 3 or sys.argv[2] == "direct" else int(sys.argv[2])
HOST = urlparse(BASE).hostname
ROUTES = ["#/overview", "#/reports", "#/", "#/site/2", "#/site/5", "#/view", "#/explorer", "#/machine/17",
          "#/machine/17/sensors", "#/machine/17/lifecycle", "#/machine/17/risk", "#/factory3d", "#/network",
          "#/sensors", "#/predictive", "#/lifecycle", "#/risk", "#/planning", "#/oee", "#/scenarios", "#/database"]
OBSOLETE = ["Ahlen", "Warendorf", "Beckum", "Soest", "Lauingen", "Bavaria", "Stefan Wagner"]
APPROVED = ["Düsseldorf", "Gütersloh", "Bielefeld", "Cologne", "Frankfurt"]


class Remote(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        args = [f"--host-resolver-rules=MAP {HOST}:443 127.0.0.1:{LPORT}"] if LPORT else []
        cls.browser = cls.pw.chromium.launch(channel="chrome", headless=True, args=args)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.ctx = self.browser.new_context(viewport={"width": 1440, "height": 900})
        self.page = self.ctx.new_page()
        self.errors, self.failed, self.posts, self.foreign = [], [], [], []
        self.page.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        self.page.on("pageerror", lambda e: self.errors.append(f"pageerror: {e}"))
        self.page.on("requestfailed", lambda r: "ERR_ABORTED" not in (r.failure or "") and self.failed.append(f"{r.url} {r.failure}"))
        self.page.on("request", lambda r: (r.method != "GET" and self.posts.append(f"{r.method} {r.url}"),
                                           not r.url.startswith(f"https://{HOST}/") and self.foreign.append(r.url)))

    def tearDown(self):
        self.ctx.close()

    def go(self, hash_, settle=1800, reload=False):
        self.page.goto(BASE + (f"?r={hash_.strip('#/').replace('/', '_') or 'map'}" if reload else "") + hash_)
        self.page.wait_for_load_state("networkidle")
        self.page.wait_for_timeout(settle)

    def set_ctx(self, **kv):
        self.page.goto(BASE)
        self.page.wait_for_load_state("networkidle")
        self.page.evaluate("kv => { localStorage.setItem('machinex.ctx', JSON.stringify(Object.assign({machine: 17, period: '7d', mode: 'historical'}, kv))); localStorage.setItem('machinex.day', '2015-03-31'); }", kv)

    def clean(self, where):
        self.assertEqual(self.errors, [], f"console errors on {where}")
        self.assertEqual(self.failed, [], f"failed requests on {where}")
        self.assertEqual(self.posts, [], f"write requests on {where}")
        self.assertEqual(self.foreign, [], f"requests to other hosts on {where}")

    def test_1_tls_and_base_path(self):
        resp = self.page.goto(BASE)
        self.assertEqual(resp.status, 200)
        self.assertTrue(self.page.url.startswith(f"https://{HOST}/machinex/"))
        self.page.wait_for_load_state("networkidle")
        api = self.page.evaluate("import('./js/api.js').then(m => m.API)")
        self.assertEqual(api, "/machinex")

    def test_2_every_route_both_modes(self):
        for mode in ({"mode": "historical"}, {"mode": "simulation", "scenario": 1}):
            self.set_ctx(**mode)
            for r in ROUTES:
                with self.subTest(route=r, mode=mode["mode"]):
                    self.errors.clear()
                    self.go(r, reload=True)
                    txt = self.page.locator("#view").inner_text()
                    self.assertGreater(len(txt), 150, r)
                    self.assertEqual(self.page.locator("#view .notice.err").count(), 0, f"error panel on {r}")
                    body = self.page.locator("body").inner_text()
                    for old in OBSOLETE:
                        self.assertNotIn(old, body, f"{old} on {r}")
        self.clean("routes")

    def test_3_demo_and_identities(self):
        self.set_ctx()
        self.go("#/", reload=True, settle=2500)
        daily = self.page.locator("#daily").inner_text()
        for s in ("Machining Centre 3", "+31.9", "Gütersloh", "Tom Brown"):
            self.assertIn(s, daily)
        self.assertEqual(self.page.locator("#map .site").count(), 5)
        seen = ""
        for r in ("#/network", "#/overview", "#/explorer"):
            self.go(r, reload=True)
            seen += self.page.locator("body").inner_text()
        for city in APPROVED:
            self.assertIn(city, seen)
        self.clean("demo")

    def test_4_real_webgl_click(self):
        for plant in (2, 5):
            self.set_ctx(plant=plant, machine=None)
            self.go("#/factory3d", reload=True, settle=3000)
            self.failed[:] = [f for f in self.failed if "ERR_ABORTED" not in f]
            self.assertEqual(self.page.locator("#f-wrap canvas").count(), 1)
            self.page.wait_for_function(f"window.__mx3d && window.__mx3d.plantId === {plant}", timeout=20000)
            ms = self.page.evaluate("p => fetch(`/machinex/api/plants/${p}/machines`).then(r => r.json())", plant)["machines"]
            m = ms[len(ms) // 2]
            self.page.locator('#f-wrap [data-v="top"]').click()
            self.page.wait_for_timeout(700)
            pos = self.page.evaluate("id => window.__mx3d.screenPos(id)", m["machine_id"])
            self.page.mouse.click(pos["x"], pos["y"])
            self.page.wait_for_timeout(800)
            self.assertEqual(self.page.locator("#c-machine").input_value(), str(m["machine_id"]))
            self.assertIn(m["machine_name"], self.page.locator("#f-sel").inner_text())
        # 2D fallback still works
        self.page.check("#f-2d")
        self.page.wait_for_selector(".m2d")
        self.clean("3d")

    def test_5_simulation_oee_and_reliability(self):
        self.set_ctx(mode="simulation", scenario=1)
        self.go("#/oee", reload=True, settle=4000)
        kp = self.page.locator("#o-kpis").inner_text()
        for k in ("OEE", "Availability", "Performance", "Quality"):
            self.assertIn(k, kp)
        self.go("#/risk", reload=True, settle=4000)
        txt = self.page.locator("#view").inner_text()
        for k in ("MTBF", "Mean time to restoration", "Mean active repair time", "Simulated"):
            self.assertIn(k, txt)
        self.clean("simulation")

    def test_6_sensor_thresholds(self):
        """Numerical anomaly thresholds: section, chart layers, check-in evidence (all from the API)."""
        self.set_ctx()
        self.go("#/machine/17", reload=True, settle=2500)
        sec = self.page.locator("#sensor-ranges").inner_text()
        for s in ("Sensor Operating Ranges & Anomaly Thresholds", "408.50", "45.21", "366.59", "51.86",
                  "Below lower anomaly threshold", "Above upper anomaly threshold", "Maintenance recommended"):
            self.assertIn(s, sec)
        self.assertEqual(self.page.locator("#sensor-ranges .thr-card").count(), 4)
        api = self.page.evaluate("fetch('/machinex/api/machines/17/thresholds?as_of=2015-03-31').then(r => r.json())")
        v = {s["metric"]: s for s in api["sensors"]}
        self.assertAlmostEqual(v["vibration"]["upper_threshold"], 45.210855, places=5)
        self.assertAlmostEqual(v["rotate"]["lower_threshold"], 408.503742, places=5)
        self.go("#/machine/17/sensors", reload=True, settle=3500)
        names = self.page.evaluate("""() => [...document.querySelectorAll('#sens-grid .chart')].map(el =>
            echarts.getInstanceByDom(el).getOption().series.map(s => s.name))""")
        self.assertEqual(len(names), 4)
        for n in names:
            for layer in ("Baseline", "Threshold", "24 h avg"):
                self.assertIn(layer, n)
        self.go("#/", reload=True, settle=2500)
        self.assertIn("vs upper threshold 45.21", self.page.locator("#daily").inner_text())
        self.clean("thresholds")


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)
