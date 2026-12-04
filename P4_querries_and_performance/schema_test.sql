CREATE TABLE IF NOT EXISTS plant (
    plant_id   INTEGER PRIMARY KEY,
    plant_name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS machine (
    machine_id   INTEGER PRIMARY KEY,
    machine_type TEXT NOT NULL,
    type_number  INTEGER NOT NULL,
    plant_id     INTEGER NOT NULL REFERENCES plant(plant_id),
    age_years    INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS telemetry (
    machine_id INTEGER NOT NULL,
    ts         TEXT NOT NULL,
    volt       REAL NOT NULL,
    rotate     REAL NOT NULL,
    pressure   REAL NOT NULL,
    vibration  REAL NOT NULL,
    PRIMARY KEY (machine_id, ts)
);

CREATE TABLE IF NOT EXISTS error_event (
    error_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id INTEGER NOT NULL,
    ts         TEXT NOT NULL,
    error_code TEXT NOT NULL
);
