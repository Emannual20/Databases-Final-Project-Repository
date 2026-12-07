# MachineX Evaluation & Benchmarks (P6)

**Owner:** Person 6 — Jomarie (Pod B: Proof)

## Environment Metadata
* **Laptop / Hardware:** MacBook Air (macOS)
* **Python Version:** Python 3.14.0
* **SQLite Version:** SQLite 3.50.4

## Code Sweep for String-Built SQL
* `ingest.py`: Safe — data inserts use `?` bound parameters; `SELECT COUNT(*) FROM {table}` in `count_rows()` uses constant table names only.
* `queries.sql`: Safe — all named queries use bound parameters (`:as_of`, `:plant`, `:machine_id`).
* `serve.py`: Safe — configures Datasette canned queries with bound parameters.

## Load Throughput (With vs. Without Alert Trigger)
Measured on `tests/fixtures/clean` (`PdM_telemetry.csv`, 1,276 rows):
* **Without alert trigger (`ingest.py --rebuild`):** `0.01 s` (`167,775 rows/s`) — MacBook Air, Python 3.14.0, SQLite 3.50.4
* **With alert trigger (`ingest.py --rebuild --with-alert-triggers`):** `0.03 s` (`36,461 rows/s`) — MacBook Air, Python 3.14.0, SQLite 3.50.4

## Database Size (With vs. Without Index)
Measured on clean fixture DB (`tests/fixtures/clean`) before and after applying `indexes.sql` (`ix_telemetry_ts_machine_vib` and `ix_error_event_ts_machine`):
* **Without index:** `430,080 bytes` (`420.00 KiB`) — MacBook Air, Python 3.14.0, SQLite 3.50.4
* **With index (`indexes.sql`):** `430,080 bytes` (`420.00 KiB`, `+0 bytes` on clean fixture; `indexes.sql` documents `+69,632 bytes` on prior sample / `+35.1 MB (+33.5%)` at ~877k telemetry rows) — MacBook Air, Python 3.14.0, SQLite 3.50.4

## Q1 Query Timings (from Person 4 — Jonathan)
Source: `origin/querries-and-performance_P4` (`06ded6d`, `P4_querries_and_performance/q1_before_after.txt`, `as_of = 2015-03-31 06:00:00`; exact laptop, Python, and SQLite versions were not stated in Jonathan's benchmark output):
* **Clean fixture (1,276 telemetry rows), BEFORE index:** `~0.30 ms` (median of 5 runs) — Source: P4 branch `06ded6d` (laptop, Python, and SQLite version not stated)
* **Clean fixture (1,276 telemetry rows), AFTER index:** `~0.22 ms` (median of 5 runs) — Source: P4 branch `06ded6d` (laptop, Python, and SQLite version not stated)
* **Scaled synthetic (~877,000 telemetry rows), BEFORE index:** `~168.58 ms` (median of 5 runs) — Source: P4 branch `06ded6d` (laptop, Python, and SQLite version not stated)
* **Scaled synthetic (~877,000 telemetry rows), AFTER index:** `~3.36 ms` (`~50x` faster, median of 5 runs) — Source: P4 branch `06ded6d` (laptop, Python, and SQLite version not stated)

## SQLite vs. DuckDB Monthly Report Comparison
* **Command:** `python3 export.py --db tmp_t20.db --month 2015-01 --out-dir tmp_exports --runs 5` (one command exports one-way Parquet from `failure_event`, `maintenance_event`, and `telemetry` monthly summary, prints the managing director report by plant and machine type, and runs the comparison) — MacBook Air, Python 3.14.0, SQLite 3.50.4
* **Method:** One-way export from read-only SQLite DB (`?mode=ro`) to Parquet (`monthly_summary_<YYYY-MM>.parquet`), followed by 1 unmeasured warmup run and 5 measured `time.perf_counter()` runs on the same clean fixture (`2015-01`, 4 plant/machine-type groups; estimated downtime modeled at `4.0 h` per maintenance event since `schema.sql` has no explicit downtime column) — MacBook Air, Python 3.14.0, SQLite 3.50.4
* **SQLite timing:** median `0.238 ms` across 5 runs (`[0.229, 0.238, 0.219, 0.37, 0.239] ms`) — MacBook Air, Python 3.14.0, SQLite 3.50.4
* **DuckDB timing:** median `0.694 ms` across 5 runs (`[0.752, 0.766, 0.694, 0.625, 0.654] ms`, DuckDB 2.0.1 reading exported Parquet) — MacBook Air, Python 3.14.0, SQLite 3.50.4

## Fair Question: Unsafe vs. Fixed Test & Evidence
* **Unsafe test:** `SELECT machine_name FROM machine WHERE machine_name = '<input>'` with `x' OR '1'='1` returns all 100 machines.
* **Fixed version:** `SELECT machine_name FROM machine WHERE machine_name = ?` with `(user_input,)` returns 0 rows.
* **Evidence:** `tests/test_injection.py` passes (`OK`), and the code sweep across `ingest.py`, `queries.sql`, and `serve.py` confirmed no unsafe user-input string SQL.

## Known Limitations
* Simulated 2015 data
* Units not stated
* The placement rule is ours
