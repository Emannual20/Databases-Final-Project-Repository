# Database and alert systems

## Team database

`ingest.py` builds `machinex.db` with 17 tables and 2 triggers. The [schema document](../MachineX-schema/docs/schema.md) has the details.

| Group | Tables |
| --- | --- |
| Company | `plant`, `machine_type`, `plant_machine_type`, `product_series`, `plant_supply`, `machine`, `component`, `technician`, `technician_assignment` |
| Source data | `telemetry` (876,100 rows), `error_event` (3,919), `failure_event` (761), `maintenance_event` (3,286) |
| Rules and work | `alert_rule`, `alert`, `work_order` |
| Data quality | `quarantine` |

## Application database

The web application works on its own copy. Five migrations bring it to 38 tables and 14 triggers.

| Migration | `migrate.py` option | Adds |
| --- | --- | --- |
| 004, 005 | `--v5` | Application tables, approved names and three scenarios |
| 006 | `--v6` | The work-order trigger, if it is missing |
| 007 | `--v7` | Which alert system evaluates each rule |
| 008 | `--v8` | One active alert per machine, rule and alert system |

- Every step runs in a transaction and checks that the original data has not changed.
- `--v8-rollback` and `--v7-rollback` undo the last two steps, in that order. The first stops, without deleting anything, if both systems hold an active alert for the same machine and rule.
- `--team-alert-rules` adds the team's rules to a version 6 database built before 4 December. Make a backup and run it before `--v7`.
- User accounts are stored in a separate file that is not in Git.

## The two alert systems

| | Immediate alerts (Aron) | Daily check-in (Rayan) |
| --- | --- | --- |
| Runs | When a reading is inserted | At 06:00 each morning |
| Compares | One reading with a limit | The 24-hour average with the previous 7 days |
| Finds | Sudden abnormal values | Gradual wear |
| Built as | Database trigger | Python, `UI/backend/predictive.py` |
| `alert.telemetry_id` | The reading | Empty |
| Closed by | An administrator | The check-in or a technician |

**Example.** Machine 17 had abnormal vibration in March 2015. On 27 March one reading was 30.2 % above normal, so the trigger opened alert #81. On 31 March the daily average was 31.9 % above normal, so the check-in opened alert #120. One work order can cover both.

## Problems and solutions

Each system worked on its own. The problems appeared when they were combined, and were measured on one week of real data.

| Problem | Before | After | Solution |
| --- | --- | --- | --- |
| The check-in closed alerts opened by the trigger | 325 alerts | 0 | Each system manages only its own alerts |
| The trigger applied 24-hour rules to single readings | 300 unwanted alerts | 0 | Migration 007 assigns each rule to a system |
| Only one system could hold an alert for a machine and rule | Check-in finding not saved | Both saved | Migration 008 includes the source in the unique index |

SQLite treats `NULL` values in a unique index as different. The index therefore uses an expression that is always 0 or 1:

```sql
CREATE UNIQUE INDEX ux_alert_one_active_per_rule_source
    ON alert (machine_id, alert_rule_id, (telemetry_id IS NULL))
    WHERE status IN ('open', 'acknowledged');
```

| Before | After |
| --- | --- |
| ![The check-in finding is held back](images/source-aware/before-held-finding.png) | ![Both alerts are recorded](images/source-aware/after-register-machine-17-pair.png) |
| | ![Alert 81 is resolved while 120 stays open](images/source-aware/after-admin-independent-statuses.png) |

## Verification

- All 84 alert tests passed, including two connections writing at the same time.
- Repeated readings and check-ins created no duplicates.
- Resolving alert #81 left #120 open.
- All 876,100 readings stayed unchanged.

## Open points

- `VIB_BASELINE_30` is sensitive for single readings. It opened alerts on 73 of 100 machines in the test week.
- Should migrations 007 and 008 become part of the team's `schema.sql`?
- The error-count rule planned in T-13 is not in `seed.sql`.

## AI consultation and review

Claude Code was used to make the two systems work together. Isa's entry in the [AI log](../MachineX-schema/docs/ai-log.md) is still a draft.

| Mistake found in review | Correction |
| --- | --- |
| Fixed rule IDs would have failed or overwritten other rules in older databases | Rules are matched by their code |
| The cache could show old results | It now checks both database files |
| An edit damaged the text "Gütersloh" and five tests failed | The file was repaired and the tests passed |

The first step, showing the alerts in the interface, has no entry. Claude Code was also used to merge and shorten these reports.

## Contributions

- [Aron Grudaj](CONTRIBUTIONS.md#aron-grudaj): alert rules and trigger
- [Slassi Rayan](CONTRIBUTIONS.md#slassi-rayan): daily check-in
- [Isa Babayev](CONTRIBUTIONS.md#isa-babayev): alert pages, migrations 007 and 008, and tests
- [Sanjay Pachan Maheshwari](CONTRIBUTIONS.md#sanjay-pachan-maheshwari): schema, and one baseline rule per sensor

## Learning goals

- [Design a relational schema](LEARNING-GOALS.md#1-design-a-relational-schema)
- [Enforce rules in the database](LEARNING-GOALS.md#5-enforce-rules-in-the-database)
- [Work as a team](LEARNING-GOALS.md#9-work-as-a-team)

Original reports: [alert integration](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/ALERT-INTEGRATION-REPORT.md), [coexistence](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/ALERT-SYSTEM-COEXISTENCE-REPORT.md), [source-aware alerts](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/SOURCE-AWARE-ALERT-INTEGRATION-REPORT.md).
