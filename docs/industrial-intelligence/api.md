# MachineX HTTP API

Generated from the route table in `UI/backend/app.py` (also served live at `GET /api/docs`).
All GET routes open the database **read-only** (`mode=ro`); only the routes marked *writes* open it for writing.
POST requests must send `Content-Type: application/json` and, from a browser, an `Origin` equal to the server.

Common query parameters: `as_of=YYYY-MM-DD` (results use data up to that morning's 06:00 reading), `period=24h|7d|30d|90d|all|custom` with `from`/`to`, `scenario=<id>` (Simulation mode), `plant`, `model`, `shift`. `retrospective=1` is required to see data after as_of (never used by predictions).

| Method | Path | Writes | Description |
|---|---|---|---|
| GET | `/api/health` | no |  |
| GET | `/api/plants` | no |  |
| GET | `/api/plants/{id}/machines` | no |  |
| GET | `/api/machines/{id}` | no | Machine details. With ?as_of=YYYY-MM-DD every statistic only uses data up to |
| GET | `/api/daily-report` | no |  |
| POST | `/api/daily-report/generate` | **yes** |  |
| POST | `/api/tasks/{id}/inspected` | **yes** |  |
| GET | `/api/daily-report/preview` | no | READ-ONLY preview of the tasks POST /api/daily-report/generate would record |
| GET | `/api/docs` | no | This route list |
| GET | `/api/analytics/overview` | no | Management dashboard KPIs and charts (as_of, period, plant, model, scenario) |
| GET | `/api/machines` | no | Machine explorer list with risk, priority and state (as_of, scenario, sort, page, page_size) |
| GET | `/api/machines/compare` | no | Side-by-side comparison over one window (ids, as_of, period, scenario) |
| GET | `/api/machines/{id}/telemetry` | no | Sensor history, statistics, baseline, threshold status, per-morning `threshold_history` and events (as_of, period, from, to, resolution, retrospective) |
| GET | `/api/machines/{id}/thresholds` | no | Sensor operating ranges and anomaly thresholds from alert_rule: baseline, 24 h average, latest reading, lower/upper boundary, deviation, status, check-in outcome, reference range, explanation (as_of) |
| GET | `/api/alerts` | no | Recorded alerts (alert table) with rule, source (immediate telemetry alert = database trigger T-15, or historical predictive alert = daily check-in), reading and baseline evidence, the other source's active alert for the same machine and rule (`companion`), and a summary incl. `active_machines` and `active_same_rule_both_sources` (as_of \| all=1, plant, machine, rule, state = active\|closed\|all\|open\|acknowledged\|resolved\|dismissed, origin, limit) |
| GET | `/api/alert-rules` | no | Every alert_rule row (T-13 seeds and the extension's rules), and which evaluator applies it: the T-15 trigger, the daily check-in or both |
| POST | `/api/alerts/{id}/status` | yes | Administrator: acknowledge, resolve or dismiss (with a reason) an IMMEDIATE alert opened by the database trigger; check-in tasks are refused (body status, at, reason). Local proposal, see docs/ALERT-SYSTEM-COEXISTENCE-REPORT.md |
| GET | `/api/telemetry/compare` | no | One sensor for several machines on a shared time axis (machines, metric, as_of, period) |
| GET | `/api/machines/{id}/lifecycle` | no | Lifecycle timeline items: errors, failures, replacements, alerts, anomalies, plans, simulated stops |
| GET | `/api/machines/{id}/risk` | no | Explainable risk score, factor contributions, trend and recommendations (as_of, days) |
| GET | `/api/risk/overview` | no | Fleet risk ranking, bands, plant x sensor matrix, component exposure (as_of, plant, model) |
| GET | `/api/risk/evaluation` | no | Retrospective chronological backtest: precision / recall / FPR (from, to, horizon) |
| GET | `/api/states` | no | Primary-state intervals, stop episodes and source markers (scenario, machines / machine, as_of, period) |
| GET | `/api/states/catalog` | no | State, activity and provenance definitions |
| GET | `/api/episodes/{id}` | no | One fault / maintenance / inspection stop with activities and duration breakdown |
| GET | `/api/oee` | no | OEE, losses, waterfall, Pareto, trend and shift comparison (scenario, as_of, period, plant, model, machine, shift, group_by) |
| GET | `/api/reliability` | no | Historical failure statistics and simulated MTBF / MTTR (as_of, period, plant, model, machine, scenario) |
| GET | `/api/scenarios` | no | Simulated scenarios |
| GET | `/api/scenarios/profiles` | no | Scenario profiles and base parameters |
| GET | `/api/scenarios/{id}` | no | Scenario parameters, shift policy, cycle times and validation report |
| POST | `/api/scenarios/generate` | **yes** | Generate a reproducible scenario (name, profile, seed, start_day, end_day, plant_ids, machine_ids, overrides) |
| POST | `/api/scenarios/{id}/delete` | **yes** | Delete a simulated scenario and all of its generated rows |
| GET | `/api/maintenance/calendar` | no | Calendar events (from, to, as_of, plant, technician, scenario) |
| GET | `/api/technicians` | no | Technicians, coverage, booked plans, conflicts, simulated workload |
| GET | `/api/technicians/suggest` | no | Technician candidates for a machine (machine, component, start, end) |
| POST | `/api/maintenance/plans/validate` | no | Validate a plan without saving (read-only) |
| POST | `/api/maintenance/plans` | **yes** | Create a maintenance plan (validated; double bookings refused) |
| POST | `/api/maintenance/plans/{id}` | **yes** | Update / complete / cancel a plan |
| GET | `/api/supply-network` | no | Plants, supply links, reach and exposure (as_of, plant) |
| GET | `/api/plants/{id}/layout` | no | Schematic layout with machine status (as_of, scenario) |
| GET | `/api/db/overview` | no | Tables, provenance classes, keys, indexes, triggers, migrations |
| GET | `/api/db/integrity` | no | quick_check, foreign_key_check and scenario validation |
| GET | `/api/db/query-plans` | no | EXPLAIN QUERY PLAN and measured timings for a fixed query catalogue |
