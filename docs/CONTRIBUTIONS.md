# Contribution Report

This report shows what each member worked on. It was compiled from the Git history, [team.md](../MachineX-schema/docs/team.md), the [backlog](../MachineX-schema/docs/backlog.md), the [AI log](../MachineX-schema/docs/ai-log.md) and the project reports.

Sebastian put it together with Claude Code, on Sanjay's laptop. Entries marked "confirmed by" were confirmed by that teammate in the [contribution log](../MachineX-schema/docs/team.md#contribution-log).

How to read it:

- **Responsible for** is the role assigned in `team.md`. It is not proof of who did the work.
- **Recorded work** is backed by a commit or a project document.
- Git shows who committed a file, not always who wrote it. Discussion, testing, pair work and presenting often leave no commit, so the number of commits is not a measure of effort.

| Member | Role in the team |
| --- | --- |
| [Sanjay Pachan Maheshwari](#sanjay-pachan-maheshwari) | Schema architect, ingestion |
| [Sebastian Soon](#sebastian-soon) | Process keeper, schema, story, original interface |
| [Myo Min Lin](#myo-min-lin) | Ingestion engineer, data contract |
| [Htet Naing](#htet-naing) | Data contract and fixtures |
| [Jonathan Behring](#jonathan-behring) | Queries and performance |
| [Aron Grudaj](#aron-grudaj) | Integrity and automation |
| [Jomarie Chris Manuel](#jomarie-chris-manuel) | Security and evaluation |
| [Isa Babayev](#isa-babayev) | Interface |
| [Slassi Rayan](#slassi-rayan) | Product owner and story, interface |

## Sanjay Pachan Maheshwari

**Responsible for:** schema (with Sebastian) and ingestion (with Myo Min Lin).

**Recorded work**

- Designed schema v2: 10 tables, constraints, composite foreign keys, 55 tests and an ER diagram (confirmed by Rayan).
- Restructured the repository to the course layout and added schema v3, the ingestion pipeline, queries, fixtures and first drafts of the documents, with an AI assistant (confirmed by Rayan; [AI log](../MachineX-schema/docs/ai-log.md)).
- Added a database check for valid error codes: [`24dffea`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/24dffea).
- Made the loader create Jonathan's indexes after the data is loaded: [`959724c`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/959724c).
- Integrated the team branches and brought the extended application into `main`: [`dc8066b`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/dc8066b), pull requests #5, #6 and #9.
- Implemented the team decision to use one baseline rule per sensor: [`9df9eda`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/9df9eda).

## Sebastian Soon

**Responsible for:** process, documentation and demo (with Rayan), schema (with Sanjay), product and story (with Rayan).

**Recorded work**

- Built the original user interface: site map, factory floor, list view and daily check-in page. It was committed from Rayan's account: [`d3adbe3`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/d3adbe3).
- Set up the first repository structure: [`809434d`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/809434d).
- Added the first case brief and Sanjay's original schema files to the repository: [`54884d9`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/54884d9), [`64429e1`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/64429e1).
- Created the project overview: [`819afab`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/819afab), [`9a046e2`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/9a046e2).
- Reorganised the project documentation, with Claude Code. It was done on Sanjay's laptop and committed under Sanjay's name: [`9a66f28`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/9a66f28).
- Wrote the introduction to the SCRUM notes: [`b45fddf`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/b45fddf).

## Myo Min Lin

**Responsible for:** ingestion (with Sanjay), data contract and fixtures (with Htet).

**Recorded work**

- Verified the Kaggle copy of the dataset against the checksums, and ran the download and loader on a Windows laptop (confirmed by Sanjay).
- Added the laptop timing to the ingestion baseline: [`5110395`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/5110395).
- Removed the raw CSV files from Git: [`7b00172`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/7b00172).
- Committed the SCRUM notes for 30 November to 6 December: [`b05a40c`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/b05a40c), pull request #10.
- Wrote a data source reference and a README update that are on separate branches, not merged into `main`: [`5b2a6bf`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/5b2a6bf), [`c4a7e40`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/c4a7e40).

## Htet Naing

**Responsible for:** data contract, test fixtures and quarantine rules (with Myo Min Lin), backlog items T-06, T-07 and T-26.

**Recorded work**

- Recorded the team meetings, according to the [SCRUM README](../MachineX-schema/docs/SCRUM/README.md). The notes were committed by Myo Min Lin.

Htet has no commits under their own account. Sanjay made the first commits of the data contract and fixtures.

## Jonathan Behring

**Responsible for:** queries, the index proof and benchmarks.

**Recorded work**

- Analysed Q1, proposed the two indexes and measured the result: [`06ded6d`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/06ded6d). In a synthetic test with about 877,000 readings, the median fell from about 169 ms to 3.4 ms.
- The proposal is now [`indexes.sql`](../MachineX-schema/indexes.sql), which the loader runs on every build. The original benchmark files are kept in the commit above.

## Aron Grudaj

**Responsible for:** alert rules and database triggers.

**Recorded work**

- Added the alert rules and the trigger that opens an alert when a reading breaks a rule (T-13, T-15): [`76253f0`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/76253f0).
- Added the trigger that refuses illegal work-order status changes, with tests (T-14): [`ea60662`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/ea60662).
- Determined and rebalanced the weights for the [risk score](web-app/methodology.md#5-risk-score-heuristic-ranking-not-a-probability). They were committed with the web application.
- Built an interactive demonstration of both triggers: [`fdbd5bb`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/fdbd5bb), pull request #7.

## Jomarie Chris Manuel

**Responsible for:** security, evaluation and the monthly report.

**Recorded work**

- Wrote the SQL injection test, the evaluation and the Parquet and DuckDB monthly report (T-17, T-19, T-20): [`7d26f14`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/7d26f14).
- Measured load speed, database size and Q1 on the real data, and wrote the Q1 benchmark script: [`0456ffa`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/0456ffa), pull request #8.
- Checked the code for SQL built from user input ([evaluation](../MachineX-schema/docs/benchmarks/evaluation.md)).

## Isa Babayev

**Responsible for:** the interface (with Rayan).

**Recorded work**

- Built the Datasette work-order pages and clear input messages (T-18, T-27): [`31c645e`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/31c645e), [`ff49f6c`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/ff49f6c).
- Built the extended application on Sebastian's original interface, including sensor analytics, risk, planning, 3D and OEE: [`0b3663f`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/0b3663f).
- Added work orders and the official query forms to the application: [`9c31ca5`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/9c31ca5), [`dca1310`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/dca1310).
- Made the two alert systems work side by side, with migrations 007 and 008: [`c1bc932`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/c1bc932), [`dcefe57`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/dcefe57).
- Added result caching, stricter public responses and phone layouts: [`80fe8bf`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/80fe8bf), [`3ac2afc`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/3ac2afc), [`eff7276`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/eff7276).
- Added technician accounts, the map home page and auto-hiding bars after group feedback: [`2bf255d`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/2bf255d).
- Rewrote the README and wrote the testing guide: [`7c21da7`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/7c21da7), [`1a8e863`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/1a8e863), pull request #12.

The AI log contains an entry on the use of Claude Code for the alert integration.

## Slassi Rayan

**Responsible for:** product and story (with Sebastian), interface (with Isa), process and demo (with Sebastian).

**Recorded work**

- Built the predictive maintenance calculation behind the daily check-in: [`d3adbe3`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/d3adbe3). The commit also contains the original user interface, which is credited to [Sebastian](#sebastian-soon).
- Rewrote the story and introduced the final plant and technician names: [`66c09a8`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/66c09a8).
- Defined the acceptance lines for the must-haves: [`e80761e`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/e80761e).
- Aligned the requirements and backlog with the team board, and named the owners: [`ab85cf1`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/ab85cf1), [`ffe95d2`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/ffe95d2).
- Added the *skipped* column to the ingestion summary and documented the data verification, with Claude Code: [`aa52d36`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/aa52d36).
- Merged pull requests #1 to #4 and #11.
