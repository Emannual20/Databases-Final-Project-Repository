"""
Factory supply-dependency network (Cytoscape view) and the schematic
factory layout used by the 3D view.

Supply relationships come from the team's plant_supply table (query Q8 in
queries.sql). Reach is computed with recursive CTEs. No delay, loss or cost
figure is produced: the database holds none, and inventing them would be
fabrication. "Exposure" lists what is structurally downstream of a plant
and the current maintenance situation of the plants involved.

The layout is a CONFIGURED SCHEMATIC generated from the database (machine
counts per type per plant). It is not surveyed factory geometry.
"""
import math
import re

from datetime import datetime, timedelta

from .common import BadRequest, NotFound, rows, one, meta, report_day, has_table
from . import thresholds

# Machine types the case brief documents as producing goods that are shipped
# to other plants (machine_type.description of model1).
PRODUCING_TYPES = {"model1": "Machines gearbox housings and drivetrain parts (machine_type.description)"}

BAY_X, BAY_Z, WALKWAY, MARGIN = 6.0, 7.5, 8.0, 6.0


def _num(name):
    m = re.search(r"(\d+)$", name)
    return int(m.group(1)) if m else 0


def compute_layout(conn):
    """Deterministic schematic layout: one zone per machine type, bays in a grid."""
    plants, machines = [], []
    types = rows(conn, "SELECT source_model, name, machine_type_id FROM machine_type ORDER BY machine_type_id")
    for p in rows(conn, "SELECT plant_id, city FROM plant ORDER BY plant_id"):
        x0 = MARGIN
        depth = 0.0
        for t in types:
            ms = rows(conn, "SELECT machine_id, machine_name FROM machine WHERE plant_id = ? AND model = ?",
                      (p["plant_id"], t["source_model"]))
            if not ms:
                continue
            ms.sort(key=lambda m: _num(m["machine_name"]))
            cols = max(1, math.ceil(math.sqrt(len(ms) / 1.5)))
            nrows = math.ceil(len(ms) / cols)
            for i, m in enumerate(ms):
                c, r = i % cols, i // cols
                machines.append((m["machine_id"], p["plant_id"], t["source_model"],
                                 round(x0 + c * BAY_X + BAY_X / 2, 2), round(MARGIN + r * BAY_Z + BAY_Z / 2, 2),
                                 0.0 if r % 2 == 0 else 180.0))
            x0 += cols * BAY_X + WALKWAY
            depth = max(depth, nrows * BAY_Z)
        plants.append((p["plant_id"], round(x0 - WALKWAY + MARGIN, 2), round(depth + 2 * MARGIN, 2),
                       "Schematic layout generated from machine counts per type; not surveyed geometry."))
    return plants, machines


def _plant_status(conn, as_of: str):
    """Per-plant maintenance situation at as_of (derived)."""
    from .risk import risk_frame
    d = report_day(as_of)
    out = {p["plant_id"]: {"machines": 0, "high_risk": 0, "elevated_risk": 0, "tasks": 0, "maintenance_tasks": 0,
                           "mean_score": 0.0} for p in rows(conn, "SELECT plant_id FROM plant")}
    plant_of = {r[0]: r[1] for r in conn.execute("SELECT machine_id, plant_id FROM machine")}
    if d >= "2015-01-09" and has_table(conn, "sensor_day"):
        for (mid, _), r in risk_frame(conn, d, d)["frame"].items():
            o = out[plant_of[mid]]
            o["machines"] += 1
            o["mean_score"] += r["score"]
            o["high_risk"] += r["band"] == "high"
            o["elevated_risk"] += r["band"] == "elevated"
            o["tasks"] += r["task_kind"] is not None
            o["maintenance_tasks"] += r["task_kind"] == "maintenance"
    for o in out.values():
        o["mean_score"] = round(o["mean_score"] / o["machines"], 2) if o["machines"] else None
    fails = {r[0]: r[1] for r in conn.execute("""
        SELECT m.plant_id, COUNT(*) FROM failure_event f JOIN machine m ON m.machine_id = f.machine_id
        WHERE f.ts > datetime(?, '-30 days') AND f.ts <= ? GROUP BY m.plant_id""", (as_of, as_of))}
    for pid, o in out.items():
        o["failures_30d"] = fails.get(pid, 0)
    return out


REACH_SQL = """
WITH RECURSIVE reach(plant_id, depth, path) AS (
    SELECT {next}, 1, '>' || :p || '>' || {next} || '>'
    FROM plant_supply WHERE {this} = :p
  UNION ALL
    SELECT ps.{next}, r.depth + 1, r.path || ps.{next} || '>'
    FROM plant_supply ps JOIN reach r ON ps.{this} = r.plant_id
    WHERE r.depth < 10 AND instr(r.path, '>' || ps.{next} || '>') = 0
)
SELECT r.plant_id, p.city, MIN(r.depth) AS depth, MIN(r.path) AS path
FROM reach r JOIN plant p ON p.plant_id = r.plant_id
GROUP BY r.plant_id ORDER BY depth, r.plant_id
"""


def api_supply_network(conn, as_of: str, plant_id=None) -> dict:
    plants = rows(conn, "SELECT plant_id, city, state, role, employees, site_area_m2 FROM plant ORDER BY plant_id")
    status = _plant_status(conn, as_of)
    products = rows(conn, "SELECT series_code, category, product_line, assembly_plant_id, annual_capacity FROM product_series")
    types = rows(conn, """SELECT m.plant_id, m.model, mt.name, COUNT(*) AS n FROM machine m
                          JOIN machine_type mt ON mt.source_model = m.model GROUP BY 1, 2 ORDER BY 1, 2""")
    # City-level coordinates live in ONE place: table plant_location (schema v5),
    # keyed by plant_id. No city-name lookup anywhere in Python or JavaScript.
    loc = {}
    if has_table(conn, "plant_location"):
        loc = {r["plant_id"]: r for r in rows(conn, "SELECT plant_id, latitude, longitude, precision, source FROM plant_location")}
    nodes = []
    for p in plants:
        l = loc.get(p["plant_id"]) or {}
        nodes.append({**p, "lat": l.get("latitude"), "lon": l.get("longitude"), "location_precision": l.get("precision"),
                      "location_source": l.get("source"), "status": status[p["plant_id"]],
                      "products": [x for x in products if x["assembly_plant_id"] == p["plant_id"]],
                      "machine_types": [{"model": t["model"], "name": t["name"], "count": t["n"],
                                         "produces_supplied_goods": t["model"] in PRODUCING_TYPES}
                                        for t in types if t["plant_id"] == p["plant_id"]]})
    edges = rows(conn, """SELECT ps.supplier_plant_id AS source, ps.receiver_plant_id AS target, ps.goods,
                                 s.city AS source_city, r.city AS target_city
                          FROM plant_supply ps JOIN plant s ON s.plant_id = ps.supplier_plant_id
                          JOIN plant r ON r.plant_id = ps.receiver_plant_id ORDER BY 1, 2""")
    out = {**meta(as_of, ("historical_source", "derived")),
           "source_note": "Plants, products and supply links are the case company's fictional facts (schema.sql, Q8).",
           "nodes": nodes, "edges": edges, "producing_types": PRODUCING_TYPES}
    if plant_id is not None:
        if not any(p["plant_id"] == plant_id for p in plants):
            raise NotFound(f"plant {plant_id} not found")
        down = rows(conn, REACH_SQL.format(this="supplier_plant_id", next="receiver_plant_id"), {"p": plant_id})
        up = rows(conn, REACH_SQL.format(this="receiver_plant_id", next="supplier_plant_id"), {"p": plant_id})
        affected_products = [x for x in products if x["assembly_plant_id"] in {d["plant_id"] for d in down}]
        q8 = rows(conn, """SELECT r.city AS affected_plant, ps.goods,
                                  (SELECT group_concat(series_code, ', ') FROM product_series
                                   WHERE assembly_plant_id = r.plant_id) AS products_built_there
                           FROM plant_supply ps JOIN plant r ON r.plant_id = ps.receiver_plant_id
                           WHERE ps.supplier_plant_id = ? ORDER BY r.plant_id""", (plant_id,))
        producing = rows(conn, """SELECT machine_id, machine_name, model FROM machine
                                  WHERE plant_id = ? AND model IN ({}) ORDER BY machine_id""".format(
            ",".join(f"'{m}'" for m in PRODUCING_TYPES)), (plant_id,))
        out["selection"] = {
            "plant_id": plant_id, "downstream": down, "upstream": up, "q8_direct_impact": q8,
            "downstream_products": affected_products,
            "producing_machines": producing,
            "exposure_note": ("Structural exposure only: which plants and product series depend on this plant "
                              "through recorded supply links. No delay, quantity or cost is estimated because "
                              "the database contains no such operational data."),
        }
    return out


# ---- Maintenance status colour (story, "What the user sees", P8 idea) -----
# One status per machine for the factory views, from the ONE threshold
# evaluator (thresholds.machine_thresholds: alert_rule limits stored in the
# database, 7-day baseline, 24-hour average, matching errors, 7-day repair
# suppression). Missing or insufficient data is never shown as normal.
STATUS_LABEL = {
    "maintenance": "Maintenance recommended (red)",
    "inspection": "Inspection recommended (yellow)",
    "normal": "Normal (green)",
    "repaired": "Normal: drift after a repair in the last 7 days, no task (green)",
    "no_data": "Insufficient data: not judged (grey)",
    "partial_baseline": "No breach, but fewer than 7 days of history for the baseline (grey)",
}


def _partial_baseline(conn, machine_id: int, as_of: str) -> bool:
    """True when the 8-day window (7-day baseline + 24 h) starts before this machine's first reading."""
    first = conn.execute("SELECT MIN(ts) FROM telemetry WHERE machine_id = ?", (machine_id,)).fetchone()[0]
    start = conn.execute("SELECT datetime(?, '-8 days')", (as_of,)).fetchone()[0]
    return first is None or first > start


def machine_status(conn, machine_id: int, as_of: str) -> dict:
    t = thresholds.machine_thresholds(conn, machine_id, as_of)
    tasks, breaches = t["summary"]["tasks"], t["summary"]["breaches"]
    unjudged = [s["metric"] for s in t["sensors"] if s["status"] in ("insufficient_data", "invalid_baseline", "no_rule")]
    if tasks["maintenance"]:
        status = "maintenance"
    elif tasks["inspection"]:
        status = "inspection"
    elif unjudged and not breaches:
        status = "no_data"
    elif not breaches and _partial_baseline(conn, machine_id, as_of):
        status = "partial_baseline"
    elif tasks["suppressed"]:
        status = "repaired"
    else:
        status = "normal"
    return {"status": status, "label": STATUS_LABEL[status], "breaches": breaches, "unjudged": unjudged}


def api_plant_status(conn, plant_id: int, as_of: str) -> dict:
    ids = [r["machine_id"] for r in rows(conn, "SELECT machine_id FROM machine WHERE plant_id = ? ORDER BY machine_id",
                                          (plant_id,))]
    if not ids:
        raise NotFound(f"No plant exists with ID {plant_id}.")
    return {**meta(as_of, ("historical_source", "derived")), "plant_id": plant_id,
            "machines": {str(i): machine_status(conn, i, as_of) for i in ids},
            "labels": STATUS_LABEL,
            "note": "Colours follow the alert_rule thresholds (24-hour average vs the machine's 7-day baseline) and the "
                    "check-in rule: red = drift with its matching error, yellow = drift alone. Project maintenance "
                    "classifications, not certified safety states."}


def api_plant_layout(conn, plant_id: int, as_of: str, scenario=None, at=None) -> dict:
    # Simulated machine state is read at `at`, which must lie in the 24 hours
    # up to as_of (playback of the report day, never after the as_of morning).
    if at is not None:
        try:
            at_dt = datetime.fromisoformat(at.replace("T", " "))
        except ValueError:
            raise BadRequest("at must be YYYY-MM-DD HH:MM[:SS]")
        lo = datetime.fromisoformat(as_of) - timedelta(days=1)
        if not lo < at_dt <= datetime.fromisoformat(as_of):
            raise BadRequest("at must lie in the 24 hours up to as_of")
        at = at_dt.strftime("%Y-%m-%d %H:%M:%S")
    state_ts = at or as_of
    from .risk import risk_frame
    p = one(conn, "SELECT plant_id, city, role FROM plant WHERE plant_id = ?", (plant_id,))
    if p is None:
        raise NotFound(f"plant {plant_id} not found")
    if not has_table(conn, "plant_layout"):
        raise BadRequest("layout tables missing: migrate the database to v4")
    lay = one(conn, "SELECT width_m, depth_m, provenance, note FROM plant_layout WHERE plant_id = ?", (plant_id,))
    machines = rows(conn, """
        SELECT m.machine_id, m.machine_name, m.model, m.age_years, mt.name AS machine_type,
               l.zone_code, l.x_m, l.z_m, l.rotation_deg
        FROM machine m JOIN machine_type mt ON mt.source_model = m.model
        JOIN machine_layout l ON l.machine_id = m.machine_id
        WHERE m.plant_id = ? ORDER BY m.machine_id""", (plant_id,))
    d = report_day(as_of)
    rf = risk_frame(conn, d, d, [m["machine_id"] for m in machines])["frame"] if d >= "2015-01-09" else {}
    states = {}
    if scenario:
        for r in conn.execute("""SELECT machine_id, state_code FROM state_interval
                                 WHERE scenario_id = ? AND start_ts <= ? AND end_ts > ?""",
                              (scenario["scenario_id"], state_ts, state_ts)):
            states[r[0]] = r[1]
    for m in machines:
        r = rf.get((m["machine_id"], d))
        m["risk"] = {"score": r["score"], "band": r["band"], "task_kind": r["task_kind"],
                     "breaches": r["breaches"]} if r else None
        m["sim_state"] = states.get(m["machine_id"])
        m["rule_status"] = machine_status(conn, m["machine_id"], as_of)
    zones = {}
    for m in machines:
        z = zones.setdefault(m["zone_code"], {"zone_code": m["zone_code"], "machine_type": m["machine_type"],
                                              "x0": m["x_m"], "x1": m["x_m"], "z0": m["z_m"], "z1": m["z_m"], "count": 0})
        z["x0"], z["x1"] = min(z["x0"], m["x_m"]), max(z["x1"], m["x_m"])
        z["z0"], z["z1"] = min(z["z0"], m["z_m"]), max(z["z1"], m["z_m"])
        z["count"] += 1
    for z in zones.values():
        z.update(x0=z["x0"] - BAY_X / 2, x1=z["x1"] + BAY_X / 2, z0=z["z0"] - BAY_Z / 2, z1=z["z1"] + BAY_Z / 2)
    return {**meta(as_of, ("configured", "derived") + (("simulated",) if scenario else ())),
            "plant": p, "layout": lay, "zones": list(zones.values()), "machines": machines,
            "scenario_id": scenario["scenario_id"] if scenario else None, "state_ts": state_ts if scenario else None,
            "disclaimer": "Schematic layout generated from database records. It is not the real factory geometry "
                          "and this is not a digital twin."}
