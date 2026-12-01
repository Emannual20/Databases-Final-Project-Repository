# Ingestion baseline

Owner: Person 6 (evaluation). First measurement, taken while building the pipeline. Rerun it on a team laptop and add a row: numbers depend on the machine.

**Command:** `uv run python ingest.py --rebuild` (schema v3, no extra indexes, no triggers yet)

| Date | Machine | Python / SQLite | File | Rows | Seconds | Rows/s |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-11-30 | Cloud Linux container | 3.13.18 / 3.53.1 | `PdM_telemetry.csv` | 876,100 | 11.0 | ~79,000 |
| 2026-11-30 | Cloud Linux container | 3.13.18 / 3.53.1 | `PdM_errors.csv` | 3,919 | 0.05 | ~76,000 |
| 2026-11-30 | Cloud Linux container | 3.13.18 / 3.53.1 | `PdM_maint.csv` | 3,286 | 0.04 | ~79,000 |
| 2026-11-30 | Cloud Linux container | 3.13.18 / 3.53.1 | second run, all files | 0 new | ~10 | (all rows skipped) |
| 2026-12-01 | Windows 11 laptop | 3.15.1 / 3.53.1 | `PdM_telemetry.csv` | 876,100 | 7.22 | 121,404 |
| 2026-12-01 | Windows 11 laptop | 3.15.1 / 3.53.1 | second run, all files | 0 new | 6.31 | (all rows skipped) |

**Result:** 0 rows quarantined, `PRAGMA integrity_check` = ok, `PRAGMA foreign_key_check` = no rows.

**Database size:** 103,833,600 bytes (25,350 pages of 4,096 bytes), about 99 MiB.

**Next measurements (T-19):** the same load with the alert trigger switched on, to show what the trigger costs per row.
