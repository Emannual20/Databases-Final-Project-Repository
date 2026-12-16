"""
Upgrade of a v6 database that was built before Person 5's T-13 seeds and T-15
trigger (commit 76253f0, 4 Dec): migrate.py --team-alert-rules, then --v7 and
--v8, and the rollback in the opposite order.

The fixture has the shape of such a database: schema.sql without the alert
trigger, seed.sql without its alert_rule rows, the four extension rules that
predictive.ensure_rules writes into an empty alert_rule table (ids 1-4, so the
seed's ids are taken), schema v6, and one historical check-in alert.

    python -m unittest discover -s UI/backend/tests -p test_team_alert_rules.py -v
"""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import predictive  # noqa: E402
import test_alert_coexistence as tac  # noqa: E402  (module import: its classes are not collected twice)
from industrial import migrate  # noqa: E402

SEED_CODES = ["VIB_HIGH_ABS", "VOLT_HIGH_ABS", "PRESSURE_LOW_ABS", "VIB_BASELINE_30"]


def pre_t15_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript((tac.SCHEMA_DIR / "schema.sql").read_text(encoding="utf-8"))
    conn.execute(f"DROP TRIGGER {tac.TRIGGER}")
    seed = (tac.SCHEMA_DIR / "seed.sql").read_text(encoding="utf-8")
    start = seed.index("INSERT INTO alert_rule")
    conn.executescript(seed[:start] + seed[seed.index(";", start) + 1:])
    conn.executemany("INSERT INTO machine VALUES (?, ?, 5, ?, ?)",
                     [(m, model, plant, name) for m, (name, model, plant, _) in tac.SCENARIOS.items()])
    assert predictive.ensure_rules(conn) == 4
    conn.execute("""INSERT INTO alert (machine_id, alert_rule_id, telemetry_id, triggered_ts, observed_value, message, status)
                    SELECT 1, alert_rule_id, NULL, '2015-03-20 06:00:00', 16.2, 'historical check-in finding', 'open'
                    FROM alert_rule WHERE rule_code = 'VIBRATION_DRIFT'""")
    conn.execute("CREATE TABLE schema_migration (version INTEGER PRIMARY KEY, name TEXT NOT NULL, "
                 "checksum TEXT NOT NULL, applied_at TEXT NOT NULL)")
    conn.execute("PRAGMA user_version = 6")
    conn.commit()
    conn.close()


def quiet(*_):
    pass


class TeamAlertRulesUpgrade(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = Path(self.tmp.name) / "pre-t15.db"
        pre_t15_db(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def q(self, sql, *args):
        c = sqlite3.connect(self.db)
        try:
            return c.execute(sql, args).fetchall()
        finally:
            c.close()

    def rules(self):
        return {code: (active, rid) for rid, code, active in self.q("SELECT alert_rule_id, rule_code, is_active FROM alert_rule")}

    def upgrade(self, to=8):
        migrate.migrate_team_alert_rules(self.db, log=quiet)
        if to >= 7:
            migrate.migrate_v7(self.db, log=quiet)
        if to >= 8:
            migrate.migrate_v8(self.db, log=quiet)

    def test_adds_the_seed_rules_and_the_trigger_and_applies_decision_b(self):
        alerts_before = self.q("SELECT * FROM alert ORDER BY alert_id")
        rep = migrate.migrate_team_alert_rules(self.db, log=quiet)
        self.assertEqual(rep["rules_added"], SEED_CODES)
        self.assertEqual(rep["extension_rules_switched_off"], ["VIBRATION_DRIFT"])
        self.assertEqual(rep["tables_changed"], [])
        r = self.rules()
        self.assertEqual({c: r[c][0] for c in SEED_CODES}, dict.fromkeys(SEED_CODES, 1))
        self.assertTrue(all(r[c][1] > 4 for c in SEED_CODES), "seed ids 1-4 were taken; new ids are used")
        self.assertEqual(r["VIBRATION_DRIFT"][0], 0, "switched off, not deleted")
        for code, (op, value) in tac.SEED_THRESHOLDS.items():
            self.assertEqual(self.q("SELECT operator, threshold FROM alert_rule WHERE rule_code = ?", code)[0], (op, value))
        trig = self.q("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?", tac.TRIGGER)[0][0]
        self.assertEqual(migrate._norm(trig), migrate._norm(migrate.team_alert_trigger()))
        self.assertEqual(self.q("SELECT * FROM alert ORDER BY alert_id"), alerts_before, "alert history untouched")
        self.assertEqual(self.q("PRAGMA user_version")[0][0], 6)

    def test_refuses_to_run_twice_after_007_or_on_a_changed_rule(self):
        migrate.migrate_team_alert_rules(self.db, log=quiet)
        with self.assertRaises(SystemExit):
            migrate.migrate_team_alert_rules(self.db, log=quiet)
        migrate.migrate_v7(self.db, log=quiet)
        with self.assertRaises(SystemExit):
            migrate.migrate_team_alert_rules(self.db, log=quiet)
        other = Path(self.tmp.name) / "changed.db"
        pre_t15_db(other)
        c = sqlite3.connect(other)
        c.execute("INSERT INTO alert_rule (rule_code, description, rule_type, metric, operator, threshold, severity) "
                  "VALUES ('VIB_BASELINE_30', 'changed locally', 'baseline_deviation', 'vibration', '>', 25.0, 'critical')")
        c.commit()
        c.close()
        with self.assertRaises(SystemExit) as e:
            migrate.migrate_team_alert_rules(other, log=quiet)
        self.assertIn("other values than seed.sql", str(e.exception))
        self.assertEqual(sqlite3.connect(other).execute("SELECT COUNT(*) FROM sqlite_master WHERE name = ?",
                                                        (tac.TRIGGER,)).fetchone()[0], 0, "nothing was installed")

    def test_upgraded_database_runs_both_systems_independently(self):
        self.upgrade(8)
        tac.load_scenarios(self.db)      # history with the trigger off, then the last 24 h with it on
        trigger = self.q("""SELECT a.machine_id, r.rule_code FROM alert a JOIN alert_rule r USING (alert_rule_id)
                            WHERE a.telemetry_id IS NOT NULL ORDER BY 1, 2""")
        self.assertIn((2, "VOLT_HIGH_ABS"), trigger, "one reading of 235 V opens an immediate alert")
        self.assertNotIn("VOLT_DRIFT", {code for _, code in trigger}, "a daily-average rule never fires per reading")
        self.assertEqual(len(trigger), len(set(trigger)), "no duplicate active trigger alert")
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        trigger_rows = conn.execute("SELECT alert_id, status, closed_ts FROM alert WHERE telemetry_id IS NOT NULL").fetchall()
        predictive.generate(conn, tac.DAY)
        checkin = {(r[0], r[1]) for r in conn.execute("""SELECT a.machine_id, r.rule_code FROM alert a
                   JOIN alert_rule r USING (alert_rule_id) WHERE a.telemetry_id IS NULL AND a.triggered_ts = ?""",
                                                     (tac.ts(tac.MORNING),))}
        self.assertIn((3, "VOLT_DRIFT"), checkin, "the check-in still finds the 24 h drift")
        self.assertEqual(conn.execute("SELECT alert_id, status, closed_ts FROM alert WHERE telemetry_id IS NOT NULL").fetchall(),
                         trigger_rows, "the check-in closes or adopts no trigger alert")
        conn.close()

    def test_full_rollback_restores_the_original_file_contents(self):
        rules_before = self.q("SELECT * FROM alert_rule ORDER BY alert_rule_id")
        schema_before = sorted(self.q("SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"))
        self.upgrade(8)
        migrate.migrate_v8(self.db, log=quiet, rollback=True)
        migrate.migrate_v7(self.db, log=quiet, rollback=True)
        rep = migrate.migrate_team_alert_rules(self.db, log=quiet, rollback=True)
        self.assertEqual(rep["extension_rules_switched_on"], ["VIBRATION_DRIFT"])
        self.assertEqual(self.q("SELECT * FROM alert_rule ORDER BY alert_rule_id"), rules_before)
        self.assertEqual(sorted(self.q("SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")), schema_before)

    def test_rollback_refuses_while_alerts_use_the_team_rules_and_deletes_nothing(self):
        migrate.migrate_team_alert_rules(self.db, log=quiet)
        tac.load_scenarios(self.db)
        n = self.q("SELECT COUNT(*) FROM alert")[0][0]
        with self.assertRaises(SystemExit) as e:
            migrate.migrate_team_alert_rules(self.db, log=quiet, rollback=True)
        self.assertIn("alerts refer to the team rules", str(e.exception))
        self.assertEqual(self.q("SELECT COUNT(*) FROM alert")[0][0], n)
        self.assertEqual(self.q("SELECT COUNT(*) FROM sqlite_master WHERE name = ?", tac.TRIGGER)[0][0], 1)
        with self.assertRaises(SystemExit):     # after 007 the order must be: --v7-rollback first
            m = Path(self.tmp.name) / "v7.db"
            pre_t15_db(m)
            migrate.migrate_team_alert_rules(m, log=quiet)
            migrate.migrate_v7(m, log=quiet)
            migrate.migrate_team_alert_rules(m, log=quiet, rollback=True)


if __name__ == "__main__":
    unittest.main()
