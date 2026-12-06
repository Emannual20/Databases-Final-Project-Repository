"""
The group's official queries (MachineX-schema/queries.sql, Person 4) as forms
inside the extended application (Person 7, T-09 / T-27).

Nothing is copied: the query definitions are read from queries.sql with
serve.py's own parser (load_queries), and the input checks and messages come
from MachineX-schema/interface/validation.py, the same code the Datasette
interface (serve.py) uses. A query added or changed in queries.sql appears
here and in Datasette alike.

Only these fixed, named queries can run, on the request's read-only
connection (mode=ro), with the submitted values as bound parameters
(:name). No SQL text is ever taken from a request, so public visitors can
run every official query but cannot execute arbitrary SQL.
"""
import importlib.util
import re
import sys
from pathlib import Path

from .common import BadRequest

SCHEMA_DIR = Path(__file__).resolve().parents[3] / "MachineX-schema"
QUERIES_FILE = SCHEMA_DIR / "queries.sql"
MAX_ROWS = 1000


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


serve = _load("_mx_serve", SCHEMA_DIR / "serve.py")                      # load_queries only; nothing is started
validation = _load("_mx_validation", SCHEMA_DIR / "interface" / "validation.py")


def queries() -> dict:
    """{name: {"title", "sql", "params", "description"}} from queries.sql, read on every call
    so an edited queries.sql is used without a restart."""
    return serve.load_queries(QUERIES_FILE)


def _optional(sql: str, param: str) -> bool:
    """A parameter is optional when the query itself says so: (:p = '' OR ...)."""
    return re.search(rf":{param}\s*=\s*''", sql) is not None


def _number(name: str) -> str:
    m = re.match(r"q(\d+)_", name)
    return f"Q{m.group(1)}" if m else name


def api_catalog(conn, req):
    out = []
    for name, q in queries().items():
        out.append({
            "name": name, "number": _number(name), "title": q["title"], "description": q.get("description", ""),
            "sql": q["sql"],
            "params": [{"name": p, "required": (not _optional(q["sql"], p)) or name in validation.PLANT_REQUIRED,
                        "help": validation.PARAM_HELP.get(p, "")} for p in q["params"]],
            "empty_message": validation.EMPTY_MESSAGES.get(name)})
    machines = [dict(r) for r in conn.execute("""
        SELECT m.machine_id, m.machine_name, p.city AS plant FROM machine m JOIN plant p ON p.plant_id = m.plant_id
        ORDER BY p.plant_id, m.machine_name""")]
    return {"queries": out, "plants": validation.plant_names(conn), "machines": machines,
            "period": list(validation.data_period(conn)), "source": "MachineX-schema/queries.sql"}


def api_run(conn, req):
    name = req.query.get("query") or ""
    q = queries().get(name)
    if q is None:
        raise BadRequest(f"There is no official query called '{name[:60]}'. Choose one from the list.")
    params = {p: (req.query.get(p) or "").strip() for p in q["params"]}
    problems = [dict(p) for p in validation.validate_query_params(conn, name, params)]
    base = {"query": name, "number": _number(name), "title": q["title"], "params": params, "problems": problems}
    if any(p["level"] == "error" for p in problems):
        return {**base, "ran": False, "columns": [], "rows": [], "row_count": None}
    cur = conn.execute(q["sql"], params)                       # bound parameters, read-only connection
    columns = [d[0] for d in cur.description]
    data = [list(r) for r in cur.fetchmany(MAX_ROWS + 1)]
    return {**base, "ran": True, "columns": columns, "rows": data[:MAX_ROWS], "row_count": min(len(data), MAX_ROWS),
            "truncated": len(data) > MAX_ROWS,
            "empty_message": None if data else validation.EMPTY_MESSAGES.get(name, "The query returned no rows.")}
