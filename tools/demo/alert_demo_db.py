"""
Demonstration database for Person 5's live alert trigger (T-15) in the
extended application. It works on a NEW COPY only:

    python tools/demo/alert_demo_db.py --source machinex-app.db --out machinex-alert-demo.db
    python UI/backend/app.py --port 8013 --db machinex-alert-demo.db

What it does, and nothing else:
  1. copies --source into --out with SQLite's online backup API (the source is
     opened read-only; --out must not exist yet and must differ from --source);
  2. checks that trg_telemetry_check_alert_rules is installed in the copy;
  3. INSERTs a handful of readings for two machines, all timestamped AFTER the
     end of the 2015 dataset (2016-01-01 06:00), with plain
     `INSERT INTO telemetry`: every alert is opened by the database trigger,
     none is written by this script;
  4. checks that every historical reading (ts <= 2016-01-01 06:00) is unchanged
     and prints the alerts the trigger opened.

The demonstration readings are not historical data. The interface marks
alerts raised after the dataset as "after the 2015 data"; tick "All dates" in
Predictive maintenance -> Recorded alerts to see them. Delete the copy when the
demonstration is over; the source database is never changed.
"""
import argparse
import hashlib
import sqlite3
import sys
from pathlib import Path

TRIGGER = "trg_telemetry_check_alert_rules"
DATA_END = "2016-01-01 06:00:00"
METRICS = ("volt", "rotate", "pressure", "vibration")


def history_digest(conn) -> tuple:
    h = hashlib.sha256()
    n = 0
    for row in conn.execute("SELECT telemetry_id, machine_id, ts, volt, rotate, pressure, vibration FROM telemetry "
                            "WHERE ts <= ? ORDER BY telemetry_id", (DATA_END,)):
        h.update(repr(row).encode())
        n += 1
    return n, h.hexdigest()


def week_means(conn, machine_id: int) -> dict:
    """Mean of each sensor over the machine's last 7 days of data: a 'normal' reading for the demo."""
    r = conn.execute(f"""SELECT {', '.join(f'AVG({m})' for m in METRICS)} FROM telemetry
                         WHERE machine_id = ? AND ts > datetime(?, '-7 days') AND ts <= ?""",
                     (machine_id, DATA_END, DATA_END)).fetchone()
    return {m: round(v, 2) for m, v in zip(METRICS, r)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", type=Path, required=True, help="the extended application's database (read only)")
    ap.add_argument("--out", type=Path, required=True, help="new demonstration database (must not exist)")
    ap.add_argument("--machine", type=int, default=17, help="machine for the vibration scenario (default 17)")
    args = ap.parse_args()

    src, out = args.source.resolve(), args.out.resolve()
    if not src.is_file():
        sys.exit(f"source not found: {src}")
    if out.exists():
        sys.exit(f"refusing to overwrite an existing file: {out}")
    if out == src:
        sys.exit("--out must be a different file from --source")

    s = sqlite3.connect(f"{src.as_uri()}?mode=ro", uri=True)
    d = sqlite3.connect(out)
    s.backup(d)
    s.close()
    d.execute("PRAGMA foreign_keys = ON")
    if not d.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = ?", (TRIGGER,)).fetchone():
        d.close()
        out.unlink()
        sys.exit(f"{TRIGGER} is not installed in the source database; nothing created")
    before_hist = history_digest(d)
    if d.execute("SELECT COUNT(*) FROM telemetry WHERE ts > ?", (DATA_END,)).fetchone()[0]:
        print("note: the source already holds readings after the historical period")
    before_alerts = d.execute("SELECT COALESCE(MAX(alert_id), 0) FROM alert").fetchone()[0]

    m1 = args.machine
    m2 = d.execute("SELECT MIN(machine_id) FROM machine WHERE plant_id = (SELECT MAX(plant_id) FROM plant)").fetchone()[0]
    for mid in (m1, m2):
        if not d.execute("SELECT 1 FROM machine WHERE machine_id = ?", (mid,)).fetchone():
            sys.exit(f"machine {mid} not found")
    n1, n2 = week_means(d, m1), week_means(d, m2)
    # (machine, time, sensor values, what the trigger is expected to do)
    steps = [
        (m1, "2016-01-01 07:00:00", n1, "normal reading (7-day means): no alert"),
        (m1, "2016-01-01 08:00:00", {**n1, "vibration": 75.0}, "vibration 75 > 55 and > +30 % of baseline: alerts open"),
        (m1, "2016-01-01 09:00:00", {**n1, "vibration": 80.0}, "second breach while the alerts are open: no duplicate"),
        (m2, "2016-01-01 08:00:00", {**n2, "pressure": 55.0}, "pressure 55 < 65: alert opens"),
    ]
    print(f"Demonstration copy: {out.name} (source unchanged). Readings inserted AFTER {DATA_END}:")
    for mid, ts, v, expect in steps:
        last = d.execute("SELECT COALESCE(MAX(alert_id), 0) FROM alert").fetchone()[0]
        with d:
            d.execute("INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (?, ?, ?, ?, ?, ?)",
                      (mid, ts, v["volt"], v["rotate"], v["pressure"], v["vibration"]))
        opened = [r[0] for r in d.execute(
            "SELECT r.rule_code FROM alert a JOIN alert_rule r USING (alert_rule_id) WHERE a.alert_id > ? ORDER BY a.alert_id",
            (last,))]
        print(f"  machine {mid:3d} {ts}  {', '.join(f'{k}={v[k]}' for k in METRICS)}")
        print(f"      expected: {expect}; trigger opened: {', '.join(opened) or 'nothing'}")

    after_hist = history_digest(d)
    if after_hist != before_hist:
        sys.exit("historical readings changed: this must never happen")
    print(f"Historical readings unchanged: {after_hist[0]:,} rows, sha256 {after_hist[1][:16]}...")
    print("integrity_check:", d.execute("PRAGMA integrity_check").fetchone()[0],
          "| foreign_key_check violations:", len(d.execute("PRAGMA foreign_key_check").fetchall()))
    for r in d.execute("""SELECT a.alert_id, a.machine_id, r.rule_code, a.triggered_ts, a.observed_value, a.status
                          FROM alert a JOIN alert_rule r USING (alert_rule_id) WHERE a.alert_id > ? ORDER BY a.alert_id""",
                       (before_alerts,)):
        print("  alert", tuple(r))
    d.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
