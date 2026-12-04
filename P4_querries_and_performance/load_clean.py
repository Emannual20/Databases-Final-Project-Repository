import csv
import os
import sqlite3
import sys

db = sys.argv[1] if len(sys.argv) > 1 else "t.db"
up = sys.argv[2] if len(sys.argv) > 2 else "data/clean"

if os.path.exists(db):
    os.remove(db)

conn = sqlite3.connect(db)
with open("schema_test.sql", "r", encoding="utf-8") as f:
    conn.executescript(f.read())

plants = ["Düsseldorf", "Gütersloh", "Bielefeld", "Cologne", "Frankfurt"]
for idx, name in enumerate(plants, start=1):
    conn.execute("INSERT OR IGNORE INTO plant (plant_id, plant_name) VALUES (?, ?)", (idx, name))

plant_ids = dict(conn.execute("SELECT plant_name, plant_id FROM plant").fetchall())
labels = {
    1: ("Hydraulic Fixture", 1, "Düsseldorf"),
    2: ("Line Station", 1, "Düsseldorf"),
    11: ("Test Bench", 1, "Gütersloh"),
    17: ("Machining Centre", 3, "Gütersloh"),
}

m_count = 0
with open(os.path.join(up, "PdM_machines.csv"), "r", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        mid = int(row["machineID"])
        mtype, tnum, pname = labels.get(mid, (row["model"], mid, "Gütersloh"))
        conn.execute(
            "INSERT INTO machine (machine_id, machine_type, type_number, plant_id, age_years) VALUES (?, ?, ?, ?, ?)",
            (mid, mtype, tnum, plant_ids[pname], int(row["age"])),
        )
        m_count += 1

with open(os.path.join(up, "PdM_telemetry.csv"), "r", encoding="utf-8") as f:
    t_rows = [
        (int(r["machineID"]), r["datetime"], float(r["volt"]), float(r["rotate"]), float(r["pressure"]), float(r["vibration"]))
        for r in csv.DictReader(f)
    ]
    conn.executemany(
        "INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) VALUES (?, ?, ?, ?, ?, ?)",
        t_rows,
    )

with open(os.path.join(up, "PdM_errors.csv"), "r", encoding="utf-8") as f:
    e_rows = [(int(r["machineID"]), r["datetime"], r["errorID"]) for r in csv.DictReader(f)]
    conn.executemany(
        "INSERT INTO error_event (machine_id, ts, error_code) VALUES (?, ?, ?)",
        e_rows,
    )

conn.commit()
conn.close()
print({"plant": len(plants), "machine": m_count, "telemetry": len(t_rows), "error_event": len(e_rows)})
