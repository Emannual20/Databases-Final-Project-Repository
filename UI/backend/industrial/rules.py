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

Coexistence with the T-15 trigger (migration 007, local proposal for group
review): the trigger checks every active rule against each inserted reading,
so the extension's 24-hour-average rules were applied to single readings too.
Where alert_rule.evaluation_mode exists, the extension's rules are marked
'daily_average' (the check-in only), absolute rules 'reading' (the trigger
only) and VIB_BASELINE_30 stays 'both'. classify_rules() repairs rows that
were inserted without a mode (for example by predictive.ensure_rules on an
empty table, which gets the column default 'both').
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import predictive  # noqa: E402  (Rayan's module: only its DEFAULT_RULES list is read)

EXTENSION_CODES = tuple(r[0] for r in predictive.DEFAULT_RULES)


def has_evaluation_mode(conn) -> bool:
    """True once migration 007 has added alert_rule.evaluation_mode."""
    return any(r[1] == "evaluation_mode" for r in conn.execute("PRAGMA table_info(alert_rule)"))


def team_baseline_metrics(conn) -> set:
    """Metrics already covered by an active baseline_deviation rule that is not the extension's
    (and, after 007, that the daily check-in evaluates)."""
    mode = " AND evaluation_mode IN ('daily_average', 'both')" if has_evaluation_mode(conn) else ""
    return {r[1] for r in conn.execute(
        "SELECT rule_code, metric FROM alert_rule WHERE rule_type = 'baseline_deviation' AND is_active = 1" + mode)
        if r[0] not in EXTENSION_CODES}


def classify_rules(conn) -> list:
    """After 007: extension rules -> 'daily_average', absolute rules -> 'reading', where a row still has the
    default 'both'. Team baseline rules (VIB_BASELINE_30) are left as they are. Returns the codes changed."""
    if not has_evaluation_mode(conn):
        return []
    codes = [r[0] for r in conn.execute(
        f"""SELECT rule_code FROM alert_rule WHERE evaluation_mode = 'both' AND
            (rule_code IN ({','.join('?' * len(EXTENSION_CODES))}) OR rule_type = 'absolute_threshold')""",
        EXTENSION_CODES)]
    if codes:
        with conn:
            conn.execute(f"""UPDATE alert_rule SET evaluation_mode = 'daily_average'
                             WHERE evaluation_mode = 'both' AND rule_code IN ({','.join('?' * len(EXTENSION_CODES))})""",
                         EXTENSION_CODES)
            conn.execute("""UPDATE alert_rule SET evaluation_mode = 'reading'
                            WHERE evaluation_mode = 'both' AND rule_type = 'absolute_threshold'""")
    return codes


def ensure_extension_rules(conn) -> int:
    """Add the extension rules that are missing and whose metric no team rule covers; return rows added."""
    have = {r[0] for r in conn.execute("SELECT rule_code FROM alert_rule")}
    covered = team_baseline_metrics(conn)
    missing = [r for r in predictive.DEFAULT_RULES if r[0] not in have and r[2] not in covered]
    if missing:
        with conn:
            if has_evaluation_mode(conn):        # 007: the check-in's rules, never the trigger's
                conn.executemany("""
                    INSERT INTO alert_rule (rule_code, description, rule_type, metric, operator, threshold, severity,
                                            evaluation_mode)
                    VALUES (?, ?, 'baseline_deviation', ?, ?, ?, 'warning', 'daily_average')""", missing)
            else:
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
