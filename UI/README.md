# MachineX web application

This folder contains the full MachineX web application: the factory map, 3D factory, sensor analytics, alerts, work orders and sign-in. Sebastian built the original interface, Rayan the predictive maintenance calculation, and Isa extended the application.

The official course interface is separate. It runs on Datasette from [`MachineX-schema/`](../MachineX-schema/README.md), and its input checks and work-order pages are in `MachineX-schema/interface/`. The web application uses some of those files, so both folders are needed.

## Run it

Follow the [quick start](../MachineX-schema/README.md#quick-start). The application needs its own migrated database, `machinex-app.db` or the demonstration copy `machinex-demo.db`. New to the command line? Read the [beginner instructions](instructions.md).

| Option | Meaning |
| --- | --- |
| `--port 8014` | Port to use. The default is 8000 |
| `--db <file>` | Database to open. You can also set `MACHINEX_DB` |
| `--auth-db <file>` | Database with the user accounts |
| `--reset-alerts` | **Deletes the recorded alerts** before starting |

## What is where

| Path | Contents |
| --- | --- |
| `backend/app.py` | Web server, main API routes and access checks |
| `backend/predictive.py` | Daily check-in and its calculation |
| `backend/auth.py`, `backend/admin_cli.py` | Sign-in, and the command-line tool for accounts |
| `backend/industrial/` | Analytics, alerts, work orders, planning, simulation and migrations |
| `backend/tests/` | Backend tests |
| `frontend/index.html` | Page shell |
| `frontend/style.css`, `frontend/app.css` | Styles |
| `frontend/js/main.js` | Page routes and navigation |
| `frontend/js/views/` | One file for each page |
| `frontend/vendor/` | JavaScript libraries, stored locally ([licences](../THIRD_PARTY_NOTICES.md)) |

## Daily check-in

Each morning at 06:00, `predictive.py` compares every machine with its own recent behaviour. The dataset covers 2015, so "today" is the report day chosen in the application.

1. **Change:** the average of the last 24 hours is compared with the 7 days before.
2. **Error codes:** a matching error in the last 24 hours makes the finding more serious.
3. **Recent work:** a machine maintained in the last 7 days is skipped, because the repair changes its normal values.

| Rule in use | Limit | Component | Matching errors |
| --- | --- | --- | --- |
| `VOLT_DRIFT` | voltage at least 8 % above normal | comp1 | error1 |
| `ROTATE_DROP` | rotation at least 10 % below normal | comp2 | error2, error3 |
| `PRESSURE_DRIFT` | pressure at least 15 % above normal | comp3 | error4 |
| `VIB_BASELINE_30` | vibration more than 30 % above normal | comp4 | error5 |

A change on its own leads to an **inspection**. A change with a matching error leads to **maintenance**. The limits are stored in the `alert_rule` table.

Opening the check-in changes nothing. An administrator saves the tasks with **Record tasks**. A saved task closes when a technician completes the inspection, the component is replaced, or the readings return to normal.

The database trigger is a second, independent alert system. See [database and alert systems](../docs/DATABASE-AND-ALERTS.md).

### Backtest on the 2015 data

Rayan tested the original limits on every machine and morning from 9 January to 31 December 2015 (35,700 cases). The question was whether the component failed within the next 24 hours.

| Original limit | Failures found | Failed after any change | Failed after a change with a matching error |
| --- | --- | --- | --- |
| Voltage +8 % | 96 % | 31 % | 96 % |
| Rotation -10 % | 100 % | 34 % | 93 % |
| Pressure +15 % | 100 % | 22 % | 95 % |
| Vibration +15 % | 99 % | 27 % | 99 % |

The team later changed the vibration limit to +30 %, so the last row does not describe the current rule. The dataset is simulated, so these results do not show accuracy on real machines.

## Rules for the backend

- `GET` requests use a read-only database connection.
- Changes need a signed-in account with the right role, checked by the server.
- Values from users are passed to SQL as bound parameters.
- Times refer to the 2015 data, not to the current date.

The [API reference](../docs/web-app/api.md) lists the endpoints. The [testing guide](../docs/TESTING.md) explains the tests.

## Add a feature

1. Write a function in the matching module in `backend/industrial/`.
2. Add its route to `backend/industrial/routes.py`, and state whether it writes to the database.
3. Add a page in `frontend/js/views/` and its route in `frontend/js/main.js`.
4. Add tests in `backend/tests/`.
