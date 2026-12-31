# Web application development

Sebastian built the original interface: a map, factory floor and daily check-in page. Rayan wrote the calculation behind the check-in. Isa extended it into the current application in four steps.

| Date (2026) | Step | Result |
| --- | --- | --- |
| 3 December | Extended application | Analytics, risk, planning, 3D factory and OEE |
| 3 December | Story alignment | Approved plant and technician names, and 19 differences reviewed |
| 5 December | Official queries and work orders | Q1 to Q10 and the work-order workflow in the application |
| 15 December | Group feedback | Technician accounts, map as home page, simpler layout |

Security, sensor limits and alerts have their own reports: [security](security.md), [sensor limits](thresholds.md), [alerts](../DATABASE-AND-ALERTS.md).

## Problems and solutions

| Problem | Solution |
| --- | --- |
| Opening the check-in created tasks in the database | Viewing is read-only. An administrator saves tasks with **Record tasks** |
| Statistics could include data from after the selected day | Every calculation stops at the selected morning |
| The dataset has no machine states or production counts, so OEE cannot be calculated | A scenario generator creates them, and they are marked as simulated |
| Old plant names were still in use, so Q1 for Gütersloh returned nothing | Migration 005 applied the approved names |
| Some simulated technicians had two jobs at once | A trigger refuses overlapping jobs |
| Copying the SQL would create two versions to maintain | Both interfaces load the same `queries.sql` and `work_orders.sql` |
| A changed form could assign an unsuitable technician | The server checks plant coverage again |
| Technicians had no view of their own work | Each technician account is linked to one technician and shows only assigned work |

## Implementation

- **Own database copy.** The application never changes `machinex.db`. [Migrations](../DATABASE-AND-ALERTS.md#application-database) add its tables.
- **Shared rules.** The input checks, work-order SQL and status trigger are the same as in Datasette.
- **Repeatable scenarios.** The generator uses a fixed seed. Recorded failures keep their real start times.
- **Status colours.** Green is normal, yellow needs an inspection, red needs maintenance and grey has too little data.

## Verification

- The final version passed 291 backend tests (1 skipped) and 22 browser tests. See [testing](../TESTING.md).
- Q1 returns the same ten rows in both interfaces.
- The OEE calculation matched a worked example and a separate calculation from the raw data.
- Deleting later data did not change the results for an earlier day.
- The original history tables stayed identical.

## Limitations

- The source data is simulated, so good results do not prove accuracy on real machines.
- The risk score is a ranking, not a probability.
- The factory layout is schematic.
- A maintenance plan does not become a work order automatically.
- There are no notifications, live machine connections or machine learning.
- Creating work orders was not tested on the live site, to keep test records out of it.

## AI consultation and review

The [AI log](../../MachineX-schema/docs/ai-log.md) has no entry for this work, so the prompts and reviews are not documented. The original alignment report refers to a "session" that ran commands, which suggests an AI coding tool. Claude Code was used to merge and shorten these reports.

## Contributions

- [Sebastian Soon](../CONTRIBUTIONS.md#sebastian-soon): original user interface
- [Slassi Rayan](../CONTRIBUTIONS.md#slassi-rayan): check-in calculation, story and approved names
- [Isa Babayev](../CONTRIBUTIONS.md#isa-babayev): extended application, migrations, technician accounts and tests
- [Aron Grudaj](../CONTRIBUTIONS.md#aron-grudaj): work-order status trigger
- [Sanjay Pachan Maheshwari](../CONTRIBUTIONS.md#sanjay-pachan-maheshwari): first version of the queries, integration into `main`

## Learning goals

- [Build a usable interface on a database](../LEARNING-GOALS.md#8-build-a-usable-interface-on-a-database)
- [Evaluate honestly](../LEARNING-GOALS.md#7-evaluate-honestly)
- [Work as a team](../LEARNING-GOALS.md#9-work-as-a-team)

Original reports: [extended application](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/industrial-intelligence/FINAL-REPORT.md), [alignment](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/industrial-intelligence/ALIGNMENT-REPORT.md), [queries and work orders](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/interface/MACHINEX-P7-INTEGRATION-REPORT.md), [technician access](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/GROUP-FEEDBACK-INTERFACE-AND-TECHNICIAN-ACCESS.md), [integration notes](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/industrial-intelligence/integration-notes.md).
