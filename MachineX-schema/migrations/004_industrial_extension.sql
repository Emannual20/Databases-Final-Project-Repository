-- =====================================================================
-- MachineX | migrations/004_industrial_extension.sql | schema version 4
-- Local development extension (branch feature/industrial-intelligence)
--
-- NON-DESTRUCTIVE: only CREATE TABLE / INDEX / TRIGGER and INSERT into the
-- new lookup tables. No existing table, row or constraint is changed, so
-- every original source record (telemetry, error_event, failure_event,
-- maintenance_event) and the team's 17 tables stay exactly as they were.
--
-- Applied by UI/backend/industrial/migrate.py, which takes an online SQLite
-- backup first, runs this file in ONE transaction, records it in
-- schema_migration and then fills the derived/configured tables.
--
-- Data provenance (lookup data_provenance) is a first-class column on every
-- new fact table, so the interface can always say where a number came from.
--
-- New tables (16):
--   Provenance & config  data_provenance, analysis_setting, schema_migration
--   Derived              sensor_day
--   Operational model    machine_state, activity_type, product,
--                        operational_scenario, shift_pattern, shift_break,
--                        cycle_time_spec, stop_episode, state_interval,
--                        activity_interval, production_count
--   Planning & layout    maintenance_plan, plant_layout, machine_layout
-- =====================================================================

CREATE TABLE IF NOT EXISTS schema_migration (
    version     INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL,
    checksum    TEXT    NOT NULL,          -- SHA-256 of the migration file
    applied_at  TEXT    NOT NULL           -- wall-clock time (metadata, not data time)
);

-- ---------------------------------------------------------------------
-- Provenance: every new fact row names one of these.
-- ---------------------------------------------------------------------
CREATE TABLE data_provenance (
    code        TEXT PRIMARY KEY
                CHECK (code IN ('historical_source', 'derived', 'simulated',
                                'user_entered', 'configured', 'unknown')),
    label       TEXT NOT NULL,
    description TEXT NOT NULL
);
INSERT INTO data_provenance (code, label, description) VALUES
 ('historical_source', 'Historical source dataset',
  'Imported unchanged from the Microsoft Azure predictive-maintenance CSV files. The source itself is simulated industrial data, not verified factory measurements.'),
 ('derived', 'Derived from historical dataset',
  'Calculated by MachineX from the historical source with a documented query (aggregates, drifts, risk factors).'),
 ('simulated', 'Simulated operational scenario',
  'Produced by the seeded scenario generator. Durations, shifts, counts and repairs are assumptions, never measurements.'),
 ('user_entered', 'User-entered',
  'Entered by a user of this local development copy (for example a maintenance plan).'),
 ('configured', 'Configured assumption',
  'A documented, editable parameter (risk weights, schematic layout, cycle times).'),
 ('unknown', 'Unknown', 'Origin not established.');

-- analysis_setting: tunable assumptions stored as data, not code.
CREATE TABLE analysis_setting (
    setting_key TEXT PRIMARY KEY CHECK (length(trim(setting_key)) > 0),
    value       REAL NOT NULL CHECK (typeof(value) IN ('real', 'integer')),
    unit        TEXT,
    description TEXT NOT NULL,
    provenance  TEXT NOT NULL DEFAULT 'configured'
                REFERENCES data_provenance (code) CHECK (provenance = 'configured')
);
INSERT INTO analysis_setting (setting_key, value, unit, description) VALUES
 ('risk.w.drift',        30, 'weight', 'Largest adverse sensor drift relative to its alert_rule threshold'),
 ('risk.w.anomalies',    15, 'weight', 'Number of sensors currently breaching their rule (of 4)'),
 ('risk.w.errors',       20, 'weight', 'Error events in the last 24 h (matching-component errors count double)'),
 ('risk.w.failures',     10, 'weight', 'Recorded failures in the 90 days before as_of'),
 ('risk.w.maintenance',  10, 'weight', 'Days since the last recorded maintenance (saturates at risk.maint_days_cap)'),
 ('risk.w.alert_age',    15, 'weight', 'Age of the oldest active alert (saturates at risk.alert_days_cap)'),
 ('risk.drift_cap',       2, 'x threshold', 'Drift factor saturates at this multiple of the rule threshold'),
 ('risk.errors_cap',      6, 'events', 'Error factor saturates at this weighted count'),
 ('risk.failures_cap',    4, 'failures', 'Failure-history factor saturates at this count'),
 ('risk.maint_days_cap', 120, 'days', 'Maintenance-age factor saturates at this many days'),
 ('risk.alert_days_cap',   7, 'days', 'Alert-age factor saturates at this many days'),
 ('risk.band.moderate',   20, 'score', 'Score at or above which a machine is Moderate'),
 ('risk.band.elevated',   40, 'score', 'Score at or above which a machine is Elevated'),
 ('risk.band.high',       60, 'score', 'Score at or above which a machine is High');

-- ---------------------------------------------------------------------
-- Derived: per machine and per REPORT DAY sums of the hourly telemetry.
-- A report day D covers the readings in (D-1 06:00, D 06:00], exactly the
-- 24 h window predictive.py uses on morning D. Storing sums and sums of
-- squares (not averages) lets any multi-day window be recombined exactly:
-- the 7-day baseline of morning D = SUM(sum)/SUM(n) over days D-7 .. D-1.
-- ---------------------------------------------------------------------
CREATE TABLE sensor_day (
    machine_id    INTEGER NOT NULL REFERENCES machine (machine_id) ON DELETE RESTRICT,
    report_day    TEXT    NOT NULL CHECK (date(report_day) = report_day),
    readings      INTEGER NOT NULL CHECK (readings > 0),
    volt_sum      REAL NOT NULL, volt_sq      REAL NOT NULL, volt_min      REAL NOT NULL, volt_max      REAL NOT NULL,
    rotate_sum    REAL NOT NULL, rotate_sq    REAL NOT NULL, rotate_min    REAL NOT NULL, rotate_max    REAL NOT NULL,
    pressure_sum  REAL NOT NULL, pressure_sq  REAL NOT NULL, pressure_min  REAL NOT NULL, pressure_max  REAL NOT NULL,
    vibration_sum REAL NOT NULL, vibration_sq REAL NOT NULL, vibration_min REAL NOT NULL, vibration_max REAL NOT NULL,
    PRIMARY KEY (machine_id, report_day)
) WITHOUT ROWID;
CREATE INDEX ix_sensor_day_day ON sensor_day (report_day);

-- Supporting indexes for time-range queries on the source history.
-- (telemetry already has UNIQUE (machine_id, ts); these cover the event tables
--  when filtered by time across the whole fleet.)
CREATE INDEX IF NOT EXISTS ix_failure_event_ts     ON failure_event (ts);
CREATE INDEX IF NOT EXISTS ix_maintenance_event_ts ON maintenance_event (ts);
CREATE INDEX IF NOT EXISTS ix_error_event_ts       ON error_event (ts);
CREATE INDEX IF NOT EXISTS ix_alert_machine_ts     ON alert (machine_id, triggered_ts);

-- ---------------------------------------------------------------------
-- Operational model: lookups
-- ---------------------------------------------------------------------
-- machine_state: the PRIMARY operational state. Exactly one at any moment
-- per machine and scenario (enforced by trg_state_interval_no_overlap).
--   category          productive | availability_loss | excluded | unknown
--   in_planned_time   1 = counts in Planned Production Time when it lies
--                     inside a scheduled shift; 0 = excluded (breaks,
--                     planned stops, not scheduled)
CREATE TABLE machine_state (
    state_code      TEXT PRIMARY KEY
                    CHECK (state_code = upper(state_code) AND length(trim(state_code)) > 0),
    label           TEXT    NOT NULL,
    category        TEXT    NOT NULL
                    CHECK (category IN ('productive', 'availability_loss', 'excluded', 'unknown')),
    in_planned_time INTEGER NOT NULL CHECK (in_planned_time IN (0, 1)),
    produces        INTEGER NOT NULL DEFAULT 0 CHECK (produces IN (0, 1)),
    generated       INTEGER NOT NULL DEFAULT 1 CHECK (generated IN (0, 1)),  -- 0 = reserved extension
    color           TEXT    NOT NULL CHECK (color GLOB '#[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]'),
    sort_order      INTEGER NOT NULL,
    meaning         TEXT    NOT NULL CHECK (length(trim(meaning)) > 0),
    CHECK (produces = 0 OR category = 'productive')
);
INSERT INTO machine_state (state_code, label, category, in_planned_time, produces, generated, color, sort_order, meaning) VALUES
 ('RUN',        'Run',         'productive',        1, 1, 1, '#0aac23', 1,  'Machine is producing parts. The only state that adds to Run Time and to the part counters.'),
 ('SETUP',      'Setup',       'availability_loss', 1, 0, 1, '#f2a600', 2,  'Preparing the machine at shift start (tooling, warm-up, first-part check). Availability loss.'),
 ('CHANGEOVER', 'Changeover',  'availability_loss', 1, 0, 1, '#f47230', 3,  'Switching from one product to another during a shift. Availability loss.'),
 ('FAULT',      'Fault',       'availability_loss', 1, 0, 1, '#dc3c3d', 4,  'Unplanned stop caused by a failure, from fault start to recovery. Repair and waiting are secondary activities inside it, never added again.'),
 ('MAINTENANCE','Maintenance', 'availability_loss', 1, 0, 1, '#257de0', 5,  'Machine stopped for maintenance work. Only the part inside a scheduled shift is an availability loss.'),
 ('INSPECTION', 'Inspection',  'availability_loss', 1, 0, 1, '#6a4ce2', 6,  'Machine stopped for an inspection (for example after a predictive alert).'),
 ('IDLE',       'Idle',        'availability_loss', 1, 0, 1, '#9aa5b1', 7,  'Scheduled to run but not producing (no material, no operator, blocked/starved).'),
 ('BREAK',      'Break',       'excluded',          0, 0, 1, '#cfd6de', 8,  'Scheduled break from the shift policy. Excluded from Planned Production Time.'),
 ('OFFLINE',    'Offline',     'excluded',          0, 0, 1, '#4a5563', 9,  'Not scheduled (no shift) or powered down. Excluded from Planned Production Time.'),
 ('UNKNOWN',    'Unknown',     'unknown',           1, 0, 1, '#ee7fac', 10, 'No state information for a scheduled period (data gap). Counted in Planned Production Time but never as Run Time, and reported as a data-quality issue.'),
 ('PLANNED_STOP','Planned stop','excluded',         0, 0, 0, '#b8c2cc', 11, 'Reserved extension: scheduled non-production (meeting, trial) excluded by policy.'),
 ('WAITING_FOR_PARTS','Waiting for parts','availability_loss',1,0,0,'#c0392b',12,'Reserved extension. The generator models parts waiting as a secondary activity inside FAULT instead.'),
 ('WAITING_FOR_TECHNICIAN','Waiting for technician','availability_loss',1,0,0,'#a93226',13,'Reserved extension. The generator models technician waiting as a secondary activity inside FAULT instead.'),
 ('UNPLANNED_STOP','Unplanned stop','availability_loss',1,0,0,'#922b21',14,'Reserved extension for stops without a recorded failure.');

-- activity_type: SECONDARY activities that happen inside a stop episode.
-- They explain a stop; they never add downtime of their own.
CREATE TABLE activity_type (
    activity_code TEXT PRIMARY KEY CHECK (activity_code = upper(activity_code)),
    label         TEXT NOT NULL,
    meaning       TEXT NOT NULL
);
INSERT INTO activity_type (activity_code, label, meaning) VALUES
 ('WAIT_TECHNICIAN', 'Waiting for technician', 'From fault start until a technician starts work.'),
 ('REPAIR_ACTIVE',   'Active repair',          'Hands-on repair or maintenance time (the basis of MTTR).'),
 ('WAIT_PARTS',      'Waiting for spare parts','Repair interrupted because a spare part is not on hand.'),
 ('RESTART_CHECK',   'Restart and check',      'Test run and release after the repair, before production restarts.');

-- product: what a machine produces in the simulation (linked to the case
-- company's product series where it applies).
CREATE TABLE product (
    product_code TEXT PRIMARY KEY CHECK (length(trim(product_code)) > 0),
    name         TEXT NOT NULL,
    series_code  TEXT REFERENCES product_series (series_code) ON DELETE RESTRICT,
    provenance   TEXT NOT NULL DEFAULT 'configured' REFERENCES data_provenance (code)
);
INSERT INTO product (product_code, name, series_code) VALUES
 ('GBX-HOUSING', 'Gearbox housing (machined)',      'PARTS'),
 ('DRV-SHAFT',   'Drivetrain shaft (machined)',     'PARTS'),
 ('TEST-GBX',    'Gearbox function test',           'PARTS'),
 ('TEST-UNIT',   'Machine function test',           NULL),
 ('ASM-PRESS',   'Hydraulic press-fit assembly',    NULL),
 ('ASM-HEADER',  'Header sub-assembly',             'RS-C'),
 ('LINE-RST',    'RS-T transplanter line cycle',    'RS-T'),
 ('LINE-RSD',    'RS-D grain drill line cycle',     'RS-D'),
 ('LINE-RSC',    'RS-C header / RS-H8 line cycle',  'RS-C'),
 ('LINE-FIT',    'Southern fit-out line cycle',     NULL);

-- ---------------------------------------------------------------------
-- Operational scenarios (simulated, reproducible)
-- ---------------------------------------------------------------------
CREATE TABLE operational_scenario (
    scenario_id       INTEGER PRIMARY KEY,
    code              TEXT    NOT NULL UNIQUE
                      CHECK (length(code) BETWEEN 3 AND 60 AND code NOT GLOB '*[^a-z0-9-]*'),
    name              TEXT    NOT NULL CHECK (length(trim(name)) > 0),
    description       TEXT,
    profile           TEXT    NOT NULL,
    seed              INTEGER NOT NULL CHECK (typeof(seed) = 'integer'),
    start_day         TEXT    NOT NULL CHECK (date(start_day) = start_day),
    end_day           TEXT    NOT NULL CHECK (date(end_day) = end_day),
    generator_version TEXT    NOT NULL,
    parameters_json   TEXT    NOT NULL CHECK (json_valid(parameters_json)),
    scope_json        TEXT    NOT NULL CHECK (json_valid(scope_json)),
    status            TEXT    NOT NULL CHECK (status IN ('generating', 'ready', 'failed')),
    provenance        TEXT    NOT NULL DEFAULT 'simulated'
                      REFERENCES data_provenance (code) CHECK (provenance = 'simulated'),
    generated_at      TEXT    NOT NULL,           -- wall clock, metadata only
    generation_ms     INTEGER CHECK (generation_ms IS NULL OR generation_ms >= 0),
    validation_json   TEXT    CHECK (validation_json IS NULL OR json_valid(validation_json)),
    CHECK (end_day >= start_day)
);

-- shift_pattern: the shift policy a scenario was generated with, per plant.
-- start_min = minutes after midnight; a shift may cross midnight
-- (start_min + duration_min > 1440). weekdays = ISO day digits, '12345' = Mon-Fri.
CREATE TABLE shift_pattern (
    scenario_id  INTEGER NOT NULL REFERENCES operational_scenario (scenario_id) ON DELETE CASCADE,
    plant_id     INTEGER NOT NULL REFERENCES plant (plant_id) ON DELETE RESTRICT,
    shift_code   TEXT    NOT NULL CHECK (shift_code IN ('MORNING', 'AFTERNOON', 'NIGHT', 'DAY')),
    name         TEXT    NOT NULL,
    start_min    INTEGER NOT NULL CHECK (start_min BETWEEN 0 AND 1439),
    duration_min INTEGER NOT NULL CHECK (duration_min BETWEEN 1 AND 1440),
    weekdays     TEXT    NOT NULL CHECK (length(weekdays) BETWEEN 1 AND 7 AND weekdays NOT GLOB '*[^1-7]*'),
    provenance   TEXT    NOT NULL DEFAULT 'simulated' REFERENCES data_provenance (code),
    PRIMARY KEY (scenario_id, plant_id, shift_code)
);

CREATE TABLE shift_break (
    scenario_id  INTEGER NOT NULL,
    plant_id     INTEGER NOT NULL,
    shift_code   TEXT    NOT NULL,
    break_no     INTEGER NOT NULL CHECK (break_no >= 1),
    offset_min   INTEGER NOT NULL CHECK (offset_min >= 0),
    duration_min INTEGER NOT NULL CHECK (duration_min > 0),
    PRIMARY KEY (scenario_id, plant_id, shift_code, break_no),
    FOREIGN KEY (scenario_id, plant_id, shift_code)
        REFERENCES shift_pattern (scenario_id, plant_id, shift_code) ON DELETE CASCADE
);
-- A break must lie inside its shift.
CREATE TRIGGER trg_shift_break_inside_shift BEFORE INSERT ON shift_break
WHEN NOT EXISTS (SELECT 1 FROM shift_pattern s
                 WHERE s.scenario_id = NEW.scenario_id AND s.plant_id = NEW.plant_id
                   AND s.shift_code = NEW.shift_code
                   AND NEW.offset_min + NEW.duration_min <= s.duration_min)
BEGIN SELECT RAISE(ABORT, 'shift_break must lie inside its shift'); END;

-- cycle_time_spec: ideal cycle time per machine type and product (assumption).
CREATE TABLE cycle_time_spec (
    scenario_id   INTEGER NOT NULL REFERENCES operational_scenario (scenario_id) ON DELETE CASCADE,
    model         TEXT    NOT NULL REFERENCES machine_type (source_model) ON DELETE RESTRICT,
    product_code  TEXT    NOT NULL REFERENCES product (product_code) ON DELETE RESTRICT,
    ideal_cycle_s REAL    NOT NULL CHECK (typeof(ideal_cycle_s) IN ('real', 'integer') AND ideal_cycle_s > 0),
    provenance    TEXT    NOT NULL DEFAULT 'configured' REFERENCES data_provenance (code),
    PRIMARY KEY (scenario_id, model, product_code)
);

-- stop_episode: ONE fault / maintenance / inspection from its start to the
-- machine's recovery, even when the primary-state rows are split at shift
-- boundaries. A FAULT may be anchored to a recorded failure_event; the
-- duration is still simulated (the source records only a timestamp).
CREATE TABLE stop_episode (
    episode_id           INTEGER PRIMARY KEY,
    scenario_id          INTEGER NOT NULL REFERENCES operational_scenario (scenario_id) ON DELETE CASCADE,
    machine_id           INTEGER NOT NULL REFERENCES machine (machine_id) ON DELETE RESTRICT,
    kind                 TEXT    NOT NULL CHECK (kind IN ('FAULT', 'MAINTENANCE', 'INSPECTION')),
    start_ts             TEXT    NOT NULL CHECK (datetime(start_ts) = start_ts),
    end_ts               TEXT    NOT NULL CHECK (datetime(end_ts) = end_ts),
    planned              INTEGER NOT NULL DEFAULT 0 CHECK (planned IN (0, 1)),
    component_code       TEXT    REFERENCES component (component_code) ON DELETE RESTRICT,
    failure_event_id     INTEGER REFERENCES failure_event (failure_event_id) ON DELETE RESTRICT,
    maintenance_event_id INTEGER REFERENCES maintenance_event (maintenance_event_id) ON DELETE RESTRICT,
    technician_id        INTEGER REFERENCES technician (technician_id) ON DELETE RESTRICT,
    anchor               TEXT    NOT NULL CHECK (anchor IN ('historical_failure', 'historical_maintenance', 'simulated')),
    cause                TEXT    NOT NULL,
    provenance           TEXT    NOT NULL DEFAULT 'simulated' REFERENCES data_provenance (code),
    CHECK (end_ts > start_ts),
    CHECK (kind = 'FAULT' OR failure_event_id IS NULL),
    CHECK (anchor <> 'historical_failure' OR failure_event_id IS NOT NULL),
    CHECK (anchor <> 'historical_maintenance' OR maintenance_event_id IS NOT NULL),
    CHECK (kind <> 'FAULT' OR planned = 0)
);
CREATE INDEX ix_stop_episode_machine ON stop_episode (scenario_id, machine_id, start_ts);
CREATE INDEX ix_stop_episode_failure ON stop_episode (failure_event_id) WHERE failure_event_id IS NOT NULL;

-- state_interval: the primary-state timeline. Rows never overlap for one
-- machine in one scenario, and rows inside a shift never cross its edge
-- (shift_day/shift_code say which shift; NULL = outside the schedule).
CREATE TABLE state_interval (
    interval_id  INTEGER PRIMARY KEY,
    scenario_id  INTEGER NOT NULL REFERENCES operational_scenario (scenario_id) ON DELETE CASCADE,
    machine_id   INTEGER NOT NULL REFERENCES machine (machine_id) ON DELETE RESTRICT,
    state_code   TEXT    NOT NULL REFERENCES machine_state (state_code) ON DELETE RESTRICT,
    start_ts     TEXT    NOT NULL CHECK (datetime(start_ts) = start_ts),
    end_ts       TEXT    NOT NULL CHECK (datetime(end_ts) = end_ts),
    shift_day    TEXT    CHECK (shift_day IS NULL OR date(shift_day) = shift_day),
    shift_code   TEXT    CHECK (shift_code IS NULL OR shift_code IN ('MORNING', 'AFTERNOON', 'NIGHT', 'DAY')),
    episode_id   INTEGER REFERENCES stop_episode (episode_id) ON DELETE CASCADE,
    product_code TEXT    REFERENCES product (product_code) ON DELETE RESTRICT,
    provenance   TEXT    NOT NULL DEFAULT 'simulated' REFERENCES data_provenance (code),
    duration_s   INTEGER GENERATED ALWAYS AS
                 (CAST(round((julianday(end_ts) - julianday(start_ts)) * 86400) AS INTEGER)) VIRTUAL,
    CHECK (end_ts > start_ts),
    CHECK ((shift_day IS NULL) = (shift_code IS NULL)),
    CHECK (product_code IS NULL OR state_code = 'RUN')
);
CREATE INDEX ix_state_interval_start ON state_interval (scenario_id, machine_id, start_ts);
-- The overlap trigger searches by end_ts: inserts arrive in time order, so
-- only the newest rows have end_ts > NEW.start_ts and the check stays O(log n).
CREATE INDEX ix_state_interval_end   ON state_interval (scenario_id, machine_id, end_ts);
CREATE INDEX ix_state_interval_shift ON state_interval (scenario_id, shift_day, machine_id);
CREATE INDEX ix_state_interval_episode ON state_interval (episode_id) WHERE episode_id IS NOT NULL;

CREATE TRIGGER trg_state_interval_no_overlap BEFORE INSERT ON state_interval
WHEN EXISTS (SELECT 1 FROM state_interval s
             WHERE s.scenario_id = NEW.scenario_id AND s.machine_id = NEW.machine_id
               AND s.end_ts > NEW.start_ts AND s.start_ts < NEW.end_ts)
BEGIN SELECT RAISE(ABORT, 'state_interval overlaps another primary state of this machine in this scenario'); END;

CREATE TRIGGER trg_state_interval_no_overlap_upd BEFORE UPDATE OF start_ts, end_ts, machine_id, scenario_id ON state_interval
WHEN EXISTS (SELECT 1 FROM state_interval s
             WHERE s.scenario_id = NEW.scenario_id AND s.machine_id = NEW.machine_id
               AND s.interval_id <> NEW.interval_id
               AND s.end_ts > NEW.start_ts AND s.start_ts < NEW.end_ts)
BEGIN SELECT RAISE(ABORT, 'state_interval overlaps another primary state of this machine in this scenario'); END;

-- A piece of an episode must belong to the same machine and lie inside it.
CREATE TRIGGER trg_state_interval_episode BEFORE INSERT ON state_interval
WHEN NEW.episode_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM stop_episode e
    WHERE e.episode_id = NEW.episode_id AND e.machine_id = NEW.machine_id
      AND e.scenario_id = NEW.scenario_id
      AND NEW.start_ts >= e.start_ts AND NEW.end_ts <= e.end_ts
      AND NEW.state_code = e.kind)
BEGIN SELECT RAISE(ABORT, 'state_interval episode piece must match the episode machine, kind and time span'); END;

-- activity_interval: secondary activities inside an episode (repair, waits).
CREATE TABLE activity_interval (
    activity_id   INTEGER PRIMARY KEY,
    episode_id    INTEGER NOT NULL REFERENCES stop_episode (episode_id) ON DELETE CASCADE,
    activity_code TEXT    NOT NULL REFERENCES activity_type (activity_code) ON DELETE RESTRICT,
    start_ts      TEXT    NOT NULL CHECK (datetime(start_ts) = start_ts),
    end_ts        TEXT    NOT NULL CHECK (datetime(end_ts) = end_ts),
    technician_id INTEGER REFERENCES technician (technician_id) ON DELETE RESTRICT,
    provenance    TEXT    NOT NULL DEFAULT 'simulated' REFERENCES data_provenance (code),
    duration_s    INTEGER GENERATED ALWAYS AS
                  (CAST(round((julianday(end_ts) - julianday(start_ts)) * 86400) AS INTEGER)) VIRTUAL,
    CHECK (end_ts > start_ts)
);
CREATE INDEX ix_activity_episode ON activity_interval (episode_id, start_ts);

CREATE TRIGGER trg_activity_inside_episode BEFORE INSERT ON activity_interval
WHEN NOT EXISTS (SELECT 1 FROM stop_episode e
                 WHERE e.episode_id = NEW.episode_id
                   AND NEW.start_ts >= e.start_ts AND NEW.end_ts <= e.end_ts)
BEGIN SELECT RAISE(ABORT, 'activity_interval must lie inside its stop_episode'); END;

CREATE TRIGGER trg_activity_no_overlap BEFORE INSERT ON activity_interval
WHEN EXISTS (SELECT 1 FROM activity_interval a
             WHERE a.episode_id = NEW.episode_id
               AND a.end_ts > NEW.start_ts AND a.start_ts < NEW.end_ts)
BEGIN SELECT RAISE(ABORT, 'activity_interval overlaps another activity of the same episode'); END;

-- production_count: parts made during one RUN interval.
CREATE TABLE production_count (
    interval_id  INTEGER PRIMARY KEY REFERENCES state_interval (interval_id) ON DELETE CASCADE,
    product_code TEXT    NOT NULL REFERENCES product (product_code) ON DELETE RESTRICT,
    total_count  INTEGER NOT NULL CHECK (typeof(total_count) = 'integer' AND total_count >= 0),
    reject_count INTEGER NOT NULL CHECK (typeof(reject_count) = 'integer' AND reject_count >= 0),
    provenance   TEXT    NOT NULL DEFAULT 'simulated' REFERENCES data_provenance (code),
    CHECK (reject_count <= total_count)
);
CREATE TRIGGER trg_production_only_in_run BEFORE INSERT ON production_count
WHEN NOT EXISTS (SELECT 1 FROM state_interval s
                 WHERE s.interval_id = NEW.interval_id AND s.state_code = 'RUN'
                   AND s.product_code = NEW.product_code)
BEGIN SELECT RAISE(ABORT, 'production_count must belong to a RUN interval of the same product'); END;

-- ---------------------------------------------------------------------
-- Planning (separate from work_order, which backlog T-18 assigns to
-- Person 7; see docs/industrial-intelligence/integration.md)
-- ---------------------------------------------------------------------
CREATE TABLE maintenance_plan (
    plan_id        INTEGER PRIMARY KEY,
    machine_id     INTEGER NOT NULL REFERENCES machine (machine_id) ON DELETE RESTRICT,
    technician_id  INTEGER REFERENCES technician (technician_id) ON DELETE RESTRICT,
    plan_type      TEXT    NOT NULL CHECK (plan_type IN ('preventive', 'inspection', 'corrective')),
    component_code TEXT    REFERENCES component (component_code) ON DELETE RESTRICT,
    title          TEXT    NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 200),
    note           TEXT    CHECK (note IS NULL OR length(note) <= 2000),
    planned_start  TEXT    NOT NULL CHECK (datetime(planned_start) = planned_start),
    planned_end    TEXT    NOT NULL CHECK (datetime(planned_end) = planned_end),
    status         TEXT    NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'done', 'cancelled')),
    alert_id       INTEGER,
    provenance     TEXT    NOT NULL DEFAULT 'user_entered'
                   REFERENCES data_provenance (code) CHECK (provenance IN ('user_entered', 'simulated')),
    created_at     TEXT    NOT NULL,                -- wall clock, metadata only
    CHECK (planned_end > planned_start),
    CHECK ((julianday(planned_end) - julianday(planned_start)) <= 3),   -- at most 72 h per plan
    FOREIGN KEY (alert_id, machine_id) REFERENCES alert (alert_id, machine_id) ON DELETE RESTRICT
);
CREATE INDEX ix_plan_technician ON maintenance_plan (technician_id, planned_start);
CREATE INDEX ix_plan_machine    ON maintenance_plan (machine_id, planned_start);

-- ---------------------------------------------------------------------
-- Schematic factory layout (configured, NOT surveyed geometry)
-- ---------------------------------------------------------------------
CREATE TABLE plant_layout (
    plant_id   INTEGER PRIMARY KEY REFERENCES plant (plant_id) ON DELETE RESTRICT,
    width_m    REAL NOT NULL CHECK (width_m > 0),
    depth_m    REAL NOT NULL CHECK (depth_m > 0),
    provenance TEXT NOT NULL DEFAULT 'configured' REFERENCES data_provenance (code) CHECK (provenance = 'configured'),
    note       TEXT NOT NULL
);
CREATE TABLE machine_layout (
    machine_id   INTEGER PRIMARY KEY REFERENCES machine (machine_id) ON DELETE RESTRICT,
    plant_id     INTEGER NOT NULL REFERENCES plant_layout (plant_id) ON DELETE RESTRICT,
    zone_code    TEXT    NOT NULL,
    x_m          REAL    NOT NULL,
    z_m          REAL    NOT NULL,
    rotation_deg REAL    NOT NULL DEFAULT 0 CHECK (rotation_deg >= 0 AND rotation_deg < 360),
    provenance   TEXT    NOT NULL DEFAULT 'configured' REFERENCES data_provenance (code) CHECK (provenance = 'configured')
);
-- The layout row must sit in the machine's own plant.
CREATE TRIGGER trg_machine_layout_plant BEFORE INSERT ON machine_layout
WHEN NOT EXISTS (SELECT 1 FROM machine m WHERE m.machine_id = NEW.machine_id AND m.plant_id = NEW.plant_id)
BEGIN SELECT RAISE(ABORT, 'machine_layout plant must be the machine''s plant'); END;
