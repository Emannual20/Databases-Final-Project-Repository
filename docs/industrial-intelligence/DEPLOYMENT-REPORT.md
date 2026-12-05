# MachineX: Azure deployment, verification and learning guide

_4 December 2026 (VM clock: 3 Dec, 23:xx UTC). For independent review and for study. Every number here was measured, queried or tested; nothing is estimated unless it says so._

---

## A. Executive summary

* **Status: deployed and verified.** MachineX runs on your existing Azure VM `n8n-weather-server`, next to BuddyBikes, and is reachable from any device at
  **https://buddybikes-hsbi.swedencentral.cloudapp.azure.com/machinex/**
* **Version:** branch `feature/industrial-intelligence-aligned`, commit `5633db8` (the aligned application `f22d911` plus deployment commits only; no feature change).
* **Access:** public HTTPS, **no login**, by your decision of 4 Dec ("no Authorization when I have link"). An HTTP Basic-auth layer was built and tested first (all paths 401 without a login) and is kept, commented out, for re-enabling in one step (§L).
* **Independent of the laptop:** systemd service on the VM, starts at boot, restarts after crashes; database on the VM's persistent disk. Your laptop's MachineX server (port 8002) was stopped and the site kept working.
* **Database:** all 38 tables content-identical to your local `machinex-dev-v5.db`.
* **Tests:** 100 backend tests and 90 team tests pass locally; on the VM (final release) 99 + 90 pass, with 1 deliberate skip (the pre-alignment comparison database is not deployed). 12 local browser tests pass. 5 real-browser tests pass over the public internet (42 page loads, the demo, a real WebGL click, simulation). 27/27 smoke checks pass on the VM and over the internet.
* **Cost:** no new Azure resource. December so far €0.40; €77 of €91 student credit left.
* **Limitations:** no full VM reboot was performed (it would interrupt BuddyBikes; startup configuration verified instead). The phone's own network reached the site (HTTP 200), but the page was not seen rendered on the phone because its screen is PIN-locked. The site is public, so anyone with the link can also use the write features, within the guards in §J.

## B. Azure virtual machine

| Item | Value (source) |
|---|---|
| Subscription | Azure for Students, Enabled (`az account show`) |
| VM / resource group / region | `n8n-weather-server` / `n8n-weather-rg` / Sweden Central, zone 1 (instance metadata) |
| OS | Ubuntu 24.04.4 LTS, kernel 7.0.0-1017-azure |
| Size | Standard_B2ats_v2: 2 vCPU, 836 MB RAM usable (~530 MB available with BuddyBikes running), 2 GB swap file |
| Storage | 64 GB Premium SSD OS disk (`/dev/sda1`, ext4), 55 GB free; MachineX data lives on this persistent disk |
| Power | VM running, up 18 days |
| Network | static Standard public IP 135.116.81.235, DNS name `buddybikes-hsbi.swedencentral.cloudapp.azure.com`, private IP 172.16.0.4 |
| NSG `n8n-weather-server-nsg` | inbound allow 22 (SSH, key-only) and 80/443; Azure defaults otherwise; **unchanged by this deployment** |
| OS firewall | ufw inactive (NSG is the firewall); unchanged |
| Authentication | SSH key only (password login disabled) |
| Auto-shutdown | none configured (no schedule resource in the group); the VM already runs 24/7 for BuddyBikes; unchanged |
| Existing software | nginx 1.24 (TLS via Let's Encrypt until 12 Feb 2027, auto-renewal), BuddyBikes (gunicorn on 127.0.0.1:8000), Python 3.12.3, SQLite 3.45.1; no previous MachineX |
| Costs (Cost Management API, actual) | Nov 2026: VM €0.00, disk €0.00, bandwidth €0.00002, public IP ("Virtual Network") €3.23. Dec 1–3: €0.30 (portal: €0.40). Credit €77 of €91, expires 26 Jul 2027 |

**Sufficient?** Yes. MachineX uses 18 MB idle and 126 MB at its measured peak (the heaviest OEE query). It is capped at 500 MB, so it can never take memory from BuddyBikes. MachineX itself adds no cost. The VM, disk and IP already exist and were already running 24/7.

## C. Application access

| Question | Answer |
|---|---|
| Remote URL | **https://buddybikes-hsbi.swedencentral.cloudapp.azure.com/machinex/** |
| HTTPS | yes, valid Let's Encrypt certificate (shared with BuddyBikes); `http://` redirects to `https://` |
| Login | no (your decision). Anyone with the link can open it; search engines are asked not to index it (`X-Robots-Tag: noindex`) |
| VPN / tunnel | none needed |
| Stable URL | yes: static public IP and a fixed Azure DNS name |
| Other devices | yes, any browser with internet (tested: headless Chrome over the internet, your Chrome, your phone's network stack) |
| Laptop off | yes. Nothing on the laptop is involved; MachineX is available whenever the VM is running |

The hostname contains "buddybikes" because one public IP has one Azure DNS name. Renaming it would break BuddyBikes or need a paid custom domain, so MachineX lives under `/machinex/`.

## D. Local project

| Item | Path |
|---|---|
| Project root | `<local project folder>` |
| Branch / commit | `feature/industrial-intelligence-aligned` / latest commit (`git log -1`; deployed `5633db8` + this figure update) |
| Local database | `C:\Users\HP\AppData\Local\MachineX\machinex-dev-v5.db` (unchanged, SHA-256 `e6b63e08…`) |
| Documentation | `docs\industrial-intelligence\` (this report, ALIGNMENT-REPORT.md, methodology.md, api.md, schema-er.md, …), `MachineX-schema\docs\` (team specification), `deploy\azure\README.md` (runbook) |
| Tests | `UI\backend\tests\`, `MachineX-schema\tests\`, `tools\e2e\`, `tools\deploy\` |
| Deployment snapshot | `C:\Users\HP\AppData\Local\MachineX\deploy-20261203\` (the exact database snapshot sent: `machinex-20261203T225658Z.db.gz` + checks JSON + table fingerprints) |

## E. Azure deployment

| Item | Path |
|---|---|
| Code | `/opt/machinex/releases/<commit>` (root-owned, read-only); active `/opt/machinex/current` → the latest release; older releases kept for rollback |
| Database | `/var/lib/machinex/machinex.db` (user `machinex`, mode 640) |
| Service | `machinex.service` (`/etc/systemd/system/machinex.service`), backend on 127.0.0.1:8010, user `machinex` (no login shell) |
| Runtime configuration | the service unit (flags `--host 127.0.0.1 --port 8010 --db …`, `MACHINEX_PUBLIC=1`) |
| Reverse proxy | `/etc/nginx/snippets/machinex.conf`, one `include` line in `/etc/nginx/sites-available/buddybikes` (backup: `buddybikes.bak-before-machinex-20261203T2300…`), `/etc/nginx/conf.d/machinex-ratelimit.conf` |
| Logs | `journalctl -u machinex`; nginx `/var/log/nginx/access.log`, `error.log` |
| Backups | `/var/lib/machinex/backups/` (daily 03:30 UTC via `machinex-backup.timer`, keeps 7, each with an integrity report) |
| Tools | `/usr/local/sbin/machinex-passwd` (only for re-enabling a login), `/opt/machinex/current/deploy/azure/machinex_db.py` (check / backup / restore) |

## F. Architecture (as deployed)

```
any browser (laptop, phone, tablet)
   │  HTTPS 443  (Azure NSG: 80/443 open, unchanged)
   ▼
nginx on the VM ── /            → BuddyBikes (gunicorn 127.0.0.1:8000)      [unchanged]
   │              /machinex/    → TLS, rate limits (20 req/s; POST 10/min per visitor), security headers
   ▼
machinex.service  python3 UI/backend/app.py  127.0.0.1:8010   (standard library only; user machinex)
   │   serves UI/frontend (HTML, JS modules, vendored ECharts, three.js, Cytoscape, Tabulator, FullCalendar, vis-timeline)
   │   and the JSON API /api/… (read-only connections for every GET)
   ▼
SQLite /var/lib/machinex/machinex.db  (persistent Premium SSD)  ── daily backup → /var/lib/machinex/backups
```
The 3D view, charts and calendar render in the visitor's browser (WebGL), so the VM needs no GPU.

## G. Module verification (deployed site)

Common to every module: rendered over the internet in real Chrome in both Historical and Simulation mode with no console error, failed request, write request or request to another host (`browser_remote.py`, test 2). Data comes from the VM's SQLite through the API. No deployment bug was specific to one module.

| Module | Remote tests performed | Result |
|---|---|---|
| Management overview | KPIs, 5/7 machines vs 6/8 tasks via API (smoke) | pass |
| Sensor analytics (voltage, rotation, pressure, vibration) | route render, telemetry API | pass |
| Machine lifecycle | route render (machine 17) | pass |
| Machine explorer | route render, approved names | pass |
| Predictive check-in | demo: Machining Centre 3, Gütersloh, +31.9 % vibration, Petra Lange; 6/8 tasks; Tom Brown present | pass |
| Risk & reliability | MTBF, MTTR (restoration), active repair, Simulated badges | pass |
| Planning calendar | route render; optional-layer notice | pass (writes not exercised on the live DB) |
| Supply network | 5 nodes, 5 links (API); approved names on page | pass |
| 3D factory | WebGL canvas; real mouse click selects the right machine in Gütersloh and Frankfurt; 2D fallback | pass |
| States, downtime, OEE | OEE/A/P/Q KPIs; API OEE scenario 1, 7 d = 0.840731 (identical to the local independent recomputation) | pass |
| Scenarios | route render | pass (generation not exercised on the live DB; unit-tested) |
| Database analytics, reports | route render, `/api/db/overview` | pass |
| Rayan's map, floor, list views | `#/`, `#/site/2`, `#/site/5`, `#/view` | pass |

Deployment bugs found and fixed: (1) API base path for the `/machinex/` mount; (2) CRLF line endings from `git archive` (would break the shell scripts); (3) tracked bytecode shipped (excluded); (4) `HEAD` requests answered 501 (now 200). Details in §J.

## H. Database preservation

| Table | Local v5 | Deployed |
|---|---:|---:|
| plant / machine / technician | 5 / 100 / 7 | 5 / 100 / 7 |
| telemetry | 876,100 | 876,100 |
| error_event / failure_event / maintenance_event | 3,919 / 761 / 3,286 | same |
| technician_assignment / plant_supply / alert_rule | 13 / 5 / 4 | same |
| alert | 30 | 30 |
| operational_scenario / state_interval / stop_episode | 3 / 323,320 / 18,752 | same |
| activity_interval / production_count | 22,804 / 151,266 | same |
| plant_layout / machine_layout / plant_location | 5 / 100 / 5 | same |

* Snapshot by the SQLite online backup API (consistent), integrity `ok`, 0 foreign-key violations, before transfer and on the VM.
* Transfer: compressed file SHA-256 identical on both ends (`bfd7d3a6…`); decompressed file SHA-256 identical to the snapshot (`b8c9117f…`).
* **All 38 tables content-identical** (per-table SHA-256 row fingerprints, local vs deployed).
* Identities: Düsseldorf, Gütersloh, Bielefeld, Cologne (NRW), Frankfurt (Hesse); Tom Brown … Petra Lange; machine 17 = Machining Centre 3, Gütersloh. No pre-alignment database was deployed.
* The deployed file's hash was still `b8c9117f…` after all remote testing (viewing writes nothing).

## I. Testing

| Test | Where | Result |
|---|---|---|
| Backend unit/integration | laptop | **100 OK** (97 + 2 public-mode guards + 1 HEAD) |
| Backend | VM (Linux, Python 3.12, SQLite 3.45), final release `5633db8` | 100 run: **99 OK, 1 skipped** (needs the pre-alignment DB, deliberately not deployed) |
| Team schema tests | laptop / VM | **90 OK / 90 OK** |
| Browser e2e (local server, temp DB) | laptop | **12 OK** (after the API-base change) |
| Smoke (identities, demo, OEE, 3D layout, assets + MIME types, traversal, no writes) | VM direct; VM via nginx; **public internet** | **27/27** each |
| Real browser, deployed stack | through SSH tunnel; then **public internet** | **5/5** each (42 page loads, demo, WebGL click, simulation) |
| Unauthenticated-access test (while the login was on) | public internet | 10/10 → 401; wrong password 401 |
| Exposure | internet | port 8010 unreachable; `Server` header without version; HTTP → HTTPS |
| Restart / crash | VM | restart OK; `kill -9` → back in ~6 s (NRestarts=1); bounded restarts configured |
| Backup / restore | VM | backup job success; restore drill to a scratch file intact |
| Persistence | VM | DB on `/dev/sda1` (persistent), units enabled at boot |
| VM reboot | — | **not performed** (would interrupt BuddyBikes) |
| Phone | Galaxy S21 FE on Wi-Fi, no adb tunnel | `curl` from the phone → 200 from 135.116.81.235 in 0.18 s; page opened in phone Chrome but not seen (screen locked) |
| Console errors / failed requests | public internet run | 0 / 0 |

## J. Deployment modifications

**Code (local, committed, same on the VM):**
* `UI/frontend/js/api.js`: the API base comes from the page's own path ("" at `/`, `/machinex` under the proxy). All assets and imports were already relative. Needed for the sub-path mount; local behaviour unchanged (12/12 browser tests).
* `UI/backend/app.py`: `do_HEAD` (HEAD answered 501).
* `UI/backend/industrial/operations.py`: with `MACHINEX_PUBLIC=1` only, the three built-in scenarios cannot be deleted and at most 10 extra scenarios can exist. This protects the shared data once the login was removed; unset locally.
* New: `deploy/azure/*` (service, backup timer, nginx snippet and rate limit, password script, DB tool, release script, runbook), `tools/deploy/smoke.py`, `tools/deploy/browser_remote.py`, tests `PublicModeTest`, `test_head_requests_…`.

**VM:** user `machinex`; `/opt/machinex`, `/var/lib/machinex`, `/home/azureuser/machinex-upload`; units `machinex.service`, `machinex-backup.service/.timer`; nginx snippet + include line + rate-limit file + empty `machinex.htpasswd`; `/usr/local/sbin/machinex-passwd`. **No package installed** (everything already present). **No Azure change** (NSG, IP, DNS, size, auto-shutdown untouched). Nothing deleted, apart from my own temporary test copies in `/tmp`. No obsolete MachineX deployment existed.

**Commits:** `afa3ae5`, `653fb99`, `da3f5f0`, `38ad23a`, `35c6a46` (+ this report).

## K. Learning guide (read in this order)

| # | Topic | Files |
|---|---|---|
| 1 | Architecture | `docs/industrial-intelligence/README.md`, this report §F, `deploy/azure/README.md` |
| 2 | Frontend navigation | `UI/frontend/index.html` (page shell, sidebar, import map), `js/main.js` (hash router, context bar, lazy views), `js/context.js`, `js/state.js` |
| 3 | Backend | `UI/backend/app.py` (HTTP server, route table, static files, write guard), `industrial/routes.py` (extension routes), `industrial/common.py` (DB connections, `as_of`, errors) |
| 4 | API communication | `UI/frontend/js/api.js` (`getJSON`/`postJSON`), `docs/industrial-intelligence/api.md` (every route) |
| 5 | Original schema | `MachineX-schema/schema.sql`, `seed.sql`, `docs/schema.md`, `docs/er-diagram.md`; extension: `migrations/004_…`, `005_story_alignment.sql`, `docs/industrial-intelligence/schema-er.md` |
| 6 | SQL queries | `MachineX-schema/queries.sql` (Q1–Q10), `UI/backend/tests/test_devdb.py` (how they are run) |
| 7 | Predictive maintenance | `UI/backend/predictive.py` (Rayan's rule model: 7-day drift, thresholds, tasks), `industrial/risk.py` (window-function drift + heuristic score), `js/tasks.js`, `js/views/map.js` |
| 8 | Lifecycle | `industrial/analytics.py` (lifecycle events), `js/views/lifecycle.js` |
| 9 | Scenario generator | `industrial/generator.py` (mx-opsgen 1.1), `docs/industrial-intelligence/methodology.md` §6 |
| 10 | Machine states | `migrations/004_…` (`machine_state`, `state_interval`, triggers), `js/views/oee.js` (timeline) |
| 11 | OEE | `industrial/oee_math.py` (pure formulas), `industrial/operations.py` (`oee_breakdown`), `tests/test_oee_math.py` |
| 12 | Reliability | `industrial/operations.py` (`api_reliability`), methodology §9 |
| 13 | 3D factory | `js/views/factory3d.js` (three.js scene, raycast picking, colour modes), `industrial/network.py` (`compute_layout`, `api_plant_layout`) |
| 14 | Testing | `UI/backend/tests/*`, `tools/e2e/test_e2e.py`, `tools/deploy/smoke.py`, `tools/deploy/browser_remote.py` |
| 15 | Azure deployment | `deploy/azure/*` and its README |

CSS: `UI/frontend/style.css` (Rayan's base), `app.css` (extension shell, themes). Database file: local `machinex-dev-v5.db`; deployed `/var/lib/machinex/machinex.db`.

## L. Maintenance

* **Open:** the URL in any browser.
* **Start / stop the VM:** Azure Portal → Virtual machines → `n8n-weather-server` → Start / Stop. Stopping takes MachineX **and BuddyBikes** offline; when deallocated, compute is not billed (it is €0 under the student offer today), and the static IP is kept, so the URL is unchanged after a start.
* **Restart MachineX / status / logs:** `sudo systemctl restart machinex`, `systemctl status machinex`, `journalctl -u machinex -f` (after `ssh -i ~/.ssh/azure_n8n_ed25519 azureuser@135.116.81.235`).
* **Restore a backup:** see `deploy/azure/README.md` (stop, `machinex_db.py restore`, start).
* **Update later:** commit locally, then `sh deploy/azure/deploy_release.sh` (backup first, smoke test after; rollback by symlink).
* **Turn a login back on:** uncomment the two `auth_basic` lines in `/etc/nginx/snippets/machinex.conf`, run `sudo machinex-passwd <name>` (you type the password), `sudo nginx -t && sudo systemctl reload nginx`.
* **Costs:** Azure Portal → Education → Overview (credit), or Cost Management → Cost analysis.

## M. Restrictions verification

| Item | Verified |
|---|---|
| Nothing pushed; no pull request | branch has no upstream; no `git push`/`gh` command used |
| `main` unchanged | `c2a94c5` |
| Rayan's implementation | checkout `d3adbe3`, clean; his server on 8000 not touched |
| Reference folder | its 38 top-level files equal `c2a94c5`; it also holds a nested duplicate copy from an earlier extraction (timestamps 19:28/19:30 on 3 Dec, no session command at that time); not written |
| Earlier alternative version | not restored (folder and branch absent) |
| Local project and database | present; local DB hash unchanged `e6b63e08…` |
| Paid resources | none created; no Azure configuration changed |
| Unrelated VM data | nothing deleted; BuddyBikes answered identically before and after |
| Changes documented | this report, the runbook and the commit messages |
