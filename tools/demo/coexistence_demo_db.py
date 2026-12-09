"""
Demonstration database for the coexistence of the two alert systems:

  * immediate condition monitoring: Person 5's trigger trg_telemetry_check_alert_rules
    (T-15, Aron), which checks each inserted telemetry reading;
  * predictive maintenance: the daily check-in (UI/backend/predictive.py, Rayan),
    which compares the 24-hour average with the 7-day baseline at 06:00.

It works on a NEW COPY only:

    python tools/demo/coexistence_demo_db.py --source machinex-app.db --out machinex-coexistence-demo.db
    python UI/backend/app.py --port 8013 --db machinex-coexistence-demo.db

What it does, and nothing else:
  1. copies --source into --out with SQLite's online backup API (the source is
     opened read-only; --out must not exist yet and must differ from --source);
  2. applies migration 007 to the copy (skip with --no-migrate, used only to
     reproduce the conflicts with the schema.sql trigger), and with
     --source-aware also migration 008 (one active alert per machine, rule
     and source);
  3. replays the GENUINE readings of the week before the demonstration morning
     (default 2015-03-31 06:00) through the trigger: the rows are deleted and
     inserted again, unchanged and with the same telemetry_id, in time order.
     This is what `ingest.py --with-alert-triggers` does for the whole history
     ("the trigger was live during that week"); the trigger opens every alert,
     none is written by this script;
  4. checks that the telemetry table is identical afterwards (row count and
     SHA-256 over every row) and prints the alerts the trigger opened.

  5. only with --record-tasks: runs the daily check-in for that morning,
     predictive.generate, exactly what the administrator's "Record tasks"
     button runs, and prints what it recorded.

No reading is invented or changed. Without --record-tasks the daily check-in is
NOT run: an administrator presses "Record tasks" during the demonstration.
Delete the copy when the demonstration is over; the source is never changed.
"""
import argparse
import hashlib
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "UI" / "backend"))

TRIGGER = "trg_telemetry_check_alert_rules"


def telemetry_digest(conn) -> tuple:
    h = hashlib.sha256()
    n = 0
    for row in conn.execute("SELECT * FROM telemetry ORDER BY telemetry_id"):
        h.update(repr(row).encode())
        n += 1
    return n, h.hexdigest()


def replay_week(conn, morning: str, days: int) -> dict:
    """Delete and re-insert, unchanged and in time order, every reading in (morning - days, morning]."""
    end = f"{morning} 06:00:00"
    start = (datetime.fromisoformat(end) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    cols = [r[1] for r in conn.execute("PRAGMA table_info(telemetry)")]
    rows = conn.execute(f"SELECT {', '.join(cols)} FROM telemetry WHERE ts > ? AND ts <= ? ORDER BY ts, machine_id",
                        (start, end)).fetchall()
    used = conn.execute("SELECT COUNT(*) FROM alert a JOIN telemetry t ON t.telemetry_id = a.telemetry_id "
                        "WHERE t.ts > ? AND t.ts <= ?", (start, end)).fetchone()[0]
    if used:
        raise SystemExit(f"refusing: {used} alerts already reference readings of that week")
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM telemetry WHERE ts > ? AND ts <= ?", (start, end))
        conn.executemany(f"INSERT INTO telemetry ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", rows)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"from_exclusive": start, "to_inclusive": end, "readings_replayed": len(rows)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", type=Path, required=True, help="the extended application's database (read only, v6)")
    ap.add_argument("--out", type=Path, required=True, help="new demonstration database (must not exist)")
    ap.add_argument("--morning", default="2015-03-31", help="demonstration morning (default 2015-03-31)")
    ap.add_argument("--days", type=int, default=7, help="days of readings replayed through the trigger (default 7)")
    ap.add_argument("--no-migrate", action="store_true",
                    help="keep the schema.sql trigger (only to reproduce the conflicts; not for the demonstration)")
    ap.add_argument("--source-aware", action="store_true",
                    help="also apply migration 008 (one active alert per machine, rule and source)")
    ap.add_argument("--record-tasks", action="store_true",
                    help="afterwards run the daily check-in for the morning (what Record tasks does)")
    args = ap.parse_args()
    if args.source_aware and args.no_migrate:
        raise SystemExit("--source-aware needs migration 007; do not combine it with --no-migrate")

    src, out = args.source.resolve(), args.out.resolve()
    if src == out:
        raise SystemExit("refusing: --out is the source database")
    if out.exists():
        raise SystemExit(f"refusing: {out} already exists (this script never overwrites a database)")
    if not 1 <= args.days <= 7:
        raise SystemExit("--days must be 1..7")
    datetime.fromisoformat(args.morning)

    s = sqlite3.connect(f"{src.as_uri()}?mode=ro", uri=True)
    d = sqlite3.connect(out)
    s.backup(d)
    s.close()
    d.close()
    print(f"copied {src.name} -> {out}")

    if not args.no_migrate:
        from industrial import migrate
        migrate.migrate_v7(out)
        if args.source_aware:
            migrate.migrate_v8(out)

    conn = sqlite3.connect(out, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = ?", (TRIGGER,)).fetchone() is None:
        raise SystemExit(f"{TRIGGER} is not installed in the copy; nothing to demonstrate")
    before = telemetry_digest(conn)
    info = replay_week(conn, args.morning, args.days)
    after = telemetry_digest(conn)
    if before != after:
        raise SystemExit("telemetry changed during the replay: delete the copy")
    print(f"replayed {info['readings_replayed']} genuine readings in ({info['from_exclusive']}, {info['to_inclusive']}]; "
          f"telemetry identical ({after[0]} rows, sha256 {after[1][:16]}...)")
    for code, mode, n in conn.execute("""
            SELECT r.rule_code, {mode}, COUNT(a.alert_id) FROM alert_rule r
            LEFT JOIN alert a ON a.alert_rule_id = r.alert_rule_id
            GROUP BY r.alert_rule_id ORDER BY r.alert_rule_id""".format(
            mode="r.evaluation_mode" if not args.no_migrate else "'(no column)'")):
        print(f"  {code:<18} {mode:<14} {n:>4} alerts opened by the trigger")
    if args.record_tasks:
        import predictive
        conn.close()
        conn = sqlite3.connect(out)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        print(f"Record tasks for {args.morning}: {predictive.generate(conn, predictive.parse_day(args.morning))}")
    print(f"integrity_check: {conn.execute('PRAGMA integrity_check').fetchone()[0]}")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
