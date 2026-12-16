# MachineX: coexistence of immediate alerts and predictive maintenance

Branch `feature/alert-trigger-interface-integration` (local only, no upstream), based on `main` at `bbba561`.
Follow-up to [ALERT-INTEGRATION-REPORT.md](ALERT-INTEGRATION-REPORT.md). **Local proposal for group review.**
Nothing has been committed, pushed, merged or deployed.

Prepared by Person 7 (interface owner, Pod C lead).

> **Follow-up:** the shared-rule limitation ("held" findings, sections 9, 19 and decision 2) is addressed by option (C),
> source-aware duplicate prevention, in [SOURCE-AWARE-ALERT-INTEGRATION-REPORT.md](SOURCE-AWARE-ALERT-INTEGRATION-REPORT.md)
> (migration 008, local proposal). The statement in section 25 that no commit was made describes the state when this report was
> written; the work is now in two local commits (not pushed).

---

## 1. Summary

MachineX has two alert systems. Both are kept, and neither detection method nor any threshold was changed:

| | Immediate condition monitoring | Predictive maintenance |
|---|---|---|
| Author | Aron Grudaj (Person 5): T-13 seeds, T-15 trigger, commit `76253f0` | Rayan Slassi: `UI/backend/predictive.py`, commit `d3adbe3` |
| What it looks at | each single telemetry reading, when it is inserted | the 24-hour average at 06:00 against the machine's own 7-day baseline |
| Detects | an abnormal reading now | gradual degradation (wear) |
| Writes | `trg_telemetry_check_alert_rules`, AFTER INSERT ON telemetry | `predictive.generate`, when an administrator presses **Record tasks** |
| Rules | absolute limits (`VIB_HIGH_ABS > 55`, `VOLT_HIGH_ABS > 220`, `PRESSURE_LOW_ABS < 65`) and `VIB_BASELINE_30` per reading | `VOLT_DRIFT ≥ +8 %`, `ROTATE_DROP ≤ −10 %`, `PRESSURE_DRIFT ≥ +15 %`, and `VIB_BASELINE_30` (T-13 decision B) |

The three conflicts found earlier were reproduced on genuine data and are fixed by four small changes:

1. **Rule assignment.** A new column `alert_rule.evaluation_mode` (`reading`, `daily_average`, `both`) says which system applies each rule. The trigger applies only `reading` and `both`, and the check-in only `daily_average` and `both` (migration 007, reversible).
2. **Alert ownership.** This uses the existing column `alert.telemetry_id`. The trigger always stores the reading, and the check-in always stores NULL. The check-in now closes, adopts, counts and lists only its own alerts.
3. **Lifecycle of immediate alerts.** An administrator can acknowledge, resolve, or dismiss with a reason. Immediate alerts are never closed automatically. Normal readings afterwards are shown as recovery evidence only.
4. **Interface.** Both systems are shown side by side and clearly labelled, with separate counts. There is no separate application.

Result on genuine readings (the week before the demonstration morning, 2015-03-31):

| | Before | After |
|---|---|---|
| Alerts the trigger opened for the check-in's 24-hour rules, from single readings | 300 (100 machines × 3 rules) | 0 |
| Trigger alerts closed by Record tasks as "back to normal" / "repaired" | 286 / 39 | 0 / 0 |
| Trigger alerts counted as the check-in's own tasks (adopted) | 13 | 0 |
| Check-in tasks Rayan's model recorded | 0 (all blocked by adopted trigger alerts) | 12 |
| Trigger alerts shown as check-in tasks | 389 of 389 | 0 of 12 |

## 2. Verified authorship (from the authorship audit)

| Functionality | Author | Evidence |
|---|---|---|
| Predictive maintenance: 24 h vs 7-day calculation, error matching, inspection vs maintenance, recent-maintenance suppression, task closure and adoption, the four relative thresholds | Rayan Slassi | `d3adbe3` (3 Dec); `predictive.py` unchanged on main until this branch |
| T-13 seeds (3 absolute rules + `VIB_BASELINE_30`), T-15 trigger, duplicate prevention (`ux_alert_one_active_per_rule`), optional trigger during ingest, `demo_alerts_ui.py` | Aron Grudaj | `76253f0` (4 Dec) |
| Record tasks button (explicit, admin-only), thresholds display, **`industrial/rules.py`**, which added the check-in's 24-hour rules to `alert_rule` | Isa (Person 7) | `e6e7da4` / `0b3663f`, `9c31ca5` (5 Dec) |
| T-13 decision B (vibration keeps `VIB_BASELINE_30`, the extension adds only the 3 uncovered sensors); restoration of the UI on main | Sanjay | `9df9eda`, `dc8066b` (6 Dec) |

The conflicts came from **integration**, not from either detection method. They first appeared in the merge `c5ceda8` (5 Dec) and reached main with pull requests #5 and #6 (6 Dec). Person 7's `rules.py` placed 24-hour rules in the table that the trigger reads for every reading, and Rayan's check-in had been written for a database without any other writer of `alert`.

## 3. The original conflicts

Reproduced on a disposable copy of the extended application's database. The genuine readings of 24–31 March 2015 were replayed through the trigger as `ingest.py --with-alert-triggers` does (see section 12). All code was unchanged at that point.

**Conflict 1: the check-in closes and adopts the trigger's alerts.**
* Where: `predictive.generate`. `older_open` selected every open or acknowledged alert, with no origin filter. Each one that was not "firing" by the 24-hour rule was set to `dismissed` ("back to normal"), and each one with a later replacement of the component was set to `resolved`.
* The "already known" check matched any active alert of the same machine and rule.
* `predictive.daily_report` listed every alert as a technician task.
* Measured: 286 dismissed, 39 resolved, 13 adopted, 0 check-in tasks created, 389 trigger alerts shown as tasks.

**Conflict 2: the trigger applies 24-hour rules to single readings.**
* Where: the trigger's `FROM alert_rule ar WHERE ar.is_active = 1`, which is every active rule.
* `industrial/rules.py` had inserted `VOLT_DRIFT`, `ROTATE_DROP` and `PRESSURE_DRIFT` as `baseline_deviation` rows.
* Measured: 100 alerts per rule (every machine) within one week, because a single reading 8 % above its 7-day mean is ordinary noise.

**Conflict 3: there was no lifecycle for trigger alerts.**
* The only writers of `alert.status` were the check-in's automatic closure (conflict 1) and the technician's tick, which was meant for check-in tasks.
* No requirement, backlog card or route defined who closes an alert that a reading opened.
* After the check-in, 93 trigger alerts were still open, with no defined way to close them.

## 4. Original architecture

* Readings arrive through `INSERT INTO telemetry`, which fires `trg_telemetry_check_alert_rules`. The trigger evaluates every active rule against that reading. For `absolute_threshold` it uses the value itself. For `baseline_deviation` it uses 100 × (reading − mean of the machine's readings in [ts − 7 days, ts)) / mean. It then runs `INSERT OR IGNORE INTO alert`, storing `telemetry_id`.
* At 06:00, `predictive.detect` evaluates every active `baseline_deviation` rule on the 24-hour average against the 7 days before it. Machines with a replacement in the last 7 days are skipped. `predictive.generate` records the findings and closes or adopts every older active alert.
* Both systems write to the same `alert` table under one constraint, `ux_alert_one_active_per_rule`: at most one open or acknowledged alert per machine and rule.

## 5. New architecture

```
                 ┌───────────────── alert_rule (evaluation_mode) ─────────────────┐
 INSERT reading ─► trigger (T-15): rules 'reading' + 'both' ─► alert, telemetry_id = reading ─► IMMEDIATE alert
 06:00 check-in ─► predictive.detect: rules 'daily_average' + 'both' ─► alert, telemetry_id = NULL ─► CHECK-IN task
                                                                    │
           immediate alerts: administrator acknowledges / resolves / dismisses (reason) in Recorded alerts
           check-in tasks:   Record tasks closes its own (repaired / back to normal); technician ticks
                                                                    │
                             one interface: Predictive maintenance, machine page, overview, work orders
```

## 6. Exact rule ownership

| Rule | rule_type | Threshold | evaluation_mode | Evaluated by | Calculation |
|---|---|---|---|---|---|
| `VIB_HIGH_ABS` | absolute | vibration > 55 | `reading` | trigger | each inserted reading against 55 |
| `VOLT_HIGH_ABS` | absolute | voltage > 220 | `reading` | trigger | each inserted reading against 220 |
| `PRESSURE_LOW_ABS` | absolute | pressure < 65 | `reading` | trigger | each inserted reading against 65 |
| `VIB_BASELINE_30` | baseline | > +30 % | `both` | trigger **and** check-in | trigger: the reading against its preceding 7-day mean. Check-in: the 24 h average against the 7 days before |
| `VOLT_DRIFT` | baseline | ≥ +8 % | `daily_average` | check-in | 24 h average against the 7-day baseline |
| `ROTATE_DROP` | baseline | ≤ −10 % | `daily_average` | check-in | as above |
| `PRESSURE_DRIFT` | baseline | ≥ +15 % | `daily_average` | check-in | as above |
| `VIBRATION_DRIFT` (if present, inactive under T-13 B) | baseline | ≥ +15 % | `daily_average` | check-in when active | as above |

**Why `VIB_BASELINE_30` is `both`, and not silently reassigned:**
* `schema.sql` documents that the trigger evaluates `baseline_deviation` rules per reading, and Aron seeded `VIB_BASELINE_30` together with that trigger.
* The group's T-13 decision (6 Dec, `9df9eda`) made it the check-in's vibration rule.
* Both uses are therefore official, and the column records exactly that.
* Section 22 lists the options the group may prefer instead.

The interface does not hard-code this table. `GET /api/alert-rules` reports what actually applies in the served database: the column plus the installed trigger text. On a database without migration 007 it says "Rules are not classified ... the trigger applies EVERY active rule".

## 7. Evaluation methods (unchanged)

* **Trigger:** schema.sql's SQL, verbatim, with one added line, `AND ar.evaluation_mode IN ('reading', 'both')`.
* **Check-in:** `predictive.FEATURES_SQL`. The recent window is ts in (06:00 − 24 h, 06:00]. The baseline is ts in (06:00 − 8 days, 06:00 − 24 h]. Only readings up to the morning are used. The maintenance suppression and error matching are unchanged.

## 8. Alert ownership mechanism

The `alert.telemetry_id` column is used, with no new column:

* The trigger always stores `NEW.telemetry_id`. The composite foreign key `(telemetry_id, machine_id)` guarantees it is a real reading of the same machine.
* `predictive.generate` always inserts `telemetry_id = NULL`.
* No other code inserts alerts (`app.py --reset-alerts` only deletes; Aron's demo inserts readings).

So `telemetry_id IS NOT NULL` means an immediate alert, and NULL means a check-in task. The value is stored in the row, so it survives persistence and restarts (tested). It is enforced in the backend queries, not by a visual label:
* `generate`: `older_open` and "already known" are restricted to `telemetry_id IS NULL`.
* `daily_report`, the check-in preview, and the check-in task lookup in `thresholds._task` use the same restriction.
* The technician's tick (`/api/tasks/<id>/inspected`) refuses immediate alerts with HTTP 409.
* The new status route refuses check-in tasks.

Note for the group: `schema.sql` describes `telemetry_id` as "NULL for derived/baseline alerts". The trigger stores the reading for its baseline alerts too, so the comment is not exact. The ownership rule above holds either way.

## 9. Duplicate prevention

* `ux_alert_one_active_per_rule` is **unchanged** and still prevents identical open alerts. 24 consecutive readings at 230 V open exactly one `VOLT_HIGH_ABS` alert (tested). Running Record tasks twice creates nothing the second time (tested).
* Different rules never collide. An immediate `VOLT_HIGH_ABS` and a check-in `VOLT_DRIFT` coexist on the same machine (scenario 4).
* Only the shared rule `VIB_BASELINE_30` can collide, because the index allows one active alert per machine and rule, whatever the source.
  * If the trigger's alert holds the slot, the check-in records nothing for that finding and counts it as `held_by_immediate_alert`.
  * The check-in page names the finding ("1 finding held by an immediate alert ... machine 17 VIB_BASELINE_30 +31.9 %").
  * The constraint was **not** weakened. See section 22 for the options.

## 10. Alert lifecycle

Statuses, CHECK constraints and the unique index are the team's and are unchanged.

| System | open → acknowledged | → resolved | → dismissed | Automatic closure |
|---|---|---|---|---|
| Check-in task (`telemetry_id` NULL) | not used | technician ticks (`acknowledged_ts = closed_ts`), or automatic when the component is replaced | automatic when the 24 h average is back to normal | yes, Rayan's rules, unchanged, for its own tasks only |
| Immediate alert (`telemetry_id` set) | administrator | administrator, after investigating and correcting | administrator, **reason required** (5–250 characters) | **none** (local proposal) |

Rules of `POST /api/alerts/<id>/status` (`industrial/alert_lifecycle.py`, admin-only, with CSRF token and same-origin checks, audited):
* The time ("data time") must lie inside the sensor-data period, the same rule as work orders.
* It must not be earlier than the alert, nor earlier than its acknowledgement.
* `resolved` and `dismissed` are final, so a new breach opens a new alert.
* The update is guarded by the current status, so it is safe against parallel changes.

The `alert` table has no column for a reason, so the dismissal reason is stored in the administrator audit log (`alert_status_changed`, `before -> after at <time>; reason: ...`).

Recovery: the register shows, read-only, the machine's latest reading of that sensor and whether it is back inside the rule. Example: machine 14, "latest Voltage reading 2015-03-31 06:00:00 = 145.56, 110 reading(s) since the alert. The latest reading is back inside the rule. This is evidence of recovery only". No automatic recovery threshold was introduced.

## 11. Changes, file by file, and why

**Database (migration 007, extended application's database only):**
* `MachineX-schema/migrations/007_alert_evaluation_mode.sql` (new):
  * `ALTER TABLE alert_rule ADD COLUMN evaluation_mode TEXT NOT NULL DEFAULT 'both' CHECK (...)`.
  * Two UPDATEs classify the rules.
  * Aron's trigger, verbatim, plus the 007 line.
  * The default `both` keeps the old behaviour for any rule inserted by code that does not know the column.
* `UI/backend/industrial/migrate.py`: `--v7` and `--v7-rollback`.
  * The trigger is replaced only if it is identical to `schema.sql`'s, and never installed where it is absent. A modified trigger is refused.
  * Every other table is fingerprinted (SHA-256) before and after. `alert_rule` is compared on its original columns.
  * `integrity_check` and `foreign_key_check` are run.
  * The rollback restores `schema.sql`'s trigger byte for byte, drops the column, and sets user_version back to 6.
* `schema.sql`, `seed.sql`, `ingest.py`, `queries.sql`, `work_orders.sql` and `demo_alerts_ui.py` are **unchanged**. The team's Datasette database has only Aron's four rules, so it never had conflict 2.

**`UI/backend/predictive.py` (Rayan), +36/−7 lines. Mathematics unchanged:**
* `checkin_rule_filter` + `detect`: read only `daily_average`/`both` rules where the column exists (otherwise as before).
* `generate`: `older_open` and "already known" only for its own alerts. New counter `held_by_immediate_alert`.
* `daily_report`: only its own alerts are tasks.

**`UI/backend/industrial/rules.py` (Person 7), the cause of conflict 2:**
* New rows get `daily_average`.
* `classify_rules()` repairs rows inserted with the default, for example by `predictive.ensure_rules` on an empty table.
* `team_baseline_metrics` counts only rules the check-in actually evaluates.

**`UI/backend/app.py`:**
* The check-in preview follows the same ownership rules and lists held findings and active immediate alerts.
* The machine summary splits active alerts into immediate and check-in.
* The tick refuses immediate alerts.
* Audit entries for status changes (with the reason).
* Start-up classifies rules after 007, and warns when 007 is missing but the trigger would apply 24-hour rules.

**Other backend files:**
* `UI/backend/industrial/alert_lifecycle.py` (new): the status route above.
* `UI/backend/industrial/routes.py`: the route.
* `UI/backend/industrial/alerts.py`:
  * The real evaluator per rule, from the column and the installed trigger, plus the calculation text.
  * `system`, `managed_by` and read-only `recovery` for each alert.
  * The classification note.
* `UI/backend/industrial/analytics.py`: the overview KPI is split into `open_immediate_alerts` + `open_checkin_tasks`, with each row counted once. The machine table has `open_immediate_alerts`.
* `UI/backend/industrial/thresholds.py`: the "recorded check-in task" of a sensor is only a check-in alert.

**Frontend:**
* `js/alerts.js`:
  * Labels: "Immediate · database trigger" and "Predictive · daily check-in".
  * Manage controls (data time, Acknowledge, Resolve, Reason, Dismiss). Public visitors see them disabled. Errors appear inline, never in a dialog.
  * Recovery evidence, and the evaluator, mode and calculation in Rules in force.
* `js/tasks.js`: the coexistence note on the check-in, and a precise message after Record tasks.
* `js/views/predictive.js`: explanation of the two systems, an "Immediate alerts active" KPI, and panel texts.
* `js/views/machine.js`: the "two separate assessments" explanation.
* `js/views/overview.js`: the KPI split.
* `app.css`: styles for the controls.

**Tests, tools and documentation:**
* `UI/backend/tests/test_alert_coexistence.py` (new, 28 tests).
* `UI/backend/tests/test_alerts.py`: two tests from the first integration were changed **because the behaviour was intentionally changed**, and their docstrings say so:
  * the check-in's task list no longer contains trigger alerts;
  * the only write route on alerts is the status route.
* `tools/demo/coexistence_demo_db.py` (new): builds the demonstration database (section 12).
* `docs/industrial-intelligence/api.md`: the new route.
* `docs/ALERT-INTEGRATION-REPORT.md`: a follow-up note and an attribution correction.

## 12. Demonstration data: honest, not invented

`tools/demo/coexistence_demo_db.py --source <extended app database v6> --out <new file>`:
1. Copies the source with SQLite's online backup. The source is opened read-only, and the output must not exist yet.
2. Applies migration 007 to the copy.
3. Replays the **genuine** readings of 24–31 March 2015 (16,800 rows) through the trigger. Each row is deleted and inserted again, unchanged and with the same `telemetry_id`, in time order. This is exactly what `ingest.py --with-alert-triggers` does for the whole history ("the trigger was live during that week").
4. Verifies that the telemetry table is identical afterwards (876,100 rows; SHA-256 equal) and that `integrity_check` is ok.

No reading was invented or changed, and no alert was written by the script.

**Why not the four synthetic readings 200/235/218/230?** Rayan's check-in only evaluates mornings up to 2016-01-01, inside the dataset. Synthetic readings would have to be placed inside the genuine history, which is not allowed, or after it, where the check-in cannot see them. The simplified voltage-200 scenarios are therefore exercised in the automated tests (section 14), with real 24-hour and 7-day windows. The browser demonstration uses genuine machines that show the same four situations.

| Scenario (morning 2015-03-31) | Machine | Immediate system | Predictive system |
|---|---|---|---|
| 1 no problems | 20 Test Bench 1, Gütersloh | no alert | no drift |
| 2 immediate only | 14 Hydraulic Fixture 4, Düsseldorf | `VOLT_HIGH_ABS` 222.06 V (26 Mar 16:00) | voltage −3.0 %, no drift |
| 3 drift only | 11 Test Bench 1, Düsseldorf | no voltage alert (highest 212.1 V) | `VOLT_DRIFT` +9.6 % |
| 4 both | 91 Line Station 8, Cologne | `VOLT_HIGH_ABS` 224.14 V (30 Mar 05:00) | `VOLT_DRIFT` +11.5 % |
| 5 repeated abnormal | 14 and 91 | two readings > 220 V each, one alert each | — |
| 7 recent maintenance | 5 Hydraulic Fixture 2, Düsseldorf | `VIB_HIGH_ABS`, `VIB_BASELINE_30` stay | skipped (replacement within 7 days) |
| shared rule held | 17 Machining Centre 3, Gütersloh | `VIB_BASELINE_30` per reading | +31.9 % finding held, named on the check-in |

## 13. Before and after

| Behaviour | Before | After |
|---|---|---|
| 218 V for 24 h on a 200 V baseline | trigger: `VOLT_DRIFT` from the first reading; check-in: `VOLT_DRIFT` | trigger: nothing (218 ≤ 220); check-in: `VOLT_DRIFT` +9 % |
| One 235 V spike, otherwise 200 V | trigger alert, dismissed by the next Record tasks | trigger alert stays open until an administrator acts; recovery shown |
| Record tasks on 2015-03-31 (genuine week) | created 0, adopted 13, closed 325 trigger alerts | created 12, closed 0, held 1, immediate alerts unchanged |
| Check-in task list | 389 tasks, all trigger alerts, with "change %" showing raw volts | 12 tasks, only the check-in's own |
| Overview "Recorded open alerts" | one mixed number | 118 = immediate 118 + check-in 0 (before Record tasks) |
| Closing a trigger alert | undefined | Acknowledge / Resolve / Dismiss (reason), audited |

## 14. Test results

Before every run, private copies were set explicitly (`MACHINEX_DEV_DB`), and the demonstration copies were used for the HTTP and browser runs. The development databases of earlier local installations were not used. Hashes of the source databases were checked before and after.

| Suite | Before this change | After |
|---|---|---|
| Team suite (`MachineX-schema/tests`), includes Aron's trigger tests | 149 OK | **149 OK** |
| Extended backend (`UI/backend/tests`) | 202, 1 failure, 1 skip | **230**, 1 failure, 1 skip |
| of which the alert tests (`test_alerts.py` + `test_alert_coexistence.py`) | 30 OK | **58 OK** |
| Browser end-to-end (`tools/e2e/test_e2e.py`, Playwright, Chrome) | 15, `test_11` fails | **15, `test_11` fails** (same) |

Both remaining failures exist on the unchanged base as well:
* `test_schema_version_and_integrity` expects schema 5, and the test database copy is 6;
* `test_11_approved_names_on_screen`.

New regression tests (`test_alert_coexistence.py`). The 15 requirements of the brief, in its numbering:
1. Immediate rules are evaluated only by the trigger.
2. Drift rules are evaluated only by the check-in, and the trigger text has the 007 filter.
3. The check-in never closes an immediate alert.
4. No adoption: for the shared rule, the finding is held, the alert is unchanged and absent from the tasks, and it is listed in the preview.
5. No duplicate active alert.
6. Both kinds coexist on one machine.
7. Ownership survives reconnection.
8. The lifecycle (every refusal) and the team's CHECK constraints.
9. No future readings are used.
10. GET routes never change the file.
11. Thresholds are unchanged.
12. Fresh database, plus classification of rows inserted without a mode.
13. Migration of an existing database, the rollback (trigger byte-identical, alerts identical), re-migration, and refusal of a modified trigger.
14. The public cannot change an alert (401).
15. An administrator can, with audit and reason; a wrong CSRF token gets 403.

Also covered:
* Scenarios 1–7 with a 200 V baseline.
* The tick refusing immediate alerts.
* The rules API reporting the real evaluator.
* Behaviour without 007: the trigger still applies the 24-hour rules, and the API says "not classified".

## 15. Public-reader browser test

Headless Chrome with a clean profile, against the demonstration copy on port 8013:
* **Routes:** 21 routes visited, including overview, reports, factory map, floor plan, 3D factory, network, sensors, predictive, lifecycle, risk, planning, OEE (simulation), scenarios, database, work orders and machine pages.
* **Network:** no external request. One aborted request on `#/network` was seen in one of the two runs; the end-to-end route test passed for every route.
* **Overview:** "Recorded open alerts 118 · immediate 118 · check-in 0 · backlog > 1 day: 102".
* **Predictive:**
  * "12 new tasks found by the 06:00 predictive check".
  * "118 immediate alerts from the database trigger are active. Record tasks does not close or adopt them".
  * The held finding for machine 17.
  * Record tasks is disabled for the public.
* **Rules in force:** each rule with its system, mode and calculation.
* **Register filters:** immediate only = 118; check-in only = 0.
* **Machine pages for every scenario:** the operating ranges (historical trend) above the register (immediate alerts), with the explanation. On machines 14 and 91 the evidence shows the triggering reading and recovery evidence, and all three manage buttons are disabled.
* **Crafted public POSTs:** status change → 401, Record tasks → 401.
* **Database:** SHA-256 identical before and after.

## 16. Administrator browser test

Separate copy on port 8014, with a throwaway test administrator in a temporary authentication database. Every step was checked in the database:

| Step | Result in the database |
|---|---|
| Sign in through the dialog | Administrator mode shown |
| Record tasks | 12 check-in tasks created; 118 immediate alerts unchanged |
| Machine 14 · Acknowledge (prefilled 2015-03-31 06:00:00) | `acknowledged`, `acknowledged_ts` set |
| Resolve at 05:00 (before the acknowledgement) | refused inline: "is before the alert was acknowledged"; nothing saved |
| Resolve at 09:00 | `resolved`, `closed_ts 2015-03-31 09:00:00` |
| Machine 12 · Dismiss without reason | refused inline: "A dismissal needs a reason of 5 to 250 characters" |
| Dismiss with reason | `dismissed`; reason in the audit log |
| Status route on a check-in task (machine 11) | 400 "is a daily check-in task. It is managed in Factory check-in"; task unchanged |
| Record tasks again | immediate alerts unchanged (also the resolved and dismissed ones) |
| Work order from machine 91's immediate alert | created (`request_source = alert`, `alert_id` = the trigger alert); illegal requested → closed refused by Person 5's trigger; planned → in progress → done → closed accepted; alert itself unchanged |
| Sign out | administrator mode gone; manage buttons disabled again |

## 17. Regression of the complete project

* **Official P7 interface:** `uv run python serve.py --open` started on 127.0.0.1:8001.
  * Q1 (2015-03-31 06:00, all plants): 10 rows, Machining Centre 3 (#17) first.
  * Q2 (machine 17): 172 rows.
  * Q7 (machine 17): 3 technicians.
  * Invalid date, unknown machine and unknown machine for Q7 each show a clear message.
  * A public write attempt is refused (405).
  * The team database file is unchanged (SHA-256).
* Datasette's files and `work_orders.sql` are untouched by this change. The work-order workflow of the extended interface (section 16) and the end-to-end suite passed. These cover the management dashboard, reports, factory map, check-in, explorer, sensor charts, thresholds, lifecycle, risk, planning, supply network, 2D/3D, OEE, simulation and database analytics.
* Floor and 3D colours are **unchanged**. They come from the historical rule model (`network.py` / `risk.py`, the 24-hour average), not from the `alert` table, so 2D and 3D still agree.

## 18. Features preserved

* Rayan's calculation, error matching, inspection vs maintenance, maintenance suppression, automatic closure (repaired / back to normal), tick and untick, and the D-09 lock guard.
* Aron's trigger SQL, the 3 absolute and 1 baseline thresholds, `INSERT OR IGNORE` duplicate prevention, the optional trigger during ingest, and his demo script.
* The Record tasks button (explicit, admin-only), the threshold visualisation and the alert register.
* The Q7 rule, the work-order status trigger, bound parameters, CSRF and Origin checks, the CSP, and read-only GET connections.

## 19. Remaining limitations

* Shared rule `VIB_BASELINE_30`: while the trigger's alert is active, the check-in cannot record its own alert for the same machine (held finding, section 9).
* Immediate alerts are only closed by hand. In a live deployment the list grows until someone resolves or dismisses alerts.
* `VIB_BASELINE_30` per reading is sensitive. In the genuine week it opened alerts on 73 of 100 machines. The threshold was not changed.
* The dismissal reason lives in the audit log (in the authentication database), not in the `alert` row.
* Migration 007 is for the extended application's database. A database built from the team's `schema.sql` has no column until 007 is applied. The application then behaves as before and shows a warning at start-up.
* The browser demonstration uses genuine machines, not the round 200 V numbers (section 12).

## 20. Decisions requiring group approval

1. Adopt the `evaluation_mode` column (migration 007), or put it into `schema.sql` so that fresh team databases are classified from the start.
2. The shared rule `VIB_BASELINE_30`. Options:
   * (A) keep it shared and show held findings (implemented);
   * (B) split it into a per-reading rule and a check-in rule, for example a second row with the same +30 %;
   * (C) make the unique index source-aware, `(machine_id, alert_rule_id, telemetry_id IS NULL)`. This keeps duplicate prevention inside each system, but changes Aron's constraint.
3. The immediate-alert lifecycle: manual acknowledge, resolve and dismiss, as proposed, versus any automatic recovery policy.
4. Whether a replacement of the matching component should also resolve immediate alerts. Today it does not.
5. Whether an unresolved immediate alert should change the 2D/3D colour or only show a marker. Today the colours are unchanged.
6. Whether the per-reading `VIB_BASELINE_30` stays active.
7. Correct the `telemetry_id` comment in `schema.sql`.

## 21. Local startup

From the project folder (exact local paths are in the reviewer's private notes, not in this repository):

```
python tools/demo/coexistence_demo_db.py --source <extended app database, schema v6> --out <demo database>
uv run --project MachineX-schema python UI/backend/app.py --port 8013 --db <demo database> --auth-db <auth database>
uv run --project MachineX-schema python UI/backend/admin_cli.py --auth-db <auth database> set-password <your username>
```

Open `http://127.0.0.1:8013/#/predictive`. To apply or undo 007 on another copy, use `python UI/backend/industrial/migrate.py --db <copy> --v7` (or `--v7-rollback`).

## 22. Demonstration click path (about 6 minutes)

1. **Management overview:** "Recorded open alerts 118 · immediate 118 · check-in 0". Two systems, counted separately.
2. **Predictive maintenance** (date 31/03/2015): read the two-systems paragraph. KPIs: 12 findings at 06:00, 118 immediate alerts. The coexistence note names machine 17's held finding.
3. **Rules in force:** absolute rules → "Immediate · trigger, each new reading"; `VOLT_DRIFT` etc. → "Predictive · check-in, 24 h average"; `VIB_BASELINE_30` → both, with its calculation for each.
4. **Machine 20:** nothing in either system (scenario 1).
5. **Machine 14:** voltage trend normal (−3 %); immediate alert 222.06 V; Evidence → recovery evidence "back inside the rule ... stays open" (scenario 2).
6. **Machine 11:** voltage trend +9.6 % → inspection; no voltage alert (scenario 3).
7. **Machine 91:** voltage trend +11.5 % **and** immediate alert 224.14 V: both true at once (scenario 4).
8. **Admin Login**, back to Predictive maintenance → **Record tasks**. The message says "12 new ... Immediate alerts were not changed". The register still shows 118 immediate alerts (item 5 of the demonstration).
9. **Machine 14 → Evidence → Acknowledge**, then **Resolve** (item 6). Try **Dismiss** without a reason on another alert to show the refusal.
10. **Work orders → new** for machine 91: choose the immediate alert, then move requested → planned → in progress → done → closed (item 7).
11. **Log out:** every control is disabled again.

To repeat the demonstration, stop the server and copy the clean demonstration file over the demo database (private notes).

## 23. Simple explanation (for anyone)

Imagine a machine whose voltage is normally **200**.

* **Aron's system is a smoke alarm.** It looks at every single reading the moment it arrives. If one reading goes above **220**, it rings straight away.
* **Rayan's system is a doctor's check-up.** Every morning at 6 it calculates the average of the last 24 hours and compares it with the normal level of the previous week. If the average is **8 % higher** (200 × 1.08 = **216**), the machine is slowly wearing out and needs an inspection.

So:

| Readings | Average | Smoke alarm (> 220) | Check-up (average ≥ 216) |
|---|---|---|---|
| 200, 200, 200, 200 | 200 | quiet | healthy |
| 200, **235**, 200, 200 | 208.75 | **rings** (235 > 220) | healthy (208.75 < 216) |
| 218, 218, 218, 218 | 218 | quiet (218 < 220) | **wear** (218 ≥ 216) |
| 230, 230, 230, 230 | 230 | **rings** | **wear** |

The two answers can differ without contradicting each other, because they answer different questions: "is something wrong right now?" and "is the machine slowly getting worse?" One spike does not make a bad trend, and a slow trend does not need one extreme reading.

Before this change, the doctor sometimes switched off the smoke alarm ("the average is fine, so close it"), and the smoke alarm used the doctor's 8 % rule on single readings. Now each system judges with its own rule and looks after only its own alerts, and both are shown on the same screen.

## 24. Message for the group

> Hi all. Instead of choosing between Aron's and Rayan's alert systems, I prepared a local version that keeps both. Aron's trigger checks every single reading against the absolute limits (immediate alerts). Rayan's check-in compares the 24-hour average with the 7-day baseline (gradual wear). I changed no thresholds or calculations. The changes are three:
>
> * each rule is now labelled with the system that evaluates it;
> * each system only closes or adopts its own alerts;
> * an administrator can acknowledge or resolve an immediate alert.
>
> On the real data of the last week of March, Record tasks no longer closes Aron's alerts (it closed 325 before), and the trigger no longer turns Rayan's 24-hour rules into 300 single-reading alerts. Everything is on a local branch. Nothing is pushed or merged. The report is `docs/ALERT-SYSTEM-COEXISTENCE-REPORT.md`, and section 20 lists the decisions I need from you, especially on the shared rule `VIB_BASELINE_30`. I can demo it whenever suits you.

## 25. GitHub, Azure and data

* **Git:** no commit was made, nothing was pushed, no remote branch or pull request was created or changed, and `main` is untouched (local `main` = `origin/main` = `bbba561`). The branch has no upstream. All changes are uncommitted in the working tree, and a snapshot of the earlier uncommitted work was saved before this change.
* **Trello:** nothing changed.
* **Azure, the virtual machine and other hosted applications:** nothing changed or deployed.
* **Databases:**
  * The original historical dataset and the team database (`MachineX-schema/machinex.db`) are unchanged; this was verified by hash.
  * Migration 007 and every test ran on disposable copies.
  * The development databases of earlier local MachineX installations were not opened.
