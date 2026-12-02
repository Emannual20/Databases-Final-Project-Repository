# Requirements and plan

Owner: Person 8 (Product Owner). Updated: 2 Dec 2026. The seven must-haves come from the course syllabus. The dates are ours; when one moves, the change goes into the *Revisions* list in [backlog.md](backlog.md).

Each must-have has an *Accepted when* line. It describes what anyone can open or run in the repository to check that the must-have is met. A must-have counts as done only when its line is true, not when the work feels finished.

## Key dates

| Date | Milestone |
| --- | --- |
| Thu 3 Dec (Session 9) | Vertical slice runs end to end: CSV → `ingest.py` → `machinex.db` → Q1 in Datasette. Every member has a merged commit |
| Thu 10 Dec (Session 10) | All seven must-haves have evidence in the repo. Peer review: another team rebuilds from the README. Fallback video recorded |
| Sun 13 Dec | Feature freeze. Only fixes, docs and rehearsal after this |
| Tue 15 Dec | Full timed rehearsal (10 min demo + 5 min questions). `docs/report.md` and `docs/demo-plan.md` complete |
| Thu 17 Dec (Session 11) | Fair |

## The seven must-haves

| # | Must-have | How MachineX meets it | Accepted when | Board cards | Owner | Due | Status on 2 Dec |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Embedded database with a real schema | `schema.sql` v3: 17 tables, foreign keys incl. composite keys, documented in [schema.md](schema.md) and [er-diagram.md](er-diagram.md) | The schema tests in `tests/test_schema.py` pass on an empty database, a machine placed in a plant that does not host its type is rejected, and Person 1 has signed off v3 in the contribution log | T-03, T-24 | Person 1 | 2 Dec (sign-off), 15 Dec (fair proof) | Done, 70 tests pass. Sign-off by Person 1 open |
| 2 | Real-world data ingestion | `data/download.py` (checksums) + `ingest.py` (validation, quarantine, `ON CONFLICT DO NOTHING`). A second run adds 0 rows | A fresh clone loads the real data with `uv run python ingest.py`, a second run inserts 0 rows, and the baseline has at least one row measured on a team laptop | T-04, T-25, T-06 | Persons 2, 3 | 3 Dec | Done: T-04 and T-25 closed. Sign-off of the data contract (T-06) open |
| 3 | Measured indexing proof | An index for Q1's fleet-wide time window, with `EXPLAIN QUERY PLAN` before and after and the median of 5 timings | `docs/benchmarks/index-proof.md` shows the plan and the median of 5 runs before and after the index, the size the index costs, and the tests still pass | T-12, T-16 | Person 4 | 3 Dec (baseline), 8 Dec (proof) | Open |
| 4 | Parameterization and security | All queries use `:name` parameters; Datasette binds form values. Demo of a string-built query being injected | A test shows that the string-built version of a query returns extra rows for an injected input while the bound version returns none, and the result is noted in `evaluation.md` | T-17 | Person 6 | 8 Dec | Partly: queries are parameterized and tested; the injection demo is open |
| 5 | Integrity and automation | CHECKs, foreign keys and partial unique indexes are in place. Triggers: alert on rule breach, legal work-order transitions | The alert rules load with a fresh build; one breaching reading opens exactly one alert and a second one adds no duplicate; `requested` to `closed` is refused while the legal path works; all tests pass | T-13, T-14, T-15 | Persons 1, 5 | 3 Dec (rules), 7 Dec (triggers) | Constraints done; rules and triggers open |
| 6 | Evaluation | Load throughput, database size, query plans and timings, SQLite vs DuckDB for the monthly report | `docs/benchmarks/evaluation.md` gives throughput, file size and timings, and every number names the laptop, Python and SQLite version it ran on. The DuckDB report (T-20) is a stretch goal and the first item to cut | T-19, T-20 | Person 6 | 10 Dec | Partly: ingestion baseline in [benchmarks](benchmarks/ingest-baseline.md) |
| 7 | Reliability and an interface | Bad rows quarantined with a reason; missing file or wrong header stops with a clear message; Datasette with all queries as forms; a work-order form | Q1 runs from the browser; a work order can be created, moved and closed there, and an illegal move shows a clear message; a bad date, an unknown machine or an unknown plant shows an understandable message, with a screenshot of each case | T-09, T-18, T-27, T-26 | Persons 3, 7 | 2 Dec (sign-off), 8 Dec (form), 10 Dec (messages) | Partly: quarantine and Datasette done; work-order form and messages open |

The *Board cards* column links each must-have to its cards on the team's Trello board (Rice Engineering). Dates and acceptance lines follow the cards; if a card moves, this table and the Revisions list are updated together.

## Systems that broke the classic stack (Module 7, Appendix B)

The course asks each team for one sentence on a real system that made the same choice as we did.

GoToSocial replaces Mastodon's PostgreSQL, Redis and job-queue stack with one binary and SQLite by default. It trades away some headroom for very large instances and gains a server one person can run. MachineX makes the same bet for one company's maintenance data: one file, no server.
