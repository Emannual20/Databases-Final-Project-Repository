-- =====================================================================
-- MachineX | queries.sql
-- Owner: Person 4 (Query and performance owner)
--
-- The named queries behind the use cases in docs/charter.md.
-- Every value from a user is a bound parameter (:name). Nothing is ever
-- pasted into the SQL string (must-have 4).
--
-- Format: each query starts with a line "-- name: <query_name>" followed
-- by "-- title:" and "-- params:" lines. serve.py reads this file and turns
-- every query into a Datasette canned query, so this file is the single
-- source of truth for the interface too.
--
-- Time: the data is from 2015, so queries never use 'now'. They take
-- :as_of in the form 'YYYY-MM-DD HH:MM:SS'.
-- Demo moment: as_of = '2015-03-31 06:00:00' (a Tuesday). Q1 puts
-- Machining Centre 3 in Gütersloh at the top of all 100 machines
-- (3 errors in 24 h, vibration +31.9 %). The next morning, 2015-04-01
-- 06:00, its components comp2 and comp4 fail. This is Tom's story.
-- =====================================================================


-- name: q1_morning_risk_list
-- title: Q1 Which machines need a technician first? (morning risk list)
-- params: as_of, plant
-- The headline query. For every machine without an open work order:
-- errors in the last 24 h, vibration in the last 24 h compared with the
-- 7 days before, and days since its last maintenance. Ranked so the
-- riskiest machines come first. plant = a city name, or empty for all plants.
WITH win AS (
    SELECT datetime(:as_of)               AS t_now,
           datetime(:as_of, '-24 hours')  AS t_24h,
           datetime(:as_of, '-8 days')    AS t_8d
),
recent AS (
    SELECT t.machine_id, AVG(t.vibration) AS vib_24h
    FROM telemetry t, win
    WHERE t.ts > win.t_24h AND t.ts <= win.t_now
    GROUP BY t.machine_id
),
baseline AS (
    SELECT t.machine_id, AVG(t.vibration) AS vib_7d
    FROM telemetry t, win
    WHERE t.ts > win.t_8d AND t.ts <= win.t_24h
    GROUP BY t.machine_id
),
errs AS (
    SELECT e.machine_id, COUNT(*) AS errors_24h
    FROM error_event e, win
    WHERE e.ts > win.t_24h AND e.ts <= win.t_now
    GROUP BY e.machine_id
),
last_maint AS (
    SELECT me.machine_id, MAX(me.ts) AS last_ts
    FROM maintenance_event me, win
    WHERE me.ts <= win.t_now
    GROUP BY me.machine_id
)
SELECT p.city                                              AS plant,
       m.machine_name,
       mt.name                                             AS machine_type,
       m.machine_id,
       COALESCE(errs.errors_24h, 0)                        AS errors_24h,
       ROUND(100.0 * (r.vib_24h - b.vib_7d) / b.vib_7d, 1) AS vibration_change_pct,
       CAST(julianday(win.t_now) - julianday(lm.last_ts) AS INTEGER) AS days_since_maintenance
FROM machine m
JOIN plant p         ON p.plant_id = m.plant_id
JOIN machine_type mt ON mt.source_model = m.model
CROSS JOIN win
JOIN recent r        ON r.machine_id = m.machine_id
LEFT JOIN baseline b ON b.machine_id = m.machine_id
LEFT JOIN errs       ON errs.machine_id = m.machine_id
LEFT JOIN last_maint lm ON lm.machine_id = m.machine_id
WHERE (:plant = '' OR p.city = :plant)
  AND NOT EXISTS (SELECT 1 FROM work_order w
                  WHERE w.machine_id = m.machine_id
                    AND w.status NOT IN ('done', 'closed'))
ORDER BY errors_24h DESC, vibration_change_pct DESC
LIMIT 10;


-- name: q2_machine_history
-- title: Q2 What happened on this machine in the last 7 days?
-- params: machine_id, as_of
-- What a technician checks before driving to the machine: readings,
-- errors, failures, maintenance and work orders, newest first.
SELECT 'reading' AS kind, ts,
       printf('volt %.1f | rotate %.1f | pressure %.1f | vibration %.1f',
              volt, rotate, pressure, vibration) AS detail
FROM telemetry
WHERE machine_id = :machine_id
  AND ts > datetime(:as_of, '-7 days') AND ts <= datetime(:as_of)
UNION ALL
SELECT 'error', ts, error_code
FROM error_event
WHERE machine_id = :machine_id
  AND ts > datetime(:as_of, '-7 days') AND ts <= datetime(:as_of)
UNION ALL
SELECT 'failure', ts, 'failed: ' || component_code
FROM failure_event
WHERE machine_id = :machine_id
  AND ts > datetime(:as_of, '-7 days') AND ts <= datetime(:as_of)
UNION ALL
SELECT 'maintenance', ts, 'replaced: ' || component_code
FROM maintenance_event
WHERE machine_id = :machine_id
  AND ts > datetime(:as_of, '-7 days') AND ts <= datetime(:as_of)
UNION ALL
SELECT 'work order', requested_ts, status || ': ' || title
FROM work_order
WHERE machine_id = :machine_id
  AND requested_ts > datetime(:as_of, '-7 days') AND requested_ts <= datetime(:as_of)
ORDER BY ts DESC;


-- name: q3_component_overdue
-- title: Q3 Which components have gone longest without replacement?
-- params: as_of, plant
-- Supports planning preventive replacements. plant = city name or empty.
SELECT p.city AS plant,
       m.machine_name,
       c.component_code,
       MAX(me.ts) AS last_replaced,
       CAST(julianday(datetime(:as_of)) - julianday(MAX(me.ts)) AS INTEGER) AS days_since_replacement
FROM machine m
JOIN plant p      ON p.plant_id = m.plant_id
CROSS JOIN component c
LEFT JOIN maintenance_event me
       ON me.machine_id = m.machine_id
      AND me.component_code = c.component_code
      AND me.ts <= datetime(:as_of)
WHERE (:plant = '' OR p.city = :plant)
GROUP BY m.machine_id, c.component_code
ORDER BY days_since_replacement IS NOT NULL, days_since_replacement DESC
LIMIT 20;


-- name: q4_errors_before_failure
-- title: Q4 Which error codes appear in the 24 hours before a failure?
-- params:
-- Tells the team which errors deserve an alert rule.
SELECT f.component_code AS failed_component,
       e.error_code,
       COUNT(*)         AS times_seen_before_failure
FROM failure_event f
JOIN error_event e
  ON e.machine_id = f.machine_id
 AND e.ts >= datetime(f.ts, '-24 hours')
 AND e.ts <  f.ts
GROUP BY f.component_code, e.error_code
ORDER BY times_seen_before_failure DESC;


-- name: q5_open_work_orders_aging
-- title: Q5 Which open work orders are older than 48 hours?
-- params: as_of
-- What the maintenance coordinator escalates.
SELECT w.work_order_id,
       p.city AS plant,
       m.machine_name,
       w.status,
       w.title,
       t.full_name AS technician,
       ROUND((julianday(datetime(:as_of)) - julianday(w.requested_ts)) * 24, 1) AS hours_open
FROM work_order w
JOIN machine m ON m.machine_id = w.machine_id
JOIN plant p   ON p.plant_id = m.plant_id
LEFT JOIN technician t ON t.technician_id = w.technician_id
WHERE w.status NOT IN ('done', 'closed')
  AND w.requested_ts <= datetime(:as_of, '-48 hours')
ORDER BY hours_open DESC;


-- name: q6_technician_workload
-- title: Q6 How many open work orders does each technician have?
-- params:
-- Who gets the next job. Home plant and the plants each technician covers.
SELECT t.full_name AS technician,
       t.specialty,
       (SELECT p.city FROM technician_assignment a JOIN plant p ON p.plant_id = a.plant_id
         WHERE a.technician_id = t.technician_id AND a.is_home_plant = 1) AS home_plant,
       (SELECT group_concat(city, ', ') FROM
          (SELECT p.city FROM technician_assignment a JOIN plant p ON p.plant_id = a.plant_id
            WHERE a.technician_id = t.technician_id ORDER BY p.plant_id)) AS covers,
       (SELECT COUNT(*) FROM work_order w
         WHERE w.technician_id = t.technician_id
           AND w.status NOT IN ('done', 'closed')) AS open_work_orders
FROM technician t
WHERE t.is_active = 1
ORDER BY open_work_orders DESC, t.full_name;


-- name: q7_technicians_for_machine
-- title: Q7 Which technicians cover this machine's plant?
-- params: machine_id
-- Routing: a ticket goes to a technician assigned to the machine's plant.
SELECT m.machine_name,
       p.city AS plant,
       t.full_name AS technician,
       t.specialty,
       CASE a.is_home_plant WHEN 1 THEN 'home plant' ELSE 'covers' END AS assignment
FROM machine m
JOIN plant p ON p.plant_id = m.plant_id
JOIN technician_assignment a ON a.plant_id = m.plant_id
JOIN technician t ON t.technician_id = a.technician_id AND t.is_active = 1
WHERE m.machine_id = :machine_id
ORDER BY a.is_home_plant DESC, t.full_name;


-- name: q8_supply_impact
-- title: Q8 If this plant stops, which plants and products are affected?
-- params: plant
-- Why a stop in Gütersloh reaches Düsseldorf a week later (case brief example).
SELECT s.city   AS stopped_plant,
       r.city   AS affected_plant,
       ps.goods,
       (SELECT group_concat(series_code, ', ') FROM product_series
         WHERE assembly_plant_id = r.plant_id) AS products_built_there
FROM plant_supply ps
JOIN plant s ON s.plant_id = ps.supplier_plant_id
JOIN plant r ON r.plant_id = ps.receiver_plant_id
WHERE s.city = :plant
ORDER BY r.plant_id;


-- name: q9_plant_overview
-- title: Q9 What does MachineX monitor at each plant?
-- params:
SELECT p.plant_id,
       p.city AS plant,
       p.state,
       mt.name AS machine_type,
       COUNT(m.machine_id) AS machines
FROM plant p
JOIN machine m       ON m.plant_id = p.plant_id
JOIN machine_type mt ON mt.source_model = m.model
GROUP BY p.plant_id, mt.machine_type_id
ORDER BY p.plant_id, mt.machine_type_id;


-- name: q10_quarantine_report
-- title: Q10 Which source rows were rejected, and why?
-- params:
-- Reliability evidence: bad rows are kept and explained, not silently lost.
SELECT source_file, reason, COUNT(*) AS rows_rejected, MIN(line_no) AS first_line
FROM quarantine
GROUP BY source_file, reason
ORDER BY rows_rejected DESC;
