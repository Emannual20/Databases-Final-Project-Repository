# MachineX on the Azure VM: runbook

MachineX runs on the existing VM `n8n-weather-server` (resource group `n8n-weather-rg`, Sweden Central, Ubuntu 24.04, Standard_B2ats_v2), next to BuddyBikes, behind the same nginx and TLS certificate.

**URL:** https://buddybikes-hsbi.swedencentral.cloudapp.azure.com/machinex/  (public read-only demo: anyone with the link, no account; changing shared records needs an administrator)

Access model (security update of 4 Dec 2026, see `docs/industrial-intelligence/SECURITY-REPORT.md`):
* **Public demo (default):** every page, chart, 3D view, simulation playback and analysis. The six write operations (record tasks, tick/untick an inspection, create/edit a maintenance plan, generate/delete a scenario) are disabled in the page and refused by the backend (401).
* **Administrator mode:** "Admin Login" in the header. The session is an HttpOnly, Secure, SameSite=Strict cookie `machinex_session` scoped to `/machinex/` (60 min idle, 8 h maximum); every write also needs the session's CSRF token. Sign-in failures are throttled (5 per address / 20 per user in 15 min, plus nginx 10/min). Passwords are stored only as scrypt hashes in `/var/lib/machinex/machinex-auth.db`, separate from the MachineX database. There is no registration page and no default account.
* Also: HTTPS only; backend reachable only through nginx; rate limits; CSP; `MACHINEX_PUBLIC=1` keeps the three built-in scenarios undeletable (also for administrators) and caps extra scenarios at 10; `noindex`; daily backups.

```
Browser ──HTTPS 443──▶ nginx (TLS, Let's Encrypt; rate limits; security headers; /machinex/ only)
                         └──HTTP 127.0.0.1:8010──▶ machinex.service (python3 UI/backend/app.py, user machinex)
                                                     └──▶ /var/lib/machinex/machinex.db (SQLite, persistent OS disk)
```

| What | Where |
|---|---|
| Code (read-only, per release) | `/opt/machinex/releases/<commit>`, active: `/opt/machinex/current` (symlink) |
| Database | `/var/lib/machinex/machinex.db` (owner `machinex`, mode 640) |
| Backups | `/var/lib/machinex/backups/machinex-<UTC>.db.gz` (+ `.json` with checks); daily 03:30 UTC, keeps 7 |
| Service | `/etc/systemd/system/machinex.service` (source: `deploy/azure/machinex.service`) |
| Backup timer | `/etc/systemd/system/machinex-backup.{service,timer}` |
| nginx | `/etc/nginx/snippets/machinex.conf` (included in `/etc/nginx/sites-available/buddybikes`, HTTPS server block), `/etc/nginx/snippets/machinex-proxy.conf`, `/etc/nginx/conf.d/machinex-ratelimit.conf` |
| Administrator accounts, sessions, audit log | `/var/lib/machinex/machinex-auth.db` (owner `machinex`, mode 640; scrypt hashes only; never served) |
| Account tool | `/usr/local/sbin/machinex-admin` (source: `deploy/azure/machinex-admin`) |
| Old Basic-auth file (unused) | `/etc/nginx/machinex.htpasswd` (empty; not referenced by nginx) |
| Logs | `journalctl -u machinex` (application), `/var/log/nginx/access.log`, `error.log` |

## Everyday commands (on the VM: `ssh -i ~/.ssh/azure_n8n_ed25519 azureuser@135.116.81.235`)

| Task | Command |
|---|---|
| Status | `systemctl status machinex` |
| Start / stop / restart | `sudo systemctl start machinex` / `stop` / `restart` |
| Logs (live) | `journalctl -u machinex -f` |
| Health | `curl -s https://buddybikes-hsbi.swedencentral.cloudapp.azure.com/machinex/api/health` (or on the VM `curl -s http://127.0.0.1:8010/api/health`) |
| Full smoke test | `python3 /opt/machinex/current/tools/deploy/smoke.py app http://127.0.0.1:8010/` |
| Database check | `sudo -u machinex python3 /opt/machinex/current/deploy/azure/machinex_db.py check /var/lib/machinex/machinex.db` |
| Backup now | `sudo systemctl start machinex-backup` |
| Create the administrator / reset its password (hidden prompt, from the laptop) | `ssh -t -i ~/.ssh/azure_n8n_ed25519 azureuser@135.116.81.235 sudo machinex-admin set-password <username>` |
| List administrators (no hashes) | `sudo machinex-admin list` |
| Sign everybody out | `sudo machinex-admin revoke-sessions` |
| Remove an administrator | `sudo machinex-admin delete <username>` |
| Audit trail (logins, failed logins, every write) | `sudo machinex-admin audit --limit 50` |

## Restore a backup

```sh
sudo systemctl stop machinex
sudo -u machinex python3 /opt/machinex/current/deploy/azure/machinex_db.py restore /var/lib/machinex/backups/<file>.db.gz /var/lib/machinex/machinex.db
sudo systemctl start machinex
```
`restore` refuses a damaged backup and keeps the replaced file as `machinex.db.before-restore-<UTC>`.

## Update the deployment later

Commit locally, then from the project root (Git Bash): `sh deploy/azure/deploy_release.sh`. It deploys `HEAD` only (refuses uncommitted changes), takes a database backup first, never replaces the database, and ends with the smoke test. Rollback: `sudo ln -sfn /opt/machinex/releases/<older> /opt/machinex/current && sudo systemctl restart machinex`.

## If something changes

* **Application crashed:** systemd restarts it after 5 s (at most 5 times in 5 min, then it stays failed: read `journalctl -u machinex -n 100`, fix, `sudo systemctl reset-failed machinex && sudo systemctl start machinex`).
* **VM restarted:** `machinex`, `nginx` and the backup timer are enabled and start automatically.
* **VM stopped (deallocated):** MachineX is unavailable until the VM is started again (Azure Portal → Virtual machines → n8n-weather-server → Start). The public IP is *static*, so the URL stays the same.
* **Public IP or DNS name changed:** the URL follows the DNS name `buddybikes-hsbi.swedencentral.cloudapp.azure.com`; if that label is changed, update `server_name` and the certificate (`sudo certbot --nginx -d <new name>`), shared with BuddyBikes.
* **Certificate:** renewed automatically by certbot (shared with BuddyBikes).
