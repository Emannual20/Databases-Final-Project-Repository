# MachineX: source-aware alert uniqueness and independent alert management

This report follows on from [ALERT-SYSTEM-COEXISTENCE-REPORT.md](ALERT-SYSTEM-COEXISTENCE-REPORT.md).
It covers branch `feature/alert-trigger-interface-integration` (local only, no upstream), based on `main` at `bbba561`.

Prepared by Person 7 (interface owner, Pod C lead).

**Status: local architectural proposal, pending group approval.**

* Person 7 chose this option for local implementation and demonstration.
* The group has **not** yet approved the database change.
* The team contract in `MachineX-schema/schema.sql` is unchanged.
* Nothing has been pushed, merged or deployed.

---

## In plain words

Machine 17 has abnormal vibration.

**Aron's trigger** looks at every reading the moment it arrives. On 27 March at 21:00 one reading was 30.2 % above the machine's normal week, so the trigger opened an **immediate telemetry alert** (#81).

**Rayan's historical analysis** looks every morning at 06:00 at the average of the last 24 hours. On 31 March that average was 31.9 % above the previous week, so the machine is wearing, and the analysis opened a **historical predictive alert** (#120).

Both alerts belong to the same machine and the same rule (`VIB_BASELINE_30`). They come from different sources:
* each one stays independent;
* each one has its own status;
* each system closes only its own alert.

Neither system creates unnecessary duplicates. Ten more abnormal readings still mean one immediate alert, and pressing Record tasks ten times still means one predictive alert.

**Two alerts are not two problems.** They are two ways of detecting what may be one physical problem, so one inspection or one work order can cover both.

| Machine | Rule | Source | Result |
|---|---|---|---|
| 17 | VIB_BASELINE_30 | Telemetry trigger | allowed (#81) |
| 17 | VIB_BASELINE_30 | Historical analysis | allowed (#120) |
| 17 | VIB_BASELINE_30 | Telemetry trigger again | duplicate prevented by the database |
| 17 | VIB_BASELINE_30 | Historical analysis again | duplicate prevented by the database |

---

## 1. The previous uniqueness limitation

`schema.sql` (T-15, Person 5) defines the following index:

```sql
CREATE UNIQUE INDEX ux_alert_one_active_per_rule
    ON alert (machine_id, alert_rule_id)
    WHERE status IN ('open', 'acknowledged');
```

This index allows at most one active alert per machine and rule, **whatever its source**.

`VIB_BASELINE_30` is evaluated by both systems (T-13 decision B, migration 007 `evaluation_mode = 'both'`). So when the trigger already had an active alert, the check-in's own finding could not be recorded. It was shown as **held** instead.

Measured on the genuine readings of 24–31 March 2015: Record tasks created 12 alerts and held 1 (machine 17, +31.9 %).

## 2. The selected solution

The selected solution is option (C) of the previous report: **one active alert per machine, per rule and per source.**

* Each source keeps its own slot.
* Duplicates within a source remain impossible.
* The database enforces this, not only Python or the interface.

## 3. Original constraint

The original constraint is the index above. It is unchanged in `schema.sql`, and migration 008 removes it only from the extended application's database.

## 4. Proposed constraint (migration 008)

```sql
CREATE UNIQUE INDEX ux_alert_one_active_per_rule_source
    ON alert (machine_id, alert_rule_id, (telemetry_id IS NULL))
    WHERE status IN ('open', 'acknowledged');
```

The expression `telemetry_id IS NULL` is always 0 or 1, never NULL.

* SQLite treats NULLs in a unique index as distinct from each other.
* A plain index on `telemetry_id` would therefore let check-in alerts duplicate freely.
* It would also let trigger alerts duplicate freely, because each one has a different reading.
* The expression avoids both problems.

"Active" keeps the team's definition: `open` or `acknowledged`.

## 5. How the source is identified

No new column was added. The source is read from the existing column `alert.telemetry_id`, as in the previous stage.

| Check | Result |
|---|---|
| Existing source field | none in `alert`. `telemetry_id` already separates the two writers |
| Trigger | always stores `NEW.telemetry_id` (not NULL) |
| Check-in (`predictive.generate`) | always inserts `telemetry_id = NULL` |
| Other writers | none. `--reset-alerts` only deletes; Aron's demo inserts readings |
| Foreign key | `(telemetry_id, machine_id) → telemetry ON DELETE RESTRICT`, so deleting a reading can never turn a trigger alert into a NULL (check-in) alert |
| Updates | **new guard trigger** `trg_alert_source_is_permanent`: `telemetry_id` cannot change after the alert is recorded, so acknowledge, resolve, dismiss, tick and untick can never change an alert's source |
| Existing records | keep their meaning. The migration changes no row (fingerprint of every table before and after) |

A separate `alert_source` column would have duplicated information that `telemetry_id` already guarantees, so it was not added.

## 6. Migration design

The migration consists of three pieces:
* `MachineX-schema/migrations/008_alert_source_aware_uniqueness.sql`;
* `UI/backend/industrial/migrate.py --v8` and `--v8-rollback`;
* `tools/demo/coexistence_demo_db.py --source-aware`.

How it runs:

* It requires schema v7, and runs inside `BEGIN IMMEDIATE`.
* It replaces the team index only if it is byte-identical to `schema.sql`'s, and refuses otherwise.
* It records `schema_migration` row 8 and sets `user_version = 8`.
* Every table is fingerprinted (row count + SHA-256) before and after, and **no row may change**. `integrity_check` and `foreign_key_check` must also pass.
* **Repeat run:** a second run is reported as "already at v8" and does nothing.
* **Failure:** a failure inside the transaction rolls back to an intact v7. This is tested with an injected failure, and running the migration again then succeeds.
* **Rollback:** it restores `schema.sql`'s index byte for byte and removes the guard. It is **refused** while any machine and rule has two active alerts, one per source, because the original index cannot hold them.
  * The refusal lists every pair.
  * **No row is deleted automatically.**
  * Reconciliation: for each pair, close one alert through its own owner. An immediate alert is resolved or dismissed (with a reason) by an administrator. A historical alert is closed by Record tasks or the technician's tick. Then run `--v8-rollback` again.
  * This procedure is tested.
* A fresh database is built from `schema.sql`, then 007, then 008. The tests build exactly this.

## 7. Changes to Aron's trigger

There are **none in 008.** The trigger is still `schema.sql`'s SQL plus the single 007 rule-assignment line. A test compares the installed text.

Its duplicate prevention is still `INSERT OR IGNORE`, which now relies on the source-aware index: a second breaching reading is still ignored. The per-reading drift rules stay switched off by 007, and a test confirms that 218 V and 230 V readings open no `VOLT_DRIFT` alert.

## 8. Changes to Rayan's alert recording (`predictive.py`)

* New helper `alerts_unique_per_source(conn)`.
* In `generate`, the "held" check runs only on databases without 008. With 008, the finding is inserted as the check-in's own alert.
* Already-known detection, closure and adoption are unchanged from the previous stage: only its own alerts (`telemetry_id IS NULL`).

## 9. Mathematical methods preserved

The 24-hour average, the 7-day baseline window, error matching, maintenance suppression, and inspection versus maintenance are not edited. The trigger's per-reading formula is not edited either.

## 10. Thresholds preserved

`VIB_HIGH_ABS > 55`, `VOLT_HIGH_ABS > 220`, `PRESSURE_LOW_ABS < 65`, `VIB_BASELINE_30 > +30 %`, `VOLT_DRIFT ≥ +8 %`, `ROTATE_DROP ≤ −10 %` and `PRESSURE_DRIFT ≥ +15 %` are all unchanged. This is asserted in tests.

## 11. Independent lifecycle

The independent lifecycle was demonstrated on machine 17, both in tests and in the browser:

1. Aron's trigger opens #81.
2. Record tasks opens Rayan's #120.
3. The administrator acknowledges #81. #120 is unchanged.
4. On a following morning with normal readings, Rayan's analysis closes #120 ("back to normal"). #81 stays open. This is tested.
5. The administrator resolves #81 separately. #120 is unchanged.

The other rules are unchanged:
* the transitions and the dismissal reason (5–250 characters) from the previous stage;
* the status route refuses historical alerts;
* the technician's tick refuses immediate alerts;
* recovery evidence never closes anything.

## 12. Duplicate prevention

* **Repeated readings** (24 + 3 breaching readings) leave one active trigger alert.
* **Repeated Record tasks** (4 runs) leave one active historical alert.
* An **acknowledged** alert still blocks a same-source duplicate, both as `open` and as `acknowledged`.
* After an alert is resolved, a new breaching reading opens a new alert.
* **Two connections:** the second writer waits for the lock and is then refused by the unique index.
* **Two Record tasks at once** (threads): no duplicate is possible.
* **Live demo database:** 0 same-source duplicates.

## 13. Dashboard counting

* **Management overview:** "Recorded open alerts **131** · immediate 118 · check-in 13 · **on 79 machines**". Alert records and affected machines are counted separately (`machines_with_open_alerts` = `COUNT(DISTINCT machine_id)`).
* **Register:** "2 active · **1 machine**" for machine 17's `VIB_BASELINE_30`, plus a line "Same machine and rule active in both systems: machine 17 VIB_BASELINE_30 (alerts #81, #120)".

## 14. Interface changes (existing MachineX Industrial Intelligence, no new interface)

* **Recorded alerts register** (`js/alerts.js`):
  * a **Source** column with the labels "Immediate telemetry alert" and "Historical predictive alert";
  * evidence shows the source ("telemetry trigger" or "historical analysis") and, when present, the **companion** alert of the other source with its status;
  * new filters: **Status** (active, open, acknowledged, closed, resolved, dismissed, all), **Source**, **Rule** and **Machine #**;
  * the factory filter is the page's own.
* **Predictive maintenance:**
  * the explanatory paragraph now covers the shared rule;
  * the "held" message appears only on databases without 008;
  * with 008, a new finding on a shared rule is announced as "recorded beside the trigger's alert".
* **Machine page:** the explanation names both kinds and says that one of each may exist for the same rule. All values come from the database.
* **Floor and 3D:** colours unchanged, and a machine with two alerts is still **one** square (verified for machine 17). Its information panel shows "immediate telemetry alerts (active) 3 · historical predictive alerts (active) 2" and links to the machine's register. The 3D panel links to the machine page.
* **Contributor names** are not used as category names in the interface.

## 15. Work orders

* The form lists each alert with its source and rule, and explains that two alerts may describe one physical problem.
* A work order still references **one** alert (`work_order.alert_id`). No new relationship was invented, and nothing is created automatically.
* The team SQL file `work_orders.sql` is unchanged; the source is added in `work_orders.api_form`.
* Tested in the browser: one work order was raised from #120 and moved requested → planned → in progress → done → closed, while illegal requested → closed was refused by Person 5's trigger. Both alerts were unchanged by it, and one work order was recorded, not two.
* Q7 technician coverage, bound parameters and the status trigger are unchanged.

## 16. Public-reader browser test

The test used headless Chrome with a clean profile, against the demo on port 8013.

* **Routes:** 21 routes, 0 console errors, 0 external requests.
* **Management overview:** shows the KPI split.
* **Predictive maintenance:**
  * the register shows machine 17's pair;
  * the Source filter gives immediate 118 and historical 13;
  * the Rule filter `VIB_BASELINE_30` gives 74 alerts on 73 machines;
  * Rule + machine 17 gives 2 alerts on 1 machine.
* **Machine pages:** 17 (two alerts, each naming the other), 20 (none), 14 (immediate only), 11 (historical drift `VOLT_DRIFT` + an unrelated immediate vibration alert), 91 (both systems, different rules).
* **Floor:** one square for machine 17, and the panel shows both counts.
* **Work orders:** the list and the form's alert list are visible.
* **Write controls:** all disabled.
* **Crafted public requests:** status change and tick on #81 and #120, and Record tasks, all returned **401**.
* **Database:** SHA-256 identical before and after.

The only console messages came from those deliberate 401 requests.

## 17. Administrator browser test

The test used a separate copy (port 8014) with a throwaway test administrator in a temporary authentication database. The database was checked after every step.

| Step | Database result |
|---|---|
| 1 sign in | administrator mode |
| 2–4 Predictive maintenance, machine 17 | only #81 (immediate) before recording. The page announces "1 new finding on a rule the trigger also evaluates (machine 17 VIB_BASELINE_30 +31.9 %)" |
| 5 Record tasks | "13 new, 0 closed automatically. Immediate alerts were not changed." |
| 6–7 | #81 open (immediate) and #120 open (historical), both active; 118 immediate alerts unchanged |
| 8–9 acknowledge #81 | #81 `acknowledged`; #120 unchanged |
| 12 resolve at 05:00 | refused inline: before the acknowledgement |
| 10–11 resolve #81 | #81 `resolved`; #120 unchanged |
| 12 status route on #120; reopen #81 | 400 "is a daily check-in task"; 400 (no such move) |
| 13 dismiss machine 14's alert without reason, then with reason | refused, then `dismissed` (reason audited) |
| 14 Record tasks again | 131 → 131 alert rows; 0 same-source duplicates |
| 15 work order for machine 17 from #120 | created, then closed; illegal move refused; pair unchanged; 1 work order |
| 16–17 sign out | controls disabled; POST → 401 |

## 18. Database integrity

* `integrity_check` is ok after every migration and demo build, and the foreign-key check reports 0 violations.
* The 008 migration changed no row in any table.
* The replay of the genuine week left telemetry identical (876,100 rows; same SHA-256).
* The source database, the team's `machinex.db` and the demo database after the public test are unchanged (hashes checked).

## 19. Automated test results (run one after another; private test copies set explicitly)

| Suite | Result |
|---|---|
| New `test_alert_source_uniqueness.py` (tests 1–18 of the brief, plus failure, rollback, fresh database and HTTP) | **26 OK** |
| All alert tests (`test_alerts.py`, `test_alert_coexistence.py`, the new file) | **84 OK** |
| Extended backend (`UI/backend/tests`) | **256**, 1 failure (pre-existing, section 20), 1 skip |
| Team suite (`MachineX-schema/tests`, includes Aron's trigger tests) | **149 OK** |
| Browser end-to-end (`tools/e2e/test_e2e.py`) on a temporary copy of the demo database | **15 / 15 OK** |
| Official interface `uv run python serve.py --open` | see below |

Official interface results:
* All ten query forms answer: Q1 10 rows, Q2 172, Q7 3.
* The work-order queries answer too.
* An invalid date, an unknown machine and an injection attempt (`17; DROP TABLE alert`) each get a clear message.
* A public insert is not offered.
* The team database is unchanged.

Mapping of the brief's tests:

| Brief | Test |
|---|---|
| 1 | `test_01` |
| 2 | `test_02` |
| 3 | `test_03` |
| 4 | `test_04` |
| 5 | `test_05` |
| 6 | `test_06` |
| 7 | `test_07` |
| 8 | `test_08` |
| 9 | `test_09` |
| 10 | `test_10`, `test_10b` |
| 11 | `test_11`, `test_11b` (source cannot change) |
| 12 | `test_12` |
| 13 | migration fingerprints in `test_13_17` |
| 14 | `test_14b` + the inherited HTTP tests |
| 15 | `test_15` |
| 16 | `test_16` |
| 17 | `test_13_17`, `17b`–`17e` |
| 18 | `test_18` + `test_02`, `06`, `07` |

The coexistence tests of the previous stage still run on a v7 database (without 008), where the held behaviour remains correct.

Found while testing: a database built **before** 007 with the trigger on already contains trigger alerts for 24-hour rules.
* In the test fixture these are `VOLT_DRIFT` alerts on 4 machines; this is conflict 2 of the first report.
* After 008 the check-in records its own alerts beside them, and an administrator must close the legacy ones.
* The rollback refusal lists them.
* The demonstration database has none, because its readings were replayed after 007.

## 20. Previous failures

* **`test_devdb.test_schema_version_and_integrity`** (backend).
  * Cause: the test requires the development database at schema **5** (`user_version == 5`). The team commit `dc8066b` that added it also added migration 006, which takes that database to 6. Our test copy is v6, and was never migrated by this work (its hash is unchanged).
  * Status: unchanged and documented. Changing the expected version would only hide a mismatch in another member's test, so the group should decide the intended version.
  * Note: pointing the test at a v8 database would also fail for the same reason.
* **Browser `test_11_approved_names_on_screen`.**
  * Cause: the test expects the home page check-in for 31 March to name a technician. That happens only when tasks for that morning have been **recorded**, which has been an explicit administrator action since Record tasks became explicit. The plain v6 test copy has no recorded tasks.
  * Result: on the demo database, where Record tasks has run, **all 15 browser tests pass, including `test_11`**.
  * Status: not a code defect. It is a fixture requirement, and no test was changed.

## 21. Screenshots

| Before (v7: one active alert per machine and rule) | After (v8: one per source) |
|---|---|
| ![held finding](images/source-aware/before-held-finding.png) "1 finding held by an immediate alert … machine 17 VIB_BASELINE_30" | ![register pair](images/source-aware/after-register-machine-17-pair.png) "Same machine and rule active in both systems: machine 17 VIB_BASELINE_30 (alerts #81, #120)" |
| | ![independent statuses](images/source-aware/after-admin-independent-statuses.png) #81 resolved by the administrator, #120 still open |

## 22. Demonstration click path (about 5 minutes)

1. **Management overview:** "131 · immediate 118 · check-in 13 · on 79 machines".
2. **Predictive maintenance** (31/03/2015) → **Recorded alerts:** the line "Same machine and rule active in both systems: machine 17 VIB_BASELINE_30 (#81, #120)". Set Rule = `VIB_BASELINE_30` and Machine # = 17 to get 2 alerts on 1 machine.
3. **Machine 17:** open **Evidence** on #81 and on #120. Each one names the other: "two independent findings … may describe one physical condition".
4. Contrast with **machine 20** (nothing), **14** (immediate only), **11** (historical drift only), and **91** (both systems, different rules).
5. **Factory map → Gütersloh:** machine 17 is one square; the panel shows 3 immediate and 2 historical alerts.
6. **Admin Login → machine 17 → #81:** Acknowledge, then Resolve. #120 stays open.
7. **Work orders → new for 17:** raise **one** work order from either alert.
8. **Log out:** every control is disabled again.

To show **Record tasks** live (the finding is recorded rather than held), stop the server, start it on the *clean* demo database (it has no recorded tasks), and press Record tasks as an administrator.

## 23. Local commits

| Commit | Content |
|---|---|
| `c1bc932` | Integrate independent telemetry alerts and predictive maintenance workflows (the tested coexistence stage) |
| the commit that adds this report | Support source-aware alert uniqueness and independent alert lifecycle management |

Both commits are local only. To revert the newer proposal, revert the second commit and roll the database back with `--v8-rollback`, after reconciliation if needed.

## 24. Startup and shutdown

The exact local database paths are in the reviewer's private notes. From the project folder:

```
uv run --project MachineX-schema python tools/demo/coexistence_demo_db.py --source <extended app database, v6> --out <demo database> --source-aware --record-tasks
uv run --project MachineX-schema python UI/backend/app.py --port 8013 --db <demo database> --auth-db <auth database>
```

Open `http://127.0.0.1:8013/#/predictive`. To stop, press Ctrl+C in that terminal.

Migrate or undo another copy:

```
python UI/backend/industrial/migrate.py --db <copy> --v8
python UI/backend/industrial/migrate.py --db <copy> --v8-rollback
```

## 25. Decisions for the group

1. Adopt source-aware uniqueness (008), and if so, move it into `schema.sql` so that fresh team databases have it. This would change Aron's constraint, so Aron should agree.
2. Keep deriving the source from `telemetry_id`, or add an explicit, readable `alert_source` column. Today the column would be redundant.
3. Should a work order be able to reference both alerts of a pair? Today it references one, and the other stays visible.
4. Close the legacy per-reading drift alerts in databases built before 007.
5. The open points of the previous report: the immediate-alert lifecycle policy, floor colours, whether the per-reading `VIB_BASELINE_30` stays, and the `telemetry_id` comment in `schema.sql`.
6. The intended schema version in `test_devdb`.

## 26. GitHub and Azure

* Nothing was pushed, and no remote branch or pull request was created or changed.
* `main` is untouched: local `main` = `origin/main` = `bbba561`.
* Trello is unchanged. Azure, the virtual machine and other applications are unchanged.

## 27. Previous local projects

* No earlier local MachineX installation or its databases was opened or changed.
* All work used this independent workspace and private disposable copies.

## 28. Remaining limitations

* An immediate alert and a historical alert for the same rule are **two records for possibly one condition**. Operators must read them together (companion note); the interface does not merge them.
* Immediate alerts are still closed only by an administrator.
* Rollback to v7 needs manual reconciliation while pairs exist (by design: nothing is deleted).
* Databases built before 007 may hold legacy per-reading drift alerts (section 19).
* The dismissal reason lives in the audit log, not in the `alert` row.

## Message for the group

> Hi all. I found a way to keep both alert systems without conflicts. If Aron's trigger and Rayan's check-in detect a problem on the same machine with the same rule, each can now keep its own alert. The database still stops each system from creating duplicate alerts of its own. So we catch both sudden problems and gradual wear without losing either finding.
>
> Two alerts don't necessarily mean two problems or two work orders. They can be two ways of seeing the same physical problem, so maintenance looks at the machine once and decides.
>
> This is a local proposal: nothing is pushed or merged. The changes are one index and one guard trigger (migration 008), and no thresholds or calculations changed. The details and the decisions I need from you are in `docs/SOURCE-AWARE-ALERT-INTEGRATION-REPORT.md`. Aron, it changes your one-active-alert index, so I'd especially like your view.
