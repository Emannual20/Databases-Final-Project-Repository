# Sensor thresholds: initial audit (before any change)

_4 Dec 2026. Read-only audit of local `313123a` (= deployed release `/opt/machinex/releases/313123a`, DB SHA-256 `b8c9117f…` on the VM, local v5 DB `e6b63e08…`)._

Concern raised in the group: "We need to determine the ranges which the machine values when exceeded, mean there is a problem."

## What the original project requires (documents in the reference folder)

| Source | Requirement (quoted or paraphrased closely) |
|---|---|
| case-brief.md "Detect" | each machine compared with its own recent past, last 24 h vs the 7 days before; "Thresholds for alerts are stored as data in `alert_rule`, not in code" |
| schema.sql / schema.md `alert_rule` | `rule_type` `absolute_threshold` or `baseline_deviation` (threshold = **percent** vs the 7-day baseline); metric, operator `> >= < <=`, severity, `is_active` |
| charter.md | an alert opens "when a reading breaches an `alert_rule`"; at most one active alert per machine and rule |
| story.md | green / yellow / red per machine; "the limits for each colour are stored in the database, not in the code" (marked [CHECK with Person 7]) |
| queries.sql Q1 | vibration 24 h average vs 7 days before, `(recent - base) / base`; demo: machine 17 +31.9 % on 2015-03-31 06:00 |
| backlog T-13 | `alert_rule` seed rows: **todo** (Person 5). `seed.sql` contains no `alert_rule` rows |
| data-contract.md | the units of the four channels are **not stated** by the source; never invent one |

Not required anywhere: absolute engineering limits, manufacturer limits, safety limits (and no data for them exists: units are unknown, data is simulated).

## What exists in the implementation

* `alert_rule` holds four active `baseline_deviation` rules (seeded by Rayan's `predictive.py` because T-13 is open): VOLT_DRIFT `>= +8`, ROTATE_DROP `<= -10`, PRESSURE_DRIFT `>= +15`, VIBRATION_DRIFT `>= +15` (percent), severity warning.
* Applied per machine (each machine's own baseline) and per sensor; relative, not absolute; computed dynamically from `telemetry`: recent = readings in (as_of − 24 h, as_of], baseline = (as_of − 8 d, as_of − 24 h]: disjoint windows, nothing after as_of. Verified: 24 and 168 readings on every one of the 358 mornings.
* Configurable as data (`threshold`, `is_active`); there is no editing screen (the public deployment has no login, so none should be added).
* Numerical boundary exists **once**: `api_telemetry` computes `threshold_value = B × (1 + t/100)`, which is shown on the Sensor analytics page as a dashed line and a "Threshold value" table row.
* Breach → task: inspection; breach + matching error in 24 h → maintenance; machines maintained in the last 7 days are skipped (Rayan's `predictive.detect`).
* Machine 17, 2015-03-31 06:00 (reproduced): rotation 453.893047 → 366.594186 (−19.23 %), boundary 408.503742; vibration 39.313787 → 51.859121 (+31.91 %), boundary 45.210855. Both breach.

## Findings

| # | Finding | Kind |
|---|---|---|
| F1 | The numerical lower/upper boundary is visible only on the Sensor analytics page. Machine overview, daily check-in, risk view and 3D/map show only a percentage ("Vibration +31.9 % against its 7-day normal"), never baseline, recent average or boundary | B (communication) |
| F2 | The sensor page says **BREACHED** without applying the 7-day-maintenance rule: on 2015-03-31, machines 54 (pressure), 80, 85, 87 (rotation) show BREACHED but correctly get no task, with no explanation | C (inconsistency) |
| F3 | The same formula is implemented three times (`predictive.detect`, `risk.drift_frame`, `analytics.api_telemetry`), and the boundary is computed separately from the comparison. At an exact tie the percent test misses the inclusive `>=` / `<=` (e.g. 170 × 1.15 → 14.999999999999984 %): 11 of 27 test cases. Never occurs in the 2015 data (0 of 143,200 evaluations within 1e-6 pp) | C (logic, latent) |
| F4 | The chart's threshold line is the as_of value drawn across the whole window, so today's boundary is applied retroactively, unlabelled; no per-morning boundary, no breach markers, no explanatory tooltip | B/D |
| F5 | Zero / negative / missing baselines: zero and missing are skipped silently, a negative baseline would invert the sign; no explicit status is reported | D (minor; telemetry is ≥ 0 by contract) |
| F6 | No two-sided reference range; window min/avg/max/median/std exist but are not tied to the baseline window | optional |

## Classification

**B, with two small defects of type C (F2, F3).** The detection required by the project exists and is correct, but the numerical ranges are not communicated where a technician decides, and two modules disagree with the task logic in rare cases. Not E (nothing required is missing) and not F for the required relative thresholds. Absolute or manufacturer limits are F (no data, units unknown) and will not be invented.

## Planned correction (minimal, no change to the approved alert logic)

1. One authoritative backend module (`industrial/thresholds.py`) that reads `alert_rule`, computes boundaries `B × (1 + t/100)` with explicit statuses, and is used by the sensor API, the risk frame and a new read-only endpoint. Rayan's `predictive.py` stays unchanged; a test proves identical decisions for every machine and morning of 2015.
2. Machine page and sensor page section "Sensor Operating Ranges & Anomaly Thresholds"; numbers on the check-in tasks; per-morning boundary lines and breach markers on the charts.
3. Optional, informational only: a 5th–95th-percentile reference range of the same 7-day baseline window; no new alert rule.
