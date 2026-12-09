-- =====================================================================
-- MachineX migration 008: source-aware duplicate prevention for alerts
-- LOCAL PROPOSAL for the extended application's database (schema v7 -> v8).
-- Not part of the team contract in schema.sql until the group approves it.
-- Apply with: python UI/backend/industrial/migrate.py --db <copy> --v8
-- Undo with:  python UI/backend/industrial/migrate.py --db <copy> --v8-rollback
-- =====================================================================
--
-- Problem
--   Two systems write to the alert table:
--     * the T-15 trigger (Person 5) opens an alert from ONE inserted reading
--       and always stores that reading in alert.telemetry_id;
--     * the daily check-in (predictive.py) opens an alert from the 24-hour
--       average against the 7-day baseline and always stores NULL there.
--   VIB_BASELINE_30 is evaluated by both (T-13 decision B, migration 007:
--   evaluation_mode = 'both'). ux_alert_one_active_per_rule allows only one
--   open/acknowledged alert per (machine, rule) WHATEVER its source, so an
--   active trigger alert blocked the check-in's own finding ("held").
--
-- Change
--   1. The one-active-alert rule becomes one active alert per machine, per
--      rule, PER SOURCE. The source is derived from the existing column:
--      (telemetry_id IS NULL) is 1 for the check-in and 0 for the trigger.
--      The expression is never NULL, so SQLite's "NULLs are distinct" rule
--      for unique indexes cannot let a duplicate through. Duplicates WITHIN
--      a source stay impossible; the trigger's INSERT OR IGNORE still relies
--      on this index exactly as before (the trigger itself is unchanged).
--   2. An alert's source can never change after it is recorded: telemetry_id
--      is frozen by a trigger. (Deleting the reading is already impossible:
--      the composite foreign key is ON DELETE RESTRICT.)
--
-- Unchanged: thresholds, rule types, the T-15 trigger SQL, statuses, the
-- CHECK constraints, every row of every table.
--
-- Rollback: refused while any machine and rule has two active alerts (one
-- per source), because the original index cannot hold them. No row is ever
-- deleted automatically; resolve or dismiss one of the two first (see the
-- migrate.py message and docs/SOURCE-AWARE-ALERT-INTEGRATION-REPORT.md).
-- =====================================================================

DROP INDEX ux_alert_one_active_per_rule;

CREATE UNIQUE INDEX ux_alert_one_active_per_rule_source
    ON alert (machine_id, alert_rule_id, (telemetry_id IS NULL))
    WHERE status IN ('open', 'acknowledged');

CREATE TRIGGER trg_alert_source_is_permanent
BEFORE UPDATE OF telemetry_id ON alert
WHEN NEW.telemetry_id IS NOT OLD.telemetry_id
BEGIN
    SELECT RAISE(ABORT, 'alert source is permanent: telemetry_id cannot change after the alert is recorded');
END;
