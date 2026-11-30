# MachineX ER diagram (schema v2)

Owner: Person 1 (Schema architect). Source of truth: [`schema.sql`](../schema.sql).

GitHub draws the diagram below automatically. In VS Code, install the
"Markdown Preview Mermaid Support" extension and press `Ctrl+Shift+V`, or paste the
code block into <https://mermaid.live>.

**How to read it:** `||` means exactly one, `o|` means zero or one, `o{` means zero or many.
So `machine ||--o{ telemetry` reads "one machine has zero or many telemetry readings."
`PK` = primary key, `FK` = foreign key, `UK` = unique key.

```mermaid
erDiagram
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

    machine {
        INTEGER machine_id PK
        TEXT model
        INTEGER age_years
    }
    component {
        TEXT component_code PK
        TEXT description
    }
    technician {
        INTEGER technician_id PK
        TEXT full_name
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
  This guarantees a work order can never point at another machine's alert. See `docs/schema.md`.
- Only **one machine row** is loaded in this version. The diagram shows the structure that
  makes more machines possible later; no multi-machine feature is built.
