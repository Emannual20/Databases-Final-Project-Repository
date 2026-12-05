"""
Database analytics: table inventory with provenance class, live ER metadata
(from PRAGMA foreign_key_list), integrity checks and query plans with
measured timings for a FIXED catalogue of queries (never user SQL).
"""
import re
import statistics
import time
from pathlib import Path

from .common import BadRequest, NotFound, rows, meta

TABLE_CLASS = {
    "plant": "company", "machine_type": "company", "plant_machine_type": "company", "product_series": "company",
    "plant_supply": "company", "machine": "reference", "component": "reference", "technician": "reference",
    "technician_assignment": "reference", "alert_rule": "reference", "telemetry": "historical_source",
    "error_event": "historical_source", "failure_event": "historical_source", "maintenance_event": "historical_source",
    "alert": "workflow", "work_order": "workflow", "quarantine": "data_quality",
    "schema_migration": "metadata", "data_provenance": "lookup", "analysis_setting": "configured",
    "sensor_day": "derived", "machine_state": "lookup", "activity_type": "lookup", "product": "configured",
    "operational_scenario": "simulated", "shift_pattern": "simulated", "shift_break": "simulated",
    "cycle_time_spec": "configured", "stop_episode": "simulated", "state_interval": "simulated",
    "activity_interval": "simulated", "production_count": "simulated", "maintenance_plan": "user_entered",
    "plant_layout": "configured", "machine_layout": "configured",
    "plant_location": "configured", "product_operation": "configured", "stop_episode_component": "simulated",
}
ORIGINAL = {k for k, v in TABLE_CLASS.items() if v in ("company", "reference", "historical_source", "workflow", "data_quality")}

QUERIES = {
    "telemetry_range": {
        "title": "Sensor history of one machine over 30 days (machine explorer, sensor charts)",
        "sql": "SELECT ts, volt, rotate, pressure, vibration FROM telemetry "
               "WHERE machine_id = 17 AND ts > '2015-03-01 06:00:00' AND ts <= '2015-03-31 06:00:00'",
    },
    "drift_window": {
        "title": "Rule-model drift for all machines on one morning (window function over sensor_day)",
        "sql": "SELECT machine_id, report_day, SUM(volt_sum) OVER w / SUM(readings) OVER w AS volt_base "
               "FROM sensor_day WHERE report_day BETWEEN '2015-03-24' AND '2015-03-31' "
               "WINDOW w AS (PARTITION BY machine_id ORDER BY julianday(report_day) RANGE BETWEEN 7 PRECEDING AND 1 PRECEDING)",
    },
    "drift_raw": {
        "title": "Same morning computed from raw telemetry (original predictive.py query)",
        "sql": "SELECT m.machine_id, AVG(CASE WHEN t.ts > '2015-03-30 06:00:00' THEN t.volt END), "
               "AVG(CASE WHEN t.ts <= '2015-03-30 06:00:00' THEN t.volt END) FROM machine m "
               "JOIN telemetry t ON t.machine_id = m.machine_id AND t.ts > '2015-03-23 06:00:00' "
               "AND t.ts <= '2015-03-31 06:00:00' GROUP BY m.machine_id",
    },
    "failure_pareto": {
        "title": "Pareto of failure causes with a cumulative window sum (dashboard)",
        "sql": "WITH c AS (SELECT component_code AS cause, COUNT(*) AS n FROM failure_event "
               "WHERE ts <= '2015-12-31 06:00:00' GROUP BY 1) "
               "SELECT cause, n, SUM(n) OVER (ORDER BY n DESC ROWS UNBOUNDED PRECEDING) * 100.0 / SUM(n) OVER () FROM c",
    },
    "fleet_failures_by_time": {
        "title": "Fleet failures in a time range (uses ix_failure_event_ts)",
        "sql": "SELECT machine_id, COUNT(*) FROM failure_event WHERE ts > '2015-03-01' AND ts <= '2015-04-01' GROUP BY machine_id",
    },
    "oee_clip": {
        "title": "OEE time aggregation with interval clipping (scenario 1, one week)",
        "sql": "SELECT state_code, SUM(MAX(0.0, (julianday(MIN(end_ts, '2015-03-31 06:00:00')) - "
               "julianday(MAX(start_ts, '2015-03-24 06:00:00'))) * 86400)) FROM state_interval "
               "WHERE scenario_id = 1 AND end_ts > '2015-03-24 06:00:00' AND start_ts < '2015-03-31 06:00:00' GROUP BY state_code",
    },
    "supply_reach": {
        "title": "Downstream reach of plant 2 Gütersloh (recursive CTE over plant_supply)",
        "sql": "WITH RECURSIVE r(p, d) AS (SELECT receiver_plant_id, 1 FROM plant_supply WHERE supplier_plant_id = 2 "
               "UNION SELECT ps.receiver_plant_id, r.d + 1 FROM plant_supply ps JOIN r ON ps.supplier_plant_id = r.p "
               "WHERE r.d < 10) SELECT p, MIN(d) FROM r GROUP BY p",
    },
}


IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def safe_table(name: str) -> str:
    """SQL identifiers cannot be bound like values. A table name is used in
    SQL only if it is in the explicit allow-list (TABLE_CLASS) AND matches a
    plain identifier pattern; it is then double-quoted. The request never
    supplies a table name: names come from sqlite_master and are filtered here."""
    if name not in TABLE_CLASS or not IDENTIFIER.match(name):
        raise BadRequest(f"table {name!r} is not in the allow-list")
    return f'"{name}"'


def api_db_overview(conn, query: dict, db_path: Path) -> dict:
    tables = []
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        if name not in TABLE_CLASS:
            tables.append({"name": name, "class": "not_in_allow_list", "original": False, "rows": None,
                           "columns": [], "foreign_keys": [], "indexes": []})
            continue
        q = safe_table(name)
        cols = rows(conn, f"PRAGMA table_info({q})")
        fks = rows(conn, f"PRAGMA foreign_key_list({q})")
        idx = rows(conn, f"PRAGMA index_list({q})")
        n = conn.execute(f"SELECT COUNT(*) FROM {q}").fetchone()[0]
        tables.append({"name": name, "class": TABLE_CLASS.get(name, "other"), "original": name in ORIGINAL,
                       "rows": n, "columns": [{"name": c["name"], "type": c["type"], "pk": bool(c["pk"]),
                                               "notnull": bool(c["notnull"])} for c in cols],
                       "foreign_keys": [{"from": f["from"], "table": f["table"], "to": f["to"]} for f in fks],
                       "indexes": [i["name"] for i in idx]})
    triggers = rows(conn, "SELECT name, tbl_name FROM sqlite_master WHERE type = 'trigger' ORDER BY name")
    migs = rows(conn, "SELECT * FROM schema_migration") if any(t["name"] == "schema_migration" for t in tables) else []
    return {**meta(None, ("historical_source", "derived", "simulated", "configured", "user_entered")),
            "database": db_path.name,                 # file name only: no server paths in public responses
            "size_mb": round(db_path.stat().st_size / 1e6, 1) if db_path.exists() else None,
            "user_version": conn.execute("PRAGMA user_version").fetchone()[0],
            "sqlite_version": conn.execute("SELECT sqlite_version()").fetchone()[0],
            "migrations": migs, "tables": tables, "triggers": triggers,
            "provenance": rows(conn, "SELECT * FROM data_provenance") if any(t["name"] == "data_provenance" for t in tables) else []}


_INTEGRITY_CACHE = {}
INTEGRITY_TTL = 600


def api_db_integrity_cached(conn, query: dict, db_path) -> dict:
    """A full quick_check costs ~3 s of CPU on the 188 MB file; public visitors get a
    result at most 10 minutes old (recomputed when the file changes)."""
    import os
    try:
        key = (str(db_path), os.stat(db_path).st_mtime_ns)
    except (OSError, TypeError):
        key = None
    hit = _INTEGRITY_CACHE.get(key) if key else None
    if hit and time.time() - hit[0] < INTEGRITY_TTL:
        return {**hit[1], "cached": True, "cached_age_s": round(time.time() - hit[0])}
    out = api_db_integrity(conn, query)
    if key:
        _INTEGRITY_CACHE.clear()
        _INTEGRITY_CACHE[key] = (time.time(), out)
    return {**out, "cached": False}


def api_db_integrity(conn, query: dict) -> dict:
    t0 = time.perf_counter()
    quick = conn.execute("PRAGMA quick_check").fetchone()[0]
    fk = rows(conn, "PRAGMA foreign_key_check")
    out = {"quick_check": quick, "foreign_key_violations": len(fk), "fk_sample": fk[:10]}
    try:
        from .generator import validate_scenario
        out["scenarios"] = [{"scenario_id": r[0], "code": r[1], **validate_scenario(conn, r[0])}
                            for r in conn.execute("SELECT scenario_id, code FROM operational_scenario WHERE status = 'ready'")]
    except Exception as e:   # pre-v4 database
        out["scenarios"] = []
        out["scenario_note"] = str(e)
    out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
    return out


def api_query_plans(conn, query: dict) -> dict:
    runs = 5
    out = []
    for key, q in QUERIES.items():
        try:
            plan = [r["detail"] for r in rows(conn, "EXPLAIN QUERY PLAN " + q["sql"])]
            times = []
            for _ in range(runs):
                t0 = time.perf_counter()
                n = len(conn.execute(q["sql"]).fetchall())
                times.append((time.perf_counter() - t0) * 1000)
            out.append({"key": key, "title": q["title"], "sql": q["sql"], "plan": plan, "rows": n,
                        "median_ms": round(statistics.median(times), 2), "min_ms": round(min(times), 2), "runs": runs})
        except Exception as e:
            out.append({"key": key, "title": q["title"], "sql": q["sql"], "error": str(e)})
    return {"measured": True, "runs_per_query": runs, "queries": out,
            "note": "Timings measured live on this database by this server process (median of 5 runs, warm cache)."}
