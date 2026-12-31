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

### 2026-11-30 · Sanjay · T-02 to T-10, repository restructure

- **Asked:** Claude (Anthropic) was asked to fix five issues found in a review of the repository: the schema did not match the RICE & SHINE story, one machine gave too little data, the file paths were broken, the planning documents were missing, and there was no data pipeline.
- **It produced:** schema v3 (company tables added to Sanjay's v2), `seed.sql`, `data/download.py`, `ingest.py`, `queries.sql`, `serve.py`, the pipeline tests and fixtures, and drafts of every document in `docs/`.
- **What was wrong, and caught during the work:**
  1. The first version of `ingest.py` counted inserted rows with SQLite's `total_changes`. After a rolled-back batch that number would be wrong. Replaced by counting each table's rows before and after the load.
  2. The first demo moment for Q1 (14 Jun 2015, the day before a failure of Machining Centre 3) did not put that machine at the top: it ranked 11th. The data was searched for every failure of the machine, and 31 Mar 2015 06:00 was chosen because the machine ranks first there.
  3. `ingest.py` left the database connection open when it stopped on a missing file or a bad header (a `ResourceWarning` in the tests). Fixed with `try` / `finally`.
- **What the team still has to check:** the placement rule and the four machine types (Person 3), the v3 tables and their constraints (Person 1), the loader (Person 2), and the queries (Person 4). The names of technicians and actors are invented for the case.
- **Evidence:** 90 tests pass (`uv run python -m unittest discover -s tests`). The real data (876,100 telemetry rows) loads with 0 rows quarantined, and a second run inserts 0 rows. The dirty fixture puts exactly 12 rows in quarantine, each with a specific reason.

### 2026-12-01 · Myo Min Lin · T-04, T-25 ingestion review (DRAFT: Myo Min Lin to confirm in his own words)

- **Asked:** Codex to review the ingestion branch.
- **It produced:** a review asking to filter the data to one selected machine.
- **What was wrong:** it reviewed against the old single-machine PDF; the team's scope is 100 machines in five plants (Revisions in docs/backlog.md, 30 Nov).
- **What we changed:** kept all 100 machines; removed the raw CSVs from Git instead.
- **Evidence:** a second run inserts 0 rows (docs/benchmarks/ingest-baseline.md); 90 tests pass.

### 2026-12-01 · Rayan · T-04 skipped column and ingestion docs (made with Claude Code)

- **Asked:** Claude Code to add a "skipped" column to the ingest summary and to document the Kaggle verification and the two-run evidence.
- **It produced:** a change to the 5-line summary block in ingest.py (one line added, 6 lines now), plus the doc edits in ingest-baseline.md, data-contract.md, team.md and this log.
- **What was checked:** only the summary block changed; on the dirty fixture the telemetry line shows 1 skipped (the planted duplicate) and 6 quarantined, 12 quarantined in total.
- **Evidence:** 90 tests pass; on the real data the second run shows 0 inserted and every row skipped.
- **To review:** Myo Min Lin (owner of ingest.py) checks the change in the pull request.

### 2026-12-10 · Isa · T-15 coexistence (migrations 007, 008), pre-release corrections (DRAFT: Isa to confirm in their own words)

- **Asked:** Claude Code (Anthropic) was asked to let Aron's T-15 trigger and Rayan's daily check-in run side by side without changing either calculation, then to fix the findings of a pre-release audit: an upgrade path for an older v6 database, the outdated `test_devdb` version check, a database path in `/api/health`, uncached expensive public pages, the phone layout and the setup documentation.
- **It produced:** migrations 007 (`alert_rule.evaluation_mode`) and 008 (one active alert per machine, rule and source), `migrate.py --team-alert-rules` (with its rollback) for a v6 database built before T-13/T-15, a result cache for the risk evaluation, OEE and integrity pages, hashed usernames in `login_attempt`, CSS for 390-820 px screens, the tests and the README changes.
- **What was wrong, and caught during the work:**
  1. `seed.sql` inserts its alert rules with fixed ids 1-4, but in a database built before T-13 those ids already belong to the extension's rules. Copying the rows as they are would have failed or overwritten them. The rules are now matched and added by `rule_code`, with `seed.sql`'s values, and the step refuses if a rule with the same code has different values.
  2. The first version of the cache key used only the database file's modification time. A write that is still in the `-wal` file does not change it, so a stale result could be served. The key now includes the size and time of both files.
  3. Its first edit to `test_devdb.py` was written back with the wrong encoding and turned `Gütersloh` into mojibake; five tests failed. The file was repaired byte by byte and the tests pass again.
  4. The Trello card T-13 asks for `VIB_BASELINE_20` and `ERR_COUNT_3`, while the merged `seed.sql` and the team decision of 6 Dec use `VIB_BASELINE_30`. No threshold was changed: this is listed for the group to confirm.
- **Evidence:** 268 backend tests pass (1 skipped), including `test_team_alert_rules.py`, `test_result_cache.py` and the new security tests. On a copy of a v6 database the full upgrade (team rules, 007, 008) and the full rollback leave every table and the schema identical to the original.

### 2026-12-31 · Sanjay · project reports and overview (written with Claude Code)

- **Asked:** Claude Code to expand the overview, compile the features, learning goals and contributions, and then shorten and reword the project reports.
- **It produced:** a new main README and technical guide, updates to the documents in `MachineX-schema/docs/`, `docs/` and `UI/`, `docs/Overview.md`, `docs/FEATURES.md`, `docs/LEARNING-GOALS.md`, `docs/CONTRIBUTIONS.md` and shorter, merged versions of the existing reports.
- **What was wrong, and caught during the work:**
  1. The contribution report credited the original user interface to Rayan, because the commit came from Rayan's account. Sanjay corrected this: Sebastian built it.
  2. The main README described the product in detail instead of presenting the project as a submission. Sanjay asked for the technical part to move to the MachineX README.
  3. The first contribution report listed a commit by Myo Min Lin as part of `main`, but it exists only on a separate branch.
- **What we changed:** the credit in the reports, the split between the two READMEs, and the note that the work on that branch was not merged.
- **Evidence:** a script checked that linked files and headings exist and that the cited commits are in the history. The test suites were not run again, because no code changed.
- **Still to review:** each member checks their own contributions, and Isa checks the shortened reports.
