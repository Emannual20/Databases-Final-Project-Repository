# MachineX: sensor operating ranges and anomaly thresholds — final report

_4 December 2026. The initial audit, written before any change, is in [THRESHOLD-AUDIT.md](THRESHOLD-AUDIT.md) (commit `75f0e4a`). Every number below was computed or tested, not estimated._

## 1. The concern

> "We need to determine the ranges which the machine values when exceeded, mean there is a problem."

## 2. Initial audit findings

MachineX already detected abnormal sensor values. The four rules live in `alert_rule` in the database and are applied to each machine's own baseline. But the **numerical** limits were visible only on the Sensor analytics page; everywhere else showed only percentages. Two small consistency defects were also found (F2, F3 below). Full table: THRESHOLD-AUDIT.md.

## 3. Did the problem exist?

**Partly.** The detection existed and was correct. The ranges were not shown where a technician decides, and two modules disagreed with the task logic in rare cases. Classification **B** (exists, insufficiently communicated) with two **C** defects (logic).

## 4. Existing functionality (kept)

* Four active `baseline_deviation` rules in `alert_rule` (seeded by Rayan's `predictive.py`, because backlog T-13 is still open).
* Per machine, per sensor; relative to the machine's own last 7 days; recomputed every morning at 06:00.
* A breach becomes an **inspection**; a breach plus the matching error code in the last 24 h becomes **maintenance**; machines maintained in the last 7 days are skipped.
* Rayan's `predictive.py` is **unchanged** (byte-identical to `d3adbe3`).

## 5. Missing or defective (corrected)

| # | Problem | Correction |
|---|---|---|
| F1 | Numerical boundaries only on one page | New section "Sensor Operating Ranges & Anomaly Thresholds" on the machine page and the sensor page; numbers on every check-in task; formula column on the rules table; links from the risk view |
| F2 | Sensor page said **BREACHED** for machines 54, 80, 85 and 87 on 31 Mar, which correctly get no task (maintained within 7 days) | Shows the status plus "no task: maintained in the last 7 days", with the replacement named |
| F3 | Formula implemented three times; at an exact tie the percentage test missed the inclusive `≥`/`≤` (11/27 test cases) | One module `industrial/thresholds.py`, tie-robust comparison; proven identical to `predictive.detect` on all real data |
| F4 | One boundary (the as_of value) drawn across the whole chart, unlabelled | Per-morning baseline and threshold lines, each computed only from data known that morning; breach markers and shading; explanatory tooltip |
| F5 | Zero / negative / missing baselines handled silently | Explicit statuses: insufficient historical data, invalid baseline, no active rule |

## 6. Original requirements (reference documents)

| Document | Requirement |
|---|---|
| case-brief.md | Last 24 h vs the 7 days before; "Thresholds for alerts are stored as data in `alert_rule`, not in code" |
| schema.sql / schema.md | `alert_rule.rule_type` = `absolute_threshold` or `baseline_deviation` (percent vs the 7-day baseline); operator `> >= < <=` |
| charter.md | An alert opens when a reading breaches an `alert_rule`; at most one active alert per machine and rule |
| story.md | Green / yellow / red per machine; limits stored in the database ([CHECK with Person 7]) |
| queries.sql Q1 | `(recent − base) / base`; machine 17 at +31.9 % on 31 Mar 2015, 06:00 |
| data-contract.md | Units not stated by the source; never invent one |

Not required anywhere: manufacturer, engineering or safety limits. No data for them exists (units unknown, dataset simulated).

## 7. Alert-rule configuration (database, unchanged)

| id | rule_code | sensor | operator | threshold | severity | active |
|---|---|---|---|---|---|---|
| 1 | VOLT_DRIFT | volt | ≥ | +8 % | warning | 1 |
| 2 | ROTATE_DROP | rotate | ≤ | −10 % | warning | 1 |
| 3 | PRESSURE_DRIFT | pressure | ≥ | +15 % | warning | 1 |
| 4 | VIBRATION_DRIFT | vibration | ≥ | +15 % | warning | 1 |

## 8. Formulas

* R = mean of readings in (as_of − 24 h, as_of] (24 readings). B = mean of readings in (as_of − 8 d, as_of − 24 h] (168 readings). The windows are disjoint.
* deviation % = 100 × (R − B) / B
* **boundary = B × (1 + t/100)**, with t the signed percentage from `alert_rule`.
* Upper rule (`≥`): breach when R ≥ boundary. Lower rule (`≤`): breach when R ≤ boundary.
* Equivalence: for B > 0, R ≥ B(1 + t/100) ⇔ 100(R − B)/B ≥ t (multiply by B/100 and add B; the direction is kept because B > 0).
* No lower boundary for an upper rule, and vice versa. The direction comes from the operator.
* Ties: |deviation − t| ≤ 1e-9 percentage points counts as equal (floating-point rounding). Across all 143,200 real evaluations (100 machines × 358 mornings × 4 sensors), none lies within 1e-6 pp of a threshold.

## 9. Examples (test fixtures, not production values)

| Sensor | Baseline | Rule | Boundary | Test |
|---|---|---|---|---|
| Voltage | 170 | +8 % | 183.6 | pass |
| Rotation | 450 | −10 % | 405 | pass |
| Pressure | 100 | +15 % | 115 | pass |
| Vibration | 40 | +15 % | 46 | pass |

**Machine 17 (Machining Centre 3, Gütersloh), 31 Mar 2015, 06:00:** independently reproduced from the database and identical locally and on Azure.

| Sensor | Baseline (168) | 24 h avg (24) | Deviation | Boundary | Result |
|---|---|---|---|---|---|
| Rotation | 453.893047 | 366.594186 | −19.23 % | lower 408.503742 | breach by 41.91 → maintenance (error2, error3 → comp2) |
| Vibration | 39.313787 | 51.859121 | +31.91 % | upper 45.210855 | breach by 6.65 → maintenance (error5 → comp4) |
| Voltage | 175.965496 | 168.358622 | −4.32 % | upper 190.042735 | no breach |
| Pressure | 100.791982 | 101.293815 | +0.50 % | upper 115.910780 | no breach |

## 10. Machine-specific behaviour

Each machine's boundary is its own: e.g. on the demo morning the vibration boundary is 45.21 for machine 17 but different for every other machine. It changes daily as the 7-day window moves. Representative checks:

| Plant | Breach example | Clear example |
|---|---|---|
| Düsseldorf | #11 Test Bench 1: voltage → inspection | #1 |
| Gütersloh | #17 Machining Centre 3: rotation + vibration → maintenance ×2 | #13 |
| Bielefeld | #33 Hydraulic Fixture 6: vibration → maintenance | #3 |
| Cologne | #40 Test Bench 1: rotation → inspection; #80: rotation, no task (maintained) | #4 |
| Frankfurt | #51 Line Station 4: rotation → maintenance | #28 |

## 11. Database changes

**None.** No new table, no migration, no row changed. `alert_rule` remains the only threshold configuration.

## 12. Backend changes

* New `UI/backend/industrial/thresholds.py`: rules, evaluation, windows, per-machine payload, per-morning history, task evidence, explanations.
* New `GET /api/machines/{id}/thresholds?as_of=` (read-only; 404 for an unknown machine, 400 for a bad as_of).
* `analytics.api_telemetry`: uses the module and adds status, `task_raised`, `suppressed_by_maintenance` and `threshold_history`.
* `risk.drift_frame`: uses the module.
* `app.py`: `annotate_evidence` adds the numbers to check-in tasks. The tasks themselves still come from Rayan's `daily_report`.

## 13. Frontend changes

* New `js/thresholds.js` (the section), shown on `#/machine/<id>` (also `#/machine/<id>/ranges`) and Sensor analytics.
* Sensor charts: per-morning baseline and threshold step lines, breach diamonds with the 24 h window shaded, hollow diamonds for "breach, no task", a toggleable failures/maintenance layer, a wrapping legend with hover help, and a tooltip with the morning's evaluation. Zoom, filters and dates are unchanged.
* Task cards: "24 h average X vs upper/lower threshold Y (baseline Z, rule …)" plus a link.
* Rules table: numerical-threshold column. Risk view: link to the thresholds.
* The browser computes no decision; every number comes from the API.

## 14. Statistical assumptions

* Reference range = 5th–95th percentile of the same 168 baseline readings (linear interpolation). It is **information only**: it raises nothing and does not change the group's alert logic.
* The latest single reading is shown separately from the 24 h average, and marked within / above / below the typical range.
* Not shown as safety or manufacturer limits; no units.

## 15. Historical consistency

Tests confirm the following:
* the recent window is (as_of − 24 h, as_of] and the baseline window is (as_of − 8 d, as_of − 24 h], disjoint;
* readings after as_of (set to 999 in the synthetic DB) are never used;
* each morning's chart boundary uses only that morning's data (the spike is not known the morning before);
* retrospective data appears only when explicitly switched on;
* an empty window is reported, not evaluated.

## 16. Automated tests

| Suite | Local | Azure VM (release 9344f34, copy of the deployed DB) |
|---|---|---|
| Backend (`UI/backend/tests`) | **123 OK** (100 existing + 23 new) | 123 run: 122 OK, 1 skipped (pre-alignment DB not deployed) |
| Team schema tests | **90 OK** | **90 OK** |
| Browser e2e (`tools/e2e`) | **12 OK** (OEE, 3D WebGL click, simulation, planning, dark theme, no DB writes) | — |
| Smoke | — | **27/27** on the VM and over the internet |
| Remote real browser (`tools/deploy/browser_remote.py … direct`) | — | **6/6** over the public internet, incl. new test_6 |

New tests (`test_thresholds.py`) cover:
* fixtures;
* below / equal / above for upper rules and above / equal / below for lower rules, inclusive and exclusive;
* exact ties on awkward floats;
* 20,000 random cases equal to the percentage detector;
* missing, zero, negative, NaN and ∞ baselines;
* invalid operators, an invalid machine (404) and SQL-injection-like as_of values (400);
* simultaneous breaches, maintenance suppression, matching-error window edges and no future leakage;
* configuration changes (threshold 15 → 25 %, rule deactivated);
* task evidence and HTTP read-only access;
* all 400 machine-sensor evaluations on the demo morning;
* **identical tasks to `predictive.detect` for all 100 machines on all 358 mornings of 2015**.

## 17. Browser tests (real Chrome)

* **Locally** (on a scratch copy of the dev DB): technician pass over 11 machines in all five plants. 0 mismatches between the API and the screen, 0 console errors, all requests GET 200.
* Tooltip, legend and the check-in link were checked visually, in light and dark theme. Polishing fixes applied: legend overflow, clipped tooltip, duplicate tooltip line, error markers showing a plotting height.
* **Remotely**: the public URL in your Chrome, plus test_6 in headless Chrome over the internet.

## 18. Original dataset preservation

* Local dev DB `machinex-dev-v5.db` SHA-256 `e6b63e08…`, unchanged.
* Azure DB `b8c9117f…`, unchanged before, during and after deployment and remote testing.
* No source record was modified to produce a test result: all write tests use temporary databases.

## 19. Regression results

All existing suites pass. OEE, 3D, simulation, planning, alert lifecycle, public-mode guards and the task kinds (inspection / maintenance) are unchanged. The tasks raised each morning are identical to before (§16).

## 20. Azure deployment

Updated with the existing architecture: same VM, same nginx and HTTPS, public link-only access (unchanged), backend on 127.0.0.1:8010 only, no new Azure resources. Only `machinex` was restarted; BuddyBikes still answers 200.

## 21. Remote URL

https://buddybikes-hsbi.swedencentral.cloudapp.azure.com/machinex/ (for example `#/machine/17/ranges`)

## 22. Local project folder

`<local project folder>`, branch `feature/industrial-intelligence-aligned`

## 23. Latest local commit

`9344f34` (feature) + this report (docs only). Run `git log -1` for the exact head.

## 24. Remote deployed version

`/opt/machinex/current → /opt/machinex/releases/9344f34`

## 25. Backup and rollback

* **Local:** tag `checkpoint/pre-thresholds-313123a`; Git history.
* **Azure:** DB backups `machinex-20261203T234928Z.db.gz` (before any change) and `machinex-20261204T000654Z.db.gz` (taken by the release script) in `/var/lib/machinex/backups/`. Source archive `/var/lib/machinex/release-313123a-20261203T234937Z.tgz`. The old release directory `/opt/machinex/releases/313123a` is kept.
* **Rollback:** `sudo ln -sfn /opt/machinex/releases/313123a /opt/machinex/current && sudo systemctl restart machinex` (no DB change needed: the feature wrote nothing).

## 26. Remaining limitations

* Thresholds are relative anomaly limits. No absolute, manufacturer or safety limits exist for this simulated dataset with unstated units (category F for those), and none were invented.
* Thresholds can be changed in `alert_rule`, but there is no editing screen; adding one to the public no-login site would let anyone change them.
* Rayan's `predictive.detect` still uses the raw percentage test. At an exact floating-point tie it could miss a breach that the new module reports. This never occurs in the 2015 data (tested).
* The 3D view and the map colour machines by risk band and task, not by individual threshold. They link to the machine page, where the thresholds are shown.

## 27. Pending group decisions

1. **T-13 (Person 5):** confirm or replace the four seeded rules (8 / −10 / 15 / 15 %). The UI follows `alert_rule` automatically.
2. Whether `predictive.detect` should adopt the same tie tolerance (a one-line change in Rayan's file; not made without his agreement).
3. Whether the P5–P95 reference range should stay as information, or be dropped. It is deliberately not an alert rule.
4. **Story [CHECK with Person 7]:** green/yellow/red limits "stored in the database". The colours currently come from the risk bands in `analysis_setting`, not from `alert_rule`.

---

### Message for the group member

> MachineX already decides when a sensor value is abnormal, and the limits are in the database (`alert_rule`), not in the code. Each machine is compared with **its own** recent behaviour: every morning at 06:00 we take the average of its last 24 hourly readings and compare it with its average over the 7 days before. The rule gives the allowed change, and that becomes a concrete number for that machine: voltage above baseline × 1.08, rotation below baseline × 0.90, pressure above baseline × 1.15, vibration above baseline × 1.15. Example: Machining Centre 3 in Gütersloh on 31 March 2015 had a vibration baseline of 39.31, so its limit was 45.21; its 24-hour average was 51.86, over the limit. Together with error5 in the last 24 hours, that makes a maintenance task (comp4). A breach without a matching error makes an inspection, and a machine repaired in the last 7 days gets no task, because the repair resets its normal. These are anomaly limits relative to each machine, not manufacturer or safety limits (the dataset gives no units). Every machine page now shows a section "Sensor Operating Ranges & Anomaly Thresholds" with the baseline, the limit, the 24-hour average and the reason for every sensor, and the charts draw the limit for each day. If the group wants different percentages, change the four rows in `alert_rule` (backlog T-13) and the app follows.
