# MachineX: maintenance intelligence for RICE & SHINE

HSBI Databases final project (WS 2026/27), team of 9.

RICE & SHINE builds rice transplanters, grain drills and combine headers in five small plants. Its technicians inspect machines by the calendar, so they check healthy machines while degrading ones fail without warning. MachineX loads a year of hourly sensor data for 100 machines into one SQLite file and ranks the machines that drift furthest from their own normal, so the technician goes to the right machine first.

Start here: [story](docs/story.md) · [case brief](docs/case-brief.md) · [charter](docs/charter.md) · [requirements and dates](docs/requirements.md) · [backlog](docs/backlog.md) · [team](docs/team.md)

## Rebuild in three commands

You need [uv](https://docs.astral.sh/uv/). From the project folder:

```
uv sync                          # 1. install Python dependencies (Datasette)
uv run python ingest.py          # 2. download the data (first run only) and build machinex.db
uv run python serve.py --open    # 3. open the database and all queries in the browser
```

Step 2 downloads about 80 MB the first time and the load takes about a minute. Running it again adds 0 rows. To start over, use `uv run python ingest.py --rebuild`.

In the browser, open **Q1** and enter `as_of` = `2015-03-31 06:00:00`, leaving `plant` empty. Machining Centre 3 in Gütersloh comes first. It fails the next morning.

Work orders are under **Menu → Work orders**. `--open` signs this browser in, so it can create and change them; any other browser can only read. For a rehearsal, serve a copy: `uv run python serve.py --db demo/machinex.db --open` (see the [interface guide](docs/interface/INTERFACE-GUIDE.md)).

## Run the tests

```
uv run python -m unittest discover -s tests -v
```

154 tests: the schema rules and triggers (`tests/test_schema.py`), the pipeline and queries (`tests/test_pipeline.py`), bound parameters against injection (`tests/test_injection.py`) and the interface, including its JSON and CSV endpoints (`tests/test_interface.py`). They use small fixtures and need no download.

To see bad data being quarantined:

```
uv run python ingest.py --raw tests/fixtures/dirty --db demo.db --rebuild
```

## What is where

| Path | What it is | Owner |
| --- | --- | --- |
| [`schema.sql`](schema.sql) | Tables, constraints and the RICE & SHINE company facts (schema v3) | Person 1 |
| [`seed.sql`](seed.sql) | Fictional maintenance staff and the plants they cover | Person 1 |
| [`data/download.py`](data/download.py) | Downloads the five source CSVs and checks their checksums | Person 2 |
| [`ingest.py`](ingest.py) | Validates and loads the CSVs; bad rows go to `quarantine` | Persons 2, 3 |
| [`queries.sql`](queries.sql) | The named queries Q1–Q10 | Person 4 |
| [`indexes.sql`](indexes.sql) | Query indexes for Q1, created by `ingest.py` after the load (not part of `schema.sql`) | Person 4 |
| [`serve.py`](serve.py) | Datasette with every query as a form | Person 7 |
| [`work_orders.sql`](work_orders.sql), [`plugins/`](plugins), [`interface/`](interface), [`templates/`](templates) | Work-order pages and clear messages for bad input ([guide](docs/interface/INTERFACE-GUIDE.md)) | Person 7 |
| [`tests/`](tests) | Schema and pipeline tests, plus clean and dirty fixtures | Persons 1, 3 |
| [`docs/`](docs) | Story, case brief, charter, schema, data contract, plan, team, AI log, benchmarks | everyone |
| `data/raw/`, `*.db` | Downloaded data and built databases. **Not in Git**; the scripts rebuild them | |

## Rules for this repository

- No `.db`, `.parquet`, CSV downloads, credentials or personal data in Git (see `.gitignore`).
- Every connection runs `PRAGMA foreign_keys = ON`.
- Every query that takes input uses bound parameters (`?` or `:name`), never string formatting.
- Commit messages name their backlog item, for example `T-14: work-order transition trigger`.
