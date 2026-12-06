# Work-order workflow (T-18)

Owner: Person 7. Rules: Person 1 (`work_order` table and its CHECKs), Person 5 (status trigger, T-14). Accepted when (backlog): *a Datasette writable canned query or a small app creates a work order with bound parameters*; requirement 7: *a work order can be created, moved and closed there, and an illegal move shows a clear message.*

MachineX uses the "small app" option, built into Datasette as a plugin (`plugins/machinex_interface.py`). Plain writable canned queries could not filter technicians by plant, show the database's refusal next to the form, or refuse an edited request with a clear reason.

## 1. The table (source of truth: `schema.sql`)

| Column | Rule |
| --- | --- |
| `work_order_id` | INTEGER PRIMARY KEY, shown after creation |
| `machine_id` | NOT NULL, FK → `machine` |
| `alert_id` | NULL for an operator report; composite FK `(alert_id, machine_id)` → `alert`, so the alert must belong to the same machine |
| `request_source` | `alert` or `operator_report`; `alert` requires `alert_id` |
| `title` | NOT NULL, not blank |
| `description` | optional |
| `technician_id` | FK → `technician`; required once the status is beyond `requested` |
| `status` | `requested`, `planned`, `in_progress`, `waiting_parts`, `done`, `closed` (default `requested`) |
| `requested_ts`, `planned_ts`, `started_ts`, `completed_ts`, `closed_ts` | real `YYYY-MM-DD HH:MM:SS` timestamps; planned and completed not before requested, closed not before completed |
| `technician_note` | required (not blank) for `done` and `closed`, together with `completed_ts` |

The schema has no priority or scheduled-date column, so the form has none. Times are **data time** (2015), never today's date, like every query.

## 2. Status transitions (Person 5, `trg_work_order_status_transitions`)

```
requested -> planned -> in_progress -> done -> closed
                          ^     |
                          |     v
                       waiting_parts
```

Any other change is refused by the trigger with `RAISE(ABORT, 'illegal status change: <old> -> <new>')`. The interface does **not** keep its own copy of this list: `legal_next_statuses()` (`interface/work_orders.py`) tries every status inside a savepoint that is always rolled back, and lists as *allowed* those the trigger accepts. The trigger fires before the CHECK constraints, so a CHECK failure during this probe means "allowed, but needs more fields". If the trigger is missing from the database, the pages say so.

**Dependency:** the trigger is on Person 5's branch `P5-Integrity-and-Automation` (commit `ea60662`, 4 Dec 2026), not yet on `main`. This branch is based on it. On a database built without it, illegal moves would not be refused, and the pages show a warning.

## 3. Pages

| Page | URL | Who |
| --- | --- | --- |
| List with status filter | `/-/work-orders` | everyone |
| Create | `/-/work-orders/new` | form visible to everyone, submit only when signed in |
| One work order, status form | `/-/work-orders/<id>` | everyone sees it, only the signed-in user can change it |
| Same data as query forms | WO1 `/machinex/wo1_work_orders`, WO2 `/machinex/wo2_work_order`, WO3 `/machinex/wo3_eligible_technicians` | everyone |

**Create** has two steps. First the machine (grouped by plant): this shows its type and plant, links to Q2 and Q7, and loads the technicians who may be assigned. Then the work order: title, description, *raised from* (operator report, or one of this machine's alerts if it has any), technician (optional while `requested`) and the request time. A new work order always starts as `requested`: the trigger only guards UPDATEs, so inserting any other status would skip the workflow. After saving, the page shows *Work order #N was created with status requested*, with a link to read it back through WO2.

**Status change** offers the statuses the trigger allows from the current one, and in a second group the ones it refuses (choose one to see the database's message). The form has the fields the statuses need: time (planned, started, completed or closed), technician (for planned), technician note (for done). `in_progress` keeps the first start time when work resumes after `waiting_parts`.

## 4. Q7 technician coverage

Only technicians who cover the machine's plant may be assigned.

- **In the form:** the list comes from WO3, which is Q7's joins and filter plus `technician_id` (Q7 itself has no id column). `tests/test_interface.py` checks that WO3 and Q7 list the same technicians for every machine.
- **On the server:** the schema does not enforce coverage, so `_check_coverage()` runs `wo_technician_covers` (the same join) inside the same transaction as the INSERT or UPDATE, both on create and on *planned*. An edited request (for example a technician id added to the list by hand) is refused with *Tom Brown does not cover Düsseldorf, so they cannot be assigned to this machine* (evidence `WO-13`). Inactive technicians are refused too.
- **Specialty** is shown next to each name but is not a rule: Q7's rule is the plant.
- **No technician:** if no active technician covers the plant, the form says so. The work order can still be created as `requested`, but not planned.

Who covers what (from `seed.sql`): Düsseldorf: Anna Schulte (home), Petra Lange (home), Elif Demir. Gütersloh: Murat Yilmaz (home), Tom Brown (home), Petra Lange. Bielefeld: Lukas Meyer (home), Tom Brown, Petra Lange. Cologne: Elif Demir (home), Lukas Meyer, Petra Lange. Frankfurt: Thomas Huber (home).

## 5. Transactions and the database as the authority

`_run()` in `interface/work_orders.py`:

1. `PRAGMA foreign_keys = ON` (Datasette does not switch it on for its write connection);
2. `BEGIN IMMEDIATE`;
3. the checks and the INSERT or UPDATE;
4. `COMMIT`, or `ROLLBACK` on any error.

A refusal therefore never leaves a partial row (tests: `test_missing_title_saves_nothing`, `test_foreign_key_refuses_an_alert_that_does_not_exist`, and others). When SQLite refuses, the page shows:

```
The work order could not be updated. The database refused the change, so nothing was saved.
Database rejection: illegal status change: requested -> closed
The status trigger allows: requested → planned → in_progress, in_progress ↔ waiting_parts,
in_progress → done → closed. Please complete the required preceding status before trying again.
The work order is unchanged: it is still requested.
```

The second line is SQLite's own text, unchanged. The explanation under it is chosen by the kind of error (trigger, CHECK, foreign key, NOT NULL). No traceback, file path or other internal detail is shown.

## 6. Bound parameters

Every statement is in `work_orders.sql` and uses `:name` parameters. For example:

```sql
UPDATE work_order SET status = 'done', completed_ts = :event_ts, technician_note = :technician_note
WHERE work_order_id = :work_order_id;
```

`interface/work_orders.py` passes a dict: `c.execute(SQL["wo_set_done"], params)`. No SQL is built from input: there is no f-string, `%` or `+` on SQL text, and no table or column name ever comes from a request. A test reads the source to make sure (`test_no_statement_formats_values_into_sql`). Ids must be whole numbers before they reach SQL. A title such as `x'); DROP TABLE work_order; --` is stored as that text (`test_injection_text_is_stored_as_text`).

## 7. Alerts, plans, work orders and maintenance events are different things

| Thing | Table | Made by | Meaning |
| --- | --- | --- | --- |
| Alert | `alert` | Person 5's telemetry trigger (T-15), on live readings | A rule was breached |
| Inspection or maintenance recommendation | none (query result) | Q1, a ranking | Which machine to look at first |
| Work order | `work_order` | A person, on these pages | Work to be done, with a status and a technician |
| Maintenance event | `maintenance_event` | Historical source data (2015 CSV), or later a completed work order | A component was replaced |

Creating or closing a work order here does **not** create an alert or a maintenance event, and browsing creates nothing.
