-- =====================================================================
-- MachineX | migrations/005_story_alignment.sql | schema version 5
-- Local development extension (branch feature/industrial-intelligence-aligned)
--
-- PURPOSE. Align a v4 development database with the group's APPROVED
-- project (main c2a94c5, backlog T-10 revision of 2 Dec 2026) and correct
-- the simulation model found faulty in the 3 Dec consistency audit.
--
-- What changes in the team's 17 tables (and nothing else in them):
--   * plant: the five approved city names, and plant 5 moves from Bavaria
--     to Hesse. The table is rebuilt with the APPROVED DDL from schema.sql
--     (CHECK state IN ('NRW','Hesse')), because SQLite cannot alter a CHECK.
--     The rebuild is SQLite's documented "create new, copy, drop, rename"
--     procedure inside one transaction; plant_id 1..5, role, employees and
--     site area are copied unchanged. No integrity check is disabled except
--     foreign-key enforcement during the swap (required by the procedure);
--     PRAGMA foreign_key_check runs before COMMIT and must return no rows.
--   * technician 1: 'Stefan Wagner' -> 'Tom Brown' (seed.sql). Same key.
--   * No source-history row (telemetry, error/failure/maintenance events)
--     is touched. migrate.py fingerprints them before and after.
--
-- New in the extension's own tables:
--   * plant_location            city-level coordinates by plant_id (D-03)
--   * stop_episode_component    all source events of one stop (D-11)
--   * stop_episode.assignment / required_specialty   (D-12)
--   * product.operation_kind + product_operation     (D-13)
--   * trigger: one technician cannot do two activities at once (D-10)
--
-- Run by UI/backend/industrial/migrate.py (migrate_v5), never by hand.
-- migrate.py wraps this file as:
--   PRAGMA foreign_keys = OFF; BEGIN; <this file>; foreign_key_check; COMMIT;
--   PRAGMA foreign_keys = ON;
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. plant: rebuild with the approved definition (schema.sql @ c2a94c5)
-- ---------------------------------------------------------------------
CREATE TABLE plant_v5 (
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

-- The old -> approved mapping, kept as data so the migration documents itself.
CREATE TEMP TABLE plant_rename (plant_id INTEGER PRIMARY KEY, old_city TEXT, new_city TEXT, old_state TEXT, new_state TEXT);
INSERT INTO plant_rename VALUES
    (1, 'Ahlen',     'Düsseldorf', 'NRW',     'NRW'),
    (2, 'Warendorf', 'Gütersloh',  'NRW',     'NRW'),
    (3, 'Beckum',    'Bielefeld',  'NRW',     'NRW'),
    (4, 'Soest',     'Cologne',    'NRW',     'NRW'),
    (5, 'Lauingen',  'Frankfurt',  'Bavaria', 'Hesse');

-- Copy only rows that match the expected OLD identity (or are already
-- renamed, so a re-run is harmless). Anything else is left out, and the
-- row-count check in migrate.py then stops the migration.
INSERT INTO plant_v5 (plant_id, city, state, role, employees, site_area_m2)
SELECT p.plant_id, r.new_city, r.new_state, p.role, p.employees, p.site_area_m2
FROM plant p JOIN plant_rename r ON r.plant_id = p.plant_id
WHERE (p.city = r.old_city AND p.state = r.old_state)
   OR (p.city = r.new_city AND p.state = r.new_state);

DROP TABLE plant;
ALTER TABLE plant_v5 RENAME TO plant;
DROP TABLE plant_rename;

-- ---------------------------------------------------------------------
-- 2. technician 1 (seed.sql @ c2a94c5)
-- ---------------------------------------------------------------------
UPDATE technician SET full_name = 'Tom Brown'
WHERE technician_id = 1 AND full_name = 'Stefan Wagner';

-- ---------------------------------------------------------------------
-- 3. plant_location: one place for map coordinates (D-03)
--    City-centre coordinates (WGS84), city level only: the case company is
--    fictional, so these are NOT factory addresses. Values cross-checked
--    against Wikipedia/Wikidata and GeoDatos city records on 2026-12-03.
-- ---------------------------------------------------------------------
CREATE TABLE plant_location (
    plant_id   INTEGER PRIMARY KEY REFERENCES plant (plant_id) ON DELETE RESTRICT,
    latitude   REAL NOT NULL CHECK (typeof(latitude) = 'real' AND latitude BETWEEN 47 AND 55.5),
    longitude  REAL NOT NULL CHECK (typeof(longitude) = 'real' AND longitude BETWEEN 5.5 AND 15.5),
    precision  TEXT NOT NULL DEFAULT 'city' CHECK (precision = 'city'),
    source     TEXT NOT NULL,
    provenance TEXT NOT NULL DEFAULT 'configured' REFERENCES data_provenance (code) CHECK (provenance = 'configured')
);
INSERT INTO plant_location (plant_id, latitude, longitude, source) VALUES
    (1, 51.227, 6.774, 'Düsseldorf city centre; Wikipedia/Wikidata, GeoDatos (WGS84)'),
    (2, 51.907, 8.379, 'Gütersloh city centre; Wikipedia/Wikidata, GeoNames (WGS84)'),
    (3, 52.021, 8.535, 'Bielefeld city centre; Wikipedia/Wikidata, OSM wiki (WGS84)'),
    (4, 50.938, 6.960, 'Cologne city centre; Wikipedia/Wikidata, GeoDatos (WGS84)'),
    (5, 50.111, 8.682, 'Frankfurt am Main city centre; Wikipedia/Wikidata, GeoDatos (WGS84)');

-- ---------------------------------------------------------------------
-- 4. stop_episode: every recorded event of one stop (D-11) and the
--    quality of the technician assignment (D-12)
-- ---------------------------------------------------------------------
ALTER TABLE stop_episode ADD COLUMN required_specialty TEXT;
ALTER TABLE stop_episode ADD COLUMN assignment TEXT
    CHECK (assignment IS NULL OR assignment IN
           ('qualified', 'fallback_specialist_busy', 'fallback_no_specialist_coverage', 'operator', 'unassigned'));

-- One row per component handled in a stop. A recorded failure or
-- replacement keeps its own id and timestamp; several of them can share
-- one stop (two components failing in the same hour = one stoppage).
CREATE TABLE stop_episode_component (
    link_id              INTEGER PRIMARY KEY,
    scenario_id          INTEGER NOT NULL REFERENCES operational_scenario (scenario_id) ON DELETE CASCADE,
    episode_id           INTEGER NOT NULL REFERENCES stop_episode (episode_id) ON DELETE CASCADE,
    component_code       TEXT    NOT NULL REFERENCES component (component_code) ON DELETE RESTRICT,
    failure_event_id     INTEGER REFERENCES failure_event (failure_event_id) ON DELETE RESTRICT,
    maintenance_event_id INTEGER REFERENCES maintenance_event (maintenance_event_id) ON DELETE RESTRICT,
    role                 TEXT    NOT NULL CHECK (role IN ('at_start', 'during_stop')),
    provenance           TEXT    NOT NULL DEFAULT 'historical_source' REFERENCES data_provenance (code),
    CHECK (failure_event_id IS NOT NULL OR maintenance_event_id IS NOT NULL)
);
CREATE INDEX ix_episode_component ON stop_episode_component (episode_id);
-- A recorded event belongs to at most one stop per scenario.
CREATE UNIQUE INDEX ux_episode_component_failure ON stop_episode_component (scenario_id, failure_event_id)
    WHERE failure_event_id IS NOT NULL;
CREATE UNIQUE INDEX ux_episode_component_maint ON stop_episode_component (scenario_id, maintenance_event_id)
    WHERE maintenance_event_id IS NOT NULL;

-- The event must be of the episode's machine and component, and its
-- recorded timestamp must lie inside the stop: [start_ts, end_ts).
-- 'at_start' events must be exactly at the stop's start (no delayed anchors).
CREATE TRIGGER trg_episode_component_fits BEFORE INSERT ON stop_episode_component
WHEN NOT EXISTS (
    SELECT 1 FROM stop_episode e
    WHERE e.episode_id = NEW.episode_id AND e.scenario_id = NEW.scenario_id
      AND (NEW.failure_event_id IS NULL OR EXISTS (
            SELECT 1 FROM failure_event f
            WHERE f.failure_event_id = NEW.failure_event_id AND f.machine_id = e.machine_id
              AND f.component_code = NEW.component_code
              AND f.ts >= e.start_ts AND f.ts < e.end_ts
              AND (NEW.role <> 'at_start' OR f.ts = e.start_ts)))
      AND (NEW.maintenance_event_id IS NULL OR EXISTS (
            SELECT 1 FROM maintenance_event m
            WHERE m.maintenance_event_id = NEW.maintenance_event_id AND m.machine_id = e.machine_id
              AND m.component_code = NEW.component_code
              AND m.ts >= e.start_ts AND m.ts < e.end_ts
              AND (NEW.role <> 'at_start' OR m.ts = e.start_ts))))
BEGIN SELECT RAISE(ABORT, 'stop_episode_component: event must be of this machine and component and lie inside the stop'); END;

-- ---------------------------------------------------------------------
-- 5. One technician, one activity at a time (D-10)
-- ---------------------------------------------------------------------
CREATE INDEX ix_activity_technician ON activity_interval (technician_id, end_ts) WHERE technician_id IS NOT NULL;
CREATE TRIGGER trg_activity_technician_free BEFORE INSERT ON activity_interval
WHEN NEW.technician_id IS NOT NULL AND EXISTS (
    SELECT 1 FROM activity_interval a
    JOIN stop_episode e ON e.episode_id = a.episode_id
    WHERE a.technician_id = NEW.technician_id
      AND a.end_ts > NEW.start_ts AND a.start_ts < NEW.end_ts
      AND e.scenario_id = (SELECT scenario_id FROM stop_episode WHERE episode_id = NEW.episode_id))
BEGIN SELECT RAISE(ABORT, 'activity_interval: technician is already busy at that time in this scenario'); END;

-- ---------------------------------------------------------------------
-- 6. Products per plant (D-13)
--    Case brief: every series is ASSEMBLED at exactly one plant
--    (product_series.assembly_plant_id). The simulation's operation codes
--    now say what kind of work they are, and product_operation says where
--    each may run. A trigger enforces the case rule: series work runs only
--    at the series' assembly plant, except southern fit-out, which needs a
--    plant_supply link from the assembly plant (the 3->5 and 4->5 flows
--    the case brief marks as inferred).
-- ---------------------------------------------------------------------
ALTER TABLE product ADD COLUMN operation_kind TEXT
    CHECK (operation_kind IS NULL OR operation_kind IN
           ('component_machining', 'component_test', 'sub_assembly', 'final_assembly', 'end_of_line_test', 'fit_out'));

UPDATE product SET operation_kind = 'component_machining' WHERE product_code IN ('GBX-HOUSING', 'DRV-SHAFT');
UPDATE product SET operation_kind = 'component_test'      WHERE product_code = 'TEST-GBX';
UPDATE product SET operation_kind = 'sub_assembly'        WHERE product_code = 'ASM-HEADER';
UPDATE product SET operation_kind = 'final_assembly'      WHERE product_code IN ('LINE-RST', 'LINE-RSD', 'LINE-RSC');
UPDATE product SET name = 'RS-C header line cycle'        WHERE product_code = 'LINE-RSC';
-- TEST-UNIT, ASM-PRESS and LINE-FIT had no series (ambiguous where they
-- belong); they stay as rows for traceability of v1.0 scenarios but are no
-- longer produced (operation_kind NULL, no product_operation row).
INSERT INTO product (product_code, name, series_code, operation_kind) VALUES
 ('MET-PART',  'Seed-metering component (machined)',   'PARTS', 'component_machining'),
 ('TEST-RST',  'RS-T transplanter end-of-line test',   'RS-T',  'end_of_line_test'),
 ('TEST-RSD',  'RS-D grain drill end-of-line test',    'RS-D',  'end_of_line_test'),
 ('TEST-RSC',  'RS-C header end-of-line test',         'RS-C',  'end_of_line_test'),
 ('ASM-RST',   'RS-T hydraulic sub-assembly',          'RS-T',  'sub_assembly'),
 ('ASM-RSD',   'RS-D press-fit sub-assembly',          'RS-D',  'sub_assembly'),
 ('ASM-RSH',   'RS-H8 combine hydraulic sub-assembly', 'RS-H',  'sub_assembly'),
 ('LINE-RSH',  'RS-H8 combine line cycle',             'RS-H',  'final_assembly'),
 ('FIT-RSD',   'RS-D southern fit-out cycle',          'RS-D',  'fit_out'),
 ('FIT-RSC',   'RS-C southern fit-out cycle',          'RS-C',  'fit_out');

CREATE TABLE product_operation (
    product_code TEXT    NOT NULL REFERENCES product (product_code) ON DELETE RESTRICT,
    plant_id     INTEGER NOT NULL,
    source_model TEXT    NOT NULL,
    provenance   TEXT    NOT NULL DEFAULT 'configured' REFERENCES data_provenance (code) CHECK (provenance = 'configured'),
    PRIMARY KEY (product_code, plant_id, source_model),
    -- the plant must host that machine type (same rule as machine)
    FOREIGN KEY (source_model, plant_id) REFERENCES plant_machine_type (source_model, plant_id) ON DELETE RESTRICT
);
CREATE TRIGGER trg_product_operation_plant BEFORE INSERT ON product_operation
WHEN NOT EXISTS (
    SELECT 1 FROM product p JOIN product_series s ON s.series_code = p.series_code
    WHERE p.product_code = NEW.product_code AND p.operation_kind IS NOT NULL
      AND ((p.operation_kind <> 'fit_out' AND s.assembly_plant_id = NEW.plant_id)
        OR (p.operation_kind = 'fit_out' AND EXISTS (
              SELECT 1 FROM plant_supply ps
              WHERE ps.supplier_plant_id = s.assembly_plant_id AND ps.receiver_plant_id = NEW.plant_id))))
BEGIN SELECT RAISE(ABORT, 'product_operation: series work runs only at its assembly plant (fit-out needs a supply link)'); END;

INSERT INTO product_operation (product_code, plant_id, source_model) VALUES
 -- Plant 2 Gütersloh: component machining and gearbox tests (PARTS, assembled at plant 2)
 ('GBX-HOUSING', 2, 'model1'), ('DRV-SHAFT', 2, 'model1'), ('MET-PART', 2, 'model1'),
 ('TEST-GBX',    2, 'model2'),
 -- Plant 1 Düsseldorf: RS-T
 ('TEST-RST', 1, 'model2'), ('ASM-RST', 1, 'model3'), ('LINE-RST', 1, 'model4'),
 -- Plant 3 Bielefeld: RS-D
 ('TEST-RSD', 3, 'model2'), ('ASM-RSD', 3, 'model3'), ('LINE-RSD', 3, 'model4'),
 -- Plant 4 Cologne: RS-C headers and the RS-H8 combine
 ('TEST-RSC', 4, 'model2'), ('ASM-HEADER', 4, 'model3'), ('ASM-RSH', 4, 'model3'),
 ('LINE-RSC', 4, 'model4'), ('LINE-RSH', 4, 'model4'),
 -- Plant 5 Frankfurt: southern fit-out of drills and headers (inferred flows)
 ('FIT-RSD', 5, 'model4'), ('FIT-RSC', 5, 'model4');
