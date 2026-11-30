# MachineX database schema (v2)

Owner: Person 1 (Schema architect & Pod A lead)
Source of truth: [`schema.sql`](../schema.sql) | Diagram: [`er-diagram.md`](er-diagram.md) | Tests: [`tests/test_schema.py`](../tests/test_schema.py)

## 1. Purpose and scope

MachineX stores the history and maintenance workflow of **one selected machine** in a single
SQLite file. The schema separates *what the machine did* (readings, errors, failures,
maintenance) from *what the team did about it* (alerts, work orders).

`machine_id` is a real primary/foreign key everywhere, so more machines could be registered later
by inserting rows. That is a design property only. No multi-machine feature is built or
demonstrated in this project.

## 2. Build and verify

```
uv run python tests/test_schema.py
uv run python -c "import sqlite3; c=sqlite3.connect('machinex.db'); c.executescript(open('schema.sql', encoding='utf-8').read()); print('built OK')"
```

Every connection (loader, app, Datasette) must run `PRAGMA foreign_keys = ON;`. SQLite
does **not** enforce foreign keys by default. `test_without_pragma_bad_data_gets_in` proves it.

## 3. Tables at a glance

| Group | Table | One row is... | Filled by |
|---|---|---|---|
| Reference | `machine` | the monitored machine | loader (source `machines.csv`) |
| Reference | `component` | a component code (comp1..comp4) | seeded in `schema.sql` |
| Reference | `technician` | a maintenance technician | `generate.py` |
| Reference | `alert_rule` | a configurable alert rule | seed data (Person 5) |
| Source history | `telemetry` | one hourly sensor reading | loader (`telemetry.csv`) |
| Source history | `error_event` | one logged error code | loader (`errors.csv`) |
| Source history | `failure_event` | one component failure | loader (`failures.csv`) |
| Source history | `maintenance_event` | one maintenance/replacement | loader (`maint.csv`) |
| Workflow | `alert` | one breach of a rule | alert logic (Person 5) |
| Workflow | `work_order` | one maintenance job | application / generator |

## 4. Table details

Format for all timestamps: `YYYY-MM-DD HH:MM:SS` as TEXT. No table uses `CURRENT_TIMESTAMP`
because the data is from 2015; callers always supply the time.

### machine
| Column | Type | Rules | Meaning |
|---|---|---|---|
| machine_id | INTEGER | PK | Same ID as source `machineID` |
| model | TEXT | NOT NULL, not blank | Source `model1`..`model4` |
| age_years | INTEGER | NOT NULL, integer, >= 0 | Machine age in years |

### component
| Column | Type | Rules | Meaning |
|---|---|---|---|
| component_code | TEXT | PK, not blank | `comp1`..`comp4` |
| description | TEXT | nullable | Free text |

### technician
| Column | Type | Rules | Meaning |
|---|---|---|---|
| technician_id | INTEGER | PK | |
| full_name | TEXT | NOT NULL, not blank | |
| is_active | INTEGER | 0 or 1, default 1 | Still available for assignment |

### alert_rule
| Column | Type | Rules | Meaning |
|---|---|---|---|
| alert_rule_id | INTEGER | PK | |
| rule_code | TEXT | UNIQUE, not blank | Short name, e.g. `VIB_BASELINE_30` |
| description | TEXT | NOT NULL | Plain-language reason shown to planners |
| rule_type | TEXT | `absolute_threshold` or `baseline_deviation` | How the rule is evaluated |
| metric | TEXT | `volt`, `rotate`, `pressure`, `vibration` | Sensor the rule watches |
| operator | TEXT | `>`, `>=`, `<`, `<=` | Comparison |
| threshold | REAL | NOT NULL, numeric | Value (or percent vs 7-day baseline for `baseline_deviation`) |
| severity | TEXT | `info`, `warning`, `critical` | |
| is_active | INTEGER | 0 or 1, default 1 | Rule switched on/off without deleting it |

### telemetry
| Column | Type | Rules | Meaning |
|---|---|---|---|
| telemetry_id | INTEGER | PK | Surrogate row ID |
| machine_id | INTEGER | NOT NULL, FK to machine | Owning machine |
| ts | TEXT | NOT NULL, valid date in exact format | Reading time |
| volt, rotate, pressure, vibration | REAL | NOT NULL, numeric type, >= 0 | Sensor values; **units unspecified** in source |

Unique: `(machine_id, ts)` and `(telemetry_id, machine_id)` (the second exists only so `alert` can use a composite foreign key).

### error_event
| Column | Type | Rules | Meaning |
|---|---|---|---|
| error_event_id | INTEGER | PK | |
| machine_id | INTEGER | NOT NULL, FK | |
| ts | TEXT | NOT NULL, valid date | |
| error_code | TEXT | NOT NULL, not blank | Source `error1`..`error5` |

Unique: `(machine_id, ts, error_code)`, because different errors can occur at the same moment.

### failure_event
| Column | Type | Rules | Meaning |
|---|---|---|---|
| failure_event_id | INTEGER | PK | |
| machine_id | INTEGER | NOT NULL, FK | |
| ts | TEXT | NOT NULL, valid date | |
| component_code | TEXT | NOT NULL, FK to component | Component that failed |

Unique: `(machine_id, ts, component_code)`.

### maintenance_event
| Column | Type | Rules | Meaning |
|---|---|---|---|
| maintenance_event_id | INTEGER | PK | |
| machine_id | INTEGER | NOT NULL, FK | |
| ts | TEXT | NOT NULL, valid date | |
| component_code | TEXT | NOT NULL, FK to component | Component maintained/replaced |
| work_order_id | INTEGER | nullable, composite FK to work_order | NULL for historical source rows |

Unique: `(machine_id, ts, component_code)`.

### alert
| Column | Type | Rules | Meaning |
|---|---|---|---|
| alert_id | INTEGER | PK | |
| machine_id | INTEGER | NOT NULL, FK | |
| alert_rule_id | INTEGER | NOT NULL, FK to alert_rule | Rule that was breached |
| telemetry_id | INTEGER | nullable, composite FK to telemetry | Triggering reading; NULL for derived/baseline alerts |
| triggered_ts | TEXT | NOT NULL, valid date | Data time of the breach |
| observed_value | REAL | nullable, numeric | Value that breached the rule |
| message | TEXT | NOT NULL, not blank | Reason shown to the planner |
| status | TEXT | `open`, `acknowledged`, `resolved`, `dismissed`; default `open` | Lifecycle state |
| acknowledged_ts | TEXT | nullable, valid date | Required when status is `acknowledged` |
| closed_ts | TEXT | nullable, valid date | Required exactly when status is `resolved`/`dismissed` |

Special rule: a **partial unique index** `ux_alert_one_active_per_rule` allows only one `open`/`acknowledged` alert per machine per rule.

### work_order
| Column | Type | Rules | Meaning |
|---|---|---|---|
| work_order_id | INTEGER | PK | |
| machine_id | INTEGER | NOT NULL, FK | |
| alert_id | INTEGER | nullable, composite FK to alert | Source alert, if any |
| request_source | TEXT | `alert` or `operator_report` | Where the request came from |
| title | TEXT | NOT NULL, not blank | |
| description | TEXT | nullable | |
| technician_id | INTEGER | nullable, FK to technician | Required once status is beyond `requested` |
| status | TEXT | `requested`, `planned`, `in_progress`, `waiting_parts`, `done`, `closed`; default `requested` | Lifecycle state |
| requested_ts | TEXT | NOT NULL, valid date | |
| planned_ts, started_ts, completed_ts, closed_ts | TEXT | nullable, valid date | Lifecycle timestamps |
| technician_note | TEXT | nullable | Required (not blank) once `done` or `closed` |

Row-level rules: source `alert` needs an `alert_id`; `done`/`closed` need `completed_ts` and a note; `closed` needs `closed_ts`; `planned_ts` and `completed_ts` cannot be earlier than `requested_ts`.

## 5. What the schema enforces and what it does not

| Rule | Where it lives |
|---|---|
| Valid values (status lists, sensor ranges, date format, numeric types) | `CHECK` constraints in `schema.sql` (Person 1) |
| No orphan records, same-machine consistency | Foreign keys incl. composite foreign keys (Person 1) |
| No duplicate readings/events, one active alert per rule | `UNIQUE` constraints and one partial unique index (Person 1) |
| **Legal status transitions** (e.g. `requested` straight to `closed` is illegal) | **Triggers, Person 5.** `CHECK` can see only the new row, not the old status, so it cannot enforce transitions. |
| Creating alerts when a reading breaches a rule | Alert logic/triggers (Person 5) |
| Malformed CSV rows never reaching the database | Validation and quarantine (Persons 2 and 3). The CHECKs are the backstop. |

## 6. Normalization

- **1NF:** every column holds one atomic value, and there are no repeating groups such as `error1, error2, error3` columns. Many errors means many `error_event` rows.
- **2NF:** each table has a single-column surrogate key, so no attribute depends on only part of a key. The natural keys (e.g. `(machine_id, ts)`) are enforced as `UNIQUE`.
- **3NF:** non-key columns depend only on the key. Machine details live only in `machine`; component details only in `component`; rule thresholds only in `alert_rule`; technician details only in `technician`. Facts are stored once and referenced by key.
- **Separation of concerns:** telemetry, errors, failures, maintenance, alerts and work orders are different facts with different lifecycles, so they are separate tables rather than one wide table.
- **Deliberate redundancy (be ready to explain this):** `alert.machine_id` and `work_order.machine_id` could be derived through other tables. They are kept on purpose, so the composite foreign keys can *prove* an alert, reading and work order belong to the same machine. This is a controlled trade-off, not an accident.

## 7. Design decisions and trade-offs

| Decision | Why | Cost / alternative |
|---|---|---|
| `component` lookup table (rather than free text) | Rejects typos, one place for component facts, supports Q3 | One extra table; seeded with 4 rows |
| Surrogate `INTEGER PRIMARY KEY` plus `UNIQUE` natural key | Short stable IDs to reference; natural key gives idempotent loads | Slightly more storage than `WITHOUT ROWID` |
| Timestamps as TEXT in one fixed format | SQLite has no datetime type; the format sorts correctly and works with `datetime()` and `:as_of` | Needs the CHECK to prevent other formats |
| `typeof()` CHECKs on numeric columns | SQLite would otherwise store text such as `'abc'` in a REAL column | Slightly slower inserts |
| `ON DELETE RESTRICT` everywhere | History cannot be orphaned or silently deleted | Deleting needs deliberate order |
| Composite foreign keys with `machine_id` | Same-machine consistency enforced by the database | Extra unique index on `telemetry`, `alert`, `work_order` |
| Partial unique index on active alerts | One active alert per rule, no duplicates on re-import | Rule granularity may be refined with Person 5 |
| No extra indexes beyond those created by `UNIQUE` | Person 4 must justify indexes with before/after query plans | Possible additions after benchmarking |
| Strict `>= 0` on sensors | Matches the data contract (negative = invalid) | Would reject legitimately negative sensors if that ever applied |

## 8. Expansion-ready design (and its boundary)

Because `machine_id` is a real key throughout, a future phase could add machines by inserting
`machine` rows and loading their events. The tests confirm that uniqueness is per machine. The
tests use a second machine **in memory only**. The delivered database contains exactly one machine,
and no fleet ranking, dashboard or cross-machine comparison is built.

## 9. Known limitations

- Sensor units are not specified by the source (see `docs/data-contract.md`).
- Timestamps are TEXT with no time-zone information.
- Status *transitions* are not enforced by this file alone (Person 5's triggers).
- `alert_rule` supports simple threshold and baseline-percent rules only.
- The `component` list is fixed at four components; new components must be inserted before use.
- `CHECK` expressions cost a little time on bulk inserts. Person 6's evaluation should record ingestion duration.

## 10. Open items to confirm with teammates

| With | Question |
|---|---|
| Person 5 | Are the status lists and the extra columns (`acknowledged_ts`, `closed_ts`, lifecycle timestamps) what your triggers need? Is "one active alert per rule" the right duplicate rule? |
| Person 2 | Loader must run `PRAGMA foreign_keys = ON`, use `ON CONFLICT DO NOTHING` (or `DO UPDATE`), and insert `machine` before any other table. |
| Person 3 | Does `docs/data-contract.md` agree on ranges (`>= 0`), the timestamp format, and `error1..5` / `comp1..4` codes? Where do quarantined rows go? A `quarantine` table would be added to this schema if chosen. |
| Person 4 | Which indexes does Q1 need? Add them only with before/after `EXPLAIN QUERY PLAN` evidence. |

## 11. Questions you may be asked (Person 1)

1. **Which constraint would you add first, and what invalid record does it prevent?** The foreign key from `telemetry.machine_id` to `machine`. It prevents a reading for a machine that does not exist.
2. **Why keep `machine_id` with only one machine?** So adding machines later means inserting rows, not redesigning tables.
3. **How does the schema make re-loading safe?** `UNIQUE (machine_id, ts)` plus `ON CONFLICT DO NOTHING`.
4. **Why are transitions not in your schema?** `CHECK` sees only the new row. Transitions need the old and new status, which is trigger territory (Person 5).
5. **What is the SQLite foreign-key gotcha?** Enforcement is off per connection until `PRAGMA foreign_keys = ON`.
