# Project status

As of 31 December 2026. The core system is complete and running. Some presentation documents are missing.

## Current implementation

| Course requirement | Status | Evidence |
| --- | --- | --- |
| Database with a real schema | Done | [Schema](../MachineX-schema/docs/schema.md) |
| Loading real-world data | Done | [Loading times](../MachineX-schema/docs/benchmarks/ingest-baseline.md) |
| Measured index | Done | [Evaluation](../MachineX-schema/docs/benchmarks/evaluation.md#q1-query-timings-before-vs-after-index) |
| Security and bound parameters | Done | [Injection test](../MachineX-schema/tests/test_injection.py) |
| Database rules and triggers | Done, except the error-count rule | [Database and alerts](DATABASE-AND-ALERTS.md) |
| Evaluation | Done | [Evaluation](../MachineX-schema/docs/benchmarks/evaluation.md) |
| Browser interface | Done | [Interface tests](../MachineX-schema/docs/interface/TEST-REPORT.md) |
| Web application (extra) | Done | [Features](FEATURES.md) |

On 31 December, the 154 database tests and 291 application tests ran without failures. One application test was skipped, as expected. The 22 browser tests last passed in December, before the documentation was reorganised. See [testing](TESTING.md).

## Milestones

| Date | Milestone | Status |
| --- | --- | --- |
| 3 December | First version from data file to browser | Done |
| 8 December | Index, triggers, injection test and work orders | Done |
| 10 December | Evaluation, monthly report and error messages | Done |
| 13 December | Project report (`report.md`, T-21) | Not in the repository |
| 15 December | Demonstration plan and fallback video (T-22) | Not in the repository |
| 15 December | Pitch (T-29) and rehearsals (T-30) | Done ([presentation video](https://drive.google.com/drive/folders/10OygVu3Mp85VrfZQCIxliLivmEmFsMXS)) |
| 16 December | Final application version merged | Done |
| 31 December | Documentation reorganised | Done |

Dates up to 15 December are the planned due dates. The peer review (T-23) was dropped because it was not needed. The repository has no record of the live proofs (T-24, T-26).

## Outstanding work

| Item | Type |
| --- | --- |
| Write `report.md` and `demo-plan.md`, if they are required | Document |
| Add AI log entries for Htet, Jonathan, Aron and Jomarie | Document |
| Add the error-count alert rule planned in T-13, or drop it from the plan | Feature |
| Confirm the final vibration limit | Decision |
| Decide whether migrations 007 and 008 belong in the team schema | Decision |

## Possible extensions

These are not planned, but would be useful next steps:

- A page for changing sensor limits
- Turning a maintenance plan into a work order
- Notifications for new alerts
- A second sign-in factor
