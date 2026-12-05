# MachineX: alignment and correction report (D-01 … D-19)

_3 December 2026. For independent review by the group. Every number below was measured, queried or tested on the development machine on this date. Nothing is an estimate unless it says so. Group approval has **not** been obtained for anything; where a decision belongs to the group it is marked as pending._

---

## 1. Executive summary

The read-only audit of the industrial-intelligence extension found 19 discrepancies, the most serious being that the extension (and its database copy) still used the **superseded** company story: plants Ahlen, Warendorf, Beckum, Soest, Lauingen (Bavaria) and technician Stefan Wagner, instead of the approved **Düsseldorf, Gütersloh, Bielefeld, Cologne, Frankfurt (Hesse)** and **Tom Brown**.

This correction pass:

* moved the extension onto the approved project files of `main` `c2a94c5` (docs, `schema.sql`, `seed.sql`, `queries.sql`, team tests) on a **new local branch** `feature/industrial-intelligence-aligned`; the old branch is untouched;
* migrated an **isolated copy** of the development database to schema v5 in one checked transaction (approved plant names and the Hesse state via a rebuild of `plant` with the approved definition, Tom Brown, city coordinates by `plant_id`, event links, product placement rules, a technician double-booking trigger) and proved that every source-history table is byte-for-byte identical to the backup;
* rewrote the scenario generator (mx-opsgen 1.1): simultaneous failures are one stop with every original id and timestamp kept, no stop is delayed, restart checks are done by the operator (0 technician overlaps), a transparent specialty hierarchy with labelled fallbacks, products placed per the case brief;
* fixed the auto-closed-task reopening defect, SQL formatting of id lists, an identifier allow-list, machines-vs-tasks counts, the MTTR family, colour semantics, report labels and the claims in the earlier report;
* found and fixed three further defects during the browser walkthrough (§25);
* verified everything with 97 backend tests (0 skipped), the team's 90 schema tests (approved version), 12 Playwright tests including a **real WebGL click**, a 21-route walkthrough in the owner's Chrome with no console errors and no write requests, and an independent OEE recomputation that matches the API to six decimals.

Status: **15 of 19 FIXED AND VERIFIED**, 1 DISCLOSURE ADDED (D-07), 2 PENDING GROUP APPROVAL (D-06, D-18), 1 OUTSIDE AUTHORIZED SCOPE (D-08 on Rayan's server; the extension's side is fixed and verified). Nothing was pushed, merged or uploaded.

One new observation needs the owner's attention (§25, N-4): The earlier alternative implementation's worktree `MachineX-industrial-intelligence-local` and its branch `feature/industrial-intelligence-local` **no longer exist**. They were removed at about 20:21 local time, while this session ran no command. Commit `b4c3132` is still present as an unreferenced object.

## 2. Reference materials reviewed

| Material | Location | State |
|---|---|---|
| Approved project (T-10 revision, 2 Dec 2026) | `main` @ `c2a94c5` | read only |
| Reference folder | `OneDrive …\Desktop\Databases-Final-Project-Repository-main` | equal to `c2a94c5` ignoring CRLF; read only |
| Rayan's UI | `Databases-Final-Project-Repository` @ `d3adbe3` (`feature/ui-predictive-maintenance`), clean | read only |
| Specification | `MachineX-schema/README.md`, `docs/` (charter, backlog, data contract, story, case brief), `schema.sql`, `seed.sql`, `queries.sql`, `tests/` | synced into the branch from `c2a94c5` unchanged |
| City coordinates | Wikipedia (Gütersloh), OSM wiki and latlong.net (Bielefeld), GeoDatos and Nations Online (Frankfurt), Wikipedia (Düsseldorf, Cologne) | city-centre values, WGS84 |

## 3. Original project alignment

* The approved specification in `MachineX-schema/` is identical to `c2a94c5` (`git diff c2a94c5 -- MachineX-schema/README.md MachineX-schema/docs MachineX-schema/schema.sql MachineX-schema/seed.sql MachineX-schema/queries.sql MachineX-schema/tests` is empty). The two superseded root files (old case brief, old story) were removed exactly as on main.
* The company tables of the v5 database are verified **equal** to an in-memory build of the approved `schema.sql` + `seed.sql` (migration step, and `test_alignment.IdentityTest`).
* Rayan's predictive rule model is unchanged and still reproduces `predictive.detect` exactly (§17).
* Everything beyond the specification is labelled in the interface as an optional extension: planning ("not a work order"), the four-band risk score ("proposed, not approved"), the reports page ("not T-20"), simulated values (purple "Simulated" badges), the 3D floor ("schematic, not a digital twin").

## 4. Corrected factory directory

| ID | City (approved) | State | Role, staff, area | Machines | Coordinates (city, WGS84) |
|---|---|---|---|---|---|
| 1 | Düsseldorf | NRW | unchanged | 25 | 51.227, 6.774 |
| 2 | Gütersloh | NRW | unchanged | 20 | 51.907, 8.379 |
| 3 | Bielefeld | NRW | unchanged | 24 | 52.021, 8.535 |
| 4 | Cologne | NRW | unchanged | 23 | 50.938, 6.960 |
| 5 | Frankfurt | **Hesse** | unchanged | 8 | 50.111, 8.682 |

Coordinates live in one table, `plant_location` (`precision='city'`, `source`, provenance `configured`), keyed by `plant_id`. No city name is used as a lookup key anywhere in Python or JavaScript (test `test_no_coordinates_in_code`). Rayan's map cards are positioned by `plant_id`.

## 5. Corrected technician directory

| ID | Name | Specialty | Coverage (H = home) |
|---|---|---|---|
| 1 | **Tom Brown** (same id; was Stefan Wagner) | Mechanical | 2H, 3 |
| 2 | Murat Yilmaz | Electrical | 2H |
| 3 | Anna Schulte | Hydraulics | 1H |
| 4 | Lukas Meyer | Mechanical | 3H, 4 |
| 5 | Elif Demir | Hydraulics | 4H, 1 |
| 6 | Thomas Huber | Mechanical | 5H |
| 7 | Petra Lange | Vibration analysis | 1H, 2, 3, 4 |

All 13 coverage rows are identical to `seed.sql`. No technician was invented. The 31 Mar check-in shows all seven names, including Tom Brown (browser test `test_11`).

## 6. Database migration strategy

* **Isolated copy only.** `machinex-dev-v5.db` was created from a copy of the v4 development database; the v4 file was first backed up as `machinex-dev-pre-alignment.db`. The original runtime database, the v4 file, the v3 baseline and the backup were passed as `--protect` paths, which the tool refuses to open for writing.
* **One transaction.** `migrate.py --v5` checks `user_version = 4`, fingerprints all original tables, then runs `005_story_alignment.sql` inside `BEGIN … COMMIT`. `plant` is rebuilt with SQLite's documented procedure (create `plant_v5` with the approved DDL including `CHECK (state IN ('NRW','Hesse'))`, copy through an id-keyed rename map, drop, rename) with `foreign_keys=OFF` for the rebuild only. **Before COMMIT** it runs `PRAGMA foreign_key_check` (0 violations), checks the plant count, compares all company tables to the approved files and the stable columns to the fingerprint; any failure rolls back. No constraint was bypassed: the final database enforces every original constraint plus the new ones.
* **Then** it records `schema_migration` v5, sets `user_version = 5`, regenerates the three default scenarios with the same seeds, runs `ANALYZE`, `integrity_check` (ok) and a final fingerprint comparison. Duration 56 s. Report: `%LOCALAPPDATA%\MachineX\migration-report-v5.json`.
* The migration is idempotent on an already-renamed database and also converts an old-named database (test `test_old_named_db_is_renamed_by_v5`).

## 7. Original data preservation

| Check | Result |
|---|---|
| 15 source/original tables (`machine`, `machine_type`, `plant_machine_type`, `product_series`, `plant_supply`, `component`, `technician_assignment`, `alert_rule`, `telemetry`, `error_event`, `failure_event`, `maintenance_event`, `alert`, `work_order`, `quarantine`) v5 vs pre-alignment backup | **identical** SHA-256 row fingerprints (`test_source_history_identical_to_pre_alignment_backup`) |
| `plant`, `technician` | only the approved names/state differ; ids, roles, staff, areas, specialties, active flags identical |
| Telemetry rows | 876,100 (unchanged) |
| Machines | 100; ids, names, types, ages, plants unchanged; machine 17 = Machining Centre 3, Gütersloh |
| Original runtime DB (Rayan's) | never written by this branch (§31) |

## 8. Source code changes (this branch, relative to `b8ce942`)

* `MachineX-schema/migrations/005_story_alignment.sql` (new): plant rebuild, Tom Brown, `plant_location`, `stop_episode.required_specialty` + `assignment`, `stop_episode_component` + trigger `trg_episode_component_fits`, trigger `trg_activity_technician_free`, `product.operation_kind`, `product_operation` + trigger `trg_product_operation_plant`.
* `UI/backend/industrial/migrate.py`: `migrate_v5`, approved-company comparison, `--v5`.
* `UI/backend/industrial/generator.py`: mx-opsgen 1.1 (grouping, merge-into-ongoing, `assign()` hierarchy, operator restart check, product map from DB, bound placeholders, 8 new validation checks).
* `UI/backend/app.py`: plant coordinates join; `alert_lock` / `annotate_locks`; 409 on ticking locked tasks.
* `industrial/network.py`, `dbinfo.py` (`safe_table` allow-list), `risk.py` and `operations.py` (bound placeholders; MTTR family; failure stops vs failed components; as-of boundary report), `analytics.py` (task counts).
* Frontend: `map.js` (cards by `plant_id`), `network.js` (to-scale geography with overlap nudging), `tasks.js` (locked tasks), `overview.js`, `risk.js`, `reports.js`, `planning.js`, `main.js`, `factory3d.js` (rule-status colours default, legend, `window.__mx3d` test hook).
* Tests: `test_alignment.py` (new, 25), `test_devdb.py` (v5, 12), `test_industrial.py` (v5 fixture), `tools/e2e/test_e2e.py` (12).

## 9. Documentation changes

* Synced the approved team documentation from `c2a94c5`.
* `UI/README.md`, `UI/instructions.md`: example names corrected.
* `docs/industrial-intelligence/README.md` (v5 run instructions, current test counts), `methodology.md` (generator 1.1, reliability definitions, window boundary, machines vs tasks, colour semantics), `integration-notes.md` (feature-level overlaps honestly listed, planning ↔ work-order proposal, Rayan's write-on-view finding, index rationale and v3 baseline, accurate SQL-safety claim, database inventory, alert 8), `performance.md` (labelled extended-application benchmarks; v5 re-measurement), `FINAL-REPORT.md` (marked superseded; false claims corrected in place), `schema-er.md` and `api.md` regenerated from the v5 catalogue, this report.

## 10. D-01 … D-19 correction matrix

| ID | Original finding | Action taken | Evidence | Test result | Status |
|---|---|---|---|---|---|
| D-01 | Superseded plant names (Ahlen, Warendorf, Beckum, Soest, Lauingen/Bavaria) in DB, APIs, every module | Migration 005 on an isolated copy: approved names and Hesse, approved DDL, FK check before commit; hard-coded strings removed | `GET /api/plants`; v5 `plant`; obsolete-name scan of active code; browser walkthrough of 21 routes | `test_approved_identities`, `IdentityTest` (8), e2e `test_11`; 0 obsolete names on any page | FIXED AND VERIFIED |
| D-02 | Technician 1 shown as Stefan Wagner | `UPDATE … SET full_name='Tom Brown' WHERE technician_id=1`, id kept; generator description rewritten | v5 `technician`; 31 Mar check-in shows Tom Brown | `test_technician_directory`, `test_approved_identities`, e2e `test_11` | FIXED AND VERIFIED |
| D-03 | Coordinates of Lauingen (Bavaria); map keyed by old names | `plant_location` by `plant_id` with city-level sources; map and network read it | §4 table; network screenshot: true bearings | `test_coordinates`, `test_no_coordinates_in_code`, `test_plants_api_and_network` | FIXED AND VERIFIED |
| D-04 | README Q1 (`plant='Gütersloh'`) returned 0 rows | Fixed by D-01; Q1–Q10 run from the approved `queries.sql` | Q1 at 2015-03-31 06:00, Gütersloh: machine 17, Machining Centre 3, 3 errors, +31.9 % first | `test_q1_demo_moment_guetersloh`, `test_all_ten_original_queries_run` | FIXED AND VERIFIED |
| D-05 | Branch carried old docs/tests and deleted root files | Synced from `c2a94c5`; extension docs updated | `git diff c2a94c5 -- MachineX-schema/...` empty | team suite 90/90 on the approved version | FIXED AND VERIFIED |
| D-06 | Planning ran parallel to the (unbuilt) work-order workflow (T-18) | Relabelled "Planning layer (optional extension)", "not a work order"; integration design documented, not built | planning page notice; integration-notes §1a | e2e `test_07` (plan + conflict) still green | PENDING GROUP APPROVAL |
| D-07 | Parallel performance measurements; 4 indexes on original tables | Benchmarks labelled "extended-application", not T-12/T-16/T-19; each index justified; v3 baseline kept (`machinex-baseline.db`) | performance.md scope note; integration-notes T-12 row | n/a (documentation) | DISCLOSURE ADDED |
| D-08 | Rayan's server (8000) writes alerts on page view; alerts 31–34 written to the runtime DB at 19:32 | Not touched (Rayan's code, server and DB). Finding documented with log evidence. In this branch: GET-only views, explicit Record-tasks button | integration-notes §1b; 8000 log; 8002 log 584 GET / 0 POST during the walkthrough; v5 hash unchanged | `test_d08_*`, e2e `test_02`, `test_12` | OUTSIDE AUTHORIZED SCOPE (extension side FIXED AND VERIFIED) |
| D-09 | Ticking then unticking an auto-closed task reopened it | `alert_lock`: auto-closed/closed tasks cannot be ticked (409), only a manual tick can be unticked; UI shows a lock and the reason | 31 Mar check-in shows 🔒 on tasks closed later | `test_d09_*` (2), no skips | FIXED AND VERIFIED (alert 8 left for review, §25) |
| D-10 | RESTART_CHECK kept the technician: 535 / 165 / 288 apparent overlaps | Restart check done by the operator; technician stays booked through parts waits; DB trigger rejects double bookings | 0 restart checks with technician; validation `technician_double_booked = 0` in all 3 scenarios | `test_unattended_restart`, `test_double_booking_trigger` | FIXED AND VERIFIED |
| D-11 | 36 failure stops started late (35 = second component in the same hour) | Events grouped per machine and timestamp into one stop; events during a stop join it; all ids/timestamps in `stop_episode_component`; trigger enforces placement | baseline: 394 failures → 372 stops (22 multi-component), 0 late anchors | `test_simultaneous_failures_one_stop`, `test_delayed_anchor_trigger` | FIXED AND VERIFIED |
| D-12 | 230/394 faults handled by a non-matching specialty without explanation | Hierarchy coverage > specialty (wait ≤ 120 min) > availability > workload > home; every stop labelled qualified / fallback_specialist_busy / fallback_no_specialist_coverage; not forced to 100 % | baseline 168 / 52 / 152 (45.2 % match); no-coverage cases are structural (e.g. no Mechanical technician covers Düsseldorf) | `test_assignment_labels`, `test_qualified_semantics` | FIXED AND VERIFIED |
| D-13 | RS-C header assembly also produced at plants 1 and 3 | `product_operation` table + trigger: series work only at its assembly plant, fit-out only via a supply link | 17 mapping rows; validation `product_not_allowed_at_plant = 0` | `test_product_mapping` | FIXED AND VERIFIED |
| D-14 | Live-DB reports page looked like the T-20 monthly report | Renamed "Operational analytics report (extended application)", notice "not T-20" | reports page | walkthrough | FIXED AND VERIFIED |
| D-15 | Id lists formatted into SQL; table names from `sqlite_master` | Generated bound placeholders; `safe_table` allow-list + identifier regex + quoting; docs corrected | code; integration-notes T-17 row | `test_d15_*`, `SqlSafetyTest` | FIXED AND VERIFIED |
| D-16 | Overview counted machines (5/7), check-in counted tasks (6/8) without saying so | Overview shows both, with tooltips; 14 components needing attention | API: 5/7 machines, 6/8 tasks, 14 components | `test_d16_counts`, `test_tasks_versus_machines_on_demo_morning` | FIXED AND VERIFIED |
| D-17 | "MTTR" was active repair only | Separate KPIs: MTTR = time to restoration, mean active repair, mean waiting, mean fault downtime; failure stops vs failed components; definitions in API and tooltips | risk page (simulation) | `test_reliability_*`, devdb boundary test | FIXED AND VERIFIED |
| D-18 | Four risk bands and type colours vs the story's green/yellow/red [CHECK with Person 7] | 3D view defaults to rule status (green/yellow/red), legend per mode, four bands labelled "proposed" | 3D page, risk page header | walkthrough | PENDING GROUP APPROVAL |
| D-19 | Earlier report claimed the runtime DB hash was unchanged | FINAL-REPORT corrected: hash changed at 19:32 by Rayan's server; this branch only read it | FINAL-REPORT §"Original runtime database" | n/a (documentation of a fact verified by hash and log) | FIXED AND VERIFIED |

## 11. Before-and-after evidence

| Item | Before (v4, `b8ce942`) | After (v5, this branch) |
|---|---|---|
| Plant 2 / 5 | Warendorf / Lauingen, Bavaria | Gütersloh / Frankfurt, Hesse |
| Technician 1 | Stefan Wagner | Tom Brown |
| Q1 with `plant='Gütersloh'` | 0 rows | machine 17 first, 3 errors, +31.9 % |
| Restart checks with a technician | 535 / 165 / 288 | 0 / 0 / 0 |
| Late-starting failure stops | 36 | 0 |
| Baseline failure stops | 394 (one per component) | 372 stops, 394 failed components |
| Specialty match (failure stops) | 41.6 % unlabelled | 45.2 %, every stop labelled |
| ASM-HEADER at plants 1, 3 | yes | no (trigger) |
| Fleet OEE 24–31 Mar (scenario 1) | 83.63 % | 84.07 % |
| Ticking an auto-closed task | overwrote, untick reopened | 409, lock shown |
| Backend / browser tests | 66 / 9 | 97 / 12 |

## 12. Corrected simulation methodology

See `methodology.md` §6 and §9. Summary: deterministic per seed (verified: regenerating gives identical SHA-256 fingerprints over episodes, activities, links, states and counts); recorded events anchor stops at their exact timestamps; all durations, shifts, cycle times and part counts are labelled assumptions for a fictional company.

## 13. Technician scheduling validation

* Database trigger `trg_activity_technician_free`: no technician in two activities at the same time within a scenario (an insert that overlaps is rejected; test).
* Validation in all three scenarios: `technician_double_booked 0`, `technician_outside_coverage 0`, `restart_check_with_technician 0`.
* Assignment classes (failure stops): baseline 168 qualified / 52 specialist busy / 152 no covering specialist; breakdowns 56 / 10 / 55; technician shortage 43 / 12 / 66. The no-coverage share follows from the approved coverage (no Mechanical technician at plant 1, Electrical only at plant 2, no Hydraulics at plants 2 and 3).

## 14. Simultaneous component failure handling

All recorded events of one machine at one timestamp form one stop (`role='at_start'`). An event during an ongoing stop joins it (`role='during_stop'`; 2 in the baseline). Every `failure_event` and `maintenance_event` id is linked exactly once (`source_events_not_linked 0`), inside its stop (`source_event_outside_its_stop 0`), at the stop start for anchors (`anchored_stop_not_at_source_time 0`); the trigger `trg_episode_component_fits` enforces it. Repair time = longest component + 0.5 × each further component (assumption, documented). Reliability counts failure stops and failed components separately, so downtime is never counted twice.

## 15. Product-to-plant validation

`product_operation` (17 rows) with trigger `trg_product_operation_plant`: series sub-assembly, final assembly and end-of-line tests only at `product_series.assembly_plant_id`; gearbox machining and tests (parts) at Gütersloh; Frankfurt fit-out only with a `plant_supply` link from the assembly plant. Validation `product_not_allowed_at_plant = 0` in all scenarios; an illegal insert is rejected (test). The specific station operation codes are simulation fixtures; only the placement rule comes from the case brief.

## 16. OEE mathematical verification

* Unit fixture from the brief (480/30/25/45 min, 342 parts, 9 rejects, 60 s): A 84.4444 %, P 90.0000 %, Q 97.3684 %, OEE 74.0000 % (`test_oee_math.py`, 30 tests).
* Independent recomputation from raw `state_interval` and `production_count` rows, scenario 1, 24–31 Mar 2015, whole fleet: scheduled 30,600,000 s, planned 28,692,000 s, run 26,474,928 s, total 93,647, rejects 1,324 → A 0.922729, P 0.924202, Q 0.985862, **OEE 0.840731**; the API returns exactly the same values.

## 17. Original predictive maintenance regression results

`predictive.py` is Rayan's, unchanged. The window-function drift reproduces `predictive.detect` exactly on 21 mornings (`test_devdb`); the README example holds: maintenance for machines 17, 33, 39, 51, 93 on 31 Mar 2015, machine 17 band high with rotate and vibration breaches; 6 maintenance + 8 inspection tasks.

## 18. Original SQL query verification

All ten named queries in the approved `queries.sql` run against v5 with bound parameters (`as_of='2015-03-31 06:00:00'`, `plant='Gütersloh'`, `machine_id=17`). Q1 returns machine 17 first (Machining Centre 3, Gütersloh, 3 errors, vibration +31.9 %), only Gütersloh rows; fleet-wide the top five are 17, 51, 93, 39, 33. Q8 for Gütersloh returns Düsseldorf, Bielefeld, Cologne. Q5 and Q10 return 0 rows because `work_order` and `quarantine` are empty by design. Others return rows.

## 19. 3D factory testing

* Playwright `test_10`: real WebGL canvas (not the 2D fallback) in plants 2, 5 and 1; the machine's projected screen position is computed by the scene, the **mouse clicks the canvas**, and the raycast selection must set the context machine and the selection panel to the right machine.
* Owner's Chrome: top view of Gütersloh, a real mouse click on the second CNC bay selected **Machining Centre 2 #16** (context bar, panel, highlight and toast updated).
* Colour modes: rule status (default, green/yellow/red), risk band (proposed), type, simulated state, each with its own legend.

## 20. All module testing

Owner's Chrome, port 8002, Historical mode, 31 Mar 2015: overview, reports, factory map and check-in, site 2, site 5, classic list, explorer, machine page (detail, sensors, lifecycle, risk), 3D, network, sensors, predictive, lifecycle, risk, planning, OEE, scenarios, database: 21 routes, each rendered, 0 error panels, 0 obsolete names, 0 console errors, 33 API requests all GET 200. Simulation mode (scenario 1): OEE, risk, 3D, overview, machine, scenarios rendered without error panels. Every route is also rendered in both modes by Playwright `test_01`.

## 21. Automated test results

| Suite | Result |
|---|---|
| `python -m unittest discover -s UI/backend/tests` | **97 tests OK, 0 skipped** (oee_math 30, industrial 24, alignment 25, devdb 12, predictive 6) |
| `MachineX-schema` team tests (approved version) | **90 OK** |
| `tools/e2e/test_e2e.py` | **12 OK** |

## 22. Browser test results

Playwright (system Chrome, headless, temporary DB copy, every non-127.0.0.1 request aborted and counted as a failure): routes × 2 modes clean and offline; viewing never posts; shared selection; Simulation mode; 2D plan; 3D canvas; plan + conflict; dark theme; explicit Record-tasks; **real WebGL click**; approved names on every main page; browsing + reload leaves the database file hash unchanged. All 12 pass.

## 23. Database integrity results

v5: `PRAGMA integrity_check` = ok; `foreign_key_check` = 0 rows; all three scenarios `ok=True` with every blocking check 0; state overlaps 0; production outside RUN 0; activities outside episode 0.

## 24. Performance results

Extended-application benchmarks, v5, server 127.0.0.1:8002, median of 5 after warm-up (full table in `performance.md` §0): machine detail 28 ms, daily report 14 ms, overview 7 d 75 ms, fleet risk 82 ms, telemetry daily buckets full history 85 ms, OEE fleet 7 d 529 ms, OEE fleet 30 d 1.26 s, OEE by machine 30 d 1.29 s, retrospective evaluation 827 ms. Page render times and 3D FPS were **not** re-measured on v5; the earlier v4 values remain in `performance.md` §2–3, labelled as such. These are not the team's T-12/T-16/T-19 measurements.

## 25. Remaining problems

| # | Item | State |
|---|---|---|
| N-1 | Found during the walkthrough: with the approved cities, the geographic network drew Gütersloh under Bielefeld (18 km apart) | Fixed: to-scale projection, overlapping nodes nudged apart along their true bearing; note says so; verified in the browser |
| N-2 | Found: plant 2, 7 d showed 1 recorded failure (historical) and 0 failure stops (simulated). Failure 398 is at exactly the as_of reading | Both conventions kept (historical `ts ≤ as_of`; simulated stop counted when it starts before as_of, else its duration would be future data); API `failures_at_as_of_boundary` + page note; regression test |
| N-3 | Found: empty waiting means displayed "0 min" | Fixed: shown as "—" |
| N-4 | The earlier alternative implementation's worktree `C:\Users\HP\Documents\GitHub\MachineX-industrial-intelligence-local` and branch `feature/industrial-intelligence-local` no longer exist; its `.git/worktrees` metadata was removed at about 20:21 local (19:21 UTC). This session ran no command between 19:18 and 19:57 UTC. Commit `b4c3132` is still in the object store but no ref points to it, so a future `git gc` could eventually delete it | Not touched (outside authorized scope). The owner can preserve it with `git branch feature/industrial-intelligence-local b4c3132` in Rayan's checkout if that was not intentional |
| N-5 | Port 8001 (earlier alternative implementation) is not running | Not started (out of scope) |
| — | Alert 8 in `machinex-dev.db` (and copied into v5): auto-closed as fixed on 1 Apr, reopened by two clicks at 19:10:55/57 on 8002 (D-09 mechanism, before the guard). The intended state cannot be established | Left as is for review; the guard now prevents a repeat |
| — | Alerts 31–34 in Rayan's runtime DB (written by port 8000 at 19:32) | Not deleted (prohibited); owner's decision |
| — | `machinex-dev.db` (v4) still carries old names | Kept deliberately as a preserved artefact; not used by any running server |

## 26. Pending group approvals

None of the following has been approved; each is labelled in the app as optional or proposed.

| Decision | Owner(s) | Current safe state |
|---|---|---|
| Keep the planning layer, and link it to work orders (integration-notes §1a) | Persons 5, 7 + group | separate table, "not a work order" |
| Four-band risk score as a second ranking next to Q1 | Persons 4, 5 | labelled heuristic, "not a probability", supplementary |
| 3D floor and colour semantics (story [CHECK with Person 7]) | Person 7 | defaults to green/yellow/red rule status |
| Simulation, OEE and reliability module | group | every value badged "Simulated" |
| The four extra indexes in the team schema | Person 4 | only in the extension's migration; v3 baseline kept |
| Reports page vs T-20 | Person 6 | labelled not T-20 |

## 27. Team ownership considerations

No teammate file was edited; `work_order` and `quarantine` are not read or written by the extension's writers. Feature-level overlaps (planning vs T-18, performance vs T-12/T-16/T-19, reports vs T-20, UI vs Person 7, alert writing vs T-13/T-15) are listed in integration-notes §1. The extension does not claim any team task as done.

## 28. Remaining academic requirements

Not delivered by this branch (they belong to teammates): the work-order form and status trigger (T-14/T-18), the alert trigger (T-15), the index proof (T-12/T-16), the injection demo (T-17), Parquet → DuckDB and the monthly report (T-19/T-20). Q4 and Q5 views and the shift-lead persona are not represented in the extension's UI.

## 29. Final consistency scores

My assessment, same method as the audit (start 100, deduct by severity; cap at 40 if a critical contradiction hits a category). Audit value → now.

| Category | Audit | Now | Reason for remaining deduction |
|---|---|---|---|
| Original project story | 60 | 95 | Max Park and Katharina not represented |
| Factory information | 40 | 100 | — |
| Technician identity | 60 | 100 | — |
| User stories | 65 | 75 | Q4/Q5 views and the shift lead still missing |
| Maintenance workflows / planning | 55 | 65 | Work orders unbuilt (teammates); approval pending |
| Machine-state simulation | 75 | 90 | assumptions only; fallback share structural |
| Supply relationships | 85 | 100 | — |
| Team contribution boundaries | 55 | 75 | overlaps disclosed, approvals pending |
| Data preservation | 95 | 95 | Rayan's runtime DB changed by his server (not by this branch) |
| **Original requirements compliance** | 65 | **85** | teammates' must-haves outside this branch |
| **Story consistency** | 45 | **95** | personas |
| **Readiness to present to the group** | 35 | **80** | approvals pending; N-4 to clarify |

These are judgements, not measurements.

## 30. Presentation readiness

* App running at http://127.0.0.1:8002/ on the corrected v5 copy; the demo moment works end to end: check-in 31 Mar 2015, Gütersloh, Machining Centre 3 (#17) first with +31.9 % vibration, 3 errors, comp4 predicted, Petra Lange assigned; the next morning both predicted components fail (README example).
* Suggested order: approved story → Q1 in the check-in → machine 17 page → network (Gütersloh feeds three plants) → 3D (rule colours, click a machine) → Simulation mode as an optional extension (OEE, states, reliability with definitions).
* Say explicitly: simulated values are assumptions, the risk score is not a probability, planning entries are not work orders, the 3D floor is schematic, and all of it awaits group approval.

## 31. Local Git and database preservation verification

| Check | Result |
|---|---|
| Pushes | none; the branch has no upstream; `origin/feature/industrial-intelligence-aligned` does not exist |
| Pull requests, issues, settings | none created or changed |
| `main` | `c2a94c5` (unchanged) |
| Rayan's checkout | `d3adbe3`, working tree clean (unchanged) |
| Old extension branch | `feature/industrial-intelligence` = `b8ce942` = tag `checkpoint/pre-alignment-b8ce942` (unchanged) |
| Earlier alternative implementation | not modified by this session; see N-4 (removed by an external action during an idle period) |
| Reference folder | not written (equal to `c2a94c5` ignoring line endings) |
| Original runtime DB | `4a703a2c…` (unchanged since Rayan's server wrote at 19:32; never written by this branch) |
| `machinex-baseline.db` (v3) | `6a3f1fa1…` unchanged |
| `machinex-dev.db` (v4) | `302a11af…` unchanged |
| `machinex-dev-pre-alignment.db` | `e8bfd7c2…` (backup, not overwritten) |
| `machinex-dev-v5.db` (current) | `e6b63e08…`, unchanged by the whole browser walkthrough |
| Branch and commits | `feature/industrial-intelligence-aligned`: `8d9084b` (sync approved files), `ae72754` (corrections), final commit of this pass |
| Database path | `C:\Users\HP\AppData\Local\MachineX\machinex-dev-v5.db` |

## 32. Running application URL

**http://127.0.0.1:8002/** (bound to 127.0.0.1 only; `python UI/backend/app.py --port 8002 --db %LOCALAPPDATA%\MachineX\machinex-dev-v5.db`). Rayan's original server is still on 127.0.0.1:8000 and was not touched.
