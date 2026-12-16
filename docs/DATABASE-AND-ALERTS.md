# Database and alert systems

## Team database (`MachineX-schema/schema.sql`, `seed.sql`)

`ingest.py` builds the team database: **17 tables**, 2 triggers, the query index of `indexes.sql` and schema version 3.

| Group | Tables |
| --- | --- |
| Company (configured, RICE & SHINE story) | `plant`, `machine_type`, `plant_machine_type`, `product_series`, `plant_supply`, `machine`, `component`, `technician`, `technician_assignment` |
| Historical source data | `telemetry` (876,100 readings), `error_event` (3,919), `failure_event` (761), `maintenance_event` (3,286) |
| Rules, alerts and work | `alert_rule`, `alert`, `work_order` |
| Data quality | `quarantine` (rows rejected during ingestion; 0 for the real data) |

* **Primary keys** on every table; **foreign keys** with `PRAGMA foreign_keys = ON` on every connection.
* **Composite keys**: `technician_assignment(technician_id, plant_id)` and `plant_machine_type(plant_id, machine_type_id)`; `telemetry` is unique on `(machine_id, ts)`; `alert(telemetry_id, machine_id)` refers to `telemetry(telemetry_id, machine_id)`, so an alert can only point to a reading of its own machine.
* **`CHECK` constraints**: valid statuses and severities, non-negative values, a `done` work order needs a resolution note, timestamps in order.
* **Triggers**: `trg_telemetry_check_alert_rules` (T-15, immediate alerts) and `trg_work_order_status_transitions` (T-14, legal work-order moves only).
* **Bound parameters** in every query that takes input (`tests/test_injection.py`).
* **Normalisation**: each fact is stored once; derived values are calculated by queries, not stored.

## Application database (migrations 004–008)

The application works on its own copy and adds migrations in `MachineX-schema/migrations/`; `schema.sql` is not changed by them.

| Migration | Adds |
| --- | --- |
| `004_industrial_extension.sql` | Layout, machine states, stop episodes, production counts, shifts, scenarios, maintenance plans, daily sensor statistics, provenance, with their own triggers |
| `005_story_alignment.sql` | Approved plant and technician names, plant locations, cycle times |
| `006_work_order_transitions.sql` | Ensures the team's work-order trigger exists in an older database |
| `007_alert_evaluation_mode.sql` | `alert_rule.evaluation_mode`: which alert system evaluates a rule |
| `008_alert_source_aware_uniqueness.sql` | One active alert per machine, rule **and source**; an alert's source can never change |

Result: 38 tables, 14 triggers, schema version 8. `UI/backend/industrial/migrate.py` runs each step in a transaction, fingerprints every original table before and after, runs `PRAGMA integrity_check` and `PRAGMA foreign_key_check`, records the step in `schema_migration` and offers a rollback (`--v8-rollback`, `--v7-rollback`, `--team-alert-rules-rollback`). The ER diagram is in the application (**Database analytics**) and in [`industrial-intelligence/schema-er.md`](industrial-intelligence/schema-er.md).

Accounts are kept in a separate authentication file (`<database name>-auth.db`, never committed): scrypt password hashes, hashed session tokens, sign-in throttling and an audit log. Since the technician release, `admin_user` has a `role` (`admin` or `technician`) and a `technician_id`; both columns are added automatically to an older authentication file (see [technician access](GROUP-FEEDBACK-INTERFACE-AND-TECHNICIAN-ACCESS.md)).

## The two alert systems

| | Immediate telemetry alerts (Aron) | Historical predictive maintenance (Rayan) |
| --- | --- | --- |
| Where | Database trigger `trg_telemetry_check_alert_rules` (T-15) | Daily check-in, `UI/backend/predictive.py`, recorded with *Record tasks* |
| When | The moment a reading is inserted | Each morning at 06:00 (the chosen report day) |
| Compares | One reading with an absolute limit, or with the machine's 7-day average | The last 24-hour average with the machine's previous 7 days |
| Good for | Sudden, dangerous values | Slow wear that single readings do not show |
| Alert source | `alert.telemetry_id` = the reading | `alert.telemetry_id` is empty |

How they stay independent:

* **Migration 007** gives each rule an evaluation mode: `reading` (trigger only), `daily_average` (check-in only) or `both`. Absolute limits are `reading`, the check-in's drift rules `daily_average`, and the team's `VIB_BASELINE_30` stays `both`.
* **Migration 008** replaces "one active alert per machine and rule" with `UNIQUE (machine_id, alert_rule_id, telemetry_id IS NULL) WHERE status IN ('open','acknowledged')`: each system may hold its own active alert for the same machine and rule, while a duplicate **within** one system is refused by the database.
* The trigger `trg_alert_source_is_permanent` refuses any change of an alert's source, so neither system can adopt the other's alert.
* Each system manages only its own alerts: the check-in closes only check-in alerts; an administrator manages immediate alerts; resolving one never resolves its counterpart.

**Example, machine 17, `VIB_BASELINE_30`.** On 27 March 2015 at 21:00 one reading was 30.2 % above the machine's 7-day average, so the trigger opened immediate alert #81. On 31 March at 06:00 the 24-hour average was 31.9 % above the previous week, so the check-in opened predictive alert #120. Both are active at the same time with their own status; further readings or recording again create no duplicates. One work order can cover both.

## Open decision: vibration threshold

Three values exist in the project's history. MachineX keeps the merged value unchanged until the group decides.

| Source | Rule |
| --- | --- |
| Rayan's original check-in (`predictive.py`) | `VIBRATION_DRIFT`, +15 % (switched off by the team decision below, kept in the code) |
| Trello card T-13 | `VIB_BASELINE_20`, +20 %, plus an error-count rule `ERR_COUNT_3` |
| Merged `seed.sql` and the team decision of 6 Dec | `VIB_BASELINE_30`, +30 % (**the value in use**) |

Further reading: [source-aware integration report](SOURCE-AWARE-ALERT-INTEGRATION-REPORT.md), [coexistence report](ALERT-SYSTEM-COEXISTENCE-REPORT.md), [alert integration report](ALERT-INTEGRATION-REPORT.md).
