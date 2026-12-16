"""
tests/test_interface.py  |  Owner: Person 7 (backlog items T-18, T-27)

Proves the interface rules on a small database built from the clean
fixtures (no download needed):
  * input checks for the query forms (bad date, impossible date, date
    outside the data, unknown plant, unknown machine, empty plant = all);
  * work orders: create, the legal status path, closing, and that every
    refusal comes from the database itself (Person 5's trigger, the CHECK
    constraints, the foreign keys) and leaves the row unchanged;
  * Q7 coverage: only technicians who cover the machine's plant can be
    assigned, even if the request is edited by hand;
  * bound parameters: injection-looking input is stored or rejected as a
    value and never changes the SQL;
  * the browser pages through Datasette: anonymous visitors cannot write,
    CSRF is checked, messages replace empty tables.

Run from the project root:
    uv run python -m unittest discover -s tests -v
"""
import asyncio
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
import serve  # noqa: E402
from interface import validation as v  # noqa: E402
from interface import work_orders as wo  # noqa: E402

CLEAN = ROOT / "tests" / "fixtures" / "clean"
TS = "2015-03-31 06:00:00"


def build_fixture_db(folder: Path) -> Path:
    db = folder / "machinex.db"
    with contextlib.redirect_stdout(io.StringIO()):
        ingest.main(["--raw", str(CLEAN), "--db", str(db), "--no-download", "--rebuild"])
    return db


class FixtureDB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.template = build_fixture_db(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        folder = self.tmp / self._testMethodName
        folder.mkdir(exist_ok=True)
        self.db = folder / "machinex.db"     # Datasette names the database after the file
        shutil.copy(self.template, self.db)
        self.conn = sqlite3.connect(self.db)
        self.conn.execute("PRAGMA foreign_keys = ON")

    def tearDown(self):
        self.conn.close()

    # helpers
    def machine_and_techs(self, machine_id=17):
        covering = [t["technician_id"] for t in wo.eligible_technicians(self.conn, machine_id)]
        other = self.conn.execute(
            "SELECT technician_id FROM technician WHERE technician_id NOT IN "
            "(SELECT a.technician_id FROM technician_assignment a JOIN machine m "
            " ON m.plant_id = a.plant_id WHERE m.machine_id = :m) ORDER BY technician_id LIMIT 1",
            {"m": machine_id}).fetchone()[0]
        return covering, other

    def new_order(self, **form):
        data = {"machine_id": "17", "title": "Inspect spindle vibration", "requested_ts": TS}
        data.update(form)
        return wo.create(self.conn, data)

    def count(self):
        return self.conn.execute("SELECT COUNT(*) FROM work_order").fetchone()[0]

    def status(self, wo_id):
        return self.conn.execute("SELECT status FROM work_order WHERE work_order_id = ?", (wo_id,)).fetchone()[0]


class InputValidationTests(FixtureDB):
    def problems(self, query, **params):
        return v.validate_query_params(self.conn, query, params)

    def test_valid_demo_input_with_empty_plant_has_no_problem(self):
        self.assertEqual(self.problems("q1_morning_risk_list", as_of=TS, plant=""), [])

    def test_malformed_date_is_explained(self):
        p = self.problems("q1_morning_risk_list", as_of="31.03.2015", plant="")
        self.assertEqual(p[0]["level"], "error")
        self.assertIn("Invalid date format", p[0]["message"])
        self.assertIn("YYYY-MM-DD HH:MM:SS", p[0]["message"])

    def test_impossible_calendar_date_is_not_rolled_forward(self):
        # SQLite's datetime() turns 2015-02-30 into 2015-03-02; the form must not.
        self.assertEqual(self.conn.execute("SELECT datetime('2015-02-30 06:00:00')").fetchone()[0],
                         "2015-03-02 06:00:00")
        p = self.problems("q2_machine_history", machine_id="17", as_of="2015-02-30 06:00:00")
        self.assertIn("not a real calendar date", p[0]["message"])

    def test_dates_outside_the_data_are_refused_with_the_real_range(self):
        first, last = v.data_period(self.conn)
        for bad in ("2014-12-31 06:00:00", "2017-01-01 06:00:00"):
            p = self.problems("q1_morning_risk_list", as_of=bad, plant="")
            self.assertIn("outside the period", p[0]["message"])
            self.assertIn(first, p[0]["message"])
            self.assertIn(last, p[0]["message"])

    def test_missing_date(self):
        p = self.problems("q1_morning_risk_list", as_of="", plant="")
        self.assertIn("Enter as_of", p[0]["message"])

    def test_unknown_plant_is_named_and_not_replaced(self):
        p = self.problems("q1_morning_risk_list", as_of=TS, plant="Unknown-Test-Plant")
        self.assertIn("could not be found", p[0]["message"])
        self.assertIn("Gütersloh", p[0]["message"])

    def test_plant_with_wrong_case_gets_a_suggestion(self):
        p = self.problems("q3_component_overdue", as_of=TS, plant="gütersloh")
        self.assertIn("Did you mean 'Gütersloh'", p[0]["message"])

    def test_plant_is_required_for_q8(self):
        self.assertIn("Enter a plant", self.problems("q8_supply_impact", plant="")[0]["message"])

    def test_unknown_machine_is_named(self):
        self.assertIsNone(self.conn.execute("SELECT 1 FROM machine WHERE machine_id = 999999").fetchone())
        p = self.problems("q2_machine_history", machine_id="999999", as_of=TS)
        self.assertIn("No machine exists with ID 999999", p[0]["message"])

    def test_machine_id_that_is_not_a_number(self):
        p = self.problems("q7_technicians_for_machine", machine_id="17 OR 1=1")
        self.assertIn("is not a machine id", p[0]["message"])

    def test_q1_without_a_full_baseline_warns_but_does_not_block(self):
        first, _ = v.data_period(self.conn)
        p = self.problems("q1_morning_risk_list", as_of=first, plant="")
        self.assertEqual([x["level"] for x in p], ["warning"])
        self.assertIn("insufficient historical sensor data", p[0]["message"])

    def test_every_query_has_an_empty_result_message(self):
        for name in serve.load_queries():
            if name in ("q4_errors_before_failure", "q9_plant_overview"):
                continue   # no parameters: an empty result would mean an empty database
            self.assertIn(name, v.EMPTY_MESSAGES, name)


class WorkOrderTests(FixtureDB):
    def test_create_saves_a_requested_work_order(self):
        wo_id = self.new_order(description="3 errors in 24 h")
        row = self.conn.execute(
            "SELECT machine_id, status, title, description, requested_ts, request_source, technician_id "
            "FROM work_order WHERE work_order_id = ?", (wo_id,)).fetchone()
        self.assertEqual(row, (17, "requested", "Inspect spindle vibration", "3 errors in 24 h",
                               TS, "operator_report", None))
        # A second connection (like a browser reload) reads the same row from the file.
        other = sqlite3.connect(self.db)
        self.assertEqual(other.execute("SELECT status FROM work_order WHERE work_order_id = ?",
                                       (wo_id,)).fetchone()[0], "requested")
        other.close()

    def test_full_legal_path_and_close(self):
        covering, _ = self.machine_and_techs()
        wo_id = self.new_order()
        steps = [("planned", {"technician_id": str(covering[0]), "event_ts": "2015-03-31 07:00:00"}),
                 ("in_progress", {"event_ts": "2015-03-31 08:00:00"}),
                 ("waiting_parts", {}),
                 ("in_progress", {"event_ts": "2015-03-31 12:00:00"}),
                 ("done", {"event_ts": "2015-03-31 15:00:00", "technician_note": "Replaced spindle bearing"}),
                 ("closed", {"event_ts": "2015-03-31 16:00:00"})]
        for status, fields in steps:
            moved = wo.change_status(self.conn, wo_id, {"status": status, **fields})
            self.assertEqual(moved["after"], status)
            self.assertEqual(self.status(wo_id), status)
        row = wo.get(self.conn, wo_id)
        self.assertEqual(row["started_ts"], "2015-03-31 08:00:00")   # first start is kept
        self.assertEqual(row["closed_ts"], "2015-03-31 16:00:00")
        self.assertEqual(row["technician_note"], "Replaced spindle bearing")

    def test_illegal_transition_shows_the_trigger_message_and_changes_nothing(self):
        self.assertTrue(wo.trigger_installed(self.conn), "Person 5's T-14 trigger must be in schema.sql")
        wo_id = self.new_order()
        before = wo.get(self.conn, wo_id)
        with self.assertRaises(wo.Rejected) as r:
            wo.change_status(self.conn, wo_id, {"status": "closed", "event_ts": "2015-03-31 07:00:00"})
        self.assertEqual(r.exception.db_message, "illegal status change: requested -> closed")
        self.assertEqual(wo.get(self.conn, wo_id), before)

    def test_closed_is_final(self):
        covering, _ = self.machine_and_techs()
        wo_id = self.new_order()
        for status, f in [("planned", {"technician_id": str(covering[0]), "event_ts": TS}),
                          ("in_progress", {"event_ts": TS}),
                          ("done", {"event_ts": TS, "technician_note": "ok"}),
                          ("closed", {"event_ts": TS})]:
            wo.change_status(self.conn, wo_id, {"status": status, **f})
        with self.assertRaises(wo.Rejected) as r:
            wo.change_status(self.conn, wo_id, {"status": "in_progress", "event_ts": TS})
        self.assertEqual(r.exception.db_message, "illegal status change: closed -> in_progress")
        self.assertEqual(self.status(wo_id), "closed")

    def test_check_constraint_refuses_done_without_note(self):
        covering, _ = self.machine_and_techs()
        wo_id = self.new_order()
        wo.change_status(self.conn, wo_id, {"status": "planned", "technician_id": str(covering[0]), "event_ts": TS})
        wo.change_status(self.conn, wo_id, {"status": "in_progress", "event_ts": TS})
        with self.assertRaises(wo.Rejected) as r:
            wo.change_status(self.conn, wo_id, {"status": "done", "event_ts": TS, "technician_note": ""})
        self.assertTrue(r.exception.db_message.startswith("CHECK constraint failed"), r.exception.db_message)
        self.assertEqual(self.status(wo_id), "in_progress")

    def test_check_constraint_refuses_a_time_before_the_request(self):
        covering, _ = self.machine_and_techs()
        wo_id = self.new_order()
        with self.assertRaises(wo.Rejected) as r:
            wo.change_status(self.conn, wo_id, {"status": "planned", "technician_id": str(covering[0]),
                                                "event_ts": "2015-03-30 06:00:00"})
        self.assertIn("CHECK constraint failed", r.exception.db_message)
        self.assertIn("planned_ts", r.exception.db_message)
        self.assertEqual(self.status(wo_id), "requested")

    def test_legal_next_statuses_come_from_the_trigger_and_change_nothing(self):
        wo_id = self.new_order()
        legal = wo.legal_next_statuses(self.conn, wo_id)
        self.assertEqual([s for s, ok in legal.items() if ok], ["planned"])
        self.assertEqual(self.status(wo_id), "requested")
        self.assertFalse(self.conn.in_transaction)

    def test_missing_title_saves_nothing(self):
        n = self.count()
        with self.assertRaises(wo.Rejected) as r:
            self.new_order(title="   ")
        self.assertEqual(r.exception.field, "title")
        self.assertEqual(self.count(), n)

    def test_unknown_machine_saves_nothing(self):
        n = self.count()
        with self.assertRaises(wo.Rejected) as r:
            self.new_order(machine_id="999999")
        self.assertIn("No machine exists with ID 999999", r.exception.message)
        self.assertEqual(self.count(), n)

    def test_unknown_technician_saves_nothing(self):
        n = self.count()
        with self.assertRaises(wo.Rejected) as r:
            self.new_order(technician_id="999")
        self.assertIn("No technician exists with ID 999", r.exception.message)
        self.assertEqual(self.count(), n)

    def test_bad_requested_ts_saves_nothing(self):
        for bad in ("31.03.2015", "2015-02-30 06:00:00", "2017-01-01 06:00:00"):
            with self.assertRaises(wo.Rejected):
                self.new_order(requested_ts=bad)
        self.assertEqual(self.count(), 0)

    def test_foreign_key_refuses_an_alert_that_does_not_exist(self):
        n = self.count()
        with self.assertRaises(wo.Rejected) as r:
            self.new_order(request_source="alert", alert_id="424242")
        self.assertEqual(r.exception.db_message, "FOREIGN KEY constraint failed")
        self.assertEqual(self.count(), n)


class TechnicianCoverageTests(FixtureDB):
    def test_wo3_lists_exactly_q7s_technicians_for_every_machine(self):
        q7 = serve.load_queries()["q7_technicians_for_machine"]["sql"]
        for (machine_id,) in self.conn.execute("SELECT machine_id FROM machine").fetchall():
            names_q7 = [r[2] for r in self.conn.execute(q7, {"machine_id": machine_id})]
            names_wo3 = [t["technician"] for t in wo.eligible_technicians(self.conn, machine_id)]
            self.assertEqual(names_q7, names_wo3, machine_id)

    def test_technician_outside_the_plant_is_refused_on_create(self):
        _, other = self.machine_and_techs()
        with self.assertRaises(wo.Rejected) as r:
            self.new_order(technician_id=str(other))
        self.assertIn("cannot be assigned", r.exception.message)
        self.assertEqual(self.count(), 0)

    def test_technician_outside_the_plant_is_refused_when_planning(self):
        _, other = self.machine_and_techs()
        wo_id = self.new_order()
        with self.assertRaises(wo.Rejected):
            wo.change_status(self.conn, wo_id, {"status": "planned", "technician_id": str(other), "event_ts": TS})
        self.assertEqual(self.status(wo_id), "requested")

    def test_covering_technicians_differ_between_plants(self):
        plants = {}
        for (machine_id, plant_id) in self.conn.execute("SELECT machine_id, plant_id FROM machine"):
            plants[plant_id] = {t["technician"] for t in wo.eligible_technicians(self.conn, machine_id)}
        self.assertGreater(len(plants), 1)
        self.assertGreater(len({frozenset(s) for s in plants.values()}), 1)
        for techs in plants.values():
            self.assertTrue(techs)

    def test_inactive_technician_is_not_listed_and_is_refused(self):
        covering, _ = self.machine_and_techs()
        self.conn.execute("UPDATE technician SET is_active = 0 WHERE technician_id = ?", (covering[0],))
        self.conn.commit()
        self.assertNotIn(covering[0], [t["technician_id"] for t in wo.eligible_technicians(self.conn, 17)])
        with self.assertRaises(wo.Rejected) as r:
            self.new_order(technician_id=str(covering[0]))
        self.assertIn("not active", r.exception.message)


class BoundParameterTests(FixtureDB):
    def test_injection_text_is_stored_as_text(self):
        title = "x'); DROP TABLE work_order; --"
        wo_id = self.new_order(title=title, description="O'Brien said \" OR 1=1 --")
        self.assertEqual(wo.get(self.conn, wo_id)["title"], title)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'work_order'").fetchone()[0], 1)

    def test_injection_in_numeric_fields_is_refused(self):
        for field in ("machine_id", "technician_id"):
            with self.assertRaises(wo.Rejected):
                self.new_order(**{field: "17 OR 1=1"})
        self.assertEqual(self.count(), 0)

    def test_injection_in_a_filter_matches_nothing_and_touches_no_other_row(self):
        a = self.new_order()
        b = self.new_order(title="second")
        found = wo.rows(self.conn, wo.SQL["wo1_work_orders"], {"status": "x' OR '1'='1"})
        self.assertEqual(found, [])
        with self.assertRaises(wo.Rejected):
            wo.change_status(self.conn, f"{a} OR 1=1", {"status": "planned"})
        self.assertEqual((self.status(a), self.status(b)), ("requested", "requested"))

    def test_no_statement_formats_values_into_sql(self):
        source = (ROOT / "interface" / "work_orders.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"execute\(\s*f[\"']")
        self.assertNotRegex(source, r"execute\([^)]*%\s*\(")
        for name, sql in wo.SQL.items():
            self.assertNotIn("{", sql, name)


@unittest.skipUnless(sys.version_info >= (3, 8), "needs asyncio")
class BrowserPageTests(FixtureDB):
    """The pages as a browser gets them, through Datasette in-process."""

    def setUp(self):
        super().setUp()
        self.conn.close()
        from datasette.app import Datasette
        queries = serve.load_queries()
        queries.update(serve.work_order_forms())
        self.ds = Datasette([str(self.db)], metadata=serve.build_metadata(queries),
                            plugins_dir=str(ROOT / "plugins"), template_dir=str(ROOT / "templates"))
        self.loop = asyncio.new_event_loop()
        self.conn = sqlite3.connect(self.db)

    def tearDown(self):
        self.loop.close()
        super().tearDown()

    def run_async(self, coro):
        return self.loop.run_until_complete(coro)

    def get(self, path, cookies=None):
        return self.run_async(self.ds.client.get(path, cookies=cookies or {}))

    def post(self, path, data, cookies):
        return self.run_async(self.ds.client.post(path, data=data, cookies=cookies))

    def session(self, signed_in):
        """Cookies of a browser that opened the form: a CSRF cookie and token,
        plus the signed-in actor cookie if signed_in."""
        cookies = {"ds_actor": self.ds.sign({"a": {"id": "root"}}, "actor")} if signed_in else {}
        page = self.get("/-/work-orders/new?machine_id=17", cookies)
        token = re.search(r'name="csrftoken" value="([^"]+)"', page.text).group(1)
        cookies["ds_csrftoken"] = page.cookies.get("ds_csrftoken") or token
        return cookies, token

    def test_q1_bad_inputs_show_a_message_and_no_table(self):
        cases = {"as_of=31.03.2015&plant=": "Invalid date format",
                 "as_of=2017-01-01+06:00:00&plant=": "outside the period",
                 "as_of=2015-02-30+06:00:00&plant=": "not a real calendar date",
                 "as_of=2015-03-31+06:00:00&plant=Unknown-Test-Plant": "could not be found"}
        for query, text in cases.items():
            r = self.get(f"/machinex/q1_morning_risk_list?{query}")
            self.assertEqual(r.status_code, 200)
            self.assertIn(text, r.text)
            self.assertNotIn('class="rows-and-columns"', r.text, query)

    def test_q2_unknown_machine(self):
        r = self.get("/machinex/q2_machine_history?machine_id=999999&as_of=2015-03-31+06:00:00")
        self.assertIn("No machine exists with ID 999999", r.text)
        self.assertNotIn('class="rows-and-columns"', r.text)

    def test_valid_query_with_no_rows_says_so(self):
        r = self.get("/machinex/q5_open_work_orders_aging?as_of=2015-03-31+06:00:00")
        self.assertIn("No open work order was older than 48 hours", r.text)

    def test_valid_query_shows_its_table(self):
        r = self.get("/machinex/q7_technicians_for_machine?machine_id=17")
        self.assertIn('class="rows-and-columns"', r.text)

    def test_json_and_csv_refuse_the_inputs_the_form_refuses(self):
        cases = {"q1_morning_risk_list": {
                     "as_of=31.03.2015&plant=": "Invalid date format",
                     "as_of=2017-01-01+06:00:00&plant=": "outside the period",
                     "as_of=2015-02-30+06:00:00&plant=": "not a real calendar date",
                     "plant=": "Enter as_of",
                     "as_of=2015-03-31+06:00:00&plant=Unknown-Test-Plant": "could not be found"},
                 "q2_machine_history": {
                     "machine_id=999999&as_of=2015-03-31+06:00:00": "No machine exists with ID 999999",
                     "machine_id=abc&as_of=2015-03-31+06:00:00": "is not a machine id"},
                 "q8_supply_impact": {"plant=": "Enter a plant"}}
        for name, queries in cases.items():
            for query, text in queries.items():
                r = self.get(f"/machinex/{name}.json?{query}")
                self.assertEqual(r.status_code, 400, (name, query))
                body = r.json()
                self.assertFalse(body["ok"])
                self.assertIn(text, body["error"])
                self.assertNotIn("rows", body)
                self.assertTrue(all(p["level"] in ("error", "warning") for p in body["problems"]))
                r = self.get(f"/machinex/{name}.csv?{query}")
                self.assertEqual(r.status_code, 400, (name, query))
                self.assertIn(text, r.text)

    def test_json_still_answers_valid_queries_with_bound_parameters(self):
        r = self.get("/machinex/q7_technicians_for_machine.json?machine_id=17")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["ok"])
        self.assertTrue(body["rows"])
        self.assertIn(":machine_id", body["query"]["sql"])
        self.assertEqual(body["query"]["params"], {"machine_id": "17"})
        html = self.get("/machinex/q7_technicians_for_machine?machine_id=17").text
        for row in body["rows"]:
            self.assertIn(str(row[1]), html)

    def test_json_valid_query_with_no_rows_is_still_ok(self):
        r = self.get("/machinex/q5_open_work_orders_aging.json?as_of=2015-03-31+06:00:00")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["rows"], [])
        self.assertTrue(r.json()["ok"])

    def test_json_warning_is_a_header_and_the_result_is_kept(self):
        first = self.conn.execute("SELECT MIN(ts) FROM telemetry").fetchone()[0]
        r = self.get("/machinex/q1_morning_risk_list.json?as_of=" + first.replace(" ", "+") + "&plant=")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.assertIn("7-day", r.headers.get("x-machinex-warning", ""))

    def test_queries_without_parameters_and_tables_are_not_guarded(self):
        self.assertEqual(self.get("/machinex/q6_technician_workload.json").status_code, 200)
        self.assertEqual(self.get("/machinex/plant.json").status_code, 200)

    def test_anonymous_post_is_refused_even_with_a_valid_csrf_token(self):
        cookies, token = self.session(signed_in=False)
        r = self.post("/-/work-orders/new", {"csrftoken": token, "machine_id": "17", "title": "x",
                                             "requested_ts": TS}, cookies)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM work_order").fetchone()[0], 0)

    def test_post_without_csrf_token_is_refused(self):
        cookies, _ = self.session(signed_in=True)
        r = self.post("/-/work-orders/new", {"machine_id": "17", "title": "x", "requested_ts": TS}, cookies)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM work_order").fetchone()[0], 0)

    def test_signed_in_user_creates_moves_and_sees_the_database_refusal(self):
        cookies, token = self.session(signed_in=True)
        r = self.post("/-/work-orders/new", {"csrftoken": token, "machine_id": "17", "title": "Inspect spindle",
                                             "requested_ts": TS, "request_source": "operator_report"}, cookies)
        self.assertEqual(r.status_code, 302, r.text[:500])
        wo_id = int(re.search(r"/-/work-orders/(\d+)", r.headers["location"]).group(1))
        page = self.get(f"/-/work-orders/{wo_id}?created=1", cookies)
        self.assertIn(f"Work order #{wo_id} was created", page.text)
        # Illegal move: the page shows the trigger's own words, the row is unchanged.
        r = self.post(f"/-/work-orders/{wo_id}/status", {"csrftoken": token, "status": "closed",
                                                          "event_ts": TS}, cookies)
        self.assertEqual(r.status_code, 400)
        self.assertIn("illegal status change: requested -&gt; closed", r.text)
        self.assertIn("still <strong>requested</strong>", r.text)
        # A technician from another plant, sent by editing the request by hand.
        other = self.conn.execute(
            "SELECT technician_id FROM technician WHERE technician_id NOT IN (SELECT technician_id "
            "FROM technician_assignment WHERE plant_id = (SELECT plant_id FROM machine WHERE machine_id = 17))"
        ).fetchone()[0]
        r = self.post(f"/-/work-orders/{wo_id}/status", {"csrftoken": token, "status": "planned",
                                                          "technician_id": str(other), "event_ts": TS}, cookies)
        self.assertEqual(r.status_code, 400)
        self.assertIn("cannot be assigned", r.text)
        self.assertEqual(self.conn.execute("SELECT status, technician_id FROM work_order WHERE work_order_id = ?",
                                           (wo_id,)).fetchone(), ("requested", None))

    def test_anonymous_status_change_is_refused(self):
        self.conn.execute("INSERT INTO work_order (machine_id, request_source, title, requested_ts) "
                          "VALUES (17, 'operator_report', 'x', ?)", (TS,))
        self.conn.commit()
        cookies, token = self.session(signed_in=False)
        r = self.post("/-/work-orders/1/status", {"csrftoken": token, "status": "planned"}, cookies)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.conn.execute("SELECT status FROM work_order").fetchone()[0], "requested")


@unittest.skipUnless((ROOT / "machinex.db").exists(), "needs the real machinex.db (uv run python ingest.py)")
class RealDataDemoTests(unittest.TestCase):
    """The group's demo check on the real data: Q1, 31 Mar 2015 06:00, empty plant."""

    def test_q1_demo_morning(self):
        conn = sqlite3.connect(f"file:{ROOT / 'machinex.db'}?mode=ro", uri=True)
        try:
            if conn.execute("SELECT COUNT(*) FROM work_order WHERE machine_id = 17 "
                            "AND status NOT IN ('done', 'closed')").fetchone()[0]:
                self.skipTest("machine 17 has an open work order in this machinex.db, so Q1 hides it")
            self.assertEqual(v.validate_query_params(conn, "q1_morning_risk_list", {"as_of": TS, "plant": ""}), [])
            sql = serve.load_queries()["q1_morning_risk_list"]["sql"]
            first = conn.execute(sql, {"as_of": TS, "plant": ""}).fetchone()
            self.assertEqual(first[:6], ("Gütersloh", "Machining Centre 3", "CNC machining centre", 17, 3, 31.9))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
