# Course interface test report

Tested by Isa Babayev on 5 December 2026 with Windows 11, Python 3.14.5, SQLite 3.50.4 and Datasette 0.65.6. The [testing guide](../../../docs/TESTING.md) has the current test numbers.

## Problems and solutions

| Problem | Solution |
| --- | --- |
| Wrong dates, plants and machines gave an empty table | The page explains the problem |
| SQLite changed 30 February to 2 March | Impossible dates are refused |
| A changed form could assign an unsuitable technician | The server checks again |
| Aron's status tests were in the wrong folder and stopped the test command | They were moved to `tests/` |

## Requirements

All requirements below were met. Test names refer to [`test_interface.py`](../../tests/test_interface.py).

| Requirement | Test | Screenshot |
| --- | --- | --- |
| Every query is a browser form | `test_pipeline.py` | [All forms](evidence/Datasette-database-page-all-forms.jpg) |
| Q1 ranks machine 17 first | `test_q1_demo_morning` | [Q1](evidence/Q1-valid-all-plants.jpg) |
| A bad date gives a clear message | `test_q1_bad_inputs_show_a_message_and_no_table` | [Impossible date](evidence/Q1-impossible-date.jpg) |
| An unknown plant gives a clear message | `test_unknown_plant_is_named_and_not_replaced` | [Unknown plant](evidence/Q1-unknown-plant.jpg) |
| An unknown machine gives a clear message | `test_q2_unknown_machine` | [Unknown machine](evidence/Q2-unknown-machine.jpg) |
| An empty result is explained | `test_valid_query_with_no_rows_says_so` | [Empty result](evidence/Q5-valid-empty-result.jpg) |
| A work order can be created | `test_create_saves_a_requested_work_order` | [Created](evidence/WO-03-created-confirmation.jpg) |
| A work order can be moved and closed | `test_full_legal_path_and_close` | [Closed](evidence/WO-11-closed.jpg) |
| An illegal move is refused | `test_illegal_transition_shows_the_trigger_message_and_changes_nothing` | [Refused](evidence/WO-04-illegal-transition-rejected.jpg) |
| Only suitable technicians can be assigned | `TechnicianCoverageTests` | [Refused](evidence/WO-13-manipulated-technician-rejected.jpg) |
| Visitors cannot change data | `test_anonymous_status_change_is_refused` | [Read-only form](evidence/WO-01-anonymous-read-only-form.jpg) |
| Input is never treated as SQL | `BoundParameterTests` | |

All screenshots are in [`evidence/`](evidence).

## Queries on the real data

| Query | Input | Rows |
| --- | --- | --- |
| Q1 | 31 March 2015 06:00, all plants | 10 |
| Q2 | Machine 17, 31 March 2015 06:00 | 172 |
| Q3 | 31 March 2015 06:00, Gütersloh | 20 |
| Q4 | None | 20 |
| Q5 | 31 March 2015 06:00 | 0 |
| Q6 | None | 7 |
| Q7 | Machine 17 | 3 |
| Q8 | Gütersloh | 3 |
| Q9 | None | 12 |
| Q10 | None | 0 |

A separate calculation confirmed the Q1 values for machine 17: 3 errors and vibration 31.9 % above normal.

## Fresh clone

On a new clone, `uv sync`, `ingest.py` and `serve.py --open` ran without extra steps. All 876,100 readings loaded and no rows were rejected.

## AI consultation and review

The [AI log](../ai-log.md) has no entry for this work. Claude Code was used to merge and shorten this report.

## Contributions

- [Isa Babayev](../../../docs/CONTRIBUTIONS.md#isa-babayev): interface, input checks, tests and screenshots
- [Aron Grudaj](../../../docs/CONTRIBUTIONS.md#aron-grudaj): database triggers and their tests
- [Sanjay Pachan Maheshwari](../../../docs/CONTRIBUTIONS.md#sanjay-pachan-maheshwari): first version of the schema, queries and start script

## Learning goals

- [Protect data and users](../../../docs/LEARNING-GOALS.md#6-protect-data-and-users)
- [Evaluate honestly](../../../docs/LEARNING-GOALS.md#7-evaluate-honestly)
- [Build a usable interface on a database](../../../docs/LEARNING-GOALS.md#8-build-a-usable-interface-on-a-database)

Original reports: [test report](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/MachineX-schema/docs/interface/TEST-REPORT.md), [acceptance matrix](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/MachineX-schema/docs/interface/ACCEPTANCE-MATRIX.md).
