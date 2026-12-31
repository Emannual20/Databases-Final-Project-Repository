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

## Where AI was used

| Area | Tool | Used by | How it was checked |
| --- | --- | --- | --- |
| Schema v3, loader, queries and first documents | Claude | Sanjay | Tests, and loading the real data twice |
| Review of the loader | Codex | Myo Min Lin | Compared with the project scope. Its main suggestion was rejected |
| *Skipped* column in the loader | Claude Code | Rayan | Tests on faulty and real data |
| Q1 analysis, indexing and some testing | GPT6-Astra | Jonathan | Query plans and timings before and after the index |
| Sensor statistics, alert limits and risk weights | Gemini | Aron | Trying the limits and weights on the data |
| Database tests, monthly report check and translation | ChatGPT | Jomarie | Checking the numbers, and a separate program |
| Alert systems and corrections before release | Claude Code | Isa | Tests, and upgrade and rollback on a copy |
| Summaries of completed tasks and progress | Claude Code | Htet | Not recorded |
| Project documentation | Claude Code | Sebastian | Link check, Git history and corrections by the team |

The entries below describe what was asked, what was wrong and what was changed. Most of the web application is not covered.

## Who did the work

Git shows the account that made a commit, which is not always the person who did the work.

- **Original interface:** built by Sebastian. It was committed from Rayan's account ([`d3adbe3`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/d3adbe3)).
- **Project documentation, 31 December 2026:** done by Sebastian on Sanjay's laptop, so it was committed under Sanjay's name ([`9a66f28`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/9a66f28)).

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

### 2026-12-01 · Myo Min Lin · T-04, T-25 ingestion review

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

### 2026-12-04 · Jonathan · T-12, T-16 Q1 analysis and index

- **Asked:** GPT6-Astra to help check the Q1 analysis, to say whether an index made sense for this project and database, and to help with some testing.
- **It produced:** a recommendation for an index with the machine first and the time second.
- **What was wrong:** the column order did not fit Q1. Q1 looks at one time window across all machines, so with the machine first, SQLite still has to read every reading. When Jonathan questioned its reasoning, the AI corrected itself.
- **What we changed:** the index now starts with the time: `telemetry (ts, machine_id, vibration)`. A second index on `error_event` also starts with the time ([`06ded6d`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/06ded6d)).
- **Evidence:** the query plan changed from `SCAN` (reads every reading) to `SEARCH` (reads only the time window). In Jonathan's test with about 877,000 readings, the median time for Q1 fell from about 169 ms to 3.4 ms. On the real data it fell from 101.8 ms to 2.1 ms ([evaluation](benchmarks/evaluation.md)).

### 2026-12-04 · Aron · T-13, T-15 alert limits and risk weights

- **Asked:** Gemini to analyse the sensor data and recommend alert limits. The data has hundreds of thousands of rows, which would take many hours to read by hand. It was also asked to check our formula for the risk weights of the machines.
- **It produced:** the mean, median and outliers of the sensor values, and suggestions for dangerous ranges.
- **What was wrong:** the alarms were too sensitive. The weights also marked too many machines as high risk, although their values were still in a relatively safe range.
- **What we changed:** Aron rebalanced the weights. The alarm limits were changed to suit the needs of the technicians and the expected output of the factories in the RICE & SHINE case ([`76253f0`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/76253f0)).
- **Evidence:** the rules are in [`seed.sql`](../seed.sql), and the current weights, which were committed with the web application, are in the [methodology](../../docs/web-app/methodology.md#5-risk-score-heuristic-ranking-not-a-probability).

### 2026-12-07 · Jomarie · T-17, T-19, T-20 database tests and monthly report

- **Asked:** ChatGPT to write tests for the database, because writing complete tests alone was difficult with limited Python knowledge. Jomarie explained which tests were needed. He also used it to translate difficult English technical terms into Tagalog, his native language.
- **It produced:** test code for the database and the monthly report ([`7d26f14`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/7d26f14)).
- **What was checked:** the numbers were verified, and a separate program tested whether the output of the monthly report was correct.
- **What was wrong:** no error was recorded.
- **Evidence:** [`test_injection.py`](../tests/test_injection.py) passes. The unsafe query returns all 100 machines and the safe one returns none ([evaluation](benchmarks/evaluation.md)).

### 2026-11-30, 2026-12-03, 2026-12-19 and 2026-12-21 · Htet · meeting records and progress

- **AI use:** very little. Most of the records were made by hand.
- **Asked:** Claude Code, on Sanjay's laptop, to summarise and check who completed which tasks, and to follow the progress of the pushes to GitHub.
- **What was wrong:** no error was recorded.
- **Evidence:** the [SCRUM notes](SCRUM/README.md) and the commit history.

### 2026-12-10 · Isa · T-15 coexistence (migrations 007, 008), pre-release corrections

- **Asked:** Claude Code (Anthropic) was asked to let Aron's T-15 trigger and Rayan's daily check-in run side by side without changing either calculation, then to fix the findings of a pre-release audit: an upgrade path for an older v6 database, the outdated `test_devdb` version check, a database path in `/api/health`, uncached expensive public pages, the phone layout and the setup documentation.
- **It produced:** migrations 007 (`alert_rule.evaluation_mode`) and 008 (one active alert per machine, rule and source), `migrate.py --team-alert-rules` (with its rollback) for a v6 database built before T-13/T-15, a result cache for the risk evaluation, OEE and integrity pages, hashed usernames in `login_attempt`, CSS for 390-820 px screens, the tests and the README changes.
- **What was wrong, and caught during the work:**
  1. `seed.sql` inserts its alert rules with fixed ids 1-4, but in a database built before T-13 those ids already belong to the extension's rules. Copying the rows as they are would have failed or overwritten them. The rules are now matched and added by `rule_code`, with `seed.sql`'s values, and the step refuses if a rule with the same code has different values.
  2. The first version of the cache key used only the database file's modification time. A write that is still in the `-wal` file does not change it, so a stale result could be served. The key now includes the size and time of both files.
  3. Its first edit to `test_devdb.py` was written back with the wrong encoding and turned `Gütersloh` into mojibake; five tests failed. The file was repaired byte by byte and the tests pass again.
  4. The Trello card T-13 asks for `VIB_BASELINE_20` and `ERR_COUNT_3`, while the merged `seed.sql` and the team decision of 6 Dec use `VIB_BASELINE_30`. No threshold was changed: this is listed for the group to confirm.
- **Evidence:** 268 backend tests pass (1 skipped), including `test_team_alert_rules.py`, `test_result_cache.py` and the new security tests. On a copy of a v6 database the full upgrade (team rules, 007, 008) and the full rollback leave every table and the schema identical to the original.

### 2026-12-31 · Sebastian · project documentation (written with Claude Code on Sanjay's laptop)

- **Asked:** Claude Code to expand the overview, compile the features, learning goals and contributions, and then shorten and reword the project reports.
- **It produced:** a new main README and technical guide, updates to the documents in `MachineX-schema/docs/`, `docs/` and `UI/`, `docs/Overview.md`, `docs/FEATURES.md`, `docs/LEARNING-GOALS.md`, `docs/CONTRIBUTIONS.md` and shorter, merged versions of the existing reports.
- **What was wrong, and caught during the work:**
  1. The contribution report credited the original user interface to Rayan, because the commit came from Rayan's account. This was corrected: Sebastian built it.
  2. The main README described the product in detail instead of presenting the project as a submission. The technical part was moved to the MachineX README.
  3. The first contribution report listed a commit by Myo Min Lin as part of `main`, but it exists only on a separate branch.
- **What we changed:** the credit in the reports, the split between the two READMEs, and the note that the work on that branch was not merged.
- **Evidence:** a script checked that linked files and headings exist and that the cited commits are in the history. The test suites were not run again, because no code changed.
- **Still to review:** each member checks their own contributions, and Isa checks the shortened reports.
