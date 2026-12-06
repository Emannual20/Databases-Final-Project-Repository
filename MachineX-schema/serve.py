"""
serve.py  |  Owner: Person 7 (Interface owner)

Opens machinex.db in Datasette with every query from queries.sql as a
canned query (a form with one field per :parameter). Datasette binds the
form values as parameters, so user input never becomes part of the SQL.

It also loads the MachineX interface plugin (plugins/, templates/):
clear messages for bad input on every form (T-27) and the work-order
pages under /-/work-orders (T-18), whose SQL is in work_orders.sql.

Run from the project root:
    uv run python serve.py --open     # opens the browser, signed in
    uv run python serve.py            # then open the sign-in link it prints
    uv run python serve.py --read-only            # nobody can change work orders
    uv run python serve.py --db demo.db --open    # serve another database file

Writing (creating and changing work orders) is allowed only for the
signed-in user. serve.py starts Datasette with --root: Datasette prints a
one-time link that signs the browser in, and --open opens that link. A
browser without that cookie can read everything but every write is refused.
Any other option is passed on to Datasette (for example --port 8002).
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_FILE = ROOT / "machinex.db"
QUERIES_FILE = ROOT / "queries.sql"
WORK_ORDERS_FILE = ROOT / "work_orders.sql"
PLUGINS_DIR = ROOT / "plugins"
TEMPLATES_DIR = ROOT / "templates"

NAME_RE = re.compile(r"^-- name:\s*(\w+)\s*$")
TITLE_RE = re.compile(r"^-- title:\s*(.+?)\s*$")
PARAMS_RE = re.compile(r"^-- params:\s*(.*?)\s*$")
# Read statements of work_orders.sql that also become query forms.
WORK_ORDER_FORM_RE = re.compile(r"^wo\d+_")


def load_queries(path: Path = QUERIES_FILE) -> dict:
    """Parse queries.sql into {name: {"title", "params", "description", "sql"}}.

    A query runs from its '-- name:' line to the next one. Comment lines are
    kept out of the SQL; the comment lines after the title and params lines
    become the description shown above the form. The trailing semicolon is
    removed (Datasette wants a single statement without it).
    """
    queries, current = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        if m := NAME_RE.match(line):
            current = queries.setdefault(m.group(1), {"title": m.group(1), "params": [],
                                                      "notes": [], "lines": []})
            continue
        if current is None:
            continue
        if m := TITLE_RE.match(line):
            current["title"] = m.group(1)
        elif m := PARAMS_RE.match(line):
            current["params"] = [p.strip() for p in m.group(1).split(",") if p.strip()]
        elif line.lstrip().startswith("--"):
            if not current["lines"]:
                current["notes"].append(line.lstrip()[2:].strip())
        else:
            current["lines"].append(line)
    for q in queries.values():
        q["sql"] = "\n".join(q.pop("lines")).strip().rstrip(";").strip()
        q["description"] = " ".join(n for n in q.pop("notes") if n)
    return queries


def work_order_forms(path: Path = WORK_ORDERS_FILE) -> dict:
    """The read-only statements of work_orders.sql that are shown as forms."""
    if not path.exists():
        return {}
    return {name: q for name, q in load_queries(path).items() if WORK_ORDER_FORM_RE.match(name)}


def build_metadata(queries: dict) -> dict:
    canned = {}
    for name, q in queries.items():
        entry = {"title": q["title"], "sql": q["sql"], "params": q["params"]}
        if q.get("description"):
            entry["description"] = q["description"]
        canned[name] = entry
    return {
        "title": "MachineX: maintenance intelligence for RICE & SHINE",
        "description_html": (
            "Five plants, 100 machines, one SQLite file. Start with "
            "<a href=\"/machinex/q1_morning_risk_list?as_of=2015-03-31+06%3A00%3A00&amp;plant=\">Q1</a> "
            "with as_of 2015-03-31 06:00:00 and an empty plant field. "
            "Create and follow work orders on the <a href=\"/-/work-orders\">Work orders</a> page."),
        "databases": {"machinex": {"queries": canned}},
    }


def datasette_command(db_file: Path, meta_path: str, extra: list, read_only: bool) -> list:
    cmd = [sys.executable, "-m", "datasette", str(db_file), "-m", meta_path,
           "--plugins-dir", str(PLUGINS_DIR), "--template-dir", str(TEMPLATES_DIR)]
    if not read_only:
        cmd.append("--root")
    return cmd + extra


def parse_args(argv: list):
    """Take serve.py's own options out of argv; the rest goes to Datasette."""
    db_file, read_only, extra, i = DB_FILE, False, [], 0
    while i < len(argv):
        a = argv[i]
        if a == "--db" and i + 1 < len(argv):
            db_file = Path(argv[i + 1]).resolve()
            i += 2
            continue
        if a == "--read-only":
            read_only = True
        else:
            extra.append(a)
        i += 1
    return db_file, read_only, extra


def main(argv=None) -> int:
    db_file, read_only, extra = parse_args(sys.argv[1:] if argv is None else argv)
    if not db_file.exists():
        print(f"{db_file.name} not found. Build it first: uv run python ingest.py")
        return 1
    if db_file.stem != "machinex":
        # Datasette names the database after the file; the forms and pages use "machinex".
        print(f"The database file must be called machinex.db (got {db_file.name}). "
              "Put a demo copy in its own folder, for example demo/machinex.db.")
        return 1
    queries = load_queries()
    queries.update(work_order_forms())
    meta = build_metadata(queries)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
        meta_path = f.name
    cmd = datasette_command(db_file, meta_path, extra, read_only)
    print(f"Serving {db_file} with {len(meta['databases']['machinex']['queries'])} canned queries")
    print("Work orders: read-only for everyone" if read_only else
          "Work orders: only the browser signed in with the link below can change them")
    try:
        return subprocess.call(cmd)
    except KeyboardInterrupt:
        return 0
    finally:
        Path(meta_path).unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
