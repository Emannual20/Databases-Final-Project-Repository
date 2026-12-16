-- =====================================================================
-- MachineX | migrations/007_alert_evaluation_mode.sql | schema version 7
-- Extended MachineX application: LOCAL PROPOSAL for group review
-- (alert-system coexistence; not part of the group's schema.sql).
--
-- PROBLEM. Two alert systems share alert_rule:
--   * Person 5's trigger trg_telemetry_check_alert_rules (T-15, Aron) checks
--     EVERY active rule against each inserted telemetry reading;
--   * the daily check-in (UI/backend/predictive.py, Rayan) checks the
--     baseline_deviation rules against the 24-hour average at 06:00.
-- The extended application adds the check-in's VOLT_DRIFT, ROTATE_DROP and
-- PRESSURE_DRIFT to alert_rule (industrial/rules.py), so the trigger also
-- applied those 24-hour-average rules to single readings.
--
-- CHANGE. One column says which evaluator applies a rule:
--   'reading'        the trigger, on each inserted reading (Person 5)
--   'daily_average'  the daily check-in, 24 h average vs 7-day baseline (Rayan)
--   'both'           both evaluators, each with its own calculation. This is
--                    the default, so a rule inserted by code that does not
--                    know the column behaves exactly as before 007.
-- Classification below: absolute_threshold rules -> 'reading';
-- predictive.DEFAULT_RULES codes -> 'daily_average'; VIB_BASELINE_30 and any
-- other team baseline rule stay 'both' (T-15 evaluates it per reading by
-- design; the T-13 decision of 6 Dec, commit 9df9eda, made it the
-- check-in's vibration rule). No threshold, rule_type, operator or
-- is_active value is changed, and no row is added or deleted.
--
-- The trigger below is Person 5's trigger from schema.sql, VERBATIM, plus
-- ONE line marked "007". migrate.py replaces the installed trigger only if
-- it is identical to schema.sql's; it never installs one where none exists.
-- Undo: python UI/backend/industrial/migrate.py --db <database> --v7-rollback
-- (restores schema.sql's trigger, drops the column, user_version 6).
--
-- Run by UI/backend/industrial/migrate.py --v7, never by hand.
-- =====================================================================

ALTER TABLE alert_rule ADD COLUMN evaluation_mode TEXT NOT NULL DEFAULT 'both'
    CHECK (evaluation_mode IN ('reading', 'daily_average', 'both'));

UPDATE alert_rule SET evaluation_mode = 'reading'
 WHERE rule_type = 'absolute_threshold';

UPDATE alert_rule SET evaluation_mode = 'daily_average'
 WHERE rule_code IN ('VOLT_DRIFT', 'ROTATE_DROP', 'PRESSURE_DRIFT', 'VIBRATION_DRIFT');

-- Person 5's trigger (schema.sql, T-15) with the 007 line.
CREATE TRIGGER trg_telemetry_check_alert_rules
AFTER INSERT ON telemetry
BEGIN
    INSERT OR IGNORE INTO alert (
        machine_id,
        alert_rule_id,
        telemetry_id,
        triggered_ts,
        observed_value,
        message,
        status
    )
    SELECT
        r.machine_id,
        r.alert_rule_id,
        r.telemetry_id,
        r.triggered_ts,
        r.observed_val,
        printf(
            '%s: %s %.2f %s %.2f (rule %s)',
            r.description,
            r.metric,
            r.observed_val,
            r.operator,
            r.threshold,
            r.rule_code
        ),
        'open'
    FROM (
        SELECT
            NEW.machine_id   AS machine_id,
            ar.alert_rule_id AS alert_rule_id,
            NEW.telemetry_id AS telemetry_id,
            NEW.ts           AS triggered_ts,
            ar.description   AS description,
            ar.metric        AS metric,
            ar.operator      AS operator,
            ar.threshold     AS threshold,
            ar.rule_code     AS rule_code,
            CASE ar.rule_type
                WHEN 'absolute_threshold' THEN
                    CASE ar.metric
                        WHEN 'volt'      THEN NEW.volt
                        WHEN 'rotate'    THEN NEW.rotate
                        WHEN 'pressure'  THEN NEW.pressure
                        WHEN 'vibration' THEN NEW.vibration
                    END
                WHEN 'baseline_deviation' THEN
                    (
                        SELECT
                            CASE
                                WHEN AVG(
                                    CASE ar.metric
                                        WHEN 'volt'      THEN t.volt
                                        WHEN 'rotate'    THEN t.rotate
                                        WHEN 'pressure'  THEN t.pressure
                                        WHEN 'vibration' THEN t.vibration
                                    END
                                ) IS NULL
                                OR AVG(
                                    CASE ar.metric
                                        WHEN 'volt'      THEN t.volt
                                        WHEN 'rotate'    THEN t.rotate
                                        WHEN 'pressure'  THEN t.pressure
                                        WHEN 'vibration' THEN t.vibration
                                    END
                                ) = 0 THEN NULL
                                ELSE 100.0 * (
                                    (CASE ar.metric
                                        WHEN 'volt'      THEN NEW.volt
                                        WHEN 'rotate'    THEN NEW.rotate
                                        WHEN 'pressure'  THEN NEW.pressure
                                        WHEN 'vibration' THEN NEW.vibration
                                    END)
                                    - AVG(
                                        CASE ar.metric
                                            WHEN 'volt'      THEN t.volt
                                            WHEN 'rotate'    THEN t.rotate
                                            WHEN 'pressure'  THEN t.pressure
                                            WHEN 'vibration' THEN t.vibration
                                        END
                                    )
                                ) / AVG(
                                    CASE ar.metric
                                        WHEN 'volt'      THEN t.volt
                                        WHEN 'rotate'    THEN t.rotate
                                        WHEN 'pressure'  THEN t.pressure
                                        WHEN 'vibration' THEN t.vibration
                                    END
                                )
                            END
                        FROM telemetry t
                        WHERE t.machine_id = NEW.machine_id
                          AND t.ts >= datetime(NEW.ts, '-7 days')
                          AND t.ts <  NEW.ts
                    )
            END AS observed_val
        FROM alert_rule ar
        WHERE ar.is_active = 1
          AND ar.evaluation_mode IN ('reading', 'both')   -- 007: only rules meant for single readings
    ) r
    WHERE r.observed_val IS NOT NULL
      AND (
          (r.operator = '>'  AND r.observed_val >  r.threshold) OR
          (r.operator = '>=' AND r.observed_val >= r.threshold) OR
          (r.operator = '<'  AND r.observed_val <  r.threshold) OR
          (r.operator = '<=' AND r.observed_val <= r.threshold)
      );
END;
