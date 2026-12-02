# MachineX ER diagram (schema v3, RICE & SHINE)

Owner: Person 1 (Schema architect). Source of truth: [`schema.sql`](../schema.sql). Details: [`schema.md`](schema.md).

GitHub draws the diagram below automatically. In VS Code, install the
"Markdown Preview Mermaid Support" extension and press `Ctrl+Shift+V`, or paste the
code block into <https://mermaid.live>.

**How to read it:** `||` means exactly one, `o|` means zero or one, `o{` means zero or many.
So `machine ||--o{ telemetry` reads "one machine has zero or many telemetry readings."
`PK` = primary key, `FK` = foreign key, `UK` = unique key.

```mermaid
erDiagram
    plant ||--o{ machine : "houses"
    plant ||--o{ plant_machine_type : "hosts"
    machine_type ||--o{ plant_machine_type : "is hosted at"
    plant_machine_type ||--o{ machine : "allows"
    machine_type ||--o{ machine : "classifies"
    plant ||--o{ product_series : "assembles"
    plant ||--o{ plant_supply : "supplies"
    plant ||--o{ plant_supply : "receives"
    plant ||--o{ technician_assignment : "is covered by"
    technician ||--o{ technician_assignment : "covers"
    machine ||--o{ telemetry : "has readings"
    machine ||--o{ error_event : "logs errors"
    machine ||--o{ failure_event : "suffers failures"
    machine ||--o{ maintenance_event : "receives maintenance"
    machine ||--o{ alert : "raises alerts"
    machine ||--o{ work_order : "has work orders"
    component ||--o{ failure_event : "fails as"
    component ||--o{ maintenance_event : "is maintained as"
    alert_rule ||--o{ alert : "defines"
    telemetry |o--o{ alert : "may trigger"
    alert |o--o{ work_order : "may lead to"
    technician |o--o{ work_order : "is assigned"
    work_order |o--o{ maintenance_event : "may produce"

    plant {
        INTEGER plant_id PK
        TEXT city UK
        TEXT state
        TEXT role
        INTEGER employees
        INTEGER site_area_m2
    }
    machine_type {
        INTEGER machine_type_id PK
        TEXT source_model UK
        TEXT name UK
        TEXT short_name UK
        TEXT description
    }
    plant_machine_type {
        TEXT source_model PK, FK
        INTEGER plant_id PK, FK
    }
    product_series {
        TEXT series_code PK
        TEXT category
        TEXT product_line
        TEXT example_models
        INTEGER assembly_plant_id FK
        INTEGER annual_capacity
    }
    plant_supply {
        INTEGER supplier_plant_id PK, FK
        INTEGER receiver_plant_id PK, FK
        TEXT goods
    }
    technician_assignment {
        INTEGER technician_id PK, FK
        INTEGER plant_id PK, FK
        INTEGER is_home_plant
    }
    quarantine {
        INTEGER quarantine_id PK
        TEXT source_file UK
        INTEGER line_no UK
        TEXT raw_line
        TEXT reason
    }
    machine {
        INTEGER machine_id PK
        TEXT model FK
        INTEGER age_years
        INTEGER plant_id FK
        TEXT machine_name
    }
    component {
        TEXT component_code PK
        TEXT description
    }
    technician {
        INTEGER technician_id PK
        TEXT full_name
        TEXT specialty
        INTEGER is_active
    }
    alert_rule {
        INTEGER alert_rule_id PK
        TEXT rule_code UK
        TEXT description
        TEXT rule_type
        TEXT metric
        TEXT operator
        REAL threshold
        TEXT severity
        INTEGER is_active
    }
    telemetry {
        INTEGER telemetry_id PK
        INTEGER machine_id FK
        TEXT ts UK
        REAL volt
        REAL rotate
        REAL pressure
        REAL vibration
    }
    error_event {
        INTEGER error_event_id PK
        INTEGER machine_id FK
        TEXT ts UK
        TEXT error_code UK
    }
    failure_event {
        INTEGER failure_event_id PK
        INTEGER machine_id FK
        TEXT ts UK
        TEXT component_code FK
    }
    maintenance_event {
        INTEGER maintenance_event_id PK
        INTEGER machine_id FK
        TEXT ts UK
        TEXT component_code FK
        INTEGER work_order_id FK
    }
    alert {
        INTEGER alert_id PK
        INTEGER machine_id FK
        INTEGER alert_rule_id FK
        INTEGER telemetry_id FK
        TEXT triggered_ts
        REAL observed_value
        TEXT message
        TEXT status
        TEXT acknowledged_ts
        TEXT closed_ts
    }
    work_order {
        INTEGER work_order_id PK
        INTEGER machine_id FK
        INTEGER alert_id FK
        TEXT request_source
        TEXT title
        TEXT description
        INTEGER technician_id FK
        TEXT status
        TEXT requested_ts
        TEXT planned_ts
        TEXT started_ts
        TEXT completed_ts
        TEXT closed_ts
        TEXT technician_note
    }
```

## Notes on what the picture does not show

- `(machine_id, ts)` is unique in `telemetry`; `(machine_id, ts, error_code)` in `error_event`;
  `(machine_id, ts, component_code)` in `failure_event` and `maintenance_event`. These are the
  keys that make re-loading the same CSV safe.
- The links from `alert` to `telemetry`, from `work_order` to `alert`, and from
  `maintenance_event` to `work_order` are **composite foreign keys** that include `machine_id`.
  This guarantees a work order can never point at another machine's alert. See [`schema.md`](schema.md).
- `machine (model, plant_id)` is also a **composite foreign key** to `plant_machine_type`: a
  machine can only stand in a plant that hosts its machine type.
- `technician_assignment` allows at most **one home plant** per technician (partial unique index).
- `quarantine` stands alone on purpose: it holds rejected CSV rows, which by definition do not
  point at valid records. `(source_file, line_no)` is unique.
- All **100 machines** from the source data are loaded, spread over the five plants
  (Düsseldorf 25, Gütersloh 20, Bielefeld 24, Cologne 23, Frankfurt 8).
