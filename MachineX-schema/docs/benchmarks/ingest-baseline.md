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
| 2026-12-01 | Windows 11, second laptop (Claude Code run) | 3.14.8 / 3.53.1 | `PdM_telemetry.csv` | 876,100 | 14.55 | 60,198 |
| 2026-12-01 | Windows 11, second laptop (Claude Code run) | 3.14.8 / 3.53.1 | second run, all files | 0 new | 12.89 | (all rows skipped) |

**Run output with the skipped column, 1 Dec 2026**

Run with Claude Code on Windows 11, Python 3.14.8, SQLite 3.53.1, after Myo Min Lin's Windows 11 runs above.

First run (`uv run python ingest.py --rebuild`):

```
file                  rows read   inserted   skipped  quarantined   seconds     rows/s
PdM_machines.csv            100        100         0            0      0.01     17,119
PdM_telemetry.csv       876,100    876,100         0            0     14.55     60,198
PdM_errors.csv            3,919      3,919         0            0      0.06     63,163
PdM_failures.csv            761        761         0            0      0.02     47,960
PdM_maint.csv             3,286      3,286         0            0      0.05     63,433

Rows in quarantine (all runs): 0. Rows already present were skipped, so a second run inserts 0.

Machines per plant:
  Düsseldorf  25
  Gütersloh   20
  Bielefeld   24
  Cologne     23
  Frankfurt    8
```

Second run (`uv run python ingest.py`):

```
file                  rows read   inserted   skipped  quarantined   seconds     rows/s
PdM_machines.csv            100          0       100            0      0.00     61,671
PdM_telemetry.csv       876,100          0   876,100            0     12.89     67,944
PdM_errors.csv            3,919          0     3,919            0      0.05     74,665
PdM_failures.csv            761          0       761            0      0.01     79,750
PdM_maint.csv             3,286          0     3,286            0      0.04     76,954

Rows in quarantine (all runs): 0. Rows already present were skipped, so a second run inserts 0.

Machines per plant:
  Düsseldorf  25
  Gütersloh   20
  Bielefeld   24
  Cologne     23
  Frankfurt    8
```

**Result:** 0 rows quarantined, `PRAGMA integrity_check` = ok, `PRAGMA foreign_key_check` = no rows.

**Database size:** 103,833,600 bytes (25,350 pages of 4,096 bytes), about 99 MiB.

**Next measurements (T-19):** Compare `uv run python ingest.py --rebuild` (default: `trg_telemetry_check_alert_rules` disabled during historical bulk load, then re-enabled for live inserts) against `uv run python ingest.py --rebuild --with-alert-triggers` (trigger active during the 876,100-row bulk load) to quantify per-row trigger overhead.
