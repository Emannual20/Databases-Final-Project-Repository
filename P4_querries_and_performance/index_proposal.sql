-- =====================================================================
-- P4 Index Proposal for schema.sql
-- Purpose: Accelerate time-window filtering and covering reads on
--          telemetry and error_event for Q1 (morning risk list).
-- Measured file-size cost:
--   - Clean sample DB (1,276 telemetry rows): +69,632 bytes
--   - Scaled DB (~877k telemetry rows):      +35.1 MB (+33.5%)
-- =====================================================================

CREATE INDEX IF NOT EXISTS ix_telemetry_ts_machine_vib
    ON telemetry (ts, machine_id, vibration);

CREATE INDEX IF NOT EXISTS ix_error_event_ts_machine
    ON error_event (ts, machine_id);