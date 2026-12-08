# MachineX: maintenance intelligence for RICE & SHINE

HSBI Databases final project (WS 2026/27), team of 9.

RICE & SHINE builds rice transplanters, grain drills and combine headers in five small plants. Its technicians inspect machines by the calendar, so they check healthy machines while degrading ones fail without warning. The source dataset describes 100 machines; the operational database is scoped to the project's selected machine, ID 17 (Machining Centre 3 in Warendorf), with its complete history retained.

Start here: [story](docs/story.md) · [case brief](docs/case-brief.md) · [charter](docs/charter.md) · [requirements and dates](docs/requirements.md) · [backlog](docs/backlog.md) · [team](docs/team.md)

## Rebuild in three commands

You need [uv](https://docs.astral.sh/uv/). From the project folder:

```
uv sync                          # 1. install Python dependencies (Datasette)
uv run python ingest.py --machine-id 17 --rebuild  # 2. download and build the single-machine database
uv run python serve.py --open    # 3. open the database and all queries in the browser
```

Step 2 downloads about 80 MB the first time. The import report separates source, selected, inserted, updated, duplicate, rejected, filtered, and final row counts. Rerunning without `--rebuild` inserts no duplicates. Machine ID 17 is the default and can be changed explicitly with `--machine-id`.

In the browser, open **Q1** and enter `as_of` = `2015-03-31 06:00:00`, leaving `plant` empty. Machining Centre 3 in Warendorf comes first. It fails the next morning.

## Run the tests

```
uv run python -m unittest discover -s tests -v
```

The schema rules and pipeline/query tests use small fixtures and need no download. They verify machine filtering, history retention, quarantine, transaction rollback, and repeat imports.

To see bad data being quarantined:

```
uv run python ingest.py --raw tests/fixtures/dirty --db demo.db --machine-id 17 --rebuild
```

## What is where

| Path | What it is | Owner |
| --- | --- | --- |
| [`schema.sql`](schema.sql) | Tables, constraints and the RICE & SHINE company facts (schema v3) | Person 1 |
| [`seed.sql`](seed.sql) | Fictional maintenance staff and the plants they cover | Person 1 |
| [`data/download.py`](data/download.py) | Downloads the five source CSVs and checks their checksums | Person 2 |
| [`ingest.py`](ingest.py) | Validates and loads the CSVs; bad rows go to `quarantine` | Persons 2, 3 |
| [`queries.sql`](queries.sql) | The named queries Q1–Q10 | Person 4 |
| [`serve.py`](serve.py) | Datasette with every query as a form | Person 7 |
| [`tests/`](tests) | Schema and pipeline tests, plus clean and dirty fixtures | Persons 1, 3 |
| [`docs/`](docs) | Story, case brief, charter, schema, data contract, plan, team, AI log, benchmarks | everyone |
| `data/raw/`, `*.db` | Downloaded data and built databases. **Not in Git**; the scripts rebuild them | |

## Rules for this repository

- No `.db`, `.parquet`, raw CSV downloads, credentials or personal data in Git (see `MachineX-schema/.gitignore`).
- Every connection runs `PRAGMA foreign_keys = ON`.
- Every query that takes input uses bound parameters (`?` or `:name`), never string formatting.
- Commit messages name their backlog item, for example `T-14: work-order transition trigger`.
