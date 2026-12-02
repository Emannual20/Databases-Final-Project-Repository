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

| # | Must-have | How MachineX meets it | Accepted when | Owner | Due | Status on 2 Dec |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Embedded database with a real schema | `schema.sql` v3: 17 tables, foreign keys incl. composite keys, documented in [schema.md](schema.md) and [er-diagram.md](er-diagram.md) | The schema tests in `tests/test_schema.py` pass on an empty database, and a machine placed in a plant that does not host its type is rejected | Person 1 | 3 Dec | Done, 70 tests pass. Review of v3 by Person 1 open |
| 2 | Real-world data ingestion | `data/download.py` (checksums) + `ingest.py` (validation, quarantine, `ON CONFLICT DO NOTHING`). A second run adds 0 rows | A fresh clone loads the real data with `uv run python ingest.py`, and a second run inserts 0 rows | Persons 2, 3 | 3 Dec | Done, 20 pipeline tests pass. Review by Persons 2 and 3 open |
| 3 | Measured indexing proof | An index for Q1's fleet-wide time window, with `EXPLAIN QUERY PLAN` before and after and the median of 5 timings | `docs/benchmarks/` shows the `EXPLAIN QUERY PLAN` of Q1 before and after the index, plus the median of 5 timings for each, on a named machine | Person 4 | 10 Dec | Open |
| 4 | Parameterization and security | All queries use `:name` parameters; Datasette binds form values. Demo of a string-built query being injected | A test shows that the string-built version of a query returns extra rows for an injected input, while the bound version returns none | Person 6 | 10 Dec | Partly: queries are parameterized and tested; the naive injection demo is open |
| 5 | Integrity and automation | CHECKs, foreign keys and partial unique indexes are in place. Triggers: alert on rule breach, legal work-order transitions | Live in the demo: inserting a breaching reading opens exactly one alert, and moving a work order from `requested` straight to `closed` is refused. Both cases are covered by tests | Persons 1, 5 | 10 Dec | Constraints done; triggers open |
| 6 | Evaluation | Load throughput, database size, query plans and timings, SQLite vs DuckDB for the monthly report | `docs/benchmarks/evaluation.md` gives load throughput, file size and query timings, each with the machine it ran on and one sentence on what the number means | Person 6 | 10 Dec | Partly: ingestion baseline in [benchmarks](benchmarks/ingest-baseline.md) |
| 7 | Reliability and an interface | Bad rows quarantined with a reason; missing file or wrong header stops with a clear message; Datasette with all queries as forms | A dirty test file lands in `quarantine` with a reason per row, a missing file stops with a clear message, and a technician can run Q1 and create a work order in the browser without writing SQL | Persons 3, 7 | 3 Dec | Partly: quarantine and Datasette done; work-order form open |

## Systems that broke the classic stack (Module 7, Appendix B)

GoToSocial replaces Mastodon's PostgreSQL, Redis and job-queue stack with one binary and SQLite by default. It trades away some headroom for very large instances and gains a server one person can run. MachineX makes the same bet for one company's maintenance data: one file, no server.
