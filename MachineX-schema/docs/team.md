# Team

**Working pods:** three pods of three, one per delivery: Pod A builds the data slice, Pod B proves it (performance, integrity, security), Pod C builds the surface (interface, story, demo). The Product Owner and the process keeper are roles worn on top of a pod role.

GitHub accounts: [@Emannual20](https://github.com/Emannual20), [@isa-babayev-ibabayev](https://github.com/isa-babayev-ibabayev), [@jmanuel08](https://github.com/jmanuel08), [@yajnas-crypto](https://github.com/yajnas-crypto), [@Jonathan-T-B](https://github.com/Jonathan-T-B), [@rayansls](https://github.com/rayansls), [@mmlin801597](https://github.com/mmlin801597), [@AronGrudaj](https://github.com/AronGrudaj), [@htetnaing28](https://github.com/htetnaing28)
 

## Roles and ownership

| # | Role | Pod | Name | Owns | The fair question for this role |
| --- | --- | --- | --- | --- | --- |
| 1 | Schema architect, **Pod A lead** | A, data | Sanjay,Sebastian | `schema.sql`, `tests/test_schema.py`, `docs/schema.md`, `docs/er-diagram.md` | Which constraint would you add first, and what bad row does it stop? |
| 2 | Ingestion engineer | A, data | Myo Min Lin,Sanjay | `data/download.py`, `ingest.py` | Run the loader twice. What guarantees no duplicates? |
| 3 | Data contract and fixtures | A, data | Htet,Lin | `docs/data-contract.md`, `tests/fixtures/`, the quarantine rules | What happens to a malformed row, and where does it go? |
| 4 | Query and performance owner, **Pod B lead** | B, proof | Jonathan | `queries.sql`, the index proof, `docs/benchmarks/` | Show the plan. What did the index change? |
| 5 | Integrity and automation owner | B, proof | Aron | `alert_rule` seed data, the alert trigger, the work-order transition trigger | Show it rejecting bad data. Why in the database and not in Python? |
| 6 | Security and evaluation owner | B, proof | Jomarie | Injection demo test, `docs/benchmarks/evaluation.md`, the DuckDB monthly report | Show a string-built query being injected, then the bound version. |
| 7 | Interface owner, **Pod C lead** | C, surface | Isa,Rayan | `serve.py` (Datasette canned queries), the work-order form | What happens when a row is missing or malformed? |
| 8 | Product Owner and story | C, surface | Rayan,Sebastian | `docs/charter.md`, `docs/story.md`, `docs/requirements.md`, backlog priorities, the cut list | Why does this matter? What would you change if you started over? |
| 9 | Process keeper, docs and demo | C, surface | Sebastian,Rayan | `docs/team.md`, `docs/backlog.md`, `README.md`, `docs/report.md`, `docs/demo-plan.md`, the fallback video | Rebuild it from the README, out loud. |

## Working rules

- One owner per work package. At most one item in *doing* per person and two per pod.
- Every commit names its backlog item, for example `T-12: add alert trigger`.
- By Thursday 3 Dec, each of the nine has at least one merged commit and one finished backlog item.
- Everyone writes at least one entry in [ai-log.md](ai-log.md) about their own part, with a suggestion they rejected and the evidence.
- Everyone reviews one pull request from another pod.
- A package with no commit for 48 hours is raised at the next stand-up.

## Contribution log

What each member built, tested, reviewed, debugged or presented. A teammate confirms each line. This is the evidence for the individual discussion at the fair. The [contribution report](../../docs/CONTRIBUTIONS.md) gives a fuller account.

| Date | Member | Contribution | Confirmed by |
| --- | --- | --- | --- |
| before 30 Nov | Sanjay | Schema v2: 10 tables, CHECKs, composite foreign keys, 55 tests, schema documentation and ER diagram | Rayan |
| 30 Nov | Sanjay | Repository restructured to the course layout; schema v3 for RICE & SHINE; ingestion pipeline, queries and docs drafted with an AI assistant (see [ai-log.md](ai-log.md), entry 2026-11-30) | Rayan |
| 1 Dec | Myo Min Lin | Downloaded the Kaggle copy and verified it against the checksums; ran download.py and ingest.py on a Windows 11 laptop; laptop timing added to the ingestion baseline; raw CSVs removed from Git | Sanjay |
