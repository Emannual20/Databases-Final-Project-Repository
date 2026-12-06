-- =====================================================================
-- MachineX | seed.sql
-- Fictional RICE & SHINE maintenance staff (demo data, not from the CSVs).
-- ingest.py runs this once, right after schema.sql, on a new database.
--
-- Story facts behind it (docs/case-brief.md):
--   * Tom is one of only two technicians covering Plant 2 Gütersloh,
--     and his route also takes him to Bielefeld.
--   * Each plant has its own maintenance staff; specialists are shared
--     across the four NRW plants. Frankfurt has its own technician.
-- =====================================================================

INSERT INTO technician (technician_id, full_name, specialty) VALUES
    (1, 'Tom Brown',  'Mechanical'),
    (2, 'Murat Yilmaz',   'Electrical'),
    (3, 'Anna Schulte',   'Hydraulics'),
    (4, 'Lukas Meyer',    'Mechanical'),
    (5, 'Elif Demir',     'Hydraulics'),
    (6, 'Thomas Huber',   'Mechanical'),
    (7, 'Petra Lange',    'Vibration analysis');

-- (technician_id, plant_id, is_home_plant)
-- Plants: 1 Düsseldorf, 2 Gütersloh, 3 Bielefeld, 4 Cologne, 5 Frankfurt
INSERT INTO technician_assignment (technician_id, plant_id, is_home_plant) VALUES
    (1, 2, 1), (1, 3, 0),                       -- Tom: Gütersloh, also Bielefeld
    (2, 2, 1),                                  -- Murat: Gütersloh
    (3, 1, 1),                                  -- Anna: Düsseldorf
    (4, 3, 1), (4, 4, 0),                       -- Lukas: Bielefeld, also Cologne
    (5, 4, 1), (5, 1, 0),                       -- Elif: Cologne, also Düsseldorf
    (6, 5, 1),                                  -- Thomas: Frankfurt
    (7, 1, 1), (7, 2, 0), (7, 3, 0), (7, 4, 0); -- Petra: NRW specialist, all four NRW plants

-- Default active alert rules (T-13 / T-15, Person 5)
-- Stored as data so planners can adjust thresholds or toggle is_active without changing code.
INSERT INTO alert_rule (alert_rule_id, rule_code, description, rule_type, metric, operator, threshold, severity, is_active) VALUES
    (1, 'VIB_HIGH_ABS',      'Vibration exceeded critical ceiling',         'absolute_threshold', 'vibration', '>',  55.0, 'critical', 1),
    (2, 'VOLT_HIGH_ABS',     'Supply voltage exceeded safe upper limit',    'absolute_threshold', 'volt',      '>', 220.0, 'warning',  1),
    (3, 'PRESSURE_LOW_ABS',  'Hydraulic/line pressure dropped below floor', 'absolute_threshold', 'pressure',  '<',  65.0, 'warning',  1),
    (4, 'VIB_BASELINE_30',   'Vibration +30% above 7-day machine baseline', 'baseline_deviation', 'vibration', '>',  30.0, 'critical', 1);
