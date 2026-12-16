"""
plugins/machinex_interface.py  |  Owner: Person 7 (backlog items T-18, T-27)

A Datasette plugin, loaded by serve.py with --plugins-dir. It adds:

1. Clear messages on every query form (T-27). Before a query page is
   shown, its parameters are checked by interface/validation.py; a bad date,
   an unknown machine or an unknown plant gives a message and the result
   table is hidden, so an empty or wrong table is never shown as an answer.
   A valid request with no rows gets a sentence saying what that means.
   The same checks guard the data formats (/machinex/<query>.json, .csv):
   a bad value gives HTTP 400 with the same message instead of a result.

2. The work-order pages (T-18) under /-/work-orders: a list, a form to
   create a work order, and a page per work order to move it through its
   statuses. All SQL is in work_orders.sql and runs with bound parameters
   through interface/work_orders.py.

Who may write: only the signed-in user (Datasette's "root" actor, from the
one-time link serve.py prints and opens). Everyone else can read every
page; their POST requests are refused with 403 before anything runs.
Datasette's own CSRF protection (asgi-csrf) also checks every POST.
"""
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs

from datasette import hookimpl
from datasette.utils.asgi import Response

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from interface import validation, work_orders  # noqa: E402

DB_NAME = "machinex"


def can_write(request) -> bool:
    actor = request.actor if request else None
    return bool(actor and actor.get("id") == "root")


def _db(datasette):
    return datasette.get_database(DB_NAME)


async def _read(datasette, fn):
    return await _db(datasette).execute_fn(fn)


async def _write(datasette, fn):
    return await _db(datasette).execute_write_fn(fn, block=True)


def _forbidden(datasette, request):
    return Response.html(
        "<h1>Not allowed</h1><p>Changing work orders needs the signed-in MachineX user. "
        "Open the sign-in link that serve.py printed in the terminal. Nothing was changed.</p>",
        status=403)


# ---------------------------------------------------------------- query forms

@hookimpl
def extra_template_vars(template, database, view_name, request, datasette):
    if database != DB_NAME or request is None or not template.startswith("query"):
        return {}
    name = (request.url_vars or {}).get("table")
    queries = datasette.metadata("queries", database=DB_NAME) or {}
    if name not in queries:
        return {}
    params = queries[name].get("params") or []

    async def inner():
        submitted = any(p in request.args for p in params)
        values = {p: request.args.get(p, "") for p in params}

        def check(conn):
            first, last = validation.data_period(conn)
            problems = validation.validate_query_params(conn, name, values) if submitted and params else []
            return {"problems": problems, "plants": validation.plant_names(conn),
                    "period": [first, last]}
        found = await _read(datasette, check)
        return {"mx": {
            "query": name,
            "params": params,
            "submitted": submitted or not params,
            "problems": found["problems"],
            "has_error": any(p["level"] == "error" for p in found["problems"]),
            "error_fields": {p["field"] for p in found["problems"] if p["level"] == "error"},
            "empty_message": validation.EMPTY_MESSAGES.get(name, "The query ran and returned no rows."),
            "help": validation.PARAM_HELP,
            "plants": found["plants"],
            "period": found["period"],
        }}
    return inner


# ------------------------------------------- data formats (.json, .csv, ...)
#
# The template hook above only runs for the HTML page. Datasette also
# serves every canned query as /machinex/<query>.json and .csv, and those
# responses are built without a template, so before this guard
# /machinex/q1_morning_risk_list.json?as_of=2015-02-30+06:00:00 returned the
# rows for 2 March (SQLite rolls an impossible date forward). The guard
# applies the same checks to every data format: an error gives HTTP 400 and
# the same messages, and the query does not run; warnings are passed on in
# the X-MachineX-Warning header and the result is returned unchanged.

DATA_PATH_RE = re.compile(r"/" + DB_NAME + r"/(?P<query>\w+)\.(?P<ext>\w+)$")


def _header_text(text: str) -> str:
    """HTTP header values must be ASCII: keep the message readable."""
    return text.encode("ascii", "backslashreplace").decode("ascii").replace("\n", " ")


async def _data_format_problems(datasette, scope):
    """(query_name, ext, problems) for a canned-query data request, else None."""
    m = DATA_PATH_RE.search(scope.get("path", ""))
    if not m:
        return None
    name = m.group("query")
    queries = datasette.metadata("queries", database=DB_NAME) or {}
    params = (queries.get(name) or {}).get("params") or []
    if not params:
        return None
    qs = parse_qs(scope.get("query_string", b"").decode("utf-8", "replace"), keep_blank_values=True)
    # A data request is always an answer (there is no form to fill in
    # first), so a missing value is checked like an empty one.
    values = {p: (qs.get(p) or [""])[0] for p in params}
    problems = await _read(datasette, lambda c: validation.validate_query_params(c, name, values))
    return name, m.group("ext"), problems


@hookimpl
def asgi_wrapper(datasette):
    def wrap(app):
        async def guarded(scope, receive, send):
            found = None
            if scope.get("type") == "http" and scope.get("method", "GET") in ("GET", "HEAD"):
                found = await _data_format_problems(datasette, scope)
            if not found or not found[2]:
                return await app(scope, receive, send)
            name, ext, problems = found
            errors = [p for p in problems if p["level"] == "error"]
            if errors:
                message = " ".join(p["message"] for p in errors)
                if ext == "json":
                    body = json.dumps({"ok": False, "database": DB_NAME, "query_name": name,
                                       "status": 400, "title": "Invalid input", "error": message,
                                       "problems": problems}, ensure_ascii=False)
                    resp = Response(body, status=400, content_type="application/json; charset=utf-8")
                else:
                    resp = Response("Invalid input: " + message + "\n", status=400,
                                    content_type="text/plain; charset=utf-8")
                return await resp.asgi_send(send)
            warning = _header_text(" ".join(p["message"] for p in problems))

            async def send_with_warning(event):
                if event.get("type") == "http.response.start":
                    event = dict(event, headers=list(event.get("headers") or [])
                                 + [[b"x-machinex-warning", warning.encode("ascii")]])
                await send(event)
            return await app(scope, receive, send_with_warning)
        return guarded
    return wrap


@hookimpl
def menu_links(datasette, actor, request):
    return [
        {"href": datasette.urls.path("/-/work-orders"), "label": "Work orders"},
        {"href": datasette.urls.path(f"/{DB_NAME}/q1_morning_risk_list"), "label": "Q1 morning risk list"},
    ]


# ---------------------------------------------------------- work-order pages

async def _render(datasette, request, template, context, status=200):
    context = {"can_write": can_write(request), **context}
    html = await datasette.render_template(template, context, request=request)
    return Response.html(html, status=status)


async def list_view(datasette, request):
    status = request.args.get("status", "")
    if status not in ("",) + work_orders.STATUSES:
        status = ""
    found = await _read(datasette, lambda c: {
        "orders": work_orders.rows(c, work_orders.SQL["wo1_work_orders"], {"status": status}),
        "trigger": work_orders.trigger_installed(c)})
    return await _render(datasette, request, "mx_work_orders.html", {
        "orders": found["orders"], "status": status, "statuses": work_orders.STATUSES,
        "trigger": found["trigger"]})


async def _new_form_context(datasette, form, error=None, db_message=None, field=None):
    def load(c):
        ctx = {"machines": work_orders.machines(c), "technicians": [], "alerts": [],
               "machine": None, "period": validation.data_period(c)}
        mid = (form.get("machine_id") or "").strip()
        if mid.isdigit():
            ctx["machine"] = next((m for m in ctx["machines"] if m["machine_id"] == int(mid)), None)
            if ctx["machine"]:
                ctx["technicians"] = work_orders.eligible_technicians(c, int(mid))
                ctx["alerts"] = work_orders.machine_alerts(c, int(mid))
        return ctx
    ctx = await _read(datasette, load)
    ctx.update(form=form, error=error, db_message=db_message, field=field,
               explanation=work_orders.explain(db_message) if db_message else None)
    return ctx


async def new_view(datasette, request):
    if request.method == "POST":
        if not can_write(request):
            return _forbidden(datasette, request)
        form = dict(await request.post_vars())
        form.pop("csrftoken", None)
        try:
            new_id = await _write(datasette, lambda c: work_orders.create(c, form))
        except work_orders.Rejected as r:
            ctx = await _new_form_context(datasette, form, r.message, r.db_message, r.field)
            return await _render(datasette, request, "mx_work_order_new.html", ctx, status=400)
        return Response.redirect(datasette.urls.path(f"/-/work-orders/{new_id}?created=1"))
    form = {k: request.args.get(k, "") for k in ("machine_id", "title", "description", "requested_ts",
                                                 "technician_id", "request_source", "alert_id")}
    if not form["requested_ts"]:
        form["requested_ts"] = "2015-03-31 06:00:00"
    ctx = await _new_form_context(datasette, form)
    return await _render(datasette, request, "mx_work_order_new.html", ctx)


async def _detail_context(datasette, wo_id):
    order = await _read(datasette, lambda c: {
        "order": work_orders.get(c, wo_id), "trigger": work_orders.trigger_installed(c)})
    if order["order"] is None:
        return None
    legal = await _write(datasette, lambda c: work_orders.legal_next_statuses(c, wo_id))
    techs = await _read(datasette, lambda c: work_orders.eligible_technicians(c, order["order"]["machine_id"]))
    o = order["order"]
    last_ts = max(t for t in (o["requested_ts"], o["planned_ts"], o["started_ts"],
                              o["completed_ts"], o["closed_ts"]) if t)
    return {"order": o, "trigger": order["trigger"], "legal": legal, "technicians": techs,
            "allowed": [s for s in work_orders.STATUSES if legal.get(s)],
            "refused": [s for s in work_orders.STATUSES if s in legal and not legal[s]],
            "last_ts": last_ts, "statuses": work_orders.STATUSES}


async def detail_view(datasette, request):
    wo_id = int(request.url_vars["id"])
    ctx = await _detail_context(datasette, wo_id)
    if ctx is None:
        return await _render(datasette, request, "mx_work_orders.html", {
            "orders": [], "status": "", "statuses": work_orders.STATUSES, "trigger": True,
            "error": f"No work order exists with ID {wo_id}."}, status=404)
    ctx.update(created=request.args.get("created"), moved=request.args.get("moved"), form={})
    return await _render(datasette, request, "mx_work_order.html", ctx)


async def status_view(datasette, request):
    wo_id = int(request.url_vars["id"])
    if request.method != "POST":
        return Response.redirect(datasette.urls.path(f"/-/work-orders/{wo_id}"))
    if not can_write(request):
        return _forbidden(datasette, request)
    form = dict(await request.post_vars())
    form.pop("csrftoken", None)
    try:
        moved = await _write(datasette, lambda c: work_orders.change_status(c, wo_id, form))
    except work_orders.Rejected as r:
        ctx = await _detail_context(datasette, wo_id)
        if ctx is None:
            return Response.html(f"<p>No work order exists with ID {wo_id}.</p>", status=404)
        ctx.update(error=r.message, db_message=r.db_message, field=r.field, form=form,
                   explanation=work_orders.explain(r.db_message) if r.db_message else None)
        return await _render(datasette, request, "mx_work_order.html", ctx, status=400)
    return Response.redirect(datasette.urls.path(
        f"/-/work-orders/{wo_id}?moved={moved['before']}-{moved['after']}"))


@hookimpl
def register_routes():
    return [
        (r"^/-/work-orders$", list_view),
        (r"^/-/work-orders/new$", new_view),
        (r"^/-/work-orders/(?P<id>\d{1,9})$", detail_view),
        (r"^/-/work-orders/(?P<id>\d{1,9})/status$", status_view),
    ]
