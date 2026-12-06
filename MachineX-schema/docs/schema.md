# MachineX database schema (v3)

Owner: P1 (Schema architect)
Source of truth: [`schema.sql`](../schema.sql) | Diagram: [`er-diagram.md`](er-diagram.md) | Tests: [`tests/test_schema.py`](../tests/test_schema.py) | Case: [`case-brief.md`](case-brief.md)

## 1. Purpose and scope

MachineX stores the sensor history and maintenance workflow of the **100 monitored machines in
RICE & SHINE's five plants** in a single SQLite file. The schema separates *the company*
(plants, machine types, products, supply links, staff), *what the machines did* (readings,
errors, failures, maintenance) and *what the team did about it* (alerts, work orders).

Version 3 added the RICE & SHINE company tables. Every machine now stands in exactly one plant,
and a composite foreign key guarantees that a plant actually hosts that machine's type.

## The schema in plain words

**The idea.** RICE & SHINE has five plants and 100 monitored machines. The database keeps five kinds of facts
apart, because each kind changes for a different reason and is filled in a different way:

| Kind of fact | Tables | How it behaves |
|---|---|---|
| Company facts: who and where | `plant`, `machine_type`, `plant_machine_type`, `product_series`, `plant_supply` | Almost never change. Seeded when the database is built |
| Things we point at | `machine`, `component`, `technician`, `technician_assignment`, `alert_rule` | Change rarely. Everything else refers to them |
| What the machines did | `telemetry`, `error_event`, `failure_event`, `maintenance_event` | Loaded once from the CSV files. Never edited afterwards |
| What people do about it | `alert`, `work_order` | Change status over time: that is their whole purpose |
| What we refused | `quarantine` | Keeps every CSV row that failed validation, with the reason |

**Why each table exists.**

- `plant`: the five sites. Without it we cannot say where a machine stands or which plants a stop hurts.
- `machine_type`: the four kinds of equipment (machining centre, test bench, hydraulic fixture, line station). Each is tied to the source codes `model1` to `model4`, so the CSV needs no translation.
- `plant_machine_type`: which plant hosts which type. It is its own table because the relationship is many-to-many (a plant hosts several types, and a type stands in several plants). It is the rule behind "no machining centre in Frankfurt".
- `product_series`: what the company builds and where it is assembled, so a report can say which products a stop affects.
- `plant_supply`: who delivers to whom. It answers "which plants run short if Gütersloh stops?".
- `machine`: the 100 machines. Each stands in exactly one plant and has a name that is unique within that plant.
- `component`: the four component codes. Failures and repairs point here, so a typo such as `comp9` is rejected.
- `technician` and `technician_assignment`: the staff, and which plants each one covers (many-to-many). A partial unique index allows at most one home plant per technician.
- `alert_rule`: the thresholds, stored as data, so a planner can see and change them instead of hunting for a number in Python code.
- `telemetry`: one reading per machine per hour. The full history is kept because the 7-day baseline cannot be computed from the latest reading alone. `UNIQUE (machine_id, ts)` makes re-loading safe.
- `error_event`, `failure_event`, `maintenance_event`: what happened to a machine and when. Each has its own table because they are different facts with different codes.
- `alert`: the record that a rule was breached, including the reason. At most one alert per machine and rule can be active at a time.
- `work_order`: the maintenance job, from `requested` to `closed`, with the technician's note once it is done.
- `quarantine`: bad rows are kept, not silently dropped, so the team can see what was rejected and why.

**Composite foreign keys.** A normal foreign key says "this ID must exist over there". A composite foreign key says
"this ID *and this machine* must exist together over there". There are four:

| Table, columns | Points at | What it prevents |
|---|---|---|
| `machine (model, plant_id)` | `plant_machine_type (source_model, plant_id)` | A machine in a plant that does not host its type, e.g. a machining centre in Düsseldorf |
| `alert (telemetry_id, machine_id)` | `telemetry (telemetry_id, machine_id)` | An alert that claims a reading from a different machine triggered it |
| `work_order (alert_id, machine_id)` | `alert (alert_id, machine_id)` | A work order for machine 1 that points at machine 2's alert |
| `maintenance_event (work_order_id, machine_id)` | `work_order (work_order_id, machine_id)` | A repair record linked to another machine's work order |

Two details worth knowing. SQLite can only point at a pair that is unique in the parent table, which is why `telemetry`,
`alert` and `work_order` each carry an extra `UNIQUE (<id>, machine_id)`. And when the nullable column is empty (an alert
with no triggering reading, a work order raised from an operator report), there is nothing to compare, so the check is skipped.

**Normalization in plain words.** Every fact is stored once and referenced by key. If each of the 100 machine rows carried
the plant's name and headcount, renaming a plant would mean editing dozens of rows and risking disagreement between them.
With a `plant` table it is one row. If error codes were columns (`error1`, `error2`, ...), a machine with a sixth kind of
error would need a new column; as rows in `error_event` it needs only a new row. Many-to-many relationships get their own
table, because a single column cannot hold a list. `alert.machine_id` and `work_order.machine_id` are kept on purpose
even though they could be derived: the composite foreign keys need them to prove that linked records belong to the same machine.

## 2. Build and verify

```
uv run python tests/test_schema.py          # 82 schema tests, in memory
uv run python ingest.py --rebuild           # builds machinex.db from schema.sql + seed.sql + the CSVs
```

Every connection (loader, app, Datasette) must run `PRAGMA foreign_keys = ON;`. SQLite
does **not** enforce foreign keys by default. `test_without_pragma_bad_data_gets_in` proves it.

## 3. Tables at a glance

| Group | Table | One row is... | Filled by |
|---|---|---|---|
| Company | `plant` | one of the five RICE & SHINE sites | seeded in `schema.sql` (case brief) |
| Company | `machine_type` | a kind of equipment, linked to a source model code | seeded in `schema.sql` |
| Company | `plant_machine_type` | "this plant hosts this machine type" | seeded in `schema.sql` |
| Company | `product_series` | a product series and the plant that assembles it | seeded in `schema.sql` |
| Company | `plant_supply` | goods flowing from one plant to another | seeded in `schema.sql` |
| Reference | `machine` | one monitored machine in a plant | `ingest.py` (source `PdM_machines.csv`) |
| Reference | `component` | a component code (comp1..comp4) | seeded in `schema.sql` |
| Reference | `technician` | a maintenance technician | `seed.sql` (fictional staff) |
| Reference | `technician_assignment` | "this technician covers this plant" | `seed.sql` |
| Reference | `alert_rule` | a configurable alert rule | seed data (Person 5) |
| Source history | `telemetry` | one hourly sensor reading | `ingest.py` (`PdM_telemetry.csv`) |
| Source history | `error_event` | one logged error code | `ingest.py` (`PdM_errors.csv`) |
| Source history | `failure_event` | one component failure | `ingest.py` (`PdM_failures.csv`) |
| Source history | `maintenance_event` | one maintenance/replacement | `ingest.py` (`PdM_maint.csv`) |
| Workflow | `alert` | one breach of a rule | alert logic (Person 5) |
| Workflow | `work_order` | one maintenance job | application (Person 7) |
| Data quality | `quarantine` | one CSV row that failed validation, with the reason | `ingest.py` |

## 4. Table details

Format for all timestamps: `YYYY-MM-DD HH:MM:SS` as TEXT. No table uses `CURRENT_TIMESTAMP`
because the data is from 2015; callers always supply the time.

### plant
| Column | Type | Rules | Meaning |
|---|---|---|---|
| plant_id | INTEGER | PK | 1 Düsseldorf, 2 Gütersloh, 3 Bielefeld, 4 Cologne, 5 Frankfurt |
| city | TEXT | NOT NULL, UNIQUE, not blank | Plant location |
| state | TEXT | `NRW` or `Hesse` | Four plants in NRW, Frankfurt in Hesse |
| role | TEXT | NOT NULL, not blank | What the plant does |
| employees | INTEGER | integer, > 0 | About, from the case brief |
| site_area_m2 | INTEGER | integer, > 0 | Site area in m² |

### machine_type
| Column | Type | Rules | Meaning |
|---|---|---|---|
| machine_type_id | INTEGER | PK | |
| source_model | TEXT | NOT NULL, UNIQUE | Source code: `model1` CNC machining centre, `model2` test bench, `model3` hydraulic assembly fixture, `model4` assembly-line station |
| name | TEXT | NOT NULL, UNIQUE | Display name |
| short_name | TEXT | NOT NULL, UNIQUE | Used in machine names, e.g. `Machining Centre` |
| description | TEXT | nullable | |

### plant_machine_type
| Column | Type | Rules | Meaning |
|---|---|---|---|
| source_model | TEXT | PK part, FK to machine_type | |
| plant_id | INTEGER | PK part, FK to plant | |

Hosting (from the case brief): machining centres only in Gütersloh; test benches in Düsseldorf,
Gütersloh, Bielefeld and Cologne; hydraulic fixtures in Düsseldorf, Bielefeld and Cologne; assembly-line
stations in Düsseldorf, Bielefeld, Cologne and Frankfurt.

### product_series
| Column | Type | Rules | Meaning |
|---|---|---|---|
| series_code | TEXT | PK, not blank | `RS-T`, `RS-H`, `RS-D`, `RS-C`, `PARTS` |
| category | TEXT | NOT NULL | e.g. "Pneumatic grain drill" |
| product_line | TEXT | `RICE`, `GRAIN` or NULL | NULL for the spare-parts line |
| example_models | TEXT | nullable | |
| assembly_plant_id | INTEGER | NOT NULL, FK to plant | Where the series is assembled |
| annual_capacity | INTEGER | NULL or integer > 0 | NULL where the case brief states none |

### plant_supply
| Column | Type | Rules | Meaning |
|---|---|---|---|
| supplier_plant_id | INTEGER | PK part, FK to plant | Sending plant |
| receiver_plant_id | INTEGER | PK part, FK to plant, not equal to supplier | Receiving plant |
| goods | TEXT | NOT NULL | What flows |

### machine
| Column | Type | Rules | Meaning |
|---|---|---|---|
| machine_id | INTEGER | PK | Same ID as source `machineID` |
| model | TEXT | NOT NULL, FK to machine_type(source_model) | Source `model1`..`model4` |
| age_years | INTEGER | NOT NULL, integer, >= 0 | Machine age in years |
| plant_id | INTEGER | NOT NULL, FK to plant | Plant the machine stands in |
| machine_name | TEXT | NOT NULL, unique per plant | e.g. `Machining Centre 3` |

Composite FK `(model, plant_id)` to `plant_machine_type`: the plant must host the machine's type.
`ingest.py` assigns plant and name with a fixed rule (see [data-contract.md](data-contract.md)).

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
| specialty | TEXT | nullable | e.g. Mechanical, Hydraulics |
| is_active | INTEGER | 0 or 1, default 1 | Still available for assignment |

### technician_assignment
| Column | Type | Rules | Meaning |
|---|---|---|---|
| technician_id | INTEGER | PK part, FK to technician | |
| plant_id | INTEGER | PK part, FK to plant | A plant the technician covers |
| is_home_plant | INTEGER | 0 or 1, default 0 | At most one home plant per technician (partial unique index) |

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
| error_code | TEXT | NOT NULL, `error1`..`error5` only (CHECK) | Source `error1`..`error5` |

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

### quarantine
| Column | Type | Rules | Meaning |
|---|---|---|---|
| quarantine_id | INTEGER | PK | |
| source_file | TEXT | NOT NULL | e.g. `PdM_telemetry.csv` |
| line_no | INTEGER | integer >= 1 | Line in the source file |
| raw_line | TEXT | NOT NULL | The rejected row as read |
| reason | TEXT | NOT NULL, not blank | Why it was rejected |

Unique: `(source_file, line_no)`, so re-loading a bad file does not quarantine its rows twice.

## 5. What the schema enforces and what it does not

| Rule | Where it lives |
|---|---|
| Valid values (status lists, sensor ranges, date format, numeric types) | `CHECK` constraints in `schema.sql` (Person 1) |
| No orphan records, same-machine consistency | Foreign keys incl. composite foreign keys (Person 1) |
| A machine only in a plant that hosts its type | Composite foreign key `machine (model, plant_id)` to `plant_machine_type` (Person 1) |
| At most one home plant per technician | Partial unique index `ux_technician_one_home_plant` (Person 1) |
| Work orders only for technicians covering the machine's plant | **Not enforced yet.** Candidate trigger for Person 5; Q7 lists the right technicians meanwhile |
| No duplicate readings/events, one active alert per rule | `UNIQUE` constraints and one partial unique index (Person 1) |
| **Legal status transitions** (e.g. `requested` straight to `closed` is illegal) | **Triggers, Person 5.** `CHECK` can see only the new row, not the old status, so it cannot enforce transitions. |
| Creating alerts when a reading breaches a rule | Alert logic/triggers (Person 5) |
| Malformed CSV rows never reaching the database | Validation in `ingest.py` and the `quarantine` table (Persons 2 and 3). The CHECKs are the backstop: a row the contract misses but a CHECK rejects is quarantined too. |

## 6. Normalization

- **1NF:** every column holds one atomic value, and there are no repeating groups such as `error1, error2, error3` columns. Many errors means many `error_event` rows.
- **2NF:** a table whose key is a single column cannot have a partial-key problem. The three junction tables (`plant_machine_type`, `technician_assignment`, `plant_supply`) have composite keys, and every other column in them (`is_home_plant`, `goods`) describes the whole pair, not one half of it. `component` and `product_series` use a text code as key and have the same property. The natural keys of the history tables (e.g. `(machine_id, ts)`) are enforced as `UNIQUE`.
- **3NF:** non-key columns depend only on the key. Machine details live only in `machine`; plant facts only in `plant`; machine-type names only in `machine_type`; component details only in `component`; rule thresholds only in `alert_rule`; technician details only in `technician`. Facts are stored once and referenced by key.
- **Many-to-many relationships get their own table:** a plant hosts several machine types and a type stands in several plants (`plant_machine_type`); a technician covers several plants (`technician_assignment`); plants supply each other (`plant_supply`).
- **Separation of concerns:** telemetry, errors, failures, maintenance, alerts and work orders are different facts with different lifecycles, so they are separate tables rather than one wide table.
- **Deliberate redundancy (be ready to explain this):** `alert.machine_id` and `work_order.machine_id` could be derived through other tables. They are kept on purpose, so the composite foreign keys can *prove* an alert, reading and work order belong to the same machine. This is a controlled trade-off, not an accident.

## 7. Design decisions and trade-offs

| Decision | Why | Cost / alternative |
|---|---|---|
| `component` lookup table (rather than free text) | Rejects typos, one place for component facts, supports Q3 | One extra table; seeded with 4 rows |
| Company facts seeded in `schema.sql` | Plants, types, products and supply links are fixed case facts; every fresh database (and every test) has them | Changing the case means editing `schema.sql` |
| Machine types mapped to the source `model1..4` codes | Keeps the source data unchanged and traceable | Four types only; the case brief's fifth profile (separate drill/header test benches) is merged into "test bench" |
| Wide `telemetry` table (volt, rotate, pressure, vibration as columns) | Every machine reports the same four channels hourly; simple, fast queries | A `sensor` registry with one row per reading would suit channels that differ by machine type (future work) |
| Surrogate `INTEGER PRIMARY KEY` plus `UNIQUE` natural key | Short stable IDs to reference; natural key gives idempotent loads | Slightly more storage than `WITHOUT ROWID` |
| Timestamps as TEXT in one fixed format | SQLite has no datetime type; the format sorts correctly and works with `datetime()` and `:as_of` | Needs the CHECK to prevent other formats |
| `typeof()` CHECKs on numeric columns | SQLite would otherwise store text such as `'abc'` in a REAL column | Slightly slower inserts |
| `ON DELETE RESTRICT` everywhere | History cannot be orphaned or silently deleted | Deleting needs deliberate order |
| Composite foreign keys with `machine_id` | Same-machine consistency enforced by the database | Extra unique index on `telemetry`, `alert`, `work_order` |
| Partial unique index on active alerts | One active alert per rule, no duplicates on re-import | Rule granularity may be refined with Person 5 |
| No extra indexes in `schema.sql` beyond those created by `UNIQUE` | The table design stays fixed; Person 4's query indexes live in `indexes.sql` and `ingest.py` creates them after the load | Person 4 justifies them with before/after query plans (T-16) |
| Strict `>= 0` on sensors | Matches the data contract (negative = invalid) | Would reject legitimately negative sensors if that ever applied |

## 8. Scale and growth

The delivered database holds all 100 machines from the source data, placed in the five plants:
about 876,100 telemetry rows, 3,919 errors, 761 failures and 3,286 maintenance records (about
100 MB). That is enough rows for a meaningful index benchmark (Person 4).

A sixth plant or a new machine type means inserting rows into `plant`, `machine_type` and
`plant_machine_type`, not redesigning tables. Machines and their history follow the same way.

## 9. Known limitations

- Sensor units are not specified by the source (see [data-contract.md](data-contract.md)).
- The source data is a public, simulated dataset from 2015. Placing its machines in RICE & SHINE plants is a documented mapping, not real company data.
- Timestamps are TEXT with no time-zone information.
- Status *transitions* are not enforced by this file alone (Person 5's triggers).
- `alert_rule` supports simple threshold and baseline-percent rules only.
- The `component` list is fixed at four components; new components must be inserted before use.
- `CHECK` expressions cost a little time on bulk inserts. Person 6's evaluation should record ingestion duration.

## 10. Open items to confirm with teammates

| With | Question |
|---|---|
| Person 5 | Are the status lists and the extra columns (`acknowledged_ts`, `closed_ts`, lifecycle timestamps) what your triggers need? Is "one active alert per rule" the right duplicate rule? |
| Person 2 | Done in `ingest.py`: `PRAGMA foreign_keys = ON`, `ON CONFLICT DO NOTHING`, `machine` loaded first. Please review. |
| Person 3 | [data-contract.md](data-contract.md) now states ranges (`>= 0`), the timestamp format, `error1..5` / `comp1..4`, and the plant mapping. Quarantined rows go to the `quarantine` table. Please review. |
| Person 4 | Which indexes does Q1 need? Q1 filters telemetry by a time window across all machines, which `UNIQUE (machine_id, ts)` cannot serve. Add an index only with before/after `EXPLAIN QUERY PLAN` evidence. |
| Person 5 | Should a trigger refuse a work order whose technician does not cover the machine's plant? |

## 11. Questions you may be asked (Person 1)

1. **Which constraint would you add first, and what invalid record does it prevent?** The foreign key from `telemetry.machine_id` to `machine`. It prevents a reading for a machine that does not exist.
2. **How does the schema know a machine is in the right plant?** The composite foreign key `(model, plant_id)` to `plant_machine_type`. A CNC machining centre in Frankfurt is rejected because Frankfurt does not machine parts.
3. **How does the schema make re-loading safe?** `UNIQUE (machine_id, ts)` plus `ON CONFLICT DO NOTHING`.
4. **Why are transitions not in your schema?** `CHECK` sees only the new row. Transitions need the old and new status, which is trigger territory (Person 5).
5. **What is the SQLite foreign-key gotcha?** Enforcement is off per connection until `PRAGMA foreign_keys = ON`.
6. **What is a composite foreign key, and why are there four?** It links on two columns at once, one of them `machine_id`. Each link then provably stays within one machine (or, for `machine`, within a plant that hosts its type). The four are listed in "The schema in plain words".
7. **Why 17 tables for this project?** Five hold company facts that the case brief describes (plants, machine types, products, supply), five are reference tables, four hold the loaded history, two hold the workflow, and one keeps rejected rows. Each answers a question in the case: where is a machine, which plants does a stop hurt, who can take the job, what did we reject.