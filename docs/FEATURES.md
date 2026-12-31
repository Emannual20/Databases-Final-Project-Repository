# Features

What we built, as of the version on `main` after pull request #12 (16 December 2026).

| Area | Summary |
| --- | --- |
| [Data](#database-and-loading) | 17 tables and 876,100 sensor readings |
| [Queries](#queries) | Ten SQL queries for maintenance questions |
| [Alerts](#alerts-and-predictive-maintenance) | Two systems, for sudden faults and gradual wear |
| [Work orders](#work-orders-and-planning) | Assigned, tracked and checked by the database |
| [Interfaces](#interfaces) | Datasette and a web application |
| [Security](#access-and-security) | Public, technician and administrator access |

## Database and loading

- The schema refuses invalid data with keys, `CHECK` constraints and triggers.
- Loading the data again adds no duplicates.
- Faulty rows are kept in a separate table with the reason.

Details: [schema](../MachineX-schema/docs/schema.md), [data contract](../MachineX-schema/docs/data-contract.md)

## Queries

| Query | Question it answers |
| --- | --- |
| Q1 | Which machines need a technician first? |
| Q2 | What happened recently on this machine? |
| Q3 | Which components have gone longest without replacement? |
| Q4 | Which errors come before failures? |
| Q5 | Which open work orders are getting old? |
| Q6 | How busy is each technician? |
| Q7 | Which technicians cover this machine's plant? |
| Q8 | Which plants and products does a stop affect? |
| Q9 | What is monitored at each plant? |
| Q10 | Which source rows were rejected, and why? |

An index reduced Q1 from 101.8 ms to 2.1 ms. A monthly report uses Parquet and DuckDB.

Details: [evaluation](../MachineX-schema/docs/benchmarks/evaluation.md)

## Alerts and predictive maintenance

- **Immediate alerts:** a database trigger checks every new reading.
- **Daily check-in:** each morning, the last 24 hours are compared with the previous 7 days.
- **Recommendation:** an unusual change leads to an inspection. With a matching error code, it leads to maintenance.

Details: [database and alerts](DATABASE-AND-ALERTS.md), [sensor limits](web-app/thresholds.md)

## Work orders and planning

- Work orders can be created, assigned, updated and closed.
- Only technicians who cover the plant can be assigned.
- The database refuses illegal status changes.
- A calendar shows maintenance plans and warns about conflicts.

Details: [work orders](../MachineX-schema/docs/interface/WORK-ORDER-WORKFLOW.md)

## Interfaces

**Datasette** is the official course interface. It offers all queries as forms, with clear messages for wrong input. See the [interface documentation](../MachineX-schema/docs/interface/README.md).

**The web application** adds:

| Module | What it offers |
| --- | --- |
| Factory map and floor plan | Five plants and the status of every machine |
| 3D factory | Interactive view of each plant |
| Machine explorer and sensor analytics | Machine details, readings, limits and comparisons |
| Management overview and reports | Key figures, charts and printable reports |
| Risk and reliability | A ranking of machines, with reasons |
| Machine states and OEE | Simulated downtime and productivity |
| Database analytics | ER diagram, integrity checks and the ten queries |

Details: [web application documentation](web-app/README.md)

## Access and security

| Role | Access |
| --- | --- |
| Public reader | Can view, but not change anything |
| Technician | Sees assigned tasks and updates their own work orders |
| Administrator | Manages work orders, plans and alerts |

Details: [security](web-app/security.md)

## Testing

154 database, 291 application and 22 browser tests are recorded, with one application test skipped on a new installation. See [testing](TESTING.md).

## Problems and solutions

| Problem | Solution | Details |
| --- | --- | --- |
| Loading twice could create duplicates | Unique keys, and existing rows are skipped | [Loading](../MachineX-schema/docs/benchmarks/ingest-baseline.md) |
| Q1 read every sensor reading | An index for its time window | [Evaluation](../MachineX-schema/docs/benchmarks/evaluation.md) |
| Two alert systems closed each other's alerts | Each alert and rule has a clear owner | [Alerts](DATABASE-AND-ALERTS.md#problems-and-solutions) |
| Impossible dates gave results for another day | Input is checked first | [Error handling](../MachineX-schema/docs/interface/ERROR-HANDLING.md) |
| Anyone could change data on the live site | Visitors can only read | [Security](web-app/security.md) |
| The application used old plant names | A migration applied the approved names | [Development](web-app/development.md) |

## Open points

- The final vibration limit is still recorded as a group decision. The limit in use is +30 %.

## AI consultation and review

The [AI log](../MachineX-schema/docs/ai-log.md) records these uses:

| Member | Tool and task | Corrected or rejected |
| --- | --- | --- |
| Sanjay | Claude: schema v3, loader, queries, first documents | Wrong row counts after an error, and the date used for the Q1 example |
| Myo Min Lin | Codex: review of the loader | Rejected the advice to use only one machine |
| Rayan | Claude Code: *skipped* column in the loader | No error recorded |
| Jonathan | GPT6-Astra: Q1 analysis, indexing and testing | It suggested an index with the columns in the wrong order for Q1 |
| Aron | Gemini: sensor statistics, alert limits and risk weights | Alarms too sensitive, and too many machines marked as high risk |
| Jomarie | ChatGPT: database tests, monthly report check and translation | No error recorded |
| Htet | Claude Code: summaries of tasks and progress | No error recorded |
| Isa | Claude Code: alert systems | Conflicting rule IDs, old cached results and damaged text |
| Sebastian | Claude Code: project documentation | Credit for the original interface, and the focus of the main README |

Most of the web application is not covered.

## Contributions and learning goals

See the [contribution report](CONTRIBUTIONS.md) and [learning goals](LEARNING-GOALS.md).
