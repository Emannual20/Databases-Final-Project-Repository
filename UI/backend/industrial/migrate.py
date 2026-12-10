"""
Non-destructive schema v4 migration for a DEVELOPMENT copy of machinex.db.

    python UI/backend/industrial/migrate.py --source <runtime machinex.db> --db <new dev db>
    python UI/backend/industrial/migrate.py --db <dev db>                 # migrate an existing copy

Safety rules:
  * --source is opened read-only and copied with SQLite's online backup
    API (a consistent snapshot even while the original app is running).
  * An existing --db is never overwritten by --source.
  * The migration refuses to run on a database whose path equals --protect
    (default: the runtime database of the original app, if given).
  * Before and after, every ORIGINAL table is fingerprinted (row count +
    SHA-256 over all rows in primary-key order). The run fails if any
    original table changed.
  * Everything runs in transactions; integrity_check and foreign_key_check
    run at the end.
"""
import argparse
import hashlib
import json
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(BACKEND))

from industrial import generator, network, rules  # noqa: E402

SCHEMA_DIR = BACKEND.parent.parent / "MachineX-schema"
MIGRATION = SCHEMA_DIR / "migrations" / "004_industrial_extension.sql"
MIGRATION_V5 = SCHEMA_DIR / "migrations" / "005_story_alignment.sql"
MIGRATION_V6 = SCHEMA_DIR / "migrations" / "006_work_order_transitions.sql"
MIGRATION_V7 = SCHEMA_DIR / "migrations" / "007_alert_evaluation_mode.sql"
MIGRATION_V8 = SCHEMA_DIR / "migrations" / "008_alert_source_aware_uniqueness.sql"
STATUS_TRIGGER = "trg_work_order_status_transitions"
ALERT_TRIGGER = "trg_telemetry_check_alert_rules"
TEAM_ALERT_INDEX = "ux_alert_one_active_per_rule"
SOURCE_ALERT_INDEX = "ux_alert_one_active_per_rule_source"
SOURCE_GUARD_TRIGGER = "trg_alert_source_is_permanent"
ORIGINAL_TABLES = ["plant", "machine_type", "plant_machine_type", "product_series", "plant_supply", "machine",
                   "component", "technician", "technician_assignment", "alert_rule", "telemetry", "error_event",
                   "failure_event", "maintenance_event", "alert", "work_order", "quarantine"]
SOURCE_TABLES = ["telemetry", "error_event", "failure_event", "maintenance_event"]

DEFAULT_SCENARIOS = [
    {"code": "baseline-2015h1", "name": "Baseline operations · Jan–Jun 2015", "profile": "normal",
     "seed": 20150101, "start_day": "2015-01-01", "end_day": "2015-06-30"},
    {"code": "breakdowns-spring", "name": "Frequent breakdowns · Mar–Apr 2015", "profile": "frequent_breakdowns",
     "seed": 777, "start_day": "2015-03-01", "end_day": "2015-04-30"},
    {"code": "tech-shortage-spring", "name": "Technician shortage · Mar–Apr 2015", "profile": "technician_shortage",
     "seed": 4242, "start_day": "2015-03-01", "end_day": "2015-04-30"},
]

SENSOR_DAY_SQL = """
INSERT INTO sensor_day
SELECT machine_id, date(ts, '-6 hours', '-1 seconds', '+1 day') AS report_day, COUNT(*),
       SUM(volt), SUM(volt * volt), MIN(volt), MAX(volt),
       SUM(rotate), SUM(rotate * rotate), MIN(rotate), MAX(rotate),
       SUM(pressure), SUM(pressure * pressure), MIN(pressure), MAX(pressure),
       SUM(vibration), SUM(vibration * vibration), MIN(vibration), MAX(vibration)
FROM telemetry
GROUP BY machine_id, report_day
"""


def fingerprint(conn, table: str) -> dict:
    pk = [r[1] for r in sorted(conn.execute(f"PRAGMA table_info({table})"), key=lambda r: r[5]) if r[5]]
    order = ", ".join(pk) if pk else "rowid"
    h, n = hashlib.sha256(), 0
    for row in conn.execute(f"SELECT * FROM {table} ORDER BY {order}"):
        h.update(repr(tuple(row)).encode())
        n += 1
    return {"rows": n, "sha256": h.hexdigest()}


def backup(source: Path, target: Path):
    if target.exists():
        raise SystemExit(f"refusing to overwrite existing {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    src.backup(dst)
    dst.close()
    src.close()


def migrate(db: Path, scenarios=True, log=print) -> dict:
    conn = sqlite3.connect(db, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    report = {"database": str(db), "started_at": datetime.now().isoformat(timespec="seconds"), "steps": []}
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version >= 4:
        log(f"already at schema v{version}; nothing to migrate")
        report["skipped"] = True
        return report
    if version != 3:
        raise SystemExit(f"expected schema v3, found v{version}")

    t = time.perf_counter()
    before = {tb: fingerprint(conn, tb) for tb in ORIGINAL_TABLES}
    report["steps"].append(("fingerprint original tables", round(time.perf_counter() - t, 2)))
    log(f"fingerprinted {len(before)} original tables")

    sql = MIGRATION.read_text(encoding="utf-8")
    checksum = hashlib.sha256(sql.encode()).hexdigest()
    t = time.perf_counter()
    conn.executescript("BEGIN;\n" + sql + f"""
        INSERT INTO schema_migration (version, name, checksum, applied_at)
        VALUES (4, '004_industrial_extension', '{checksum}', '{datetime.now():%Y-%m-%d %H:%M:%S}');
        PRAGMA user_version = 4;
        COMMIT;""")
    report["steps"].append(("apply 004_industrial_extension.sql", round(time.perf_counter() - t, 2)))
    log("schema v4 applied")

    t = time.perf_counter()
    with conn:
        conn.execute(SENSOR_DAY_SQL)
    n = conn.execute("SELECT COUNT(*) FROM sensor_day").fetchone()[0]
    report["steps"].append((f"build sensor_day ({n} rows)", round(time.perf_counter() - t, 2)))
    log(f"sensor_day: {n} rows")

    t = time.perf_counter()
    plants, machines = network.compute_layout(conn)
    with conn:
        conn.executemany("INSERT INTO plant_layout (plant_id, width_m, depth_m, note) VALUES (?, ?, ?, ?)", plants)
        conn.executemany("""INSERT INTO machine_layout (machine_id, plant_id, zone_code, x_m, z_m, rotation_deg)
                            VALUES (?, ?, ?, ?, ?, ?)""", machines)
    report["steps"].append((f"schematic layout ({len(machines)} machines)", round(time.perf_counter() - t, 2)))

    if scenarios:
        for s in DEFAULT_SCENARIOS:
            t = time.perf_counter()
            res = generator.generate(conn, **s)
            report["steps"].append((f"scenario {s['code']}: {res['validation']['counts']}", round(time.perf_counter() - t, 2)))
            log(f"scenario {s['code']} generated in {res['generation_ms']} ms: {res['validation']['counts']}")

    conn.execute("ANALYZE")
    after = {tb: fingerprint(conn, tb) for tb in ORIGINAL_TABLES}
    changed = [tb for tb in ORIGINAL_TABLES if before[tb] != after[tb]]
    report["original_tables"] = before
    report["original_tables_changed"] = changed
    report["integrity_check"] = conn.execute("PRAGMA integrity_check").fetchone()[0]
    report["foreign_key_violations"] = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    report["user_version"] = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    if changed:
        raise SystemExit(f"ORIGINAL TABLES CHANGED: {changed}")
    if report["integrity_check"] != "ok" or report["foreign_key_violations"]:
        raise SystemExit(f"integrity problem: {report['integrity_check']}, fk={report['foreign_key_violations']}")
    log("original tables unchanged; integrity_check ok; no foreign-key violations")
    return report


# Company tables that must equal the APPROVED schema.sql + seed.sql after v5.
COMPANY_TABLES = ["plant", "machine_type", "plant_machine_type", "product_series", "plant_supply",
                  "component", "technician", "technician_assignment"]
# Columns of plant/technician that v5 must NOT change (names are the approved change).
STABLE_SQL = {
    "plant": "SELECT plant_id, role, employees, site_area_m2 FROM plant ORDER BY plant_id",
    "technician": "SELECT technician_id, specialty, is_active, CASE WHEN technician_id = 1 THEN NULL ELSE full_name END "
                  "FROM technician ORDER BY technician_id",
}


def approved_company(schema_dir: Path = SCHEMA_DIR) -> dict:
    """The company tables as the approved schema.sql + seed.sql build them (in memory)."""
    mem = sqlite3.connect(":memory:")
    mem.executescript((schema_dir / "schema.sql").read_text(encoding="utf-8"))
    mem.executescript((schema_dir / "seed.sql").read_text(encoding="utf-8"))
    out = {t: [tuple(r) for r in mem.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in COMPANY_TABLES}
    mem.close()
    return out


def _stable(conn) -> dict:
    h = {t: hashlib.sha256(repr([tuple(r) for r in conn.execute(q)]).encode()).hexdigest() for t, q in STABLE_SQL.items()}
    return h


def migrate_v5(db: Path, regenerate=True, log=print) -> dict:
    """v4 -> v5: approved names (T-10), plant_location, simulation corrections.

    Source-history tables and every original table except plant/technician
    are fingerprinted before and after and must be identical; plant and
    technician must keep every column except the approved name changes, and
    the company tables must then EQUAL the approved schema.sql + seed.sql.
    """
    conn = sqlite3.connect(db, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    report = {"database": str(db), "started_at": datetime.now().isoformat(timespec="seconds"), "steps": []}
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version >= 5:
        log(f"already at schema v{version}; nothing to migrate")
        conn.close()
        return {**report, "skipped": True}
    if version != 4:
        raise SystemExit(f"expected schema v4, found v{version}")

    unchanged_tables = [t for t in ORIGINAL_TABLES if t not in ("plant", "technician")]
    t = time.perf_counter()
    before = {tb: fingerprint(conn, tb) for tb in unchanged_tables}
    stable_before = _stable(conn)
    report["names_before"] = {
        "plant": [tuple(r) for r in conn.execute("SELECT plant_id, city, state FROM plant ORDER BY plant_id")],
        "technician_1": conn.execute("SELECT full_name FROM technician WHERE technician_id = 1").fetchone()[0]}
    report["steps"].append(("fingerprint original tables", round(time.perf_counter() - t, 2)))

    sql = MIGRATION_V5.read_text(encoding="utf-8")
    checksum = hashlib.sha256(sql.encode()).hexdigest()
    t = time.perf_counter()
    conn.execute("PRAGMA foreign_keys = OFF")          # required by SQLite's table-rebuild procedure
    conn.executescript("BEGIN;\n" + sql)
    try:
        problems = []
        n_plant = conn.execute("SELECT COUNT(*) FROM plant").fetchone()[0]
        if n_plant != 5:
            problems.append(f"plant has {n_plant} rows after the rebuild (unexpected old identity?)")
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            problems.append(f"{len(fk)} foreign-key violations")
        approved = approved_company()
        for tb in COMPANY_TABLES:
            mine = [tuple(r) for r in conn.execute(f"SELECT * FROM {tb} ORDER BY 1, 2")]
            if mine != approved[tb]:
                problems.append(f"{tb} differs from the approved schema.sql/seed.sql")
        if _stable(conn) != stable_before:
            problems.append("a non-name column of plant/technician changed")
        if problems:
            raise RuntimeError("; ".join(problems))
        conn.execute("INSERT INTO schema_migration (version, name, checksum, applied_at) VALUES (5, ?, ?, ?)",
                     ("005_story_alignment", checksum, f"{datetime.now():%Y-%m-%d %H:%M:%S}"))
        conn.execute("PRAGMA user_version = 5")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.close()
        raise
    conn.execute("PRAGMA foreign_keys = ON")
    report["steps"].append(("apply 005_story_alignment.sql + verify against approved seed", round(time.perf_counter() - t, 2)))
    report["names_after"] = {
        "plant": [tuple(r) for r in conn.execute("SELECT plant_id, city, state FROM plant ORDER BY plant_id")],
        "technician_1": conn.execute("SELECT full_name FROM technician WHERE technician_id = 1").fetchone()[0]}
    log(f"schema v5 applied: {report['names_after']}")

    if regenerate:
        old = [dict(r) for r in conn.execute("""SELECT scenario_id, code, name, profile, seed, start_day, end_day,
                                                generator_version, validation_json FROM operational_scenario ORDER BY scenario_id""")]
        report["replaced_scenarios"] = [{k: (json.loads(v) if k == "validation_json" and v else v) for k, v in o.items()}
                                        for o in old]
        # v1.0 scenarios are kept in the pre-alignment backup; here they are
        # replaced by the corrected generator with the SAME codes, seeds and ranges.
        conn.execute("BEGIN")
        conn.execute("DELETE FROM operational_scenario")
        conn.execute("COMMIT")
        conn.isolation_level = ""                      # generator uses `with conn:` transactions
        specs = {o["code"]: o for o in old}
        for s in DEFAULT_SCENARIOS:
            t = time.perf_counter()
            res = generator.generate(conn, **s)
            v = res["validation"]
            report["steps"].append((f"scenario {s['code']} ({generator.GENERATOR_VERSION})", round(time.perf_counter() - t, 2)))
            report.setdefault("new_scenarios", []).append({"code": s["code"], "seed": s["seed"], "validation": v})
            log(f"scenario {s['code']}: ok={v['ok']} {v['counts']}")
        conn.isolation_level = None

    conn.execute("ANALYZE")
    after = {tb: fingerprint(conn, tb) for tb in unchanged_tables}
    changed = [tb for tb in unchanged_tables if before[tb] != after[tb]]
    report["original_tables"] = after
    report["original_tables_changed"] = changed
    report["integrity_check"] = conn.execute("PRAGMA integrity_check").fetchone()[0]
    report["foreign_key_violations"] = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    report["user_version"] = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    if changed:
        raise SystemExit(f"ORIGINAL TABLES CHANGED: {changed}")
    if report["integrity_check"] != "ok" or report["foreign_key_violations"]:
        raise SystemExit(f"integrity problem: {report['integrity_check']}, fk={report['foreign_key_violations']}")
    log("source and unchanged original tables identical; integrity_check ok; no foreign-key violations")
    return report


def migrate_v6(db: Path, log=print) -> dict:
    """v5 -> v6: Person 5's work-order status-transition trigger (T-14).

    Adds the trigger (or confirms an identical one from the team schema)
    and aligns the extension's alert rules with Person 5's T-13 seed rules
    (industrial/rules.py: add missing extension rules, switch off overlapping
    baseline rules; no row deleted). Every other table is fingerprinted
    before and after and must be identical; integrity_check and
    foreign_key_check must pass; the migration is recorded in schema_migration.
    """
    conn = sqlite3.connect(db, timeout=30, isolation_level=None)
    report = {"database": str(db), "started_at": datetime.now().isoformat(timespec="seconds")}
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version >= 6:
        log(f"already at schema v{version}; nothing to migrate")
        conn.close()
        return {**report, "skipped": True}
    if version != 5:
        raise SystemExit(f"expected schema v5, found v{version}")
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    before = {tb: fingerprint(conn, tb) for tb in tables}
    sql = MIGRATION_V6.read_text(encoding="utf-8")
    checksum = hashlib.sha256(sql.encode()).hexdigest()
    conn.execute("BEGIN IMMEDIATE")
    try:
        trigger_sql = sql[sql.index("CREATE TRIGGER"):].strip().rstrip(";")
        existing = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?",
                                (STATUS_TRIGGER,)).fetchone()
        if existing is None:
            conn.execute(trigger_sql)
            report["trigger"] = "installed"
        elif " ".join(existing[0].split()) == " ".join(trigger_sql.split()):
            # A database built from the team's schema.sql (Person 5's branch) already has it.
            report["trigger"] = "already present, identical to 006"
        else:
            raise RuntimeError(f"{STATUS_TRIGGER} exists but differs from 006; refusing to replace it")
        conn.execute("INSERT INTO schema_migration (version, name, checksum, applied_at) VALUES (6, ?, ?, ?)",
                     ("006_work_order_transitions", checksum, f"{datetime.now():%Y-%m-%d %H:%M:%S}"))
        conn.execute("PRAGMA user_version = 6")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        conn.close()
        raise
    # The extension's alert rules beside Person 5's T-13 seeds (industrial/rules.py).
    rules_before = [tuple(r) for r in conn.execute("SELECT rule_code, rule_type, metric, threshold, is_active "
                                                   "FROM alert_rule ORDER BY alert_rule_id")]
    rconn = sqlite3.connect(db, timeout=30)
    try:
        report["alert_rules"] = rules.align_extension_rules(rconn)
    finally:
        rconn.close()
    report["alert_rules"]["before"] = rules_before
    report["alert_rules"]["after"] = [tuple(r) for r in conn.execute(
        "SELECT rule_code, rule_type, metric, threshold, is_active FROM alert_rule ORDER BY alert_rule_id")]
    after = {tb: fingerprint(conn, tb) for tb in tables}
    report["tables_changed"] = [tb for tb in tables if before[tb] != after[tb]
                                and tb not in ("schema_migration", "alert_rule")]
    report["schema_migration_rows"] = after["schema_migration"]["rows"]
    report["integrity_check"] = conn.execute("PRAGMA integrity_check").fetchone()[0]
    report["foreign_key_violations"] = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    report["trigger_installed"] = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type = 'trigger' AND name = ?", (STATUS_TRIGGER,)).fetchone()[0] == 1
    report["user_version"] = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    if report["tables_changed"]:
        raise SystemExit(f"TABLES CHANGED: {report['tables_changed']}")
    if report["integrity_check"] != "ok" or report["foreign_key_violations"]:
        raise SystemExit(f"integrity problem: {report['integrity_check']}, fk={report['foreign_key_violations']}")
    log(f"schema v6: {STATUS_TRIGGER} {report['trigger']}; alert rules {report['alert_rules']['added']} added, "
        f"deactivated {report['alert_rules']['deactivated']}; other tables unchanged; integrity_check ok")
    return report


def _norm(sql: str) -> str:
    return " ".join((sql or "").split())


def team_alert_trigger(schema_dir: Path = SCHEMA_DIR) -> str:
    """Person 5's trigger exactly as schema.sql defines it (T-15)."""
    s = (schema_dir / "schema.sql").read_text(encoding="utf-8")
    start = s.index(f"CREATE TRIGGER {ALERT_TRIGGER}")
    return s[start:s.index("END;", start) + len("END")]


def v7_parts(path: Path = MIGRATION_V7) -> tuple:
    """(statements before the trigger, the 007 trigger, checksum) from migration 007."""
    sql = path.read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    head, trig = body.split("CREATE TRIGGER", 1)
    statements = [st.strip() for st in head.split(";") if st.strip()]
    return statements, ("CREATE TRIGGER" + trig).strip().rstrip(";").strip(), hashlib.sha256(sql.encode()).hexdigest()


def has_evaluation_mode(conn) -> bool:
    return any(r[1] == "evaluation_mode" for r in conn.execute("PRAGMA table_info(alert_rule)"))


def install_evaluation_modes(conn) -> dict:
    """Apply 007 on an open connection, inside the caller's transaction: add
    alert_rule.evaluation_mode, classify the rules, and replace the T-15
    trigger with the 007 version only where schema.sql's version is installed."""
    statements, new_trigger, _ = v7_parts()
    # The SQL file lists the check-in's codes by hand; they must be predictive.DEFAULT_RULES.
    listed = {c.strip(" ()'\n") for c in statements[2].split(" IN ", 1)[1].split(",")}
    if listed != set(rules.EXTENSION_CODES):
        raise RuntimeError("007 lists other check-in rule codes than predictive.DEFAULT_RULES")
    if has_evaluation_mode(conn):
        raise RuntimeError("alert_rule.evaluation_mode already exists")
    for st in statements:
        conn.execute(st)
    existing = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?",
                            (ALERT_TRIGGER,)).fetchone()
    if existing is None:
        trigger = "not installed in this database (left absent)"
    elif _norm(existing[0]) == _norm(team_alert_trigger()):
        conn.execute(f"DROP TRIGGER {ALERT_TRIGGER}")
        conn.execute(new_trigger)
        trigger = "replaced: schema.sql version + the 007 evaluation_mode filter"
    else:
        raise RuntimeError(f"{ALERT_TRIGGER} differs from schema.sql; refusing to replace it")
    modes = {r[0]: r[1] for r in conn.execute("SELECT rule_code, evaluation_mode FROM alert_rule ORDER BY alert_rule_id")}
    return {"trigger": trigger, "modes": modes}


def remove_evaluation_modes(conn) -> dict:
    """Undo 007 on an open connection: schema.sql's trigger back (only if the 007 one is installed), column dropped."""
    _, new_trigger, _ = v7_parts()
    existing = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?",
                            (ALERT_TRIGGER,)).fetchone()
    if existing is None:
        trigger = "not installed (left absent)"
    elif _norm(existing[0]) == _norm(new_trigger):
        conn.execute(f"DROP TRIGGER {ALERT_TRIGGER}")
        conn.execute(team_alert_trigger())
        trigger = "restored: schema.sql version"
    else:
        raise RuntimeError(f"{ALERT_TRIGGER} is not the 007 version; refusing to replace it")
    conn.execute("ALTER TABLE alert_rule DROP COLUMN evaluation_mode")
    return {"trigger": trigger}


def _alert_rule_original(conn) -> dict:
    """Fingerprint of alert_rule's ORIGINAL columns (007 adds one column and may change nothing else)."""
    h = hashlib.sha256()
    n = 0
    for r in conn.execute("SELECT alert_rule_id, rule_code, description, rule_type, metric, operator, threshold, "
                          "severity, is_active FROM alert_rule ORDER BY alert_rule_id"):
        h.update(repr(tuple(r)).encode())
        n += 1
    return {"rows": n, "sha256": h.hexdigest()}


def migrate_v7(db: Path, log=print, rollback=False) -> dict:
    """v6 -> v7 (or back): alert_rule.evaluation_mode and the T-15 trigger that respects it.

    Every table except schema_migration is fingerprinted before and after;
    alert_rule is compared on its original columns. integrity_check and
    foreign_key_check must pass. Make a copy first: this changes the file.
    """
    conn = sqlite3.connect(db, timeout=30, isolation_level=None)
    report = {"database": str(db), "started_at": datetime.now().isoformat(timespec="seconds"),
              "direction": "rollback 7 -> 6" if rollback else "6 -> 7"}
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if not rollback and version >= 7:
        log(f"already at schema v{version}; nothing to migrate")
        conn.close()
        return {**report, "skipped": True}
    if (version != 6 and not rollback) or (rollback and version != 7):
        conn.close()
        raise SystemExit(f"expected schema v{7 if rollback else 6}, found v{version}")
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    before = {tb: fingerprint(conn, tb) for tb in tables if tb not in ("alert_rule", "schema_migration")}
    rules_before = _alert_rule_original(conn)
    _, _, checksum = v7_parts()
    conn.execute("BEGIN IMMEDIATE")
    try:
        if rollback:
            report.update(remove_evaluation_modes(conn))
            conn.execute("DELETE FROM schema_migration WHERE version = 7")
            conn.execute("PRAGMA user_version = 6")
        else:
            report.update(install_evaluation_modes(conn))
            conn.execute("INSERT INTO schema_migration (version, name, checksum, applied_at) VALUES (7, ?, ?, ?)",
                         ("007_alert_evaluation_mode", checksum, f"{datetime.now():%Y-%m-%d %H:%M:%S}"))
            conn.execute("PRAGMA user_version = 7")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        conn.close()
        raise
    after = {tb: fingerprint(conn, tb) for tb in before}
    report["tables_changed"] = [tb for tb in before if before[tb] != after[tb]]
    report["alert_rule_original_columns_unchanged"] = _alert_rule_original(conn) == rules_before
    report["integrity_check"] = conn.execute("PRAGMA integrity_check").fetchone()[0]
    report["foreign_key_violations"] = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    report["user_version"] = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    if report["tables_changed"] or not report["alert_rule_original_columns_unchanged"]:
        raise SystemExit(f"TABLES CHANGED: {report['tables_changed']}")
    if report["integrity_check"] != "ok" or report["foreign_key_violations"]:
        raise SystemExit(f"integrity problem: {report['integrity_check']}, fk={report['foreign_key_violations']}")
    log(f"schema v{report['user_version']}: {ALERT_TRIGGER} {report['trigger']}; "
        + ("" if rollback else f"evaluation modes {report['modes']}; ")
        + "other tables unchanged; integrity_check ok")
    return report


# ---------------------------------------------------------------------
# v8: source-aware duplicate prevention (migration 008, local proposal)
# ---------------------------------------------------------------------

def team_alert_index(schema_dir: Path = SCHEMA_DIR) -> str:
    """ux_alert_one_active_per_rule exactly as schema.sql defines it (T-15, Person 5)."""
    s = (schema_dir / "schema.sql").read_text(encoding="utf-8")
    start = s.index(f"CREATE UNIQUE INDEX {TEAM_ALERT_INDEX}")
    return s[start:s.index(";", start)]


def v8_parts(path: Path = MIGRATION_V8) -> tuple:
    """(DROP/CREATE INDEX statements, the guard trigger, checksum) from migration 008."""
    sql = path.read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    head, trig = body.split("CREATE TRIGGER", 1)
    statements = [st.strip() for st in head.split(";") if st.strip()]
    return statements, ("CREATE TRIGGER" + trig).strip().rstrip(";").strip(), hashlib.sha256(sql.encode()).hexdigest()


def has_source_aware_index(conn) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?",
                        (SOURCE_ALERT_INDEX,)).fetchone() is not None


def _sql_of(conn, kind: str, name: str):
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = ? AND name = ?", (kind, name)).fetchone()
    return row[0] if row else None


def install_source_aware_index(conn) -> dict:
    """Apply 008 inside the caller's transaction. Only where schema.sql's index is installed unchanged."""
    statements, guard, _ = v8_parts()
    if has_source_aware_index(conn):
        raise RuntimeError(f"{SOURCE_ALERT_INDEX} already exists")
    existing = _sql_of(conn, "index", TEAM_ALERT_INDEX)
    if existing is None or _norm(existing) != _norm(team_alert_index()):
        raise RuntimeError(f"{TEAM_ALERT_INDEX} is missing or differs from schema.sql; refusing to replace it")
    for st in statements:
        conn.execute(st)
    conn.execute(guard)
    return {"index": f"{TEAM_ALERT_INDEX} replaced by {SOURCE_ALERT_INDEX}", "guard_trigger": SOURCE_GUARD_TRIGGER}


def source_conflicts(conn) -> list:
    """(machine_id, rule_code, alert ids) where both sources hold an active alert: the original index cannot hold them."""
    return [(r[0], r[1], r[2]) for r in conn.execute("""
        SELECT a.machine_id, r.rule_code, group_concat(a.alert_id, ', ')
        FROM alert a JOIN alert_rule r ON r.alert_rule_id = a.alert_rule_id
        WHERE a.status IN ('open', 'acknowledged')
        GROUP BY a.machine_id, a.alert_rule_id HAVING COUNT(*) > 1
        ORDER BY a.machine_id, r.rule_code""")]


ROLLBACK_V8_HELP = (
    "Rollback to v7 needs at most one active alert per machine and rule. For each pair listed, keep the alert "
    "the group wants and close the other through its own owner: an immediate alert with POST "
    "/api/alerts/<id>/status (resolve, or dismiss with a reason), a check-in task with Record tasks or the "
    "technician's tick. Nothing is deleted automatically. Then run --v8-rollback again.")


def remove_source_aware_index(conn) -> dict:
    """Undo 008 inside the caller's transaction: the original index back byte for byte, the guard removed."""
    conflicts = source_conflicts(conn)
    if conflicts:
        listed = "; ".join(f"machine {m} {code}: alerts {ids}" for m, code, ids in conflicts)
        raise RuntimeError(f"cannot roll back: {len(conflicts)} machine/rule pair(s) have two active alerts "
                           f"({listed}). {ROLLBACK_V8_HELP}")
    statements, guard, _ = v8_parts()
    if _norm(_sql_of(conn, "index", SOURCE_ALERT_INDEX)) != _norm(statements[1]):
        raise RuntimeError(f"{SOURCE_ALERT_INDEX} is not the 008 version; refusing to replace it")
    conn.execute(f"DROP TRIGGER IF EXISTS {SOURCE_GUARD_TRIGGER}")
    conn.execute(f"DROP INDEX {SOURCE_ALERT_INDEX}")
    conn.execute(team_alert_index())
    return {"index": f"{SOURCE_ALERT_INDEX} replaced by schema.sql's {TEAM_ALERT_INDEX}"}


def migrate_v8(db: Path, log=print, rollback=False, _fail_after_install=False) -> dict:
    """v7 -> v8 (or back): one active alert per machine, rule and SOURCE.

    Every table except schema_migration is fingerprinted before and after
    (no row may change); integrity_check and foreign_key_check must pass.
    Make a copy first: this changes the file. _fail_after_install is for the
    failure-recovery test only (raises inside the transaction).
    """
    conn = sqlite3.connect(db, timeout=30, isolation_level=None)
    report = {"database": str(db), "started_at": datetime.now().isoformat(timespec="seconds"),
              "direction": "rollback 8 -> 7" if rollback else "7 -> 8"}
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if not rollback and version >= 8:
        log(f"already at schema v{version}; nothing to migrate")
        conn.close()
        return {**report, "skipped": True}
    if (version != 7 and not rollback) or (rollback and version != 8):
        conn.close()
        raise SystemExit(f"expected schema v{8 if rollback else 7}, found v{version}")
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    before = {tb: fingerprint(conn, tb) for tb in tables if tb != "schema_migration"}
    _, _, checksum = v8_parts()
    conn.execute("BEGIN IMMEDIATE")
    try:
        if rollback:
            report.update(remove_source_aware_index(conn))
            conn.execute("DELETE FROM schema_migration WHERE version = 8")
            conn.execute("PRAGMA user_version = 7")
        else:
            report.update(install_source_aware_index(conn))
            conn.execute("INSERT INTO schema_migration (version, name, checksum, applied_at) VALUES (8, ?, ?, ?)",
                         ("008_alert_source_aware_uniqueness", checksum, f"{datetime.now():%Y-%m-%d %H:%M:%S}"))
            if _fail_after_install:
                raise RuntimeError("simulated failure after installing 008")
            conn.execute("PRAGMA user_version = 8")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        conn.close()
        raise
    after = {tb: fingerprint(conn, tb) for tb in before}
    report["tables_changed"] = [tb for tb in before if before[tb] != after[tb]]
    report["integrity_check"] = conn.execute("PRAGMA integrity_check").fetchone()[0]
    report["foreign_key_violations"] = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    report["user_version"] = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    if report["tables_changed"]:
        raise SystemExit(f"TABLES CHANGED: {report['tables_changed']}")
    if report["integrity_check"] != "ok" or report["foreign_key_violations"]:
        raise SystemExit(f"integrity problem: {report['integrity_check']}, fk={report['foreign_key_violations']}")
    log(f"schema v{report['user_version']}: {report['index']}; no row changed; integrity_check ok")
    return report


# ---------------------------------------------------------------------
# Team alert rules (T-13 seeds + T-15 trigger) for a v6 database that was
# built before Person 5's commit 76253f0 (4 Dec). Runs before 007.
# ---------------------------------------------------------------------

TEAM_RULE_COLUMNS = ("rule_code", "description", "rule_type", "metric", "operator", "threshold", "severity",
                     "is_active")


def team_seed_rules(schema_dir: Path = SCHEMA_DIR) -> list:
    """The alert_rule rows exactly as seed.sql inserts them (T-13, Person 5), read by running schema.sql and
    seed.sql's alert_rule INSERT in an in-memory database. alert_rule_id is left out: in an older database
    those ids may already belong to other rules, so rows are matched by rule_code (UNIQUE)."""
    seed = (schema_dir / "seed.sql").read_text(encoding="utf-8")
    start = seed.index("INSERT INTO alert_rule")
    mem = sqlite3.connect(":memory:")
    try:
        mem.executescript((schema_dir / "schema.sql").read_text(encoding="utf-8"))
        mem.execute(seed[start:seed.index(";", start)])
        return [dict(zip(TEAM_RULE_COLUMNS, r)) for r in mem.execute(
            f"SELECT {', '.join(TEAM_RULE_COLUMNS)} FROM alert_rule ORDER BY alert_rule_id")]
    finally:
        mem.close()


def _rule_row(conn, code: str):
    row = conn.execute(f"SELECT {', '.join(TEAM_RULE_COLUMNS)} FROM alert_rule WHERE rule_code = ?", (code,)).fetchone()
    return dict(zip(TEAM_RULE_COLUMNS, row)) if row else None


def has_team_alert_trigger(conn) -> bool:
    return _sql_of(conn, "trigger", ALERT_TRIGGER) is not None


def install_team_alert_rules(conn) -> dict:
    """Inside the caller's transaction: add the T-13 seed rules that are missing (by rule_code, values exactly as
    seed.sql), install the T-15 trigger exactly as schema.sql defines it, and apply the team's T-13 decision B
    (rules.align_extension_rules: an extension rule that overlaps an active team baseline rule is switched off,
    never deleted). Existing alerts, readings and every other table are not touched."""
    if has_team_alert_trigger(conn):
        raise RuntimeError(f"{ALERT_TRIGGER} is already installed; nothing to do")
    if rules.has_evaluation_mode(conn):
        raise RuntimeError("migration 007 is already applied; the team alert rules must be installed before it")
    existing = _sql_of(conn, "index", TEAM_ALERT_INDEX)
    if existing is None or _norm(existing) != _norm(team_alert_index()):
        raise RuntimeError(f"{TEAM_ALERT_INDEX} is missing or differs from schema.sql; refusing to continue")
    added = []
    for rule in team_seed_rules():
        have = _rule_row(conn, rule["rule_code"])
        if have is None:
            conn.execute(f"INSERT INTO alert_rule ({', '.join(TEAM_RULE_COLUMNS)}) VALUES ({', '.join('?' * len(TEAM_RULE_COLUMNS))})",
                         [rule[c] for c in TEAM_RULE_COLUMNS])
            added.append(rule["rule_code"])
        elif have != rule:
            raise RuntimeError(f"alert_rule {rule['rule_code']} exists with other values than seed.sql "
                               f"({have}); refusing to change it")
    conn.execute(team_alert_trigger())
    switched_off = rules.overlapping_baseline_rules(conn)
    conn.executemany("UPDATE alert_rule SET is_active = 0 WHERE rule_code = ?", [(c,) for c in switched_off])
    return {"rules_added": added, "trigger": "installed: schema.sql version (T-15)",
            "extension_rules_switched_off": switched_off}


def remove_team_alert_rules(conn) -> dict:
    """Undo install_team_alert_rules inside the caller's transaction. Refuses while any alert refers to a team
    seed rule (an alert is never deleted), or when the trigger is not schema.sql's version (roll back 007 first)."""
    trig = _sql_of(conn, "trigger", ALERT_TRIGGER)
    if trig is None or _norm(trig) != _norm(team_alert_trigger()):
        raise RuntimeError(f"{ALERT_TRIGGER} is not schema.sql's version; roll back 007 (--v7-rollback) first")
    seeds = [r for r in team_seed_rules() if _rule_row(conn, r["rule_code"]) == r]
    codes = [r["rule_code"] for r in seeds]
    used = conn.execute(f"""SELECT r.rule_code, COUNT(*) FROM alert a JOIN alert_rule r USING (alert_rule_id)
                            WHERE r.rule_code IN ({','.join('?' * len(codes))}) GROUP BY 1""", codes).fetchall() if codes else []
    if used:
        raise RuntimeError("cannot roll back: alerts refer to the team rules ("
                           + ", ".join(f"{c}: {n}" for c, n in used) + "). Alerts are never deleted automatically.")
    conn.execute(f"DROP TRIGGER {ALERT_TRIGGER}")
    conn.executemany("DELETE FROM alert_rule WHERE rule_code = ?", [(c,) for c in codes])
    covered = rules.team_baseline_metrics(conn)
    back_on = [r[0] for r in conn.execute(
        f"""SELECT rule_code, metric FROM alert_rule WHERE is_active = 0 AND rule_type = 'baseline_deviation'
            AND rule_code IN ({','.join('?' * len(rules.EXTENSION_CODES))})""", rules.EXTENSION_CODES) if r[1] not in covered]
    conn.executemany("UPDATE alert_rule SET is_active = 1 WHERE rule_code = ?", [(c,) for c in back_on])
    return {"rules_removed": codes, "trigger": "removed", "extension_rules_switched_on": back_on}


def _alert_rule_rows(conn) -> list:
    return [tuple(r) for r in conn.execute(
        f"SELECT alert_rule_id, {', '.join(TEAM_RULE_COLUMNS)} FROM alert_rule ORDER BY alert_rule_id")]


def migrate_team_alert_rules(db: Path, log=print, rollback=False) -> dict:
    """v6 database without T-13/T-15 -> v6 with them (or back). The schema version does not change: schema.sql
    already contains the trigger and seed.sql the rules; this only brings an older file up to them. Every table
    except alert_rule is fingerprinted before and after (no row may change); integrity_check and
    foreign_key_check must pass. Make a backup first: this changes the file."""
    conn = sqlite3.connect(db, timeout=30, isolation_level=None)
    report = {"database": str(db), "started_at": datetime.now().isoformat(timespec="seconds"),
              "direction": "rollback (remove team alert rules)" if rollback else "install team alert rules (T-13/T-15)"}
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version != 6:
        conn.close()
        raise SystemExit(f"expected schema v6, found v{version}"
                         + (" (roll back 008 and 007 first)" if rollback and version > 6 else ""))
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    before = {tb: fingerprint(conn, tb) for tb in tables if tb != "alert_rule"}
    report["alert_rule_before"] = _alert_rule_rows(conn)
    conn.execute("BEGIN IMMEDIATE")
    try:
        report.update(remove_team_alert_rules(conn) if rollback else install_team_alert_rules(conn))
        conn.execute("COMMIT")
    except RuntimeError as e:
        conn.execute("ROLLBACK")
        conn.close()
        raise SystemExit(str(e))
    except Exception:
        conn.execute("ROLLBACK")
        conn.close()
        raise
    after = {tb: fingerprint(conn, tb) for tb in before}
    report["alert_rule_after"] = _alert_rule_rows(conn)
    report["tables_changed"] = [tb for tb in before if before[tb] != after[tb]]
    report["integrity_check"] = conn.execute("PRAGMA integrity_check").fetchone()[0]
    report["foreign_key_violations"] = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    report["user_version"] = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    if report["tables_changed"]:
        raise SystemExit(f"TABLES CHANGED: {report['tables_changed']}")
    if report["integrity_check"] != "ok" or report["foreign_key_violations"]:
        raise SystemExit(f"integrity problem: {report['integrity_check']}, fk={report['foreign_key_violations']}")
    if rollback:
        log(f"schema v6: removed {report['rules_removed']} and {ALERT_TRIGGER}; switched back on "
            f"{report['extension_rules_switched_on']}; other tables unchanged; integrity_check ok")
    else:
        log(f"schema v6: added {report['rules_added']}, installed {ALERT_TRIGGER} (schema.sql); switched off "
            f"{report['extension_rules_switched_off']} (T-13 decision B); other tables unchanged; integrity_check ok")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--db", type=Path, required=True, help="development database to migrate")
    ap.add_argument("--source", type=Path, help="copy this database (read-only, online backup) to --db first")
    ap.add_argument("--protect", type=Path, action="append", default=[],
                    help="a path that must never be migrated (the original runtime database)")
    ap.add_argument("--no-scenarios", action="store_true", help="skip the three default scenarios")
    ap.add_argument("--report", type=Path, help="write the migration report as JSON here")
    ap.add_argument("--v5", action="store_true", help="also migrate v4 -> v5 (approved names, corrected generator)")
    ap.add_argument("--v6", action="store_true",
                    help="ONLY migrate v5 -> v6 (Person 5's work-order status trigger); nothing else runs")
    ap.add_argument("--v7", action="store_true",
                    help="ONLY migrate v6 -> v7 (alert_rule.evaluation_mode, T-15 trigger respects it); nothing else runs")
    ap.add_argument("--v7-rollback", action="store_true", help="ONLY undo v7 (back to v6)")
    ap.add_argument("--v8", action="store_true",
                    help="ONLY migrate v7 -> v8 (one active alert per machine, rule and source); nothing else runs")
    ap.add_argument("--v8-rollback", action="store_true", help="ONLY undo v8 (back to v7)")
    ap.add_argument("--team-alert-rules", action="store_true",
                    help="ONLY for a v6 database built before T-13/T-15: add seed.sql's alert rules and schema.sql's "
                         "alert trigger (run before --v7); nothing else runs")
    ap.add_argument("--team-alert-rules-rollback", action="store_true",
                    help="ONLY undo --team-alert-rules (v6; refuses while alerts refer to the team rules)")
    a = ap.parse_args(argv)
    if a.team_alert_rules or a.team_alert_rules_rollback:
        for p in a.protect:
            if p.resolve() == a.db.resolve():
                raise SystemExit("refusing: --db is a protected database")
        rep = migrate_team_alert_rules(a.db, rollback=a.team_alert_rules_rollback)
        if a.report:
            a.report.write_text(json.dumps(rep, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
        return 0
    if a.v8 or a.v8_rollback:
        for p in a.protect:
            if p.resolve() == a.db.resolve():
                raise SystemExit("refusing: --db is a protected database")
        try:
            rep = migrate_v8(a.db, rollback=a.v8_rollback)
        except RuntimeError as e:
            raise SystemExit(str(e))
        if a.report:
            a.report.write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
        return 0
    if a.v7 or a.v7_rollback:
        for p in a.protect:
            if p.resolve() == a.db.resolve():
                raise SystemExit("refusing: --db is a protected database")
        rep = migrate_v7(a.db, rollback=a.v7_rollback)
        if a.report:
            a.report.write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
        return 0
    if a.v6:
        for p in a.protect:
            if p.resolve() == a.db.resolve():
                raise SystemExit("refusing: --db is a protected database")
        rep = migrate_v6(a.db)
        if a.report:
            a.report.write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
        return 0
    for p in a.protect + ([a.source] if a.source else []):
        if p.resolve() == a.db.resolve():
            raise SystemExit("refusing: --db is a protected/source database")
    if a.source:
        backup(a.source, a.db)
        print(f"backed up {a.source} -> {a.db}")
    rep = migrate(a.db, scenarios=not a.no_scenarios and not a.v5)
    if a.v5:
        rep = {"v4": rep, "v5": migrate_v5(a.db, regenerate=not a.no_scenarios)}
    if a.report:
        a.report.write_text(json.dumps(rep, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
