# Interface guide (Person 7: serve.py, Datasette, work orders, messages)

Owner: Person 7 (Interface owner, Pod C lead). Backlog items T-09, T-18, T-27. Course must-have 7: *an interface that a human can use, with graceful handling of missing or invalid input.*

User story: *As Tom Brown, I want to open the morning list, a machine's history and a work-order form in the browser, so that I can use MachineX without knowing SQL.* (The older backlog card said "Stefan"; the story was revised on 2 Dec 2026 to Tom Brown, see the Revisions list in [backlog.md](../backlog.md).)

Related pages: [work-order workflow](WORK-ORDER-WORKFLOW.md) · [error handling](ERROR-HANDLING.md) · [test report and evidence](TEST-REPORT.md) · [acceptance matrix](ACCEPTANCE-MATRIX.md)

## 1. Run it

From `MachineX-schema/`, on a fresh clone:

```
uv sync                          # Datasette 0.65.6, pinned in uv.lock
uv run python ingest.py          # downloads the data once, builds machinex.db
uv run python serve.py --open    # opens the browser, already signed in
```

Then open **Q1**, enter `as_of` = `2015-03-31 06:00:00`, leave `plant` empty, press **Run query**. Machining Centre 3 in Gütersloh comes first. Work orders are under **Menu → Work orders** (`/-/work-orders`).

| Option | Effect |
| --- | --- |
| `--open` | Opens the browser on the one-time sign-in link, so this browser may create and change work orders |
| *(no `--open`)* | Datasette prints the sign-in link in the terminal; open it to be able to write |
| `--read-only` | No sign-in link at all: every page can be read, nobody can write |
| `--db demo/machinex.db` | Serve another copy, for example a demo copy for a rehearsal (the file must be called `machinex.db`) |
| anything else | Passed on to Datasette, for example `--port 8002` |

For a rehearsal, use a copy so the built database stays clean: Q1 hides machines that have an open work order, so a demo work order on machine 17 removes it from Q1 until it is done or closed.

```
mkdir demo && cp machinex.db demo/machinex.db
uv run python serve.py --db demo/machinex.db --open
```

## 2. What is where

| File | What it does |
| --- | --- |
| [`serve.py`](../../serve.py) | Reads `queries.sql` and `work_orders.sql`, writes Datasette metadata, starts Datasette with the plugin and templates |
| [`queries.sql`](../../queries.sql) | Person 4's Q1 to Q10. **Not changed** by Person 7 |
| [`work_orders.sql`](../../work_orders.sql) | Every SQL statement of the work-order pages (WO1 to WO3 also appear as forms) |
| [`plugins/machinex_interface.py`](../../plugins/machinex_interface.py) | Datasette plugin: input checks for every query form, the work-order pages, who may write |
| [`interface/validation.py`](../../interface/validation.py) | Checks dates, plants and machine ids against the database; the messages |
| [`interface/work_orders.py`](../../interface/work_orders.py) | Creates work orders and changes their status, one transaction each, bound parameters only |
| [`templates/`](../../templates) | `query.html` (every query form), `mx_work_orders.html`, `mx_work_order_new.html`, `mx_work_order.html` |
| [`tests/test_interface.py`](../../tests/test_interface.py) | 42 tests for all of the above |

## 3. How `queries.sql` becomes browser forms

1. **Start.** `uv run python serve.py --open` runs `main()` (`serve.py`, line 126). `parse_args()` (line 109) takes out serve.py's own options (`--db`, `--read-only`).
2. **Database.** `DB_FILE = ROOT / "machinex.db"` (line 32), or the `--db` path. If it does not exist, serve.py stops with "Build it first: uv run python ingest.py".
3. **Loading queries.sql.** `load_queries()` (line 45) reads the file line by line.
4. **Identifying a query.** A query starts at a line `-- name: q1_morning_risk_list` (`NAME_RE`) and runs to the next `-- name:` line.
5. **Name and description.** `-- title:` gives the title shown as the page heading; the other comment lines before the SQL become the description under it. The query name is the URL: `/machinex/q1_morning_risk_list`.
6. **Parameters.** `-- params: as_of, plant` lists the named parameters. The SQL uses them as `:as_of` and `:plant`; `tests/test_pipeline.py` checks that the list and the SQL agree.
7. **Handing them to Datasette.** `build_metadata()` (line 83) turns every query into a *canned query* entry `{"title", "sql", "params", "description"}` under `databases.machinex.queries`. `main()` writes this to a temporary JSON file and starts `python -m datasette machinex.db -m <that file> --plugins-dir plugins --template-dir templates --root` (`datasette_command()`, line 101).
8. **The form.** For a canned query, Datasette renders one text field per parameter. MachineX's `templates/query.html` (which extends Datasette's own `query.html`) adds a help line per field, a list of plant names, and the messages.
9. **From the form to SQLite.** Pressing *Run query* sends `GET /machinex/q1_morning_risk_list?as_of=...&plant=`. Datasette runs the stored SQL with `conn.execute(sql, {"as_of": ..., "plant": ...})`: the values are **bound parameters**. They are never pasted into the SQL text, so `'; DROP TABLE` is just a string compared with plant names.
10. **From rows to a table.** Datasette renders the rows as an HTML table (and offers JSON and CSV).
11. **Empty results.** If the input is valid but there are no rows, the page says what that means for this query (for example *No open work order was older than 48 hours at the selected date*), from `EMPTY_MESSAGES` in `interface/validation.py`.
12. **Invalid input and database errors.** Before the page is drawn, the plugin hook `extra_template_vars` (`plugins/machinex_interface.py`, line 64) checks every parameter (`validate_query_params`, `interface/validation.py` line 149). With an error the page shows the message and **no table**, so an empty or wrong table never looks like an answer. If SQLite itself fails, the template shows *The query could not run:* and SQLite's message.
13. **Read-only operations.** All ten queries and WO1 to WO3. Datasette opens the file read-only for these (`mode=ro`), so even the *Custom SQL* box on the database page cannot change data.
14. **Writing operations.** Only the work-order pages: create (`wo_create`) and the status changes (`wo_set_*` in `work_orders.sql`), run by `interface/work_orders.py` on Datasette's single write connection.
15. **Permissions.** `can_write()` (`plugins/machinex_interface.py`, line 37) allows writing only to Datasette's signed-in `root` actor, which only the browser that opened the one-time link has (a signed cookie). Every POST is refused with 403 otherwise, before anything runs. Datasette's built-in CSRF protection checks every POST as well. The database file cannot be downloaded (Datasette only allows downloads of immutable files).
16. **Without knowing SQL.** The user picks a query by its question ("Which machines need a technician first?"), types a date or picks a machine from a list, and reads the answer as a table or a sentence. The SQL is available under *Show the SQL behind this form* for those who want it.

## 4. Request lifecycle

```
Browser                          Datasette (serve.py)                       SQLite machinex.db
   |  GET /machinex/q1_...?as_of=31.03.2015&plant=                                 |
   |---------------------------->|                                                 |
   |                             | canned query from queries.sql (metadata)        |
   |                             | runs SQL with bound :as_of, :plant  ----------->| (read-only connection)
   |                             | plugin extra_template_vars:                     |
   |                             |   validate_query_params(as_of, plant) --------->| MIN/MAX(ts), plant names
   |                             |   -> "Invalid date format ..."                  |
   |                             | templates/query.html: message, no table         |
   |<----------------------------|                                                 |

   |  POST /-/work-orders/1/status  (csrftoken, status=closed, event_ts)           |
   |---------------------------->| asgi-csrf: token matches cookie?  no -> 403     |
   |                             | can_write(): signed-in root?      no -> 403     |
   |                             | work_orders.change_status():                    |
   |                             |   BEGIN IMMEDIATE                                |
   |                             |   UPDATE work_order SET status=:status ... ----->| trigger trg_work_order_status_transitions
   |                             |   <- "illegal status change: requested -> closed"  RAISE(ABORT)
   |                             |   ROLLBACK                                       |
   |                             | mx_work_order.html: database rejection + help   |
   |<----------------------------| 400                                             |
```

## 5. What is new compared with the earlier serve.py

The earlier `serve.py` (T-09) already turned every query into a form. It is kept; Person 7 added:

- the plugin and templates (messages, work-order pages);
- the work-order SQL in its own file, so `queries.sql` (Person 4) is untouched;
- descriptions from the comment lines of each query;
- `--root` by default (only the signed-in browser can write), `--read-only` and `--db`.

## 6. Relation to the extended MachineX application

The extended MachineX application (`UI/`, started with `python UI/backend/app.py`, see `docs/industrial-intelligence/README.md`) carries the same Person 7 functions without copying them:

| Function | Datasette interface | Extended application |
|---|---|---|
| Query forms | canned queries from `queries.sql` (`load_queries`) | Database analytics › Official query forms: `UI/backend/industrial/official_queries.py` imports `serve.py`'s `load_queries` and `interface/validation.py` |
| Work orders | `/-/work-orders` (plugin, `work_orders.sql`) | Maintenance analytics › Work orders: `UI/backend/industrial/work_orders.py` loads the same `work_orders.sql` |
| Status rules | Person 5's trigger | the same trigger (migration `006` installs it on the application's database copy if missing) |
| Input checks | `interface/validation.py` | the same module |

The application runs on its own migrated copy of `machinex.db`; Q1 with `as_of = 2015-03-31 06:00:00` and an empty plant returns the same rows in both (verified from a fresh clone, `docs/interface/MACHINEX-P7-INTEGRATION-REPORT.md` section 10). The group's acceptance command stays `uv run python serve.py --open`.
