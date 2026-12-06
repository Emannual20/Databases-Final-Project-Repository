-- =====================================================================
-- MachineX | work_orders.sql
-- Owner: Person 7 (Interface owner), backlog items T-18 and T-27
--
-- The SQL behind the work-order pages in the browser. Same format as
-- queries.sql ("-- name:", "-- title:", "-- params:"). serve.py turns the
-- read statements (wo1 to wo3) into Datasette forms like Q1 to Q10; the
-- write statements (wo_create, wo_set_*) are run by the work-order pages
-- in plugins/machinex_interface.py, only for a signed-in user, always
-- with bound parameters (:name). No value from a form is ever pasted
-- into the SQL text.
--
-- The database stays the authority:
--   * Person 5's trigger trg_work_order_status_transitions decides which
--     status changes are legal. Nothing here repeats that list.
--   * The CHECK constraints on work_order (Person 1) decide which fields a
--     status needs (a technician once planned, a note and completed_ts when
--     done, closed_ts when closed, timestamps that never run backwards).
--   * Q7 decides who may be assigned: wo_technician_covers is Q7's join.
-- =====================================================================


-- name: wo1_work_orders
-- title: WO1 Work orders, newest first
-- params: status
-- status = one of requested, planned, in_progress, waiting_parts, done,
-- closed, or empty for all work orders.
SELECT w.work_order_id,
       p.city          AS plant,
       m.machine_name,
       w.machine_id,
       w.status,
       w.title,
       t.full_name     AS technician,
       w.requested_ts,
       w.planned_ts,
       w.started_ts,
       w.completed_ts,
       w.closed_ts
FROM work_order w
JOIN machine m ON m.machine_id = w.machine_id
JOIN plant p   ON p.plant_id = m.plant_id
LEFT JOIN technician t ON t.technician_id = w.technician_id
WHERE (:status = '' OR w.status = :status)
ORDER BY w.work_order_id DESC;


-- name: wo2_work_order
-- title: WO2 One work order with its machine, plant and technician
-- params: work_order_id
SELECT w.work_order_id,
       w.status,
       w.title,
       w.description,
       w.request_source,
       w.alert_id,
       w.machine_id,
       m.machine_name,
       mt.name         AS machine_type,
       p.plant_id,
       p.city          AS plant,
       w.technician_id,
       t.full_name     AS technician,
       t.specialty     AS technician_specialty,
       w.requested_ts,
       w.planned_ts,
       w.started_ts,
       w.completed_ts,
       w.closed_ts,
       w.technician_note
FROM work_order w
JOIN machine m       ON m.machine_id = w.machine_id
JOIN plant p         ON p.plant_id = m.plant_id
JOIN machine_type mt ON mt.source_model = m.model
LEFT JOIN technician t ON t.technician_id = w.technician_id
WHERE w.work_order_id = :work_order_id;


-- name: wo3_eligible_technicians
-- title: WO3 Technicians who may be assigned to this machine (Q7 with ids)
-- params: machine_id
-- Exactly Q7's joins and filter (technician_assignment on the machine's
-- plant, active technicians only), plus technician_id so the form can
-- submit it. tests/test_interface.py checks that WO3 and Q7 list the same
-- technicians for every machine.
SELECT t.technician_id,
       t.full_name AS technician,
       t.specialty,
       p.city      AS plant,
       CASE a.is_home_plant WHEN 1 THEN 'home plant' ELSE 'covers' END AS assignment
FROM machine m
JOIN plant p ON p.plant_id = m.plant_id
JOIN technician_assignment a ON a.plant_id = m.plant_id
JOIN technician t ON t.technician_id = a.technician_id AND t.is_active = 1
WHERE m.machine_id = :machine_id
ORDER BY a.is_home_plant DESC, t.full_name;


-- name: wo_technician_covers
-- title: Does this technician cover this machine's plant? (Q7 rule, used before every assignment)
-- params: machine_id, technician_id
SELECT COUNT(*) AS covers
FROM machine m
JOIN technician_assignment a ON a.plant_id = m.plant_id
JOIN technician t ON t.technician_id = a.technician_id AND t.is_active = 1
WHERE m.machine_id = :machine_id
  AND t.technician_id = :technician_id;


-- name: wo_machine_alerts
-- title: Alerts of one machine that a work order can be raised from
-- params: machine_id
SELECT a.alert_id, a.triggered_ts, a.status, a.message
FROM alert a
WHERE a.machine_id = :machine_id
ORDER BY a.triggered_ts DESC
LIMIT 50;


-- name: wo_create
-- title: Create a work order (status requested)
-- params: machine_id, alert_id, request_source, title, description, technician_id, requested_ts
-- A new work order always starts as 'requested': the status trigger only
-- guards UPDATEs, so starting anywhere else would skip the workflow.
INSERT INTO work_order (machine_id, alert_id, request_source, title, description,
                        technician_id, status, requested_ts)
VALUES (:machine_id, :alert_id, :request_source, :title, :description,
        :technician_id, 'requested', :requested_ts);


-- name: wo_set_planned
-- title: Move to planned and assign the technician
-- params: work_order_id, technician_id, event_ts
UPDATE work_order
SET status = 'planned', technician_id = :technician_id, planned_ts = :event_ts
WHERE work_order_id = :work_order_id;


-- name: wo_set_in_progress
-- title: Move to in_progress (the first start time is kept)
-- params: work_order_id, event_ts
UPDATE work_order
SET status = 'in_progress', started_ts = COALESCE(started_ts, :event_ts)
WHERE work_order_id = :work_order_id;


-- name: wo_set_waiting_parts
-- title: Move to waiting_parts
-- params: work_order_id
UPDATE work_order
SET status = 'waiting_parts'
WHERE work_order_id = :work_order_id;


-- name: wo_set_done
-- title: Move to done with the technician's note
-- params: work_order_id, event_ts, technician_note
UPDATE work_order
SET status = 'done', completed_ts = :event_ts, technician_note = :technician_note
WHERE work_order_id = :work_order_id;


-- name: wo_set_closed
-- title: Move to closed
-- params: work_order_id, event_ts
UPDATE work_order
SET status = 'closed', closed_ts = :event_ts
WHERE work_order_id = :work_order_id;


-- name: wo_set_status_only
-- title: Change only the status (used for statuses the database is expected to refuse)
-- params: work_order_id, status
UPDATE work_order
SET status = :status
WHERE work_order_id = :work_order_id;
