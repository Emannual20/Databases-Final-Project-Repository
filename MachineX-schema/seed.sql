-- =====================================================================
-- MachineX | seed.sql
-- Fictional RICE & SHINE maintenance staff (demo data, not from the CSVs).
-- ingest.py runs this once, right after schema.sql, on a new database.
--
-- Story facts behind it (docs/case-brief.md):
--   * Stefan is one of only two technicians covering Plant 2 Warendorf,
--     and his route also takes him to Beckum.
--   * Each plant has its own maintenance staff; specialists are shared
--     across the four NRW plants. Lauingen has its own technician.
-- =====================================================================

INSERT INTO technician (technician_id, full_name, specialty) VALUES
    (1, 'Stefan Wagner',  'Mechanical'),
    (2, 'Murat Yilmaz',   'Electrical'),
    (3, 'Anna Schulte',   'Hydraulics'),
    (4, 'Lukas Meyer',    'Mechanical'),
    (5, 'Elif Demir',     'Hydraulics'),
    (6, 'Thomas Huber',   'Mechanical'),
    (7, 'Petra Lange',    'Vibration analysis');

-- (technician_id, plant_id, is_home_plant)
-- Plants: 1 Ahlen, 2 Warendorf, 3 Beckum, 4 Soest, 5 Lauingen
INSERT INTO technician_assignment (technician_id, plant_id, is_home_plant) VALUES
    (1, 2, 1), (1, 3, 0),                       -- Stefan: Warendorf, also Beckum
    (2, 2, 1),                                  -- Murat: Warendorf
    (3, 1, 1),                                  -- Anna: Ahlen
    (4, 3, 1), (4, 4, 0),                       -- Lukas: Beckum, also Soest
    (5, 4, 1), (5, 1, 0),                       -- Elif: Soest, also Ahlen
    (6, 5, 1),                                  -- Thomas: Lauingen
    (7, 1, 1), (7, 2, 0), (7, 3, 0), (7, 4, 0); -- Petra: NRW specialist, all four NRW plants
