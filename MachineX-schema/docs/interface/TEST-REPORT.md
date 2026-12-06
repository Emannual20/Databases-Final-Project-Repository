# Interface test report and evidence (T-09, T-18, T-27)

Owner: Person 7. Environment: Windows 11 laptop, Python 3.14.5 (chosen by `uv` for `requires-python >= 3.12`), SQLite 3.50.4, Datasette 0.65.6. Measured on 5 Dec 2026.

## 1. Automated tests

```
uv run python -m unittest discover -s tests -v
Ran 145 tests in 9.4 s
OK
```

| File | Tests | Owner | Result |
| --- | --- | --- | --- |
| `tests/test_schema.py` | 81 (70 schema tests from Person 1 plus 11 T-14 and T-15 trigger tests from Person 5) | Persons 1, 5 | all pass |
| `tests/test_pipeline.py` | 22 (20 plus 2 bulk-load trigger tests from Person 5) | Persons 2, 3, 4, 5 | all pass |
| `tests/test_interface.py` | 42, new | Person 7 | all pass |

**Baseline before this work:** on `main` (`c2a94c5`), 90 tests pass. On Person 5's branch `P5-Integrity-and-Automation` (`ea60662`), the documented command fails with an `ImportError`: the T-14 tests were committed as `MachineX-schema/test_schema.py` (a copy of `tests/test_schema.py` plus the new class), which clashes with `tests/test_schema.py` and cannot find `schema.sql` from where it is. This branch moves that file, unchanged, to `tests/test_schema.py` (commit `686da41`). Person 5's T-14 tests now run and pass (13 Person 5 tests in all).

What `tests/test_interface.py` covers:

| Group | Tests |
| --- | --- |
| Input checks | demo input with empty plant is valid; malformed date; impossible date (and proof that SQLite would roll it forward); dates before and after the data, with the real range; missing date; unknown plant; plant name with wrong case; plant required for Q8; unknown machine; machine id that is not a number; Q1 baseline warning; every query with parameters has an empty-result message |
| Work orders | create and read back from a second connection; full legal path through `waiting_parts` to `closed`; illegal `requested -> closed` refused with the trigger's own message, row unchanged; `closed` is final; CHECK refuses `done` without a note; CHECK refuses a planned time before the request; allowed moves come from the trigger and the probe changes nothing; missing title, unknown machine, unknown technician, bad request time, unknown alert (foreign key): nothing saved |
| Q7 coverage | WO3 lists exactly Q7's technicians for every machine; a technician outside the plant is refused on create and on planning; plants have different technicians; an inactive technician is neither listed nor accepted |
| Bound parameters | injection-looking title stored as text, table intact; injection in id fields refused; injection in a filter matches nothing and changes no other row; no statement is built with f-strings or `%` |
| Browser pages (Datasette in-process) | Q1 bad inputs show messages and no table; Q2 unknown machine; valid query with no rows; valid query shows its table; anonymous POST with a valid CSRF token → 403, nothing saved; POST without CSRF token → 403; signed-in user creates, gets the trigger message for an illegal move, and an edited technician id is refused; anonymous status change → 403 |
| Real data (skipped if `machinex.db` is missing) | Q1 on 31 Mar 2015 06:00 with empty plant: Gütersloh, Machining Centre 3, CNC machining centre, 17, 3 errors, +31.9 % |

## 2. Fresh-clone start (official acceptance command)

On a new clone of `main` (`c2a94c5`), in `MachineX-schema/`: `uv sync` installed Datasette 0.65.6. `uv run python ingest.py` downloaded the 5 CSVs (checksums OK) and loaded 876,100 readings, 3,919 errors, 761 failures and 3,286 maintenance records with 0 quarantined, in 15 s. `uv run python serve.py --open` opened the browser on Datasette with 10 query forms. Q1 with the demo input returned Machining Centre 3 first. The same was repeated on a clean clone of the pushed branch: see the final report.

Baseline problems found on `main` before any change (all fixed here):

| Input | Before |
| --- | --- |
| Q1 `as_of=31.03.2015` | empty table, no explanation |
| Q1 `as_of=2014-12-31 06:00:00` | empty table |
| Q1 `plant=Unknown-Test-Plant` | empty table |
| Q2 `machine_id=999999` | empty table |
| Q1 `as_of=2015-02-30 06:00:00` | **10 rows for 2 March 2015**: SQLite rolled the date forward |
| Page title of every query | the whole SQL text |

## 3. Every official query (real data, `machinex.db` built from the downloaded CSVs)

All results come from the database. The *Check* column is an independent SQL count written for this test (not the query itself).

| Query | Purpose | Parameters | Test input | Rows | Check | Browser |
| --- | --- | --- | --- | --- | --- | --- |
| Q1 `q1_morning_risk_list` | Morning risk list | as_of, plant (optional) | 2015-03-31 06:00:00, empty | 10 (LIMIT 10) | machine 17 recomputed: 3 errors, +31.9 % | OK, `Q1-valid-all-plants` |
| Q2 `q2_machine_history` | Last 7 days of one machine | machine_id, as_of | 17, 2015-03-31 06:00:00 | 172 | 168 readings + 4 errors = 172 | OK, `Q2-valid-machine` |
| Q3 `q3_component_overdue` | Components longest without replacement | as_of, plant (optional) | 2015-03-31 06:00:00, Gütersloh | 20 (LIMIT 20) | 20 machines × 4 components ≥ 20 | OK |
| Q4 `q4_errors_before_failure` | Errors in the 24 h before a failure | none | n/a | 20 | top: comp2 / error2, 259 | OK |
| Q5 `q5_open_work_orders_aging` | Open work orders older than 48 h | as_of | 2015-03-31 06:00:00 | 0 | 0 open work orders | OK, empty message, `Q5-valid-empty-result` |
| Q6 `q6_technician_workload` | Open work orders per technician | none | n/a | 7 | 7 active technicians | OK |
| Q7 `q7_technicians_for_machine` | Technicians covering the machine's plant | machine_id | 17 | 3 | 3 assignments for plant 2 | OK |
| Q8 `q8_supply_impact` | Plants affected if a plant stops | plant (required) | Gütersloh | 3 | 3 supply links from plant 2 | OK; Düsseldorf: empty message, `Q8-valid-empty-result` |
| Q9 `q9_plant_overview` | Machines per plant and type | none | n/a | 12 | 12 distinct (plant, model) | OK |
| Q10 `q10_quarantine_report` | Rejected source rows | none | n/a | 0 | quarantine is empty | OK, empty message |
| WO1 `wo1_work_orders` | Work orders | status (optional) | empty | as created | n/a | OK |
| WO2 `wo2_work_order` | One work order | work_order_id | 1 | 1 | read back after create | OK, `WO-05` |
| WO3 `wo3_eligible_technicians` | Q7 with technician ids | machine_id | 17 | 3 | equals Q7 for all machines (test) | OK |

The official set is still the ten queries in `MachineX-schema/queries.sql` on `main`. Person 4's branch `querries-and-performance_P4` has a separate `P4_querries_and_performance/queries.sql` with a different Q1 (no plant parameter, no work-order filter) used for the index benchmark. It is not loaded by `serve.py`.

## 4. Mandatory Q1 demonstration

Input: `as_of = 2015-03-31 06:00:00`, `plant` empty (all plants). Result, first row: **Gütersloh, Machining Centre 3 (CNC machining centre), machine 17, 3 errors in 24 h, vibration +31.9 %, 14 days since maintenance.**

Checked independently: 3 `error_event` rows for machine 17 in (30 Mar 06:00, 31 Mar 06:00]; the 24-hour vibration average against the 7 days before is +31.9 %. The newest reading used is 2015-03-31 06:00:00, so no data after `as_of` is used. Its components comp2 and comp4 fail at 2015-04-01 06:00:00, the next morning, which Q1 cannot see. Evidence: `Q1-valid-all-plants.jpg`.

## 5. Browser test of the work-order flow (demo copy of the real database)

Run on `demo/machinex.db`, a copy, with `serve.py --db`. The built `machinex.db` was not written to.

| Step | Result | Evidence |
| --- | --- | --- |
| Open the create form without signing in | form visible, fields disabled, read-only notice | `WO-01` |
| Sign in (one-time link), choose machine 17 | plant Gütersloh; technicians Murat Yilmaz, Tom Brown (home plant), Petra Lange (covers): same as Q7 | `WO-02` |
| Create with Tom Brown | *Work order #1 was created with status requested* | `WO-03` |
| Choose `closed` from `requested` | Database rejection: `illegal status change: requested -> closed`; still requested | `WO-04` |
| Read back through WO2, and with `sqlite3` from outside | status `requested`, all fields as entered | `WO-05` |
| planned (07:00) → in_progress (08:00) → waiting_parts → in_progress (12:00) | each accepted; first start 08:00 kept | `WO-06` to `WO-08` |
| done without a note | Database rejection: `CHECK constraint failed: status NOT IN ('done', 'closed') OR (completed_ts IS NOT NULL AND technician_note IS NOT NULL AND length(trim(technician_note)) > 0)` | `WO-09` |
| done with a note (15:00), closed (16:00) | accepted; closed page says no further change is possible | `WO-10`, `WO-11` |
| Machine 63 (Düsseldorf) | technicians Anna Schulte, Petra Lange, Elif Demir | `WO-12` |
| Add Tom Brown to the list by hand and submit | *Tom Brown does not cover Düsseldorf, so they cannot be assigned to this machine* | `WO-13` |
| Submit without a title (browser check removed) | *Please enter a title*; nothing saved | `WO-14` |
| List | #1 closed, Tom Brown, Gütersloh | `WO-15` |
| `curl` POST without cookies; with a valid CSRF token but not signed in; status change not signed in | 403, 403 ("Not allowed … Nothing was changed."), 403; still 1 row, closed | terminal log in the final report |

Final row in SQLite: `(1, 17, 1, 'closed', '2015-03-31 06:00:00', '2015-03-31 07:00:00', '2015-03-31 08:00:00', '2015-03-31 15:00:00', '2015-03-31 16:00:00', 'Spindle bearing replaced; vibration back to baseline.')`.

## 6. Evidence index

Screenshots taken in Chrome from the running application (`evidence/`), not edited.

| File | Shows | Acceptance criterion |
| --- | --- | --- |
| `Q1-valid-all-plants.jpg` | Q1, 2015-03-31 06:00:00, empty plant, machine 17 first | Q1 runs from the browser (T-09) |
| `Q1-outside-period-2014.jpg`, `Q1-outside-period-2017.jpg` | date outside the data, range shown, no table | bad date (T-27) |
| `Q1-malformed-date.jpg` | `31.03.2015` | bad date (T-27) |
| `Q1-impossible-date.jpg` | `2015-02-30 06:00:00` | bad date (T-27) |
| `Q1-unknown-plant.jpg` | `Unknown-Test-Plant` | unknown plant (T-27) |
| `Q1-insufficient-baseline-warning.jpg` | 2015-01-03, warning plus results | insufficient history (T-27) |
| `Q2-valid-machine.jpg` | Q2, machine 17 | machine history |
| `Q2-outside-period-2014.jpg`, `Q2-outside-period-2017.jpg`, `Q2-malformed-date.jpg`, `Q2-impossible-date.jpg` | Q2 date cases | bad date (T-27) |
| `Q2-unknown-machine.jpg` | `999999` | unknown machine (T-27) |
| `Q7-unknown-machine.jpg` | same check on Q7 | unknown machine (T-27) |
| `Q5-valid-empty-result.jpg`, `Q8-valid-empty-result.jpg` | valid input, no rows, explained | empty results (T-27) |
| `Datasette-database-page-all-forms.jpg` | Q1 to Q10 and WO1 to WO3 listed as forms | every query as a form (T-09) |
| `WO-01` to `WO-15` | the work-order flow above | create, move, close, illegal move, CHECK, Q7 (T-18) |
