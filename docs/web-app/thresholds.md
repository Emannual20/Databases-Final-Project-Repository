# Sensor limits

**At what value does a machine have a problem?** There is no single limit for all machines. Each machine is compared with its own average over the previous 7 days.

| Sensor | Problem when the 24-hour average is |
| --- | --- |
| Voltage | at least 8 % above normal |
| Rotation | at least 10 % below normal |
| Pressure | at least 15 % above normal |
| Vibration | more than 30 % above normal |

The limits are stored in the `alert_rule` table. They show unusual behaviour. They are not manufacturer or safety limits, because the dataset gives no units or technical limits.

## Calculation

**Limit = normal value × (1 + allowed change / 100)**

The recent average uses the last 24 readings. The normal value uses the 168 readings before them.

Example: machine 17 on 31 March 2015 at 06:00.

| Sensor | Normal | 24-hour average | Change | Limit | Result |
| --- | --- | --- | --- | --- | --- |
| Rotation | 453.89 | 366.59 | -19.23 % | 408.50 | Limit broken |
| Vibration | 39.31 | 51.86 | +31.91 % | 51.11 | Limit broken |
| Voltage | 175.97 | 168.36 | -4.32 % | 190.04 | Normal |
| Pressure | 100.79 | 101.29 | +0.50 % | 115.91 | Normal |

A broken limit leads to an inspection. With a matching error code, it leads to maintenance. A machine maintained in the last 7 days gets no task.

## Problems and solutions

| Problem | Solution |
| --- | --- |
| Most pages showed only a percentage | They now show the actual limit |
| Recently maintained machines looked faulty without explanation | The page explains why there is no task |
| The calculation existed in three places | The application's pages use one module, `thresholds.py` |
| The chart applied today's limit to earlier days | Each morning has its own limit |
| Missing data was skipped silently | The page shows a clear status |

## Implementation

`UI/backend/industrial/thresholds.py` calculates the limits, and `GET /api/machines/{id}/thresholds` returns them. The browser only displays the result.

## Verification

- The module gave the same tasks as Rayan's calculation for all 100 machines on all 358 mornings. This was tested with the earlier vibration limit of +15 %.
- Tests cover values below, at and above each limit, and missing data.

## Open decision

The vibration limit in use is +30 %, decided by the team on 6 December. The Trello card for T-13 still says +20 %. There is no page for editing limits.

## AI consultation and review

The [AI log](../../MachineX-schema/docs/ai-log.md) has no entry for this work. Claude Code was used to merge and shorten the reports.

## Contributions

- [Slassi Rayan](../CONTRIBUTIONS.md#slassi-rayan): original rules and calculation
- [Aron Grudaj](../CONTRIBUTIONS.md#aron-grudaj): vibration rule now in use
- [Isa Babayev](../CONTRIBUTIONS.md#isa-babayev): threshold module, charts and tests
- [Sanjay Pachan Maheshwari](../CONTRIBUTIONS.md#sanjay-pachan-maheshwari): implemented the later change to the vibration rule

## Learning goals

- [Answer business questions with SQL](../LEARNING-GOALS.md#3-answer-business-questions-with-sql)
- [Enforce rules in the database](../LEARNING-GOALS.md#5-enforce-rules-in-the-database)

Original reports: [threshold report](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/industrial-intelligence/THRESHOLD-REPORT.md), [threshold audit](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/industrial-intelligence/THRESHOLD-AUDIT.md).
