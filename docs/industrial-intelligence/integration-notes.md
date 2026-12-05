# Integration notes, limitations and what was not built

## 1. Relation to the team backlog (`MachineX-schema/docs/backlog.md`)

This branch does not edit or replace any teammate's files or the `work_order` table. It **does overlap at the level of features** with several team-owned items (found in the 3 Dec consistency audit; an earlier version of this note wrongly said "no duplication"). Every overlap is labelled in the interface as an optional extension, and none is presented as a team deliverable. Group approval for all of them is **pending**:

| Item (owner) | Interaction | What this branch did |
|---|---|---|
| T-12 / T-16 Q1 timing + index proof (Person 4) | The v4 migration adds four indexes to original tables: `ix_failure_event_ts` and `ix_maintenance_event_ts` (fleet failure/maintenance by time range: overview, risk, calendar, generator anchors), `ix_error_event_ts` (errors per morning across the fleet: risk score, overview) and `ix_alert_machine_ts` (alert history of one machine: lifecycle, machine page). Indexes only; no row or column change. | Our measurements in `performance.md` are **extended-application benchmarks**, not T-12/T-16/T-19. The team's baseline must be measured on a **v3** database without these indexes: `machinex-baseline.db` (pre-migration copy, old names) or, better, a fresh `uv run python ingest.py --rebuild` from the approved files. Q1's telemetry access path is unchanged (telemetry primary key). Adding any of the four to the team schema is Person 4's decision, with their own before/after `EXPLAIN QUERY PLAN`. |
| T-13 `alert_rule` seed rows (Person 5) | Drift and the risk score read `alert_rule` thresholds. | Read-only use; changing the seed changes the results automatically (nothing hard-coded). |
| T-14 work-order status trigger, T-18 work-order form (Persons 5, 7) | Planning needs scheduled jobs. | An **optional planning layer**: a separate `maintenance_plan` table (user-entered planning entries). `work_order` is not read, written or given triggers; the calendar page states that plans are not work orders and that the official requirement (must-have 7) is **not** fulfilled by this branch. Proposed integration (pending group decision): see section 1a. |
| T-15 alert trigger on breaching readings (Person 5) | — | No trigger on `telemetry` or `alert`. |
| T-17 injection demo (Person 6) | — | Values are bound parameters, including machine-ID lists (one generated placeholder per ID; the audit found three places that formatted integer lists into SQL, now fixed). SQL identifiers cannot be bound: `dbinfo.safe_table` accepts only names in an explicit allow-list that also match `^[a-z_][a-z0-9_]*$`, then double-quotes them; the request never supplies a table name. Metric columns are checked against a fixed list before use. Malicious-input tests: `test_alignment.py` (`test_d15_*`, `SqlSafetyTest`). This is not the team's T-17 demo. |
| T-19 / T-20 evaluation, Parquet/DuckDB (Person 6) | The Reports page summarises the live SQLite copy. | Renamed **Operational analytics report (extended application)** with a notice that it is *not* the charter's monthly report (Parquet → DuckDB, never the live DB) and does not fulfil T-20. `performance.md` measures this UI only. Possible later integration: the page could render the DuckDB result file that T-20 produces, instead of querying SQLite. |
| T-13 / T-15 alert rules and trigger (Person 5) | Rayan's `predictive.py` seeds four rules if none exist and writes alerts from Python. | Unchanged (Rayan's code). The extension only writes alerts through the explicit **Record tasks** button and never on view. The D-09 guard lives in `app.py` and does not change the alert lifecycle. |
| Interface ownership (Person 7) | The whole extended UI, the 3D floor and the colour semantics | Presented as a proposal. The 3D view defaults to the story's green/yellow/red rule status (story.md: [CHECK with Person 7]); the four-band risk colours are labelled as a proposed extension. |
| T-21–T-23 report, demo plan, peer review (Person 9) | — | Not touched; this folder can be linked as evidence if the team wants it. |

### 1a. Proposed planning ↔ work-order integration (not built; needs group approval)

1. T-18's form creates `work_order` rows (Person 7); T-14's trigger enforces the transitions (Person 5).
2. A planning entry could gain one nullable column `work_order_id REFERENCES work_order` and a button "raise as work order" that calls T-18's code. The calendar would then show official work orders as their own event class (status colours from the charter), and plans without a work order as drafts.
3. Q1's "machines without an open work order" exclusion would then apply automatically. Today `work_order` is empty, so it changes nothing; the gap is documented.
Nothing of this is implemented, so no teammate's work is pre-empted.

### 1b. Rayan's write-on-view defect (finding for team coordination, D-08)

On Rayan's original server (port 8000, `d3adbe3`), opening the check-in sends `POST /api/daily-report/generate`, which writes alerts. Its log shows such POSTs at 19:07–19:08, 19:32 and 20:23 on 3 Dec; the 19:32 call wrote alerts 31–34 (report day 2015-04-01) into the original runtime database, whose SHA-256 therefore changed from `a825c5c3…` to `4a703a2c…` (unchanged since 19:32). Who opened the page is not recorded. The source history in that file is untouched. We did not modify Rayan's code or delete those alerts; whether to stop that server or remove the rows is the owner's decision. In this branch, viewing never writes (e2e `test_02`, `test_12`; `test_alignment.test_d08_*`).

Rayan's files are extended, never replaced: `app.py` (routes added, write guard, read-only GETs), `tasks.js`, `views/map.js`, `detail.js`, `api.js`, `main.js`, `index.html`. `predictive.py`, `state.js`, `ui.js`, `floor.js`, `list.js`, `style.css` and `test_predictive.py` are unchanged. The original screens `#/`, `#/site/<id>`, `#/view` still work (e2e-tested).

## 2. Database safety

* The original runtime database (database of Rayan's local server) was only ever **read** by this branch, through SQLite's online backup API. Its SHA-256 was `a825c5c3…e364` when copied; it is now `4a703a2c…` because **Rayan's own server on port 8000 wrote alerts 31–34 at 19:32** (section 1b). Its source-history tables are identical to our copies (verified by row fingerprints).
* Databases of this branch (all in `%LOCALAPPDATA%\MachineX`): `machinex-baseline.db` (v3 pre-migration copy, old names, untouched), `machinex-dev.db` (v4, old names, kept as it was, incl. alert 8 below), `machinex-dev-pre-alignment.db` (backup of v4 taken before the alignment), `machinex-dev-v5.db` (**current**, approved names, corrected scenarios).
* Alert 8 in `machinex-dev.db` (machine 51, rotate) was auto-closed as *fixed* on 2015-04-01 and is now *open*: the 8002 log shows two `POST /api/tasks/8/inspected` at 19:10:55 and 19:10:57 (tick, untick on an earlier morning; the D-09 defect, now guarded). Who clicked is unknown, and the intended state cannot be established from the log, so the record was **left as it is for review**; the v5 copy carries the same row.
* The 17 original tables are fingerprinted (SHA-256 of ordered rows) before and after migration: 0 changed. Tests run on throw-away copies.

## 3. Known limitations (honest list)

1. **The historical source is simulated.** The Azure predictive-maintenance CSVs are generated data; the retrospective evaluation measures agreement with that generator, not real-world accuracy.
2. **All OEE, state, downtime, MTTR and MTBF numbers are simulated** (scenario generator assumptions). They are marked as such everywhere and are unavailable in Historical mode.
3. **The risk score is a heuristic ranking**, not a probability. Weights are configured, not fitted.
4. **CORS.** Rayan's original `send_json` adds `Access-Control-Allow-Origin: *`. Writes are now protected (JSON content type + same-origin check), but any web page open in the same browser could still *read* API responses while the server runs. Not changed, to keep the original behaviour; recommended fix: remove the header (the UI is same-origin).
5. **No authentication.** Single-user localhost tool; the server binds to 127.0.0.1 only.
6. **Fleet OEE over 30 days takes ~1.4 s** (measured). Acceptable for an on-demand view; a per-shift summary table would make it instant if needed.
7. **Schematic layout.** Machine positions in the 3D/2D factory are generated (configured), not real floor plans.
8. **Map distances in the supply network are compressed** (cube root around the median centre) so that the two NRW pairs and Frankfurt are all readable; the note on the page says so.
9. **3D frame rate** was measured on this computer only (120 FPS = display limit). The 2D plan is the fallback when WebGL is unavailable.
10. **Planning is local.** Plans are stored in the development database; there is no notification, no calendar sync, no technician login.

## 4. Not built (out of scope or deliberately left)

* No machine-learning model (the brief asks for transparent rules + heuristic; a trained model on generated data would only learn the generator).
* No real-time streaming; "Simulation mode" replays generated scenarios.
* No push, PR, merge or deployment: everything is a local branch with local commits.
