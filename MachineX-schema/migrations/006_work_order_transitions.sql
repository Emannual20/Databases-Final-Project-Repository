-- =====================================================================
-- MachineX | migrations/006_work_order_transitions.sql | schema version 6
-- Extended MachineX application (branch feature/industrial-intelligence-aligned)
--
-- PURPOSE. Install Person 5's work-order status-transition trigger (backlog
-- T-14) in the extended application's database, so its work-order view is
-- governed by exactly the same rule as the group's Datasette interface.
--
-- SOURCE. The trigger below is copied VERBATIM from schema.sql on the group
-- branch P5-Integrity-and-Automation (commit ea60662, 4 Dec 2026), also the
-- base of feature/p7-interface-work-orders. It is not edited here. If Person
-- 5 changes it, this migration must be regenerated from their schema.sql.
--
-- What changes: one trigger on work_order. No table, column, row or other
-- trigger changes. The trigger guards UPDATE OF status only, so existing
-- rows are not touched. Person 5's alert_rule seeds and telemetry alert
-- trigger (T-13, T-15) are NOT installed here: the extended application has
-- its own alert_rule rows and alert pipeline, and aligning the two is a
-- pending group decision.
--
-- Run by UI/backend/industrial/migrate.py --v6, never by hand.
-- =====================================================================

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
