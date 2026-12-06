"""
Reproducible operational-scenario generator (Operational Simulation mode).

WHY IT EXISTS. The historical dataset records WHEN things happened (hourly
telemetry, error/failure/maintenance timestamps) but not HOW LONG: there are
no shift calendars, primary machine states, repair durations, ideal cycle
times or part counters. OEE and MTTR need those. This module creates them
as an explicitly SIMULATED scenario, stored with its seed and parameters,
never mixed with the source tables.

WHAT IS ANCHORED TO HISTORY (and what is not):
  * Every recorded failure_event in range opens a FAULT episode at its
    recorded timestamp. The DURATION (technician wait, repair, parts wait,
    restart) is simulated.
  * A maintenance_event with the same machine, component and timestamp as a
    failure is linked to that fault as its repair record (743 of 761
    failures have one). The generator never assumes that the NEXT
    maintenance timestamp ends an earlier failure.
  * Other maintenance_events become planned MAINTENANCE episodes at their
    timestamp, again with simulated duration.
  * Mornings where the original rule model raises an INSPECTION task
    (drift without the matching error, derived from sensor_day) get a short
    INSPECTION stop in the first shift.
  * Shifts, breaks, setups, changeovers, idle time, minor stoppages, data
    gaps, performance and rejects are fully simulated from the parameters.

ALGORITHM (deterministic for equal seed + parameters + scope):
  1. Anchors per machine with rng("seed:machine:anchors").
  2. One GLOBAL chronological pass assigns technicians who cover the plant
     (specialty match preferred, the original check-in's ordering) using
     each technician's busy-until time, so waiting for a technician comes
     from real contention, not from a constant. A machine cannot start a
     second stop before its first one ends (sequential repairs).
  3. Per machine with rng("seed:machine:timeline"), the range is cut at
     every shift, break and episode edge; each elementary slot is labelled
     BREAK > episode state > in-shift free time > OFFLINE (that priority),
     and free shift time is filled with SETUP / RUN / CHANGEOVER / IDLE /
     minor FAULT / UNKNOWN pieces. Parts are counted only on RUN pieces.
  4. Everything is written in ONE transaction; the database triggers reject
     overlaps, production outside RUN and rejects > total. A validation
     report and a SHA-256 fingerprint of the generated rows are stored.
"""
import hashlib
import json
import math
import random
import time
from copy import deepcopy
from datetime import date, datetime, timedelta

from .common import BadRequest, rows

GENERATOR_VERSION = "mx-opsgen/1.1"   # 1.1: D-10..D-13 corrections (see docs/industrial-intelligence/methodology.md)
EPOCH = datetime(2014, 1, 1)
SPECIALTY_OF_COMPONENT = {"comp1": "Electrical", "comp2": "Mechanical", "comp3": "Hydraulics", "comp4": "Vibration analysis"}

# ---------------------------------------------------------------------
# Parameters. Every number here is an ASSUMPTION for a fictional company,
# documented in docs/industrial-intelligence/generator.md; none was measured.
# Durations: [median minutes, lognormal sigma].
# ---------------------------------------------------------------------
_TWO_SHIFTS = [
    {"code": "MORNING", "name": "Morning", "start": "06:00", "minutes": 480, "weekdays": "12345",
     "breaks": [{"offset": 240, "minutes": 30}]},
    {"code": "AFTERNOON", "name": "Afternoon", "start": "14:00", "minutes": 480, "weekdays": "12345",
     "breaks": [{"offset": 240, "minutes": 30}]},
]
DEFAULT_SHIFTS = {
    "1": deepcopy(_TWO_SHIFTS),
    "2": deepcopy(_TWO_SHIFTS) + [
        {"code": "NIGHT", "name": "Night", "start": "22:00", "minutes": 480, "weekdays": "12345",
         "breaks": [{"offset": 240, "minutes": 30}]}],
    "3": deepcopy(_TWO_SHIFTS),
    "4": deepcopy(_TWO_SHIFTS),
    "5": [{"code": "DAY", "name": "Day", "start": "07:00", "minutes": 510, "weekdays": "12345",
           "breaks": [{"offset": 180, "minutes": 15}, {"offset": 300, "minutes": 15}]}],
}

BASE_PARAMS = {
    "shifts_by_plant": DEFAULT_SHIFTS,
    # Which product runs where is NOT a parameter: it comes from the
    # product_operation table (case rule: a series is assembled at exactly
    # one plant). Ideal cycle times per station operation (assumptions):
    "ideal_cycle_s": {
        "model1": {"GBX-HOUSING": 420, "DRV-SHAFT": 240, "MET-PART": 180},
        "model2": {"TEST-GBX": 900, "TEST-RST": 1200, "TEST-RSD": 1080, "TEST-RSC": 960},
        "model3": {"ASM-RST": 180, "ASM-RSD": 150, "ASM-HEADER": 210, "ASM-RSH": 240},
        "model4": {"LINE-RST": 300, "LINE-RSD": 270, "LINE-RSC": 330, "LINE-RSH": 420,
                   "FIT-RSD": 360, "FIT-RSC": 390},
    },
    "performance_mean": {"model1": 0.93, "model2": 0.90, "model3": 0.92, "model4": 0.94},
    "performance_concentration": 250,          # Beta(a, b) with a + b = this
    "reject_rate": {"model1": 0.018, "model2": 0.030, "model3": 0.012, "model4": 0.008},
    "setup_probability": 0.9,
    "setup_min": {"model1": [25, 0.35], "model2": [15, 0.35], "model3": [12, 0.30], "model4": [8, 0.30]},
    "changeovers_per_shift": {"model1": 0.7, "model2": 0.4, "model3": 0.5, "model4": 0.0},
    "changeover_min": [18, 0.40],
    "idle_per_shift": 0.9,
    "idle_min": [12, 0.60],
    "minor_stops_per_shift": 0.25,
    "minor_stop_min": [9, 0.50],
    "unknown_gaps_per_shift": 0.03,
    "unknown_gap_min": [25, 0.50],
    "technician_response_min": [20, 0.50],      # travel/notice time before work can start
    "repair_min": {"comp1": [95, 0.45], "comp2": [140, 0.45], "comp3": [110, 0.45], "comp4": [120, 0.45]},
    "specialty_mismatch_factor": 1.25,          # a fallback (non-specialist) repair takes longer
    "specialist_max_wait_min": 120,            # how long a stop waits for a qualified specialist
    "parts_wait_probability": 0.22,
    "parts_wait_min": [150, 0.70],
    "restart_min": [15, 0.40],
    "maintenance_min": [70, 0.40],
    "maintenance_restart_min": [10, 0.30],
    "inspection_min": [30, 0.40],
    "inspection_offset_min": [60, 0.40],
    "inspections_from_rule_model": True,
    "active_technicians": None,                # None = all; or a list of technician ids
}

PROFILES = {
    "normal": {"name": "Normal operation", "description": "Baseline assumptions.", "overrides": {}},
    "high_reliability": {
        "name": "High machine reliability",
        "description": "Fewer minor stops, faster repairs, technicians close by.",
        "overrides": {"minor_stops_per_shift": 0.08, "idle_per_shift": 0.5,
                      "technician_response_min": [10, 0.4], "parts_wait_probability": 0.08,
                      "repair_scale": 0.75}},
    "frequent_breakdowns": {
        "name": "Frequent breakdowns",
        "description": "Four times the minor stoppages, longer repairs.",
        "overrides": {"minor_stops_per_shift": 1.0, "minor_stop_min": [14, 0.6], "repair_scale": 1.3}},
    "extended_maintenance": {
        "name": "Extended maintenance",
        "description": "Planned maintenance and inspections take twice as long.",
        "overrides": {"maintenance_min": [140, 0.4], "inspection_min": [60, 0.4]}},
    "technician_shortage": {
        "name": "Technician shortage",
        "description": "Only four technicians active: Tom Brown and Murat Yilmaz (Gütersloh), Petra Lange (all NRW plants) and Thomas Huber (Frankfurt).",
        "overrides": {"active_technicians": [1, 2, 6, 7], "technician_response_min": [35, 0.5]}},
    "spare_parts_delays": {
        "name": "Spare-parts delays",
        "description": "Half of the repairs wait for parts, and waits are long.",
        "overrides": {"parts_wait_probability": 0.5, "parts_wait_min": [360, 0.6]}},
    "high_rejects": {
        "name": "Increased reject rate",
        "description": "Three times the baseline scrap rates.",
        "overrides": {"reject_scale": 3.0}},
    "long_setups": {
        "name": "Extended setup times",
        "description": "Setups and changeovers take twice as long.",
        "overrides": {"setup_scale": 2.0, "changeover_min": [36, 0.4]}},
    "disturbances": {
        "name": "Production disturbances",
        "description": "More idle time, minor stops and data gaps; slower cycles.",
        "overrides": {"idle_per_shift": 2.5, "minor_stops_per_shift": 0.6, "unknown_gaps_per_shift": 0.15,
                      "performance_shift": -0.07}},
}


def build_params(profile: str, overrides=None) -> dict:
    if profile not in PROFILES:
        raise BadRequest(f"profile must be one of {', '.join(PROFILES)}")
    p = deepcopy(BASE_PARAMS)
    p.update(deepcopy(PROFILES[profile]["overrides"]))
    for k, v in (overrides or {}).items():
        if k not in p and k not in ("repair_scale", "reject_scale", "setup_scale", "performance_shift"):
            raise BadRequest(f"unknown parameter {k!r}")
        p[k] = v
    validate_params(p)
    return p


def _hhmm(text) -> int:
    try:
        h, m = str(text).split(":")
        v = int(h) * 60 + int(m)
    except ValueError:
        raise BadRequest(f"bad shift start {text!r}: use HH:MM")
    if not 0 <= v < 1440:
        raise BadRequest(f"bad shift start {text!r}")
    return v


def validate_params(p: dict):
    """Reject parameter sets that would produce invalid timelines."""
    shifts = p.get("shifts_by_plant")
    if not isinstance(shifts, dict) or not shifts:
        raise BadRequest("shifts_by_plant must map plant ids to shift lists")
    for plant, lst in shifts.items():
        if not isinstance(lst, list):
            raise BadRequest(f"shifts for plant {plant} must be a list")
        weekly = []   # minutes since Monday 00:00, two weeks to catch wrap-around
        codes = set()
        for s in lst:
            code = s.get("code")
            if code not in ("MORNING", "AFTERNOON", "NIGHT", "DAY") or code in codes:
                raise BadRequest(f"plant {plant}: shift code must be unique MORNING/AFTERNOON/NIGHT/DAY")
            codes.add(code)
            start, dur = _hhmm(s.get("start")), s.get("minutes")
            if not isinstance(dur, int) or not 30 <= dur <= 720:
                raise BadRequest(f"plant {plant} {code}: minutes must be an integer 30..720")
            wd = str(s.get("weekdays", ""))
            if not wd or any(c not in "1234567" for c in wd):
                raise BadRequest(f"plant {plant} {code}: weekdays must be digits 1..7")
            for b in s.get("breaks", []):
                if not (isinstance(b.get("offset"), int) and isinstance(b.get("minutes"), int)
                        and b["offset"] >= 0 and b["minutes"] > 0 and b["offset"] + b["minutes"] <= dur):
                    raise BadRequest(f"plant {plant} {code}: every break must lie inside the shift")
            for d in wd:
                for week in (0, 7):
                    a = (int(d) - 1 + week) * 1440 + start
                    weekly.append((a, a + dur, code))
        weekly.sort()
        for (a1, e1, c1), (a2, e2, c2) in zip(weekly, weekly[1:]):
            if a2 < e1:
                raise BadRequest(f"plant {plant}: shifts {c1} and {c2} overlap")
    for key in ("performance_mean",):
        for model, v in p[key].items():
            if not 0.3 <= v + p.get("performance_shift", 0) <= 0.999:
                raise BadRequest(f"{key}[{model}] must keep performance between 0.3 and 0.999")
    for model, v in p["reject_rate"].items():
        if not 0 <= v * p.get("reject_scale", 1) < 0.5:
            raise BadRequest(f"reject_rate[{model}] must stay below 50 %")
    for model, specs in p["ideal_cycle_s"].items():
        for prod, v in specs.items():
            if not (isinstance(v, (int, float)) and v > 0):
                raise BadRequest(f"ideal_cycle_s[{model}][{prod}] must be > 0")


# ---------------------------------------------------------------------
# Random helpers
# ---------------------------------------------------------------------

def _logn(rng, spec, scale=1.0, lo=1.0, hi=None) -> float:
    """Minutes from [median, sigma] lognormal, clipped to [lo, hi]."""
    median, sigma = spec
    v = rng.lognormvariate(math.log(median * scale), sigma)
    v = max(lo, v)
    return min(v, hi) if hi else v


def _poisson(rng, lam: float) -> int:
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= L:
            return k
        k += 1


def _sec(dt: datetime) -> int:
    return int((dt - EPOCH).total_seconds())


def _ts(sec: int) -> str:
    return (EPOCH + timedelta(seconds=sec)).strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------

def shift_windows(shifts: list, start_day: date, end_day: date, r0: int, r1: int):
    """[(start, end, shift_day, code, [(b_start, b_end), ...], nominal_start, nominal_len)] clipped to [r0, r1), sorted."""
    out = []
    d = start_day - timedelta(days=1)
    while d <= end_day:
        iso = str(d.isoweekday())
        base = _sec(datetime(d.year, d.month, d.day))
        for s in shifts:
            if iso not in s["weekdays"]:
                continue
            a = base + _hhmm(s["start"]) * 60
            e = a + s["minutes"] * 60
            if e <= r0 or a >= r1:
                continue
            brks = [(a + b["offset"] * 60, a + (b["offset"] + b["minutes"]) * 60) for b in s.get("breaks", [])]
            brks = [(max(x, r0), min(y, r1)) for x, y in brks if y > r0 and x < r1]
            out.append((max(a, r0), min(e, r1), d.isoformat(), s["code"], brks, a, e - a))
        d += timedelta(days=1)
    out.sort()
    return out


def generate(conn, *, code: str, name: str, profile: str, seed: int, start_day: str, end_day: str,
             plant_ids=None, machine_ids=None, overrides=None, description=None, max_days: int = 400) -> dict:
    t0 = time.perf_counter()
    if not isinstance(seed, int):
        raise BadRequest("seed must be an integer")
    try:
        d0, d1 = date.fromisoformat(start_day), date.fromisoformat(end_day)
    except (TypeError, ValueError):
        raise BadRequest("start_day and end_day must be YYYY-MM-DD")
    if d1 < d0:
        raise BadRequest("end_day must be on or after start_day")
    if not (date(2015, 1, 1) <= d0 and d1 <= date(2015, 12, 31)):
        raise BadRequest("scenarios must lie inside 2015 (the historical data range)")
    if (d1 - d0).days + 1 > max_days:
        raise BadRequest(f"at most {max_days} days per scenario")
    if conn.execute("SELECT 1 FROM operational_scenario WHERE code = ?", (code,)).fetchone():
        raise BadRequest(f"a scenario with code {code!r} already exists")
    params = build_params(profile, overrides)

    machines = rows(conn, "SELECT machine_id, model, plant_id, machine_name FROM machine ORDER BY machine_id")
    if plant_ids:
        machines = [m for m in machines if m["plant_id"] in set(plant_ids)]
    if machine_ids:
        machines = [m for m in machines if m["machine_id"] in set(machine_ids)]
    if not machines:
        raise BadRequest("no machines in the selected scope")
    for m in machines:
        if str(m["plant_id"]) not in params["shifts_by_plant"]:
            raise BadRequest(f"no shift pattern for plant {m['plant_id']}")
    ids = [m["machine_id"] for m in machines]
    prod_map = {}
    for r in conn.execute("""SELECT plant_id, source_model, product_code FROM product_operation
                             ORDER BY plant_id, source_model, product_code"""):
        prod_map.setdefault((r[0], r[1]), []).append(r[2])
    rank = {}
    for m in machines:
        key = (m["plant_id"], m["model"])
        if key not in prod_map:
            raise BadRequest(f"no product_operation for plant {key[0]} / {key[1]}")
        for prod in prod_map[key]:
            if prod not in params["ideal_cycle_s"].get(m["model"], {}):
                raise BadRequest(f"ideal_cycle_s[{m['model']}] has no cycle time for {prod}")
        rank[m["machine_id"]] = sum(1 for x in machines if (x["plant_id"], x["model"]) == key
                                    and x["machine_id"] < m["machine_id"])
    params["products_by_plant_model"] = {f"{p}/{mo}": v for (p, mo), v in sorted(prod_map.items())}
    r0 = _sec(datetime(d0.year, d0.month, d0.day))
    r1 = _sec(datetime(d1.year, d1.month, d1.day) + timedelta(days=1))
    lo_ts, hi_ts = _ts(r0), _ts(r1)

    # ---- source anchors (bound parameters, D-15) ---------------------
    ph = ",".join("?" * len(ids))
    failures = rows(conn, f"""SELECT failure_event_id, machine_id, ts, component_code FROM failure_event
                              WHERE machine_id IN ({ph}) AND ts >= ? AND ts < ? ORDER BY ts, failure_event_id""",
                    (*ids, lo_ts, hi_ts))
    maint = rows(conn, f"""SELECT maintenance_event_id, machine_id, ts, component_code FROM maintenance_event
                           WHERE machine_id IN ({ph}) AND ts >= ? AND ts < ? ORDER BY ts, maintenance_event_id""",
                 (*ids, lo_ts, hi_ts))
    inspections = {}
    if params["inspections_from_rule_model"]:
        try:
            from .risk import risk_frame
            rf = risk_frame(conn, max(d0, date(2015, 1, 9)), d1, ids)["frame"]
            for (mid, d), r in rf.items():
                if r["task_kind"] == "inspection":
                    inspections.setdefault(mid, []).append((d, r["breaches"]))
        except Exception:
            inspections = {}   # sensor_day missing: no rule-driven inspections

    techs = rows(conn, """SELECT t.technician_id, t.full_name, t.specialty, a.plant_id, a.is_home_plant
                          FROM technician t JOIN technician_assignment a ON a.technician_id = t.technician_id
                          WHERE t.is_active = 1 ORDER BY t.technician_id, a.plant_id""")
    active = params.get("active_technicians")
    if active:
        techs = [t for t in techs if t["technician_id"] in set(active)]
    by_plant = {}
    for t in techs:
        by_plant.setdefault(t["plant_id"], []).append(t)

    plant_shifts = {m["plant_id"]: params["shifts_by_plant"][str(m["plant_id"])] for m in machines}
    windows = {pid: shift_windows(sh, d0, d1, r0, r1) for pid, sh in plant_shifts.items()}
    rscale = params.get("repair_scale", 1.0)

    # ---- phase 1: anchors per machine (D-11) --------------------------
    # All recorded events of one machine at one timestamp form ONE anchor:
    # two components failing in the same hour are one stoppage with two
    # failed components, not two stops one after the other.
    groups = {}
    for f in failures:
        groups.setdefault((f["machine_id"], f["ts"]), {"f": [], "m": []})["f"].append(f)
    for x in maint:
        groups.setdefault((x["machine_id"], x["ts"]), {"f": [], "m": []})["m"].append(x)

    anchors = []
    mach = {m["machine_id"]: m for m in machines}
    source_nominals = {}
    for m in machines:
        mid = m["machine_id"]
        rng = random.Random(f"{seed}:{mid}:anchors")
        for (gmid, ts) in sorted(k for k in groups if k[0] == mid):
            g = groups[(gmid, ts)]
            nominal = _sec(datetime.fromisoformat(ts))
            source_nominals.setdefault(mid, []).append(nominal)
            m_by_comp = {x["component_code"]: x for x in g["m"]}
            if g["f"]:
                # repair time: longest component + half of every further one
                # (shared access and disassembly); one parts draw per stop.
                draws = sorted(((_logn(rng, params["repair_min"][f["component_code"]], rscale, lo=10) * 60, f)
                                for f in g["f"]), key=lambda d: (-d[0], d[1]["component_code"]))
                extra = [x for c, x in sorted(m_by_comp.items()) if c not in {f["component_code"] for f in g["f"]}]
                extra_draws = [_logn(rng, params["maintenance_min"], lo=10) * 60 for _ in extra]
                repair = draws[0][0] + 0.5 * (sum(d for d, _ in draws[1:]) + sum(extra_draws))
                primary = draws[0][1]
                parts = rng.random() < params["parts_wait_probability"]
                links = [(f["component_code"], f["failure_event_id"],
                          (m_by_comp.get(f["component_code"]) or {}).get("maintenance_event_id"))
                         for _, f in sorted(draws, key=lambda d: d[1]["component_code"])]
                links += [(x["component_code"], None, x["maintenance_event_id"]) for x in extra]
                comps = [f["component_code"] for _, f in sorted(draws, key=lambda d: d[1]["component_code"])]
                anchors.append({
                    "machine_id": mid, "kind": "FAULT", "nominal": nominal, "source": True,
                    "component": primary["component_code"], "failure_event_id": primary["failure_event_id"],
                    "maintenance_event_id": (m_by_comp.get(primary["component_code"]) or {}).get("maintenance_event_id"),
                    "planned": 0, "anchor": "historical_failure",
                    "specialty": SPECIALTY_OF_COMPONENT.get(primary["component_code"]),
                    "response": _logn(rng, params["technician_response_min"]) * 60,
                    "repair": repair,
                    "parts_wait": _logn(rng, params["parts_wait_min"], lo=15) * 60 if parts else 0,
                    "parts_split": rng.uniform(0.2, 0.6),
                    "restart": _logn(rng, params["restart_min"], lo=3) * 60,
                    "links": links,
                    "cause": (f"Recorded failure of {' + '.join(comps)}"
                              + (f" ({len(comps)} components at the same timestamp, one stop)" if len(comps) > 1 else "")
                              + (f"; {', '.join(x['component_code'] for x in extra)} replaced in the same stop" if extra else "")
                              + " (timestamps from source; duration simulated)"),
                })
            else:
                draws = sorted(((_logn(rng, params["maintenance_min"], lo=10) * 60, x) for x in g["m"]),
                               key=lambda d: (-d[0], d[1]["component_code"]))
                comps = sorted(x["component_code"] for x in g["m"])
                anchors.append({
                    "machine_id": mid, "kind": "MAINTENANCE", "nominal": nominal, "source": True,
                    "component": draws[0][1]["component_code"], "failure_event_id": None,
                    "maintenance_event_id": draws[0][1]["maintenance_event_id"], "planned": 1,
                    "anchor": "historical_maintenance",
                    "specialty": SPECIALTY_OF_COMPONENT.get(draws[0][1]["component_code"]),
                    "response": 0, "repair": draws[0][0] + 0.5 * sum(d for d, _ in draws[1:]),
                    "parts_wait": 0, "parts_split": 0.5,
                    "restart": _logn(rng, params["maintenance_restart_min"], lo=3) * 60,
                    "links": [(x["component_code"], None, x["maintenance_event_id"])
                              for x in sorted(g["m"], key=lambda x: x["component_code"])],
                    "cause": (f"Recorded maintenance of {' + '.join(comps)}"
                              + (f" ({len(comps)} components in one stop)" if len(comps) > 1 else "")
                              + " (timestamps from source; duration simulated)"),
                })
        fail_days = {x["ts"][:10] for x in failures if x["machine_id"] == mid}
        first_shift = {}
        for (a, e, sd, scode, brks, nominal_start, _len) in windows[m["plant_id"]]:
            first_shift.setdefault(sd, nominal_start)
        for d, breaches in inspections.get(mid, []):
            if d in fail_days or d not in first_shift:
                continue
            start = first_shift[d] + int(_logn(rng, params["inspection_offset_min"], lo=20, hi=240) * 60)
            from .risk import COMPONENT_OF
            comp = COMPONENT_OF[breaches[0]]
            anchors.append({
                "machine_id": mid, "kind": "INSPECTION", "nominal": start, "component": comp, "source": False,
                "failure_event_id": None, "maintenance_event_id": None, "planned": 0,
                "anchor": "simulated", "specialty": SPECIALTY_OF_COMPONENT.get(comp),
                "response": _logn(rng, params["technician_response_min"]) * 60 * 0.5,
                "repair": _logn(rng, params["inspection_min"], lo=10) * 60,
                "parts_wait": 0, "parts_split": 0.5, "restart": 0, "links": [],
                "cause": f"Inspection after the rule model's drift on {', '.join(breaches)} (derived trigger, simulated stop)",
            })
    for v in source_nominals.values():
        v.sort()

    # ---- phase 2: global technician queue (D-10, D-12) ----------------
    tech_busy, workload = {}, {}
    max_wait = params["specialist_max_wait_min"] * 60

    def assign(plant_id, specialty, earliest):
        """Hierarchy: covers the plant > required specialty > availability >
        workload > home plant > name. A specialist is awaited up to
        specialist_max_wait_min; after that a covering non-specialist who is
        free sooner takes the job and the stop is labelled a FALLBACK."""
        cands = by_plant.get(plant_id, [])
        if not cands:
            return None, earliest + 4 * 3600, "unassigned"
        ready = lambda t: max(earliest, tech_busy.get(t["technician_id"], 0))
        best = lambda lst: min(lst, key=lambda t: (ready(t), workload.get(t["technician_id"], 0),
                                                   -t["is_home_plant"], t["full_name"]))
        qualified = [t for t in cands if t["specialty"] == specialty]
        others = [t for t in cands if t["specialty"] != specialty]
        if qualified:
            q = best(qualified)
            if ready(q) - earliest <= max_wait or not others:
                return q, ready(q), "qualified"
            o = best(others)
            if ready(o) < ready(q):
                return o, ready(o), "fallback_specialist_busy"
            return q, ready(q), "qualified"
        o = best(cands)
        return o, ready(o), "fallback_no_specialist_coverage"

    def work(a, cur, tech, quality):
        """Activities from the moment the technician starts. The technician
        stays booked through a parts wait (keeps the job); the restart and
        test run is done by the operator, so RESTART_CHECK has no technician."""
        repair = a["repair"] * (params["specialty_mismatch_factor"] if quality.startswith("fallback") else 1)
        acts = []
        if a["parts_wait"] > 0:
            r1_ = cur + max(60, int(repair * a["parts_split"]))
            acts.append(("REPAIR_ACTIVE", cur, r1_))
            pw = r1_ + int(a["parts_wait"])
            acts.append(("WAIT_PARTS", r1_, pw))
            cur = pw + max(60, int(repair * (1 - a["parts_split"])))
            acts.append(("REPAIR_ACTIVE", pw, cur))
        else:
            nxt = cur + max(60, int(repair))
            acts.append(("REPAIR_ACTIVE", cur, nxt))
            cur = nxt
        tid = tech["technician_id"] if tech else None
        if tech:
            tech_busy[tid] = cur
            workload[tid] = workload.get(tid, 0) + (cur - acts[0][1])
        out = [(c, s, e, tid) for c, s, e in acts]
        if a["restart"] > 0:
            nxt = cur + max(60, int(a["restart"]))
            out.append(("RESTART_CHECK", cur, nxt, None))
            cur = nxt
        return out, cur

    anchors.sort(key=lambda a: (a["nominal"], a["machine_id"], a["kind"]))
    machine_busy, last_ep = {}, {}
    episodes = []
    merged_during_stop = skipped_inspections = 0
    for a in anchors:
        mid = a["machine_id"]
        plant = mach[mid]["plant_id"]
        prev = last_ep.get(mid)
        if a["source"] and prev is not None and a["nominal"] < prev["end"]:
            # A recorded event while the machine is already stopped joins that
            # stop: its timestamp is kept (it lies inside the stop), the extra
            # work follows the work already scheduled, and the restart check
            # moves to the very end. Nothing is delayed or double counted.
            acts = [x for x in prev["activities"] if x[0] != "RESTART_CHECK"]
            cur = acts[-1][2] if acts else prev["start"]
            tech, work_start, quality = assign(plant, a["specialty"], cur)
            work_start = int(work_start)
            if work_start > cur:
                acts.append(("WAIT_TECHNICIAN", cur, work_start, None))
            more, end = work(a, work_start, tech, quality)
            prev["activities"] = acts + more
            prev["end"] = machine_busy[mid] = end
            prev["links"] += [(c, f, x, "during_stop") for c, f, x in a["links"]]
            prev["cause"] += f"; during the stop: {a['cause']}"
            merged_during_stop += 1
            continue
        start = max(a["nominal"], machine_busy.get(mid, 0))
        if a["kind"] == "INSPECTION" and start - a["nominal"] > 4 * 3600:
            skipped_inspections += 1
            continue
        earliest = start if a["kind"] == "MAINTENANCE" else start + a["response"]
        tech, work_start, quality = assign(plant, a["specialty"], earliest)
        work_start = int(work_start)
        acts = []
        if work_start > start:
            acts.append(("WAIT_TECHNICIAN", int(start), work_start, None))
        if a["kind"] == "INSPECTION":
            # a simulated inspection must not run into a recorded event
            snapshot = (dict(tech_busy), dict(workload))
            more, end = work(a, work_start, tech, quality)
            nxt = next((n for n in source_nominals.get(mid, []) if n > a["nominal"]), None)
            if nxt is not None and end > nxt:
                tech_busy.clear(); tech_busy.update(snapshot[0])
                workload.clear(); workload.update(snapshot[1])
                skipped_inspections += 1
                continue
        else:
            more, end = work(a, work_start, tech, quality)
        ep = {**a, "start": int(start), "end": int(end),
              "technician_id": tech["technician_id"] if tech else None,
              "assignment": quality, "required_specialty": a["specialty"],
              "activities": acts + more,
              "links": [(c, f, x, "at_start") for c, f, x in a["links"]]}
        machine_busy[mid] = end
        last_ep[mid] = ep
        episodes.append(ep)

    # ---- phase 3: per-machine timelines ------------------------------
    perf_mean = params["performance_mean"]
    k_conc = params["performance_concentration"]
    shift_perf = params.get("performance_shift", 0.0)
    rej_scale = params.get("reject_scale", 1.0)
    setup_scale = params.get("setup_scale", 1.0)
    pieces_all, counts_all, minor_eps = [], [], []
    ep_by_machine = {}
    for ep in episodes:
        ep_by_machine.setdefault(ep["machine_id"], []).append(ep)

    for m in machines:
        mid, model, pid = m["machine_id"], m["model"], m["plant_id"]
        rng = random.Random(f"{seed}:{mid}:timeline")
        prods = prod_map[(pid, model)]
        prod_idx = rank[mid] % len(prods)     # dedicated lines start on different products
        wins = windows[pid]
        eps = sorted(ep_by_machine.get(mid, []), key=lambda e: e["start"])
        cuts = {r0, r1}
        for (a, e, sd, sc, brks, _s, _l) in wins:
            cuts.update((a, e))
            for x, y in brks:
                cuts.update((x, y))
        for ep in eps:
            cuts.update((max(r0, min(r1, ep["start"])), max(r0, min(r1, ep["end"]))))
        cuts = sorted(cuts)
        # label elementary slots
        slots = []
        wi = bi_ = ei = 0
        for a, b in zip(cuts, cuts[1:]):
            if b <= a:
                continue
            while wi < len(wins) and wins[wi][1] <= a:
                wi += 1
            win = wins[wi] if wi < len(wins) and wins[wi][0] <= a < wins[wi][1] else None
            in_break = win is not None and any(x <= a < y for x, y in win[4])
            while ei < len(eps) and eps[ei]["end"] <= a:
                ei += 1
            ep = eps[ei] if ei < len(eps) and eps[ei]["start"] <= a < eps[ei]["end"] else None
            shift = (win[2], win[3]) if win else (None, None)
            if in_break:
                label = ("BREAK", shift, None)
            elif ep is not None:
                label = (ep["kind"], shift, id(ep))
            elif win is not None:
                label = ("FREE", shift, None)
            else:
                label = ("OFFLINE", (None, None), None)
            if slots and slots[-1][2] == label and slots[-1][1] == a:
                slots[-1][1] = b
            else:
                # only episode-state slots carry the episode (a BREAK inside a fault does not)
                slots.append([a, b, label, ep if label[2] is not None else None, win])

        perf_cache = {}
        pieces = []

        def add(a, b, state, shift, ep=None, product=None):
            if b > a:
                pieces.append((a, b, state, shift[0], shift[1], ep, product))

        for a, b, label, ep, win in slots:
            state, shift, _ = label
            if state != "FREE":
                add(a, b, state, shift, ep)
                continue
            frac = (b - a) / max(1, win[6])     # share of the nominal shift length
            cursor = a
            if a == win[0] and win[0] == win[5] and rng.random() < params["setup_probability"]:
                dur = int(_logn(rng, params["setup_min"][model], setup_scale, lo=3) * 60)
                add(cursor, min(b, cursor + dur), "SETUP", shift)
                cursor = min(b, cursor + dur)
            events = []
            for kind, rate, spec in (
                ("CHANGEOVER", params["changeovers_per_shift"].get(model, 0) if len(prods) > 1 else 0, params["changeover_min"]),
                ("IDLE", params["idle_per_shift"], params["idle_min"]),
                ("MINOR", params["minor_stops_per_shift"], params["minor_stop_min"]),
                ("UNKNOWN", params["unknown_gaps_per_shift"], params["unknown_gap_min"]),
            ):
                for _ in range(_poisson(rng, rate * frac)):
                    if b - cursor < 600:
                        break
                    st = rng.randint(cursor + 60, b - 60)
                    events.append((st, kind, int(_logn(rng, spec, lo=2) * 60)))
            events.sort()
            key = (shift[0], shift[1])
            if key not in perf_cache:
                mu = min(0.995, max(0.3, perf_mean[model] + shift_perf))
                perf_cache[key] = min(0.995, rng.betavariate(mu * k_conc, (1 - mu) * k_conc))
            perf = perf_cache[key]
            for st, kind, dur in events:
                if st < cursor + 60:
                    continue
                en = min(b, st + dur)
                if en - st < 60:
                    continue
                add(cursor, st, "RUN", shift, product=prods[prod_idx])
                if kind == "MINOR":
                    mep = {"machine_id": mid, "kind": "FAULT", "start": st, "end": en, "component": None,
                           "failure_event_id": None, "maintenance_event_id": None, "planned": 0,
                           "anchor": "simulated", "technician_id": None, "assignment": "operator",
                           "required_specialty": None, "links": [],
                           "cause": "Minor stoppage cleared by the operator (simulated)",
                           "activities": [("REPAIR_ACTIVE", st, en, None)]}
                    minor_eps.append(mep)
                    add(st, en, "FAULT", shift, mep)
                else:
                    add(st, en, kind, shift)
                    if kind == "CHANGEOVER":
                        prod_idx = (prod_idx + 1) % len(prods)
                cursor = en
            add(cursor, b, "RUN", shift, product=prods[prod_idx])

        # production counts on RUN pieces
        for pc in pieces:
            if pc[2] != "RUN":
                continue
            ideal = params["ideal_cycle_s"][model][pc[6]]
            perf = perf_cache.get((pc[3], pc[4]), perf_mean[model])
            expected = (pc[1] - pc[0]) * perf / ideal
            total = int(expected) + (1 if rng.random() < expected - int(expected) else 0)
            rr = params["reject_rate"][model] * rej_scale
            rej = min(total, _poisson(rng, total * rr))
            counts_all.append((mid, pc[0], pc[6], total, rej))
        pieces_all.append((mid, pieces))

    # ---- write ------------------------------------------------------
    gen_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    scope = {"plant_ids": sorted({m["plant_id"] for m in machines}), "machine_ids": ids}
    with conn:
        cur = conn.execute("""
            INSERT INTO operational_scenario (code, name, description, profile, seed, start_day, end_day,
                generator_version, parameters_json, scope_json, status, generated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'generating', ?)""",
            (code, name, description or PROFILES[profile]["description"], profile, seed, start_day, end_day,
             GENERATOR_VERSION, json.dumps(params, sort_keys=True), json.dumps(scope), gen_at))
        sid = cur.lastrowid
        for pid in scope["plant_ids"]:
            for s in params["shifts_by_plant"][str(pid)]:
                conn.execute("""INSERT INTO shift_pattern (scenario_id, plant_id, shift_code, name, start_min,
                                duration_min, weekdays) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                             (sid, pid, s["code"], s["name"], _hhmm(s["start"]), s["minutes"], s["weekdays"]))
                for i, b in enumerate(s.get("breaks", []), 1):
                    conn.execute("""INSERT INTO shift_break VALUES (?, ?, ?, ?, ?, ?)""",
                                 (sid, pid, s["code"], i, b["offset"], b["minutes"]))
        used = {(mo, pr) for (_p, mo), lst in prod_map.items() for pr in lst}
        for model, specs in params["ideal_cycle_s"].items():
            for prod, v in specs.items():
                if (model, prod) not in used:
                    continue
                conn.execute("INSERT INTO cycle_time_spec (scenario_id, model, product_code, ideal_cycle_s) VALUES (?, ?, ?, ?)",
                             (sid, model, prod, v))

        ep_id = (conn.execute("SELECT COALESCE(MAX(episode_id), 0) FROM stop_episode").fetchone()[0])
        ep_ids = {}
        ep_rows, act_rows, link_rows = [], [], []
        fp = hashlib.sha256()
        for ep in sorted(episodes + minor_eps, key=lambda e: (e["machine_id"], e["start"])):
            if ep["end"] <= r0 or ep["start"] >= r1:
                continue
            ep_id += 1
            ep_ids[id(ep)] = ep_id
            ep_rows.append((ep_id, sid, ep["machine_id"], ep["kind"], _ts(ep["start"]), _ts(ep["end"]), ep["planned"],
                            ep["component"], ep["failure_event_id"], ep["maintenance_event_id"],
                            ep["technician_id"], ep["anchor"], ep["cause"], ep["required_specialty"], ep["assignment"]))
            fp.update(f"E|{ep['machine_id']}|{ep['kind']}|{ep['start']}|{ep['end']}|{ep['technician_id']}|{ep['assignment']}\n".encode())
            for c, s_, e_, tid in ep["activities"]:
                act_rows.append((ep_id, c, _ts(s_), _ts(e_), tid))
                fp.update(f"A|{c}|{s_}|{e_}|{tid}\n".encode())
            for comp, fid, xid, role in ep["links"]:
                link_rows.append((sid, ep_id, comp, fid, xid, role))
                fp.update(f"L|{comp}|{fid}|{xid}|{role}\n".encode())
        conn.executemany("""INSERT INTO stop_episode (episode_id, scenario_id, machine_id, kind, start_ts, end_ts,
                            planned, component_code, failure_event_id, maintenance_event_id, technician_id, anchor, cause,
                            required_specialty, assignment)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", ep_rows)
        conn.executemany("""INSERT INTO stop_episode_component (scenario_id, episode_id, component_code, failure_event_id,
                            maintenance_event_id, role) VALUES (?, ?, ?, ?, ?, ?)""", link_rows)
        conn.executemany("""INSERT INTO activity_interval (episode_id, activity_code, start_ts, end_ts, technician_id)
                            VALUES (?, ?, ?, ?, ?)""", act_rows)

        iv_id = conn.execute("SELECT COALESCE(MAX(interval_id), 0) FROM state_interval").fetchone()[0]
        iv_rows, run_ids = [], {}
        for mid, pieces in pieces_all:
            for (a, b, state, sday, scode, ep, product) in pieces:
                iv_id += 1
                eid = ep_ids.get(id(ep)) if ep is not None else None
                iv_rows.append((iv_id, sid, mid, state, _ts(a), _ts(b), sday, scode, eid, product))
                fp.update(f"{mid}|{state}|{a}|{b}|{sday}|{scode}|{product}\n".encode())
                if state == "RUN":
                    run_ids[(mid, a)] = iv_id
        conn.executemany("""INSERT INTO state_interval (interval_id, scenario_id, machine_id, state_code, start_ts,
                            end_ts, shift_day, shift_code, episode_id, product_code)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", iv_rows)
        cnt_rows = []
        for mid, a, prod, total, rej in counts_all:
            cnt_rows.append((run_ids[(mid, a)], prod, total, rej))
            fp.update(f"{mid}|{a}|{prod}|{total}|{rej}\n".encode())
        conn.executemany("INSERT INTO production_count (interval_id, product_code, total_count, reject_count) VALUES (?, ?, ?, ?)",
                         cnt_rows)
        report = validate_scenario(conn, sid)
        report["fingerprint"] = fp.hexdigest()
        report["counts"] = {"state_intervals": len(iv_rows), "stop_episodes": len(ep_rows),
                            "activities": len(act_rows), "production_rows": len(cnt_rows),
                            "fault_stops_anchored": sum(1 for e in ep_rows if e[11] == "historical_failure"),
                            "failed_components_linked": sum(1 for x in link_rows if x[3] is not None),
                            "maintenance_stops_anchored": sum(1 for e in ep_rows if e[11] == "historical_maintenance"),
                            "maintenance_events_linked": sum(1 for x in link_rows if x[4] is not None),
                            "events_joined_ongoing_stop": merged_during_stop,
                            "inspections_skipped": skipped_inspections}
        ms = int((time.perf_counter() - t0) * 1000)
        status = "ready" if report["ok"] else "failed"
        conn.execute("UPDATE operational_scenario SET status = ?, generation_ms = ?, validation_json = ? WHERE scenario_id = ?",
                     (status, ms, json.dumps(report), sid))
        if not report["ok"]:
            raise BadRequest(f"generated scenario failed validation: {report['problems']}")
    return {"scenario_id": sid, "code": code, "status": status, "generation_ms": ms, "validation": report}


def validate_scenario(conn, sid: int) -> dict:
    """Integrity checks on one scenario's generated rows (SQL, read-only)."""
    q = lambda sql, *p: conn.execute(sql, (sid, *p)).fetchone()[0]
    s = conn.execute("SELECT start_day, end_day FROM operational_scenario WHERE scenario_id = ?", (sid,)).fetchone()
    span = (date.fromisoformat(s[1]) - date.fromisoformat(s[0])).days * 86400 + 86400
    checks = {
        "overlapping_intervals": q("""SELECT COUNT(*) FROM (
            SELECT start_ts, LAG(end_ts) OVER (PARTITION BY machine_id ORDER BY start_ts) AS prev_end
            FROM state_interval WHERE scenario_id = ?) WHERE prev_end > start_ts"""),
        "gaps_between_intervals": q("""SELECT COUNT(*) FROM (
            SELECT start_ts, LAG(end_ts) OVER (PARTITION BY machine_id ORDER BY start_ts) AS prev_end
            FROM state_interval WHERE scenario_id = ?) WHERE prev_end < start_ts"""),
        "machines_not_fully_covered": q(f"""SELECT COUNT(*) FROM (
            SELECT machine_id, SUM(duration_s) AS covered FROM state_interval
            WHERE scenario_id = ? GROUP BY machine_id) WHERE covered <> {span}"""),
        "non_positive_durations": q("SELECT COUNT(*) FROM state_interval WHERE scenario_id = ? AND end_ts <= start_ts"),
        "pieces_crossing_shift_edge": q("""SELECT COUNT(*) FROM state_interval s
            JOIN machine m ON m.machine_id = s.machine_id
            JOIN shift_pattern p ON p.scenario_id = s.scenario_id AND p.plant_id = m.plant_id AND p.shift_code = s.shift_code
            WHERE s.scenario_id = ? AND (s.start_ts < datetime(s.shift_day, '+' || p.start_min || ' minutes')
               OR s.end_ts > datetime(s.shift_day, '+' || (p.start_min + p.duration_min) || ' minutes'))"""),
        "production_outside_run": q("""SELECT COUNT(*) FROM production_count c JOIN state_interval s USING (interval_id)
            WHERE s.scenario_id = ? AND s.state_code <> 'RUN'"""),
        "rejects_above_total": q("""SELECT COUNT(*) FROM production_count c JOIN state_interval s USING (interval_id)
            WHERE s.scenario_id = ? AND c.reject_count > c.total_count"""),
        "output_above_theoretical_capacity": q("""SELECT COUNT(*) FROM production_count c
            JOIN state_interval s USING (interval_id) JOIN machine m ON m.machine_id = s.machine_id
            JOIN cycle_time_spec k ON k.scenario_id = s.scenario_id AND k.model = m.model AND k.product_code = c.product_code
            WHERE s.scenario_id = ? AND c.total_count * k.ideal_cycle_s > s.duration_s + k.ideal_cycle_s"""),
        "activities_outside_episode": q("""SELECT COUNT(*) FROM activity_interval a JOIN stop_episode e USING (episode_id)
            WHERE e.scenario_id = ? AND (a.start_ts < e.start_ts OR a.end_ts > e.end_ts)"""),
        "episode_pieces_outside_episode": q("""SELECT COUNT(*) FROM state_interval s JOIN stop_episode e USING (episode_id)
            WHERE s.scenario_id = ? AND (s.start_ts < e.start_ts OR s.end_ts > e.end_ts)"""),
        "implausible_repairs_over_72h": q("""SELECT COUNT(*) FROM stop_episode
            WHERE scenario_id = ? AND (julianday(end_ts) - julianday(start_ts)) > 3"""),
        # D-10: one technician, one activity at a time
        "technician_double_booked": q("""SELECT COUNT(*) FROM activity_interval a
            JOIN stop_episode e ON e.episode_id = a.episode_id
            JOIN activity_interval b ON b.technician_id = a.technician_id AND b.activity_id > a.activity_id
                 AND b.start_ts < a.end_ts AND b.end_ts > a.start_ts
            JOIN stop_episode f ON f.episode_id = b.episode_id AND f.scenario_id = e.scenario_id
            WHERE e.scenario_id = ? AND a.technician_id IS NOT NULL"""),
        "technician_outside_coverage": q("""SELECT COUNT(*) FROM activity_interval a
            JOIN stop_episode e ON e.episode_id = a.episode_id JOIN machine m ON m.machine_id = e.machine_id
            WHERE e.scenario_id = ? AND a.technician_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM technician_assignment t WHERE t.technician_id = a.technician_id AND t.plant_id = m.plant_id)"""),
        "restart_check_with_technician": q("""SELECT COUNT(*) FROM activity_interval a JOIN stop_episode e USING (episode_id)
            WHERE e.scenario_id = ? AND a.activity_code IN ('RESTART_CHECK', 'WAIT_TECHNICIAN') AND a.technician_id IS NOT NULL"""),
        # D-11: recorded events keep their timestamps; stops start exactly at them
        "source_event_outside_its_stop": q("""SELECT COUNT(*) FROM stop_episode_component c
            JOIN stop_episode e ON e.episode_id = c.episode_id
            LEFT JOIN failure_event f ON f.failure_event_id = c.failure_event_id
            LEFT JOIN maintenance_event x ON x.maintenance_event_id = c.maintenance_event_id
            WHERE c.scenario_id = ? AND (COALESCE(f.ts, x.ts) < e.start_ts OR COALESCE(f.ts, x.ts) >= e.end_ts)"""),
        "anchored_stop_not_at_source_time": q("""SELECT COUNT(*) FROM stop_episode e
            WHERE e.scenario_id = ? AND e.anchor <> 'simulated' AND e.start_ts <> (
                SELECT MIN(COALESCE(f.ts, x.ts)) FROM stop_episode_component c
                LEFT JOIN failure_event f ON f.failure_event_id = c.failure_event_id
                LEFT JOIN maintenance_event x ON x.maintenance_event_id = c.maintenance_event_id
                WHERE c.episode_id = e.episode_id AND c.role = 'at_start')"""),
        "source_events_not_linked": q("""SELECT
              (SELECT COUNT(*) FROM failure_event f, operational_scenario o
               WHERE o.scenario_id = ?1 AND f.ts >= o.start_day AND f.ts < date(o.end_day, '+1 day')
                 AND f.machine_id IN (SELECT value FROM json_each(o.scope_json, '$.machine_ids'))
                 AND NOT EXISTS (SELECT 1 FROM stop_episode_component c WHERE c.scenario_id = ?1 AND c.failure_event_id = f.failure_event_id))
            + (SELECT COUNT(*) FROM maintenance_event x, operational_scenario o
               WHERE o.scenario_id = ?1 AND x.ts >= o.start_day AND x.ts < date(o.end_day, '+1 day')
                 AND x.machine_id IN (SELECT value FROM json_each(o.scope_json, '$.machine_ids'))
                 AND NOT EXISTS (SELECT 1 FROM stop_episode_component c WHERE c.scenario_id = ?1 AND c.maintenance_event_id = x.maintenance_event_id))"""),
        "overlapping_stops": q("""SELECT COUNT(*) FROM (
            SELECT start_ts, LAG(end_ts) OVER (PARTITION BY machine_id ORDER BY start_ts) AS prev_end
            FROM stop_episode WHERE scenario_id = ?) WHERE prev_end > start_ts"""),
        # D-13: every simulated product at a plant allowed by product_operation
        "product_not_allowed_at_plant": q("""SELECT COUNT(*) FROM production_count c
            JOIN state_interval s USING (interval_id) JOIN machine m ON m.machine_id = s.machine_id
            WHERE s.scenario_id = ? AND NOT EXISTS (SELECT 1 FROM product_operation o
                WHERE o.product_code = c.product_code AND o.plant_id = m.plant_id AND o.source_model = m.model)"""),
    }
    assignment = {r[0] or "none": r[1] for r in conn.execute("""
        SELECT assignment, COUNT(*) FROM stop_episode
        WHERE scenario_id = ? AND anchor = 'historical_failure' GROUP BY assignment ORDER BY 1""", (sid,))}
    n_anch = sum(assignment.values())
    info = {"fault_stop_assignment": assignment,
            "fault_stop_specialty_match_pct": round(100 * assignment.get("qualified", 0) / n_anch, 1) if n_anch else None,
            "multi_component_fault_stops": q("""SELECT COUNT(*) FROM (SELECT episode_id FROM stop_episode_component
                WHERE scenario_id = ? AND failure_event_id IS NOT NULL GROUP BY episode_id HAVING COUNT(*) > 1)""")}
    warn_keys = ("implausible_repairs_over_72h",)
    blocking = {k: v for k, v in checks.items() if v and k not in warn_keys}
    return {"ok": not blocking, "checks": checks, "problems": blocking, "info": info,
            "warnings": {k: v for k, v in checks.items() if k in warn_keys and v}}
