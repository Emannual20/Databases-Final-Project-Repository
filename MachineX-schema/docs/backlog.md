# Backlog

Owner: Person 8 (Product Owner) for priorities; Person 9 (process keeper) keeps the status current. Each item is at most half a day, has one owner and one acceptance line. Commits name the item, for example `T-14: ...`.

Status values: `todo`, `doing`, `done`.

| Item | Work package | Delivery | Owner | Accepted when | Due | Status |
| --- | --- | --- | --- | --- | --- | --- |
| T-01 | Schema v2: 10 tables with CHECKs and composite foreign keys | Data | Person 1 | `tests/test_schema.py` passes on an empty database | 30 Nov | done |
| T-02 | Repository in the course layout, `.gitignore`, `pyproject.toml` | Surface | Person 9 | A fresh clone runs `uv sync` without errors; no `.db` or CSV in Git | 30 Nov | done |
| T-03 | Schema v3: plants, machine types, products, supply links, technician coverage, quarantine | Data | Person 1 | 70 schema tests pass; a machine in a plant that does not host its type is rejected | 30 Nov | done, review open |
| T-04 | `data/download.py` with SHA-256 checksums | Data | Person 2 | Downloads 5 CSVs and prints "checksum OK" for each | 30 Nov | done, review open |
| T-05 | `ingest.py`: validate, quarantine, idempotent load of all 5 files | Data | Person 2 | Real data loads with 0 quarantined; a second run inserts 0 rows | 30 Nov | done, review open |
| T-06 | `docs/data-contract.md` and the plant placement rule | Data | Person 3 | Every field has a type, rule and unit (or "unit not stated") | 30 Nov | done, review open |
| T-07 | Clean and dirty test fixtures, `tests/test_pipeline.py` | Data | Person 3 | 12 bad rows quarantined with specific reasons; pipeline tests pass | 30 Nov | done, review open |
| T-08 | `queries.sql` Q1–Q10 with bound parameters | Proof | Person 4 | Every query runs in the tests; Q1 puts Machining Centre 3 first on 31 Mar 2015 06:00 | 30 Nov | done, review open |
| T-09 | `serve.py`: Datasette with every query as a form | Surface | Person 7 | Q1 runs from the browser with `as_of` and `plant` fields | 30 Nov | done, review open |
| T-10 | Charter, story, team, requirements, case brief aligned with RICE & SHINE; story revised on 2 Dec (see Revisions) | Surface | Person 8 | All docs name the same plants, machines, persona and first query | 2 Dec | done |
| T-11 | Fill in names, the approval date and "why it matters to me" lines | Surface | Person 9 | No _(name)_ placeholder left in `team.md` and `story.md` | 2 Dec | todo |
| T-12 | Baseline timing and plan of Q1 without extra index | Proof | Person 4 | Plan output and median of 5 runs in `docs/benchmarks/` | 3 Dec | todo |
| T-13 | `alert_rule` seed rows (vibration baseline, error count) | Proof | Person 5 | Rules load with `seed.sql` on a fresh build | 3 Dec | done |
| T-14 | Trigger: legal work-order status transitions | Proof | Person 5 | `requested` → `closed` is refused; the legal path is accepted; tests added | 7 Dec | todo |
| T-15 | Trigger: a reading that breaches an active rule opens an alert | Proof | Person 5 | `trg_telemetry_check_alert_rules` opens 1 alert on breach, no duplicate active alert, `--with-alert-triggers` switch in `ingest.py` | 7 Dec | done |
| T-16 | Index proof for Q1 | Proof | Person 4 | `EXPLAIN QUERY PLAN` before/after plus timings in `docs/benchmarks/` | 8 Dec | todo |
| T-17 | Injection demo: string-built query vs bound parameter | Proof | Person 6 | A test shows the naive version leaks rows and the bound version returns none | 8 Dec | todo |
| T-18 | Work-order form (create and close a work order) | Surface | Person 7 | A Datasette writable canned query or a small app creates a work order with bound parameters | 8 Dec | done, review open ([work orders](interface/WORK-ORDER-WORKFLOW.md)) |
| T-19 | Evaluation: throughput with and without triggers, file size, timings | Proof | Person 6 | `docs/benchmarks/evaluation.md` with numbers and the machine they ran on | 10 Dec | todo |
| T-20 | Monthly report: export to Parquet, DuckDB query, comparison with SQLite | Proof | Person 6 | Report runs from one command; timings recorded | 10 Dec | todo |
| T-21 | `docs/report.md` (Projektbericht, five headings) | Surface | Person 9 | All five headings filled with links to evidence | 13 Dec | todo |
| T-22 | `docs/demo-plan.md` and the 2-minute fallback video | Surface | Person 9 | Relay order, who answers what, video recorded | 10 Dec | todo |
| T-23 | Peer review from another team | Surface | Person 9 | They rebuild from the README in three commands; findings fixed | 10 Dec | todo |
| T-24 | Fair proof: ER diagram, one valid insert and one the database rejects | Proof | Person 1 | Shown in a rehearsal within one minute | 15 Dec | todo |
| T-25 | Laptop load timing added to the ingestion baseline | Data | Person 2 | The baseline has at least one row measured on a team laptop | 3 Dec | done |
| T-26 | Fair proof: a bad row and its quarantine record, live | Data | Person 3 | Shown in a rehearsal within one minute; a second run does not quarantine it twice | 15 Dec | todo |
| T-27 | Clear messages for empty results and bad input | Surface | Person 7 | Every bad-input case has a screenshot and an understandable message | 10 Dec | done, review open ([error handling](interface/ERROR-HANDLING.md)) |
| T-28 | Keep the backlog prioritized and the Revisions list current | Surface | Person 8 | The Revisions list has a dated entry for each session (3, 10 and 15 Dec) | 15 Dec | doing |
| T-29 | Story segment and the 60-second pitch | Surface | Person 8 | Delivered in under 60 seconds in the rehearsal | 15 Dec | doing |
| T-30 | Two timed rehearsals of the fair table | Surface | Person 9 | Both rehearsals fit the time, and every member answered their question | 15 Dec | todo |

## Revisions

Dated changes to the plan. This list is the evidence that we followed or revised it.

- **30 Nov 2026:** Scope changed from one selected machine to all 100 machines placed in RICE & SHINE's five plants. Reason: the case brief is about five plants, and one machine (8,761 readings) was too small for a meaningful index benchmark. Schema v3 adds the company tables. Sanjay's v2 tables and constraints are kept; his tests were changed only where v3 changed the `machine` table (plant and name columns, table count, version).
- **30 Nov 2026:** The repository moved from per-person folders to the course layout (`schema.sql`, `ingest.py`, `queries.sql` in the root; `docs/`, `tests/`, `data/`). Who did what is shown by the commit history and [team.md](team.md).
- **30 Nov 2026:** Demo moment fixed at 31 Mar 2015 06:00, when Q1 ranks Machining Centre 3 first the day before it fails.
- **2 Dec 2026:** Story revised by the Product Owner (backlog item T-10). The technician is now Tom Brown, and the five plants are now Düsseldorf (HQ, was Ahlen), Gütersloh (pilot, was Warendorf), Bielefeld (was Beckum), Cologne (was Soest) and Frankfurt in Hesse (was Lauingen in Bavaria). Reason: a team from several countries should be able to say the names easily in the demo. Only names changed: the plant numbers, the placement rule and every query result stay the same. Updated in the docs, `schema.sql`, `seed.sql`, `queries.sql` comments and both test files; all 90 tests pass. The outdated case brief and the empty story file in the repository root were removed (the current versions are in `MachineX-schema/docs/`). `story.md` no longer has a written 60-second pitch; the interface idea (plant floor with green, yellow and red machines) is marked for Person 7 to confirm.
- **2 Dec 2026:** The maintenance coordinator is now Max Park (was Jana Krüger), for the same reason as the rename of the technician. This closes the last open naming decision in T-10. The goods flows into Frankfurt stay as inferred from its fit-out role.
- **2 Dec 2026:** Every must-have in [requirements.md](requirements.md) now has an *Accepted when* line, so each one can be checked in the repository. The story revision was first committed as "T-24", but T-24 on the team board is Person 1's fair proof; the work belongs to T-10, and the duplicate backlog row was removed.
- **2 Dec 2026:** The plan was aligned with the team board. `requirements.md` now names the board cards behind each must-have and takes its dates from them: the index proof, the injection demo and the work-order form are due on 8 Dec, the triggers on 7 Dec. Cards T-24 to T-30, which existed only on the board, were added to this backlog.
