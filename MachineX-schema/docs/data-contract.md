# Data contract

Owner: Person 3 (Data contract and generator). Enforced by: [`ingest.py`](../ingest.py) (validation and quarantine) and [`schema.sql`](../schema.sql) (CHECKs and foreign keys as the backstop).

This page says what a valid source row looks like, where the data comes from, and how the 100 source machines become RICE & SHINE machines. A row that breaks the contract is never silently dropped: it goes to the `quarantine` table with the reason.

## 1. Source and provenance

| Item | Value |
| --- | --- |
| Dataset | Microsoft Azure *Predictive Maintenance Modeling Guide* data (also on Kaggle as "Microsoft Azure Predictive Maintenance") |
| Nature | Public, **simulated** data: 100 machines, hourly telemetry for 2015, plus error, failure and maintenance logs |
| Fetched by | `data/download.py`, from a public GitHub mirror, into `data/raw/` (not committed) |
| Integrity | SHA-256 checksum per file, recorded in `data/download.py` on 2026-11-30 |
| Verified copy | The Kaggle copy ("Microsoft Azure Predictive Maintenance") matches all five SHA-256 checksums in `data/download.py` (checked 1 Dec 2026 by Myo Min Lin; checksums matched again on a second laptop the same day) |
| Story mapping | The 100 machines are read as production equipment in RICE & SHINE's five plants (section 4). Company facts come from [case-brief.md](case-brief.md) and are fictional |

## 2. Files and fields

All timestamps are text in the exact form `YYYY-MM-DD HH:MM:SS`, with no time zone. Each file must start with exactly the header shown, or the loader stops with a message.

### PdM_machines.csv: 100 rows

| Field | Type | Rule | Stored as |
| --- | --- | --- | --- |
| `machineID` | integer | >= 1, unique in the file | `machine.machine_id` |
| `model` | text | `model1`, `model2`, `model3` or `model4` | `machine.model` (links to `machine_type`) |
| `age` | integer | >= 0, in years | `machine.age_years` |

### PdM_telemetry.csv: 876,100 rows (100 machines x 8,761 hours)

| Field | Type | Rule | Stored as |
| --- | --- | --- | --- |
| `datetime` | timestamp | valid date and time in the exact format | `telemetry.ts` |
| `machineID` | integer | must exist in `PdM_machines.csv` | `telemetry.machine_id` |
| `volt` | number | finite, >= 0. **Unit not stated by the source**; read as drive supply voltage | `telemetry.volt` |
| `rotate` | number | finite, >= 0. **Unit not stated**; read as spindle or drive rotation speed | `telemetry.rotate` |
| `pressure` | number | finite, >= 0. **Unit not stated**; read as hydraulic or coolant pressure | `telemetry.pressure` |
| `vibration` | number | finite, >= 0. **Unit not stated**; read as vibration level | `telemetry.vibration` |

Natural key: `(machineID, datetime)`. A second row with the same key is skipped, not quarantined.

### PdM_errors.csv: 3,919 rows

| Field | Type | Rule | Stored as |
| --- | --- | --- | --- |
| `datetime` | timestamp | as above | `error_event.ts` |
| `machineID` | integer | must exist in `PdM_machines.csv` | `error_event.machine_id` |
| `errorID` | text | `error1` to `error5` | `error_event.error_code` |

Natural key: `(machineID, datetime, errorID)`, because several errors can occur in the same hour.

### PdM_failures.csv: 761 rows

| Field | Type | Rule | Stored as |
| --- | --- | --- | --- |
| `datetime` | timestamp | as above | `failure_event.ts` |
| `machineID` | integer | must exist in `PdM_machines.csv` | `failure_event.machine_id` |
| `failure` | text | `comp1` to `comp4` | `failure_event.component_code` |

### PdM_maint.csv: 3,286 rows

| Field | Type | Rule | Stored as |
| --- | --- | --- | --- |
| `datetime` | timestamp | as above. Starts in 2014, before the telemetry | `maintenance_event.ts` |
| `machineID` | integer | must exist in `PdM_machines.csv` | `maintenance_event.machine_id` |
| `comp` | text | `comp1` to `comp4` | `maintenance_event.component_code` |

The row counts were measured on the checksummed files. On 2026-11-30 the real data loaded with **0 rows quarantined**.

## 3. What happens to a bad row

| Problem | Example | Result |
| --- | --- | --- |
| Wrong number of fields | `2015-04-02 11:00:00,17,170.1,450.2` | quarantined: "expected 6 fields, found 4" |
| Not a number | vibration `abc` | quarantined: "vibration 'abc' is not a number" |
| Negative reading | vibration `-4.0` | quarantined: "must be a finite number >= 0" |
| Bad timestamp | `2015-13-01 06:00:00`, `31.03.2015 06:00` | quarantined: "is not YYYY-MM-DD HH:MM:SS" |
| Unknown machine | machineID `999` | quarantined: "machineID 999 is not in PdM_machines.csv" |
| Unknown code | `error9`, `comp9`, `model7` | quarantined: "is not a known code" |
| Duplicate of a loaded row | same machine and hour again | skipped by `ON CONFLICT DO NOTHING` |
| Passes these checks but breaks a database rule | (should not happen) | quarantined: "rejected by database: ..." |
| Missing file or wrong header | | the loader stops with a clear message; nothing from that file is committed |

`tests/fixtures/dirty/` holds one example of each problem (12 bad rows plus one duplicate). Run `uv run python ingest.py --raw tests/fixtures/dirty --db demo.db --rebuild` to watch the quarantine work.

## 4. From source machine to RICE & SHINE machine

The source data has no plants. MachineX places each machine with a fixed rule, so every rebuild gives every machine the same plant and name.

**Machine types** (seeded in `schema.sql`):

| Source code | Machine type | Hosted at |
| --- | --- | --- |
| `model1` | CNC machining centre | Gütersloh |
| `model2` | Test bench (gearbox, drill and header benches) | Düsseldorf, Gütersloh, Bielefeld, Cologne |
| `model3` | Hydraulic assembly fixture | Düsseldorf, Bielefeld, Cologne |
| `model4` | Assembly-line station (conveyor and cylinders) | Düsseldorf, Bielefeld, Cologne, Frankfurt |

**Placement rule** (`place_machines` in `ingest.py`): for each machine type, take its machines in `machineID` order and deal them in turn to the plants that host the type, in plant order. Names are the type's short name plus a counter per plant, for example `Machining Centre 3`.

**Result on the full data:** Düsseldorf 25 machines, Gütersloh 20, Bielefeld 24, Cologne 23, Frankfurt 8. Source machine 17 becomes **Machining Centre 3 in Gütersloh**, the machine in Tom's story.

The schema backs this up: the composite foreign key `machine (model, plant_id)` to `plant_machine_type` rejects any machine placed in a plant that does not host its type.

## 5. Open points

- The units of the four sensor channels are not published with the dataset. We report them as "unit not stated" and never invent one.
- The time stamps carry no time zone. MachineX treats them as plant local time.
- The data is from 2015, so every query takes an `:as_of` time instead of "now".
