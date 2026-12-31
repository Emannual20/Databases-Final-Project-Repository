# Backlog

Owner: Rayan and Sebastian (P8, Product Owner) for priorities; Sebastian and Rayan (P9, process keeper) keep the list current. Progress is tracked on the team's Trello board and in the scrum notes in [SCRUM](SCRUM/). Each item is at most half a day, has one owner and one acceptance line. Commits name the item, for example `T-14: ...`.

| Item | Work package | Delivery | Owner | Accepted when | Due |
| --- | --- | --- | --- | --- | --- |
| T-01 | Schema v2: 10 tables with CHECKs and composite foreign keys | Data | Sanjay, Sebastian (P1) | `tests/test_schema.py` passes on an empty database | 30 Nov |
| T-02 | Repository in the course layout, `.gitignore`, `pyproject.toml` | Surface | Sebastian, Rayan (P9) | A fresh clone runs `uv sync` without errors; no `.db` or CSV in Git | 30 Nov |
| T-03 | Schema v3: plants, machine types, products, supply links, technician coverage, quarantine | Data | Sanjay, Sebastian (P1) | 70 schema tests pass; a machine in a plant that does not host its type is rejected | 30 Nov |
| T-04 | `data/download.py` with SHA-256 checksums | Data | Myo Min Lin, Sanjay (P2) | Downloads 5 CSVs and prints "checksum OK" for each | 30 Nov |
| T-05 | `ingest.py`: validate, quarantine, idempotent load of all 5 files | Data | Myo Min Lin, Sanjay (P2) | Real data loads with 0 quarantined; a second run inserts 0 rows | 30 Nov |
| T-06 | `docs/data-contract.md` and the plant placement rule | Data | Htet, Lin (P3) | Every field has a type, rule and unit (or "unit not stated") | 30 Nov |
| T-07 | Clean and dirty test fixtures, `tests/test_pipeline.py` | Data | Htet, Lin (P3) | 12 bad rows quarantined with specific reasons; pipeline tests pass | 30 Nov |
| T-08 | `queries.sql` Q1–Q10 with bound parameters | Proof | Jonathan (P4) | Every query runs in the tests; Q1 puts Machining Centre 3 first on 31 Mar 2015 06:00 | 30 Nov |
| T-09 | `serve.py`: Datasette with every query as a form | Surface | Isa, Rayan (P7) | Q1 runs from the browser with `as_of` and `plant` fields | 30 Nov |
| T-10 | Charter, story, team, requirements, case brief aligned with RICE & SHINE; story revised on 2 Dec (see Revisions) | Surface | Rayan, Sebastian (P8) | All docs name the same plants, machines, persona and first query | 2 Dec |
| T-11 | Fill in names, the approval date and "why it matters to me" lines | Surface | Sebastian, Rayan (P9) | No _(name)_ placeholder left in `team.md` and `story.md` | 2 Dec |
| T-12 | Baseline timing and plan of Q1 without extra index | Proof | Jonathan (P4) | Plan output and median of 5 runs in `docs/benchmarks/` | 3 Dec |
| T-13 | `alert_rule` seed rows (vibration baseline, error count) | Proof | Aron (P5) | Rules load with `seed.sql` on a fresh build | 3 Dec |
| T-14 | Trigger: legal work-order status transitions | Proof | Aron (P5) | `requested` → `closed` is refused; the legal path is accepted; tests added | 7 Dec |
| T-15 | Trigger: a reading that breaches an active rule opens an alert | Proof | Aron (P5) | `trg_telemetry_check_alert_rules` opens 1 alert on breach, no duplicate active alert, `--with-alert-triggers` switch in `ingest.py` | 7 Dec |
| T-16 | Index proof for Q1 | Proof | Jonathan (P4) | `EXPLAIN QUERY PLAN` before/after plus timings in `docs/benchmarks/` | 8 Dec |
| T-17 | Injection demo: string-built query vs bound parameter | Proof | Jomarie (P6) | A test shows the naive version leaks rows and the bound version returns none | 8 Dec |
| T-18 | Work-order form (create and close a work order) | Surface | Isa, Rayan (P7) | A Datasette writable canned query or a small app creates a work order with bound parameters | 8 Dec |
| T-19 | Evaluation: throughput with and without triggers, file size, timings | Proof | Jomarie (P6) | `docs/benchmarks/evaluation.md` with numbers and the machine they ran on | 10 Dec |
| T-20 | Monthly report: export to Parquet, DuckDB query, comparison with SQLite | Proof | Jomarie (P6) | Report runs from one command; timings recorded | 10 Dec |
| T-21 | `docs/report.md` (Projektbericht, five headings) | Surface | Sebastian, Rayan (P9) | All five headings filled with links to evidence | 13 Dec |
| T-22 | `docs/demo-plan.md` and the 2-minute fallback video | Surface | Sebastian, Rayan (P9) | Relay order, who answers what, video recorded | 10 Dec |
| T-23 | Peer review from another team | Surface | Sebastian, Rayan (P9) | They rebuild from the README in three commands; findings fixed | 10 Dec |
| T-24 | Fair proof: ER diagram, one valid insert and one the database rejects | Proof | Sanjay, Sebastian (P1) | Shown in a rehearsal within one minute | 15 Dec |
| T-25 | Laptop load timing added to the ingestion baseline | Data | Myo Min Lin, Sanjay (P2) | The baseline has at least one row measured on a team laptop | 3 Dec |
| T-26 | Fair proof: a bad row and its quarantine record, live | Data | Htet, Lin (P3) | Shown in a rehearsal within one minute; a second run does not quarantine it twice | 15 Dec |
| T-27 | Clear messages for empty results and bad input | Surface | Isa, Rayan (P7) | Every bad-input case has a screenshot and an understandable message | 10 Dec |
| T-28 | Keep the backlog prioritized and the Revisions list current | Surface | Rayan, Sebastian (P8) | The Revisions list has a dated entry for each session (3, 10 and 15 Dec) | 15 Dec |
| T-29 | Story segment and the 60-second pitch | Surface | Rayan, Sebastian (P8) | Delivered in under 60 seconds in the rehearsal | 15 Dec |
| T-30 | Two timed rehearsals of the fair table | Surface | Sebastian, Rayan (P9) | Both rehearsals fit the time, and every member answered their question | 15 Dec |

## Revisions

Dated changes to the plan. This list is the evidence that we followed or revised it.

- **30 Nov 2026:** Scope changed from one selected machine to all 100 machines placed in RICE & SHINE's five plants. Reason: the case brief is about five plants, and one machine (8,761 readings) was too small for a meaningful index benchmark. Schema v3 adds the company tables. Sanjay's v2 tables and constraints are kept; his tests were changed only where v3 changed the `machine` table (plant and name columns, table count, version).
- **30 Nov 2026:** The repository moved from per-person folders to the course layout (`schema.sql`, `ingest.py`, `queries.sql` in the root; `docs/`, `tests/`, `data/`). Who did what is shown by the commit history and [team.md](team.md).
- **30 Nov 2026:** Demo moment fixed at 31 Mar 2015 06:00, when Q1 ranks Machining Centre 3 first the day before it fails.
- **2 Dec 2026:** Story revised by the Product Owner (backlog item T-10). The technician is now Tom Brown, and the five plants are now Düsseldorf (HQ, was Ahlen), Gütersloh (pilot, was Warendorf), Bielefeld (was Beckum), Cologne (was Soest) and Frankfurt in Hesse (was Lauingen in Bavaria). Reason: a team from several countries should be able to say the names easily in the demo. Only names changed: the plant numbers, the placement rule and every query result stay the same. Updated in the docs, `schema.sql`, `seed.sql`, `queries.sql` comments and both test files; all 90 tests pass. The outdated case brief and the empty story file in the repository root were removed (the current versions are in `MachineX-schema/docs/`). `story.md` no longer has a written 60-second pitch; the interface idea (plant floor with green, yellow and red machines) is marked for Person 7 to confirm.
- **2 Dec 2026:** The maintenance coordinator is now Max Park (was Jana Krüger), for the same reason as the rename of the technician. This closes the last open naming decision in T-10. The goods flows into Frankfurt stay as inferred from its fit-out role.
- **2 Dec 2026:** Every must-have in [requirements.md](requirements.md) now has an *Accepted when* line, so each one can be checked in the repository. The story revision was first committed as "T-24", but T-24 on the team board is Person 1's fair proof; the work belongs to T-10, and the duplicate backlog row was removed.
- **2 Dec 2026:** The plan was aligned with the team board. `requirements.md` now names the board cards behind each must-have and takes its dates from them: the index proof, the injection demo and the work-order form are due on 8 Dec, the triggers on 7 Dec. Cards T-24 to T-30, which existed only on the board, were added to this backlog.
- **9 Dec 2026:** Owners in this backlog and in [requirements.md](requirements.md) are now named people (with their role number) instead of "Person 1" to "Person 9", following [team.md](team.md). The *Status* columns were removed from `requirements.md` and from this backlog: progress is shown on the team's Trello board and in the scrum notes, and a status written into the plan goes stale. The story's "Why it matters to us" is now one shared statement, and the cut list in the charter is now titled "what we deliberately leave out".
- **31 Dec 2026:** Documentation reorganised for submission. The main README now presents the project, and [the technical guide](../README.md) has the setup and technical details. The feature, learning goal and contribution reports were added in `docs/`. Overlapping reports were merged, and the web application documents moved to `docs/web-app/`.
- **31 Dec 2026:** The peer review (T-23) was dropped because it was not needed. The pitch (T-29) and the rehearsals (T-30) are complete.
