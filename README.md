# MachineX — Industrial Intelligence Platform

HSBI Databases final project (WS 2026/27). **MachineX** is an SQLite database, ten official SQL queries and a web application for the maintenance team of **RICE & SHINE**, a fictional manufacturer of agricultural machinery with five plants in Germany (Düsseldorf, Gütersloh, Bielefeld, Cologne, Frankfurt) and 100 production machines.

MachineX loads one year (2015) of hourly sensor readings, errors, failures and maintenance events, detects abnormal conditions, explains which machine a technician should visit first and manages the resulting maintenance work.

![MachineX home page: the factory map of Germany](docs/images/machinex-factory-map.png)

## Live demonstration

**[buddybikes-hsbi.swedencentral.cloudapp.azure.com/machinex](https://buddybikes-hsbi.swedencentral.cloudapp.azure.com/machinex/)**

Open it in any current browser on a computer, tablet or phone. Visitors have **read-only** access to every dashboard, chart, query form and report. Changing records needs an account given personally by the group; no production account is published in this repository.

## Main features

| Area | What it offers |
| --- | --- |
| Factory map (home page) | Map of Germany with the five plants, their machine counts and status; click a plant to open its floor |
| Machine monitoring | Machine explorer, machine pages, sensor operating ranges and thresholds |
| 2D and 3D factory | Floor plan and interactive 3D view of each plant; click a machine to select it everywhere |
| Sensor analytics | Readings, 24-hour averages and 7-day baselines for voltage, rotation, pressure and vibration |
| Predictive maintenance | Daily 06:00 check-in with inspection and maintenance recommendations (Rayan) |
| Immediate telemetry alerts | Database trigger that opens an alert when a single reading breaks a rule (Aron) |
| Technician Daily check-in | After sign-in, each technician sees only the work assigned to them |
| Work orders and planning | Work orders with Q7 technician coverage and database-checked status changes; maintenance calendar |
| Risk and operations | Machine risk ranking; simulated operations with machine states and OEE |
| Database analytics | ER diagram, integrity checks, query plans and the ten official query forms |
| Official course interface | Datasette (`serve.py`) with every query Q1–Q10 as a form and the work-order pages |

The top filter bar and the left menu hide automatically and reappear when the pointer reaches the screen edge; each has its own pin.

## Technology stack

| Technology | Used for |
| --- | --- |
| Python 3.12+ (standard library `http.server`, `sqlite3`) | Ingestion, migrations, the application backend |
| SQLite and SQL | The database: schema, constraints, triggers, queries Q1–Q10, migrations |
| Datasette | The official query interface (`serve.py`) |
| DuckDB | The monthly report (`export.py`, Person 6) |
| HTML, CSS, JavaScript (ES modules, no build step) | The application frontend |
| Apache ECharts · Three.js · Cytoscape.js · FullCalendar · Tabulator | Charts · 3D factory · ER diagram · planning calendar · machine explorer table |
| uv | Python installation, dependencies (`uv.lock`) and commands |
| unittest · Playwright | Team and backend tests · browser tests in Google Chrome |

The JavaScript libraries are bundled in `UI/frontend/vendor/` (licences in [`THIRD_PARTY.md`](THIRD_PARTY.md)); the application loads nothing from external sites. vis-timeline is still bundled but no page uses it since Machine lifecycle was removed.

## Quick start

You need **Git**, **[uv](https://docs.astral.sh/uv/)** (it installs Python 3.12+ if necessary), about 1 GB of disk space and an internet connection for the first data download (about 80 MB). Install uv in PowerShell with `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"` (macOS/Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`), then open a new terminal.

**1. Get the code, the data and the team database** (Windows PowerShell; the commands are the same on macOS and Linux):

```powershell
git clone https://github.com/Emannual20/Databases-Final-Project-Repository.git
cd Databases-Final-Project-Repository\MachineX-schema
uv sync
uv run python ingest.py
```

`ingest.py` downloads the five CSV files of the public dataset (checked against SHA-256 checksums), builds `machinex.db` and loads 876,100 readings in about a minute. Running it again adds 0 rows.

**2. Official course interface** (from `MachineX-schema`):

```powershell
uv run python serve.py --open
```

The browser opens http://127.0.0.1:8001/. Open **Q1**, enter `as_of` = `2015-03-31 06:00:00` and leave `plant` empty: Machining Centre 3 in Gütersloh comes first. Stop the server with **Ctrl+C**.

**3. Application database** (from the repository folder; it works on its own copy and never changes `machinex.db`):

```powershell
cd ..
uv run --project MachineX-schema python UI/backend/industrial/migrate.py --source MachineX-schema/machinex.db --db machinex-app.db --v5
uv run --project MachineX-schema python UI/backend/industrial/migrate.py --db machinex-app.db --v6
uv run --project MachineX-schema python UI/backend/industrial/migrate.py --db machinex-app.db --v7
uv run --project MachineX-schema python UI/backend/industrial/migrate.py --db machinex-app.db --v8
uv run --project MachineX-schema python tools/demo/coexistence_demo_db.py --source machinex-app.db --out machinex-demo.db --source-aware --record-tasks
```

Run the migrations in this order. The last command makes a separate demonstration copy, `machinex-demo.db`, in which both alert systems have processed the week before 31 March 2015. To start again, delete the `.db` files and repeat this step.

**4. Local administrator account** (needs an interactive terminal: PowerShell, Windows Terminal or cmd):

```powershell
uv run --project MachineX-schema python UI/backend/admin_cli.py --auth-db machinex-demo-auth.db set-password hsbi
```

Type the password `riceandshine` twice. This is a **disposable local demonstration account**: it exists only in your local `machinex-demo-auth.db` (ignored by Git) and does not exist on the live demonstration.

**5. Start the application:**

```powershell
uv run --project MachineX-schema python UI/backend/app.py --port 8014 --db machinex-demo.db
```

Open **http://127.0.0.1:8014/**, click **Sign in** (top right, visible when the top bar opens) and use `hsbi`. Choose **31 March 2015** as the report day. Stop the application with **Ctrl+C**; the same command starts it again with everything you recorded.

**Optional: a technician account.** Each technician account is bound to a technician of the database (1 Tom Brown … 7 Petra Lange):

```powershell
uv run --project MachineX-schema python UI/backend/admin_cli.py --auth-db machinex-demo-auth.db set-technician petra.lange --technician-id 7 --db machinex-demo.db
```

As `hsbi`, open **Work orders** and create one for machine 17 with the request time `2015-03-31 06:00:00` and the technician Petra Lange. Signed in as `petra.lange` with the report day 31 March 2015, the factory map shows it in her Daily check-in. Troubleshooting and a guided tour are in the [user guide](docs/USER-GUIDE.md).

## Access roles

| Role | Can do | Cannot do |
| --- | --- | --- |
| **Public reader** (no sign-in) | Open every dashboard, map, chart, machine page, report and query form | Change any record; see any Daily check-in |
| **Technician** | See only their own assigned work orders and planning entries in the Daily check-in; open each task; move their own work orders to planned, in progress, waiting for parts or done | See another technician's tasks (the server answers 403), close work orders, create records |
| **Administrator** | Everything: work orders with Q7 coverage, assignments, status changes, maintenance plans, recording check-in tasks, managing immediate alerts, the technician workload view | — |

Every permission is checked by the server (session, CSRF token, same origin) and again by the database (constraints and triggers). Passwords are stored only as scrypt hashes in a separate authentication file that is never committed.

## Database and alert systems

The team database (`MachineX-schema/schema.sql`, `seed.sql`) has 17 tables with primary, foreign and composite keys, `CHECK` constraints and two triggers: legal work-order transitions (T-14) and immediate alerts (T-15). Every query uses bound parameters. The application adds migrations 004–008 (`MachineX-schema/migrations/`) on its own copy: 38 tables, schema version 8. Each migration runs in a transaction with integrity and foreign-key checks.

MachineX has **two complementary, independent alert systems** that share the rules in `alert_rule` and the `alert` table:

| | Immediate telemetry alerts (Aron) | Predictive maintenance (Rayan) |
| --- | --- | --- |
| Where | Trigger `trg_telemetry_check_alert_rules` | Daily check-in (`UI/backend/predictive.py`) |
| When | The moment a reading is inserted | Each morning at 06:00 |
| Compares | One reading with an absolute limit or the 7-day baseline | The last 24-hour average with the previous 7 days |

Migration 007 decides per rule which system evaluates it; migration 008 allows one active alert per machine, rule **and source**, and a trigger keeps each alert's source permanent. Both systems can therefore hold an active alert for the same machine and rule (machine 17, `VIB_BASELINE_30`: alerts #81 and #120 in the demonstration database) without overwriting, closing or adopting each other's alerts. The vibration rule stays at the merged **+30 %**; the final value is a pending group decision. Details: [database and alert systems](docs/DATABASE-AND-ALERTS.md).

## Testing

From the repository folder, after quick-start step 3:

```powershell
cd MachineX-schema; uv run python -m unittest discover -s tests; cd ..
$env:MACHINEX_DEV_DB = "$PWD\machinex-app.db"
uv run --project MachineX-schema python -m unittest discover -s UI/backend/tests
uv run --no-project --with playwright python tools/e2e/test_e2e.py
```

On macOS or Linux set `export MACHINEX_DEV_DB="$PWD/machinex-app.db"`. The browser tests need Google Chrome. Results: team 154 tests, backend 291 (1 skipped on a fresh installation, explained in [testing](docs/TESTING.md)), browser 22.

## Team members

| Member | Links |
| --- | --- |
| Sebastian Soon | [GitHub](https://github.com/Emannual20) \| [Portfolio](https://github.com/Emannual20/databases-portfolio) |
| Isa Babayev | [GitHub](https://github.com/isa-babayev-ibabayev) \| [Portfolio](https://github.com/isa-babayev-ibabayev/databases-portfolio) |
| Jomarie Chris Manuel | [GitHub](https://github.com/jmanuel08) \| [Portfolio](https://github.com/jmanuel08/database-jomportfolio) |
| Sanjay Pachan Maheshwari | [GitHub](https://github.com/yajnas-crpto) \| [Portfolio](https://github.com/yajnas-crpto/databases_portfolio_sanjay) |
| Slassi Rayan | [GitHub](https://github.com/rayansls) \| [Portfolio](https://github.com/rayansls/Databases) |
| Myo Min Lin | [GitHub](https://github.com/mmlin801597) \| [Portfolio](https://github.com/mmlin801597/databases-portfolio) |
| Aron Grudaj | [GitHub](https://github.com/AronGrudaj) \| [Portfolio](https://github.com/AronGrudaj/Databases-Portfolio) |
| Jonathan Behring | [GitHub](https://github.com/Jonathan-T-B) \| [Portfolio](https://github.com/Jonathan-T-B/databasesclass) |
| Htet Naing | [GitHub](https://github.com/htetnaing28) \| [Portfolio](https://github.com/htetnaing28/database-htetportfolilo) |

Roles and the confirmed contribution log: [`team.md`](MachineX-schema/docs/team.md). Use of AI tools: [`ai-log.md`](MachineX-schema/docs/ai-log.md).

## Additional documentation

| Document | Contents |
| --- | --- |
| [User guide](docs/USER-GUIDE.md) | Guided tour, technician and administrator workflows, troubleshooting |
| [Database and alert systems](docs/DATABASE-AND-ALERTS.md) | Tables, keys, migrations 004–008, both alert systems, open threshold decision |
| [Testing](docs/TESTING.md) | Test suites, results, the skipped test, manual checks |
| [Technician access and interface changes](docs/GROUP-FEEDBACK-INTERFACE-AND-TECHNICIAN-ACCESS.md) | Access model, task ownership, map home page, auto-hiding bars, removed modules |
| [Team project (course layout)](MachineX-schema/README.md) | Schema, ingestion, queries, Datasette interface, team documents |
| [Application documentation](docs/industrial-intelligence/README.md) | Methodology, API, performance and security of the application |
| [Alert integration reports](docs/SOURCE-AWARE-ALERT-INTEGRATION-REPORT.md) | How the two alert systems were integrated and verified |

Data source: the public Microsoft Azure *Predictive Maintenance Modeling Guide* dataset (2015, teaching data). Simulated machine states, production counts and OEE are generated assumptions and are labelled *Sim* in the application. Built databases, downloaded data and authentication files are never committed (see `.gitignore`).
