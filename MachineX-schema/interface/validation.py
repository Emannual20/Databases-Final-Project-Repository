"""
interface/validation.py  |  Owner: Person 7 (backlog item T-27)

Checks the values a person types into a query form before the result is
shown, so a bad date, an unknown machine or an unknown plant gives a clear
message instead of an empty table. Every limit is read from the database
(first and last reading, plant names, machine ids); nothing is hard-coded,
and an invalid value is never replaced by a valid one.

The checks only READ the database, always with bound parameters.
"""
import re
import sqlite3
from datetime import datetime, timedelta

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
FORMAT_HINT = "YYYY-MM-DD HH:MM:SS, for example 2015-03-31 06:00:00"

# Q1 compares the last 24 hours with the 7 days before them: as_of needs
# 8 days of readings before it for a vibration change to exist.
Q1_BASELINE_DAYS = 8


class Problem(dict):
    """One message for the person: level is 'error' (the result would be
    wrong or empty for that reason, so it is hidden) or 'warning' (the
    result is shown, with a caveat)."""

    def __init__(self, level, field, message):
        super().__init__(level=level, field=field, message=message)


def data_period(conn: sqlite3.Connection):
    """(first, last) telemetry timestamp: the period the dataset covers."""
    first, last = conn.execute("SELECT MIN(ts), MAX(ts) FROM telemetry").fetchone()
    return first, last


def plant_names(conn: sqlite3.Connection) -> list:
    return [r[0] for r in conn.execute("SELECT city FROM plant ORDER BY plant_id")]


def parse_timestamp(value: str, field: str, period=None):
    """Return (normalized_value, [problems]).

    Distinguishes a missing value, a wrong format, a date that does not
    exist on the calendar (SQLite would silently roll 2015-02-30 forward
    to 2 March), and a date outside the period the data covers.
    """
    value = (value or "").strip()
    if not value:
        return None, [Problem("error", field, f"Enter {field} as {FORMAT_HINT}.")]
    if not DATE_RE.match(value):
        return None, [Problem("error", field,
                              f"Invalid date format: '{value}'. Please enter {field} in "
                              f"{FORMAT_HINT}.")]
    try:
        parsed = datetime.strptime(value, DATE_FORMAT)
    except ValueError:
        return None, [Problem("error", field,
                              f"'{value}' is not a real calendar date or time. Please check the "
                              f"day, month and time (for example, February has no 30th).")]
    if period and period[0] and period[1]:
        first, last = period
        if value < first or value > last:
            return None, [Problem("error", field,
                                  f"{value} is outside the period the data covers. The sensor "
                                  f"data runs from {first} to {last}; please choose a date "
                                  f"in that period.")]
    return parsed.strftime(DATE_FORMAT), []


def check_plant(conn, value: str, required: bool):
    """An empty plant means 'all plants' where the query allows it. An
    unknown name is an error; a near miss gets a suggestion, never a
    silent replacement."""
    if value is None or value == "":
        if required:
            return [Problem("error", "plant",
                            "Enter a plant: " + ", ".join(plant_names(conn)) + ".")]
        return []
    names = plant_names(conn)
    if value in names:
        return []
    near = [n for n in names if n.casefold() == value.strip().casefold()]
    hint = (f" Did you mean '{near[0]}'? Plant names must match exactly."
            if near else " Existing plants: " + ", ".join(names) + ".")
    return [Problem("error", "plant",
                    f"The plant '{value}' could not be found. Please select an existing "
                    f"factory.{hint}")]


def check_machine(conn, value: str):
    value = (value or "").strip()
    if not value:
        return None, [Problem("error", "machine_id", "Enter a machine_id (a whole number, for example 17).")]
    if not re.fullmatch(r"\d{1,9}", value):
        return None, [Problem("error", "machine_id",
                              f"'{value}' is not a machine id. A machine id is a whole number, "
                              f"for example 17.")]
    machine_id = int(value)
    row = conn.execute("SELECT machine_id FROM machine WHERE machine_id = :id",
                       {"id": machine_id}).fetchone()
    if row is None:
        lo, hi, n = conn.execute("SELECT MIN(machine_id), MAX(machine_id), COUNT(*) FROM machine").fetchone()
        return None, [Problem("error", "machine_id",
                              f"No machine exists with ID {machine_id}. Please select a valid "
                              f"machine (the database has {n} machines, ids {lo} to {hi}).")]
    return machine_id, []


# What a valid request that returns no rows means, per query. Shown instead
# of a bare "0 results" so an empty table is never mistaken for an error,
# and an error is never shown as an empty table.
EMPTY_MESSAGES = {
    "q1_morning_risk_list": "No machines need a technician for the selected date and plant: "
                            "no machine with sensor readings in the 24 hours before as_of is "
                            "free of an open work order.",
    "q2_machine_history": "Nothing was recorded on this machine in the 7 days before as_of "
                          "(no readings, errors, failures, maintenance or work orders).",
    "q3_component_overdue": "No components match the selected date and plant.",
    "q5_open_work_orders_aging": "No open work order was older than 48 hours at the selected date.",
    "q6_technician_workload": "No active technicians are recorded.",
    "q7_technicians_for_machine": "No active technician covers this machine's plant. A work "
                                  "order for it can be created but not assigned until coverage "
                                  "is added in technician_assignment.",
    "q8_supply_impact": "This plant supplies no other plant, so a stop here affects no other plant.",
    "q10_quarantine_report": "No source rows were rejected: the quarantine table is empty.",
    "wo1_work_orders": "No work orders match. Create one on the Work orders page.",
    "wo2_work_order": "No work order has this id.",
    "wo3_eligible_technicians": "No active technician covers this machine's plant.",
}

PARAM_HELP = {
    "as_of": "Date and time the question is asked, " + FORMAT_HINT + ".",
    "plant": "A plant name exactly as listed (Düsseldorf, Gütersloh, Bielefeld, Cologne, "
             "Frankfurt). Leave it empty for all plants where the query allows it.",
    "machine_id": "Machine number, 1 to 100 (Machining Centre 3 in Gütersloh is 17).",
    "status": "requested, planned, in_progress, waiting_parts, done or closed; empty for all.",
    "work_order_id": "The number shown when the work order was created.",
}

# plant is optional (empty = all plants) in Q1 and Q3, required in Q8.
PLANT_REQUIRED = {"q8_supply_impact"}
STATUSES = ("requested", "planned", "in_progress", "waiting_parts", "done", "closed")


def validate_query_params(conn, query_name: str, params: dict) -> list:
    """Problems for the parameters of one canned query, in form order."""
    problems = []
    period = data_period(conn)
    if "as_of" in params:
        as_of, p = parse_timestamp(params.get("as_of"), "as_of", period)
        problems += p
        if as_of and query_name == "q1_morning_risk_list":
            earliest = (datetime.strptime(period[0], DATE_FORMAT)
                        + timedelta(days=Q1_BASELINE_DAYS)).strftime(DATE_FORMAT)
            if as_of < earliest:
                problems.append(Problem(
                    "warning", "as_of",
                    f"There is insufficient historical sensor data to calculate the full 7-day "
                    f"vibration baseline for {as_of}: the data starts at {period[0]}, so "
                    f"vibration_change_pct compares with fewer than 7 days (and is empty where "
                    f"there is no baseline at all). The full baseline exists from {earliest}."))
        if as_of and query_name == "q2_machine_history":
            earliest = (datetime.strptime(period[0], DATE_FORMAT) + timedelta(days=7)).strftime(DATE_FORMAT)
            if as_of < earliest:
                problems.append(Problem(
                    "warning", "as_of",
                    f"The data starts at {period[0]}, so fewer than 7 days of history exist "
                    f"before {as_of}."))
    if "plant" in params:
        problems += check_plant(conn, params.get("plant"), query_name in PLANT_REQUIRED)
    if "machine_id" in params:
        problems += check_machine(conn, params.get("machine_id"))[1]
    if "status" in params and params.get("status") not in ("", None) and params["status"] not in STATUSES:
        problems.append(Problem("error", "status",
                                f"'{params['status']}' is not a work-order status. Use one of: "
                                + ", ".join(STATUSES) + ", or leave it empty."))
    if "work_order_id" in params:
        v = (params.get("work_order_id") or "").strip()
        if not re.fullmatch(r"\d{1,9}", v):
            problems.append(Problem("error", "work_order_id",
                                    "Enter a work-order id (a whole number)."))
    return problems
