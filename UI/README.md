# MachineX interface

The MachineX web interface: a daily check-in list of the machines technicians should visit, which comes from a predictive maintenance algorithm, plus a map of the sites, a factory-floor view and a list view. It is the **frontend → Python backend → `machinex.db`** link. The look is still plain and will be improved later.

> **Industrial intelligence extension (local branch `feature/industrial-intelligence`):** nine further modules (management overview, sensor analytics, lifecycle, machine explorer, risk & reliability, planning calendar, supply network, 3D factory, states & OEE) on a v4 development copy of the database. The screens below are kept unchanged. See [`docs/industrial-intelligence/README.md`](../docs/industrial-intelligence/README.md) for how to run, test and read it.

```
UI/
├── instructions.md        step-by-step guide for running it (for anyone)
├── backend/
│   ├── app.py             JSON API + static file server (standard library only)
│   ├── predictive.py      the predictive maintenance algorithm and daily report
│   └── tests/
│       └── test_predictive.py
└── frontend/
    ├── index.html         page shell: top bar (menu, status, View button) + view area
    ├── style.css          all styling
    └── js/
        ├── main.js        entry point: backend check + router
        ├── api.js         getJSON() / postJSON(): the only place that calls the backend
        ├── state.js       the selected report day (remembered in the browser)
        ├── tasks.js       daily-report loading, task cards, "inspected" checkboxes
        ├── ui.js          shared helpers: escaping, tables, machine-type colours
        ├── detail.js      full machine information (used by floor and View)
        └── views/
            ├── map.js     start screen: daily check-in (left) + map of the sites (right)
            ├── floor.js   factory floor: one coloured square per machine
            └── list.js    "View": Sites | Machines | Details lists
```

### Screens

| URL | Screen |
| --- | --- |
| `#/` | **Start**: the daily check-in (tasks with checkboxes, grouped by site, with a day picker) next to the **map**. Each site shows a badge with its open tasks. |
| `#/site/<plant_id>` | **Factory floor**: machines as squares, coloured by type and grouped into zones. A red `!` (maintenance) or amber `?` (inspection) marks machines with an open task. Click a square to see its tasks and details in a side panel. |
| `#/site/<plant_id>/machine/<machine_id>` | The same floor with that machine's panel open (the task links use this). |
| `#/view` | **View** (top-right button): the list view, sites → machines → details. |

The map's site coordinates and label positions live in `js/views/map.js` (`SITES`); machine-type colours in `js/ui.js` (`MACHINE_TYPES`).

## Run it

1. Build the database once, if you haven't already (see [MachineX-schema/README.md](../MachineX-schema/README.md)):
   ```
   cd MachineX-schema
   uv run python ingest.py
   ```
2. From the repository root, start the backend (Python 3.10+, nothing to install):
   ```
   python UI/backend/app.py
   ```
3. Open <http://127.0.0.1:8000>. The check-in opens on the demo morning, **31 March 2015**.

Options: `--port 8080`, `--db path/to/machinex.db` (or set `MACHINEX_DB`), `--reset-alerts` (delete every task and tick, then start).

Tests (they build a small database from `schema.sql` and `seed.sql`, so no download is needed):
```
python -m unittest discover -s UI/backend/tests -v
```

## The predictive maintenance algorithm

`backend/predictive.py` runs when a day's check-in is opened. It looks at the 06:00 reading of that day, because the data is from 2015 and "today" is the day picked in the UI.

**For every machine:**
1. **Drift.** It compares the average of each sensor over the last 24 h with the machine's own baseline, the 7 days before that. The thresholds are rows in `alert_rule` (`rule_type = 'baseline_deviation'`), not code:

   | Rule | Fires when | Points to |
   | --- | --- | --- |
   | `VOLT_DRIFT` | voltage ≥ +8 % | comp1 |
   | `ROTATE_DROP` | rotation ≤ −10 % | comp2 |
   | `PRESSURE_DRIFT` | pressure ≥ +15 % | comp3 |
   | `VIBRATION_DRIFT` | vibration ≥ +15 % | comp4 |

2. **Errors.** Each component has its own error code(s): comp1 → error1, comp2 → error2 and error3, comp3 → error4, comp4 → error5 (Q4 in `queries.sql` shows this).
3. **Recent work.** A machine maintained in the last 7 days is skipped, because the repair itself shifts its baseline.

**Task kind:**
- **Maintenance:** a drift **and** the matching error code in the last 24 h.
- **Inspection:** a drift on its own.

**Task life cycle.** Everything is stored in the `alert` table:
- **pending:** status `open`.
- **inspected:** a technician ticked it. Status `resolved`, `acknowledged_ts` = `closed_ts` = that morning. Unticking reopens it.
- **fixed:** the component was replaced after the alert was raised. Closed automatically.
- **back to normal:** on a later morning the drift has gone. Status `dismissed`.

A task that stays open is carried over to the next days ("open since …").

The suggested technician covers the machine's plant (`technician_assignment`). A technician whose specialty matches the sensor (Electrical, Mechanical, Hydraulics, Vibration analysis) is preferred, then one whose home plant it is.

### Why these thresholds (backtest on the 2015 data)

Every machine on every morning from 9 Jan to 31 Dec 2015 (35,700 machine-days). The question was: did that component really fail within the next 24 h?

| Sensor | Catches (recall) | Any drift: % that failed | Drift + matching error (maintenance): % that failed |
| --- | --- | --- | --- |
| volt +8 % | 96 % | 31 % | 96 % |
| rotate −10 % | 100 % | 34 % | 93 % |
| pressure +15 % | 100 % | 22 % | 95 % |
| vibration +15 % | 99 % | 27 % | 99 % |

On the demo morning (31 March 2015) it raises 6 maintenance and 8 inspection tasks. **All 6 maintenance machines fail on the predicted component the next morning**, including Machining Centre 3 in Gütersloh (comp2 and comp4).

Inspections are the drifts without the error, so their hit rate is below the "any drift" column. They are early warnings, not certainties.

Caveats:
- The source data anonymises the components (comp1–comp4). The "prepare" lists (tools, spare part) are generic suggestions.
- The backlog's T-13 (alert rules, Person 5) may replace the seeded rules. The algorithm reads whatever `baseline_deviation` rules are active in `alert_rule` and only seeds the four above when there are none.

## API

All JSON. GET endpoints can be opened directly in the browser.

| Endpoint | Returns |
| --- | --- |
| `GET /api/health` | Database path and row counts. Use it to check the connection. |
| `GET /api/plants` | The five plants with their machine counts |
| `GET /api/plants/<plant_id>/machines` | The plant and its machines (name, type, model, age) |
| `GET /api/machines/<machine_id>` | Machine details, telemetry min/avg/max/latest per metric, errors by code, failures and maintenance by component, alert and work order counts, the 25 latest events |
| `GET /api/daily-report?date=YYYY-MM-DD` | That morning's tasks without running the algorithm |
| `POST /api/daily-report/generate` `{"date": "YYYY-MM-DD"}` | Runs the algorithm for that morning (safe to repeat) and returns the report |
| `POST /api/tasks/<alert_id>/inspected` `{"inspected": true, "date": "YYYY-MM-DD"}` | Ticks (`true`) or unticks (`false`) a task |

## Rules the backend follows

- GET requests use a **read-only** connection. Only the two POST routes write, and they only touch `alert` (and seed `alert_rule` once).
- Every connection runs `PRAGMA foreign_keys = ON`.
- Values from the URL or body are always bound parameters (`?` / `:name`), never pasted into SQL.
- Timestamps are data time (`YYYY-MM-DD 06:00:00` of the report day), never "now".

## Adding a feature

1. Write a function `api_something(conn, req)` in `backend/app.py` that returns a dict or list. `req.args` holds the numbers from the URL, `req.query` the `?key=value` pairs, `req.body` the JSON body.
2. Add it to `ROUTES` with its method and whether it writes.
3. Call it from a view in `frontend/js/views/` with `getJSON(...)` or `postJSON(...)` and render the result.
4. For a new screen, add a file in `js/views/` and a route for it in `js/main.js`.

If the frontend later moves to a framework with its own dev server (React, Vue, …), set `API` in `js/api.js` to `http://127.0.0.1:8000`. The backend already sends CORS headers for GET; POST from another origin would also need an `OPTIONS` handler.
