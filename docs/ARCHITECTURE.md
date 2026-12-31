# System architecture and database design

## Architecture

```mermaid
flowchart LR
    CSV[Public CSV files] --> I[ingest.py]
    I -->|valid rows| DB[(machinex.db)]
    I -->|bad rows| Q[quarantine table]
    DB --> DS[Datasette: queries Q1-Q10 and work orders]
    DB -->|migrated copy| APP[(machinex-app.db)]
    APP --> UI[MachineX web application]
    DB --> R[Parquet and DuckDB monthly report]
```

| Part | Role | Code |
| --- | --- | --- |
| Loader | Checks the source files and fills the database | [`ingest.py`](../MachineX-schema/ingest.py) |
| Team database | Stores all company, sensor and maintenance data | [`schema.sql`](../MachineX-schema/schema.sql) |
| Course interface | Offers the ten queries and work orders in Datasette | [`serve.py`](../MachineX-schema/serve.py) |
| Web application | Maps, analytics, alerts and user accounts | [`UI/`](../UI/README.md) |
| Monthly report | Exports data to Parquet and reports with DuckDB | [`export.py`](../MachineX-schema/export.py) |

The web application has a browser front end and a Python back end. The front end requests data from the back end, and only the back end reads or changes the database. It works on its own copy, so the team database never changes.

See the [front-end and back-end technologies](../MachineX-schema/README.md#technology).

## Database design

The team database has 17 tables in five groups.

| Group | Examples | Purpose |
| --- | --- | --- |
| Company | `plant`, `machine`, `technician` | Who and where |
| Source data | `telemetry`, `error_event`, `failure_event`, `maintenance_event` | What the machines did |
| Rules | `alert_rule` | When a value is abnormal |
| Work | `alert`, `work_order` | What people do about it |
| Data quality | `quarantine` | Which source rows were rejected |

The main relationships:

```mermaid
erDiagram
    plant ||--o{ machine : houses
    machine ||--o{ telemetry : "has readings"
    machine ||--o{ failure_event : "has failures"
    alert_rule ||--o{ alert : opens
    machine ||--o{ alert : raises
    alert |o--o{ work_order : "can lead to"
    technician |o--o{ work_order : "is assigned"
```

- **Normalised:** each fact is stored once.
- **Protected:** keys, `CHECK` constraints and triggers refuse invalid data.
- **Repeatable:** unique keys prevent duplicates when data is loaded again.

## More detail

- [Schema](../MachineX-schema/docs/schema.md) and [full ER diagram](../MachineX-schema/docs/er-diagram.md)
- [Data contract](../MachineX-schema/docs/data-contract.md)
- [Application database and alert systems](DATABASE-AND-ALERTS.md)
