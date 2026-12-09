# RICE & SHINE: MachineX Case Brief

Nov 26, 2026 · @Rayan

## Background

RICE & SHINE was founded in 2011 in Düsseldorf, NRW, by Dr.-Ing. Katharina Brenner, an agricultural engineer who had worked on seeder drivetrains. On a visit to the Mekong Delta she saw that European makers offered mature grain-seeding machines but weak rice transplanters. She started with six engineers in a rented workshop, building a compact self-propelled rice transplanter. The name is a pun on "rice and sunshine", and on making rice farmers' work shine.

## Current state of the company (2025)

RICE & SHINE now has about 180 employees, builds roughly 900 machines a year, and exports about 55% of them. It grew one small plant at a time, so it runs five small sites rather than one large factory. Four of the sites are in North Rhine-Westphalia (NRW): two pairs of nearby plants, Gütersloh and Bielefeld in the east and Düsseldorf and Cologne on the Rhine. Being in the same state lets them share staff, logistics and suppliers. The fifth, Frankfurt in Hesse, serves customers in southern Germany and Austria.

The grain drills (RS-D) and combine headers (RS-C) bring in the cash that funds rice R&D. In the database, every product carries a `product_line` of either `RICE` or `GRAIN`.

## Machine catalog and production

Four product series and one spare-parts line are built across the five plants. Every product is assembled at exactly one plant, which gives the schema a clean Product–Plant relationship.

| Series | Example models | Category | Product line | Built at | Capacity (units/year) | Main markets |
| --- | --- | --- | --- | --- | --- | --- |
| RS-T | RS-T6, RS-T8 | Ride-on rice transplanter | RICE | Plant 1 Düsseldorf | \~350 | Italy, Spain, Southeast Asia |
| RS-H | RS-H8 | Tracked rice combine harvester | RICE | Plant 4 Cologne | not stated | Southeast Asia, southern Europe |
| RS-D | RS-D300, RS-D450 | Pneumatic grain drill | GRAIN | Plant 3 Bielefeld (southern fit-out at Plant 5 Frankfurt) | \~300 | Germany, France, Poland |
| RS-C | RS-C600 (5.5 m / 7.5 m) | Combine header, fits Claas and John Deere | GRAIN | Plant 4 Cologne (southern fit-out at Plant 5 Frankfurt) | \~250 sets incl. attachments | Europe |
| Spare parts | Gearbox series A, seed-metering modules | Drivetrain and metering components | none | Plant 2 Gütersloh (depot at Plant 5 Frankfurt) | not stated | Global after-sales |

## Problem statement

RICE & SHINE maintains its machines by the calendar, not by their condition. Technicians follow a fixed inspection route through all five plants and check every machine on schedule, whether it is healthy or not. Because nobody measures condition continuously, failures look random. Meanwhile, the technicians spend much of their time driving between plants to inspect machines that are running fine.

The result is unplanned downtime, wasted maintenance capacity, and spare parts held in the wrong places. The early warning signs are there, but nobody captures them, so they are missed until a fault stops production.

## Example: technician Tom in Gütersloh

Tom Brown is one of two technicians covering Plant 2 in Gütersloh, where the gearbox machining line runs three shifts. On Tuesday he follows his route. He checks coolant and drive belts on six of the plant's sixteen machining centres, logs everything as "OK", and drives on to Bielefeld to repeat the checklist. Nothing is wrong with any of those machines.

Meanwhile, Machining Centre 3 has been logging errors and its vibration has risen about 30% above its own normal level. Nobody is looking. The next morning two of its components fail:

- The line stops and two batches of gearbox housings are scrapped.
- Düsseldorf's transplanter line runs short of gearboxes the following week.
- Tom spends the weekend on the emergency repair, so the Bielefeld test-bench inspection is cancelled. That bench fails two weeks later.

Tom is not careless. He is overstretched and sent to the wrong machines. The machine warned in advance, but the warning was never captured or turned into a work order.

**The same moment in MachineX.** Replaying the sensor data for Tuesday 31 March 2015 at 06:00, query Q1 ranks Machining Centre 3 first of all 100 machines: 3 errors in the last 24 hours and vibration 31.9% above its 7-day baseline. Its components fail at 06:00 the next day. With MachineX, Tom would have gone there first.

## Our solution: MachineX

MachineX replaces fixed patrol routes with condition-based maintenance. The machines report their own condition, the database ranks the ones drifting away from normal, and each confirmed warning becomes a work order for a technician who covers that plant.

1. **Capture.** Every monitored machine reports four sensor channels once an hour, and logs its error codes, failures and component replacements. In a real rollout the values come from the machines' PLCs and drives over OPC UA, plus low-cost sensors on older machines.
2. **Detect.** Each machine is compared with its own recent past: the last 24 hours against the 7 days before. Machines with new errors and rising vibration come first (Q1). Thresholds for alerts are stored as data in `alert_rule`, not in code.
3. **Act.** A breach opens an alert; the planner turns it into a work order for a technician who covers that plant (Q7). The database refuses inconsistent work orders, for example a work order closed without a technician's note.

Technicians stop patrolling and start handling confirmed warnings. Their day changes from "inspect N machines" to "handle the M machines at the top of the list", where M is much smaller than N. False alarms destroy trust fastest, so a warning should persist before it becomes a work order.

**Project scope:** detection uses baseline comparisons written in SQL. Multi-model machine learning (Isolation Forest, autoencoders, majority voting), live OPC UA connections and temperature sensors are future work.

**Data MachineX collects**

| Data | Stored in | How often | Notes |
| --- | --- | --- | --- |
| Voltage (drive supply) | `telemetry.volt` | hourly | unit not stated in the source data |
| Rotation speed (spindle or drive) | `telemetry.rotate` | hourly | unit not stated in the source data |
| Pressure (hydraulic or coolant) | `telemetry.pressure` | hourly | unit not stated in the source data |
| Vibration | `telemetry.vibration` | hourly | unit not stated in the source data |
| Error codes `error1`–`error5` | `error_event` | when they occur | non-breaking warnings from the machine |
| Component failures `comp1`–`comp4` | `failure_event` | when they occur | the machine stopped |
| Component replacements | `maintenance_event` | when they occur | scheduled and after failures |

The source is a public, simulated predictive-maintenance dataset with 100 machines (see [data-contract.md](data-contract.md)). MachineX reads those machines as RICE & SHINE's production equipment.

## One general database for every machine type

One schema serves every machine type. Each machine has a type and a plant, and every type reports the same four channels, so adding a new machine or a new kind of machine means adding rows, not tables. Full details: [schema.md](schema.md) and [er-diagram.md](er-diagram.md).

**Core tables**

| Table | Purpose | Key fields |
| --- | --- | --- |
| `plant` | The five sites | plant_id, city, state, role, employees, site_area_m2 |
| `machine_type` | One row per kind of equipment | machine_type_id, source_model, name, short_name |
| `plant_machine_type` | Which plant hosts which machine type | source_model, plant_id |
| `machine` | Each monitored machine | machine_id, model, plant_id, machine_name, age_years |
| `telemetry` | The hourly time series | machine_id, ts, volt, rotate, pressure, vibration |
| `error_event`, `failure_event`, `maintenance_event` | What happened to each machine | machine_id, ts, error or component code |
| `alert_rule` | Thresholds stored as data | metric, operator, threshold, severity |
| `alert` | A breach of a rule | machine_id, alert_rule_id, triggered_ts, status |
| `work_order` | The maintenance job | machine_id, alert_id, technician_id, status, timestamps, note |
| `technician`, `technician_assignment` | Staff and the plants they cover | technician_id, plant_id, is_home_plant |
| `product_series`, `plant_supply` | What each plant builds and supplies | series_code, assembly_plant_id; supplier and receiver plant |
| `quarantine` | Source rows rejected by the loader, with the reason | source_file, line_no, reason |

**Profile per machine type**

| Machine type | Source code | Found at | Machines | Failure it warns about |
| --- | --- | --- | --- | --- |
| CNC machining centre | `model1` | Plant 2 Gütersloh | 16 | Spindle and bearing wear (Tom's case) |
| Test bench (gearbox, drill and header benches) | `model2` | Plants 1, 2, 3 and 4 | 17 | Gear, bearing and hydraulic wear |
| Hydraulic assembly fixture | `model3` | Plants 1, 3 and 4 | 35 | Pump wear, leaks |
| Assembly-line station (conveyor and cylinders) | `model4` | Plants 1, 3, 4 and 5 | 32 | Cylinder seal wear, motor overload |

All four types report voltage, rotation speed, pressure and vibration.

## Relationships to each site

Gütersloh is the pilot because a stop there starves three other plants. That dependency is why Tom's machine failure reached Düsseldorf a week later (query Q8).

```mermaid
flowchart TB
    W["Plant 2 Gütersloh<br/>gearbox and drivetrain machining<br/>20 machines, pilot site"]
    A["Plant 1 Düsseldorf (HQ)<br/>RS-T transplanter assembly<br/>25 machines"]
    B["Plant 3 Bielefeld<br/>RS-D grain drills<br/>24 machines"]
    S["Plant 4 Cologne<br/>RS-C headers, RS-H8 combine<br/>23 machines"]
    L["Plant 5 Frankfurt (Hesse)<br/>southern fit-out, spare-parts depot<br/>8 machines"]
    W -- "gearboxes, drivetrain parts" --> A
    W -- "seed-metering components" --> B
    W -- "gearboxes, drivetrain parts" --> S
    B -- "grain drills" --> L
    S -- "headers" --> L
```

Arrows are the rows of `plant_supply`. The flows into Frankfurt are inferred from its fit-out role, so confirm them with the team.

| Plant | City | Employees | Role | Machine types monitored |
| --- | --- | --- | --- | --- |
| 1 | Düsseldorf, NRW (HQ) | ~62 | Transplanter final assembly, R&D, sales | Test benches, hydraulic fixtures, assembly-line stations |
| 2 | Gütersloh, NRW | ~28 | Gearbox and drivetrain machining, seed-metering parts | CNC machining centres, test benches |
| 3 | Bielefeld, NRW | ~34 | RS-D grain drill assembly and testing | Test benches, hydraulic fixtures, assembly-line stations |
| 4 | Cologne, NRW | ~30 | RS-C headers, attachments, RS-H8 combine | Test benches, hydraulic fixtures, assembly-line stations |
| 5 | Frankfurt, Hesse | ~18 | Southern fit-out, spare-parts depot | Assembly-line stations |

**How the tables link the sites**

| Relationship | Type | What it means |
| --- | --- | --- |
| `plant` → `machine` | 1 : n | Every machine stands in exactly one plant |
| `machine_type` → `machine` | 1 : n | Every machine has one type |
| `plant` ↔ `machine_type` | n : m via `plant_machine_type` | A machine may only stand in a plant that hosts its type (composite foreign key) |
| `machine` → `telemetry`, `error_event`, `failure_event`, `maintenance_event` | 1 : n | Each reading or event belongs to one machine, and through it to one plant |
| `alert_rule` → `alert` ← `machine` | 1 : n | An alert is one rule breached on one machine |
| `alert` → `work_order` | 1 : n (optional) | A work order may come from an alert; it must be for the same machine |
| `technician` ↔ `plant` | n : m via `technician_assignment` | NRW specialists cover several plants; each technician has at most one home plant |
| `plant` → `product_series` | 1 : n | Each product series is assembled at one plant |
| `plant` ↔ `plant` | n : m via `plant_supply` | Which plants a stop in Gütersloh affects |
