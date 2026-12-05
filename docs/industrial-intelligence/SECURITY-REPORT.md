# MachineX security update: public read-only demo + administrator sign-in

_4 Dec 2026. Branch `feature/industrial-intelligence-aligned` (local only, never pushed). Audit commit `827c338` (findings recorded before any change), implementation `b5f40a5`, deployed to Azure as `/opt/machinex/releases/b5f40a5`. No password, hash, session identifier or token appears in this report, in the code or in Git._

## 1. Answer
Before the update, anyone with the link could change shared records: six write endpoints had no authentication. Now:
* Visitors get a **public read-only demo** without an account.
* The six write operations need a **signed-in administrator, a valid CSRF token and a same-origin request**. The server enforces this; the page only mirrors it.
* Verified locally, on the VM and remotely, with the live database byte-for-byte unchanged (`b8c9117f…` before and after).

## 2. Scope and versions
| | Before | After |
|---|---|---|
| Azure release | `9344f34` | `b5f40a5` |
| Live database SHA-256 | `b8c9117f20c95419…` | `b8c9117f20c95419…` (unchanged) |
| Local development database | `e6b63e085d00f257…` | unchanged (tests used temporary copies) |
| `UI/backend/predictive.py` | identical to Rayan's `d3adbe3` | still identical |

## 3. Initial audit (before changes)
The audit is in `SECURITY-AUDIT.md` (commit `827c338`). Main finding (S1): `POST /api/tasks/999999/inspected` sent anonymously from the internet reached the handler and returned **404**, not 401. S2–S10 are listed in the table at the end.

## 4. Endpoint inventory: final protection
| Endpoint | Method | Writes | Access now |
|---|---|---|---|
| `/api/daily-report/generate` | POST | yes | administrator + CSRF + same origin |
| `/api/tasks/{id}/inspected` | POST | yes | administrator + CSRF + same origin |
| `/api/maintenance/plans` | POST | yes | administrator + CSRF + same origin |
| `/api/maintenance/plans/{id}` | POST | yes | administrator + CSRF + same origin |
| `/api/scenarios/generate` | POST | yes | administrator + CSRF + same origin |
| `/api/scenarios/{id}/delete` | POST | yes | administrator + CSRF + same origin (built-ins still refused) |
| `/api/maintenance/plans/validate` | POST | no (read-only connection) | public, same origin |
| `/api/auth/session` | GET | no | public (reports the visitor's own mode) |
| `/api/auth/login`, `/api/auth/logout` | POST | auth DB only | public, same origin, throttled |
| `/api/auth/audit` | GET | no | administrator |
| the other 33 `/api/…` GET routes and static files | GET/HEAD | no (`mode=ro`) | public |

`/api/docs` now reports `"access": "administrator" | "public"` for each route.

## 5. Public demo mode
Without an account, visitors can use every page, chart, map, the 3D factory, simulation playback, OEE, risk, thresholds, database analytics, reports and the plan checker. Selections (date, plant, machine, scenario, theme) stay in each browser's `localStorage`, so one visitor never changes another's view.

## 6. Administrator mode
After "Admin Login", the same six existing write operations are available, with the same business rules. No new management features were added.

## 7. Authentication design
* One or more named administrators are stored in a separate SQLite file, `machinex-auth.db`.
* There is no registration page, no default account and no password in any file.
* Passwords are hashed with **scrypt** from the Python standard library (`hashlib.scrypt`, OpenSSL): N=2¹⁷, r=8, p=1 (128 MiB), a 16-byte random salt and a 64-byte key, compared in constant time. Hashing is serialised so that concurrent sign-ins cannot exhaust the 836 MB VM.
* Why scrypt rather than Argon2id: the prompt allows either. scrypt needs no new package on the server and no compiled dependency. Measured on the VM: 0.41 s per hash, about 185 MB peak service memory against the 350 MB limit.
* Timing: an unknown username is verified against a dummy hash, so response time does not reveal whether a name exists.

## 8. Password policy and setup
* At least 12 characters (at most 1024).
* Passwords are set only through `admin_cli.py` / `machinex-admin`, which refuses to run without an interactive terminal and reads the password twice at a hidden prompt (`getpass`).
* Changing a password signs out every session of that user.

## 9. Sessions
* Token: 32 random bytes from `secrets.token_urlsafe`. The server stores only its **SHA-256**, so a copy of the auth DB cannot be replayed.
* Expiry: idle timeout 60 min, absolute lifetime 8 h. Validated on every request.
* **Rotation and fixation:**
  * every sign-in issues a new token;
  * a token presented during sign-in is revoked;
  * a token chosen by the client is never adopted.
* Logout revokes the token on the server and clears the cookie.
* `machinex-admin revoke-sessions` signs everybody out.

## 10. Cookies
The cookie is `machinex_session=…`, with these attributes:
* `Path=/machinex/`, `Max-Age=28800`, `HttpOnly`, `SameSite=Strict`;
* `Secure` behind nginx;
* no `Domain` attribute, so the cookie is host-only.

Because of the path, the cookie is never sent to BuddyBikes, and its name does not clash with BuddyBikes' cookies. Nothing is stored in `localStorage`. The CSRF token is held in page memory only. A sign-in is refused when nginx reports plain HTTP.

## 11. Throttling and rate limits
* Backend: after 5 failed sign-ins per client, or 20 per username, within 15 minutes → **429** with `Retry-After`. The correct password does not unlock a blocked client early.
  * The client address comes from nginx's `X-Real-IP` (set to `$remote_addr`, overwriting anything the client sent).
  * The stored value is a keyed hash, not the raw address.
* nginx: the sign-in URL is limited to 10/min (burst 5). The existing limits (20 requests/s; POST 10/min) still apply.
* Error messages are generic: "Invalid username or password." for both unknown users and wrong passwords.

## 12. Authorization (deny by default)
* `app.needs_admin()` decides centrally. A request needs an administrator if any of these is true:
  * the route opens a writable connection;
  * the method is not GET (except the explicit read-only list `PUBLIC_NON_GET`);
  * the route is in `ADMIN_GET`.
* Routes added in future are protected by default.
* A test (`test_05`) asserts that every writable route is covered and that every public POST uses a read-only connection.
* Responses: **401** `auth_required` (not signed in), **403** `csrf` (token missing or wrong), **403** for cross-origin or origin-less requests, **415** for non-JSON bodies.

## 13. CSRF and origin
There are three independent layers:
* the synchronizer token (`X-CSRF-Token`, compared in constant time);
* `SameSite=Strict`;
* a mandatory same-origin check: every POST must carry `Origin` (or `Referer`) matching `Host`. A missing origin is now refused; before, it was allowed.

## 14. CORS
The backend no longer sends `Access-Control-Allow-Origin: *`. nginx also strips the header. The API is same-origin only.

## 15. Security headers and CSP
`Content-Security-Policy`:
* `default-src 'self'`;
* `script-src 'self'` plus the SHA-256 of the inline import map (the only inline script);
* `style-src 'self' 'unsafe-inline'` (the chart libraries set inline styles);
* `img-src 'self' data: blob:`; `connect-src 'self'`; `worker-src 'self' blob:`;
* `object-src 'none'`; `base-uri 'self'`; `form-action 'self'`; `frame-ancestors 'none'`;
* no `unsafe-eval`.

One inline `onclick` (Reports → Print) was replaced with a script handler. Other headers: `nosniff`, `X-Frame-Options DENY`, `Referrer-Policy same-origin`, `X-Robots-Tag noindex`. nginx sends each of these exactly once; the backend's copies are hidden. Request bodies are limited to 64 KB.

## 16. Error handling and disclosure
* SQLite errors and unexpected exceptions now return a generic message; details go only to the server log (`journalctl -u machinex`). A test injects an error containing a path and checks that the path does not leak.
* `/api/db/overview` shows the file name only (`machinex.db`), no longer `/var/lib/machinex/…`.
* Integrity errors (409) are only reachable by administrators.

## 17. Database protection
* Public reads use `mode=ro` connections, which SQLite itself enforces.
* Security data (accounts, sessions, attempts, audit) lives in the separate `machinex-auth.db`. It is mode 640, owner `machinex`, and is:
  * never opened by analytics code;
  * absent from `/api/db/overview`;
  * not served as a static file (tested).
* No migration of `machinex.db`: the historical records were not touched.
* The 3.3 s integrity check is cached for 10 minutes for public visitors, and recomputed when the file changes.

## 18. Simulation
Generate and delete are administrator-only. Playback of every scenario stays public. `MACHINEX_PUBLIC=1` still keeps the three built-in scenarios undeletable, also for administrators (tested), and caps extra scenarios at 10.

## 19. Business rules and mathematics
These rules are unchanged and still enforced for administrators:
* task locks (409);
* plan validation (400);
* plan status values;
* built-in scenario protection.

`predictive.py` and the threshold and risk mathematics are untouched.

## 20. Audit trail
`audit_log` records time (UTC), actor, action, entity, id, result and a short detail:
* sign-ins (`ok` / `denied`), logouts;
* password set, account deleted, sessions revoked;
* every administrator write (`tasks_recorded`, `task_inspected`, `plan_created`, `plan_updated`, `scenario_generated`, `scenario_deleted`), with the result or HTTP error.

It never stores passwords, cookies, tokens or CSRF values (tested). It is readable only by an administrator (`/api/auth/audit`, 401 for the public) or on the server (`sudo machinex-admin audit`).

## 21. User interface (minimal changes)
* The header shows the chip **"Public Demo — Read Only"** with an **"Admin Login"** button; after sign-in it shows **"● Administrator Mode"** with **"Logout"**.
* Each protected control is disabled, with its own tooltip:
  * Record tasks: "Administrator access required to record tasks."
  * Inspection checkbox: "Administrator access required to record this inspection."
  * Save plan: "Administrator access required to save maintenance plans."
  * Mark done / Cancel plan: "Administrator access required to change this plan."
  * Generate: "Administrator access required to generate scenarios."
  * Delete: "Administrator access required to delete scenarios."
* Short visible hints are shown in public mode only.
* In public mode, calendar drag and resize are off; the plan form and "Check plan" still work.
* The sign-in dialog uses `autocomplete` hints, a generic error and clears the password.
* An expired session switches the page back to public mode with a notice.

## 22. New security tests (`UI/backend/tests/test_security.py`, 25 tests)
* Anonymous requests to all six writes get 401 and leave the DB hash unchanged.
* Reads, the plan checker and the docs stay public and write nothing.
* Policy coverage of every route.
* Generic sign-in errors.
* Cookie flags, locally and behind the proxy.
* Plain-HTTP sign-in is refused.
* Throttling, including that other clients are not locked out.
* CSRF missing, empty or wrong → 403.
* Cross-origin and origin-less requests → 403, even with a session.
* Business rules still apply to the administrator.
* Logout, token rotation and revocation, idle and absolute expiry, forged and oversized cookies, password change signs out every session.
* No plaintext secrets in the auth DB.
* Audit contents, with no secrets; the audit log is not public.
* No paths or security tables in DB analytics.
* Generic 500 errors.
* Headers: CSP present, no CORS wildcard.
* The CLI refuses to run without a terminal.
* No default account.

## 23. Regression results
| Suite | Before | After |
|---|---|---|
| Backend (local) | 123 OK | **148 OK** (123 existing + 25 new) |
| Backend on the VM, with a temporary copy of the live DB | 123 (1 skipped) | **148 OK (1 skipped)** |
| Team / schema (`MachineX-schema/tests`) | 90 OK | **90 OK** (local and VM) |
| Browser e2e (Playwright, local) | 12 OK | **15 OK** (12 existing + 3 new) |
| Deployment smoke (VM and remote) | 27/27 | **35/35** (27 existing + 8 security) |
| Remote browser (`browser_remote.py … direct`) | 6/6 | **6/6** |

Four existing HTTP tests and two e2e tests wrote anonymously. They now sign in as a throw-away administrator created in a temporary folder, with a random password. Their assertions are unchanged except one: `test_3_write_guard` now also expects **401** for an anonymous same-origin write.

## 24. Browser tests (two separate sessions)
Run in Chrome on a temporary copy of the development database at `127.0.0.1`, with a generated test administrator that was deleted afterwards.
* **User A (public, no cookie):**
  * mode "public";
  * every protected control disabled, with its tooltip;
  * a direct `fetch` POST to `/api/tasks/13/inspected` → **401**;
  * no CSP violations on any view (3D, charts, calendar, network, reports);
  * no console errors.
* **User B (administrator), at the same time:**
  * signed in through the dialog; the chip shows Administrator Mode;
  * ticked one inspection, which was saved (the CSRF header was sent) and audited as `task_inspected alert 13 ok`;
  * the cookie is HttpOnly (`document.cookie` cannot see it); `localStorage` holds no token;
  * after Logout, back in public mode with controls disabled;
  * a wrong password shows "Invalid username or password." and the field is cleared.
* **Live site after deployment:** public chip, Generate disabled, no CSP violations, no console errors.

## 25. Azure infrastructure
* **HTTPS:** the Let's Encrypt certificate is valid until 12 Feb 2027; HTTP returns 301 to HTTPS (also for the sign-in URL). The URL is the same as before.
* **Backend exposure:** the backend listens only on `127.0.0.1:8010`; a connection from the internet times out.
* **Proxy:** nginx passes `Host`, `X-Forwarded-Proto`, `X-Real-IP` and `X-Forwarded-Prefix`, defined in the new shared snippet `machinex-proxy.conf`.
* **Firewall (NSG):** unchanged, allowing only 22, 80 and 443.
* **No change to BuddyBikes:** the site file `/etc/nginx/sites-available/buddybikes` was not edited, and BuddyBikes still returns 200.
* **Cost:** no new Azure resources, no paid services.

## 26. Backups and rollback
Taken before the update:
* DB backups `machinex-20261204T004610Z.db.gz` (explicit) and `…T004914Z.db.gz` (deploy script), both gzip-verified;
* `/var/lib/machinex/pre-security-9344f34-<UTC>.tgz` containing:
  * release `9344f34`;
  * `snippets/machinex.conf` and `conf.d/machinex-ratelimit.conf`;
  * `sites-available/buddybikes`;
  * the three systemd units;
* local tag `checkpoint/pre-security-9344f34`.

**Rollback:**
```
sudo ln -sfn /opt/machinex/releases/9344f34 /opt/machinex/current
sudo tar -xzf /var/lib/machinex/pre-security-9344f34-*.tgz -C / etc/nginx/snippets/machinex.conf etc/nginx/conf.d/machinex-ratelimit.conf etc/systemd/system/machinex.service
sudo systemctl daemon-reload && sudo nginx -t && sudo systemctl reload nginx && sudo systemctl restart machinex
```
The old release does not read `machinex-auth.db`, so that file can stay.

## 27. Deployment
* `sh deploy/azure/deploy_release.sh`: committed tree only, DB backup first, new release directory, symlink switch.
* Installed: units, nginx snippets and the `machinex-admin` tool.
* Ran `nginx -t` before reload, restarted **only** `machinex`, and the on-VM smoke test passed 35/35.
* The live DB was not overwritten. The service created an empty `machinex-auth.db` at start-up, with no account in it.

## 28. Final remote verification (no live writes)
* Remote smoke 35/35 and remote browser 6/6.
* Response headers checked.
* Sign-in with a non-existent probe user: generic 401, audited as `(unknown user) login denied`.
* Anonymous write probes target the non-existent alert 999999 and are refused at 401 before any handler runs.
* Live DB SHA-256 unchanged.
* Administrator list empty.
* Service memory 53 MB.

## 29. Administrator setup, residual risks, compliance
**Set the administrator password (owner only, privately).** Run this from the laptop:
```
ssh -t -i ~/.ssh/azure_n8n_ed25519 azureuser@135.116.81.235 sudo machinex-admin set-password <username>
```
Type the password twice at the hidden prompt. Then open https://buddybikes-hsbi.swedencentral.cloudapp.azure.com/machinex/ → **Admin Login**.

Other commands: `sudo machinex-admin list | revoke-sessions | delete <username> | audit --limit 50`.

Until a password is set, nobody can sign in, and the site is a pure read-only demo.

**Residual risks and notes:**
* No HSTS: it is a host-wide header shared with BuddyBikes, so left out of scope.
* `style-src 'unsafe-inline'`, required by the chart libraries.
* Single factor: no MFA.
* `machinex-auth.db` is not in the daily backup. That is deliberate: no hashes in backup archives, and a lost account is re-created with `set-password`.
* The old, inactive Basic-auth helper `machinex-passwd` was kept, not deleted.

**Compliance with the restrictions:**
* Nothing pushed; no PR; `main` unchanged (`c2a94c5` = `origin/main`).
* Rayan's implementation and runtime DB untouched; group reference documents untouched.
* Earlier alternative implementation not restored.
* No historical records deleted.
* No feature removed.
* BuddyBikes unchanged.
* No purchases or paid services.
* HTTPS intact.
* No credentials in Git, the report or the screenshots.
* No intrusive testing of other systems.

## Issue table
| Security issue | Initial status | Correction | Verification evidence | Final status |
|---|---|---|---|---|
| S1 Anonymous writes on 6 endpoints | Open: anonymous POST reached the handler (404) | Central deny-by-default `needs_admin`; administrator session + CSRF + origin | `test_01`, `test_05`, e2e `test_13`; remote smoke "anonymous write refused: 401" | Fixed |
| S2 Anonymous CPU-heavy work (generation, integrity) | Open | Generation is administrator-only; integrity result cached 10 min | `test_01`; cache implemented in `dbinfo.py` | Fixed |
| S3 Server path in `/api/db/overview` | Open (`/var/lib/machinex/machinex.db`) | File name only | `test_43`; remote smoke "no server path" | Fixed |
| S4 Raw SQLite / exception text in errors | Open | Generic 500 body; details in the server log | `test_44` | Fixed |
| S5 No CSP | Open | Strict CSP with import-map hash, no unsafe-eval; inline onclick removed | `test_45`; browser: 0 violations locally and live | Fixed |
| S6 CSRF relied on content type + optional Origin | Open | Synchronizer token + SameSite=Strict + mandatory Origin | `test_20`, `test_21`; remote "origin-less write refused: 403" | Fixed |
| S7 `Access-Control-Allow-Origin: *` | Open (hidden by nginx) | Removed in the backend | `test_45`; remote smoke "no Access-Control-Allow-Origin" | Fixed |
| S8 No audit trail | Open | `audit_log` in the separate auth DB; administrator/CLI access only | `test_41`, `test_42`; live audit shows the denied probe | Fixed |
| S9 Client-supplied `X-Forwarded-For` | Info | Throttling uses nginx `X-Real-IP` (overwritten), keyed hash stored | `test_13` | Fixed |
| S10 No HSTS | Info | Not changed (host-wide header would affect BuddyBikes) | n/a | Accepted (out of scope) |
| New: brute force on sign-in | n/a | Backend throttling (5/client, 20/user per 15 min) + nginx 10/min | `test_13` | Mitigated |
| New: session theft or fixation | n/a | Hashed tokens, rotation on sign-in, idle/absolute expiry, HttpOnly/Secure/SameSite cookie scoped to `/machinex/` | `test_11`, `test_30`–`test_34`, e2e `test_14` | Mitigated |
| New: plaintext or default credentials | n/a | scrypt hashes only; no default account; interactive CLI only | `test_40`, `test_46`, `test_47`; live `machinex-admin list` empty | Mitigated |
