# Work orders

A work order describes a maintenance job for one machine. It can be created from an alert or from an operator's report.

## Status changes

```mermaid
stateDiagram-v2
    [*] --> requested
    requested --> planned
    planned --> in_progress
    in_progress --> waiting_parts
    waiting_parts --> in_progress
    in_progress --> done
    done --> closed
    closed --> [*]
```

The database trigger `trg_work_order_status_transitions` refuses every other change. The interface asks the trigger which changes are allowed, so the rule exists only once.

## Rules in the database

| Rule | Enforced by |
| --- | --- |
| Only legal status changes | Trigger |
| The machine, technician and alert must exist | Foreign keys |
| The alert must belong to the same machine | Composite foreign key |
| A technician is required after *requested* | `CHECK` |
| A technician note is required for *done* and *closed* | `CHECK` |
| Times must be in the right order | `CHECK` |

## Technician coverage

Only technicians who cover the machine's plant can be assigned. The form offers only these technicians (query Q7), and the server checks again before saving. The database itself does not enforce this rule.

## Pages

| Page | Address |
| --- | --- |
| List of work orders | `/-/work-orders` |
| Create a work order | `/-/work-orders/new` |
| View or change one | `/-/work-orders/<id>` |

## Transactions

Each change runs in one transaction. If a check or database rule fails, everything is rolled back and the page explains why. Nothing is saved halfway.

## Bound parameters

All SQL is in [`work_orders.sql`](../../work_orders.sql) and uses named parameters:

```sql
UPDATE work_order SET status = 'done', completed_ts = :event_ts, technician_note = :technician_note
WHERE work_order_id = :work_order_id;
```

A title such as `x'); DROP TABLE work_order; --` is stored as ordinary text.

## Related records

| Record | Meaning |
| --- | --- |
| Alert | A sensor rule was broken |
| Work order | Work that someone needs to do |
| Maintenance event | A component that was replaced, from the 2015 data |

Closing a work order does not create a maintenance event.
