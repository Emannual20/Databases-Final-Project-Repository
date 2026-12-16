# MachineX Industrial Intelligence — the extended application

> **Current state (December 2026).** Installation and start commands: [main README](../../README.md#quick-start). Since the technician release the home page is the factory map, technicians sign in to a personal Daily check-in, and **Supply network** and **Machine lifecycle** are no longer part of the interface (their data, SQL and API remain); Risk & reliability shows the machine ranking only. See [technician access and interface changes](../GROUP-FEEDBACK-INTERFACE-AND-TECHNICIAN-ACCESS.md). The module list and test counts below describe the earlier extension.

Originally reviewed on branch `feature/p7-machinex-interface` (Person 7); the current version is on `feature/alert-trigger-interface-integration` (see the [main README](../../README.md) for the complete setup). It contains, in
this order: Person 5's branch `P5-Integrity-and-Automation` (T-13 … T-15,
including the work-order status trigger T-14), Person 7's Datasette
interface (T-09, T-18, T-27, see [`MachineX-schema/docs/interface`](../../MachineX-schema/docs/interface/INTERFACE-GUIDE.md)),
Rayan's interface branch `feature/ui-predictive-maintenance` (merged, his
commits unchanged), and the extended application built on Rayan's interface
(`UI/`). The group's approved specification stays `MachineX-schema/README.md`
and `MachineX-schema/docs/`; nothing here replaces it. Everything in `UI/`
beyond Rayan's original files is an **optional extension pending group review**,
except the work orders and query forms, which carry Person 7's official items.

| Document | Contents |
|---|---|
| [../interface/MACHINEX-P7-INTEGRATION-REPORT.md](../interface/MACHINEX-P7-INTEGRATION-REPORT.md) | **Person 7 integration report** and acceptance matrix |
| [methodology.md](methodology.md) | Data provenance, Historical vs Simulation mode, `as_of`, risk score, scenario generator, machine states, OEE and reliability formulas |
| [schema-er.md](schema-er.md) | Extension tables and Mermaid ER diagrams (generated from the database catalogue) |
| [api.md](api.md) | Every HTTP route, read-only vs writing (generated from the route table) |
| [performance.md](performance.md) | **Measured** API and page timings, 3D benchmark, query plans |
| [integration-notes.md](integration-notes.md) | How this fits the teammates' backlog items, known limitations |
| [THRESHOLD-REPORT.md](THRESHOLD-REPORT.md) | Sensor operating ranges and anomaly thresholds (alert_rule) |
| [SECURITY-REPORT.md](SECURITY-REPORT.md) | Public read-only mode, administrator sign-in, CSRF, audit log |
| [ALIGNMENT-REPORT.md](ALIGNMENT-REPORT.md), [FINAL-REPORT.md](FINAL-REPORT.md) | Earlier development reports (history) |

## Live demonstration

MachineX Industrial Intelligence is available through a public read-only
demonstration: https://buddybikes-hsbi.swedencentral.cloudapp.azure.com/machinex/

The hosted demonstration is optional. The project can also be installed and run
locally using the setup instructions below. Administrative functionality is
restricted to authorized users.

## Run it from a fresh clone

Requirements: Python 3.12 or newer and `uv` (the team's tooling). Windows
PowerShell shown; on Linux/macOS use `/` paths.

```powershell
git clone --branch feature/alert-trigger-interface-integration https://github.com/Emannual20/Databases-Final-Project-Repository.git
cd Databases-Final-Project-Repository\MachineX-schema
uv sync                                 # Datasette 0.65.6 (pinned)
uv run python ingest.py                 # downloads the 5 CSVs once, builds machinex.db (about 1 minute)
uv run python serve.py --open           # 1) the group's Datasette interface (official acceptance command)

cd ..
# 2) the extended application works on its OWN copy of the team database (never on machinex.db itself)
uv run --project MachineX-schema python UI/backend/industrial/migrate.py --source MachineX-schema/machinex.db --db machinex-app.db --v5
uv run --project MachineX-schema python UI/backend/industrial/migrate.py --db machinex-app.db --v6
uv run --project MachineX-schema python UI/backend/industrial/migrate.py --db machinex-app.db --v7
uv run --project MachineX-schema python UI/backend/industrial/migrate.py --db machinex-app.db --v8
uv run --project MachineX-schema python UI/backend/app.py --port 8002 --db machinex-app.db
# open http://127.0.0.1:8002/
```

* `--v5` copies the team database with SQLite's online backup API (it refuses
  to overwrite an existing file), applies `migrations/004` and `005`
  (extension tables, schematic layout, three default scenarios) and checks
  that every source table is byte-identical before and after (about 1 minute).
* `--v6` makes sure Person 5's work-order trigger is present (it already is
  in a database built from this branch) and aligns the extension's alert
  rules with Person 5's T-13 seed rules: see `UI/backend/industrial/rules.py`.
  Team decision (T-13, 6 Dec): one baseline rule per sensor, and the team's
  rule wins, so vibration uses `VIB_BASELINE_30` (+30 %) and the extension
  adds `VOLT_DRIFT`, `ROTATE_DROP` and `PRESSURE_DRIFT`.
* `--v7` lets each alert rule say who evaluates it (`alert_rule.evaluation_mode`):
  Person 5's trigger checks every reading for the `reading`/`both` rules, the
  daily check-in checks the 24-hour average for the `daily_average`/`both`
  rules. No threshold changes. `--v8` keeps one active alert per machine, rule
  **and source** (trigger or check-in), so the two never block each other on
  `VIB_BASELINE_30`. See `docs/SOURCE-AWARE-ALERT-INTEGRATION-REPORT.md`.
  Rollback: `--v8-rollback`, then `--v7-rollback`.
* A v6 database built **before** Person 5's T-13 seeds and T-15 trigger
  (4 Dec) has neither. Run `--team-alert-rules` on it first (after a backup):
  it adds `seed.sql`'s rules by `rule_code` with `seed.sql`'s values, installs
  `schema.sql`'s trigger, applies the T-13 decision above (switches the
  overlapping extension rule off, never deletes it or its alerts) and checks
  that no other table changed. Undo with `--team-alert-rules-rollback` (it
  refuses while any alert refers to the team rules).
* The extended application starts in **public read-only mode** with no
  administrator. To create work orders locally, create an account in the
  local auth database: `python UI/backend/admin_cli.py --auth-db machinex-app-auth.db set-password <name>` (hidden prompt)
  (see [SECURITY-REPORT.md](SECURITY-REPORT.md)).
* `machinex-app.db` and `machinex-app-auth.db` are local files: never commit them.

## Tests

```powershell
cd MachineX-schema; uv run python -m unittest discover -s tests       # team + Person 5 + Person 7 tests
cd ..; python -m unittest discover -s UI/backend/tests                 # extended application
uv run --no-project --with playwright python tools/e2e/test_e2e.py     # browser tests (Playwright + system Chrome)
```

Measured results on this branch are in the integration report. Some tests in
`UI/backend/tests` read the local development database
(`MACHINEX_DEV_DB`, default `%LOCALAPPDATA%\MachineX\machinex-dev-v6.db`) and
are skipped when it is absent. Point `MACHINEX_DEV_DB` at a database built
with the setup above (`machinex-app.db`): a file built before the T-13 seeds
still has `VIBRATION_DRIFT` active and gives machine 33 a task on 2015-03-31,
so `test_devdb` correctly fails on it.

| Suite | What it proves |
|---|---|
| `test_oee_math.py` (30) | The brief's fixture (480 / 30 / 25 / 45 min, 342 parts, 9 rejects, 60 s → A 84.4444 %, P 90.0000 %, Q 97.3684 %, OEE 74.0000 %), edge cases (zero planned/run time, missing cycle time or rejects, rejects > total, negative input, P > 100 % flagged not capped), pooling, interval clipping, MTBF/MTTR/Ao |
| `test_industrial.py` (24) | On a synthetic DB from `schema.sql` + `seed.sql`: migration leaves original tables byte-identical, triggers reject overlaps and production outside RUN, generator is deterministic per seed and covers every second without overlap, failures anchor FAULT episodes, OEE equals a recomputation from raw intervals, **every GET leaves the database file hash unchanged**, viewing the check-in creates no task, the write guard (415 / 403), plan conflicts, bad input → 400/404, and **no future leakage** (results for an as_of day are identical after deleting all later data) |
| `test_devdb.py` (12) | On the real 2015 data (read-only): the window-function drift reproduces `predictive.detect` exactly on 21 mornings, task kinds match, the README's 2015-03-31 example (maintenance for machines 17, 39, 51, 93; machine 17 high), Q1–Q10 run, schema version agrees with `schema_migration`, the migration files and the schema objects, integrity, every scenario validates |
| `test_team_alert_rules.py` (5) | Upgrade of a pre-T-15 v6 database: seed rules added by `rule_code`, `schema.sql` trigger installed, T-13 decision applied, alert history untouched, both alert systems independent after 007/008, full rollback restores the file contents, rollback refuses while alerts use the team rules |
| `test_alignment.py` (28) | Regression tests for the audit findings: approved plant names/state and the Bavaria rejection, an old-named DB renamed by the v5 migration with ids kept, technician directory, coordinates by plant_id, no obsolete name in active code, unattended restart checks and the double-booking trigger, simultaneous failures as one stop with original timestamps, specialty labels, series-at-assembly-plant trigger, viewing never writes, auto-closed tasks cannot be ticked, malicious inputs rejected, machines vs tasks |
| `tools/e2e/test_e2e.py` (15) | 20 routes × 2 modes render with no console error, failed request or **external request** (offline), viewing never POSTs, shared selection, Simulation mode, 2D factory, 3D canvas, plan creation + conflict, dark theme, explicit "Record tasks", **real WebGL click selects the right machine** (plants 2, 5, 1), approved names on every main page and no obsolete name, browsing + reload leaves the DB file hash unchanged |

## What was built (summary)

* **Shell**: collapsible sidebar, shared context bar (factory, machine, type, as-of day, period, shift, Historical/Simulation mode, scenario), breadcrumbs, light/dark themes, lazy-loaded modules with request cancellation. Rayan's map, floor and list views are kept and themed.
* **Nine modules**: management overview · sensor analytics · lifecycle timeline · machine explorer + machine page · risk & reliability · maintenance planning calendar · supply network · 3D factory (+2D fallback) · machine states, downtime and OEE. Plus predictive check-in, scenarios, database analytics, reports.
* **Backend**: `UI/backend/industrial/` (routes, analytics, risk, generator, operations/OEE, planning, network, dbinfo, migrate, oee_math), all SQL parameterised, all GETs on a read-only connection.
* **Defects fixed in the original**: viewing the check-in POSTed and wrote tasks (now GET + read-only preview + explicit *Record tasks* button); machine statistics used future data (now bounded by `as_of`); cross-site `text/plain` POSTs could write (now JSON + same-origin required).
