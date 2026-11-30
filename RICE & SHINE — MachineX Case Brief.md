# RICE & SHINE — MachineX Case Brief

Nov 26, 2026 · @Rayan

## Background

RICE & SHINE was founded in 2011 in Ahlen, NRW, by Dr.-Ing. Katharina Brenner, an agricultural engineer who had worked on seeder drivetrains. On a visit to the Mekong Delta she saw that European makers offered mature grain-seeding machines but weak rice transplanters. She started with six engineers in a rented workshop, building a compact self-propelled rice transplanter. The name is a pun on "rice and sunshine", and on making rice farmers' work shine.

## Current state of the company (2025)

RICE & SHINE now has about 180 employees, builds roughly 900 machines a year, and exports about 55% of them. It grew one small plant at a time, so it runs five small sites rather than one large factory. Four of the sites lie within about 60 km of each other in the Münsterland/Soest region, which lets them share staff, logistics and suppliers. The fifth, Lauingen in Bavaria, serves customers in southern Germany and Austria.

The grain drills (RS-D) and combine headers (RS-C) bring in the cash that funds rice R&D. In the database, every product carries a `product_line` of either `RICE` or `GRAIN`.

## Machine catalog and production

Four product series and one spare-parts line are built across the five plants. Every product is assembled at exactly one plant, which gives the schema a clean Product–Plant relationship.

| Series | Example models | Category | Product line | Built at | Capacity (units/year) | Main markets |
| --- | --- | --- | --- | --- | --- | --- |
| RS-T | RS-T6, RS-T8 | Ride-on rice transplanter | RICE | Plant 1 Ahlen | \~350 | Italy, Spain, Southeast Asia |
| RS-H | RS-H8 | Tracked rice combine harvester | RICE | Plant 4 Soest | not stated | Southeast Asia, southern Europe |
| RS-D | RS-D300, RS-D450 | Pneumatic grain drill | GRAIN | Plant 3 Beckum (southern fit-out at Plant 5 Lauingen) | \~300 | Germany, France, Poland |
| RS-C | RS-C600 (5.5 m / 7.5 m) | Combine header, fits Claas and John Deere | GRAIN | Plant 4 Soest (southern fit-out at Plant 5 Lauingen) | \~250 sets incl. attachments | Europe |
| Spare parts | Gearbox series A, seed-metering modules | Drivetrain and metering components | — | Plant 2 Warendorf (depot at Plant 5 Lauingen) | not stated | Global after-sales |

## Problem statement

RICE & SHINE maintains its machines by the calendar, not by their condition. Technicians follow a fixed inspection route through all five plants and check every machine on schedule, whether it is healthy or not. Because nobody measures condition continuously, failures look random. Meanwhile, the technicians spend much of their time driving between plants to inspect machines that are running fine.

The result is unplanned downtime, wasted maintenance capacity, and spare parts held in the wrong places. The early warning signs are there, but nobody captures them, so they are missed until a fault stops production.

## Example: technician Stefan in Warendorf

Stefan is one of two technicians covering Plant 2 in Warendorf, where the gearbox machining line runs three shifts. On Tuesday he follows his route. He checks coolant and drive belts on six machining centres in Warendorf, logs everything as "OK", and drives on to Beckum to repeat the checklist. Nothing is wrong with any of those machines.

Meanwhile, the spindle bearing on Machining Centre 3 has been running 4 °C hotter than normal for eleven days, and its vibration has shifted. No sensor records it. On Thursday night the bearing seizes:

- The line stops for 19 hours and two batches of gearbox housings are scrapped.
- Ahlen's transplanter line runs short of gearboxes the following week.
- Stefan spends the weekend on the emergency repair, so the Beckum test-bench inspection is cancelled. That bench fails two weeks later.

Stefan is not careless. He is overstretched and sent to the wrong machines. The bearing warned for eleven days, but the warning was never captured or turned into a work order.

## Our solution: MachineX

MachineX replaces fixed patrol routes with condition-based maintenance. The machines report their own condition, the database flags the ones drifting away from normal, and each flag becomes a work order for the right technician at the right plant.

1. **Capture.** Read sensor values from existing PLCs and drives over OPC UA. Add low-cost vibration and temperature sensors to older machines.
2. **Detect.** Record a baseline per machine during 4–6 weeks of normal running: mean and standard deviation per feature, at a known load. A reading counts as abnormal when it leaves that baseline band.
3. **Act.** A trigger opens a maintenance ticket only when the anomaly persists beyond a set time window. Urgency is **warning** (plan it for the next stop) or **critical** (stop and inspect now). The ticket goes to a technician assigned to that plant.

Technicians stop patrolling and start handling confirmed alerts. Their day changes from "inspect N machines" to "handle M confirmed alerts", where M is much smaller than N. False alarms destroy trust fastest, so the persistence rule matters more than sensitivity.

**Project scope:** in the course project, detection is baseline-deviation rules written in SQL. Multi-model machine learning (Isolation Forest, autoencoders, majority voting) is future work.

**Data MachineX collects**

| Data type | Source | Unit | Typical equipment |
| --- | --- | --- | --- |
| Vibration | Accelerometers on bearing housings and spindles | mm/s RMS | Machining centres, gearbox test benches |
| Temperature | Thermocouples or infrared sensors | °C | Spindles, gearboxes, hydraulic units, motors |
| Current / power | Current transformers or drive data | A / kW | All electric equipment |
| Pressure / flow | Pressure and flow sensors | bar / l/min | Hydraulic fixtures, test benches |
| Cycle count / runtime | PLC counters | count / h | Assembly-line cylinders, conveyors |
| Operating state | PLC: speed, load, process step | rpm, %, code | All machines, so a high-load reading is not mistaken for a fault |

Every reading is stored with its sensor, timestamp, value and a quality flag.

## One general database for every machine type

One schema serves every machine type. A machine type defines which sensors it carries and what its baseline looks like, so adding a new kind of machine means adding rows, not tables.

**Core tables**

| Table | Purpose | Key fields |
| --- | --- | --- |
| `Plant` | The five sites | plant\_id, name, city, state, employees, role |
| `MachineType` | One row per kind of equipment | type\_id, name, description |
| `Machine` | Each physical machine | machine\_id, plant\_id, type\_id, name, install\_year |
| `Sensor` | Sensor and data-source registry | sensor\_id, machine\_id, data\_type, unit, sampling\_interval, protocol |
| `SensorReading` | The time series | reading\_id, sensor\_id, ts, value, quality\_flag |
| `MachineBaseline` | Normal-condition values | machine\_id, feature\_name, mean, std, updated\_at |
| `AnomalyEvent` | A reading outside its baseline band | anomaly\_id, machine\_id, detected\_at, severity, status |
| `MaintenanceTicket` | The work order | ticket\_id, anomaly\_id, technician\_id, priority, status, created\_at, resolved\_at |
| `Technician` | Maintenance staff | technician\_id, name, specialty |
| `TechnicianAssignment` | Who covers which plant | technician\_id, plant\_id |

**Profile per machine type** (a proposal for the team to confirm)

| Machine type | Found at | Sensors fitted | Failure it warns about |
| --- | --- | --- | --- |
| CNC machining centre | Plant 2 Warendorf | Spindle vibration, bearing temperature, spindle current | Spindle bearing wear (Stefan's case) |
| Gearbox test bench | Plant 2 Warendorf, Plant 1 Ahlen | Vibration, oil temperature, drive current | Gear and bearing wear |
| Drill and header test bench | Plant 3 Beckum, Plant 4 Soest | Pressure, vibration, temperature | Hydraulic leaks, bearing wear |
| Hydraulic assembly fixture | Plants 1, 3 and 4 | Pressure, oil temperature, cycle count | Pump wear, leaks |
| Assembly-line conveyor and cylinders | Plants 1, 3, 4 and 5 | Cycle count, motor current | Cylinder seal wear, motor overload |

Every profile also records operating state (speed, load, process step), so each baseline is compared at the same load.

## Relationships to each site

Warendorf is the pilot because a stop there starves three other plants. That dependency is why Stefan's bearing failure reached Ahlen a week later.

&#91;embedded content: RICE & SHINE site network · 5 plants\]

Arrows show parts and products moving between sites. The flows into Lauingen are inferred from its fit-out role, so confirm them with the team.

| Plant | City | Employees | Role | Machine types monitored |
| --- | --- | --- | --- | --- |
| 1 | Ahlen, NRW (HQ) | \~62 | Transplanter final assembly, R&D, sales | Gearbox test bench, hydraulic fixtures, assembly line |
| 2 | Warendorf, NRW | \~28 | Gearbox and drivetrain machining, seed-metering parts | CNC machining centres, gearbox test bench |
| 3 | Beckum, NRW | \~34 | RS-D grain drill assembly and testing | Drill test bench, hydraulic fixtures, assembly line |
| 4 | Soest, NRW | \~30 | RS-C headers, attachments, RS-H8 combine | Header test bench, hydraulic fixtures, assembly line |
| 5 | Lauingen, Bavaria | \~18 | Southern fit-out, spare-parts depot | Assembly line |

**How the tables link the sites**

| Relationship | Type | What it means |
| --- | --- | --- |
| Plant → Machine | 1 : n | Every machine stands in exactly one plant |
| MachineType → Machine | 1 : n | A machine inherits its sensor profile from its type |
| Machine → Sensor → SensorReading | 1 : n : n | Readings belong to one sensor on one machine |
| Machine → MachineBaseline | 1 : n | One baseline per feature per machine |
| Machine → AnomalyEvent | 1 : n | Anomalies are recorded per machine, and through it per plant |
| AnomalyEvent → MaintenanceTicket | 1 : 0..1 | The trigger opens at most one ticket per anomaly |
| Technician ↔ Plant | n : m via `TechnicianAssignment` | NRW specialists cover several plants. A ticket goes to a technician assigned to the machine's plant |
| Product → Plant | n : 1 | Each product series is assembled at one plant |
| Plant ↔ Plant | n : m via `PartsTransfer` | Supplier plant, receiving plant, part, quantity, date. Shows which plants a stop in Warendorf affects |
