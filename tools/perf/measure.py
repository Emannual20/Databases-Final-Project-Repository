"""
Measure API response times against a RUNNING local server (read-only GETs).

    python tools/perf/measure.py --base http://127.0.0.1:8002 --runs 5 --out docs/industrial-intelligence/performance-measured.json

Every number written is a measurement on this computer (median, min and max
of --runs sequential requests after one warm-up request). Nothing is estimated.
"""
import argparse
import json
import platform
import statistics
import sys
import time
import urllib.request
from datetime import datetime

ENDPOINTS = [
    ("Health", "/api/health"),
    ("Machine detail (as_of)", "/api/machines/17?as_of=2015-03-31"),
    ("Daily report (read)", "/api/daily-report?date=2015-03-31"),
    ("Daily report preview", "/api/daily-report/preview?date=2015-03-31"),
    ("Management overview, 7 days", "/api/analytics/overview?as_of=2015-03-31&period=7d"),
    ("Management overview, 90 days", "/api/analytics/overview?as_of=2015-03-31&period=90d"),
    ("Management overview + scenario, 30 days", "/api/analytics/overview?as_of=2015-03-31&period=30d&scenario=1"),
    ("Machine list (100, risk-sorted)", "/api/machines?as_of=2015-03-31&sort=risk"),
    ("Machine comparison (4)", "/api/machines/compare?ids=17,16,13,20&as_of=2015-03-31&period=30d"),
    ("Telemetry raw, 7 days", "/api/machines/17/telemetry?as_of=2015-03-31&period=7d"),
    ("Telemetry 6 h buckets, 90 days", "/api/machines/17/telemetry?as_of=2015-03-31&period=90d"),
    ("Telemetry daily buckets, full history", "/api/machines/17/telemetry?as_of=2016-01-01&period=all"),
    ("Telemetry comparison (3 machines, 30 days)", "/api/telemetry/compare?machines=17,16,13&metric=vibration&as_of=2015-03-31&period=30d"),
    ("Lifecycle, full history", "/api/machines/17/lifecycle?as_of=2016-01-01&period=all"),
    ("Machine risk + 60-day trend", "/api/machines/17/risk?as_of=2015-03-31"),
    ("Fleet risk ranking", "/api/risk/overview?as_of=2015-03-31"),
    ("Retrospective evaluation, Feb-May", "/api/risk/evaluation?as_of=2015-05-31&from=2015-02-01&to=2015-05-31&retrospective=1"),
    ("State timeline, 1 machine, 7 days", "/api/states?scenario=1&as_of=2015-03-31&period=7d&machines=17"),
    ("State timeline, 12 machines, 7 days", "/api/states?scenario=1&as_of=2015-03-31&period=7d&machines=13,14,15,16,17,18,19,20,21,22,23,24"),
    ("OEE fleet, 7 days", "/api/oee?scenario=1&as_of=2015-03-31&period=7d&group_by=plant"),
    ("OEE fleet, 30 days", "/api/oee?scenario=1&as_of=2015-03-31&period=30d&group_by=plant"),
    ("OEE by machine, 30 days", "/api/oee?scenario=1&as_of=2015-03-31&period=30d&group_by=machine"),
    ("Stop episode", "/api/episodes/1375"),
    ("Reliability + scenario, 30 days", "/api/reliability?as_of=2015-03-31&period=30d&scenario=1"),
    ("Maintenance calendar, 1 month + scenario", "/api/maintenance/calendar?as_of=2015-03-31&from=2015-03-01&to=2015-03-31&scenario=1"),
    ("Technician suggestion", "/api/technicians/suggest?machine=17&component=comp2"),
    ("Supply network + selection", "/api/supply-network?as_of=2015-03-31&plant=2"),
    ("Plant layout + states", "/api/plants/2/layout?as_of=2015-03-31&scenario=1"),
    ("Database overview", "/api/db/overview"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8002")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--out")
    a = ap.parse_args()
    if not a.base.startswith(("http://127.0.0.1", "http://localhost")):
        sys.exit("refusing: measure only a local server")
    results = []
    for label, path in ENDPOINTS:
        url = a.base + path
        urllib.request.urlopen(url, timeout=120).read()           # warm-up
        times, size = [], 0
        for _ in range(a.runs):
            t = time.perf_counter()
            body = urllib.request.urlopen(url, timeout=120).read()
            times.append((time.perf_counter() - t) * 1000)
            size = len(body)
        results.append({"label": label, "path": path, "median_ms": round(statistics.median(times), 1),
                        "min_ms": round(min(times), 1), "max_ms": round(max(times), 1), "bytes": size})
        print(f"{statistics.median(times):8.1f} ms  {size / 1024:8.1f} KiB  {label}")
    out = {"measured_at": datetime.now().isoformat(timespec="seconds"), "runs": a.runs, "base": a.base,
           "machine": {"python": platform.python_version(), "platform": platform.platform(), "processor": platform.processor()},
           "results": results}
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
