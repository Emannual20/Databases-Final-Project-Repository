# MachineX: integration of the automatic telemetry alerts (T-13, T-15) into the interface

Branch `feature/alert-trigger-interface-integration`, based on `main` at `bbba561` (merge of pull request #10). Local only: nothing has been pushed, merged or deployed.

Prepared by Person 7 (interface owner, Pod C lead) for review by the group.

> **Follow-up:** the three conflicts in section 13 and the group decisions in section 24 are addressed by a local proposal in
> [ALERT-SYSTEM-COEXISTENCE-REPORT.md](ALERT-SYSTEM-COEXISTENCE-REPORT.md). Where the two reports differ, the follow-up describes the
> current state of this branch (for example, the daily check-in no longer lists trigger alerts as its tasks, and `predictive.py`
> now has small ownership changes). Correction to this report: the extension's 24-hour rules were added to `alert_rule` by
> Person 7's `industrial/rules.py` (commit `9c31ca5`, changed by `9df9eda`), which is what let the trigger apply them to single readings.

---

## 1. Executive summary

Person 5 (Aron) delivered T-13 (the `alert_rule` seed rows) and T-15 (the trigger `trg_telemetry_check_alert_rules`, which opens an alert when a new telemetry reading breaches a rule). Both are in `schema.sql` / `seed.sql`, tested, and present in every database the interface uses.

The audit found the database work complete but **invisible in the interface**:

* The extended interface never inserts telemetry, and `ingest.py` switches the trigger off while it loads the 2015 history. So the trigger has opened **0 alerts** in every database built the normal way.
* The three absolute rules (`VIB_HIGH_ABS`, `VOLT_HIGH_ABS`, `PRESSURE_LOW_ABS`) were not shown anywhere in the interface.
* There was no list of the rows in the `alert` table, so an alert opened by the trigger could not be seen, explained or traced to its reading. You could only see it as an untyped "task" in the daily check-in.

Classification: **B, partially integrated**, with **D-type group decisions** still open (section 24).

What was added, inside the existing MachineX Industrial Intelligence interface (no separate application):

* a read-only **alert register** that shows who opened each alert (the database trigger or the daily check-in), the rule, the reading and, for baseline rules, the 7-day baseline the trigger used. It appears on *Predictive maintenance* and on each *machine page*.
* a complete **Rules in force** table: every `alert_rule` row, and which evaluator applies it.
* trigger alerts are labelled as such on check-in task cards and in the work-order form.
* two read-only endpoints, `GET /api/alerts` and `GET /api/alert-rules`.
* a **demonstration database builder** (`tools/demo/alert_demo_db.py`). It copies the database and inserts four labelled readings dated after the 2015 history. The real trigger then opens real alerts.

Rayan's predictive algorithm (`predictive.py`), the schema, the seeds, `ingest.py`, Aron's demo, the shared SQL files, the floor/3D colours and the ten official query forms are **unchanged**.

Tests:

* team suite: 149/149 before and after.
* interface backend: 172 tests before, 202 after (30 new). The only failure is the same environment-dependent one as before the change.
* browser suite: 15 tests, with the same single pre-existing failure before and after.
* P7 Datasette regression: all checks pass.

## 2. GitHub record (read-only inspection)

Repository: `https://github.com/Emannual20/Databases-Final-Project-Repository`

| Item | Author, date | Link | Content relevant to the interface |
|---|---|---|---|
| Commit `76253f0` "Add alert rule seeds and live telemetry alert trigger (T-13, T-15)" | Aron Grudaj, 4 Dec 2026 22:08 | `.../commit/76253f0b2819e50bc20b23fd87eee6e89d5bc156` | Commit message: *"To preview how the rules and triggers work, run python3 MachineX-schema/demo_alerts_ui.py (this is an illustrative demo script to show the queries and output, not the final UI)."* 0 commit comments. |
| Commit `ea60662` "Enforce work-order status transitions via trigger (T-14)" | Aron Grudaj, 4 Dec 2026 22:24 | `.../commit/ea60662` | T-14 trigger; used by the work-order forms. |
| Pull request #5 "Integration" | yajnas-crpto, merged | `.../pull/5` | Description: *"contribution of all teamates merged to main"*. It contains `76253f0` and `ea60662`. No reviews and no review comments. |
| Pull request #7 "T-15: restore demo_alerts_ui.py, live demo of the alert and work-order triggers" | Aron Grudaj, merged 6 Dec 2026 21:00 | `.../pull/7` | One commit (`fdbd5bb`), no description beyond the title, no comments, 1 participant. |
| Commit `9df9eda` "T-13: one baseline rule per sensor in the UI, the team's rule wins" | Sanjay Maheshwari, 6 Dec 2026 20:26 | `.../commit/9df9eda` | Records the team decision of 6 Dec (option B): vibration keeps `VIB_BASELINE_30`, and the extension adds only `VOLT_DRIFT`, `ROTATE_DROP` and `PRESSURE_DRIFT`. |

The brief referred to "PR #5" for Aron's work. Aron's commits reached `main` through #5, the integration pull request opened by another member. Aron's own pull request is #7.

Trello was not opened. The GitHub record, `docs/backlog.md`, `docs/requirements.md`, `docs/team.md` and the scrum notes were enough to establish the responsibilities. No Trello card or comment was changed.

## 3. Aron's request to P7

**No explicit request to Person 7 was found.** There is no comment, issue, review or pull-request text addressed to the interface owner.

The only interface-related statement is the commit message above: the demo script is "not the final UI". That implies that a final interface for the alerts belongs elsewhere. The project documents place it with Person 7:

* `docs/team.md`, row 7: Interface owner: `serve.py` (Datasette canned queries), the work-order form.
* `docs/case-brief.md`, step 3 "Act": *"A breach opens an alert; the planner turns it into a work order for a technician who covers that plant (Q7)."*
* `docs/requirements.md`, row 7: Q1 from the browser, work orders created, moved and closed there, clear messages for bad input.

| Requirement | Owner | Implemented before this branch? | Integration needed? |
|---|---|---|---|
| Rules as data (T-13) | Person 5 | yes (`seed.sql`) | Show all rules in the interface: **yes**, the absolute rules were missing |
| Breach opens one alert, no duplicates (T-15) | Person 5 | yes (`schema.sql`) | Make trigger alerts visible and traceable: **yes** |
| Alert → work order (case brief step 3) | Person 7 | yes, in Datasette and in the extended interface (`alert_id` in the form) | Label trigger alerts in the form: small |
| Illegal work-order moves refused (T-14) | Person 5 / Person 7 | yes | no (regression only) |

## 4. T-13: the alert rules

`seed.sql` inserts four rows into `alert_rule`:

| Code | Sensor | Type | Condition | Severity |
|---|---|---|---|---|
| `VIB_HIGH_ABS` | vibration | absolute_threshold | reading > 55 | critical |
| `VOLT_HIGH_ABS` | volt | absolute_threshold | reading > 220 | warning |
| `PRESSURE_LOW_ABS` | pressure | absolute_threshold | reading < 65 | warning |
| `VIB_BASELINE_30` | vibration | baseline_deviation | more than +30 % above the 7-day baseline | critical |

The extended interface's migration adds `VOLT_DRIFT` (≥ +8 %), `ROTATE_DROP` (≤ −10 %) and `PRESSURE_DRIFT` (≥ +15 %) for the sensors that no team rule covers (team decision of 6 Dec).

## 5. T-15: the trigger

`trg_telemetry_check_alert_rules` runs **AFTER INSERT ON telemetry**. For every new reading, it checks every active rule for that reading's sensor. On a breach it inserts an `alert` row with `status = 'open'`, the `telemetry_id` of the reading, the observed value and a message.

`INSERT OR IGNORE`, together with the partial unique index `ux_alert_one_active_per_rule (machine_id, alert_rule_id) WHERE status IN ('open','acknowledged')`, allows at most **one active alert per machine and rule**. A second breach adds nothing until the first alert is resolved or dismissed.

## 6. `demo_alerts_ui.py`

Aron's script is a self-contained terminal demonstration (it was run here in an isolated export, never on a team database):

1. It builds a database from `schema.sql` and `seed.sql`, plus the small fixtures, or uses the raw data if `data/raw` exists.
2. It lists the four rules.
3. It inserts a breaching vibration reading: alert #1 `VIB_HIGH_ABS` 75.
4. It inserts a voltage breach: alert #2 `VOLT_HIGH_ABS` 231.5.
5. It inserts a second vibration breach (79): no new alert (deduplicated).
6. It inserts a low pressure (52): alert #3.
7. It inserts a normal reading (42): no alert.
8. It resolves alert #1. A new vibration breach then opens #4 `VIB_HIGH_ABS` and #5 `VIB_BASELINE_30` (+32.03 %).
9. Work order 1: `requested → closed` is refused, the legal path `requested → planned → in_progress → waiting_parts → in_progress → done` is accepted, `done → requested` is refused, and `done → closed` is accepted.

Findings (demo only; none affect the shared database):

* After a full `ingest.py` run the script stops with `UNIQUE constraint failed` on telemetry, because it reinserts an existing timestamp.
* It changes data through GET links.
* It builds SQL with f-strings. The ids are validated as integers, so this is not exploitable, but it is not the team's bound-parameter style.
* Its "resolve" sets a hard-coded `closed_ts` of `2016-01-01 23:30:00`.

These are reported here, not fixed: the script is Aron's.

## 7. How the trigger evaluates a reading

* **absolute_threshold**: compares the reading itself with the threshold, using the rule's operator (`>`, `>=`, `<`, `<=`).
* **baseline_deviation**: computes `100 × (reading − AVG) / AVG`, where AVG is the mean of the same machine's readings of that sensor in `[ts − 7 days, ts)`. It compares that **percentage** with the threshold. If there are no earlier readings (AVG is NULL) or AVG is 0, the rule is skipped.
* The trigger always stores the `telemetry_id`, even for baseline rules (the schema comment says it should be NULL "for derived/baseline alerts"; the trigger does not follow that comment).
* For a baseline rule the message shows the percentage, e.g. `vibration 84.93 > 30.00`. That reads like a raw value, so the interface labels it as a deviation.

## 8. Relevant tables

`telemetry` (the reading), `alert_rule` (the rules), `alert` (one row per breach: `machine_id`, `alert_rule_id`, `telemetry_id`, `triggered_ts`, `observed_value`, `status`, `closed_ts`, `message`), `work_order` (`alert_id` links a job to the alert that raised it), `maintenance` (used by the check-in, not by the trigger), `machine`, `plant`, `technician`, `technician_coverage` (Q7).

## 9. Alert-rule calculations, worked examples (demonstration database)

* Machine 17, 2016-01-01 08:00, vibration **75.0**:
  * `VIB_HIGH_ABS`: 75.0 > 55 → alert #1 (margin +20.0).
  * `VIB_BASELINE_30`: the 7-day mean before 08:00 is 40.56. Deviation = 100 × (75.0 − 40.56) / 40.56 = **+84.93 %** > 30 % → alert #2. Equivalently, the boundary is 40.56 × 1.30 = 52.72.
* Machine 17, 09:00, vibration 80.0: breaches both rules again. **No new alert**, because #1 and #2 are still open.
* Machine 28 (Frankfurt), 08:00, pressure **55.0** < 65 → alert #3 `PRESSURE_LOW_ABS`.
* The 07:00 reading at the 7-day means opened nothing.

## 10. Alert lifecycle

`open` (by the trigger or the check-in) → `acknowledged` → `resolved` / `dismissed`.

* The trigger only opens alerts. It never closes them, so the first breach stays open until someone closes it.
* The daily check-in (`predictive.generate`) closes its own tasks when the 24-hour average returns to normal, or when the machine was maintained.
* A work order raised from an alert does not change the alert's status. Verified: after work order #1 for alert #1 was closed, alert #1 was still `open`.

## 11. The interface before this branch

* *Predictive maintenance*:
  * the daily check-in (Rayan's algorithm) with recorded tasks per morning;
  * "Rules in force" listing only the baseline rules, and showing `≥` for `VIB_BASELINE_30`, whose operator is `>`.
* *Machine page*: counts of alerts, but no list.
* *Work orders*: the form could already link an alert (`alert #id · timestamp · status`).
* *Management overview*: KPI "Recorded open alerts", described as check-in tasks only.
* No view showed `VIB_HIGH_ABS`, `VOLT_HIGH_ABS` or `PRESSURE_LOW_ABS`, and nothing distinguished trigger alerts from check-in tasks.

## 12. Comparison with Rayan's predictive maintenance logic

| Aspect | T-15 trigger (Aron) | Daily check-in, `predictive.py` (Rayan) |
|---|---|---|
| When | every inserted reading | once per morning at 06:00, when an administrator presses *Record tasks* |
| Compared value | the single reading | the 24-hour average |
| Baseline | readings in the 7 days before the reading | the 7 days before the 24-hour window |
| Rules used | every active rule (absolute and baseline) | baseline rules only |
| Vibration | `VIB_HIGH_ABS` > 55 and `VIB_BASELINE_30` > +30 % | `VIB_BASELINE_30` > +30 % (team decision B; Rayan's original +15 % `VIBRATION_DRIFT` is switched off) |
| Voltage / rotation / pressure | `VOLT_HIGH_ABS` > 220, `PRESSURE_LOW_ABS` < 65, plus the extension rules +8 % / −10 % / +15 % (these sit in `alert_rule`, so the trigger applies them too) | `VOLT_DRIFT` ≥ +8 %, `ROTATE_DROP` ≤ −10 %, `PRESSURE_DRIFT` ≥ +15 % |
| Recently repaired machines | no suppression | skipped if maintained in the last 7 days |
| Minimum data | none (1 earlier reading is enough) | a full 7-day window |
| Closing | never | closes when back to normal or after maintenance |
| `telemetry_id` | always set | NULL |

## 13. Conflicts (reproduced, not resolved)

Each conflict was reproduced on a private copy of the database. None were silently resolved.

* **(a)** The check-in report lists trigger alerts as inspection tasks. Their "change %" is the raw value, e.g. 235.0 for a 235 V reading.
* **(b)** *Record tasks* **auto-dismisses** a `VOLT_HIGH_ABS` trigger alert as "readings back to normal". The alert is closed at the next 06:00, although the check-in never evaluates absolute rules.
* **(c)** *Record tasks* adopts a trigger `VIB_BASELINE_30` alert as its own task (`already_known`).
* **(d)** The extension rules are rows in `alert_rule`, so the trigger applies them to every reading. Over the 2015 history they would breach on:

  | Rule | Readings breached |
  |---|---|
  | `VOLT_DRIFT` | 164,397 |
  | `ROTATE_DROP` | 170,400 |
  | `PRESSURE_DRIFT` | 73,332 |

  The history has 876,100 readings. The team rules would breach on far fewer:

  | Rule | Readings breached | Machines |
  |---|---|---|
  | `VIB_HIGH_ABS` | 6,730 | 100 |
  | `VOLT_HIGH_ABS` | 1,332 | 100 |
  | `PRESSURE_LOW_ABS` | 198 | 87 |
  | `VIB_BASELINE_30` | 13,678 | 100 |
* **(e)** The two `VIB_BASELINE_30` evaluations rarely agree. On 06:00 mornings:

  | Outcome | Mornings |
  |---|---|
  | Both flag | 17 |
  | Trigger only | 578 |
  | Check-in only | 9 |
  | Neither | 35,196 |

  The demo morning itself, machine 17 on 2015-03-31, is "check-in only": the 24-hour average is +31.9 %, the 06:00 reading is not.
* **(f)** The trigger has no minimum sample, no maintenance suppression and no closing.
* **(g)** `ingest.py --with-alert-triggers` takes 240 s instead of 23 s and opens 387 alerts: one per machine and rule (87 for pressure, 100 for each other rule), all open. Some are dated as early as 2015-01-01 07:00.
* **(h)** The trigger's baseline message shows the percentage in the format of a raw value.
* **(i)** Floating point: for `VOLT_DRIFT`, a reading of 183.6 against a baseline of 170 is +7.99999… % and does not fire. 184.0 does.

## 14. Was integration necessary?

Yes, for visibility and traceability. The database part needed no change, and the work-order link already existed. Without the register, an alert opened by T-15 could not be seen, explained or told apart from a check-in task in the interface. The absolute rules did not appear anywhere.

No new evaluation logic was added to the interface. The register only reads what the database recorded, and it never creates alerts.

## 15. Changes implemented

1. **Alert register** (Predictive maintenance → *Recorded alerts*, and Machine page → *Recorded alerts for this machine*).
   * Each alert shows its id, data time, machine, sensor, rule and condition, the observed value, a margin or deviation, severity, status and origin chip, and its linked work orders.
   * Filters: state (active / closed / all), origin (trigger / check-in / both), and *All dates*.
   * Alerts dated after the 2015 history are marked "after the 2015 data".
   * *Evidence* opens the triggering reading (all four sensor values). For baseline alerts it also shows the 7-day window, the number of readings, the mean and the boundary, recomputed with the trigger's own formula.
   * The register respects the global date: with a date selected, it shows only alerts raised up to that morning.
2. **Rules in force**: every `alert_rule` row, with sensor, type, an exact condition (operator from the database), severity, the evaluator(s), the owner (team T-13 or extension) and the number of recorded alerts. Below the table, a note explains the trigger, the check-in and the `ingest.py` switch.
3. **Check-in task cards**: a trigger alert carries the chip "Database trigger (T-15) · rule condition". The per-sensor threshold evidence is attached only to tasks of the check-in's own rule, so a trigger alert is not explained by a calculation that did not create it.
4. **Work-order form**: alert options also show the alert message (shortened, full text as a tooltip).
5. **Overview KPI description**: "Recorded open alerts" now says that it counts both check-in and trigger alerts.
6. **API**: `GET /api/alerts` and `GET /api/alert-rules`, both read-only and public.
7. **Demonstration database builder** `tools/demo/alert_demo_db.py`:
   * it copies a built database through SQLite's backup API, opening the source read-only;
   * it refuses to overwrite a file, and refuses to write to the source;
   * it inserts four readings dated after 2016-01-01 06:00 (after the history), so the installed trigger opens alerts;
   * it verifies that the historical rows are unchanged (sha256), plus `integrity_check` and `foreign_key_check`.

## 16. Files

Created:

* `UI/backend/industrial/alerts.py`: register and rules endpoints (read-only SQL, bound parameters).
* `UI/backend/tests/test_alerts.py`: 30 tests.
* `UI/frontend/js/alerts.js`: register and rules rendering (CSP-safe, no inline handlers).
* `tools/demo/alert_demo_db.py`: demonstration database builder.
* `docs/ALERT-INTEGRATION-REPORT.md`: this report.

Modified:

* `UI/backend/industrial/routes.py`: two GET routes.
* `UI/backend/app.py`: `annotate_evidence` labels the task origin and rule, and attaches threshold evidence only to check-in tasks of that rule.
* `UI/backend/industrial/analytics.py`: KPI description text.
* `UI/frontend/js/views/predictive.js`: full-width Rules in force, Recorded alerts panel.
* `UI/frontend/js/views/machine.js`: alerts section on the Overview tab.
* `UI/frontend/js/tasks.js`: trigger chip on task cards.
* `UI/frontend/js/views/workorders.js`: alert option label.
* `UI/frontend/app.css`: register styles (scrolling table, evidence row).
* `docs/industrial-intelligence/api.md`: the two endpoints.

## 17. Deliberately unchanged

* `predictive.py` (Rayan).
* `schema.sql`, `seed.sql`, `ingest.py`, `demo_alerts_ui.py` (Aron and the team).
* `queries.sql`, `work_orders.sql`, `serve.py`, the Datasette plugin and templates.
* **Floor / 3D colours**: they come from the threshold evaluator for the selected morning. A stale trigger alert must not recolour a machine. Verified: the colours on 2015-03-31, 2015-12-31 and 2016-01-01 are identical with and without the demonstration alerts.
* **Database analytics**: the ten official query forms.
* All other modules: scenarios, OEE, planning, reliability, supply network, reports, the classic list.

## 18. Database integrity

* Demonstration database:
  * `integrity_check` ok, `foreign_key_check` 0 rows;
  * 876,100 historical readings unchanged (sha256 before and after);
  * 4 labelled readings after the history;
  * exactly 3 alerts, all with `telemetry_id`, opened by the trigger. No alert was inserted by the interface or by the builder.
* GET requests open the database read-only. A test checks that the database hash is unchanged after every GET route.
* The team database built by `ingest.py` was not modified (0 work orders, 0 alerts after all tests). The Datasette write tests ran on a separate copy.

## 19. Backend tests

| Suite | Before | After |
|---|---|---|
| Team suite (`MachineX-schema`, `uv run python -m unittest discover -s tests`) | 149 OK | 149 OK |
| Interface backend (`UI/backend/tests`) | 172: 1 failure, 1 skipped | 202: 1 failure, 1 skipped |
| New `test_alerts.py` | n/a | 30 OK |

The single failure is `test_devdb.test_schema_version_and_integrity` (`6 != 5`). It occurs **before and after** the change: the test expects a schema v5 development database, and the copy used is v6.

The development-database tests are environment-dependent. Against a snapshot of an older local development database, three of them fail with identical results on the original commit and on this branch. The cause is that database's contents, not the change.

`test_alerts.py` covers:

* the trigger: boundaries, several sensors, duplicates, reopening after resolve, acknowledged alerts blocking duplicates, missing baseline, unknown machine, no maintenance suppression;
* the extension rules in the trigger, including the floating-point boundary;
* the register: origin, after-history flag, margin, baseline recomputation, `as_of`, machine and plant filters, closed-after state, bad input (400/404), the rules list, the check-in annotation;
* public access: GET never changes the database; public POSTs are refused; no write route touches telemetry or alerts.

## 20. Browser tests

* **Automated end-to-end suite** (15 tests, headless Chrome): 14 pass before and after. `test_11_approved_names_on_screen` fails identically before and after: the page is still "connecting" when the city names are checked.
* **Public visitor**: 14 routes opened, with 0 console errors, 0 external requests and 0 non-GET requests. *Record tasks* is disabled; public POSTs return 401/403.
* **Administrator** (temporary local account, separate authentication database):
  * signed in through the dialog; wrong credentials were refused and logged;
  * recorded the check-in for 2015-03-31: 12 check-in alerts appear beside the 3 trigger alerts (15 with *All dates*);
  * created work order #1 from trigger alert #1 for machine 17. The technicians offered were the three Q7 technicians for Gütersloh;
  * the illegal move `requested → closed` was refused (HTTP 409, "illegal status change");
  * a date after the data period was refused with the period message;
  * `requested → planned → in_progress → done → closed` was accepted, with a technician note;
  * every action appears in the audit log;
  * signing out disables the write controls again.
* **Technician / manager perspective**: the machine page shows the alert with its reading, baseline and linked work order. The overview KPI counts the alerts and explains both origins.
* **Light and dark theme**, desktop 1440×1000 and mobile 390×844: no horizontal page overflow; on mobile the alert table scrolls inside its panel.

## 21. P7 regression (Datasette, `uv run python serve.py --open`)

| Check | Result |
|---|---|
| `serve.py --open` starts and signs the browser in | ok |
| Q1, as_of `2015-03-31 06:00:00`, plant empty | 10 rows; Machining Centre 3 (#17, Gütersloh) first (3 errors, +31.9 % vibration) |
| Q1, plant Gütersloh | 10 rows |
| Q2, machine 17 | 172 rows |
| Q3, Q4, Q6, Q8, Q9 | 20, 20, 7, 1, 12 rows |
| Q5, Q10 (empty results) | "No rows" with an explanation |
| Q7, machine 17 | 3 technicians (Murat Yilmaz, Tom Brown, Petra Lange) |
| Unknown machine 999 (Q2, Q7) | "No machine exists with ID 999 …" |
| Malformed date `31.03.2015` | "Invalid date format …" |
| Impossible date `2015-02-30` | "… is not a real calendar date …" |
| Date outside the data (2017) | "… is outside the period the data covers …" |
| Unknown plant "Berlin" | "The plant 'Berlin' could not be found …" |
| Work order: create (machine 17, Q7 technician) | created as `requested` |
| `requested → closed` | refused: "illegal status change: requested -> closed" |
| `→ planned → in_progress → waiting_parts → in_progress → done` | each accepted |
| `done → requested` | refused |
| `done → closed` | accepted; "The database refuses every further change" |
| Write without the sign-in cookie | 403 "Not allowed … Nothing was changed." |

The work-order checks ran on a copy of the team database, served through the same `serve.py --db` option.

Observation: in a database built by `ingest.py`, the Datasette work-order form shows "This machine has no alerts in the database". That is expected, because the trigger is off during the history load (section 13 g).

## 22. Screenshots

Screenshots were taken of:

* the predictive register (public);
* the evidence row of a baseline alert;
* the machine 17 alerts;
* the register after recording 2015-03-31 (both origins);
* the work-order form linked to a trigger alert;
* the refused illegal move;
* the closed work order;
* the dark-theme register and rules;
* the mobile machine page;
* Aron's demo output.

They are kept outside the repository because the context bar shows the local database location. They are available on request for the presentation.

## 23. Known limitations

* The trigger fires only for readings inserted after the history load. The demonstration therefore uses four labelled readings dated after 2016-01-01 06:00. They are clearly marked and kept in a separate database file; they are not historical data.
* The global date picker ends at 2016-01-01 (06:00). Alerts raised later that morning appear with *All dates*.
* The register is read-only. Acknowledging or closing alerts is not part of this change (section 24).
* Conflicts (a)–(c) are still present whenever an administrator records the check-in on a database that contains trigger alerts.
* The demo script issues listed in section 6 are unchanged.

## 24. Group decisions still open

1. **Should the trigger apply the extension rules** (`VOLT_DRIFT`, `ROTATE_DROP`, `PRESSURE_DRIFT`) to every reading (section 13 d), or only the T-13 seeds? Options include an `evaluated_by` column or an evaluator filter in the trigger (Person 5 / the team).
2. **Should the check-in leave trigger alerts alone** (conflicts a–c)? A one-line filter `telemetry_id IS NULL` in `predictive.py` would do it, but the file is Rayan's.
3. **Who closes trigger alerts, and how**: acknowledge / resolve in the interface, closing a work order, or an automatic rule.
4. **Baseline alerts: should `telemetry_id` be NULL as the schema comment says, or set as the trigger does?** One of the two should be corrected.
5. **Minimum baseline sample and maintenance suppression for the trigger?**
6. **Message format for baseline rules** (percentage vs raw value).
7. **Should the demo script be made safe after a full ingest?** (Aron)

## 25. Local application URL

The extended interface runs locally on the loopback address, port 8013, against the demonstration database. The exact address and paths are given separately (not in tracked documentation).

## 26. Local startup

From the repository root:

```
cd MachineX-schema
uv run python ingest.py                     # once, builds machinex.db (trigger off for the history)
cd ..
uv run --project MachineX-schema python tools/demo/alert_demo_db.py --source MachineX-schema/machinex.db --out <folder outside the repository>/machinex-alert-demo.db
uv run --project MachineX-schema python UI/backend/app.py --port 8013 --db <that file>
```

Then open `http://127.0.0.1:8013/#/predictive`. Without `--db`, the interface uses the normal team database, which has no trigger alerts.

Official interface: `cd MachineX-schema && uv run python serve.py --open`.

## 27. Previous local projects

The work was done in a new, independent clone. The other local MachineX clones and databases were not modified, and no repository on the machine was overwritten.

During one test run, the development-database tests fell back to an existing local development database. They opened it read-only (`mode=ro`), and its modification time is unchanged.

## 28. GitHub

Nothing was pushed. No branch was created or changed on GitHub, no pull request was opened, and nothing was merged. The branch has no upstream. GitHub was used only for reading. The changes are uncommitted in the local working tree, ready for review.

## 29. Azure and production data

No Azure resource, virtual machine, hosted application or production database was accessed or changed. All testing used local copies.

## 30. Readiness

**Ready for group review, not for publication.**

* The integration is complete for visibility and traceability.
* It is tested at the database, API and browser level.
* It changes no team logic.

Before merging, the group should decide items 1–3 of section 24. Otherwise a check-in recorded on a database that contains trigger alerts would still dismiss or adopt them.

---

## Presenting it to the group and the professor

**In one minute.** "Aron's trigger lives in the database: every time a sensor reading is inserted, the database compares it with the rules and opens an alert by itself, never twice for the same problem. Our interface did not show those alerts at all, because the history is loaded with the trigger switched off. I added a read-only alert register. It shows every alert, who raised it (the database trigger or Rayan's morning check-in), the exact reading, and for baseline rules the 7-day average the database used. From an alert, the planner raises a work order, and the database refuses illegal status changes. The demonstration data is a separate copy with four readings clearly dated after the 2015 history, so the real trigger opens real alerts."

**Click path (demonstration database, port 8013):**

1. **Predictive maintenance** (left menu). Scroll to **Rules in force**: all seven rules. Point at the *Evaluated by* column: the T-15 trigger applies every rule, while the check-in applies only the baseline ones.
2. Scroll to **Recorded alerts** and tick **All dates**. Three alerts appear, each with the chip "Database trigger (T-15)" and "after the 2015 data".
3. Press **Evidence** on alert **#2** (`VIB_BASELINE_30`): the reading (vibration 75.0), the 7-day window, its mean 40.56, the boundary 52.72 and the deviation +84.93 %.
4. Press **Evidence** on alert **#1** (`VIB_HIGH_ABS`): 75.0 > 55, margin +20.0. Mention that the 09:00 reading (80.0) opened **nothing**, because the alert was already open (no duplicates).
5. **Machine explorer → Machining Centre 3 (#17)**, *Overview* tab: **Recorded alerts for this machine**, with *Show: all*.
6. **Work orders → Create**, machine 17, *Raised from*: alert #1. The *Technician* list shows only the Q7 technicians for Gütersloh. (This step and the next need the administrator sign-in.)
7. Open the work order, choose **closed** directly: the database refuses it. Then go through planned → in progress → done → closed.
8. Optional, for the database view: **Database analytics** still shows the ten official forms. Q1 for 2015-03-31 06:00 puts machine 17 first.
