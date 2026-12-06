"""
The extension's alert rules in a database that may also hold Person 5's
T-13 seed rules (branch P5-Integrity-and-Automation).

The extended application decides inspections and maintenance from the
rule_type = 'baseline_deviation' rows of alert_rule (thresholds.py and
Rayan's predictive.py both read every ACTIVE row). Its verified rules are
predictive.DEFAULT_RULES: volt >= +8 %, rotate <= -10 %, pressure >= +15 %,
vibration >= +15 % against the machine's 7-day baseline.

Person 5's seeds add VIB_BASELINE_30 (vibration > +30 %, also
baseline_deviation) and three absolute rules. Two active baseline rules for
one metric would silently change the extension's vibration boundary, so in
the EXTENSION's database copy only:

  * missing extension rules are added (by rule_code);
  * another active baseline_deviation rule for a metric the extension
    already covers is switched off (is_active = 0), never deleted;
  * absolute_threshold rules are left exactly as they are.

The team's machinex.db (Datasette, serve.py) is never touched. Undo with
UPDATE alert_rule SET is_active = 1 WHERE rule_code = '<code>'.
Which rule set is official is a pending group decision (backlog T-13).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import predictive  # noqa: E402  (Rayan's module: only its DEFAULT_RULES list is read)

EXTENSION_CODES = tuple(r[0] for r in predictive.DEFAULT_RULES)


def ensure_extension_rules(conn) -> int:
    """Add those of predictive.DEFAULT_RULES whose rule_code is missing; return rows added."""
    have = {r[0] for r in conn.execute("SELECT rule_code FROM alert_rule")}
    missing = [r for r in predictive.DEFAULT_RULES if r[0] not in have]
    if missing:
        with conn:
            conn.executemany("""
                INSERT INTO alert_rule (rule_code, description, rule_type, metric, operator, threshold, severity)
                VALUES (?, ?, 'baseline_deviation', ?, ?, ?, 'warning')""", missing)
    return len(missing)


def overlapping_baseline_rules(conn) -> list:
    """Active baseline_deviation rules that are not the extension's but cover one of its metrics."""
    metrics = {r[2] for r in predictive.DEFAULT_RULES}
    return [r[0] for r in conn.execute(
        "SELECT rule_code, metric FROM alert_rule WHERE rule_type = 'baseline_deviation' AND is_active = 1 "
        "ORDER BY alert_rule_id") if r[0] not in EXTENSION_CODES and r[1] in metrics]


def align_extension_rules(conn) -> dict:
    """ensure_extension_rules + switch off overlapping baseline rules. Returns what changed."""
    added = ensure_extension_rules(conn)
    off = overlapping_baseline_rules(conn)
    if off:
        with conn:
            conn.executemany("UPDATE alert_rule SET is_active = 0 WHERE rule_code = ?", [(c,) for c in off])
    return {"added": added, "deactivated": off}
