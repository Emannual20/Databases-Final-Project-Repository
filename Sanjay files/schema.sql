-- =====================================================================
-- MachineX | schema.sql | version 2
-- Owner: Person 1 (Schema architect & Pod A lead)
--
-- Tables (10):
--   Reference ......... machine, component, technician, alert_rule
--   Source history .... telemetry, error_event, failure_event, maintenance_event
--   Workflow .......... alert, work_order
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
-- REFERENCE TABLES
-- =====================================================================

-- machine: one row per physical machine. Only ONE row is loaded in this
-- project, but machine_id is the key every other table points to, so
-- adding machines later means inserting rows, not redesigning.
CREATE TABLE machine (
    machine_id  INTEGER PRIMARY KEY,               -- same ID as source "machineID"
    model       TEXT    NOT NULL
                CHECK (length(trim(model)) > 0),   -- source values: model1..model4
    age_years   INTEGER NOT NULL
                CHECK (typeof(age_years) = 'integer' AND age_years >= 0)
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

-- technician: people who carry out work orders (generated demo data).
CREATE TABLE technician (
    technician_id INTEGER PRIMARY KEY,
    full_name     TEXT    NOT NULL
                  CHECK (length(trim(full_name)) > 0),
    is_active     INTEGER NOT NULL DEFAULT 1
                  CHECK (is_active IN (0, 1))
);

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
    error_code     TEXT    NOT NULL                -- source values: error1..error5
                   CHECK (length(trim(error_code)) > 0),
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

PRAGMA user_version = 2;
