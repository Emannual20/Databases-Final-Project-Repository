"""
serve.py  |  Owner: Person 7 (Interface owner)

Opens machinex.db in Datasette with every query from queries.sql as a
canned query (a form with one field per :parameter). Datasette binds the
form values as parameters, so user input never becomes part of the SQL.

Run from the project root:
    uv run python serve.py            # then open http://127.0.0.1:8001
    uv run python serve.py --open     # also opens the browser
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

NAME_RE = re.compile(r"^-- name:\s*(\w+)\s*$")
TITLE_RE = re.compile(r"^-- title:\s*(.+?)\s*$")
PARAMS_RE = re.compile(r"^-- params:\s*(.*?)\s*$")


def load_queries(path: Path = QUERIES_FILE) -> dict:
    """Parse queries.sql into {name: {"title", "params", "sql"}}.

    A query runs from its '-- name:' line to the next one. Comment lines are
    kept out of the SQL; the trailing semicolon is removed (Datasette wants
    a single statement without it).
    """
    queries, current = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        if m := NAME_RE.match(line):
            current = queries.setdefault(m.group(1), {"title": m.group(1), "params": [], "lines": []})
            continue
        if current is None:
            continue
        if m := TITLE_RE.match(line):
            current["title"] = m.group(1)
        elif m := PARAMS_RE.match(line):
            current["params"] = [p.strip() for p in m.group(1).split(",") if p.strip()]
        elif not line.lstrip().startswith("--"):
            current["lines"].append(line)
    for q in queries.values():
        q["sql"] = "\n".join(q.pop("lines")).strip().rstrip(";").strip()
    return queries


def build_metadata(queries: dict) -> dict:
    canned = {
        name: {"title": q["title"], "sql": q["sql"], "params": q["params"]}
        for name, q in queries.items()
    }
    return {
        "title": "MachineX: maintenance intelligence for RICE & SHINE",
        "description": ("Five plants, 100 machines, one SQLite file. Start with Q1 "
                        "with as_of 2015-03-31 06:00:00 and an empty plant field."),
        "databases": {"machinex": {"queries": canned}},
    }


def main() -> int:
    if not DB_FILE.exists():
        print("machinex.db not found. Build it first: uv run python ingest.py")
        return 1
    meta = build_metadata(load_queries())
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
        meta_path = f.name
    cmd = [sys.executable, "-m", "datasette", str(DB_FILE), "-m", meta_path, *sys.argv[1:]]
    print(f"Serving {DB_FILE.name} with {len(meta['databases']['machinex']['queries'])} canned queries")
    try:
        return subprocess.call(cmd)
    except KeyboardInterrupt:
        return 0
    finally:
        Path(meta_path).unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
