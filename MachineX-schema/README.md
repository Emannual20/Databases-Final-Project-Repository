# MachineX: technical guide

This is the technical guide to MachineX: how to install, run and test it, and where everything is. For the project as a submission, see the [main README](../README.md).

MachineX loads one year of hourly sensor data for 100 machines into SQLite. It ranks the machines that differ most from their own normal behaviour, opens alerts and manages the resulting maintenance work.

- [Quick start](#quick-start)
- [Two interfaces](#two-interfaces)
- [What is where](#what-is-where)
- [Database and alerts](#database-and-alerts)
- [Access roles](#access-roles)
- [Testing](#testing)
- [Technology](#technology)
- [Documentation](#documentation)

## Quick start

You need **Git**, **[uv](https://docs.astral.sh/uv/)** (it installs Python 3.12+ if necessary), about 1 GB of disk space and an internet connection for the first data download (about 80 MB). Install uv in PowerShell with `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"` (macOS/Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`), then open a new terminal.

### 1. Get the code and build the database

These commands are for Windows PowerShell. They are the same on macOS and Linux.

```powershell
git clone https://github.com/Emannual20/Databases-Final-Project-Repository.git
cd Databases-Final-Project-Repository\MachineX-schema
uv sync
uv run python ingest.py
```

`ingest.py` downloads the five CSV files of the public dataset (checked against SHA-256 checksums), builds `machinex.db` and loads 876,100 readings in about a minute. Running it again adds 0 rows.

### 2. Open the course interface

Run this from `MachineX-schema`:

```powershell
uv run python serve.py --open
```

The browser opens http://127.0.0.1:8001/. Open **Q1**, enter `as_of` = `2015-03-31 06:00:00` and leave `plant` empty: Machining Centre 3 in Gütersloh comes first. Stop the server with **Ctrl+C**.

### 3. Create the application databases

The application works on its own copy and never changes `machinex.db`. Start in `MachineX-schema`:

```powershell
cd ..
uv run --project MachineX-schema python UI/backend/industrial/migrate.py --source MachineX-schema/machinex.db --db machinex-app.db --v5
uv run --project MachineX-schema python UI/backend/industrial/migrate.py --db machinex-app.db --v6
uv run --project MachineX-schema python UI/backend/industrial/migrate.py --db machinex-app.db --v7
uv run --project MachineX-schema python UI/backend/industrial/migrate.py --db machinex-app.db --v8
uv run --project MachineX-schema python tools/demo/coexistence_demo_db.py --source machinex-app.db --out machinex-demo.db --source-aware --record-tasks
```

Run the migrations in this order. The last command makes a separate demonstration copy, `machinex-demo.db`, in which both alert systems have processed the week before 31 March 2015. To start again, delete the `.db` files and repeat this step.

### 4. Create a local administrator

This step needs an interactive terminal: PowerShell, Windows Terminal or cmd.

```powershell
uv run --project MachineX-schema python UI/backend/admin_cli.py --auth-db machinex-demo-auth.db set-password hsbi
```

Type the password `riceandshine` twice. This is a **disposable local demonstration account**: it exists only in your local `machinex-demo-auth.db` (ignored by Git) and does not exist on the live demonstration.

### 5. Start the web application

```powershell
uv run --project MachineX-schema python UI/backend/app.py --port 8014 --db machinex-demo.db
```

Open **http://127.0.0.1:8014/**, click **Sign in** (top right, visible when the top bar opens) and use `hsbi`. Choose **31 March 2015** as the report day. Stop the application with **Ctrl+C**; the same command starts it again with everything you recorded.

### Optional: a technician account

Each technician account is bound to a technician of the database (1 Tom Brown … 7 Petra Lange):

```powershell
uv run --project MachineX-schema python UI/backend/admin_cli.py --auth-db machinex-demo-auth.db set-technician petra.lange --technician-id 7 --db machinex-demo.db
```

As `hsbi`, open **Work orders** and create one for machine 17 with the request time `2015-03-31 06:00:00` and the technician Petra Lange. Signed in as `petra.lange` with the report day 31 March 2015, the factory map shows it in the Daily check-in. Troubleshooting and a guided tour are in the [user guide](../docs/USER-GUIDE.md).

### Start again from the beginning

`uv run python ingest.py --rebuild` rebuilds the team database. To reset the web application, delete `machinex-app.db`, `machinex-demo.db` and their `-auth.db` files, then repeat steps 3 and 4.

## Two interfaces

MachineX has two interfaces. They are not duplicates, and both are needed.

| Interface | Folder | Purpose |
| --- | --- | --- |
| Datasette | `MachineX-schema/` (this folder) | Official course interface with queries Q1-Q10 and work orders |
| Web application | [`UI/`](../UI/README.md) | Maps, 3D factory, analytics, alerts and technician accounts |

The [`interface/`](interface) folder contains the input checks and work-order code for Datasette. Its [README](interface/README.md) covers how to run it, the libraries and the contributors. The web application also uses the input checks.

In Datasette, work orders are under **Menu → Work orders**. The browser opened with `--open` can create and change them. Other browsers can only read.

## What is where

| Path | What it is | Owner |
| --- | --- | --- |
| [`schema.sql`](schema.sql) | Tables, constraints and the RICE & SHINE company facts (schema v3) | Sanjay, Sebastian, Aron |
| [`seed.sql`](seed.sql) | Fictional maintenance staff and the plants they cover | Sanjay, Sebastian, Aron |
| [`data/download.py`](data/download.py) | Downloads the five source CSVs and checks their checksums | Myo Min Lin, Sanjay |
| [`ingest.py`](ingest.py) | Validates and loads the CSVs; bad rows go to `quarantine` | Myo Min Lin, Sanjay, Htet |
| [`queries.sql`](queries.sql) | The named queries Q1–Q10 | Jonathan |
| [`indexes.sql`](indexes.sql) | Query indexes for Q1, created by `ingest.py` after the load (not part of `schema.sql`) | Jonathan |
| [`serve.py`](serve.py) | Datasette with every query as a form | Isa, Rayan |
| [`work_orders.sql`](work_orders.sql), [`plugins/`](plugins), [`interface/`](interface), [`templates/`](templates) | Work-order pages and clear messages for bad input ([guide](docs/interface/INTERFACE-GUIDE.md)) | Isa, Rayan |
| [`tests/`](tests) | Schema and pipeline tests, plus clean and dirty fixtures | Sanjay, Sebastian, Htet, Myo Min Lin, Jomarie |
| [`docs/`](docs) | Story, case brief, charter, schema, data contract, plan, team, AI log, benchmarks | everyone |
| `data/raw/`, `*.db` | Downloaded data and built databases. **Not in Git**; the scripts rebuild them | |

The [team page](docs/team.md) lists everyone's role.

To see how faulty data is handled, load the test files into a separate database:

```
uv run python ingest.py --raw tests/fixtures/dirty --db demo.db --rebuild
```

## Database and alerts

The team database has 17 tables and two triggers. One trigger opens alerts and the other refuses illegal work-order status changes. The web application uses its own copy with migrations 004 to 008, which has 38 tables.

Two alert systems work side by side:

| | Immediate alerts | Daily check-in |
| --- | --- | --- |
| Runs | When a reading is inserted | At 06:00 each morning |
| Compares | One reading with a limit | The last 24 hours with the previous 7 days |
| Finds | Sudden abnormal values | Gradual wear |

See [database and alert systems](../docs/DATABASE-AND-ALERTS.md) for the details.

## Access roles

| Role | Can do | Cannot do |
| --- | --- | --- |
| **Public reader** (no sign-in) | Open every dashboard, map, chart, machine page, report and query form | Change any record; see any Daily check-in |
| **Technician** | See only their own assigned work orders and planning entries in the Daily check-in; open each task; move their own work orders to planned, in progress, waiting for parts or done | See another technician's tasks (the server answers 403), close work orders, create records |
| **Administrator** | Everything: work orders with Q7 coverage, assignments, status changes, maintenance plans, recording check-in tasks, managing immediate alerts, the technician workload view | — |

Every permission is checked by the server (session, CSRF token, same origin) and again by the database (constraints and triggers). Passwords are stored only as scrypt hashes in a separate authentication file that is never committed.

## Testing

From the repository folder, after step 3 of the quick start:

```powershell
cd MachineX-schema; uv run python -m unittest discover -s tests; cd ..
$env:MACHINEX_DEV_DB = "$PWD\machinex-app.db"
uv run --project MachineX-schema python -m unittest discover -s UI/backend/tests
uv run --no-project --with playwright python tools/e2e/test_e2e.py
```

On macOS or Linux set `export MACHINEX_DEV_DB="$PWD/machinex-app.db"`. The browser tests need Google Chrome. Results: team 154 tests, backend 291 (1 skipped on a fresh installation, explained in [testing](../docs/TESTING.md)), browser 22.

## Technology

**Front end**

| Technology | Used for |
| --- | --- |
| HTML, CSS and JavaScript | The web application. No framework or build step is used |
| Apache ECharts | Charts |
| Three.js | 3D factory |
| Cytoscape.js | ER diagram |
| FullCalendar | Planning calendar |
| Tabulator | Machine table |
| Datasette templates (Jinja2) | Pages of the course interface |

**Back end and data**

| Technology | Used for |
| --- | --- |
| Python 3.12 or newer | Loader, migrations and web server. The web application uses only the standard library |
| SQLite and SQL | Database, rules and queries |
| Datasette | Course interface |
| DuckDB and Parquet | Monthly report |

**Tools**

| Technology | Used for |
| --- | --- |
| uv | Installing Python and the libraries |
| unittest and Playwright | Automated tests |

The JavaScript libraries are stored in `UI/frontend/vendor/`, so the application loads nothing from other sites. Versions and licences are in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## Documentation

| Topic | Documents |
| --- | --- |
| Case and plan | [Story](docs/story.md), [case brief](docs/case-brief.md), [charter](docs/charter.md), [requirements](docs/requirements.md), [backlog](docs/backlog.md) |
| Database | [Schema](docs/schema.md), [ER diagram](docs/er-diagram.md), [data contract](docs/data-contract.md) |
| Measurements | [Evaluation](docs/benchmarks/evaluation.md), [ingestion baseline](docs/benchmarks/ingest-baseline.md) |
| Everything | [Documentation index](docs/README.md) |
| Course interface | [Index of all topics](docs/interface/README.md), [guide](docs/interface/INTERFACE-GUIDE.md), [work orders](docs/interface/WORK-ORDER-WORKFLOW.md), [error handling](docs/interface/ERROR-HANDLING.md), [test report](docs/interface/TEST-REPORT.md) |
| Web application | [Overview](../UI/README.md), [user guide](../docs/USER-GUIDE.md), [technical documents](../docs/web-app/README.md) |
| Team | [Roles](docs/team.md), [meeting notes](docs/SCRUM/README.md), [AI log](docs/ai-log.md) |

## Rules for this repository

- No `.db`, `.parquet`, CSV downloads, credentials or personal data in Git (see `.gitignore`).
- Every connection runs `PRAGMA foreign_keys = ON`.
- Every query that takes input uses bound parameters (`?` or `:name`), never string formatting.
- Commit messages name their backlog item, for example `T-14: work-order transition trigger`.
