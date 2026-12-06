"""
ingest.py  |  Owner: Person 2 (Ingestion engineer), validation rules: Person 3

Builds machinex.db from the five source CSV files. Safe to run again:
every insert uses ON CONFLICT DO NOTHING on the table's natural key, so a
second run adds 0 rows.

What it does, in order:
  1. Creates the database from schema.sql and seed.sql if it is new.
  2. Downloads the CSVs (data/download.py) if data/raw/ is incomplete.
  3. Loads machines, telemetry, errors, failures and maintenance.
     Every row is checked against docs/data-contract.md first. A row that
     fails goes to the quarantine table with the reason; loading carries on.
  4. Creates the query indexes from indexes.sql (Person 4) after the load,
     so they do not slow down the bulk insert.
  5. Prints counts and throughput (evidence for docs/benchmarks/).

Run from the project root:
    uv run python ingest.py                       # build or top up machinex.db
    uv run python ingest.py --rebuild             # delete and build from scratch
    uv run python ingest.py --raw tests/fixtures/dirty --db demo.db --rebuild
                                                  # show the quarantine on bad data
"""
import argparse
import csv
import math
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCHEMA_FILE = ROOT / "schema.sql"
SEED_FILE = ROOT / "seed.sql"
INDEX_FILE = ROOT / "indexes.sql"   # Person 4's query indexes (T-16), kept out of schema.sql
SCHEMA_VERSION = 3
BATCH_SIZE = 10_000
TS_FORMAT = "%Y-%m-%d %H:%M:%S"

MODEL_RE = re.compile(r"^model[1-4]$")
ERROR_RE = re.compile(r"^error[1-5]$")
COMPONENT_RE = re.compile(r"^comp[1-4]$")

# Expected header of each source file (data contract).
HEADERS = {
    "PdM_machines.csv":  ["machineID", "model", "age"],
    "PdM_telemetry.csv": ["datetime", "machineID", "volt", "rotate", "pressure", "vibration"],
    "PdM_errors.csv":    ["datetime", "machineID", "errorID"],
    "PdM_failures.csv":  ["datetime", "machineID", "failure"],
    "PdM_maint.csv":     ["datetime", "machineID", "comp"],
}


class BadRow(ValueError):
    """A row that breaks the data contract. The message is the quarantine reason."""


# ---------------------------------------------------------------------
# Field checks (docs/data-contract.md)
# ---------------------------------------------------------------------

def check_ts(value: str) -> str:
    try:
        datetime.strptime(value, TS_FORMAT)
    except ValueError:
        raise BadRow(f"timestamp {value!r} is not YYYY-MM-DD HH:MM:SS") from None
    return value


def check_int(value: str, name: str, minimum: int = 0) -> int:
    try:
        number = int(value)
    except ValueError:
        raise BadRow(f"{name} {value!r} is not a whole number") from None
    if number < minimum:
        raise BadRow(f"{name} {number} is below {minimum}")
    return number


def check_reading(value: str, name: str) -> float:
    try:
        number = float(value)
    except ValueError:
        raise BadRow(f"{name} {value!r} is not a number") from None
    if not math.isfinite(number) or number < 0:
        raise BadRow(f"{name} {value!r} must be a finite number >= 0")
    return number


def check_code(value: str, pattern: re.Pattern, name: str) -> str:
    if not pattern.match(value):
        raise BadRow(f"{name} {value!r} is not a known code")
    return value


def check_known_machine(machine_id: int, known: set) -> int:
    if machine_id not in known:
        raise BadRow(f"machineID {machine_id} is not in PdM_machines.csv")
    return machine_id


# ---------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------

def connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, isolation_level=None)  # we manage transactions ourselves
    conn.execute("PRAGMA foreign_keys = ON")               # SQLite does not enforce FKs by default
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == SCHEMA_VERSION:
        return
    if version != 0:
        sys.exit(f"Database has schema version {version}, expected {SCHEMA_VERSION}. "
                 "Run again with --rebuild.")
    conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    conn.executescript(SEED_FILE.read_text(encoding="utf-8"))
    conn.execute("PRAGMA foreign_keys = ON")  # executescript may reset connection state
    print(f"Created schema v{SCHEMA_VERSION} and seed data")


def ensure_indexes(conn: sqlite3.Connection) -> None:
    """Create the query indexes from indexes.sql (Person 4, T-16) after the load.

    Building an index once over the loaded rows is faster than updating it on
    every insert. Every statement uses IF NOT EXISTS, so a second run changes
    nothing, and an existing machinex.db gets the indexes without a rebuild.
    """
    if not INDEX_FILE.exists():
        return
    start = time.perf_counter()
    conn.executescript(INDEX_FILE.read_text(encoding="utf-8"))
    conn.execute("PRAGMA foreign_keys = ON")  # executescript may reset connection state
    print(f"Indexes from {INDEX_FILE.name} ready in {time.perf_counter() - start:.2f} s")


def quarantine(conn, source_file: str, line_no: int, row: list, reason: str) -> None:
    conn.execute(
        "INSERT INTO quarantine (source_file, line_no, raw_line, reason) VALUES (?, ?, ?, ?) "
        "ON CONFLICT (source_file, line_no) DO NOTHING",
        (source_file, line_no, ",".join(row), reason),
    )


def insert_batch(conn, sql: str, batch: list, source_file: str) -> None:
    """Insert a batch of (line_no, raw_row, values). If the database rejects
    the batch (a CHECK or FK the contract did not catch), retry row by row
    and quarantine only the offending rows."""
    try:
        conn.execute("SAVEPOINT batch")
        conn.executemany(sql, [values for _, _, values in batch])
        conn.execute("RELEASE batch")
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK TO batch")
        conn.execute("RELEASE batch")
        for line_no, raw, values in batch:
            try:
                conn.execute(sql, values)
            except sqlite3.IntegrityError as exc:
                quarantine(conn, source_file, line_no, raw, f"rejected by database: {exc}")


def read_rows(path: Path):
    """Yield (line_no, row) after checking the header. Exits cleanly on a missing
    file, a wrong header, or a file that is not readable CSV text."""
    if not path.exists():
        sys.exit(f"Missing file: {path}\nRun 'uv run python data/download.py' or check --raw.")
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        try:
            header = next(reader, None)
            expected = HEADERS[path.name]
            if header != expected:
                sys.exit(f"{path.name}: header {header} does not match the contract {expected}")
            for row in reader:
                if not row:          # blank line
                    continue
                yield reader.line_num, row
        except (csv.Error, UnicodeDecodeError) as exc:
            raise SystemExit(f"{path.name}: unreadable near line {reader.line_num} ({exc}). "
                             "Nothing from this file was committed.") from None


def count_rows(conn, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # table names are constants


def load_file(conn, path: Path, table: str, sql: str, parse, expected_fields: int) -> dict:
    """Validate and insert one CSV file inside one transaction."""
    stats = {"read": 0}
    q_before = count_rows(conn, "quarantine")
    rows_before = count_rows(conn, table)
    started = time.perf_counter()
    batch = []
    conn.execute("BEGIN")
    try:
        for line_no, row in read_rows(path):
            stats["read"] += 1
            try:
                if len(row) != expected_fields:
                    raise BadRow(f"expected {expected_fields} fields, found {len(row)}")
                batch.append((line_no, row, parse(row)))
            except BadRow as exc:
                quarantine(conn, path.name, line_no, row, str(exc))
            if len(batch) >= BATCH_SIZE:
                insert_batch(conn, sql, batch, path.name)
                batch = []
        if batch:
            insert_batch(conn, sql, batch, path.name)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    stats["seconds"] = time.perf_counter() - started
    stats["quarantined_new"] = count_rows(conn, "quarantine") - q_before
    stats["inserted"] = count_rows(conn, table) - rows_before
    return stats


# ---------------------------------------------------------------------
# Machines: place each source machine in a RICE & SHINE plant
# ---------------------------------------------------------------------

def place_machines(conn, machines: list) -> list:
    """Return (machine_id, model, age, plant_id, machine_name) for each machine.

    Rule (docs/data-contract.md): per machine type, take the machines in
    machine_id order and deal them round-robin over the plants that host
    that type (plant_id order). Names are '<short name> <n>', counted per
    plant and type. The rule is deterministic, so every rebuild gives every
    machine the same plant and name.
    """
    hosts = {}
    for model, plant_id in conn.execute(
            "SELECT source_model, plant_id FROM plant_machine_type ORDER BY source_model, plant_id"):
        hosts.setdefault(model, []).append(plant_id)
    short = dict(conn.execute("SELECT source_model, short_name FROM machine_type"))

    placed, counters = [], {}
    by_model = {}
    for machine_id, model, age in sorted(machines):
        by_model.setdefault(model, []).append((machine_id, age))
    for model, items in by_model.items():
        plants = hosts.get(model)
        if not plants:
            continue  # unknown type: the insert below quarantines it via the FK
        for i, (machine_id, age) in enumerate(items):
            plant_id = plants[i % len(plants)]
            counters[(plant_id, model)] = counters.get((plant_id, model), 0) + 1
            name = f"{short[model]} {counters[(plant_id, model)]}"
            placed.append((machine_id, model, age, plant_id, name))
    return placed


def load_machines(conn, path: Path) -> tuple[dict, set]:
    stats = {"read": 0}
    q_before = count_rows(conn, "quarantine")
    rows_before = count_rows(conn, "machine")
    started = time.perf_counter()
    good, raw_by_id = [], {}
    conn.execute("BEGIN")
    try:
        for line_no, row in read_rows(path):
            stats["read"] += 1
            try:
                if len(row) != 3:
                    raise BadRow(f"expected 3 fields, found {len(row)}")
                machine_id = check_int(row[0], "machineID", minimum=1)
                model = check_code(row[1], MODEL_RE, "model")
                age = check_int(row[2], "age")
                if machine_id in raw_by_id:
                    raise BadRow(f"machineID {machine_id} appears twice")
                good.append((machine_id, model, age))
                raw_by_id[machine_id] = (line_no, row)
            except BadRow as exc:
                quarantine(conn, path.name, line_no, row, str(exc))
        sql = ("INSERT INTO machine (machine_id, model, age_years, plant_id, machine_name) "
               "VALUES (?, ?, ?, ?, ?) ON CONFLICT (machine_id) DO NOTHING")
        batch = [(*raw_by_id[m[0]], m) for m in place_machines(conn, good)]
        insert_batch(conn, sql, batch, path.name)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    stats["seconds"] = time.perf_counter() - started
    stats["quarantined_new"] = count_rows(conn, "quarantine") - q_before
    stats["inserted"] = count_rows(conn, "machine") - rows_before
    known = {r[0] for r in conn.execute("SELECT machine_id FROM machine")}
    return stats, known


# ---------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------

def ensure_raw_files(raw_dir: Path, allow_download: bool) -> None:
    missing = [name for name in HEADERS if not (raw_dir / name).exists()]
    if not missing:
        return
    default_raw = (ROOT / "data" / "raw").resolve()
    if allow_download and raw_dir.resolve() == default_raw:
        print(f"Missing {', '.join(missing)}: running data/download.py")
        result = subprocess.run([sys.executable, str(ROOT / "data" / "download.py")])
        if result.returncode != 0:
            sys.exit("Download failed. See the messages above.")
        return
    sys.exit(f"Missing in {raw_dir}: {', '.join(missing)}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Load the source CSVs into machinex.db")
    parser.add_argument("--db", type=Path, default=ROOT / "machinex.db", help="database file")
    parser.add_argument("--raw", type=Path, default=ROOT / "data" / "raw", help="folder with the CSVs")
    parser.add_argument("--rebuild", action="store_true", help="delete the database first")
    parser.add_argument("--no-download", action="store_true", help="never download missing files")
    parser.add_argument(
        "--with-alert-triggers",
        action="store_true",
        help="keep AFTER INSERT ON telemetry alert trigger enabled during bulk load "
             "(default: disabled during historical bulk load, re-enabled afterward; "
             "switch for Person 6 trigger-cost benchmark)",
    )
    args = parser.parse_args(argv)

    ensure_raw_files(args.raw, allow_download=not args.no_download)
    if args.rebuild and args.db.exists():
        args.db.unlink()
        print(f"Deleted {args.db.name}")

    conn = connect(args.db)
    try:
        ensure_schema(conn)

        # Bulk-load decision (Persons 2, 5 & 6): historical CSV ingestion disables
        # the row-level alert trigger by default so 876k rows load at full speed
        # without flooding alerts for 2015 history, then re-enables the trigger
        # afterward for live readings. Passing --with-alert-triggers keeps it ON
        # during the load so Person 6 can measure per-row trigger overhead.
        trigger_def_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'trigger' "
            "AND name = 'trg_telemetry_check_alert_rules'"
        ).fetchone()
        trigger_sql = trigger_def_row[0] if trigger_def_row else None
        if trigger_sql and not args.with_alert_triggers:
            conn.execute("DROP TRIGGER IF EXISTS trg_telemetry_check_alert_rules")

        report = []
        stats, known = load_machines(conn, args.raw / "PdM_machines.csv")
        report.append(("PdM_machines.csv", stats))

        def telemetry(row):
            return (check_ts(row[0]), check_known_machine(check_int(row[1], "machineID", 1), known),
                    check_reading(row[2], "volt"), check_reading(row[3], "rotate"),
                    check_reading(row[4], "pressure"), check_reading(row[5], "vibration"))

        def event(pattern, name):
            def parse(row):
                return (check_ts(row[0]), check_known_machine(check_int(row[1], "machineID", 1), known),
                        check_code(row[2], pattern, name))
            return parse

        jobs = [
            ("PdM_telemetry.csv", "telemetry", 6, telemetry,
             "INSERT INTO telemetry (ts, machine_id, volt, rotate, pressure, vibration) "
             "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (machine_id, ts) DO NOTHING"),
            ("PdM_errors.csv", "error_event", 3, event(ERROR_RE, "errorID"),
             "INSERT INTO error_event (ts, machine_id, error_code) VALUES (?, ?, ?) "
             "ON CONFLICT (machine_id, ts, error_code) DO NOTHING"),
            ("PdM_failures.csv", "failure_event", 3, event(COMPONENT_RE, "failure"),
             "INSERT INTO failure_event (ts, machine_id, component_code) VALUES (?, ?, ?) "
             "ON CONFLICT (machine_id, ts, component_code) DO NOTHING"),
            ("PdM_maint.csv", "maintenance_event", 3, event(COMPONENT_RE, "comp"),
             "INSERT INTO maintenance_event (ts, machine_id, component_code) VALUES (?, ?, ?) "
             "ON CONFLICT (machine_id, ts, component_code) DO NOTHING"),
        ]
        for name, table, fields, parse, sql in jobs:
            report.append((name, load_file(conn, args.raw / name, table, sql, parse, fields)))
        ensure_indexes(conn)

        print(f"\n{'file':<20}{'rows read':>11}{'inserted':>11}{'skipped':>10}{'quarantined':>13}{'seconds':>10}{'rows/s':>11}")
        for name, s in report:
            rate = s["read"] / s["seconds"] if s["seconds"] > 0 else 0
            skipped = s["read"] - s["inserted"] - s["quarantined_new"]  # already in the database (or already quarantined)
            print(f"{name:<20}{s['read']:>11,}{s['inserted']:>11,}{skipped:>10,}{s['quarantined_new']:>13,}"
                  f"{s['seconds']:>10.2f}{rate:>11,.0f}")
        total_q = conn.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0]
        print(f"\nRows in quarantine (all runs): {total_q}. Rows already present were skipped, "
              "so a second run inserts 0.")
        print("\nMachines per plant:")
        for city, n in conn.execute(
                "SELECT p.city, COUNT(m.machine_id) FROM plant p LEFT JOIN machine m "
                "ON m.plant_id = p.plant_id GROUP BY p.plant_id ORDER BY p.plant_id"):
            print(f"  {city:<10} {n:>3}")
        if trigger_sql and not args.with_alert_triggers:
            conn.execute(trigger_sql)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
