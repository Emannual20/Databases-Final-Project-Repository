"""
tests/test_injection.py  |  Owner: Person 6 (Security & Evaluation)

Proves that a deliberately naive string-built lookup kept only inside this
test returns all 100 machines on input x' OR '1'='1, while a bound (?) query
returns 0 rows.
"""
import sqlite3
import unittest
from pathlib import Path

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "schema.sql"


def build_100_machine_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    conn.execute("PRAGMA foreign_keys = ON")

    hosts = {}
    for model, plant_id in conn.execute(
        "SELECT source_model, plant_id FROM plant_machine_type ORDER BY source_model, plant_id"
    ):
        hosts.setdefault(model, []).append(plant_id)
    short = dict(conn.execute("SELECT source_model, short_name FROM machine_type"))

    models = ["model1", "model2", "model3", "model4"]
    counters = {}
    rows = []
    for machine_id in range(1, 101):
        model = models[(machine_id - 1) % len(models)]
        plants = hosts[model]
        plant_id = plants[(machine_id - 1) % len(plants)]
        counters[(plant_id, model)] = counters.get((plant_id, model), 0) + 1
        machine_name = f"{short[model]} {counters[(plant_id, model)]}"
        rows.append((machine_id, model, 5 + (machine_id % 15), plant_id, machine_name))

    conn.executemany(
        "INSERT INTO machine (machine_id, model, age_years, plant_id, machine_name) "
        "VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return conn


def naive_lookup(conn: sqlite3.Connection, user_input: str) -> list[tuple[str]]:
    sql = f"SELECT machine_name FROM machine WHERE machine_name = '{user_input}'"
    return conn.execute(sql).fetchall()


def bound_lookup(conn: sqlite3.Connection, user_input: str) -> list[tuple[str]]:
    sql = "SELECT machine_name FROM machine WHERE machine_name = ?"
    return conn.execute(sql, (user_input,)).fetchall()


class SQLInjectionProofTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = build_100_machine_db()

    def tearDown(self) -> None:
        self.conn.close()

    def test_injection_payload_naive_100_vs_bound_0(self) -> None:
        payload = "x' OR '1'='1"
        self.assertEqual(len(naive_lookup(self.conn, payload)), 100)
        self.assertEqual(len(bound_lookup(self.conn, payload)), 0)


if __name__ == "__main__":
    unittest.main()
