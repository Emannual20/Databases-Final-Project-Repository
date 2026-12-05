#!/usr/bin/env python3
"""
MachineX database tool (deployment): consistent backup, integrity check, counts.

    python3 machinex_db.py check   DB              integrity, foreign keys, counts, identities
    python3 machinex_db.py backup  DB  DIR [KEEP]  online backup (SQLite backup API) -> DIR/machinex-<UTC>.db.gz
    python3 machinex_db.py restore BACKUP.db.gz DB stop the service first; keeps DB as DB.before-restore-<UTC>

Standard library only. `check` opens the database read-only.
"""
import gzip
import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

COUNTS = ["plant", "machine", "technician", "technician_assignment", "plant_supply", "product_series", "alert_rule",
          "telemetry", "error_event", "failure_event", "maintenance_event", "alert", "work_order", "quarantine",
          "operational_scenario", "state_interval", "stop_episode", "activity_interval", "production_count",
          "plant_layout", "machine_layout", "plant_location", "maintenance_plan"]


def ro(db):
    return sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True)


def check(db) -> dict:
    c = ro(db)
    try:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        out = {
            "user_version": c.execute("PRAGMA user_version").fetchone()[0],
            "integrity_check": c.execute("PRAGMA integrity_check").fetchone()[0],
            "foreign_key_violations": len(c.execute("PRAGMA foreign_key_check").fetchall()),
            "counts": {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in COUNTS if t in tables},
            "plants": c.execute("SELECT plant_id, city, state FROM plant ORDER BY 1").fetchall(),
            "technicians": [r[0] for r in c.execute("SELECT full_name FROM technician ORDER BY technician_id")],
            "machine_17": c.execute("SELECT m.machine_name, p.city FROM machine m JOIN plant p USING (plant_id) "
                                    "WHERE machine_id = 17").fetchone(),
        }
    finally:
        c.close()
    out["ok"] = out["integrity_check"] == "ok" and out["foreign_key_violations"] == 0
    return out


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def backup(db, folder, keep=7) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw = folder / f"machinex-{stamp}.db"
    src, dst = ro(db), sqlite3.connect(raw)
    try:
        src.backup(dst)                      # consistent snapshot even while the app is running
    finally:
        dst.close()
        src.close()
    res = check(raw)
    if not res["ok"]:
        raw.unlink()
        raise SystemExit(f"backup failed its integrity check: {res}")
    gz = raw.with_suffix(".db.gz")
    with open(raw, "rb") as f, gzip.open(gz, "wb", compresslevel=6) as g:
        shutil.copyfileobj(f, g)
    (folder / f"{gz.name}.json").write_text(json.dumps({"source": str(db), "sha256_uncompressed": sha256(raw), **res},
                                                       indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    raw.unlink()
    for old in sorted(folder.glob("machinex-*.db.gz"))[:-keep]:
        old.unlink()
        Path(f"{old}.json").unlink(missing_ok=True)
    return gz


def restore(gz, db):
    db = Path(db)
    tmp = db.with_suffix(".restoring")
    with gzip.open(gz, "rb") as g, open(tmp, "wb") as f:
        shutil.copyfileobj(g, f)
    res = check(tmp)
    if not res["ok"]:
        tmp.unlink()
        raise SystemExit(f"backup is damaged, nothing changed: {res}")
    if db.exists():
        keep = db.with_name(f"{db.name}.before-restore-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}")
        shutil.copy2(db, keep)
        print(f"previous database kept as {keep}")
    shutil.copymode(db, tmp) if db.exists() else None
    tmp.replace(db)
    print(f"restored {gz} -> {db}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "check" and len(sys.argv) == 3:
        r = check(sys.argv[2])
        print(json.dumps(r, indent=1, ensure_ascii=False, default=str))
        sys.exit(0 if r["ok"] else 1)
    elif cmd == "backup" and len(sys.argv) in (4, 5):
        print(backup(sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) == 5 else 7))
    elif cmd == "restore" and len(sys.argv) == 4:
        restore(sys.argv[2], sys.argv[3])
    else:
        print(__doc__)
        sys.exit(2)
