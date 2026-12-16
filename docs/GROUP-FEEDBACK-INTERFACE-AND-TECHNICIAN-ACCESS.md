# MachineX: group feedback, interface refinement and personal technician access

Local branch `local/group-feedback-interface`, based on `feature/alert-trigger-interface-integration` at `12c15d6`.
**Local proposal for group review.** Nothing is pushed, merged or deployed; Azure and its databases are untouched.

Prepared by Person 7 (interface owner, Pod C lead).

---

## 1. What changed for each kind of user

| | Public reader (no account) | Technician (own account) | Administrator |
|---|---|---|---|
| Home page `#/` | Germany map, full width | map + **their own** daily check-in beside it | map + "All tasks" check-in or any technician's workload |
| Menu label | "Factory map" | "Factory map & check-in" | "Factory map & check-in" |
| Daily check-in | **not shown at all** (no heading, date picker, cards, totals or buttons) | only work assigned to them | everything, as before |
| `GET /api/technician/check-in` | 401 | own tasks only; another `technician_id` → 403 | any technician (`technician_id` required) |
| `GET /api/technician/workload` | 401 | 403 | yes |
| Work-order status change | 401 | **own** work orders only: planned, in progress, waiting for parts, done | every legal change, including closed |
| Every other write | refused | refused (403) | as before |

All checks are made by the backend on every request; the interface only follows them.

## 2. Assigned work, without inventing data

The check-in's "suggested technician" is a computed recommendation; nothing in the database records it as an assignment.
A technician's personal check-in therefore lists only records that **do** name them:

1. **Work orders** (`work_order.technician_id`, the official T-18 table): Q7 decides who may be assigned, the
   status trigger decides which moves are legal.
2. **Planning-calendar entries** (`maintenance_plan.technician_id`, migration 004) entered by a person
   (`provenance = 'user_entered'`), not cancelled, on that day. Simulated plans are never listed.

A suggestion is labelled "Suggested: … (recommendation, not assigned)" wherever it appears. A technician with nothing
assigned sees "No assigned tasks"; there is no fallback to suggestions.

**History.** The page keeps the 06:00 report date. For a chosen morning a work order is listed when it was requested
and planned by 06:00 that day and not yet completed or closed; its status is rebuilt from its timestamps for that
morning ("in progress since …, now done" is shown when it changed later). Nothing recorded after the morning appears
on an earlier day. Viewing never writes.

Each card shows the machine (name and id), factory, category (maintenance when the matching error code occurred in the
24 h before the alert, as in `predictive.SIGNALS`; otherwise inspection; plans use their plan type), status, date and
time, the alert with its source (immediate trigger or 06:00 check-in), the sensor 24 h average against the 7-day
baseline and threshold, the problem, the assigned technician, the action to prepare, and the work order. The whole
card opens the work order (or the machine for a plan); the separate buttons below it open the machine, sensor
analytics, thresholds, the alert and the work order, keeping the factory, machine and date.

## 3. The only schema change: two columns in the auth database (proposal)

The application database (schema v8) is **unchanged**. The separate auth database gets, on first start, two columns
on `admin_user` and two guards:

```sql
ALTER TABLE admin_user ADD COLUMN role TEXT NOT NULL DEFAULT 'admin' CHECK (role IN ('admin', 'technician'));
ALTER TABLE admin_user ADD COLUMN technician_id INTEGER CHECK (technician_id IS NULL OR technician_id > 0);
CREATE UNIQUE INDEX ux_admin_user_one_account_per_technician ON admin_user (technician_id) WHERE technician_id IS NOT NULL;
-- triggers trg_admin_user_role_insert / _update: a technician account must name a technician, an admin must not
```

Existing accounts become `role = 'admin'`, so `hsbi` keeps working unchanged. Passwords stay scrypt hashes; sessions,
CSRF, throttling and the audit trail are unchanged. The technician row is re-read at every request: a technician set
inactive (`technician.is_active = 0`) loses access immediately. There is no self-registration; an administrator
creates an account on the server:

```
python UI/backend/admin_cli.py --auth-db <auth database> set-technician <username> --technician-id <N> --db <app database>
```

(the password is typed at a hidden prompt; it refuses to turn an administrator into a technician).

**To reverse** (verified on a copy, SQLite 3.50):

```sql
BEGIN;
DELETE FROM session WHERE username IN (SELECT username FROM admin_user WHERE role = 'technician');
DELETE FROM admin_user WHERE role = 'technician';
DROP TRIGGER IF EXISTS trg_admin_user_role_insert;
DROP TRIGGER IF EXISTS trg_admin_user_role_update;
DROP INDEX IF EXISTS ux_admin_user_one_account_per_technician;
ALTER TABLE admin_user DROP COLUMN technician_id;
ALTER TABLE admin_user DROP COLUMN role;
COMMIT;
```

## 4. Interface refinements

* **Home = map.** `#/` and the bare address open the Germany map; the logo returns to it; deep links and refreshes stay
  where they are. Management overview and Reports are unchanged.
* **Auto-hiding top filter bar.** Hidden by default; it slides in at the top edge, from the "Filters" handle, or by
  keyboard focus, stays while a control is in use, and Escape closes it. A pin keeps it open (saved in the browser).
  Sign in / logout stays visible beside the handle.
* **Auto-hiding menu**, pinned independently ("Menu" handle; on phones the pinned menu is the former icon rail).
  All four pin combinations were measured without horizontal overflow; charts resize; both themes; reduced motion.
* **Supply network** and **Machine lifecycle** are removed from the menu and pages. Old links redirect: `#/network`
  to the map, `#/lifecycle` and `#/machine/N/lifecycle` to the machine. `plant_supply`, the lifecycle data, their SQL and
  the API endpoints are kept.
* **Risk & reliability** shows only the Machine ranking (stacked bars, same scores, order, colours, legend, filters,
  tooltips, click-through and CSV) at full width. The risk calculation is unchanged.
* The map's site badges count machines needing maintenance or an inspection at the 06:00 reading (the factory-floor
  status), so the public map no longer depends on the check-in.

## 5. Preserved

Both alert systems (Aron's trigger, Rayan's predictive check-in), migrations 007/008, source-aware uniqueness and
duplicate prevention; the 30 % vibration threshold (the 15/20/30 % discrepancy stays a pending group decision);
machine 17 keeps alert #81 (trigger) and #120 (check-in) side by side. P7: Datasette with the 10 query forms (T-09),
work-order creation with Q7 and trigger-checked transitions (T-18), input validation for forms, JSON and CSV (T-27).
`predictive.py` and its tests are not modified.

## 6. Decisions for the group

1. Technicians may move their **own** work orders to planned, in progress, waiting for parts and done; closing stays an
   administrator's sign-off. Alternative: read-only technicians.
2. Planning-calendar entries count as assignments only when entered by a person (not simulated).
3. Assignments planned after 06:00 appear from the next morning (conservative; alternative: same day).
4. The public work-order list and `/api/daily-report` stay public, as before (with suggestions labelled as such).
5. If deployed, the auth database migrates itself on first start (section 3); nothing else changes in production.

## 7. Tests

The suites are `MachineX-schema/tests` (team), `UI/backend/tests` (including the new `test_technician_access.py`,
23 tests) and `tools/e2e/test_e2e.py` (browser, including 7 new tests for the home page, redirects, both bars, the pin
combinations, the technician check-in and the ranking page). One existing assertion changed on purpose:
`test_security.test_04` now expects the work-order status route to read "administrator or the assigned technician".

Measured on 15 December 2026 (local, Windows 11, Python 3.14 for the suites, system Chrome for the browser):

| Suite | Before (`12c15d6`) | After |
|---|---|---|
| Team, `MachineX-schema/tests` | 154 OK | 154 OK |
| Backend, `UI/backend/tests` | 268 OK, 1 skipped | 291 OK, 1 skipped (268 + 23 new) |
| Browser, `tools/e2e/test_e2e.py` | 15 tests (not re-run for this comparison) | 22 OK (15 updated for the new home and bars + 7 new) |

The skipped backend test compares with a pre-alignment backup that only exists next to an upgraded v4 database; run
against such a database (`machinex-dev-v6.db`) it passes. On that same database two data-dependent `test_devdb` checks
(`test_readme_example_2015_03_31`, `test_tasks_versus_machines_on_demo_morning`) fail identically with the unchanged
code at `12c15d6`: that copy holds an extra recorded task for machine 33, so they are not caused by this change.

Also checked by hand on the local demo: the 10 Datasette query forms (Q1 for 2015-03-31 06:00:00 with an empty plant
returns 10 rows; a bad date is explained, T-27), machine 17 keeps alerts #81 (trigger) and #120 (check-in), and at
390, 568, 768, 820, 1024, 1366 and 1920 px in light and dark there is no horizontal overflow and no console error.
