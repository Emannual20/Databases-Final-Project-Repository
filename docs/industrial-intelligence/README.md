# MachineX — industrial intelligence extension (local development branch)

Branch `feature/industrial-intelligence-aligned` (corrected version of
`feature/industrial-intelligence`), built on top of Rayan's UI
(`d3adbe3 UI: site map, factory floor, daily check-in with predictive maintenance`)
with the group's approved project files from main `c2a94c5` (T-10 names).
Local only: nothing in this branch has been pushed, merged or deployed.

The extension's own documents are in this folder. The **approved team
specification** is `MachineX-schema/README.md` and `MachineX-schema/docs/`
(identical to main `c2a94c5`); nothing here replaces it.

| Document | Contents |
|---|---|
| [methodology.md](methodology.md) | Data provenance, Historical vs Simulation mode, `as_of`, risk score, scenario generator, machine states, OEE and reliability formulas |
| [schema-er.md](schema-er.md) | Schema v5 tables and Mermaid ER diagrams (generated from the database catalogue) |
| [api.md](api.md) | Every HTTP route, read-only vs writing (generated from the route table) |
| [performance.md](performance.md) | **Measured** API and page timings, 3D benchmark, query plans |
| [integration-notes.md](integration-notes.md) | How this fits the teammates' backlog items, known limitations, what was not built |
| [ALIGNMENT-REPORT.md](ALIGNMENT-REPORT.md) | **Current report**: audit findings D-01 … D-19, what was corrected and how it was verified |
| [FINAL-REPORT.md](FINAL-REPORT.md) | Report of the first (v4) version, with corrections marked |

## Run it

```powershell
# 1. one-time: make a development copy of the database and migrate it to v5
#    (never run against the original runtime database)
python UI/backend/industrial/migrate.py --source <path to machinex.db> --db %LOCALAPPDATA%\MachineX\machinex-dev-v5.db --v5
#    or upgrade an existing v4 COPY:  migrate.py --db <copy of a v4 db> --v5

# 2. start the server (localhost only)
python UI/backend/app.py --port 8002 --db %LOCALAPPDATA%\MachineX\machinex-dev-v5.db
# open http://127.0.0.1:8002/
```

The migration copies the source with SQLite's online backup API (refuses to
overwrite an existing file), fingerprints the 17 original tables (SHA-256 per
table), applies `MachineX-schema/migrations/004_industrial_extension.sql`
in one transaction, builds `sensor_day`, the schematic layout and three
default scenarios, then re-fingerprints: if any original table changed it
stops with an error. Report: `migration-report.json`.

`--v5` then applies `005_story_alignment.sql` (approved plant names and
Hesse via a rebuild of `plant` with the approved definition, Tom Brown,
`plant_location`, event links, product placement, technician trigger),
verifies that the company tables equal the approved `schema.sql` +
`seed.sql`, regenerates the three scenarios with generator 1.1 (same seeds)
and re-fingerprints every source table. Report: `migration-report-v5.json`.

## Tests

```powershell
python -m unittest discover -s UI/backend/tests -v       # 96 tests (6 original + 90 extension; 11 need the v5 dev DB)
cd MachineX-schema; python -m unittest discover -s tests  # 90 team schema tests (approved version)
python tools/e2e/test_e2e.py                              # 12 browser tests (Playwright + system Chrome)
```

| Suite | What it proves |
|---|---|
| `test_oee_math.py` (30) | The brief's fixture (480 / 30 / 25 / 45 min, 342 parts, 9 rejects, 60 s → A 84.4444 %, P 90.0000 %, Q 97.3684 %, OEE 74.0000 %), edge cases (zero planned/run time, missing cycle time or rejects, rejects > total, negative input, P > 100 % flagged not capped), pooling, interval clipping, MTBF/MTTR/Ao |
| `test_industrial.py` (24) | On a synthetic DB from `schema.sql` + `seed.sql`: migration leaves original tables byte-identical, triggers reject overlaps and production outside RUN, generator is deterministic per seed and covers every second without overlap, failures anchor FAULT episodes, OEE equals a recomputation from raw intervals, **every GET leaves the database file hash unchanged**, viewing the check-in creates no task, the write guard (415 / 403), plan conflicts, bad input → 400/404, and **no future leakage** (results for an as_of day are identical after deleting all later data) |
| `test_devdb.py` (6) | On the real 2015 data (read-only): the window-function drift reproduces `predictive.detect` exactly on 21 mornings, task kinds match, the README's 2015-03-31 example (maintenance for machines 17, 33, 39, 51, 93; machine 17 high), integrity, every scenario validates |
| `test_alignment.py` (25) | Regression tests for the audit findings: approved plant names/state and the Bavaria rejection, an old-named DB renamed by the v5 migration with ids kept, technician directory, coordinates by plant_id, no obsolete name in active code, unattended restart checks and the double-booking trigger, simultaneous failures as one stop with original timestamps, specialty labels, series-at-assembly-plant trigger, viewing never writes, auto-closed tasks cannot be ticked, malicious inputs rejected, machines vs tasks |
| `tools/e2e/test_e2e.py` (12) | 20 routes × 2 modes render with no console error, failed request or **external request** (offline), viewing never POSTs, shared selection, Simulation mode, 2D factory, 3D canvas, plan creation + conflict, dark theme, explicit "Record tasks", **real WebGL click selects the right machine** (plants 2, 5, 1), approved names on every main page and no obsolete name, browsing + reload leaves the DB file hash unchanged |

## What was built (summary)

* **Shell**: collapsible sidebar, shared context bar (factory, machine, type, as-of day, period, shift, Historical/Simulation mode, scenario), breadcrumbs, light/dark themes, lazy-loaded modules with request cancellation. Rayan's map, floor and list views are kept and themed.
* **Nine modules**: management overview · sensor analytics · lifecycle timeline · machine explorer + machine page · risk & reliability · maintenance planning calendar · supply network · 3D factory (+2D fallback) · machine states, downtime and OEE. Plus predictive check-in, scenarios, database analytics, reports.
* **Backend**: `UI/backend/industrial/` (routes, analytics, risk, generator, operations/OEE, planning, network, dbinfo, migrate, oee_math), all SQL parameterised, all GETs on a read-only connection.
* **Defects fixed in the original**: viewing the check-in POSTed and wrote tasks (now GET + read-only preview + explicit *Record tasks* button); machine statistics used future data (now bounded by `as_of`); cross-site `text/plain` POSTs could write (now JSON + same-origin required).
