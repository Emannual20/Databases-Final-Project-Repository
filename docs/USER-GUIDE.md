# MachineX user guide

How to use MachineX after the [quick start](../MachineX-schema/README.md#quick-start): a guided tour, the technician and administrator workflows, and troubleshooting.

## Kinds of information

MachineX labels where every number comes from. Please keep these kinds apart:

| Kind | Meaning | Examples |
| --- | --- | --- |
| Historical source data | Imported unchanged from the public dataset | Telemetry readings, error events, failures, maintenance events |
| Configured information | Facts written by the team for the RICE & SHINE story | Plants, machine names, technicians, alert rules |
| Derived calculations | Computed from the historical data, never stored as measurements | Change against the 7-day baseline, risk score, reliability figures |
| Simulated data | Generated scenarios, shown only in **Simulation** mode and marked *Sim* | Machine states, stop episodes, production counts, OEE |
| User-entered records | Created by a signed-in user | Work orders, maintenance plans, recorded check-in alerts |

The dataset is the public Microsoft Azure *Predictive Maintenance Modeling Guide* (100 machines, 2015), itself generated for teaching. `MachineX-schema/data/download.py` downloads it from a public mirror and checks every file against a SHA-256 checksum. If the download is blocked, download "Microsoft Azure Predictive Maintenance" from Kaggle, put `PdM_machines.csv`, `PdM_telemetry.csv`, `PdM_errors.csv`, `PdM_maint.csv` and `PdM_failures.csv` into `MachineX-schema/data/raw/` and run `uv run python ingest.py` again.

## Guided tour

Use the demonstration database (`machinex-demo.db`) or the live demonstration. Machine 17 (Machining Centre 3, Gütersloh) is the best example: it fails on the morning of 1 April 2015.

1. **Factory map** (home page, also the MachineX logo): the five plants with machine counts and status. Click Gütersloh to open its floor plan.
2. **Top filter bar**: move the pointer to the top edge (or use the handle) to show it. Choose *Factory* = Gütersloh, *Machine* = 17 and *as of* = `2015-03-31`. Every module shows what was known at 06:00 that morning. The pin keeps the bar open; the choice is saved in the browser.
3. **Menu**: move the pointer to the left edge, or use the **Menu** button. It has its own pin.
4. **Sensor analytics**: readings, 24-hour average and 7-day baseline of machine 17; vibration is clearly above its normal level.
5. **Machine page** (`#/machine/17`): sensor operating ranges, each rule's boundary, the current value and its status.
6. **Predictive maintenance**: the 06:00 check-in recommendations and **Recorded alerts**, where *immediate telemetry alerts* and *historical predictive alerts* are listed with their source. In the demonstration database machine 17 has one of each for `VIB_BASELINE_30` (#81 and #120).
7. **3D factory**: the same plant in 3D; click a machine to select it in every module. The **2D plan** check box shows the floor plan.
8. **Risk & reliability**: the machine ranking, a stacked bar per machine showing each factor's contribution (a heuristic score, not a probability), with CSV export.
9. **Work orders** and **Maintenance planning**: the shared work list and the calendar.
10. **Machine states & OEE** and **Operational scenarios** (Simulation mode): OEE = Availability × Performance × Quality from simulated states and production counts.
11. **Database analytics**: ER diagram, integrity checks, query plans and the **official query forms** (the same ten queries as the Datasette interface, with the same input checks). Try Q1 with `2015-02-30 06:00:00`: a clear message instead of a table.

## Administrator workflow

1. Click **Sign in** (top right) and enter the administrator account.
2. **Work orders → Create a work order**: choose the machine, a title, the request time and one of the **eligible technicians**. Only technicians who cover the machine's plant are offered (query Q7); the server checks it again.
3. Open the work order and choose one of the offered next statuses: `requested → planned → in_progress → waiting_parts → done → closed`. A move the database does not allow is refused and the database's own message is shown.
4. **Predictive maintenance**: *Record tasks* stores the morning's check-in findings; immediate alerts can be acknowledged, resolved or dismissed (with a reason). Check-in alerts keep their own lifecycle, so resolving one alert never touches its counterpart from the other system.
5. **Factory map → Technician workload**: each technician's assigned work for the chosen day.
6. **Logout**: the page returns to read-only mode and further changes are refused by the server.

## Technician workflow

An administrator creates the account (see the quick start) and assigns work orders or planning entries to that technician.

1. Sign in with the technician account. The label shows the technician's name and the factory map shows the **Daily check-in** beside it.
2. Choose the report day. The check-in lists only work assigned to this technician: open work orders requested and planned by 06:00 that morning, and planning entries for that day. A technician suggested by the predictive check-in is a recommendation, not an assignment, and is not listed. With nothing assigned it shows **No assigned tasks**.
3. Click a task card to open its work order; the buttons below each card open the machine, sensors, thresholds, alert and planning calendar.
4. On your own work order, move it to planned, in progress, waiting for parts or done. Closing stays with the administrator. Other technicians' records are read-only, and direct requests for them are refused (HTTP 403).
5. **Logout** removes the check-in from the page.

## Stopping and restarting

Stop a server with **Ctrl+C** in its terminal. From the repository folder, each server in its own terminal:

```powershell
cd MachineX-schema; uv run python serve.py --open                                            # http://127.0.0.1:8001/
uv run --project MachineX-schema python UI/backend/app.py --port 8014 --db machinex-demo.db    # http://127.0.0.1:8014/
```

`--db machinex-app.db` starts the application on the clean database instead (accounts then live in `machinex-app-auth.db`). `admin_cli.py --auth-db <file> list` lists accounts and `delete <name>` removes one.

## Troubleshooting

| Problem | Solution |
| --- | --- |
| `uv` is not recognised | Open a new terminal after installing uv, or run `$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"` |
| The data download fails (proxy, firewall) | Use the Kaggle files as described above |
| `machinex.db not found` | Run `uv run python ingest.py` in `MachineX-schema` first |
| `--v5` or the demonstration script says the target exists | Delete `machinex-app.db` or `machinex-demo.db` (and its `-auth.db` file) and repeat the step |
| `Address already in use` | Another server uses the port: stop it or choose another, e.g. `--port 8015` (Datasette: `serve.py --open --port 8002`) |
| `admin_cli.py` refuses or shows no prompt | Run it in PowerShell, Windows Terminal or cmd, not in an IDE output window; in Git Bash put `winpty` in front |
| The page shows old content | Reload with Ctrl+F5 |
| A technician sees "No assigned tasks" | Check the report day and that a work order or plan is assigned to that technician for that morning |
