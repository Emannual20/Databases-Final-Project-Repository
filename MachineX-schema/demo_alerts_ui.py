#!/usr/bin/env python3
"""
demo_alerts_ui.py
=================
Self-contained, double-clickable demo & developer reference for all three Person 5 tasks:
  - Task 1 (T-13): Seeded alert rules (`alert_rule` table from `seed.sql`)
  - Task 2 (T-15): Live telemetry alert trigger (`trg_telemetry_check_alert_rules` in `schema.sql`)
  - Task 3 (T-14): Work-order status transition trigger (`trg_work_order_status_transitions` in `schema.sql`)

HOW IT WORKS (AND HOW TO INTEGRATE INTO THE FINAL UI):
1. Runs `ingest.py` to build a clean demo SQLite database (`demo_machinex.db`) with the
   4 default alert rules seeded and both database triggers active.
2. Executes live `INSERT INTO telemetry (...)` statements that breach thresholds—triggering
   automatic `INSERT`s into `alert` without any application-side alert logic.
3. Creates a sample work order from Alert #1 in status `requested` so you can test both
   legal transitions (`requested -> planned -> in_progress <-> waiting_parts -> done -> closed`)
   and illegal transitions (e.g., `requested -> closed`, which SQLite rejects via `RAISE(ABORT)`).
4. Exposes an interactive local web UI and clean JSON API endpoints (`/api/state`,
   `/api/simulate`, `/api/resolve`, `/api/wo_status`, `/api/reset`) that your UI teammate
   can copy directly into the final application.

Run by double-clicking this file, or via terminal:
    python3 demo_alerts_ui.py
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import urllib.parse
import webbrowser

ROOT = Path(__file__).resolve().parent
DEMO_DB = ROOT / "demo_machinex.db"
FIXTURES_CLEAN = ROOT / "tests" / "fixtures" / "clean"
RAW_DATA = ROOT / "data" / "raw"

# ---------------------------------------------------------------------------
# 1. EXACT SQL QUERIES FOR THE FINAL UI (Copy these into queries.sql or backend)
# ---------------------------------------------------------------------------

SQL_GET_ALERT_RULES = """
SELECT
    alert_rule_id,
    rule_code,
    description,
    rule_type,
    metric,
    operator,
    threshold,
    severity,
    is_active
FROM alert_rule
ORDER BY alert_rule_id;
"""

SQL_GET_TRIGGERED_ALERTS = """
SELECT
    a.alert_id,
    a.status,
    a.triggered_ts,
    a.acknowledged_ts,
    a.closed_ts,
    r.severity,
    r.rule_code,
    r.description AS rule_description,
    m.machine_id,
    m.machine_name,
    p.city        AS plant_city,
    r.metric,
    a.observed_value,
    r.operator,
    r.threshold,
    a.message
FROM alert a
JOIN alert_rule r ON r.alert_rule_id = a.alert_rule_id
JOIN machine m    ON m.machine_id    = a.machine_id
JOIN plant p      ON p.plant_id      = m.plant_id
ORDER BY a.alert_id DESC;
"""

SQL_GET_WORK_ORDERS = """
SELECT
    w.work_order_id,
    w.status,
    w.request_source,
    w.alert_id,
    w.title,
    m.machine_id,
    m.machine_name,
    p.city AS plant_city,
    t.full_name AS technician_name,
    w.requested_ts,
    w.planned_ts,
    w.started_ts,
    w.completed_ts,
    w.closed_ts,
    w.technician_note
FROM work_order w
JOIN machine m         ON m.machine_id       = w.machine_id
JOIN plant p           ON p.plant_id         = m.plant_id
LEFT JOIN technician t ON t.technician_id    = w.technician_id
ORDER BY w.work_order_id DESC;
"""

# ---------------------------------------------------------------------------
# 2. DATABASE SETUP & LIVE SIMULATION COMMANDS
# ---------------------------------------------------------------------------

def setup_demo_database() -> list[str]:
    """Builds demo_machinex.db using ingest.py and sets up sample alerts + work order."""
    executed_log = []

    raw_dir = RAW_DATA if (RAW_DATA / "PdM_telemetry.csv").exists() else FIXTURES_CLEAN

    cmd = [
        sys.executable,
        str(ROOT / "ingest.py"),
        "--raw", str(raw_dir),
        "--db", str(DEMO_DB),
        "--no-download",
        "--rebuild",
    ]
    executed_log.append(f"$ {' '.join(Path(c).name if i == 1 else c for i, c in enumerate(cmd))}")
    subprocess.run(cmd, cwd=str(ROOT), check=True)

    conn = sqlite3.connect(DEMO_DB)
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        sample_statements = [
            # 1) Breaches VIB_HIGH_ABS (vibration 75.0 > 55.0) on Machine 17 -> Opens Alert #1
            (
                "INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) "
                "VALUES (17, '2016-01-01 06:00:00', 170.0, 440.0, 100.0, 75.0);"
            ),
            # 2) Second vibration breach on Machine 17 while Alert #1 is still open -> Ignored (no duplicate!)
            (
                "INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) "
                "VALUES (17, '2016-01-01 07:00:00', 170.0, 440.0, 100.0, 82.0);"
            ),
            # 3) Breaches VOLT_HIGH_ABS (volt 231.5 > 220.0) on Machine 17 -> Opens Alert #2
            (
                "INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) "
                "VALUES (17, '2016-01-01 08:00:00', 231.5, 440.0, 100.0, 41.0);"
            ),
            # 4) Create a sample Work Order in 'requested' status linked to Alert #1 (for T-14 demo)
            (
                "INSERT INTO work_order (work_order_id, machine_id, alert_id, request_source, title, requested_ts) "
                "VALUES (1, 17, 1, 'alert', 'Inspect spindle vibration on Machining Centre 1', '2016-01-01 06:15:00');"
            ),
        ]
        for sql in sample_statements:
            conn.execute(sql)
            executed_log.append(f'sqlite3 demo_machinex.db "{sql}"')
        conn.commit()
    finally:
        conn.close()

    return executed_log


def query_all(sql: str, params: tuple = ()) -> list[dict]:
    conn = sqlite3.connect(DEMO_DB)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_current_state(commands: list[str]) -> dict:
    return {
        "rules": query_all(SQL_GET_ALERT_RULES),
        "alerts": query_all(SQL_GET_TRIGGERED_ALERTS),
        "work_orders": query_all(SQL_GET_WORK_ORDERS),
        "commands": commands,
        "sql_rules": SQL_GET_ALERT_RULES,
        "sql_alerts": SQL_GET_TRIGGERED_ALERTS,
        "sql_work_orders": SQL_GET_WORK_ORDERS,
    }


def apply_work_order_transition(wo_id: int, target_status: str) -> tuple[str, str]:
    """Executes an UPDATE on work_order.status so the T-14 trigger validates the transition."""
    if target_status == "planned":
        sql = (
            f"UPDATE work_order SET status = 'planned', technician_id = 2, "
            f"planned_ts = '2016-01-01 07:00:00' WHERE work_order_id = {wo_id};"
        )
    elif target_status == "in_progress":
        sql = (
            f"UPDATE work_order SET status = 'in_progress', technician_id = COALESCE(technician_id, 2), "
            f"started_ts = COALESCE(started_ts, '2016-01-01 08:00:00') WHERE work_order_id = {wo_id};"
        )
    elif target_status == "waiting_parts":
        sql = f"UPDATE work_order SET status = 'waiting_parts' WHERE work_order_id = {wo_id};"
    elif target_status == "done":
        sql = (
            f"UPDATE work_order SET status = 'done', technician_id = COALESCE(technician_id, 2), "
            f"completed_ts = '2016-01-01 11:00:00', "
            f"technician_note = 'Replaced spindle bearing and verified alignment.' "
            f"WHERE work_order_id = {wo_id};"
        )
    elif target_status == "closed":
        sql = (
            f"UPDATE work_order SET status = 'closed', technician_id = COALESCE(technician_id, 2), "
            f"completed_ts = COALESCE(completed_ts, '2016-01-01 11:00:00'), "
            f"technician_note = COALESCE(technician_note, 'Closed after inspection.'), "
            f"closed_ts = '2016-01-01 12:00:00' WHERE work_order_id = {wo_id};"
        )
    elif target_status == "requested":
        sql = f"UPDATE work_order SET status = 'requested' WHERE work_order_id = {wo_id};"
    else:
        raise ValueError(f"Unknown target status: {target_status}")

    conn = sqlite3.connect(DEMO_DB)
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        cur = conn.execute("SELECT status FROM work_order WHERE work_order_id = ?", (wo_id,)).fetchone()
        old_status = cur[0] if cur else "?"
        conn.execute(sql)
        conn.commit()
        return sql, f"ACCEPTED by trigger: {old_status} -> {target_status}"
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        return sql, f"REJECTED by database trigger ({exc})"
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 3. LOCAL DEMO WEB UI + JSON API SERVER
# ---------------------------------------------------------------------------

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>MachineX — T-13, T-14 &amp; T-15 Live Demo</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 24px; }
    .container { max-width: 1220px; margin: 0 auto; }
    h1 { margin: 0 0 6px; font-size: 1.6rem; color: #f8fafc; }
    .subtitle { color: #94a3b8; margin-bottom: 24px; font-size: 0.95rem; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 18px 20px; margin-bottom: 22px; }
    .card h2 { margin: 0 0 8px; font-size: 1.15rem; color: #38bdf8; }
    .card p { margin: 0 0 14px; color: #cbd5e1; font-size: 0.9rem; }
    table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
    th, td { text-align: left; padding: 9px 10px; border-bottom: 1px solid #334155; }
    th { color: #94a3b8; font-weight: 600; background: #0f172a; }
    .badge { padding: 3px 8px; border-radius: 999px; font-size: 0.76rem; font-weight: 600; text-transform: uppercase; }
    .critical { background: #7f1d1d; color: #fecaca; }
    .warning { background: #78350f; color: #fde68a; }
    .open { background: #991b1b; color: #fee2e2; }
    .resolved, .closed, .done { background: #14532d; color: #bbf7d0; }
    .requested { background: #334155; color: #e2e8f0; }
    .planned { background: #1e3a8a; color: #bfdbfe; }
    .in_progress { background: #0369a1; color: #bae6fd; }
    .waiting_parts { background: #78350f; color: #fde68a; }
    .active-1 { background: #065f46; color: #a7f3d0; }
    .actions { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; align-items: center; }
    button { background: #2563eb; color: white; border: none; padding: 7px 13px; border-radius: 6px; cursor: pointer; font-weight: 600; font-size: 0.83rem; }
    button:hover { background: #1d4ed8; }
    button.secondary { background: #475569; }
    button.secondary:hover { background: #334155; }
    button.danger { background: #b91c1c; }
    button.danger:hover { background: #991b1b; }
    button.resolve-btn { background: #059669; padding: 4px 10px; font-size: 0.78rem; }
    .banner { padding: 10px 14px; border-radius: 8px; font-size: 0.88rem; font-weight: 600; margin-top: 8px; display: none; }
    .banner.ok { display: block; background: #064e3b; border: 1px solid #059669; color: #a7f3d0; }
    .banner.err { display: block; background: #7f1d1d; border: 1px solid #ef4444; color: #fecaca; }
    pre { background: #020617; border: 1px solid #334155; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 0.82rem; color: #a5f3fc; white-space: pre-wrap; word-break: break-word; }
    code { color: #fde047; }
    .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
    @media (max-width: 900px) { .grid-2 { grid-template-columns: 1fr; } }
  </style>
</head>
<body>
<div class="container">
  <h1>MachineX — Alert Rules (T-13), Live Triggers (T-15) &amp; Work-Order State Machine (T-14)</h1>
  <div class="subtitle">
    Live output from <code>demo_machinex.db</code> &bull; Inspect <code>demo_alerts_ui.py</code> to see the exact SQL &amp; CLI commands for the final UI.
  </div>

  <!-- TASK 3: T-14 WORK ORDER STATUS TRANSITION TRIGGER -->
  <div class="card">
    <h2>Task 3 (T-14): Work-Order Status Transition Trigger (<code>trg_work_order_status_transitions</code>)</h2>
    <p>
      Allowed path: <code>requested &rarr; planned &rarr; in_progress &rlarr; waiting_parts</code>, <code>in_progress &rarr; done &rarr; closed</code>.
      Any other transition executes <code>RAISE(ABORT, 'illegal status change: &lt;old&gt; -&gt; &lt;new&gt;')</code>.
    </p>
    <div class="actions">
      <strong style="font-size:0.83rem; color:#94a3b8;">Step through legal path:</strong>
      <button onclick="moveWo(1, 'planned')">&rarr; planned</button>
      <button onclick="moveWo(1, 'in_progress')">&rarr; in_progress</button>
      <button onclick="moveWo(1, 'waiting_parts')">&rarr; waiting_parts</button>
      <button onclick="moveWo(1, 'done')">&rarr; done</button>
      <button onclick="moveWo(1, 'closed')">&rarr; closed</button>
      <strong style="font-size:0.83rem; color:#fca5a5; margin-left:8px;">Test illegal jump:</strong>
      <button class="danger" onclick="moveWo(1, 'closed')">Jump directly to closed</button>
      <button class="danger" onclick="moveWo(1, 'requested')">Jump back to requested</button>
    </div>
    <table>
      <thead>
        <tr>
          <th>WO ID</th><th>Current Status</th><th>Source</th><th>Machine</th><th>Plant</th><th>Technician</th><th>Title</th><th>Note</th>
        </tr>
      </thead>
      <tbody id="wo-body"></tbody>
    </table>
    <div id="wo-msg" class="banner"></div>
  </div>

  <!-- TASK 2: T-15 LIVE TELEMETRY TRIGGER -->
  <div class="card">
    <h2>Task 2 (T-15): Triggered Alerts (<code>trg_telemetry_check_alert_rules</code> on <code>telemetry</code>)</h2>
    <p>Click a button to execute a real <code>INSERT INTO telemetry</code> in SQLite and watch the database trigger open or deduplicate alerts automatically:</p>
    <div class="actions">
      <button onclick="simulate('vib_breach')">1. Insert Vibration Breach (79.0 &gt; 55.0)</button>
      <button onclick="simulate('pressure_breach')">2. Insert Low Pressure Breach (52.0 &lt; 65.0)</button>
      <button class="secondary" onclick="simulate('normal')">3. Insert Normal Reading (No Alert)</button>
      <button class="secondary" onclick="resetDemo()">Reset Demo Database</button>
    </div>
    <table>
      <thead>
        <tr>
          <th>ID</th><th>Status</th><th>Severity</th><th>Rule</th><th>Machine</th><th>Plant</th><th>Observed</th><th>Threshold</th><th>Triggered TS</th><th>Action</th>
        </tr>
      </thead>
      <tbody id="alerts-body"></tbody>
    </table>
    <div id="alert-msg" class="banner"></div>
  </div>

  <!-- TASK 1: T-13 SEEDED ALERT RULES -->
  <div class="card">
    <h2>Task 1 (T-13): Seeded Alert Rules (<code>alert_rule</code> table from <code>seed.sql</code>)</h2>
    <p>Loaded automatically when building the schema—stored as data so thresholds can be edited without changing code.</p>
    <table>
      <thead>
        <tr>
          <th>ID</th><th>Rule Code</th><th>Description</th><th>Type</th><th>Metric</th><th>Condition</th><th>Severity</th><th>Active</th>
        </tr>
      </thead>
      <tbody id="rules-body"></tbody>
    </table>
  </div>

  <div class="grid-2">
    <div class="card">
      <h2>Commands Executed Behind the Scenes</h2>
      <pre id="cmd-log"></pre>
    </div>
    <div class="card">
      <h2>SQL Queries for Final UI Integration</h2>
      <pre id="sql-ref"></pre>
    </div>
  </div>
</div>

<script id="initial-state" type="application/json">__INITIAL_STATE_JSON__</script>
<script>
function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function showBanner(elId, text, isError) {
  const el = document.getElementById(elId);
  el.textContent = text;
  el.className = 'banner ' + (isError ? 'err' : 'ok');
}

function renderState(data) {
  document.getElementById('wo-body').innerHTML = (data.work_orders || []).map(w => `
    <tr>
      <td>#${escapeHtml(w.work_order_id)}</td>
      <td><span class="badge ${escapeHtml(w.status)}">${escapeHtml(w.status)}</span></td>
      <td>${escapeHtml(w.request_source)} (Alert #${escapeHtml(w.alert_id)})</td>
      <td>${escapeHtml(w.machine_name)} (ID ${escapeHtml(w.machine_id)})</td>
      <td>${escapeHtml(w.plant_city)}</td>
      <td>${escapeHtml(w.technician_name || 'Unassigned')}</td>
      <td>${escapeHtml(w.title)}</td>
      <td>${escapeHtml(w.technician_note || '—')}</td>
    </tr>
  `).join('');

  document.getElementById('rules-body').innerHTML = (data.rules || []).map(r => `
    <tr>
      <td>${escapeHtml(r.alert_rule_id)}</td>
      <td><code>${escapeHtml(r.rule_code)}</code></td>
      <td>${escapeHtml(r.description)}</td>
      <td>${escapeHtml(r.rule_type)}</td>
      <td>${escapeHtml(r.metric)}</td>
      <td><strong>${escapeHtml(r.operator)} ${escapeHtml(r.threshold)}</strong></td>
      <td><span class="badge ${escapeHtml(r.severity)}">${escapeHtml(r.severity)}</span></td>
      <td><span class="badge active-1">${r.is_active ? 'Yes (1)' : 'No (0)'}</span></td>
    </tr>
  `).join('');

  document.getElementById('alerts-body').innerHTML = (data.alerts && data.alerts.length) ? data.alerts.map(a => `
    <tr>
      <td>#${escapeHtml(a.alert_id)}</td>
      <td><span class="badge ${escapeHtml(a.status)}">${escapeHtml(a.status)}</span></td>
      <td><span class="badge ${escapeHtml(a.severity)}">${escapeHtml(a.severity)}</span></td>
      <td><code>${escapeHtml(a.rule_code)}</code></td>
      <td>${escapeHtml(a.machine_name)} (ID ${escapeHtml(a.machine_id)})</td>
      <td>${escapeHtml(a.plant_city)}</td>
      <td><strong>${Number(a.observed_value).toFixed(1)}</strong> (${escapeHtml(a.metric)})</td>
      <td>${escapeHtml(a.operator)} ${escapeHtml(a.threshold)}</td>
      <td>${escapeHtml(a.triggered_ts)}</td>
      <td>${a.status === 'open' ? `<button class="resolve-btn" onclick="resolveAlert(${Number(a.alert_id)})">Resolve</button>` : '&mdash;'}</td>
    </tr>
  `).join('') : '<tr><td colspan="10">No alerts yet.</td></tr>';

  document.getElementById('cmd-log').textContent = (data.commands || []).join('\n');
  document.getElementById('sql-ref').textContent =
    '-- Task 1 (alert_rule):\n' + String(data.sql_rules || '').trim() +
    '\n\n-- Task 2 (alert feed):\n' + String(data.sql_alerts || '').trim() +
    '\n\n-- Task 3 (work_order list):\n' + String(data.sql_work_orders || '').trim();
}

async function refresh() {
  const res = await fetch('/api/state');
  const data = await res.json();
  renderState(data);
}

async function moveWo(id, status) {
  const res = await fetch('/api/wo_status?id=' + id + '&status=' + encodeURIComponent(status));
  const out = await res.json();
  showBanner('wo-msg', out.note, out.rejected);
  await refresh();
}

async function simulate(kind) {
  const res = await fetch('/api/simulate?kind=' + encodeURIComponent(kind));
  const out = await res.json();
  showBanner('alert-msg', out.note, false);
  await refresh();
}

async function resolveAlert(id) {
  const res = await fetch('/api/resolve?id=' + id);
  const out = await res.json();
  showBanner('alert-msg', out.note, false);
  await refresh();
}

async function resetDemo() {
  const res = await fetch('/api/reset');
  const out = await res.json();
  showBanner('alert-msg', out.note, false);
  document.getElementById('wo-msg').className = 'banner';
  await refresh();
}

try {
  const initialData = JSON.parse(document.getElementById('initial-state').textContent);
  renderState(initialData);
} catch (err) {
  refresh();
}
</script>
</body>
</html>
"""


class DemoHandler(BaseHTTPRequestHandler):
    executed_commands: list[str] = []
    step_counter: int = 10

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if parsed.path == "/":
                state_json = json.dumps(get_current_state(self.executed_commands)).replace("</", "<\\/")
                html = HTML_TEMPLATE.replace("__INITIAL_STATE_JSON__", state_json)
                body = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path == "/api/state":
                self._send_json(get_current_state(self.executed_commands))
                return

            if parsed.path == "/api/wo_status":
                wo_id = int(qs.get("id", ["1"])[0])
                target = qs.get("status", ["planned"])[0]
                sql, note = apply_work_order_transition(wo_id, target)
                self.executed_commands.append(f'sqlite3 demo_machinex.db "{sql}"  # -> {note}')
                self._send_json({
                    "ok": True,
                    "rejected": note.startswith("REJECTED"),
                    "note": note,
                })
                return

            if parsed.path == "/api/simulate":
                kind = qs.get("kind", ["vib_breach"])[0]
                DemoHandler.step_counter += 1
                ts = f"2016-01-01 {DemoHandler.step_counter:02d}:00:00"
                if kind == "vib_breach":
                    sql = (
                        f"INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) "
                        f"VALUES (17, '{ts}', 170.0, 440.0, 100.0, 79.0);"
                    )
                    note = f"Inserted vibration=79.0 at {ts}. Trigger fires if no open VIB_HIGH_ABS alert exists!"
                elif kind == "pressure_breach":
                    sql = (
                        f"INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) "
                        f"VALUES (17, '{ts}', 170.0, 440.0, 52.0, 40.0);"
                    )
                    note = f"Inserted pressure=52.0 (< 65.0) at {ts}. Trigger fires if no open PRESSURE_LOW_ABS alert exists!"
                else:
                    sql = (
                        f"INSERT INTO telemetry (machine_id, ts, volt, rotate, pressure, vibration) "
                        f"VALUES (17, '{ts}', 170.0, 440.0, 100.0, 42.0);"
                    )
                    note = f"Inserted normal reading (vibration=42.0) at {ts}. No rule breached -> 0 alerts created."

                conn = sqlite3.connect(DEMO_DB)
                conn.execute("PRAGMA foreign_keys = ON;")
                conn.execute(sql)
                conn.commit()
                conn.close()
                self.executed_commands.append(f'sqlite3 demo_machinex.db "{sql}"')
                self._send_json({"ok": True, "note": note})
                return

            if parsed.path == "/api/resolve":
                alert_id = int(qs.get("id", ["0"])[0])
                sql = (
                    f"UPDATE alert SET status = 'resolved', closed_ts = '2016-01-01 23:30:00' "
                    f"WHERE alert_id = {alert_id};"
                )
                conn = sqlite3.connect(DEMO_DB)
                conn.execute("PRAGMA foreign_keys = ON;")
                conn.execute(sql)
                conn.commit()
                conn.close()
                self.executed_commands.append(f'sqlite3 demo_machinex.db "{sql}"')
                self._send_json({
                    "ok": True,
                    "note": f"Resolved Alert #{alert_id}. Now a new breach for that rule will open a fresh alert!"
                })
                return

            if parsed.path == "/api/reset":
                DemoHandler.step_counter = 10
                DemoHandler.executed_commands = setup_demo_database()
                self._send_json({"ok": True, "note": "Rebuilt demo_machinex.db from scratch!"})
                return

            self.send_error(404)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=500)

    def log_message(self, format: str, *args) -> None:
        pass


def main() -> int:
    print("Building MachineX demo database and running sample triggers (T-13, T-14, T-15)...")
    DemoHandler.executed_commands = setup_demo_database()

    server = ThreadingHTTPServer(("127.0.0.1", 0), DemoHandler)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    print(f"Demo UI running at {url}  (Press Ctrl+C to stop)")

    threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping demo server.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
