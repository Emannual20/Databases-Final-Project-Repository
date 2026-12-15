"""Route table for the industrial-intelligence API, merged into app.ROUTES.

Each entry: (method, regex, handler(conn, req), needs_write, summary).
GET handlers always receive a read-only connection (mode=ro), so a GET can
never modify the database even if a handler had a bug.
"""
import re

from .common import as_of_from, cached, int_arg, machine_or_404, scenario_from, BadRequest
from . import analytics, risk, operations, planning, network, dbinfo, thresholds, work_orders, official_queries, alerts, alert_lifecycle, technician_tasks


def _risk_overview(conn, req):
    plant = int_arg(req.query, "plant", None, 1, 10_000)
    model = req.query.get("model") or None
    if model and not re.fullmatch(r"model\d{1,2}", model):
        raise BadRequest("model must look like model1")
    return risk.api_risk_overview(conn, as_of_from(req.query), plant, model)


def _machine_risk(conn, req):
    days = int_arg(req.query, "days", 60, 7, 365)
    return risk.api_machine_risk(conn, machine_or_404(conn, req.args[0]), as_of_from(req.query), days)


def _risk_eval(conn, req):
    f, t = req.query.get("from") or "2015-02-01", req.query.get("to") or "2015-05-31"
    if not (re.fullmatch(r"\d{4}-\d{2}-\d{2}", f) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", t)):
        raise BadRequest("from/to must be YYYY-MM-DD")
    if f < "2015-01-09" or t > "2015-12-31":
        raise BadRequest("evaluation range must lie between 2015-01-09 and 2015-12-31")
    horizon = int_arg(req.query, "horizon", 1, 1, 14)
    return cached("risk_evaluation", (f, t, horizon), lambda: risk.evaluate(conn, f, t, horizon))


def _oee(conn, req):
    # The key is the whole query string (operations.api_oee validates it; a rejected request is not cached).
    return cached("oee", tuple(sorted(req.query.items())), lambda: operations.api_oee(conn, req.query))


def _layout(conn, req):
    return network.api_plant_layout(conn, req.args[0], as_of_from(req.query), scenario_from(conn, req.query),
                                   req.query.get("at") or None)


def _network(conn, req):
    return network.api_supply_network(conn, as_of_from(req.query), int_arg(req.query, "plant", None, 1, 10_000))


def _db_integrity(conn, req):
    from . import common
    return dbinfo.api_db_integrity_cached(conn, req.query, common.DB_PATH)


def _db_overview(conn, req):
    from . import common
    return dbinfo.api_db_overview(conn, req.query, common.DB_PATH)


ROUTES = [
    ("GET", r"^/api/plants/(\d+)/status$", lambda c, r: network.api_plant_status(c, r.args[0], as_of_from(r.query)), False,
     "Maintenance status colour of every machine of a plant (green / yellow / red / grey) from the alert_rule thresholds (as_of)"),
    ("GET", r"^/api/alerts$", alerts.api_alerts, False,
     "Recorded alerts (alert table) with rule, origin (database trigger T-15 or daily check-in), reading and baseline evidence, and a summary (as_of | all=1, plant, machine, state, origin, limit)"),
    ("GET", r"^/api/alert-rules$", alerts.api_alert_rules, False,
     "Every alert_rule row (T-13 seeds and the extension's rules), and which evaluator applies it: the T-15 trigger, the daily check-in or both"),
    ("POST", r"^/api/alerts/(\d+)/status$", alert_lifecycle.api_change_status, True,
     "Administrator: acknowledge, resolve or dismiss (with a reason) an IMMEDIATE alert opened by the database trigger; check-in tasks are refused (body status, at, reason)"),
    ("GET", r"^/api/official-queries$", official_queries.api_catalog, False,
     "The group's official queries from MachineX-schema/queries.sql: names, descriptions, parameters, SQL; plants, machines, data period"),
    ("GET", r"^/api/official-queries/run$", official_queries.api_run, False,
     "Run one official query with bound parameters on a read-only connection, after the Datasette interface's input checks (query, its parameters)"),
    ("GET", r"^/api/work-orders$", work_orders.api_list, False,
     "Work orders, newest first, with counts per status (status)"),
    ("GET", r"^/api/work-orders/form$", work_orders.api_form, False,
     "Create-form data: machines; for machine_id also the technicians allowed by Q7 and its alerts (machine_id)"),
    ("GET", r"^/api/work-orders/(\d+)$", work_orders.api_detail, False,
     "One work order, the status changes Person 5's trigger allows and refuses, eligible technicians"),
    ("POST", r"^/api/work-orders$", work_orders.api_create, True,
     "ADMIN: create a work order in status requested (machine_id, title, description, request_source, alert_id, technician_id, requested_ts)"),
    ("POST", r"^/api/work-orders/(\d+)/status$", work_orders.api_change_status, True,
     "ADMIN, or the ASSIGNED TECHNICIAN for their own work order (planned to themselves, in progress, waiting for parts, done): "
     "change the status; the trigger and CHECK constraints decide (status, event_ts, technician_id, technician_note)"),
    ("GET", r"^/api/technician/check-in$", technician_tasks.api_check_in, False,
     "SIGNED-IN TECHNICIAN (own tasks only) or ADMIN (technician_id): the work orders assigned to the technician that are open "
     "at 06:00 of the morning, with machine, alert, evidence and required action (date, technician_id)"),
    ("GET", r"^/api/technician/workload$", technician_tasks.api_workload, False,
     "ADMIN: every technician's number of open assigned work orders on that morning (date)"),
    ("GET", r"^/api/analytics/overview$", lambda c, r: analytics.api_overview(c, r.query), False,
     "Management dashboard KPIs and charts (as_of, period, plant, model, scenario)"),
    ("GET", r"^/api/machines$", lambda c, r: analytics.api_machine_list(c, r.query), False,
     "Machine explorer list with risk, priority and state (as_of, scenario, sort, page, page_size)"),
    ("GET", r"^/api/machines/compare$", lambda c, r: analytics.api_machine_compare(c, r.query), False,
     "Side-by-side comparison over one window (ids, as_of, period, scenario)"),
    ("GET", r"^/api/machines/(\d+)/telemetry$", lambda c, r: analytics.api_telemetry(c, r.args[0], r.query), False,
     "Sensor history, statistics, baseline and events (as_of, period, from, to, resolution, retrospective)"),
    ("GET", r"^/api/telemetry/compare$", lambda c, r: analytics.api_telemetry_compare(c, r.query), False,
     "One sensor for several machines on a shared time axis (machines, metric, as_of, period)"),
    ("GET", r"^/api/machines/(\d+)/thresholds$",
     lambda c, r: thresholds.machine_thresholds(c, r.args[0], as_of_from(r.query)), False,
     "Sensor operating ranges and anomaly thresholds from alert_rule: baseline, 24 h average, boundaries, status, explanation (as_of)"),
    ("GET", r"^/api/machines/(\d+)/lifecycle$", lambda c, r: analytics.api_lifecycle(c, r.args[0], r.query), False,
     "Lifecycle timeline items: errors, failures, replacements, alerts, anomalies, plans, simulated stops"),
    ("GET", r"^/api/machines/(\d+)/risk$", _machine_risk, False,
     "Explainable risk score, factor contributions, trend and recommendations (as_of, days)"),
    ("GET", r"^/api/risk/overview$", _risk_overview, False,
     "Fleet risk ranking, bands, plant x sensor matrix, component exposure (as_of, plant, model)"),
    ("GET", r"^/api/risk/evaluation$", _risk_eval, False,
     "Retrospective chronological backtest: precision / recall / FPR (from, to, horizon)"),
    ("GET", r"^/api/states$", lambda c, r: operations.api_states(c, r.query), False,
     "Primary-state intervals, stop episodes and source markers (scenario, machines | machine, as_of, period)"),
    ("GET", r"^/api/states/catalog$", lambda c, r: operations.api_states_catalog(c, r.query), False,
     "State, activity and provenance definitions"),
    ("GET", r"^/api/episodes/(\d+)$", lambda c, r: operations.api_episode(c, r.args[0]), False,
     "One fault / maintenance / inspection stop with activities and duration breakdown"),
    ("GET", r"^/api/oee$", _oee, False,
     "OEE, losses, waterfall, Pareto, trend and shift comparison (scenario, as_of, period, plant, model, machine, shift, group_by)"),
    ("GET", r"^/api/reliability$", lambda c, r: operations.api_reliability(c, r.query), False,
     "Historical failure statistics and simulated MTBF / MTTR (as_of, period, plant, model, machine, scenario)"),
    ("GET", r"^/api/scenarios$", lambda c, r: operations.api_scenarios(c, r.query), False, "Simulated scenarios"),
    ("GET", r"^/api/scenarios/profiles$", lambda c, r: operations.api_profiles(c, r.query), False,
     "Scenario profiles and base parameters"),
    ("GET", r"^/api/scenarios/(\d+)$", lambda c, r: operations.api_scenario(c, r.args[0]), False,
     "Scenario parameters, shift policy, cycle times and validation report"),
    ("POST", r"^/api/scenarios/generate$", lambda c, r: operations.api_generate(c, r.body), True,
     "Generate a reproducible scenario (name, profile, seed, start_day, end_day, plant_ids, machine_ids, overrides)"),
    ("POST", r"^/api/scenarios/(\d+)/delete$", lambda c, r: operations.api_delete_scenario(c, r.args[0]), True,
     "Delete a simulated scenario and all of its generated rows"),
    ("GET", r"^/api/maintenance/calendar$", lambda c, r: planning.api_calendar(c, r.query), False,
     "Calendar events (from, to, as_of, plant, technician, scenario)"),
    ("GET", r"^/api/technicians$", lambda c, r: planning.api_technicians(c, r.query), False,
     "Technicians, coverage, booked plans, conflicts, simulated workload"),
    ("GET", r"^/api/technicians/suggest$", lambda c, r: planning.api_suggest(c, r.query), False,
     "Technician candidates for a machine (machine, component, start, end)"),
    ("POST", r"^/api/maintenance/plans/validate$", lambda c, r: planning.api_validate_plan(c, r.body), False,
     "Validate a plan without saving (read-only)"),
    ("POST", r"^/api/maintenance/plans$", lambda c, r: planning.api_create_plan(c, r.body), True,
     "Create a maintenance plan (validated; double bookings refused)"),
    ("POST", r"^/api/maintenance/plans/(\d+)$", lambda c, r: planning.api_update_plan(c, r.args[0], r.body), True,
     "Update / complete / cancel a plan"),
    ("GET", r"^/api/supply-network$", _network, False, "Plants, supply links, reach and exposure (as_of, plant)"),
    ("GET", r"^/api/plants/(\d+)/layout$", _layout, False, "Schematic layout with machine status (as_of, scenario)"),
    ("GET", r"^/api/db/overview$", _db_overview, False, "Tables, provenance classes, keys, indexes, triggers, migrations"),
    ("GET", r"^/api/db/integrity$", _db_integrity, False,
     "quick_check, foreign_key_check and scenario validation"),
    ("GET", r"^/api/db/query-plans$", lambda c, r: dbinfo.api_query_plans(c, r.query), False,
     "EXPLAIN QUERY PLAN and measured timings for a fixed query catalogue"),
]
