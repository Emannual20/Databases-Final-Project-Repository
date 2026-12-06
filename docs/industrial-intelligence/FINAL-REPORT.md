# MachineX industrial intelligence platform: final report

_For review by the group or another reviewer. Date: 3 Dec 2026. All numbers below were measured or tested on the development machine. Nothing here is an estimate unless it says so._

> **Superseded in part (3 Dec 2026, evening).** This report describes the first version (branch `feature/industrial-intelligence`, `b8ce942`, schema v4). A read-only consistency audit then found 19 discrepancies (D-01 … D-19), most importantly that this version showed the **superseded** plant names and technician (Ahlen, Warendorf, Beckum, Soest, Lauingen/Bavaria, Stefan Wagner) instead of the approved Düsseldorf, Gütersloh, Bielefeld, Cologne, Frankfurt (Hesse) and Tom Brown. The corrected version is on branch `feature/industrial-intelligence-aligned` with schema v5; see **[ALIGNMENT-REPORT.md](ALIGNMENT-REPORT.md)**. Statements below that the audit found inaccurate are corrected in place and marked *[corrected]*.

## 0. Where everything is

| Item | Location |
|---|---|
| Git worktree / branch | `<local project folder>`, branch `feature/industrial-intelligence` |
| Commits (local only) | `e6e7da4` (main work) and `9453032` (chart legend fix), on top of Rayan's `d3adbe3` |
| Development database | `%LOCALAPPDATA%\MachineX\machinex-dev.db` (schema v4, 187 MB). A pre-migration copy is kept as `machinex-baseline.db` |
| Running server | `http://127.0.0.1:8002/`, bound to localhost only |
| Documentation | `docs/industrial-intelligence/`: README, methodology, schema-er (Mermaid), api, performance, integration-notes |
| Rebuild commands | see `docs/industrial-intelligence/README.md` → "Run it" |

## 1. What was asked

The brief asked for nine integrated, database-driven modules on top of Rayan's MachineX UI, all on the same stack: vanilla JS, Python standard-library HTTP server, SQLite. The modules:

1. Management dashboard
2. Historical sensor analytics, with a fix for future leakage
3. Lifecycle timeline
4. Advanced machine explorer
5. Risk and reliability
6. Maintenance planning calendar
7. Supply network
8. Interactive 3D factory
9. Machine states, downtime and OEE

It also asked for a reproducible scenario generator with provenance labels, Historical and Simulation modes, a fix for the POST-on-view defect, full tests (maths fixture, backend, browser, offline, regression), measured performance, documentation with an ER diagram, and a live local demo. The constraints: no GitHub writes, no changes to Rayan's work or the original data, nothing paid, nothing deployed.

## 2. What was delivered

| # | Module | Route | Main contents |
|---|---|---|---|
| 1 | Management overview | `#/overview` | Historical KPIs (derived/historical badges), simulated KPIs in Simulation mode, about 12 linked ECharts panels with click-through. OEE and downtime show "unavailable in historical mode" with the reason |
| 2 | Sensor analytics | `#/sensors`, `#/machine/<id>/sensors` | 4 linked charts with min/max bands, moving average, rule threshold / baseline / event markers, visible-range statistics, multi-machine comparison. Data stops at `as_of`; anything later appears only in an explicitly labelled retrospective view |
| 3 | Lifecycle | `#/lifecycle` | vis-timeline of errors, failures, maintenance, alerts and tasks, with filters and a detail panel. "Sensor charts at this moment" jumps to that point. CSV export |
| 4 | Machine explorer | `#/explorer`, `#/machine/<id>` | Tabulator table or card grid, filters, comparison of 2–4 machines (table plus radar), machine page with tabs |
| 5 | Risk & reliability | `#/risk` | A transparent heuristic score from six weighted factors (weights stored in the database; not a probability), factor-contribution ranking, plant × sensor heatmap, per-machine explanation, retrospective chronological evaluation, reliability block (historical values, plus simulated MTBF/MTTR/availability) |
| 6 | Planning calendar | `#/planning` | FullCalendar showing recorded events, rule tasks, simulated stops and user plans. Plan form with technician suggestion and server-side validation (technician double-booking and machine conflicts are refused). Drag to reschedule, workload table |
| 7 | Supply network | `#/network` | Cytoscape graph with geographic (compressed) and flow layouts. Downstream/upstream reach via a recursive CTE, Q8 impact, exposure note |
| 8 | 3D factory | `#/factory3d` | Three.js, one InstancedMesh per machine type, colour by risk / type / simulated state, playback slider over the report day, hover and click select the machine app-wide, FPS benchmark button. A 2D SVG plan is the fallback |
| 9 | States & OEE | `#/oee` (Simulation mode) | State Gantt for up to 12 machines, stop-episode drill-down (waiting for technician / repair / waiting for parts / restart), loss waterfall, downtime Pareto, OEE by plant/model/machine/shift/product, trend, CSV export |

Extras: predictive check-in (`#/predictive`), scenario manager and generator (`#/scenarios`), database analytics with a live ER diagram, integrity check and EXPLAIN runner (`#/database`), printable reports and API reference (`#/reports`). Rayan's original screens `#/`, `#/site/<id>` and `#/view` are unchanged in behaviour and restyled.

**Shared shell.** A context bar holds factory, machine, type, as-of day, period, shift, Historical/Simulation mode and scenario. It persists, and every module follows it. Light and dark themes. Modules load lazily, and switching cancels in-flight requests.

**Backend.** `UI/backend/industrial/` contains 11 modules. Every GET opens the database read-only (`mode=ro`). *[corrected]* Values are bound parameters, but in this version three places formatted integer machine-ID lists into SQL (`generator.py`, `risk.py`, `operations.py`) and the database page used table names from `sqlite_master` without an allow-list; both were fixed in the aligned version (D-15).

**Schema v4.** The migration (`MachineX-schema/migrations/004_industrial_extension.sql`) only adds things: 18 tables (scenarios, shifts, states, stop episodes, activities, production counts, plans, layout, settings, provenance, `sensor_day`), triggers for no-overlap, production-only-in-RUN and activity-inside-episode, and indexes. The migration script fingerprints the 17 original tables before and after: **0 changed**.

**Scenario generator (mx-opsgen/1.0).**
- Seeded and deterministic.
- Every recorded failure and maintenance event anchors a stop at its real timestamp; only the durations are simulated.
- Technician waiting time comes from simulated contention for technicians, not from a constant.
- 9 profiles (normal, high reliability, frequent breakdowns, technician shortage, parts delays …), editable shift calendars and parameter overrides.
- A validation report and a fingerprint are stored with each scenario.

**OEE.**
- planned time = scheduled − excluded
- A = run / planned
- P = Σ(ideal cycle × count) / run
- Q = good / total
- Group figures are pooled (times and counts summed, then divided once), never averaged and never capped. Impossible values are flagged.

## 3. Defects in the original that were fixed

| Defect | Before | After |
|---|---|---|
| Viewing writes data | Opening the check-in sent a POST that created tasks | GET plus a read-only preview. Tasks are written only by an explicit **Record tasks** button. Tested: an HTTP test shows every GET leaves the DB file hash unchanged; a browser test shows no POST on view |
| Future leakage | Machine statistics used data after the selected day | Every query is bounded by `as_of` (06:00 of the selected day). Tested: results are identical after deleting all later data |
| Cross-site writes | A `text/plain` POST from any website was accepted | POST requires `Content-Type: application/json` and a same-origin `Origin` (otherwise 415 / 403). Tested |

## 4. Verification

| Suite | Count | Result |
|---|---:|---|
| `UI/backend/tests/test_predictive.py` (Rayan's original) | 6 | pass |
| `test_oee_math.py`: the brief's fixture (A 84.4444 %, P 90.0000 %, Q 97.3684 %, **OEE 74.0000 %**) plus edge cases, pooling, clipping, reliability | 30 | pass |
| `test_industrial.py`: migration safety, triggers, generator determinism and coverage, OEE vs a raw-interval recomputation, read-only GETs, write guard, plan conflicts, input validation, no future leakage | 24 | pass |
| `test_devdb.py`: real 2015 data, read-only. Window-function drift equals `predictive.detect` on 21 mornings with 0 differences; README example of 31 Mar 2015 (maintenance for machines 17, 33, 39, 51, 93; machine 17 high, 75.1) | 6 | pass |
| `MachineX-schema/tests` (team's schema and pipeline tests) | 90 | pass |
| `tools/e2e/test_e2e.py` (Playwright + system Chrome, on a temporary DB copy): 20 routes × 2 modes with no console error, no failed request and **no non-localhost request**; no POST on view; shared selection; Simulation mode; 2D/3D; plan create plus conflict; dark theme | 9 | pass |

**Total: 156 unit and integration tests plus 9 browser tests, all passing** (at `b8ce942`; the team's 90 tests were then the old-name version. Current counts: ALIGNMENT-REPORT.md). The final live check in Chrome (overview, OEE, 3D, risk) showed 0 console errors.

## 5. Measured performance (on this computer; full tables in `performance.md`)

- **API, median of 5 runs:**
  - Most endpoints take 10–130 ms.
  - Overview over 90 days: 261 ms.
  - Fleet OEE: 0.60 s for 7 days and 1.41 s for 30 days.
  - Retrospective evaluation (Feb–May): 0.87 s.
- **Page load until content is rendered** (headless Chrome, median of 3): 0.31–0.96 s per module. The slowest is States & OEE.
- **3D:** 120 FPS (the display limit) with 20 machines, 10 draw calls and 262 triangles.
- **Query plans:**
  - Fleet drift from `sensor_day`: 3.2 ms, against 12.3 ms for the original raw-telemetry query, with identical results.
  - Recursive supply-network CTE: 0.25 ms.
- **Migration:** 7 s for the schema and `sensor_day`, plus 32 s to generate the three default scenarios (about 338 k state intervals).

## 6. Before / after evaluation

| Aspect | Rayan's original (`d3adbe3`) | Earlier alternative attempt (`b4c3132`, not modified) | This branch |
|---|---|---|---|
| Scope | Check-in, map, floor, list | 27 files, +1.8 k lines; one `industrial.js` and one `industrial.py`; original UI moved to `legacy.html` | 57 non-vendor files, +9.6 k lines; 14 lazy-loaded view modules, 11 backend modules; original UI kept in the same shell |
| Nine modules | — | Partial | All nine plus check-in, scenarios, DB analytics, reports |
| Data provenance | Not labelled | Partial | Six classes, badge on every KPI and panel; Historical vs Simulation separated |
| OEE correctness | — | — | Brief's fixture exact; pooled; never capped; flagged |
| POST-on-view | Present | — | Fixed and tested (HTTP and browser) |
| Future leakage | Present | — | Fixed and tested |
| Tests | 6 (+90 schema) | 7 new | 60 new backend + 9 browser (+ the original 96) |
| Performance numbers | — | Benchmark document | Measured API, page, 3D and query-plan figures, with the scripts to reproduce them |

_The earlier-attempt column is based only on its committed file list and test count. Its features were not run or judged in depth._

## 7. Safety and GitHub verification

| Check | Result |
|---|---|
| Push / upload / PR / issue / settings changes | **None.** The branch has no upstream. `git ls-remote origin` (read-only) lists only `main`, `feature/ui-predictive-maintenance`, `T-10-acceptance-lines`, `T-24-story-names` and `T-28-align-with-board`; this branch is not on GitHub |
| Merge / rebase with main, history rewrite, force-push, branch deletion | None. Local `main`, `feature/ui-predictive-maintenance` and the earlier alternative branch `feature/industrial-intelligence-local` are untouched |
| Rayan's checkout (`Databases-Final-Project-Repository`) | Clean (`git status` shows 0 changes), still at `d3adbe3` |
| Earlier alternative worktree | Clean, still at `b4c3132` |
| Original runtime database | *[corrected]* This branch only ever **read** it, through SQLite's backup API; its SHA-256 was `a825c5c32dba71fd…e364` when copied. It is **no longer** that value: at 19:32 Rayan's original server on port 8000 (which writes on page view) added alerts 31–34, so the file is now `4a703a2c…`. Its source-history tables are unchanged (row fingerprints equal to our copies). Who opened that page is not recorded. |
| Credentials / telemetry / external services | None committed (staged files scanned). All libraries vendored. The e2e test fails on any request to a host other than 127.0.0.1 |
| Server binding | 127.0.0.1 only |
| Paid tools / APIs | None |

## 8. Known limitations (stated honestly)

1. The Azure source data is itself generated. Evaluation figures show agreement with that generator, not field accuracy.
2. Every OEE, state, downtime, MTTR and MTBF figure is **simulated** and labelled as such. These figures are unavailable in Historical mode.
3. The risk score is a configured heuristic, not a fitted probability.
4. Rayan's original `Access-Control-Allow-Origin: *` header is still there. Writes are protected, but other local pages could still read API responses. Recommended fix: remove the header.
5. No authentication; this is a single-user local tool.
6. Fleet OEE over 30 days takes about 1.4 s. A per-shift summary table would make it instant.
7. The factory layout is schematic, not a real floor plan, and the network map compresses distances; both are labelled in the UI.
8. The 3D frame rate was measured on one machine only.

## 9. Relation to teammates' work

*[corrected]* No teammate's file is edited and `work_order` is not touched, but several features **overlap** team-owned items at the feature level (planning vs T-18, performance work vs T-12/T-16/T-19, reports vs T-20, the UI vs Person 7); see integration-notes.md §1. All are labelled as optional extensions pending group approval. Plans are stored in a separate `maintenance_plan` table; `work_order` (T-14, T-18) is not touched, and no triggers are added on `telemetry` or `alert` (T-15). One coordination point: v4 adds timestamp indexes on `failure_event`, `maintenance_event`, `error_event` and `alert`. That means **T-12's "without extra index" baseline should be measured on a v3 database.** Details are in `integration-notes.md`.

## 10. Suggested next steps (not done)

- Decide whether to remove the CORS `*` header.
- Have a teammate review before anything is pushed; pushing and opening a PR is the owner's decision.
- Optionally add a per-shift OEE summary table for faster 30–90-day views.
- Link `maintenance_plan` to `work_order` once T-18 lands.
