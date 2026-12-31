# Project charter: MachineX for RICE & SHINE

Owner: Person 8 (Product Owner). Background and site details: [case-brief.md](case-brief.md). Story and pitch: [story.md](story.md).

## 1. Organisation and case

RICE & SHINE builds rice transplanters, grain drills and combine headers in five small plants, four in NRW and one in Hesse (about 180 employees). Maintenance runs by the calendar: technicians drive a fixed inspection route and check healthy machines while degrading ones go unnoticed. MachineX is a local-first SQLite system that ranks the 100 monitored machines by how far they drift from their own normal, so technicians go to the right machine first.

## 2. Actors

| Actor | Role | What they need from MachineX |
| --- | --- | --- |
| Tom Brown | Maintenance technician, Plant 2 Gütersloh (also covers Bielefeld) | This morning's risk list for his plants; one machine's recent history before he drives there |
| Max Park | Maintenance coordinator, HQ Düsseldorf | The risk list across all five plants, open work orders, who covers which plant |
| Shift lead, Gütersloh machining line | Production | A way to report a problem on a machine (a work order with source `operator_report`) |
| Dr.-Ing. Katharina Brenner | Founder and managing director | A monthly downtime and failure summary per plant and product line. Read only, never the live database |

## 3. Business areas

Condition monitoring, maintenance execution, management reporting.

## 4. Workflows and their states

- **Alert:** `open` → `acknowledged` → `resolved` or `dismissed`. Opened when a reading breaches an `alert_rule`. At most one active alert per machine and rule.
- **Work order:** `requested` → `planned` → `in_progress` → `done` → `closed`, with `in_progress` ↔ `waiting_parts`. A work order beyond `requested` needs a technician; `done` and `closed` need a note.
- **Monthly report:** the operational database is exported to Parquet, then the report runs in DuckDB and goes to the managing director. One direction only.

## 5. Use cases as named queries

All in [`queries.sql`](../queries.sql), available as forms in Datasette (`uv run python serve.py`).

| ID | Query | Decision it supports | Who |
| --- | --- | --- | --- |
| Q1 | `q1_morning_risk_list(as_of, plant)`, the headline query | Which machine gets a technician first | Tom, Max |
| Q2 | `q2_machine_history(machine_id, as_of)` | What to check before arriving at the machine | Tom |
| Q3 | `q3_component_overdue(as_of, plant)` | Which preventive replacement to plan | Max |
| Q4 | `q4_errors_before_failure` | Which error codes deserve an alert rule | Max |
| Q5 | `q5_open_work_orders_aging(as_of)` | Which work orders to escalate | Max |
| Q6 | `q6_technician_workload` | Who gets the next job | Max |
| Q7 | `q7_technicians_for_machine(machine_id)` | Which technicians may take a work order for this machine | Max |
| Q8 | `q8_supply_impact(plant)` | Which plants and products a stop affects | Max, Katharina Brenner |
| Q9, Q10 | `q9_plant_overview`, `q10_quarantine_report` | What is monitored where; which source rows were rejected | everyone |

**The first query, said out loud:** "Which machines had the most errors and the biggest vibration rise above their own 7-day baseline in the last 24 hours, and have no open work order?" On Tuesday 31 March 2015 at 06:00 it returns Machining Centre 3 in Gütersloh first: 3 errors, vibration +31.9%. Its components fail the next morning.

## 6. The slice, and where the data lives

**Slice:** source CSVs → `ingest.py` → `machinex.db` → Q1 → Datasette form. Then the alert trigger and the work order.

**Where the data lives:** one SQLite file on the maintenance office PC in Düsseldorf. The shop-floor networks are kept separate from the internet, the machine data is confidential to the company, and the list must work offline. A monthly export to Parquet feeds the DuckDB report. There is no PostgreSQL server: there is one writer and no remote user.

**Scale:** 100 machines in 5 plants, about 884,000 rows after ingestion (876,100 telemetry rows).

## 7. Cut list (what we deliberately leave out)

These are things a real maintenance system could have, but we chose not to build them in this project, so that the core works well and stays explainable.

- Machine-learning detection (Isolation Forest, autoencoders, model voting). Detection is SQL baselines.
- Live machine connections (OPC UA, MQTT), streaming, temperature sensors.
- Logins, user accounts, a mobile app.
- Spare-parts purchasing and a parts stock ledger.
- A PostgreSQL server or cloud copy.

**What changed later:** the web application added user accounts and a hosted, read-only demonstration. The course version still runs locally on one SQLite file.

## 8. Roles

See [team.md](team.md).
