# AI log

What an AI tool produced, what was wrong with it, what we changed, and the evidence that it works now. An entry with no rejected or corrected suggestion is not a log entry. Every team member adds at least one entry about their own part.

## Template

```md
### YYYY-MM-DD · <your name> · <file or backlog item>
- **Asked:** what you asked the AI for
- **It produced:** what came back
- **What was wrong:** the mistake, risk or weak spot you found
- **What we changed:** your fix
- **Evidence:** the test, query output or plan that shows it works
```

## Entries

### 2026-11-30 · _(name of the member who ran it)_ · T-02 to T-10, repository restructure

- **Asked:** Claude (Anthropic) was asked to fix five issues found in a review of the repository: the schema did not match the RICE & SHINE story, one machine gave too little data, the file paths were broken, the planning documents were missing, and there was no data pipeline.
- **It produced:** schema v3 (company tables added to Sanjay's v2), `seed.sql`, `data/download.py`, `ingest.py`, `queries.sql`, `serve.py`, the pipeline tests and fixtures, and drafts of every document in `docs/`.
- **What was wrong, and caught during the work:**
  1. The first version of `ingest.py` counted inserted rows with SQLite's `total_changes`. After a rolled-back batch that number would be wrong. Replaced by counting each table's rows before and after the load.
  2. The first demo moment for Q1 (14 Jun 2015, the day before a failure of Machining Centre 3) did not put that machine at the top: it ranked 11th. The data was searched for every failure of the machine, and 31 Mar 2015 06:00 was chosen because the machine ranks first there.
  3. `ingest.py` left the database connection open when it stopped on a missing file or a bad header (a `ResourceWarning` in the tests). Fixed with `try` / `finally`.
- **What the team still has to check:** the placement rule and the four machine types (Person 3), the v3 tables and their constraints (Person 1), the loader (Person 2), and the queries (Person 4). The names of technicians and actors are invented for the case.
- **Evidence:** 90 tests pass (`uv run python -m unittest discover -s tests`). The real data (876,100 telemetry rows) loads with 0 rows quarantined, and a second run inserts 0 rows. The dirty fixture puts exactly 12 rows in quarantine, each with a specific reason.
