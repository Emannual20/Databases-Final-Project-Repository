# MachineX — Person 7 integration report

Branch `feature/p7-machinex-interface` · report date 5 December 2026 ·
author of the branch: Isa Babayev (Person 7). Every result below was measured
on this branch; the evidence file or test is named next to each claim.

## 1. Executive summary

Person 7's official items (T-09 query forms, T-18 work orders, T-27 input
messages) now work **inside the existing MachineX Industrial Intelligence
application**, and still in the group's Datasette interface started with
`uv run python serve.py --open`. Both interfaces read the same `queries.sql`,
`work_orders.sql`, the same validation code and Person 5's status trigger, so
they return the same answers (Q1 identical, verified in a fresh clone).

- Database analytics › **Official query forms**: all 10 queries of `queries.sql`.
- Maintenance analytics › **Work orders**: create, Q7-restricted technicians
  (re-checked on the server), status changes refused by the database with its
  own message, closure; "Create work order" from recommendations and machine panels.
- **Factory floor** (P8 idea): green / yellow / red / grey per machine, identical in
  2D, 3D and the check-in, for all 5 plants and 100 machines.
- Pushed to the separate branch only (main unchanged at `c2a94c5`); deployed to
  the existing Azure URL; BuddyBikes unaffected.
- Open group issue: Person 5's T-13 seed rules make 4 of Rayan's
  `test_predictive` tests fail on any merged database (section 36).

## 2. Architecture before integration

| Path | What it was |
|---|---|
| `MachineX-schema/` (main `c2a94c5`) | the group's schema, ingest, `queries.sql`, Datasette launcher `serve.py` |
| `P5-Integrity-and-Automation` (`ea60662`) | Person 5: alert-rule seeds (T-13), status trigger (T-14), telemetry trigger (T-15) |
| `feature/ui-predictive-maintenance` (`d3adbe3`) | Rayan: `UI/` site map, 2D floor, daily check-in |
| local extension (unpushed) | the industrial intelligence modules built on Rayan's `UI/` (3D, OEE, scenarios, ...) |
| Person 7 Datasette work (local) | query forms, work-order pages, validation in `MachineX-schema/` |

## 3. Why there were two interface paths

The course acceptance command is `serve.py` (Datasette, read-only browsing
plus canned queries). The industrial application is a separate Python server
with its own pages. Person 7's items had been built for Datasette only, so the
richer application could not create work orders or run the official queries.

## 4. How the application now carries the official requirements

Nothing is copied. `UI/backend/industrial/official_queries.py` loads
`MachineX-schema/serve.py` and `MachineX-schema/interface/validation.py` with
`importlib`; `UI/backend/industrial/work_orders.py` loads the statements of
`MachineX-schema/work_orders.sql`; migration `006` installs Person 5's trigger
text verbatim (it is already present in databases built from this branch).
The application runs on its own migrated copy of the team database
(`migrate.py --v5`, `--v6`), so its extra tables never touch `machinex.db`.

## 5. Person 7 responsibilities (backlog)

| Item | Where in the application | Where in Datasette |
|---|---|---|
| T-09 browser forms for every query | `#/database/queries` | canned queries, `templates/query.html` |
| T-18 work orders + Q7 coverage | `#/work-orders` | `/-/work-orders` (plugin) |
| T-27 clear messages on bad Q1/Q2 input | form messages, "not run" | plugin + `validation.py` |

## 6. Datasette integration

Kept unchanged as the acceptance interface. `serve.py --open` was run from a
fresh clone of the pushed branch (section 33): Datasette started, the browser
opened signed in, and Q1 returned 10 rows
(`docs/interface/evidence/fresh-clone/FC-01-datasette-q1-2015-03-31-empty-plant.jpg`).
The Datasette root is not exposed on Azure (`/machinex/-/` → 404).

## 7. serve.py explanation

`load_queries()` (line 45) splits `queries.sql` at `-- name:`, keeps title,
description, SQL and `:parameters`; `work_order_forms()` (76) does the same for
`work_orders.sql`; `build_metadata()` (83) writes Datasette metadata to a
temporary file; `datasette_command()` (101) adds the plugins and templates
folders and `--root`; `main()` (126) starts Datasette, and `--open` opens the
one-time sign-in link.

```
queries.sql ─► load_queries() ─► build_metadata() ─► datasette machinex.db -m meta.json
                     │                                 + plugins/ + templates/ (+ --root)
                     └──────► official_queries.py (extended app, same function)
```

## 8. queries.sql integration

`official_queries.queries()` re-reads `queries.sql` on every call; a query is
optional in a parameter when its SQL says `:p = ''`. `GET /api/official-queries`
lists them; `GET /api/official-queries/run?query=<name>&...` validates and runs
one. Both routes are GET, read-only connection, `write=False`
(`test_routes_are_read_only_routes`).

## 9. Query inventory

| # | Name | Parameters | In app | Tested |
|---|---|---|---|---|
| Q1 | q1_morning_risk_list | as_of, plant (optional) | yes | runs; bad input; equals direct SQL |
| Q2 | q2_machine_history | machine_id, as_of | yes | runs; bad input |
| Q3 | q3_component_overdue | as_of | yes | runs |
| Q4 | q4_errors_before_failure | none | yes | runs |
| Q5 | q5_open_work_orders_aging | as_of | yes | runs; empty-result message |
| Q6 | q6_technician_workload | as_of | yes | runs |
| Q7 | q7_technicians_for_machine | machine_id | yes | runs |
| Q8 | q8_supply_impact | plant (required) | yes | runs; empty plant refused; empty-result message |
| Q9 | q9_plant_overview | as_of | yes | runs |
| Q10 | q10_quarantine_report | as_of | yes | runs |

(`test_official_queries.py::test_every_query_runs_with_valid_input`, catalogue = `queries.sql`.)

## 10. Q1 verification

`as_of = 2015-03-31 06:00:00`, plant empty: 10 rows, first row Gütersloh,
Machining Centre 3, CNC machining centre, machine 17, 3 errors, +31.9 %, 14 days.
Datasette and the application show the same 10 rows in the same order
(`FC-01`, `FC-02`); a script compared the application's rows with the same
SQL run on the team's `machinex.db`: identical. Live on Azure: same first row
(`docs/interface/evidence/azure/AZ-01-q1-live-2015-03-31-empty-plant.jpg`). Nothing is hard-coded: the
test `test_q1_empty_plant_means_all_plants` compares with direct SQL.

## 11. Q2 verification

Machine 17 at 2015-03-31 06:00:00: 173 rows (readings, errors, work order,
maintenance), newest first (`APP-Q2-valid-machine-17.jpg`). Machine 999999,
malformed and out-of-period dates are refused (section 18).

## 12. Work-order creation

`POST /api/work-orders` (admin only). Fields validated, Q7 coverage checked,
`wo_create` executed in `BEGIN IMMEDIATE … COMMIT` (rollback on error). Status
starts `requested`. Browser: `APP-WO-02`, `APP-WO-03`; fresh clone:
`FC-03-work-order-api-check.txt`; tests `test_work_orders.py` (14).

## 13. Status transitions

Change-status form lists "Allowed by the database" and "Refused by the
database"; `legal_next_statuses()` tries each status on an in-memory copy of
the row and trigger, so the page holds no copy of the rules. Fresh clone:
requested → planned → in_progress → done → closed succeeded and persisted
(`work_order` row checked in SQLite).

## 14. Person 5 trigger enforcement

`trg_work_order_status_transitions` (schema.sql line 506) refuses every move
outside its six allowed ones with `RAISE(ABORT, 'illegal status change: …')`.
The application shows the text unchanged: "illegal status change: requested ->
done" and "closed -> requested" (HTTP 409; `APP-WO-04`, `FC-03`). If the trigger
is missing, the application refuses to write work orders at all.

## 15. CHECK constraint handling

`done` without a technician note → `CHECK constraint failed: status NOT IN
('done','closed') OR (completed_ts IS NOT NULL AND technician_note IS NOT NULL
...)`, shown with a plain explanation (`APP-WO-05`, `FC-03`). The row is
unchanged after the refusal (`test_work_orders.py`).

## 16. Q7 technician coverage

The technician list comes from `wo3_eligible_technicians` (Q7 logic): machine
17 (Gütersloh) → Murat Yilmaz, Tom Brown, Petra Lange; machine 63
(Düsseldorf) → Anna Schulte, Petra Lange, Elif Demir. A technician added to the
form by hand (Tom Brown for Düsseldorf) is refused by the server
(`APP-WO-07`); via the API, Thomas Huber for Gütersloh is refused (`FC-03`).

## 17. Person 6 secure parameter handling

All SQL is fixed text with `:named` parameters; no user input is concatenated
into SQL. Injection attempts are plain values: `x' OR '1'='1` as plant →
"could not be found", `17 OR 1=1` as machine → refused, an extra `sql=` parameter
is ignored, row counts unchanged (`test_injection_is_a_value_not_sql`).

## 18. Invalid input validation

| Input | Message (shared `validation.py`) | Evidence |
|---|---|---|
| `31.03.2015` | Invalid date format … YYYY-MM-DD HH:MM:SS | APP-Q1-malformed-date, APP-Q2-malformed-date |
| `2014-12-31 06:00:00` | outside the period (2015-01-01 06:00:00 to 2016-01-01 06:00:00) | APP-Q1/Q2-outside-period-2014 |
| `2017-01-01 06:00:00` | outside the period | APP-Q1/Q2-outside-period-2017 |
| `2015-02-30 06:00:00` | not a real calendar date | APP-Q1-impossible-date, AZ-03 |
| machine `999999` | No machine exists with ID 999999 … ids 1 to 100 | APP-Q2-unknown-machine, AZ-02 |
| plant `Unknown-Test-Plant` | could not be found; lists the five plants | APP-Q1-unknown-plant |

The query is then **not run** and no table is drawn.

## 19. Empty-result handling

A valid question with no answer shows "No rows." and the query's own
explanation, e.g. Q5 "No open work order was older than 48 hours …", Q8 for
Düsseldorf "This plant supplies no other plant …" (`APP-Q5-valid-empty-result`,
`APP-Q8-valid-empty-result`).

## 20. Factory floor and P8 requirements

Rayan's 2D floor and the existing 3D view are reused (no new visualisation).
All 5 plants and 100 machines were compared with the team database: plant
membership, ID, name, type, and identical status in 2D and 3D
(`docs/interface/evidence/factory-machine-verification.txt`: ALL CONSISTENT).
The page says "schematic layout, not a measured floor plan"; the 3D view is
described as a schematic floor generated from the database, not a digital twin.

## 21. Machine status colours

`network.machine_status()` uses the one threshold evaluator
(`thresholds.machine_thresholds`): red = maintenance (breach + matching error),
yellow = inspection (breach alone), green = normal or drift after a repair in the
last 7 days (labelled), grey = insufficient data / under 7 days of history.
`test_floor_status.py` checks all 100 machines on 2015-03-31, 2015-06-15 and
2015-10-01 against Rayan's own `predictive.detect`: identical. Before this
change the 3D colouring ignored the 7-day repair suppression. The colour scheme
follows story.md "What the user sees" (marked [CHECK with Person 7]).

## 22. Machine information panel

Clicking a machine opens Rayan's panel: check-in tasks with evidence, readings
(min/avg/max/latest), errors, maintenance, links to sensors, lifecycle, risk,
OEE, and **Create work order** (machine preselected; nothing is created until an
administrator submits) (`APP-FLOOR-machine-panel-mc3`, `APP-WO-08`).

## 23. Preservation of existing industrial modules

All modules still load without errors, locally (e2e 15/15) and live on Azure
(sweep of overview, reports, site map, plants, explorer, machine, sensors, 3D,
network, predictive, lifecycle, risk, work orders, planning, scenarios,
database, query forms, classic list: 0 error blocks, 0 console errors; Machine
states & OEE checked separately at `#/oee`, `AZ-09`). Phone width (390 px):
query form, work orders and floor fit without horizontal scrolling, no page
errors (`AZ-06`…`AZ-08`). Thresholds unchanged: volt ≥ +8 %, rotate ≤ −10 %, pressure ≥ +15 %,
vibration ≥ +15 % (live `alert_rule` checked). Historical and simulation data
remain separate tables, simulation always labelled.

## 24. Database consistency

One schema source: `MachineX-schema/schema.sql`. The application's database is
a migrated copy: `004`/`005` add extension tables; `006` ensures Person 5's
trigger and aligns alert rules (`rules.py`): it adds the extension's four rules
by code and **deactivates** (never deletes) overlapping active baseline rules,
only in the extension copy. On Azure (built from main, no Person 5 seeds) this
was a no-op: "alert rules 0 added, deactivated []".

## 25. Data integrity verification

Migrations fingerprint every source table (SHA-256) before and after; v5 in the
fresh clone: "source and unchanged original tables identical; integrity_check
ok; no foreign-key violations"; v6 live: "other tables unchanged; integrity_check
ok". Live after deployment: 5 plants, 100 machines, 876,100 telemetry rows,
30 alerts (as before), 0 work orders (no test data deployed). Read-only routes
never write (`test_unknown_query_and_no_writes`: file unchanged after queries).

## 26. Security audit

- Write routes: admin session (HttpOnly, Secure, SameSite=Strict cookie) +
  `X-CSRF-Token` + same-site `Origin`; anonymous POST on Azure → 401.
- GET routes: SQLite `mode=ro`.
- Passwords: scrypt hashes in a separate auth database; no admin account exists
  on Azure until the owner creates one (`machinex-admin set-password <name>`).
- No credentials, environment files, databases or backups in the branch
  (pre-push scan); no Datasette root exposed.

## 27. Automated test results (5 Dec 2026)

| Suite | Run | Passed | Failed | Skipped |
|---|---|---|---|---|
| Team + Person 5 + Person 7 (`MachineX-schema/tests`) worktree | 145 | 144 | 0 | 1 (needs the real `machinex.db`, absent in the worktree) |
| same, fresh clone after `ingest.py` | 145 | 145 | 0 | 0 |
| Extended application (`UI/backend/tests`) | 172 | 168 | 4 | 0 |
| Browser e2e (`tools/e2e/test_e2e.py`, Playwright) | 15 | 15 | 0 | 0 |
| Azure deploy smoke (`tools/deploy/smoke.py`) | 35 | 35 | 0 | 0 |

The 4 failures are Rayan's `test_predictive` (3 failures, 1 error). They fail on
the plain merge of Person 5's and Rayan's branches (commit `c5ceda8`) before any
Person 7 change, and pass on Rayan's own branch `d3adbe3`: his `ensure_rules`
adds no rules once Person 5's seed `VIB_BASELINE_30` exists. Neither his code
nor his tests were modified.

## 28. Manual browser test results

Local (demo copy): Q1/Q2 valid and every invalid case, Q5/Q8 empty results,
work-order creation, illegal transition, CHECK refusal, closure, manipulated
technician, create from recommendation, public visitor form disabled, 2D and 3D
colours, machine panel; no console errors. Live Azure: Q1, Q2 unknown machine,
impossible date, Gütersloh floor, public work-order form disabled, module
sweep with no errors, phone-width layout. Live work-order *writes* were not performed: no admin
account exists on Azure and test records must not enter production.

## 29. Screenshot evidence

`docs/interface/evidence/`: `machinex-app/` (24, local application),
`fresh-clone/` (Datasette and application Q1, work-order API check),
`github/` (branch commits, comparison), `azure/` (live), and
`factory-machine-verification.txt`. Datasette evidence from the Datasette work:
`MachineX-schema/docs/interface/evidence/` (32). See [evidence/INDEX.md](evidence/INDEX.md).

## 30. Documentation improvements

The extension's documentation folder renamed to `docs/industrial-intelligence`
with links fixed; its README rewritten for fresh-clone setup on this branch; this report;
`MachineX-schema/docs/interface/INTERFACE-GUIDE.md` (Datasette interface).

## 31. Contribution log

A draft line for `docs/team.md` was prepared for Person 7's own review and a
teammate's confirmation; it is not committed. The group's `ai-log.md` asks every
member to log AI use for their own part; that entry is the member's decision and
was not written on their behalf.

## 32. GitHub branch and commits

Branch `feature/p7-machinex-interface`, pushed without force; main untouched at
`c2a94c5`; no pull request opened. Person 7 commits on top of Person 5's
`ea60662` (all authored by isa-babayev-ibabayev):

| Commit | Content | Kind |
|---|---|---|
| 36fa8c2 | Person 5's T-14 tests moved into `tests/` so they run (content unchanged) | integration |
| 31c645e | Datasette work-order pages and input messages | official P7 |
| 6f9a6ea | interface documentation and evidence | docs |
| c5ceda8 | merge of Rayan's branch (his commits unchanged) | integration |
| 0b3663f | extended industrial intelligence modules | optional extension (pending group review) |
| 9c31ca5 | work orders in the application, Person 5 compatibility | official P7 + integration |
| dca1310 | official query forms, floor status colours, work orders from recommendations | official P7 |
| 4e70c60 | README fresh-clone setup | docs |
| b7d5cfe, f5f9259 | evidence (factory verification, GitHub, fresh clone) | evidence |

Branch: https://github.com/Emannual20/Databases-Final-Project-Repository/tree/feature/p7-machinex-interface ·
Comparison: https://github.com/Emannual20/Databases-Final-Project-Repository/compare/main...feature/p7-machinex-interface

## 33. Fresh-clone reproducibility

On 5 Dec 2026 the pushed branch (`b7d5cfe`) was cloned into an empty folder:
`uv sync`, `uv run python ingest.py` (29 s), team tests 145/145,
`uv run python serve.py --open` (browser opened, Q1 10 rows), `migrate.py --v5`
(58 s), `--v6`, `app.py` → Q1 identical to the team database; work-order
creation, Q7 refusal, trigger and CHECK refusals, closure (`FC-01`…`FC-03`). No
private local file was needed. Steps: `docs/industrial-intelligence/README.md`.

## 34. Azure deployment

URL https://buddybikes-hsbi.swedencentral.cloudapp.azure.com/machinex/
(unchanged, HTTPS via nginx). Service `machinex.service` (user `machinex`,
127.0.0.1:8010). Release `/opt/machinex/releases/f5f9259`, symlink
`/opt/machinex/current`. Database `/var/lib/machinex/machinex.db` (now v6:
trigger installed, nothing else changed). Steps: verified backup → migration
tested on a copy on the VM → `machinex` stopped → `migrate.py --v6` → deploy
script (only `machinex` restarted; nginx reloaded after `nginx -t`). Smoke 35/35.
BuddyBikes returned 200 before and after; `buddybikes.service` stayed active.

## 35. Rollback instructions

```sh
sudo systemctl stop machinex
sudo ln -sfn /opt/machinex/releases/b5f40a5 /opt/machinex/current
sudo -u machinex cp /var/lib/machinex/backups/pre-p7-v6-20261205T224623Z.db /var/lib/machinex/machinex.db
sudo systemctl start machinex
```

The previous release folder is kept, plus an archive
`/home/azureuser/machinex-upload/release-b5f40a5-backup.tar.gz` and the auth DB
copy `pre-p7-v6-20261205T224623Z-auth.db`. Restoring the database is only
needed to undo v6 (the trigger); no schema-version check was found in the previous
release's `app.py` or `industrial/common.py`, so switching the symlink alone
should also work (not tested live); it would keep the trigger.

## 36. Remaining limitations

1. Rayan ↔ Person 5 rule conflict (section 27): needs a group decision.
2. No administrator on Azure, so live work-order writes are not demonstrated
   until the owner creates the account.
3. Floor colours follow story.md, which marks the section "[CHECK with Person 7]":
   the group has not yet confirmed it.
4. The extended modules beyond Person 7's items are an optional extension
   pending group review.
5. The Friday 4 December reply deadline to Rayan was missed; the reply is drafted.

## 37. Acceptance matrix

Accessible directly in the application = "App". Statuses as required.

| Requirement | App location | File | Test | Screenshot | Result | Limitation |
|---|---|---|---|---|---|---|
| Fresh-clone startup | n/a | README | fresh clone run | FC-01, FC-02 | COMPLETE AND VERIFIED | |
| Q1 form | App `#/database/queries/q1_…` | official_queries.py | test_official_queries | APP-Q1-valid | COMPLETE AND VERIFIED | |
| Q2 form | App | same | same | APP-Q2-valid-machine-17 | COMPLETE AND VERIFIED | |
| Q3–Q10 forms | App | same | test_every_query_runs | (Q5, Q8 shown) | COMPLETE AND VERIFIED | |
| Q1 exact date, empty plant | App + Datasette | queries.sql | test_q1_empty_plant | FC-01, FC-02, AZ-01 | COMPLETE AND VERIFIED | |
| Q2 history | App | queries.sql | test_every_query_runs | APP-Q2-valid | COMPLETE AND VERIFIED | |
| Work-order creation | App `#/work-orders` | work_orders.py | test_work_orders | APP-WO-03 | COMPLETE AND VERIFIED | not on live (no admin) |
| Status updates | App | same | same | APP-WO-06, FC-03 | COMPLETE AND VERIFIED | |
| Closure | App | same | same | APP-WO-06 | COMPLETE AND VERIFIED | |
| Illegal transition rejected | App | trigger (schema.sql) | test_work_orders, test_schema | APP-WO-04 | COMPLETE AND VERIFIED | |
| CHECK rejection | App | schema.sql | test_work_orders | APP-WO-05 | COMPLETE AND VERIFIED | |
| Q7 technician filtering | App | work_orders.sql | test_work_orders | APP-WO-02 | COMPLETE AND VERIFIED | |
| Server-side technician check | App | work_orders.py `_check_coverage` | test_work_orders | APP-WO-07 | COMPLETE AND VERIFIED | |
| Bound SQL parameters | App | all SQL | test_injection_is_a_value_not_sql | n/a | COMPLETE AND VERIFIED | |
| Malformed date | App | validation.py | test_bad_inputs | APP-Q1-malformed-date | COMPLETE AND VERIFIED | |
| Out-of-range date | App | validation.py | test_bad_inputs | APP-Q1-outside-period-* | COMPLETE AND VERIFIED | |
| Unknown machine | App | validation.py | test_bad_inputs | APP-Q2-unknown-machine | COMPLETE AND VERIFIED | |
| Unknown plant | App | validation.py | test_bad_inputs | APP-Q1-unknown-plant | COMPLETE AND VERIFIED | |
| Empty results | App | validation.EMPTY_MESSAGES | test_every_query_runs | APP-Q5/Q8 | COMPLETE AND VERIFIED | |
| Factory floor colours | App `#/site/<id>`, 3D | network.py | test_floor_status | APP-FLOOR-2D, -3D | COMPLETE AND VERIFIED | story section unconfirmed by group |
| Machine selection panel | App | floor.js / detail.js | e2e | APP-FLOOR-machine-panel | COMPLETE AND VERIFIED | |
| Existing industrial features | App | UI/ | e2e 15, live sweep | AZ-* | COMPLETE AND VERIFIED | |
| Public read-only access | App | auth.py | test_work_orders (401/403), live 401 | APP-WO-01, AZ-05 | COMPLETE AND VERIFIED | |
| Separate GitHub branch | n/a | | browser check | GH-01, GH-02 | COMPLETE AND VERIFIED | |
| Azure update | live URL | deploy/azure | smoke 35/35, live checks | AZ-* | COMPLETE AND VERIFIED | live writes need admin |
| Rayan's predictive tests on merged DB | | predictive.py | test_predictive | | FAILED | pre-existing P5/Rayan conflict, not caused here |

## 38. Project locations

- Integrated source: this branch (`UI/`, `MachineX-schema/`, `deploy/azure/`).
- Application database: a local migrated copy created by the README steps
  (`machinex-app.db`, never committed); on Azure `/var/lib/machinex/machinex.db`.
- This report: `docs/interface/MACHINEX-P7-INTEGRATION-REPORT.md`.
- Evidence: `docs/interface/evidence/` (index: `evidence/INDEX.md`).
- Setup: `docs/industrial-intelligence/README.md`; Datasette interface:
  `MachineX-schema/docs/interface/INTERFACE-GUIDE.md`.
