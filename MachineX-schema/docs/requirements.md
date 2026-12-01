# Requirements and plan

Owner: Person 8 (Product Owner). Updated: 30 Nov 2026. The seven must-haves come from the course syllabus. The dates are ours; when one moves, the change goes into the *Revisions* list in [backlog.md](backlog.md).

## Key dates

| Date | Milestone |
| --- | --- |
| Thu 3 Dec (Session 9) | Vertical slice runs end to end: CSV → `ingest.py` → `machinex.db` → Q1 in Datasette. Every member has a merged commit |
| Thu 10 Dec (Session 10) | All seven must-haves have evidence in the repo. Peer review: another team rebuilds from the README. Fallback video recorded |
| Sun 13 Dec | Feature freeze. Only fixes, docs and rehearsal after this |
| Tue 15 Dec | Full timed rehearsal (10 min demo + 5 min questions). `docs/report.md` and `docs/demo-plan.md` complete |
| Thu 17 Dec (Session 11) | Fair |

## The seven must-haves

| # | Must-have | How MachineX meets it | Owner | Due | Status on 30 Nov |
| --- | --- | --- | --- | --- | --- |
| 1 | Embedded database with a real schema | `schema.sql` v3: 17 tables, foreign keys incl. composite keys, documented in [schema.md](schema.md) and [er-diagram.md](er-diagram.md) | Person 1 | 3 Dec | Done, 70 tests pass. Review of v3 by Person 1 open |
| 2 | Real-world data ingestion | `data/download.py` (checksums) + `ingest.py` (validation, quarantine, `ON CONFLICT DO NOTHING`). A second run adds 0 rows | Persons 2, 3 | 3 Dec | Done, 20 pipeline tests pass. Review by Persons 2 and 3 open |
| 3 | Measured indexing proof | An index for Q1's fleet-wide time window, with `EXPLAIN QUERY PLAN` before and after and the median of 5 timings | Person 4 | 10 Dec | Open |
| 4 | Parameterization and security | All queries use `:name` parameters; Datasette binds form values. Demo of a string-built query being injected | Person 6 | 10 Dec | Partly: queries are parameterized and tested; the naive injection demo is open |
| 5 | Integrity and automation | CHECKs, foreign keys and partial unique indexes are in place. Triggers: alert on rule breach, legal work-order transitions | Persons 1, 5 | 10 Dec | Constraints done; triggers open |
| 6 | Evaluation | Load throughput, database size, query plans and timings, SQLite vs DuckDB for the monthly report | Person 6 | 10 Dec | Partly: ingestion baseline in [benchmarks](benchmarks/ingest-baseline.md) |
| 7 | Reliability and an interface | Bad rows quarantined with a reason; missing file or wrong header stops with a clear message; Datasette with all queries as forms | Persons 3, 7 | 3 Dec | Partly: quarantine and Datasette done; work-order form open |

## Systems that broke the classic stack (Module 7, Appendix B)

GoToSocial replaces Mastodon's PostgreSQL, Redis and job-queue stack with one binary and SQLite by default. It trades away some headroom for very large instances and gains a server one person can run. MachineX makes the same bet for one company's maintenance data: one file, no server.
