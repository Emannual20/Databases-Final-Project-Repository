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
* `interface/` and `work_orders.sql` (Datasette work-order pages): Safe — every write uses bound parameters; covered by `tests/test_interface.py`.
* `UI/backend/` (extended application): Safe — user input is validated and bound; its tests send injection payloads (`' OR 1=1--`, `; DROP TABLE`) and get 400 responses.

## Load Throughput (With vs. Without Alert Trigger)
Measured on the real data (`ingest.py --rebuild`, `PdM_telemetry.csv`, 876,100 rows) — MacBook Air, Python 3.14.0, SQLite 3.50.4:
* **Without alert trigger (default bulk load):** `4.07 s` (`215,037 rows/s`)
* **With alert trigger (`--with-alert-triggers`):** `34.93 s` (`25,079 rows/s`)
The trigger checks every inserted reading against the active rules, so the bulk load switches it off and restores it afterwards.

## Database Size (With vs. Without Index)
Measured on the real database (876,100 telemetry rows) — MacBook Air, Python 3.14.0, SQLite 3.50.4:
* **Without index:** `98566144 bytes` (copy of `machinex.db` with both indexes from `indexes.sql` dropped, then `VACUUM`)
* **With index (`indexes.sql`, created by `ingest.py` after the load):** `138485760 bytes`
* **Cost of the index:** `+39919616 bytes` (about `+39.92 MB`)

## Q1 Query Timings (Before vs. After Index)
`bench_q1.py`, Q1 at `as_of = 2015-03-31 06:00:00`, plant empty, 1 warm-up run then median of 5 — real database, MacBook Air, Python 3.14.0, SQLite 3.50.4:
* **Without index:** `101.8 ms` — plan: `SCAN t USING INDEX sqlite_autoindex_telemetry_1` (reads every reading)
* **With index:** `2.1 ms` — plan: `SEARCH t USING COVERING INDEX ix_telemetry_ts_machine_vib (ts>? AND ts<?)`
Both return `Machining Centre 3` (`Gütersloh`) first. Jonathan's original index proposal and measurements (T-16) are in [commit `06ded6d`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/06ded6d).

## SQLite vs. DuckDB Monthly Report Comparison
* **Command:** `uv run python export.py --db machinex.db --month 2015-03` (one command exports one-way Parquet from `failure_event`, `maintenance_event`, and `telemetry` monthly summary, prints the managing director report by plant and machine type, and runs the comparison) — MacBook Air, Python 3.14.0, SQLite 3.50.4
* **Method:** One-way export from read-only SQLite DB (`?mode=ro`) to Parquet (`monthly_summary_2015-03.parquet`), followed by 1 unmeasured warmup run and 5 measured `time.perf_counter()` runs on the real database (`2015-03`, 12 plant/machine-type rows; estimated downtime modeled at `4.0 h` per maintenance event since `schema.sql` has no explicit downtime column) — MacBook Air, Python 3.14.0, SQLite 3.50.4
* **SQLite timing:** median `123.266 ms` across 5 runs (`[120.614, 122.197, 123.283, 124.89, 123.266] ms`) — MacBook Air, Python 3.14.0, SQLite 3.50.4
* **DuckDB timing:** median `0.849 ms` across 5 runs (`[0.955, 0.849, 0.837, 0.849, 0.821] ms`, DuckDB 2.0.1 reading exported Parquet) — MacBook Air, Python 3.14.0, SQLite 3.50.4
* **Note on fairness:** SQLite aggregates the raw tables, while DuckDB aggregates the exported monthly summary (one row per machine), so the two timings measure different amounts of work. The comparison shows the cost of each route, not which engine is faster.

## Fair Question: Unsafe vs. Fixed Test & Evidence
* **Unsafe test:** `SELECT machine_name FROM machine WHERE machine_name = '<input>'` with `x' OR '1'='1` returns all 100 machines.
* **Fixed version:** `SELECT machine_name FROM machine WHERE machine_name = ?` with `(user_input,)` returns 0 rows.
* **Evidence:** `tests/test_injection.py` passes (`OK`), and the code sweep across `ingest.py`, `queries.sql`, `serve.py`, `interface/`, and `UI/backend/` confirmed no unsafe user-input string SQL.

## Known Limitations
* Simulated 2015 data
* Units not stated
* The placement rule is ours
* Timings are from one laptop; other machines will differ.
