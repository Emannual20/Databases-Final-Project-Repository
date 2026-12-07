"""
export.py  |  Owner: Person 6 (Security & Evaluation)

One-way export of monthly failure_event, maintenance_event, and telemetry
summary to Parquet, plus a fair SQLite vs. DuckDB timing comparison for the
managing director's report (failures and downtime per plant and machine type).
"""
import argparse
import sqlite3
import statistics
import time
from pathlib import Path

import duckdb

REPORT_SQL_TEMPLATE = """
WITH filtered_machines AS (
    SELECT
        m.machine_id,
        p.city AS plant,
        COALESCE(mt.name, m.model) AS machine_type
    FROM machine m
    JOIN plant p ON p.plant_id = m.plant_id
    LEFT JOIN machine_type mt ON mt.source_model = m.model
),
month_failures AS (
    SELECT
        f.machine_id,
        COUNT(*) AS failure_count
    FROM failure_event f
    WHERE strftime('%Y-%m', f.ts) = ?
    GROUP BY f.machine_id
),
month_maint AS (
    SELECT
        mv.machine_id,
        COUNT(*) AS maintenance_count,
        COUNT(*) * 4.0 AS estimated_downtime_hours
    FROM maintenance_event mv
    WHERE strftime('%Y-%m', mv.ts) = ?
    GROUP BY mv.machine_id
),
month_telem AS (
    SELECT
        t.machine_id,
        COUNT(*) AS telemetry_rows,
        AVG(t.vibration) AS avg_vibration
    FROM telemetry t
    WHERE strftime('%Y-%m', t.ts) = ?
    GROUP BY t.machine_id
)
SELECT
    fm.plant,
    fm.machine_type,
    COALESCE(SUM(mf.failure_count), 0) AS failures,
    COALESCE(SUM(mm.maintenance_count), 0) AS maintenance_events,
    COALESCE(SUM(mm.estimated_downtime_hours), 0.0) AS est_downtime_hours,
    COALESCE(SUM(mtm.telemetry_rows), 0) AS telemetry_rows,
    ROUND(AVG(mtm.avg_vibration), 4) AS avg_vibration
FROM filtered_machines fm
LEFT JOIN month_failures mf ON mf.machine_id = fm.machine_id
LEFT JOIN month_maint mm ON mm.machine_id = fm.machine_id
LEFT JOIN month_telem mtm ON mtm.machine_id = fm.machine_id
GROUP BY fm.plant, fm.machine_type
ORDER BY failures DESC, est_downtime_hours DESC, fm.plant ASC, fm.machine_type ASC
"""


def export_monthly_parquet(sqlite_conn: sqlite3.Connection, month: str, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"monthly_summary_{month}.parquet"

    rows = sqlite_conn.execute(
        """
        WITH m_base AS (
            SELECT
                m.machine_id,
                p.city AS plant,
                COALESCE(mt.name, m.model) AS machine_type
            FROM machine m
            JOIN plant p ON p.plant_id = m.plant_id
            LEFT JOIN machine_type mt ON mt.source_model = m.model
        ),
        f_agg AS (
            SELECT machine_id, COUNT(*) AS failures_cnt
            FROM failure_event
            WHERE strftime('%Y-%m', ts) = ?
            GROUP BY machine_id
        ),
        maint_agg AS (
            SELECT machine_id, COUNT(*) AS maint_cnt
            FROM maintenance_event
            WHERE strftime('%Y-%m', ts) = ?
            GROUP BY machine_id
        ),
        telem_agg AS (
            SELECT
                machine_id,
                COUNT(*) AS telemetry_cnt,
                AVG(volt) AS avg_volt,
                AVG(rotate) AS avg_rotate,
                AVG(pressure) AS avg_pressure,
                AVG(vibration) AS avg_vibration
            FROM telemetry
            WHERE strftime('%Y-%m', ts) = ?
            GROUP BY machine_id
        )
        SELECT
            ? AS report_month,
            b.machine_id,
            b.plant,
            b.machine_type,
            COALESCE(f.failures_cnt, 0) AS failure_count,
            COALESCE(mv.maint_cnt, 0) AS maintenance_count,
            COALESCE(mv.maint_cnt, 0) * 4.0 AS estimated_downtime_hours,
            COALESCE(t.telemetry_cnt, 0) AS telemetry_rows,
            t.avg_volt,
            t.avg_rotate,
            t.avg_pressure,
            t.avg_vibration
        FROM m_base b
        LEFT JOIN f_agg f ON f.machine_id = b.machine_id
        LEFT JOIN maint_agg mv ON mv.machine_id = b.machine_id
        LEFT JOIN telem_agg t ON t.machine_id = b.machine_id
        ORDER BY b.machine_id
        """,
        (month, month, month, month),
    ).fetchall()

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE monthly_export (
            report_month VARCHAR,
            machine_id INTEGER,
            plant VARCHAR,
            machine_type VARCHAR,
            failure_count BIGINT,
            maintenance_count BIGINT,
            estimated_downtime_hours DOUBLE,
            telemetry_rows BIGINT,
            avg_volt DOUBLE,
            avg_rotate DOUBLE,
            avg_pressure DOUBLE,
            avg_vibration DOUBLE
        )
        """
    )
    if rows:
        con.executemany("INSERT INTO monthly_export VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    safe_path = str(out_file.resolve()).replace("'", "''")
    con.execute(f"COPY monthly_export TO '{safe_path}' (FORMAT PARQUET)")
    con.close()
    return out_file


def run_sqlite_report(db_path: Path, month: str, runs: int = 5):
    conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    params = (month, month, month)
    result = conn.execute(REPORT_SQL_TEMPLATE, params).fetchall()
    times_ms = []
    for _ in range(runs):
        t0 = time.perf_counter()
        result = conn.execute(REPORT_SQL_TEMPLATE, params).fetchall()
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    conn.close()
    return statistics.median(times_ms), times_ms, result


def run_duckdb_report_from_parquet(parquet_path: Path, runs: int = 5):
    sql = """
    SELECT
        plant,
        machine_type,
        SUM(failure_count) AS failures,
        SUM(maintenance_count) AS maintenance_events,
        SUM(estimated_downtime_hours) AS est_downtime_hours,
        SUM(telemetry_rows) AS telemetry_rows,
        ROUND(AVG(avg_vibration), 4) AS avg_vibration
    FROM read_parquet(?)
    GROUP BY plant, machine_type
    ORDER BY failures DESC, est_downtime_hours DESC, plant ASC, machine_type ASC
    """
    con = duckdb.connect(":memory:")
    p_str = str(parquet_path.resolve())
    result = con.execute(sql, [p_str]).fetchall()
    times_ms = []
    for _ in range(runs):
        t0 = time.perf_counter()
        result = con.execute(sql, [p_str]).fetchall()
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    con.close()
    return statistics.median(times_ms), times_ms, result


def main() -> None:
    parser = argparse.ArgumentParser(description="Export monthly summary to Parquet and compare SQLite vs DuckDB.")
    parser.add_argument("--db", type=Path, required=True, help="Path to SQLite database (read-only source)")
    parser.add_argument("--month", type=str, default="2015-03", help="Target month in YYYY-MM format (default: 2015-03)")
    parser.add_argument("--out-dir", type=Path, default=Path("data/exports"), help="Parquet output directory")
    parser.add_argument("--runs", type=int, default=5, help="Measured repetitions after warmup (default: 5)")
    args = parser.parse_args()

    s_conn = sqlite3.connect(f"file:{args.db.resolve()}?mode=ro", uri=True)
    parquet_file = export_monthly_parquet(s_conn, args.month, args.out_dir)
    s_conn.close()

    sq_med, sq_all, sq_rows = run_sqlite_report(args.db, args.month, runs=args.runs)
    dk_med, dk_all, dk_rows = run_duckdb_report_from_parquet(parquet_file, runs=args.runs)

    print(f"Exported one-way Parquet ({args.month}): {parquet_file}")
    print(f"\nManaging Director Report ({args.month}) — failures & downtime per plant and machine type:")
    for r in dk_rows:
        print(
            f"  plant={r[0]} | machine_type={r[1]} | failures={r[2]} | "
            f"maint={r[3]} | est_downtime_h={r[4]} | telem_rows={r[5]} | avg_vib={r[6]}"
        )

    print(f"\nFair Timing Comparison (after 1 warmup, {args.runs} measured runs):")
    print(f"  SQLite (read-only .db):   median {sq_med:.3f} ms | runs {[round(x, 3) for x in sq_all]} | rows={len(sq_rows)}")
    print(f"  DuckDB (Parquet file):     median {dk_med:.3f} ms | runs {[round(x, 3) for x in dk_all]} | rows={len(dk_rows)}")


if __name__ == "__main__":
    main()
