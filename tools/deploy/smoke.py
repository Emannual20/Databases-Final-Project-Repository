#!/usr/bin/env python3
"""
Read-only deployment smoke test (standard library only). Sends GET requests, plus
two anonymous POSTs aimed at a task that does not exist (alert 999999): they must
be refused before any handler runs, and could not write even if they were not.

    python3 tools/deploy/smoke.py app  BASE   e.g. http://127.0.0.1:8002/  or  https://localhost/machinex/ --insecure-host H
    python3 tools/deploy/smoke.py auth BASE   every page, asset and API path must answer 401 without a login

`app` checks the security policy (public read-only, administrator-only writes,
CSP, no CORS wildcard, no server paths), the approved identities, the 31 Mar 2015 demo, static assets and
their MIME types, and that viewing does not write (alert count unchanged).
"""
import json
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

PLANTS = [[1, "Düsseldorf", "NRW"], [2, "Gütersloh", "NRW"], [3, "Bielefeld", "NRW"], [4, "Cologne", "NRW"],
          [5, "Frankfurt", "Hesse"]]
TECHS = ["Tom Brown", "Murat Yilmaz", "Anna Schulte", "Lukas Meyer", "Elif Demir", "Thomas Huber", "Petra Lange"]
ASSETS = {"": "text/html", "index.html": "text/html", "js/main.js": "javascript", "js/api.js": "javascript",
          "app.css": "text/css", "style.css": "text/css", "favicon.svg": "image/svg+xml",
          "vendor/three/three.module.min.js": "javascript", "vendor/echarts/echarts.min.js": "javascript",
          "vendor/cytoscape/cytoscape.min.js": "javascript", "vendor/tabulator/tabulator.min.css": "text/css"}
ctx = ssl.create_default_context()
HOST = None


def get(base, path):
    req = urllib.request.Request(base + path, headers={"Host": HOST} if HOST else {})
    try:
        with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def j(base, path):
    s, _, b = get(base, path)
    if s != 200:
        raise AssertionError(f"{path}: HTTP {s} {b[:200]!r}")
    return json.loads(b)


def post_anon(base, path, origin=True):
    host = HOST or urllib.parse.urlparse(base).netloc
    scheme = urllib.parse.urlparse(base).scheme
    h = {"Content-Type": "application/json", **({"Host": HOST} if HOST else {})}
    if origin:
        h["Origin"] = f"{scheme}://{host}"
    req = urllib.request.Request(base + path, data=b'{"inspected": true, "date": "2015-03-31"}', method="POST", headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def security(base):
    out = []
    s = j(base, "api/auth/session")
    out.append(("visitor is in public mode", s == {"authenticated": False, "mode": "public"}, s))
    code, body = post_anon(base, "api/tasks/999999/inspected")
    out.append(("anonymous write refused: 401 before any handler", code == 401 and body.get("code") == "auth_required", code))
    code, _ = post_anon(base, "api/tasks/999999/inspected", origin=False)
    out.append(("origin-less write refused: 403", code == 403, code))
    st, _, _ = get(base, "api/auth/audit")
    out.append(("audit log not public: 401", st == 401, st))
    st, h, _ = get(base, "")
    csp = h.get("Content-Security-Policy") or ""
    out.append(("CSP default-src 'self', no unsafe-eval", "default-src 'self'" in csp and "unsafe-eval" not in csp, csp[:60]))
    st, h, _ = get(base, "api/health")
    out.append(("no Access-Control-Allow-Origin", h.get("Access-Control-Allow-Origin") is None, h.get("Access-Control-Allow-Origin")))
    return out


def app(base):
    results = []

    def ok(name, cond, detail=""):
        results.append((name, bool(cond), detail))

    ok("health", j(base, "api/health").get("ok") is not False)
    plants = j(base, "api/plants")
    ok("5 approved plants", [[p["plant_id"], p["city"], p["state"]] for p in plants] == PLANTS,
       [(p["plant_id"], p["city"]) for p in plants])
    ok("machine counts 25/20/24/23/8", [p["machine_count"] for p in plants] == [25, 20, 24, 23, 8])
    ok("coordinates present", all(p.get("latitude") and p.get("longitude") for p in plants))
    techs = j(base, "api/technicians?as_of=2015-03-31")
    names = [t["full_name"] if "full_name" in t else t.get("name") for t in (techs.get("technicians", techs))]
    ok("7 approved technicians", sorted(names) == sorted(TECHS), names)
    before = j(base, "api/daily-report?date=2015-03-31")
    ok("check-in 6 maintenance / 8 inspection", (before["counts"]["maintenance"], before["counts"]["inspection"]) == (6, 8),
       before["counts"])
    vib = [t for t in before["tasks"] if t["machine"]["machine_id"] == 17 and t["signal"] == "Vibration"]
    ok("demo: machine 17 vibration +31.9 %, maintenance, Gütersloh",
       len(vib) == 1 and vib[0]["change_pct"] == 31.9 and vib[0]["kind"] == "maintenance"
       and vib[0]["plant"]["city"] == "Gütersloh", vib[:1])
    ok("check-in names all approved technicians present in tasks",
       {t["technician"]["name"] for t in before["tasks"] if t.get("technician")} <= set(TECHS))
    m17 = j(base, "api/machines/17?as_of=2015-03-31")
    ok("machine 17 = Machining Centre 3, Gütersloh", "Machining Centre 3" in json.dumps(m17, ensure_ascii=False)
       and "Gütersloh" in json.dumps(m17, ensure_ascii=False))
    risk = j(base, "api/risk/overview?as_of=2015-03-31")
    ok("risk ranking answers", bool(risk))
    oee = j(base, "api/oee?scenario=1&as_of=2015-03-31&period=7d")
    t = oee.get("total") or oee
    ok("OEE scenario 1, 7 d = 0.840731", abs((t.get("oee") or 0) - 0.840731) < 1e-6, t.get("oee"))
    ok("3D layout plant 2 has 20 machines", len(j(base, "api/plants/2/layout?as_of=2015-03-31")["machines"]) == 20)
    net = j(base, "api/supply-network?as_of=2015-03-31")
    ok("supply network 5 nodes / 5 links", (len(net["nodes"]), len(net["edges"])) == (5, 5))
    ov = j(base, "api/db/overview")
    ok("db overview", "tables" in ov)
    ok("db overview shows no server path", "/" not in str(ov.get("database")) and "\\" not in str(ov.get("database")),
       ov.get("database"))
    ok("db overview lists no security tables", not {t["name"] for t in ov["tables"]} & {"admin_user", "session", "login_attempt", "audit_log"})
    results.extend(security(base))
    for path, want in ASSETS.items():
        s, h, b = get(base, path)
        ok(f"asset {path or '/'}", s == 200 and want in (h.get("Content-Type") or "") and len(b) > 50,
           f"{s} {h.get('Content-Type')}")
    s, _, _ = get(base, "../backend/app.py")
    ok("no path traversal", s in (400, 404))
    after = j(base, "api/daily-report?date=2015-03-31")
    ok("viewing wrote nothing (tasks unchanged)", after["counts"] == before["counts"])
    return results


def auth(base):
    results = []
    for path in ["", "index.html", "js/main.js", "app.css", "vendor/three/three.module.min.js", "api/health",
                 "api/plants", "api/daily-report?date=2015-03-31", "api/db/overview"]:
        s, h, _ = get(base, path)
        results.append((f"401 without login: /{path}", s == 401 and "Basic" in (h.get("WWW-Authenticate") or ""), s))
    req = urllib.request.Request(base + "api/daily-report/generate", data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=30, context=ctx)
        code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    results.append(("401 for a write without login", code == 401, code))
    return results


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("app", "auth"):
        print(__doc__)
        sys.exit(2)
    base = sys.argv[2] if sys.argv[2].endswith("/") else sys.argv[2] + "/"
    if "--insecure-host" in sys.argv:          # on-VM check through nginx: https://127.0.0.1/... with the real Host header
        HOST = sys.argv[sys.argv.index("--insecure-host") + 1]
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    res = (app if sys.argv[1] == "app" else auth)(base)
    for name, good, detail in res:
        print(f"{'PASS' if good else 'FAIL'}  {name}" + (f"  [{detail}]" if not good and detail != "" else ""))
    bad = sum(1 for _, g, _ in res if not g)
    print(f"{len(res) - bad}/{len(res)} passed")
    sys.exit(1 if bad else 0)
