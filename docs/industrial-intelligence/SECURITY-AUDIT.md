# MachineX security audit (before any change)

_4 Dec 2026. Local `4e3cb09` (docs-only commit after deployed `9344f34`). Azure: release `9344f34`, DB SHA-256 `b8c9117f…` (unchanged since first deployment: 30 alerts, 0 maintenance plans, 3 scenarios). All probes against the live site were read-only._

## Answer first

**Yes: anonymous visitors could change shared records.** Since the owner's "no login" decision (4 Dec), anyone with the link can:
* record the morning's tasks (insert and close alerts);
* tick or untick inspections;
* create, update, complete or cancel maintenance plans;
* generate up to 10 extra scenarios (each a multi-second computation);
* delete non-built-in scenarios.

Live proof without a write: an anonymous `POST /machinex/api/tasks/999999/inspected` reached the handler and returned **404 "task 999999 not found"**, not 401. Nothing stands between the internet and the write handlers except a same-origin check and rate limits.

## Endpoint inventory (from `UI/backend/app.py` ROUTES + `industrial/routes.py`)

The connection mode is decided per route. `ro` = SQLite opened with `mode=ro`, which SQLite itself enforces, so these routes cannot write even through a bug.

| Endpoint | Method | Function | Modifies DB | Auth now | Public now | Required protection |
|---|---|---|---|---|---|---|
| `/api/daily-report/generate` | POST | Record the morning's tasks (insert alerts; auto-close fixed/normal ones) | **yes** (rw) | none | **yes** | admin + CSRF |
| `/api/tasks/{id}/inspected` | POST | Tick / untick a task (alert status) | **yes** (rw) | none | **yes** | admin + CSRF |
| `/api/maintenance/plans` | POST | Create a maintenance plan | **yes** (rw) | none | **yes** | admin + CSRF |
| `/api/maintenance/plans/{id}` | POST | Edit / reschedule / complete / cancel a plan | **yes** (rw) | none | **yes** | admin + CSRF |
| `/api/scenarios/generate` | POST | Generate a scenario (CPU-heavy, inserts thousands of rows) | **yes** (rw) | none (cap 10) | **yes** | admin + CSRF |
| `/api/scenarios/{id}/delete` | POST | Delete a scenario and its rows (built-ins refused) | **yes** (rw) | none | **yes** | admin + CSRF |
| `/api/maintenance/plans/validate` | POST | Validate a plan without saving | no (ro) | none | yes | stays public (read-only connection) |
| `/api/health`, `/api/plants`, `/api/plants/{id}/machines`, `/api/machines/{id}`, `/api/daily-report`, `/api/daily-report/preview`, `/api/docs` | GET | Rayan's views, check-in, preview | no (ro) | none | yes | public |
| `/api/analytics/overview`, `/api/machines`, `/api/machines/compare`, `/api/machines/{id}/telemetry`, `/api/machines/{id}/thresholds`, `/api/telemetry/compare`, `/api/machines/{id}/lifecycle`, `/api/machines/{id}/risk`, `/api/risk/overview`, `/api/risk/evaluation` | GET | Analytics, thresholds, risk | no (ro) | none | yes | public |
| `/api/states`, `/api/states/catalog`, `/api/episodes/{id}`, `/api/oee`, `/api/reliability`, `/api/scenarios`, `/api/scenarios/profiles`, `/api/scenarios/{id}` | GET | Simulation playback, OEE, reliability | no (ro) | none | yes | public |
| `/api/maintenance/calendar`, `/api/technicians`, `/api/technicians/suggest`, `/api/supply-network`, `/api/plants/{id}/layout` | GET | Planning views, network, 3D layout | no (ro) | none | yes | public |
| `/api/db/overview` | GET | Tables, keys, indexes, row counts | no (ro) | none | yes | public, **without the server path** |
| `/api/db/integrity` | GET | `quick_check` + FK check of the 188 MB file | no (ro) | none | yes | public result **cached** (3.3 s CPU per call) |
| `/api/db/query-plans` | GET | EXPLAIN + timings of a fixed catalogue | no (ro) | none | yes | public (0.4 s, fixed SQL) |
| static files `/…` | GET | Frontend | no | none | yes | public, plus CSP |

Other facts:
* There are no PUT, PATCH or DELETE routes, and no endpoint executes user-supplied SQL.
* Threshold rules (`alert_rule`) and technician assignments have **no** write endpoint; they change only in the database.
* At startup, `app.py` runs `ensure_rules` (no-op when rules exist) and, only with `--reset-alerts`, deletes alerts. These are command-line flags, not reachable over HTTP.
* Visitor selections (date, plant, machine, scenario, theme) live in each browser's `localStorage`. One visitor cannot change another's view; only the six write routes change shared state.

## Findings

| # | Issue | Severity | Status before |
|---|---|---|---|
| S1 | No authentication or authorization: six write routes open to anyone | High | open (owner's earlier choice) |
| S2 | Anonymous CPU-heavy work: scenario generation (capped at 10), `/api/db/integrity` 3.3 s per request | Medium | open |
| S3 | `/api/db/overview` discloses the server path `<data directory>/machinex.db` | Low | open |
| S4 | Error bodies include raw SQLite / exception text (`database error: …`, `internal error: Type: …`) | Low | open |
| S5 | No Content-Security-Policy | Low (defence in depth) | open |
| S6 | CSRF relies on the JSON content type and an Origin check "when present"; no token (needed once cookies authenticate) | Medium once logins exist | open |
| S7 | Backend sends `Access-Control-Allow-Origin: *` (hidden by nginx in production; must go before cookies are used) | Low | open |
| S8 | No audit trail of changes | Low | open |
| S9 | `X-Forwarded-For` is appended to client input; not trustworthy for per-client limits | Info | not used yet |
| S10 | No HSTS (host-wide header; shared with the other application on the host) | Info | out of scope (would change the other application on the host) |

Already in place:
* read-only connections for every GET;
* parameterised SQL (injection tests exist);
* path-traversal guard on static files;
* 64 KB body limit; per-IP rate limits (20 req/s, POST 10/min);
* backend bound to a loopback-only port (unreachable from the internet: timeout);
* HTTP → HTTPS redirect; `nosniff`, `X-Frame-Options DENY`, `Referrer-Policy`, `noindex`;
* user text escaped before HTML insertion (`esc()`, toast uses `textContent`);
* built-in scenarios undeletable.
