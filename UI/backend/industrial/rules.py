"""
The extension's alert rules in a database that may also hold Person 5's
T-13 seed rules (branch P5-Integrity-and-Automation).

The extended application decides inspections and maintenance from the
rule_type = 'baseline_deviation' rows of alert_rule (thresholds.py and
Rayan's predictive.py both read every ACTIVE row). Its verified rules are
predictive.DEFAULT_RULES: volt >= +8 %, rotate <= -10 %, pressure >= +15 %,
vibration >= +15 % against the machine's 7-day baseline.

Person 5's seeds add VIB_BASELINE_30 (vibration > +30 %, also
baseline_deviation) and three absolute rules. Team decision (T-13, 6 Dec):
one baseline rule per sensor, and the team's rule wins. So:

  * an extension rule is added (by rule_code) only for a metric that no
    active team baseline rule covers yet: volt, rotate and pressure get the
    extension's rules, vibration keeps VIB_BASELINE_30;
  * an extension rule that overlaps an active team baseline rule (for
    example VIBRATION_DRIFT left over from an older run) is switched off
    (is_active = 0), never deleted;
  * the team's rules, including absolute_threshold rules, are never changed.

Undo with UPDATE alert_rule SET is_active = 1 WHERE rule_code = '<code>'.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import predictive  # noqa: E402  (Rayan's module: only its DEFAULT_RULES list is read)

EXTENSION_CODES = tuple(r[0] for r in predictive.DEFAULT_RULES)


def team_baseline_metrics(conn) -> set:
    """Metrics already covered by an active baseline_deviation rule that is not the extension's."""
    return {r[1] for r in conn.execute(
        "SELECT rule_code, metric FROM alert_rule WHERE rule_type = 'baseline_deviation' AND is_active = 1")
        if r[0] not in EXTENSION_CODES}


def ensure_extension_rules(conn) -> int:
    """Add the extension rules that are missing and whose metric no team rule covers; return rows added."""
    have = {r[0] for r in conn.execute("SELECT rule_code FROM alert_rule")}
    covered = team_baseline_metrics(conn)
    missing = [r for r in predictive.DEFAULT_RULES if r[0] not in have and r[2] not in covered]
    if missing:
        with conn:
            conn.executemany("""
                INSERT INTO alert_rule (rule_code, description, rule_type, metric, operator, threshold, severity)
                VALUES (?, ?, 'baseline_deviation', ?, ?, ?, 'warning')""", missing)
    return len(missing)


def overlapping_baseline_rules(conn) -> list:
    """Active extension rules for a metric that an active team baseline rule already covers."""
    covered = team_baseline_metrics(conn)
    return [r[0] for r in conn.execute(
        "SELECT rule_code, metric FROM alert_rule WHERE rule_type = 'baseline_deviation' AND is_active = 1 "
        "ORDER BY alert_rule_id") if r[0] in EXTENSION_CODES and r[1] in covered]


def align_extension_rules(conn) -> dict:
    """ensure_extension_rules + switch off the extension's own overlapping rules. Returns what changed."""
    added = ensure_extension_rules(conn)
    off = overlapping_baseline_rules(conn)
    if off:
        with conn:
            conn.executemany("UPDATE alert_rule SET is_active = 0 WHERE rule_code = ?", [(c,) for c in off])
    return {"added": added, "deactivated": off}
