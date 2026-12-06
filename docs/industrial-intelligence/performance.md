# Performance (measured): extended-application benchmarks

> **Scope.** These are benchmarks of *this extended application* (its API, pages and 3D view) on a v4/v5 development copy that carries four extra indexes on original tables. They are **not** the team's official index proof (T-12/T-16, Person 4) or evaluation (T-19, Person 6); those must be measured on a v3 database built from the approved files without the extra indexes.

## 0. Re-measurement after the story alignment (schema v5, generator mx-opsgen/1.1)

Measured 2026-12-03, about 23:20, server on 127.0.0.1:8002 with `machinex-dev-v5.db` (same machine, SQLite 3.49.1). Median of 5 sequential requests after one warm-up; raw data in `performance-measured.json` (overwritten by this run). Sections 1-5 below are the earlier v4 measurement (19:13), kept for comparison; their scenario counts refer to generator 1.0.

| Request | Median (v5) |
|---|---:|
| Health | 42 ms |
| Machine detail (as_of) | 28 ms |
| Daily report (read) | 14 ms |
| Daily report preview | 51 ms |
| Management overview, 7 days | 75 ms |
| Management overview, 90 days | 226 ms |
| Management overview + scenario, 30 days | 580 ms |
| Machine list (100, risk-sorted) | 64 ms |
| Machine comparison (4) | 22 ms |
| Telemetry raw, 7 days | 14 ms |
| Telemetry 6 h buckets, 90 days | 47 ms |
| Telemetry daily buckets, full history | 85 ms |
| Telemetry comparison (3 machines, 30 days) | 54 ms |
| Lifecycle, full history | 18 ms |
| Machine risk + 60-day trend | 43 ms |
| Fleet risk ranking | 82 ms |
| Retrospective evaluation, Feb-May | 827 ms |
| State timeline, 1 machine, 7 days | 18 ms |
| State timeline, 12 machines, 7 days | 56 ms |
| OEE fleet, 7 days | 529 ms |
| OEE fleet, 30 days | 1260 ms |
| OEE by machine, 30 days | 1286 ms |
| Stop episode | 16 ms |
| Reliability + scenario, 30 days | 426 ms |
| Maintenance calendar, 1 month + scenario | 236 ms |
| Technician suggestion | 10 ms |
| Supply network + selection | 72 ms |
| Plant layout + states | 117 ms |
| Database overview | 79 ms |

Scenario generation with mx-opsgen/1.1 (from `migration-report-v5.json` in the database folder): baseline Jan–Jun 186,007 state intervals / 7,644 stops / 87,164 production rows; breakdowns Mar–Apr 74,270 / 8,493 / 34,862; technician shortage Mar–Apr 63,043 / 2,615 / 29,240. The whole v4 → v5 migration including all three scenarios took 56 s.


Every number on this page was **measured on this computer**; nothing is estimated. Raw data: `performance-measured.json`, `performance-pages.json`, `performance-query-plans.json`, and the migration report. Re-run with `tools/perf/measure.py`, `tools/perf/measure_pages.py` and the *Run EXPLAIN + timings* button on the Database analytics page.

Environment: Windows-11-10.0.26300-SP0, Python 3.12.10, SQLite 3.49.1, development database 187 MB (876,100 telemetry rows; 3 scenarios, 337,722 state intervals). Measured 2026-12-03T19:13:53.

## 1. API response times (median of 5 sequential requests after one warm-up, server on 127.0.0.1)

| Request | Median | Min | Max | Response size |
|---|---:|---:|---:|---:|
| Health | 48 ms | 36 ms | 52 ms | 0.3 KiB |
| Machine detail (as_of) | 30 ms | 18 ms | 51 ms | 5.2 KiB |
| Daily report (read) | 12 ms | 11 ms | 31 ms | 12.2 KiB |
| Daily report preview | 67 ms | 61 ms | 90 ms | 0.2 KiB |
| Management overview, 7 days | 121 ms | 99 ms | 146 ms | 8.7 KiB |
| Management overview, 90 days | 260 ms | 190 ms | 321 ms | 17.1 KiB |
| Management overview + scenario, 30 days | 583 ms | 548 ms | 706 ms | 26.5 KiB |
| Machine list (100, risk-sorted) | 64 ms | 40 ms | 78 ms | 62.7 KiB |
| Machine comparison (4) | 16 ms | 14 ms | 46 ms | 4.4 KiB |
| Telemetry raw, 7 days | 24 ms | 15 ms | 41 ms | 59.8 KiB |
| Telemetry 6 h buckets, 90 days | 57 ms | 40 ms | 71 ms | 247.2 KiB |
| Telemetry daily buckets, full history | 97 ms | 72 ms | 112 ms | 260.3 KiB |
| Telemetry comparison (3 machines, 30 days) | 34 ms | 28 ms | 63 ms | 227.0 KiB |
| Lifecycle, full history | 28 ms | 24 ms | 46 ms | 48.6 KiB |
| Machine risk + 60-day trend | 26 ms | 15 ms | 34 ms | 59.2 KiB |
| Fleet risk ranking | 60 ms | 48 ms | 90 ms | 115.9 KiB |
| Retrospective evaluation, Feb-May | 866 ms | 817 ms | 933 ms | 1.6 KiB |
| State timeline, 1 machine, 7 days | 11 ms | 10 ms | 14 ms | 54.0 KiB |
| State timeline, 12 machines, 7 days | 67 ms | 42 ms | 74 ms | 512.7 KiB |
| OEE fleet, 7 days | 599 ms | 584 ms | 649 ms | 36.9 KiB |
| OEE fleet, 30 days | 1407 ms | 1310 ms | 1588 ms | 78.4 KiB |
| OEE by machine, 30 days | 1527 ms | 1468 ms | 1592 ms | 225.7 KiB |
| Stop episode | 12 ms | 10 ms | 27 ms | 4.3 KiB |
| Reliability + scenario, 30 days | 454 ms | 433 ms | 527 ms | 2.6 KiB |
| Maintenance calendar, 1 month + scenario | 229 ms | 213 ms | 344 ms | 243.1 KiB |
| Technician suggestion | 11 ms | 9 ms | 34 ms | 1.6 KiB |
| Supply network + selection | 71 ms | 50 ms | 88 ms | 10.6 KiB |
| Plant layout + states | 131 ms | 119 ms | 176 ms | 9.4 KiB |
| Database overview | 60 ms | 54 ms | 87 ms | 49.0 KiB |

Slowest: fleet OEE over 30 days (≈1.4–1.5 s) clips and aggregates ~70 k state intervals plus production counts in SQL; the retrospective evaluation (≈0.9 s) scores 12 000 machine-mornings. Both are on-demand views. Everything on the default 7-day context answers in under 0.6 s.

## 2. Page render times (Chrome (headless, system install), 1440x900; median of 3 full loads after a warm-up)

_full page load incl. shell, vendored libraries and data, until no loading placeholder remains_

| Module | Mode | Median | Min | Max |
|---|---|---:|---:|---:|
| Management overview | historical | 785 ms | 736 ms | 947 ms |
| Machine explorer | historical | 629 ms | 597 ms | 640 ms |
| Sensor analytics | historical | 475 ms | 438 ms | 518 ms |
| Lifecycle | historical | 315 ms | 292 ms | 317 ms |
| Risk & reliability | historical | 613 ms | 567 ms | 637 ms |
| Planning calendar | historical | 564 ms | 480 ms | 599 ms |
| Supply network | historical | 347 ms | 340 ms | 402 ms |
| 3D factory | simulation | 448 ms | 444 ms | 454 ms |
| States & OEE (7 days) | simulation | 959 ms | 948 ms | 1027 ms |
| Database analytics | historical | 418 ms | 404 ms | 431 ms |
| Original map + check-in | historical | 333 ms | 329 ms | 354 ms |

## 3. 3D factory

Measured with the *Measure FPS* button (3-second camera orbit, plant 2 Gütersloh, 20 machines): **120 FPS** (the display refresh limit of this machine), 10 draw calls, 262 triangles. Machines of one type share one `InstancedMesh`; the scene renders on demand (camera change, hover, data change), so it uses no GPU time while idle.

## 4. Query plans and timings (`EXPLAIN QUERY PLAN`, median of 5 runs)

| Query | Median | Rows | Plan |
|---|---:|---:|---|
| Sensor history of one machine over 30 days (machine explorer, sensor charts) | 2.04 ms | 720 | `SEARCH telemetry USING INDEX sqlite_autoindex_telemetry_1 (machine_id=? AND ts>? AND ts<?)` |
| Rule-model drift for all machines on one morning (window function over sensor_day) | 3.23 ms | 800 | `CO-ROUTINE (subquery-2)`<br>`SEARCH sensor_day USING PRIMARY KEY (ANY(machine_id) AND report_day>? AND report_day<?)`<br>`USE TEMP B-TREE FOR LAST TERM OF ORDER BY`<br>`SCAN (subquery-2)` |
| Same morning computed from raw telemetry (original predictive.py query) | 12.32 ms | 100 | `SCAN m`<br>`SEARCH t USING INDEX sqlite_autoindex_telemetry_1 (machine_id=? AND ts>? AND ts<?)` |
| Pareto of failure causes with a cumulative window sum (dashboard) | 0.78 ms | 4 | `CO-ROUTINE (subquery-3)`<br>`CO-ROUTINE (subquery-4)`<br>`CO-ROUTINE c`<br>`SEARCH failure_event USING INDEX ix_failure_event_ts (ts<?)`<br>`USE TEMP B-TREE FOR GROUP BY`<br>`SCAN c`<br>`SCAN (subquery-4)`<br>`USE TEMP B-TREE FOR ORDER BY`<br>`SCAN (subquery-3)` |
| Fleet failures in a time range (uses ix_failure_event_ts) | 0.30 ms | 50 | `SEARCH failure_event USING INDEX ix_failure_event_ts (ts>? AND ts<?)`<br>`USE TEMP B-TREE FOR GROUP BY` |
| OEE time aggregation with interval clipping (scenario 1, one week) | 126.14 ms | 10 | `SEARCH state_interval USING INDEX ix_state_interval_shift (scenario_id=?)`<br>`USE TEMP B-TREE FOR GROUP BY` |
| Downstream reach of plant 2 (recursive CTE over plant_supply) | 0.25 ms | 4 | `CO-ROUTINE r`<br>`SETUP`<br>`SEARCH plant_supply USING COVERING INDEX sqlite_autoindex_plant_supply_1 (supplier_plant_id=?)`<br>`RECURSIVE STEP`<br>`SCAN r`<br>`SEARCH ps USING COVERING INDEX sqlite_autoindex_plant_supply_1 (supplier_plant_id=?)`<br>`SCAN r`<br>`USE TEMP B-TREE FOR GROUP BY` |

## 5. Migration and scenario generation (from `migration-report.json`)

| Step | Seconds |
|---|---:|
| fingerprint original tables | 4.59 |
| apply 004_industrial_extension.sql | 0.02 |
| build sensor_day (36600 rows) | 2.25 |
| schematic layout (100 machines) | 0.01 |
| scenario baseline-2015h1: {'state_intervals': 194356, 'stop_episodes': 8025, 'activities': 10763, 'production_rows': 90921, 'anchored_failures': 394, 'anchored_maintenance': 1020} | 19.14 |
| scenario breakdowns-spring: {'state_intervals': 77249, 'stop_episodes': 8519, 'activities': 9455, 'production_rows': 36215, 'anchored_failures': 128, 'anchored_maintenance': 348} | 7.46 |
| scenario tech-shortage-spring: {'state_intervals': 66117, 'stop_episodes': 2668, 'activities': 3688, 'production_rows': 30602, 'anchored_failures': 128, 'anchored_maintenance': 348} | 5.84 |

Original tables changed: **0**; integrity_check: **ok**; foreign-key violations: **0**.
