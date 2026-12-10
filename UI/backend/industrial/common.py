"""
Shared helpers for the industrial-intelligence modules: request parsing,
the as_of boundary, period windows and provenance labels.

Time model (one rule for every module):
  * as_of is a data-time moment 'YYYY-MM-DD HH:MM:SS'. The UI sends the
    selected day; the moment is that day's 06:00 reading, the same moment
    the original daily check-in uses (predictive.as_of).
  * A period is [period_from, as_of]. Nothing after as_of is read for a
    prediction or a "current" value. Retrospective views that show what
    happened later must ask for it explicitly (retrospective=1) and are
    labelled as such in the response.
"""
import threading
import time
from datetime import date, datetime, timedelta

import predictive

TS_FMT = "%Y-%m-%d %H:%M:%S"
DB_PATH = None          # set by app.main() so database pages can show the file in use
DATA_START = "2015-01-01 06:00:00"
DATA_END = "2016-01-01 06:00:00"
METRICS = ("volt", "rotate", "pressure", "vibration")
METRIC_LABELS = {"volt": "Voltage", "rotate": "Rotation", "pressure": "Pressure", "vibration": "Vibration"}
# Units are not stated in the source (docs/data-contract.md).
METRIC_UNITS = {m: "unit not stated in source" for m in METRICS}

PROVENANCE = {
    "historical_source": "Historical source dataset",
    "derived": "Derived from historical dataset",
    "simulated": "Simulated operational scenario",
    "user_entered": "User-entered",
    "configured": "Configured assumption",
    "unknown": "Unknown",
}

PERIODS = {"24h": 1, "7d": 7, "30d": 30, "90d": 90, "all": None}


def db_state(db_path=None):
    """(path, size, mtime) of the database file and of its -wal file: changes whenever a write is committed."""
    import os
    p = db_path if db_path is not None else DB_PATH
    if p is None:
        return None
    out = [str(p)]
    for f in (str(p), str(p) + "-wal"):
        try:
            st = os.stat(f)
            out += [st.st_size, st.st_mtime_ns]
        except OSError:
            out += [None, None]
    return tuple(out)


_CACHE = {}
_CACHE_LOCKS = {}
_CACHE_GUARD = threading.Lock()
CACHE_TTL = 600
CACHE_MAX = 32


def cached(name: str, args: tuple, compute, db_path=None, ttl: int = CACHE_TTL) -> dict:
    """Result cache for expensive public GETs (risk evaluation, OEE, integrity check). Keyed on the endpoint, its
    validated arguments and the database file state, so any committed write recomputes; one lock per endpoint, so
    simultaneous identical requests run the computation once instead of all at the same time."""
    state = db_state(db_path)
    if state is None:
        return {**compute(), "cached": False}
    key = (name, args, state)
    with _CACHE_GUARD:
        lock = _CACHE_LOCKS.setdefault(name, threading.Lock())
    with lock:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < ttl:
            return {**hit[1], "cached": True, "cached_age_s": round(time.time() - hit[0])}
        out = compute()
        with _CACHE_GUARD:
            for k in [k for k in _CACHE if k[0] == name and k[2] != state]:
                del _CACHE[k]                       # results for an older file state are useless
            if len(_CACHE) >= CACHE_MAX:
                del _CACHE[min(_CACHE, key=lambda k: _CACHE[k][0])]
            _CACHE[key] = (time.time(), out)
        return {**out, "cached": False}


class BadRequest(Exception):
    pass


class NotFound(Exception):
    pass


def ts(dt: datetime) -> str:
    return dt.strftime(TS_FMT)


def parse_ts(text: str) -> datetime:
    return datetime.strptime(text, TS_FMT)


def as_of_from(query: dict) -> str:
    """The as_of moment from ?as_of=YYYY-MM-DD (06:00 of that day) or a full timestamp."""
    raw = (query.get("as_of") or "").strip()
    if not raw:
        return predictive.as_of(predictive.DEFAULT_DAY)
    try:
        if len(raw) == 10:
            value = f"{date.fromisoformat(raw).isoformat()} {predictive.READING_TIME}"
        else:
            value = ts(datetime.fromisoformat(raw.replace("T", " ")))
    except ValueError:
        raise BadRequest(f"bad as_of {raw!r}: use YYYY-MM-DD or YYYY-MM-DD HH:MM:SS")
    if not DATA_START <= value <= DATA_END:
        raise BadRequest(f"as_of must be between {DATA_START} and {DATA_END}")
    return value


def report_day(as_of: str) -> str:
    """Report day whose 24 h window ends at as_of (sensor_day key)."""
    dt = parse_ts(as_of) - timedelta(hours=6, seconds=1) + timedelta(days=1)
    return dt.date().isoformat()


def period_from(query: dict, as_of: str) -> tuple:
    """(from_ts, to_ts) for ?period=24h|7d|30d|90d|all|custom (&from=&to=).
    to_ts never passes as_of unless retrospective=1."""
    period = (query.get("period") or "7d").strip()
    retro = query.get("retrospective") in ("1", "true")
    end = as_of
    if period == "custom":
        f, t = query.get("from"), query.get("to")
        if not f or not t:
            raise BadRequest("period=custom needs from and to (YYYY-MM-DD)")
        try:
            start = f"{date.fromisoformat(f).isoformat()} 00:00:00"
            end = ts(datetime.fromisoformat(t) + timedelta(days=1)) if len(t) == 10 else ts(datetime.fromisoformat(t))
        except ValueError:
            raise BadRequest("from/to must be YYYY-MM-DD")
        if start >= end:
            raise BadRequest("from must be before to")
        if end > as_of and not retro:
            end = as_of           # clamp: no data after the as_of boundary
        if start >= end:
            raise BadRequest("the custom range starts after as_of; pick an earlier from date or a later as_of")
        return max(start, "2014-06-01 00:00:00"), end
    if period not in PERIODS:
        raise BadRequest(f"period must be one of {', '.join(PERIODS)} or custom")
    days = PERIODS[period]
    start = "2014-06-01 00:00:00" if days is None else ts(parse_ts(as_of) - timedelta(days=days))
    if retro and days is not None:
        end = ts(parse_ts(as_of) + timedelta(days=days))
    return start, end


def int_arg(query: dict, key: str, default=None, lo=None, hi=None):
    raw = query.get(key)
    if raw in (None, ""):
        return default
    try:
        v = int(raw)
    except ValueError:
        raise BadRequest(f"{key} must be an integer")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise BadRequest(f"{key} must be between {lo} and {hi}")
    return v


def id_list(query: dict, key: str, max_items: int = 12) -> list:
    raw = (query.get(key) or "").strip()
    if not raw:
        return []
    try:
        ids = [int(x) for x in raw.split(",") if x.strip()]
    except ValueError:
        raise BadRequest(f"{key} must be a comma-separated list of integers")
    if len(ids) > max_items:
        raise BadRequest(f"at most {max_items} ids in {key}")
    return list(dict.fromkeys(ids))


def choice(query: dict, key: str, options, default):
    v = (query.get(key) or default)
    if v not in options:
        raise BadRequest(f"{key} must be one of {', '.join(options)}")
    return v


def rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def one(conn, sql, params=()):
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else None


def has_table(conn, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def require_extension(conn):
    if not has_table(conn, "sensor_day"):
        raise BadRequest("this database has not been migrated to schema v4; run: "
                         "python UI/backend/industrial/migrate.py --db <dev db>")


def machine_or_404(conn, machine_id: int) -> dict:
    m = one(conn, """
        SELECT m.machine_id, m.machine_name, m.model, m.age_years, m.plant_id,
               mt.name AS machine_type, mt.short_name, p.city
        FROM machine m JOIN machine_type mt ON mt.source_model = m.model
        JOIN plant p ON p.plant_id = m.plant_id WHERE m.machine_id = ?""", (machine_id,))
    if m is None:
        raise NotFound(f"machine {machine_id} not found")
    return m


def scenario_from(conn, query: dict, required: bool = False):
    """The selected simulated scenario (row) or None in historical mode."""
    sid = int_arg(query, "scenario")
    if sid is None:
        if required:
            raise BadRequest("this view needs ?scenario=<id> (Operational Simulation mode)")
        return None
    if not has_table(conn, "operational_scenario"):
        raise BadRequest("no scenario tables: migrate the database to v4 first")
    s = one(conn, "SELECT * FROM operational_scenario WHERE scenario_id = ?", (sid,))
    if s is None:
        raise NotFound(f"scenario {sid} not found")
    if s["status"] != "ready":
        raise BadRequest(f"scenario {sid} is {s['status']}")
    return s


def meta(as_of=None, provenance=("historical_source",), **extra) -> dict:
    """Common response envelope fields."""
    out = {"provenance": [{"code": p, "label": PROVENANCE[p]} for p in provenance]}
    if as_of:
        out["as_of"] = as_of
    out.update(extra)
    return out
