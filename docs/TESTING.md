# Testing MachineX

This page explains how to run the test suites from the [README](../README.md#testing), what each one checks and what results to expect. It also lists the manual checks we ran before integrating the final interface into `main`.

All commands assume the installation from the [quick start](../README.md#quick-start): `MachineX-schema/machinex.db` (the team database) and `machinex-app.db` (the migrated database, schema v8) exist in the repository root.

## The three automated suites

| Suite | Command (from the repository root) | Tests | What it checks |
|---|---|---|---|
| Team database | `cd MachineX-schema; uv run python -m unittest discover -s tests; cd ..` | 154 | Schema, seed rules, ingestion and quarantine, triggers, CHECK constraints, Q1–Q10 and the work-order queries, the official Datasette forms and their validation |
| Backend | `uv run --project MachineX-schema python -m unittest discover -s UI/backend/tests` | 291, 1 skipped | API endpoints, migrations 004–008, sign-in, sessions, CSRF, roles, technician isolation, work-order workflow, both alert systems and their independence |
| Browser | `uv run --no-project --with playwright python tools/e2e/test_e2e.py` | 22 | Every route in Chrome: map home, public / technician / administrator views, auto-hiding bars, task cards, no console errors |

The backend and browser suites read the migrated database through `MACHINEX_DEV_DB`:

```powershell
$env:MACHINEX_DEV_DB = "$PWD\machinex-app.db"     # Windows PowerShell
```

```bash
export MACHINEX_DEV_DB="$PWD/machinex-app.db"     # macOS / Linux
```

Neither suite writes to that file. The tests that change data (work orders, alerts, accounts) copy it to a temporary folder first. The browser suite starts its own server on a free port with a throwaway account, so it does not interfere with a server you already have running.

The browser suite needs Google Chrome. Playwright drives it through the `chrome` channel and downloads nothing else. It takes about five minutes.

### The skipped backend test

`test_devdb.DevDatabaseTest.test_source_history_identical_to_pre_alignment_backup` is skipped on a fresh installation, and that is expected.

Migration 005 renamed some demonstration stories on databases that were already at schema v4. When it did, it kept a backup, `machinex-dev-pre-alignment.db`. The test compares the data against that backup to prove that 005 changed nothing else. A fresh installation was never at v4, so the backup does not exist and there is nothing to compare. The test was not removed: it is still the evidence for the upgraded databases.

## Official queries Q1–Q10 in Datasette

Start the official interface with `cd MachineX-schema; uv run python serve.py --open` and open each canned query. These results come from a fresh installation with the default parameters (as of 31 March 2015, 06:00):

| Query | Rows | Notes |
|---|---|---|
| Q1 morning risk list | 10 | first row: Machining Centre 3 |
| Q2 machine history | 172 | machine 17 |
| Q3 components overdue | 20 | |
| Q4 errors before a failure | 20 | |
| Q5 open work orders older than 48 h | 0 | shows the explanatory empty-result message |
| Q6 technician workload | 7 | one row per technician |
| Q7 technicians for a machine | 3 | machine 17 in Gütersloh: Tom Brown, Murat Yilmaz, Petra Lange |
| Q8 supply impact | 3 | plant Gütersloh |
| Q9 plant overview | 12 | |
| Q10 quarantine report | 0 | ingestion quarantined no rows |

### Input validation (HTML, JSON and CSV)

Invalid parameters are refused with a readable message in every format. The HTML form shows the message, and the `.json` and `.csv` endpoints return HTTP 400 with the same text.

| Input | Message |
|---|---|
| `2015-02-30 06:00:00` | not a real calendar date or time (February has no 30th) |
| a date without a time | the expected `YYYY-MM-DD HH:MM:SS` format |
| machine `999999` | no machine exists with that ID (ids 1 to 100) |
| plant `Berlin` | the factory could not be found, with the list of existing plants |

These cases are also covered automatically by the team suite.

## Manual checks before integration

We ran these on a fresh clone, following the README exactly, with a local throwaway administrator (`hsbi`) and two local technician accounts. The data was a local demonstration database. Nothing was run against the live demonstration.

**Public visitor**

- [x] The map of Germany is the home page; five plants with status badges.
- [x] No Daily check-in and no sign-in-only controls.
- [x] Pages are readable; any attempt to change data is refused (401).

**Administrator**

- [x] Signs in and creates a work order for machine 17 (request time `2015-03-31 06:00:00`). Only the three technicians who cover Gütersloh are offered, as in Q7.
- [x] The illegal move *requested → closed* is refused with the database trigger's own message, and nothing is saved.
- [x] The legal move *requested → planned* succeeds.
- [x] Resolving the immediate telemetry alert #81 leaves the historical predictive alert #120 for the same rule open. Each system manages its own alert.
- [x] Technician workload lists all technicians; after logout the check-in disappears.

**Technician A (Petra Lange, has a task)**

- [x] The Daily check-in shows only her own work order.
- [x] The task card opens the work order.
- [x] She can move it forward, but closing it remains an administrator's sign-off.

**Technician B (Anna Schulte, no task)**

- [x] Sees "No assigned tasks".

**Technician C (isolation)**

- [x] A technician asking for another technician's check-in or the workload gets 403.

**Logout**

- [x] After logout the check-in is gone and the session no longer authorises anything (401).
