"""
tests/test_pipeline.py  |  Owners: Person 2 (ingestion), Person 3 (data contract), Person 4 (queries)

Proves that ingest.py loads the source CSVs idempotently, quarantines bad
rows with a reason, places every machine in a RICE & SHINE plant, and that
every query in queries.sql runs. Uses small real-data fixtures in
tests/fixtures/ (4 machines, one of each machine type), so it runs in
seconds and needs no download.

Run from the project root:
    uv run python -m unittest discover -s tests -v
"""
import contextlib
import io
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import ingest  # noqa: E402
from serve import load_queries  # noqa: E402

CLEAN = ROOT / "tests" / "fixtures" / "clean"
DIRTY = ROOT / "tests" / "fixtures" / "dirty"
TABLES = {"machine": "PdM_machines.csv", "telemetry": "PdM_telemetry.csv",
          "error_event": "PdM_errors.csv", "failure_event": "PdM_failures.csv",
          "maintenance_event": "PdM_maint.csv"}
DEMO_AS_OF = "2015-03-31 06:00:00"


def data_rows(path: Path) -> int:
    """Number of data lines in a CSV file (without the header)."""
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines()[1:] if line.strip())


def run_ingest(raw: Path, db: Path, rebuild: bool = True) -> str:
    """Run ingest.main quietly and return what it printed."""
    args = ["--raw", str(raw), "--db", str(db), "--no-download"] + (["--rebuild"] if rebuild else [])
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        ingest.main(args)
    return out.getvalue()


def counts(db: Path) -> dict:
    conn = sqlite3.connect(db)
    try:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in [*TABLES, "quarantine"]}
    finally:
        conn.close()


class PipelineTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.db = self.tmp / "test.db"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class CleanLoadTests(PipelineTestCase):
    def test_every_clean_row_is_loaded(self):
        """each table holds exactly as many rows as its CSV has data lines"""
        run_ingest(CLEAN, self.db)
        c = counts(self.db)
        for table, csv_name in TABLES.items():
            self.assertEqual(c[table], data_rows(CLEAN / csv_name), table)
        self.assertEqual(c["quarantine"], 0)

    def test_second_run_adds_nothing(self):
        """idempotency: running the loader twice gives the same row counts"""
        run_ingest(CLEAN, self.db)
        first = counts(self.db)
        run_ingest(CLEAN, self.db, rebuild=False)
        self.assertEqual(counts(self.db), first)

    def test_foreign_keys_hold_after_load(self):
        """PRAGMA foreign_key_check finds no orphan rows"""
        run_ingest(CLEAN, self.db)
        conn = sqlite3.connect(self.db)
        self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        conn.close()

    def test_seed_staff_loaded_once(self):
        """the seed technicians are created with the schema, not again on a rerun"""
        run_ingest(CLEAN, self.db)
        run_ingest(CLEAN, self.db, rebuild=False)
        conn = sqlite3.connect(self.db)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM technician").fetchone()[0], 7)
        conn.close()


class MachinePlacementTests(PipelineTestCase):
    def placement(self):
        conn = sqlite3.connect(self.db)
        rows = conn.execute("SELECT machine_id, plant_id, machine_name FROM machine "
                            "ORDER BY machine_id").fetchall()
        conn.close()
        return rows

    def test_every_machine_stands_in_a_plant_hosting_its_type(self):
        """each machine's plant hosts its machine type (checked with a join)"""
        run_ingest(CLEAN, self.db)
        conn = sqlite3.connect(self.db)
        bad = conn.execute("""SELECT m.machine_id FROM machine m
                              LEFT JOIN plant_machine_type h
                                ON h.source_model = m.model AND h.plant_id = m.plant_id
                              WHERE h.plant_id IS NULL""").fetchall()
        conn.close()
        self.assertEqual(bad, [])

    def test_placement_is_the_same_on_every_rebuild(self):
        """deterministic rule: two rebuilds give every machine the same plant and name"""
        run_ingest(CLEAN, self.db)
        first = self.placement()
        run_ingest(CLEAN, self.db)
        self.assertEqual(self.placement(), first)

    def test_machining_centre_lands_in_warendorf(self):
        """machine 17 (model1, CNC machining centre) is placed in Plant 2 Gütersloh"""
        run_ingest(CLEAN, self.db)
        rows = {mid: (plant, name) for mid, plant, name in self.placement()}
        self.assertEqual(rows[17][0], 2)
        self.assertTrue(rows[17][1].startswith("Machining Centre"))


class QuarantineTests(PipelineTestCase):
    def test_bad_rows_are_quarantined_with_a_reason(self):
        """the 12 broken rows in the dirty fixture end up in quarantine, the rest loads"""
        run_ingest(DIRTY, self.db)
        c = counts(self.db)
        self.assertEqual(c["quarantine"], 12)
        clean_rows = {t: data_rows(CLEAN / f) for t, f in TABLES.items()}
        for table in TABLES:
            self.assertEqual(c[table], clean_rows[table], table)  # duplicate row skipped too

    def test_quarantine_reasons_are_specific(self):
        """each rejection says what was wrong"""
        run_ingest(DIRTY, self.db)
        conn = sqlite3.connect(self.db)
        reasons = " | ".join(r[0] for r in conn.execute("SELECT reason FROM quarantine"))
        conn.close()
        for expected in ["not a number", ">= 0", "not YYYY-MM-DD HH:MM:SS",
                         "not in PdM_machines.csv", "expected 6 fields", "not a known code",
                         "below 0"]:
            self.assertIn(expected, reasons)

    def test_rerun_does_not_quarantine_twice(self):
        """idempotency holds for the quarantine as well"""
        run_ingest(DIRTY, self.db)
        run_ingest(DIRTY, self.db, rebuild=False)
        self.assertEqual(counts(self.db)["quarantine"], 12)

    def test_database_rejection_is_quarantined(self):
        """a row the contract missed but a CHECK rejects goes to quarantine, the batch survives"""
        run_ingest(CLEAN, self.db)
        conn = ingest.connect(self.db)
        sql = ("INSERT INTO telemetry (ts, machine_id, volt, rotate, pressure, vibration) "
               "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (machine_id, ts) DO NOTHING")
        batch = [(900, ["good"], ("2016-01-01 06:00:00", 17, 1.0, 2.0, 3.0, 4.0)),
                 (901, ["bad"], ("2016-01-01 07:00:00", 17, 1.0, 2.0, 3.0, -9.0))]
        conn.execute("BEGIN")
        ingest.insert_batch(conn, sql, batch, "manual.csv")
        conn.execute("COMMIT")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM telemetry WHERE ts LIKE '2016%'")
                         .fetchone()[0], 1)
        reason = conn.execute("SELECT reason FROM quarantine WHERE source_file = 'manual.csv'")
        self.assertIn("rejected by database", reason.fetchone()[0])
        conn.close()


class FailureHandlingTests(PipelineTestCase):
    def test_missing_file_stops_with_a_clear_message(self):
        """a missing CSV gives a readable message, not a stack trace"""
        raw = self.tmp / "raw"
        shutil.copytree(CLEAN, raw)
        (raw / "PdM_telemetry.csv").unlink()
        with self.assertRaises(SystemExit) as ctx:
            run_ingest(raw, self.db)
        self.assertIn("Missing", str(ctx.exception.code))

    def test_wrong_header_stops_with_a_clear_message(self):
        """a file whose header breaks the contract is refused"""
        raw = self.tmp / "raw"
        shutil.copytree(CLEAN, raw)
        (raw / "PdM_errors.csv").write_text("when,machine,code\n2015-01-01 06:00:00,1,error1\n")
        with self.assertRaises(SystemExit) as ctx:
            run_ingest(raw, self.db)
        self.assertIn("header", str(ctx.exception.code))


class QueryTests(PipelineTestCase):
    PARAMS = {"as_of": DEMO_AS_OF, "plant": "", "machine_id": 17}

    def setUp(self):
        super().setUp()
        run_ingest(CLEAN, self.db)
        self.conn = sqlite3.connect(self.db)
        self.queries = load_queries()

    def tearDown(self):
        self.conn.close()
        super().tearDown()

    def run_query(self, name, **override):
        q = self.queries[name]
        params = {k: override.get(k, self.PARAMS.get(k)) for k in q["params"]}
        return self.conn.execute(q["sql"], params).fetchall()

    def test_every_query_runs(self):
        """all named queries in queries.sql parse and run with their declared parameters"""
        self.assertGreaterEqual(len(self.queries), 10)
        for name in self.queries:
            with self.subTest(query=name):
                self.run_query(name)

    def test_declared_params_match_the_sql(self):
        """every :parameter used in a query is declared on its '-- params:' line"""
        import re
        for name, q in self.queries.items():
            used = set(re.findall(r":(\w+)", q["sql"]))
            self.assertEqual(used, set(q["params"]), name)

    def test_q1_puts_machining_centre_3_first_on_the_demo_morning(self):
        """Q1 at 2015-03-31 06:00: machine 17 leads (3 errors, rising vibration), it fails next day"""
        rows = self.run_query("q1_morning_risk_list")
        self.assertEqual(rows[0][3], 17)
        self.assertEqual(rows[0][4], 3)
        self.assertGreater(rows[0][5], 0)

    def test_q1_plant_filter(self):
        """Q1 filtered to Gütersloh returns only Gütersloh machines"""
        rows = self.run_query("q1_morning_risk_list", plant="Gütersloh")
        self.assertTrue(rows)
        self.assertEqual({r[0] for r in rows}, {"Gütersloh"})

    def test_q1_injection_attempt_returns_nothing(self):
        """a bound parameter treats an injection attempt as a plain (unknown) city name"""
        rows = self.run_query("q1_morning_risk_list", plant="x' OR '1'='1")
        self.assertEqual(rows, [])

    def test_q8_warendorf_stop_affects_three_plants(self):
        """Q8: a stop in Gütersloh reaches Düsseldorf, Bielefeld and Cologne"""
        rows = self.run_query("q8_supply_impact", plant="Gütersloh")
        self.assertEqual([r[1] for r in rows], ["Düsseldorf", "Bielefeld", "Cologne"])

    def test_q7_routes_to_warendorf_technicians(self):
        """Q7: Tom covers machine 17's plant (Gütersloh) as his home plant"""
        rows = self.run_query("q7_technicians_for_machine")
        self.assertIn(("Tom Brown", "home plant"), {(r[2], r[4]) for r in rows})


class BulkLoadTriggerSwitchTests(PipelineTestCase):
    """T-15 / T-19: bulk load disables the alert trigger by default and re-enables it after;
    --with-alert-triggers keeps it active during load so Person 6 can measure its cost."""

    def test_default_bulk_load_skips_historical_alerts_but_re_enables_trigger(self):
        """default load produces 0 historical alerts, and a subsequent live reading triggers an alert"""
        run_ingest(CLEAN, self.db)
        conn = sqlite3.connect(self.db)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM alert").fetchone()[0], 0)
            trg = conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' "
                "AND name='trg_telemetry_check_alert_rules'"
            ).fetchone()[0]
            self.assertEqual(trg, 1)
            # Live breaching insert after bulk load fires the trigger once
            conn.execute(
                "INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) "
                "VALUES (17, '2016-01-01 06:00:00', 170.0, 440.0, 100.0, 75.0)"
            )
            conn.execute(
                "INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) "
                "VALUES (17, '2016-01-01 07:00:00', 170.0, 440.0, 100.0, 80.0)"
            )
            conn.commit()
            open_vib = conn.execute(
                "SELECT COUNT(*) FROM alert a JOIN alert_rule r ON r.alert_rule_id = a.alert_rule_id "
                "WHERE a.machine_id = 17 AND r.rule_code = 'VIB_HIGH_ABS' AND a.status = 'open'"
            ).fetchone()[0]
            self.assertEqual(open_vib, 1)
        finally:
            conn.close()

    def test_with_alert_triggers_switch_fires_during_bulk_load(self):
        """--with-alert-triggers keeps the trigger active during bulk load for benchmarking"""
        args = ["--raw", str(CLEAN), "--db", str(self.db), "--no-download", "--rebuild", "--with-alert-triggers"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ingest.main(args)
        conn = sqlite3.connect(self.db)
        try:
            alerts_created = conn.execute("SELECT COUNT(*) FROM alert").fetchone()[0]
            self.assertGreater(alerts_created, 0)
        finally:
            conn.close()


class IndexTests(PipelineTestCase):
    """T-16: ingest.py creates Person 4's query indexes from indexes.sql after the load."""

    def expected_indexes(self) -> set:
        text = ingest.INDEX_FILE.read_text(encoding="utf-8")
        names = set(re.findall(r"CREATE INDEX IF NOT EXISTS (\w+)", text))
        self.assertTrue(names, "indexes.sql defines no index")
        return names

    def index_names(self) -> set:
        conn = sqlite3.connect(self.db)
        try:
            return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        finally:
            conn.close()

    def test_load_creates_the_query_indexes(self):
        """after a load, every index named in indexes.sql exists"""
        run_ingest(CLEAN, self.db)
        self.assertLessEqual(self.expected_indexes(), self.index_names())

    def test_second_run_keeps_the_indexes_and_adds_nothing(self):
        """a second run does not fail on the existing indexes and inserts 0 rows"""
        run_ingest(CLEAN, self.db)
        before = counts(self.db)
        run_ingest(CLEAN, self.db, rebuild=False)
        self.assertEqual(counts(self.db), before)
        self.assertLessEqual(self.expected_indexes(), self.index_names())


if __name__ == "__main__":
    unittest.main(verbosity=2)
