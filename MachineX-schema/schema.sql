-- =====================================================================
-- MachineX | schema.sql | version 3
-- Owner: Person 1 (Schema architect & Pod A lead)
-- Case company: RICE & SHINE (five plants, see docs/case-brief.md)
--
-- Tables (17):
--   Company ........... plant, machine_type, plant_machine_type,
--                       product_series, plant_supply
--   Reference ......... machine, component, technician,
--                       technician_assignment, alert_rule
--   Source history .... telemetry, error_event, failure_event, maintenance_event
--   Workflow .......... alert, work_order
--   Data quality ...... quarantine
--
-- v3 (RICE & SHINE): every machine now stands in one of the five plants
-- and has a machine type. The company facts from the case brief are
-- seeded at the end of the COMPANY section, like the component list.
--
-- Build a fresh database from this file:
--     sqlite3 machinex.db ".read schema.sql"
--
-- IMPORTANT: SQLite does NOT enforce foreign keys unless every
-- connection runs  PRAGMA foreign_keys = ON;  (loader and app code
-- must do this too, not only this file).
--
-- Timestamps: TEXT in 'YYYY-MM-DD HH:MM:SS'. There is deliberately NO
-- DEFAULT CURRENT_TIMESTAMP anywhere: the data is from 2015, so every
-- timestamp is supplied by the caller (e.g. :as_of), never "now".
-- =====================================================================

PRAGMA foreign_keys = ON;

-- =====================================================================
-- COMPANY TABLES (RICE & SHINE facts from docs/case-brief.md)
-- =====================================================================

-- plant: the five RICE & SHINE sites. Four are in NRW, one in Hesse.
CREATE TABLE plant (
    plant_id     INTEGER PRIMARY KEY,              -- 1..5 as numbered in the case brief
    city         TEXT    NOT NULL UNIQUE
                 CHECK (length(trim(city)) > 0),
    state        TEXT    NOT NULL
                 CHECK (state IN ('NRW', 'Hesse')),
    role         TEXT    NOT NULL
                 CHECK (length(trim(role)) > 0),
    employees    INTEGER NOT NULL
                 CHECK (typeof(employees) = 'integer' AND employees > 0),
    site_area_m2 INTEGER NOT NULL
                 CHECK (typeof(site_area_m2) = 'integer' AND site_area_m2 > 0)
);

-- machine_type: the kinds of production equipment MachineX monitors.
-- source_model links each type to the dataset's model code (model1..model4).
CREATE TABLE machine_type (
    machine_type_id INTEGER PRIMARY KEY,
    source_model    TEXT    NOT NULL UNIQUE
                    CHECK (length(trim(source_model)) > 0),
    name            TEXT    NOT NULL UNIQUE
                    CHECK (length(trim(name)) > 0),
    short_name      TEXT    NOT NULL UNIQUE        -- used to name machines, e.g. 'Machining Centre 3'
                    CHECK (length(trim(short_name)) > 0),
    description     TEXT
);

-- plant_machine_type: which plant hosts which machine type (n:m).
-- machine has a composite FK to this table, so a CNC machining centre
-- can only be registered at a plant that actually machines parts.
CREATE TABLE plant_machine_type (
    source_model TEXT    NOT NULL
                 REFERENCES machine_type (source_model) ON DELETE RESTRICT,
    plant_id     INTEGER NOT NULL
                 REFERENCES plant (plant_id) ON DELETE RESTRICT,
    PRIMARY KEY (source_model, plant_id)
);

-- product_series: what RICE & SHINE builds and where it is assembled.
-- product_line is RICE or GRAIN; NULL for the spare-parts line.
CREATE TABLE product_series (
    series_code       TEXT    PRIMARY KEY
                      CHECK (length(trim(series_code)) > 0),
    category          TEXT    NOT NULL
                      CHECK (length(trim(category)) > 0),
    product_line      TEXT
                      CHECK (product_line IS NULL OR product_line IN ('RICE', 'GRAIN')),
    example_models    TEXT,
    assembly_plant_id INTEGER NOT NULL
                      REFERENCES plant (plant_id) ON DELETE RESTRICT,
    annual_capacity   INTEGER                      -- NULL where the case brief states none
                      CHECK (annual_capacity IS NULL OR
                             (typeof(annual_capacity) = 'integer' AND annual_capacity > 0))
);

-- plant_supply: goods that flow from one plant to another (n:m on plant).
-- Answers "which plants does a stop in Gütersloh affect?"
CREATE TABLE plant_supply (
    supplier_plant_id INTEGER NOT NULL
                      REFERENCES plant (plant_id) ON DELETE RESTRICT,
    receiver_plant_id INTEGER NOT NULL
                      REFERENCES plant (plant_id) ON DELETE RESTRICT,
    goods             TEXT    NOT NULL
                      CHECK (length(trim(goods)) > 0),
    PRIMARY KEY (supplier_plant_id, receiver_plant_id),
    CHECK (supplier_plant_id <> receiver_plant_id)
);

-- Company facts (docs/case-brief.md). Fictional case data.
INSERT INTO plant (plant_id, city, state, role, employees, site_area_m2) VALUES
    (1, 'Düsseldorf', 'NRW',     'Headquarters, RS-T transplanter final assembly, R&D, sales', 62, 9500),
    (2, 'Gütersloh',  'NRW',     'Gearbox and drivetrain machining, seed-metering components', 28, 5800),
    (3, 'Bielefeld',  'NRW',     'RS-D grain drill assembly and testing',                      34, 7200),
    (4, 'Cologne',    'NRW',     'RS-C headers, harvest attachments, RS-H8 combine assembly',  30, 6400),
    (5, 'Frankfurt',  'Hesse',   'Southern fit-out of drills and headers, spare-parts depot',  18, 4100);

INSERT INTO machine_type (machine_type_id, source_model, name, short_name, description) VALUES
    (1, 'model1', 'CNC machining centre',       'Machining Centre', 'Machines gearbox housings and drivetrain parts'),
    (2, 'model2', 'Test bench',                 'Test Bench',       'Function test of gearboxes, grain drills, headers and transplanters'),
    (3, 'model3', 'Hydraulic assembly fixture', 'Hydraulic Fixture','Holds and presses assemblies on the final assembly lines'),
    (4, 'model4', 'Assembly-line station',      'Line Station',     'Conveyor and cylinder station on an assembly line');

INSERT INTO plant_machine_type (source_model, plant_id) VALUES
    ('model1', 2),
    ('model2', 1), ('model2', 2), ('model2', 3), ('model2', 4),
    ('model3', 1), ('model3', 3), ('model3', 4),
    ('model4', 1), ('model4', 3), ('model4', 4), ('model4', 5);

INSERT INTO product_series (series_code, category, product_line, example_models, assembly_plant_id, annual_capacity) VALUES
    ('RS-T',  'Ride-on rice transplanter',          'RICE',  'RS-T6, RS-T8',                           1, 350),
    ('RS-H',  'Tracked rice combine harvester',     'RICE',  'RS-H8',                                  4, NULL),
    ('RS-D',  'Pneumatic grain drill',              'GRAIN', 'RS-D300, RS-D450',                       3, 300),
    ('RS-C',  'Combine header',                     'GRAIN', 'RS-C600',                                4, 250),
    ('PARTS', 'Drivetrain and metering components', NULL,    'Gearbox series A, seed-metering modules', 2, NULL);

INSERT INTO plant_supply (supplier_plant_id, receiver_plant_id, goods) VALUES
    (2, 1, 'Gearboxes and drivetrain parts for RS-T transplanters'),
    (2, 3, 'Seed-metering components for RS-D grain drills'),
    (2, 4, 'Gearboxes and drivetrain parts for headers and the RS-H8'),
    (3, 5, 'RS-D grain drills for southern fit-out'),
    (4, 5, 'RS-C headers for southern fit-out');

-- =====================================================================
-- REFERENCE TABLES
-- =====================================================================

-- machine: one row per monitored machine in a RICE & SHINE plant.
-- All 100 machines from the source data are loaded; ingest.py places
-- each one in a plant that hosts its machine type (docs/data-contract.md).
CREATE TABLE machine (
    machine_id   INTEGER PRIMARY KEY,              -- same ID as source "machineID"
    model        TEXT    NOT NULL                  -- source values: model1..model4
                 CHECK (length(trim(model)) > 0)
                 REFERENCES machine_type (source_model) ON DELETE RESTRICT,
    age_years    INTEGER NOT NULL
                 CHECK (typeof(age_years) = 'integer' AND age_years >= 0),
    plant_id     INTEGER NOT NULL
                 REFERENCES plant (plant_id) ON DELETE RESTRICT,
    machine_name TEXT    NOT NULL                  -- e.g. 'Machining Centre 3'
                 CHECK (length(trim(machine_name)) > 0),
    UNIQUE (plant_id, machine_name),
    -- The machine's type must be hosted at its plant.
    FOREIGN KEY (model, plant_id)
        REFERENCES plant_machine_type (source_model, plant_id) ON DELETE RESTRICT
);

-- component: lookup of the machine's components (source: comp1..comp4).
-- Failures and maintenance point here, so a typo like 'comp9' is rejected
-- and each component is described in exactly one place (normalization).
CREATE TABLE component (
    component_code TEXT PRIMARY KEY
                   CHECK (length(trim(component_code)) > 0),
    description    TEXT
);
INSERT INTO component (component_code, description) VALUES
    ('comp1', 'Component 1'),
    ('comp2', 'Component 2'),
    ('comp3', 'Component 3'),
    ('comp4', 'Component 4');

-- technician: people who carry out work orders (fictional demo data, seed.sql).
CREATE TABLE technician (
    technician_id INTEGER PRIMARY KEY,
    full_name     TEXT    NOT NULL
                  CHECK (length(trim(full_name)) > 0),
    specialty     TEXT,                            -- e.g. 'Mechanical', 'Hydraulics'
    is_active     INTEGER NOT NULL DEFAULT 1
                  CHECK (is_active IN (0, 1))
);

-- technician_assignment: which plants a technician covers (n:m).
-- NRW specialists cover several plants; each technician has at most
-- one home plant (partial unique index below).
CREATE TABLE technician_assignment (
    technician_id INTEGER NOT NULL
                  REFERENCES technician (technician_id) ON DELETE RESTRICT,
    plant_id      INTEGER NOT NULL
                  REFERENCES plant (plant_id) ON DELETE RESTRICT,
    is_home_plant INTEGER NOT NULL DEFAULT 0
                  CHECK (is_home_plant IN (0, 1)),
    PRIMARY KEY (technician_id, plant_id)
);

CREATE UNIQUE INDEX ux_technician_one_home_plant
    ON technician_assignment (technician_id)
    WHERE is_home_plant = 1;

-- alert_rule: thresholds stored AS DATA, not hard-coded in Python.
--   rule_type 'absolute_threshold' : compare a reading to threshold
--   rule_type 'baseline_deviation' : threshold is a PERCENT change versus
--                                    the machine's own 7-day baseline
CREATE TABLE alert_rule (
    alert_rule_id INTEGER PRIMARY KEY,
    rule_code     TEXT    NOT NULL UNIQUE
                  CHECK (length(trim(rule_code)) > 0),
    description   TEXT    NOT NULL
                  CHECK (length(trim(description)) > 0),
    rule_type     TEXT    NOT NULL
                  CHECK (rule_type IN ('absolute_threshold', 'baseline_deviation')),
    metric        TEXT    NOT NULL
                  CHECK (metric IN ('volt', 'rotate', 'pressure', 'vibration')),
    operator      TEXT    NOT NULL
                  CHECK (operator IN ('>', '>=', '<', '<=')),
    threshold     REAL    NOT NULL
                  CHECK (typeof(threshold) IN ('real', 'integer')),
    severity      TEXT    NOT NULL
                  CHECK (severity IN ('info', 'warning', 'critical')),
    is_active     INTEGER NOT NULL DEFAULT 1
                  CHECK (is_active IN (0, 1))
);

-- =====================================================================
-- SOURCE HISTORY TABLES (loaded from the CSV files)
-- =====================================================================

-- telemetry: one sensor reading per machine per timestamp (hourly).
-- Full history is kept: the 7-day baseline in Q1 cannot be calculated
-- from only the latest reading.
CREATE TABLE telemetry (
    telemetry_id INTEGER PRIMARY KEY,
    machine_id   INTEGER NOT NULL
                 REFERENCES machine (machine_id) ON DELETE RESTRICT,
    ts           TEXT    NOT NULL
                 CHECK (datetime(ts) IS NOT NULL AND datetime(ts) = ts),
    -- Units are unspecified in the source (see docs/data-contract.md).
    -- typeof() stops text like 'abc' entering a number column, which
    -- SQLite would otherwise allow.
    volt         REAL    NOT NULL
                 CHECK (typeof(volt)      IN ('real','integer') AND volt      >= 0),
    rotate       REAL    NOT NULL
                 CHECK (typeof(rotate)    IN ('real','integer') AND rotate    >= 0),
    pressure     REAL    NOT NULL
                 CHECK (typeof(pressure)  IN ('real','integer') AND pressure  >= 0),
    vibration    REAL    NOT NULL
                 CHECK (typeof(vibration) IN ('real','integer') AND vibration >= 0),

    -- Natural key: no two readings for one machine at one moment.
    -- This makes loading idempotent, and its automatic index speeds up
    -- "readings for machine X between time A and time B".
    UNIQUE (machine_id, ts),
    -- Lets alert point at a reading AND prove it is the same machine's.
    UNIQUE (telemetry_id, machine_id)
);

-- error_event: an error code logged at a moment in time. Several different
-- errors can occur at one timestamp, so error_code is part of the key.
CREATE TABLE error_event (
    error_event_id INTEGER PRIMARY KEY,
    machine_id     INTEGER NOT NULL
                   REFERENCES machine (machine_id) ON DELETE RESTRICT,
    ts             TEXT    NOT NULL
                   CHECK (datetime(ts) IS NOT NULL AND datetime(ts) = ts),
    error_code     TEXT    NOT NULL                -- data contract: error1..error5 only
                   CHECK (error_code IN ('error1', 'error2', 'error3', 'error4', 'error5')),
    UNIQUE (machine_id, ts, error_code)
);

-- failure_event: a recorded component failure (source: failures.csv).
CREATE TABLE failure_event (
    failure_event_id INTEGER PRIMARY KEY,
    machine_id       INTEGER NOT NULL
                     REFERENCES machine (machine_id) ON DELETE RESTRICT,
    ts               TEXT    NOT NULL
                     CHECK (datetime(ts) IS NOT NULL AND datetime(ts) = ts),
    component_code   TEXT    NOT NULL
                     REFERENCES component (component_code) ON DELETE RESTRICT,
    UNIQUE (machine_id, ts, component_code)
);

-- =====================================================================
-- WORKFLOW TABLES (alerts and work orders)
-- Status values are enforced here with CHECK; the legal TRANSITIONS
-- between them (open -> acknowledged ...) are Person 5's triggers.
-- =====================================================================

-- alert: an instance of a rule being breached.
CREATE TABLE alert (
    alert_id        INTEGER PRIMARY KEY,
    machine_id      INTEGER NOT NULL
                    REFERENCES machine (machine_id) ON DELETE RESTRICT,
    alert_rule_id   INTEGER NOT NULL
                    REFERENCES alert_rule (alert_rule_id) ON DELETE RESTRICT,
    telemetry_id    INTEGER,          -- triggering reading; NULL for derived/baseline alerts
    triggered_ts    TEXT    NOT NULL  -- data time of the breach (never "now")
                    CHECK (datetime(triggered_ts) IS NOT NULL AND datetime(triggered_ts) = triggered_ts),
    observed_value  REAL
                    CHECK (observed_value IS NULL OR typeof(observed_value) IN ('real','integer')),
    message         TEXT    NOT NULL  -- the human-readable reason for the alert
                    CHECK (length(trim(message)) > 0),
    status          TEXT    NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'acknowledged', 'resolved', 'dismissed')),
    acknowledged_ts TEXT
                    CHECK (acknowledged_ts IS NULL OR
                           (datetime(acknowledged_ts) IS NOT NULL AND datetime(acknowledged_ts) = acknowledged_ts)),
    closed_ts       TEXT
                    CHECK (closed_ts IS NULL OR
                           (datetime(closed_ts) IS NOT NULL AND datetime(closed_ts) = closed_ts)),

    UNIQUE (alert_id, machine_id),    -- lets work_order prove it is the same machine
    -- Composite FK: the triggering reading must belong to the SAME machine.
    FOREIGN KEY (telemetry_id, machine_id)
        REFERENCES telemetry (telemetry_id, machine_id) ON DELETE RESTRICT,
    -- Resolved/dismissed alerts must have a closing time; active ones must not.
    CHECK ((status IN ('resolved', 'dismissed')) = (closed_ts IS NOT NULL)),
    -- An acknowledged alert must record when it was acknowledged.
    CHECK (status <> 'acknowledged' OR acknowledged_ts IS NOT NULL)
);

-- Prevents duplicate ACTIVE alerts: at most one open/acknowledged alert
-- per machine per rule. (Partial unique index: only rows matching WHERE
-- take part, so resolved/dismissed history is unlimited.)
CREATE UNIQUE INDEX ux_alert_one_active_per_rule
    ON alert (machine_id, alert_rule_id)
    WHERE status IN ('open', 'acknowledged');

-- Trigger (T-15, Person 5): automatically opens an alert when an inserted
-- telemetry reading breaches an active alert_rule.
-- Supports both 'absolute_threshold' rules and 'baseline_deviation' rules
-- (threshold = percent change vs the machine's preceding 7-day average).
-- INSERT OR IGNORE relies on ux_alert_one_active_per_rule so a second
-- breaching reading does not raise an error or create a duplicate active alert.
CREATE TRIGGER trg_telemetry_check_alert_rules
AFTER INSERT ON telemetry
BEGIN
    INSERT OR IGNORE INTO alert (
        machine_id,
        alert_rule_id,
        telemetry_id,
        triggered_ts,
        observed_value,
        message,
        status
    )
    SELECT
        r.machine_id,
        r.alert_rule_id,
        r.telemetry_id,
        r.triggered_ts,
        r.observed_val,
        printf(
            '%s: %s %.2f %s %.2f (rule %s)',
            r.description,
            r.metric,
            r.observed_val,
            r.operator,
            r.threshold,
            r.rule_code
        ),
        'open'
    FROM (
        SELECT
            NEW.machine_id   AS machine_id,
            ar.alert_rule_id AS alert_rule_id,
            NEW.telemetry_id AS telemetry_id,
            NEW.ts           AS triggered_ts,
            ar.description   AS description,
            ar.metric        AS metric,
            ar.operator      AS operator,
            ar.threshold     AS threshold,
            ar.rule_code     AS rule_code,
            CASE ar.rule_type
                WHEN 'absolute_threshold' THEN
                    CASE ar.metric
                        WHEN 'volt'      THEN NEW.volt
                        WHEN 'rotate'    THEN NEW.rotate
                        WHEN 'pressure'  THEN NEW.pressure
                        WHEN 'vibration' THEN NEW.vibration
                    END
                WHEN 'baseline_deviation' THEN
                    (
                        SELECT
                            CASE
                                WHEN AVG(
                                    CASE ar.metric
                                        WHEN 'volt'      THEN t.volt
                                        WHEN 'rotate'    THEN t.rotate
                                        WHEN 'pressure'  THEN t.pressure
                                        WHEN 'vibration' THEN t.vibration
                                    END
                                ) IS NULL
                                OR AVG(
                                    CASE ar.metric
                                        WHEN 'volt'      THEN t.volt
                                        WHEN 'rotate'    THEN t.rotate
                                        WHEN 'pressure'  THEN t.pressure
                                        WHEN 'vibration' THEN t.vibration
                                    END
                                ) = 0 THEN NULL
                                ELSE 100.0 * (
                                    (CASE ar.metric
                                        WHEN 'volt'      THEN NEW.volt
                                        WHEN 'rotate'    THEN NEW.rotate
                                        WHEN 'pressure'  THEN NEW.pressure
                                        WHEN 'vibration' THEN NEW.vibration
                                    END)
                                    - AVG(
                                        CASE ar.metric
                                            WHEN 'volt'      THEN t.volt
                                            WHEN 'rotate'    THEN t.rotate
                                            WHEN 'pressure'  THEN t.pressure
                                            WHEN 'vibration' THEN t.vibration
                                        END
                                    )
                                ) / AVG(
                                    CASE ar.metric
                                        WHEN 'volt'      THEN t.volt
                                        WHEN 'rotate'    THEN t.rotate
                                        WHEN 'pressure'  THEN t.pressure
                                        WHEN 'vibration' THEN t.vibration
                                    END
                                )
                            END
                        FROM telemetry t
                        WHERE t.machine_id = NEW.machine_id
                          AND t.ts >= datetime(NEW.ts, '-7 days')
                          AND t.ts <  NEW.ts
                    )
            END AS observed_val
        FROM alert_rule ar
        WHERE ar.is_active = 1
    ) r
    WHERE r.observed_val IS NOT NULL
      AND (
          (r.operator = '>'  AND r.observed_val >  r.threshold) OR
          (r.operator = '>=' AND r.observed_val >= r.threshold) OR
          (r.operator = '<'  AND r.observed_val <  r.threshold) OR
          (r.operator = '<=' AND r.observed_val <= r.threshold)
      );
END;

-- work_order: planned maintenance work, created from an alert or from an
-- operator's problem report.
CREATE TABLE work_order (
    work_order_id   INTEGER PRIMARY KEY,
    machine_id      INTEGER NOT NULL
                    REFERENCES machine (machine_id) ON DELETE RESTRICT,
    alert_id        INTEGER,          -- NULL when raised from an operator report
    request_source  TEXT    NOT NULL
                    CHECK (request_source IN ('alert', 'operator_report')),
    title           TEXT    NOT NULL
                    CHECK (length(trim(title)) > 0),
    description     TEXT,
    technician_id   INTEGER
                    REFERENCES technician (technician_id) ON DELETE RESTRICT,
    status          TEXT    NOT NULL DEFAULT 'requested'
                    CHECK (status IN ('requested', 'planned', 'in_progress',
                                      'waiting_parts', 'done', 'closed')),
    requested_ts    TEXT    NOT NULL
                    CHECK (datetime(requested_ts) IS NOT NULL AND datetime(requested_ts) = requested_ts),
    planned_ts      TEXT
                    CHECK (planned_ts IS NULL OR
                           (datetime(planned_ts) IS NOT NULL AND datetime(planned_ts) = planned_ts)),
    started_ts      TEXT
                    CHECK (started_ts IS NULL OR
                           (datetime(started_ts) IS NOT NULL AND datetime(started_ts) = started_ts)),
    completed_ts    TEXT
                    CHECK (completed_ts IS NULL OR
                           (datetime(completed_ts) IS NOT NULL AND datetime(completed_ts) = completed_ts)),
    closed_ts       TEXT
                    CHECK (closed_ts IS NULL OR
                           (datetime(closed_ts) IS NOT NULL AND datetime(closed_ts) = closed_ts)),
    technician_note TEXT,

    UNIQUE (work_order_id, machine_id),
    -- Composite FK: the alert must belong to the SAME machine.
    FOREIGN KEY (alert_id, machine_id)
        REFERENCES alert (alert_id, machine_id) ON DELETE RESTRICT,
    -- A work order raised "from an alert" must name that alert.
    CHECK (request_source <> 'alert' OR alert_id IS NOT NULL),
    -- Once beyond 'requested', someone must be assigned.
    CHECK (status = 'requested' OR technician_id IS NOT NULL),
    -- Completion includes a technician note and a timestamp.
    CHECK (status NOT IN ('done', 'closed') OR
           (completed_ts IS NOT NULL AND technician_note IS NOT NULL
            AND length(trim(technician_note)) > 0)),
    CHECK (status <> 'closed' OR closed_ts IS NOT NULL),
    -- Timestamps cannot run backwards (text in this format sorts correctly).
    CHECK (planned_ts   IS NULL OR planned_ts   >= requested_ts),
    CHECK (completed_ts IS NULL OR completed_ts >= requested_ts),
    CHECK (closed_ts IS NULL OR completed_ts IS NULL OR closed_ts >= completed_ts)
);

-- Trigger (T-14, Person 5): enforces legal work-order status transitions.
-- Allowed state machine:
--   requested -> planned -> in_progress <-> waiting_parts,
--   in_progress -> done -> closed
-- No-op status updates (OLD.status = NEW.status, e.g. editing notes) are allowed.
-- Any other status transition aborts with: illegal status change: <old> -> <new>
CREATE TRIGGER trg_work_order_status_transitions
BEFORE UPDATE OF status ON work_order
WHEN OLD.status <> NEW.status
 AND NOT (
     (OLD.status = 'requested'     AND NEW.status = 'planned') OR
     (OLD.status = 'planned'       AND NEW.status = 'in_progress') OR
     (OLD.status = 'in_progress'   AND NEW.status = 'waiting_parts') OR
     (OLD.status = 'waiting_parts' AND NEW.status = 'in_progress') OR
     (OLD.status = 'in_progress'   AND NEW.status = 'done') OR
     (OLD.status = 'done'          AND NEW.status = 'closed')
 )
BEGIN
    SELECT CASE OLD.status || ' -> ' || NEW.status
        WHEN 'requested -> in_progress'      THEN RAISE(ABORT, 'illegal status change: requested -> in_progress')
        WHEN 'requested -> waiting_parts'    THEN RAISE(ABORT, 'illegal status change: requested -> waiting_parts')
        WHEN 'requested -> done'             THEN RAISE(ABORT, 'illegal status change: requested -> done')
        WHEN 'requested -> closed'           THEN RAISE(ABORT, 'illegal status change: requested -> closed')
        WHEN 'planned -> requested'          THEN RAISE(ABORT, 'illegal status change: planned -> requested')
        WHEN 'planned -> waiting_parts'      THEN RAISE(ABORT, 'illegal status change: planned -> waiting_parts')
        WHEN 'planned -> done'               THEN RAISE(ABORT, 'illegal status change: planned -> done')
        WHEN 'planned -> closed'             THEN RAISE(ABORT, 'illegal status change: planned -> closed')
        WHEN 'in_progress -> requested'      THEN RAISE(ABORT, 'illegal status change: in_progress -> requested')
        WHEN 'in_progress -> planned'        THEN RAISE(ABORT, 'illegal status change: in_progress -> planned')
        WHEN 'in_progress -> closed'         THEN RAISE(ABORT, 'illegal status change: in_progress -> closed')
        WHEN 'waiting_parts -> requested'    THEN RAISE(ABORT, 'illegal status change: waiting_parts -> requested')
        WHEN 'waiting_parts -> planned'      THEN RAISE(ABORT, 'illegal status change: waiting_parts -> planned')
        WHEN 'waiting_parts -> done'         THEN RAISE(ABORT, 'illegal status change: waiting_parts -> done')
        WHEN 'waiting_parts -> closed'       THEN RAISE(ABORT, 'illegal status change: waiting_parts -> closed')
        WHEN 'done -> requested'             THEN RAISE(ABORT, 'illegal status change: done -> requested')
        WHEN 'done -> planned'               THEN RAISE(ABORT, 'illegal status change: done -> planned')
        WHEN 'done -> in_progress'           THEN RAISE(ABORT, 'illegal status change: done -> in_progress')
        WHEN 'done -> waiting_parts'         THEN RAISE(ABORT, 'illegal status change: done -> waiting_parts')
        WHEN 'closed -> requested'           THEN RAISE(ABORT, 'illegal status change: closed -> requested')
        WHEN 'closed -> planned'             THEN RAISE(ABORT, 'illegal status change: closed -> planned')
        WHEN 'closed -> in_progress'         THEN RAISE(ABORT, 'illegal status change: closed -> in_progress')
        WHEN 'closed -> waiting_parts'       THEN RAISE(ABORT, 'illegal status change: closed -> waiting_parts')
        WHEN 'closed -> done'                THEN RAISE(ABORT, 'illegal status change: closed -> done')
        ELSE RAISE(ABORT, 'illegal status change')
    END;
END;

-- maintenance_event: a maintenance/replacement of a component (source:
-- maint.csv). work_order_id is NULL for historical source records and
-- set when the work was done through a MachineX work order.
CREATE TABLE maintenance_event (
    maintenance_event_id INTEGER PRIMARY KEY,
    machine_id           INTEGER NOT NULL
                         REFERENCES machine (machine_id) ON DELETE RESTRICT,
    ts                   TEXT    NOT NULL
                         CHECK (datetime(ts) IS NOT NULL AND datetime(ts) = ts),
    component_code       TEXT    NOT NULL
                         REFERENCES component (component_code) ON DELETE RESTRICT,
    work_order_id        INTEGER,
    UNIQUE (machine_id, ts, component_code),
    FOREIGN KEY (work_order_id, machine_id)
        REFERENCES work_order (work_order_id, machine_id) ON DELETE RESTRICT
);

-- =====================================================================
-- DATA QUALITY
-- =====================================================================

-- quarantine: CSV rows that failed validation in ingest.py. They are kept
-- (not silently dropped) so the team can see what was rejected and why.
-- UNIQUE (source_file, line_no) keeps re-loading idempotent here too.
CREATE TABLE quarantine (
    quarantine_id INTEGER PRIMARY KEY,
    source_file   TEXT    NOT NULL
                  CHECK (length(trim(source_file)) > 0),
    line_no       INTEGER NOT NULL
                  CHECK (typeof(line_no) = 'integer' AND line_no >= 1),
    raw_line      TEXT    NOT NULL,
    reason        TEXT    NOT NULL
                  CHECK (length(trim(reason)) > 0),
    UNIQUE (source_file, line_no)
);

PRAGMA user_version = 3;
