"""
Measure, in headless system Chrome, how long each module takes from
navigation until its content has rendered (no skeleton or spinner left).

    python tools/perf/measure_pages.py --base http://127.0.0.1:8002 --out docs/industrial-intelligence/performance-pages.json

Measured on this computer; median of 3 loads after a warm-up load.
"""
import argparse
import json
import statistics
import sys
import time
from datetime import datetime

from playwright.sync_api import sync_playwright

ROUTES = [("Management overview", "#/overview", "historical"), ("Machine explorer", "#/explorer", "historical"),
          ("Sensor analytics", "#/sensors", "historical"), ("Lifecycle", "#/lifecycle", "historical"),
          ("Risk & reliability", "#/risk", "historical"), ("Planning calendar", "#/planning", "historical"),
          ("Supply network", "#/network", "historical"), ("3D factory", "#/factory3d", "simulation"),
          ("States & OEE (7 days)", "#/oee", "simulation"), ("Database analytics", "#/database", "historical"),
          ("Original map + check-in", "#/", "historical")]
READY = """() => !document.querySelector('#view .skeleton, #view .spinner, #view .loading-row')
                  && document.querySelector('#view').innerText.length > 200"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8002")
    ap.add_argument("--out")
    a = ap.parse_args()
    if not a.base.startswith(("http://127.0.0.1", "http://localhost")):
        sys.exit("refusing: measure only a local server")
    base = a.base.rstrip("/") + "/"
    out = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        for label, h, mode in ROUTES:
            page.goto(base)
            page.evaluate("m => localStorage.setItem('machinex.ctx', JSON.stringify({machine: 17, plant: null, period: '7d', mode: m, scenario: 1}))", mode)
            times = []
            for i in range(4):
                page.goto("about:blank")
                t = time.perf_counter()
                page.goto(base + h)
                page.wait_for_function(READY, timeout=60000)
                if i:
                    times.append((time.perf_counter() - t) * 1000)
            out.append({"label": label, "route": h, "mode": mode, "median_ms": round(statistics.median(times)), "min_ms": round(min(times)), "max_ms": round(max(times))})
            print(f"{statistics.median(times):7.0f} ms  {label}")
        b.close()
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"measured_at": datetime.now().isoformat(timespec="seconds"), "browser": "Chrome (headless, system install)",
                       "viewport": "1440x900", "note": "full page load incl. shell, vendored libraries and data, until no loading placeholder remains",
                       "results": out}, f, indent=2)


if __name__ == "__main__":
    main()
