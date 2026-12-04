-- =====================================================================
-- queries.sql | Owner: P4 (Queries & performance)
-- All times are parameters (:as_of), never "now" (data is from 2015).
-- =====================================================================

-- Q1: Morning risk list. Ranks machines by how far vibration has drifted
-- from the machine's OWN normal.
--   current window  : last 24 h        (as_of-24h, as_of]      -> 24 readings
--   baseline window : the 7 days before (as_of-8d, as_of-24h]   -> 168 readings
--   vibration_drift_pct = (current avg / baseline avg - 1) * 100
--   errors_24h      : error_event rows in the current window
-- Parameter: :as_of  e.g. '2015-03-31 06:00:00'
WITH w AS (
    SELECT :as_of                       AS as_of,
           datetime(:as_of, '-1 day')   AS cur_start,
           datetime(:as_of, '-8 days')  AS base_start
),
cur AS (
    SELECT t.machine_id, AVG(t.vibration) AS avg_vib, COUNT(*) AS n
    FROM telemetry t, w
    WHERE t.ts > w.cur_start AND t.ts <= w.as_of
    GROUP BY t.machine_id
),
base AS (
    SELECT t.machine_id, AVG(t.vibration) AS avg_vib, COUNT(*) AS n
    FROM telemetry t, w
    WHERE t.ts > w.base_start AND t.ts <= w.cur_start
    GROUP BY t.machine_id
),
errs AS (
    SELECT e.machine_id, COUNT(*) AS n
    FROM error_event e, w
    WHERE e.ts > w.cur_start AND e.ts <= w.as_of
    GROUP BY e.machine_id
)
SELECT m.machine_id,
       m.machine_name,
       p.city                                        AS plant,
       COALESCE(errs.n, 0)                           AS errors_24h,
       ROUND(cur.avg_vib, 2)                         AS vib_current_avg,
       ROUND(base.avg_vib, 2)                        AS vib_baseline_avg,
       ROUND((cur.avg_vib / base.avg_vib - 1) * 100, 1) AS vibration_drift_pct,
       cur.n                                         AS n_current,
       base.n                                        AS n_baseline
FROM machine m
JOIN plant p        ON p.plant_id = m.plant_id
JOIN cur            ON cur.machine_id  = m.machine_id
JOIN base           ON base.machine_id = m.machine_id
LEFT JOIN errs      ON errs.machine_id = m.machine_id
ORDER BY ABS(cur.avg_vib / base.avg_vib - 1) DESC, errors_24h DESC, m.machine_id;