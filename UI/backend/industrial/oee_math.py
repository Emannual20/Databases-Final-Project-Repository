"""
Pure mathematics for machine-state intervals, OEE and reliability.
No database, no I/O: every function takes numbers and returns numbers, so
the formulas can be verified exactly by unit tests.

Units: all durations are SECONDS. Ideal cycle times are seconds per part.

OEE (one non-overlapping primary state at a time):
    Planned Production Time = Scheduled Time - Excluded Scheduled Time
    Availability = Run Time / Planned Production Time
    Performance  = sum(Ideal Cycle_i x Total Count_i) / Run Time
    Quality      = Good Count / Total Count,  Good = Total - Reject
    OEE          = Availability x Performance x Quality

Nothing is silently capped at 100 %. A value outside [0, 1] is returned as
computed and flagged in `issues`, so a bad counter or a wrong ideal cycle
time is visible instead of hidden.

Pooled (factory / network) OEE sums the underlying times and counts first
and computes the ratios once. It never averages machine percentages.
"""
from dataclasses import dataclass, field


# ---------------------------------------------------------------------
# Intervals
# ---------------------------------------------------------------------

def clip(start: float, end: float, lo: float, hi: float) -> float:
    """Length of [start, end) inside [lo, hi). 0 when they do not meet."""
    return max(0.0, min(end, hi) - max(start, lo))


def union_length(windows) -> float:
    """Total length covered by possibly overlapping (start, end) windows."""
    total, cur_s, cur_e = 0.0, None, None
    for s, e in sorted(w for w in windows if w[1] > w[0]):
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += cur_e - cur_s
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += cur_e - cur_s
    return total


def find_overlaps(intervals):
    """Pairs (i, j) of overlapping (start, end, ...) intervals, by index after sorting.
    Used to validate a primary-state timeline, which must have none."""
    order = sorted(range(len(intervals)), key=lambda k: (intervals[k][0], intervals[k][1]))
    bad, last_end, last_k = [], None, None
    for k in order:
        s, e = intervals[k][0], intervals[k][1]
        if last_end is not None and s < last_end:
            bad.append((last_k, k))
        if last_end is None or e > last_end:
            last_end, last_k = e, k
    return bad


def durations_by_state(intervals, lo: float, hi: float, in_window=None) -> dict:
    """Sum clipped durations per state.
    intervals: iterable of (start, end, state[, scheduled_flag]).
    in_window: optional predicate on the interval tuple (e.g. 'inside a shift')."""
    out = {}
    for iv in intervals:
        if in_window is not None and not in_window(iv):
            continue
        d = clip(iv[0], iv[1], lo, hi)
        if d > 0:
            out[iv[2]] = out.get(iv[2], 0.0) + d
    return out


def count_restarts(states_in_order, stop_states=("FAULT", "MAINTENANCE", "INSPECTION", "SETUP", "OFFLINE", "IDLE", "CHANGEOVER")) -> int:
    """Number of transitions from a stop state into RUN."""
    n, prev = 0, None
    for s in states_in_order:
        if s == "RUN" and prev in stop_states:
            n += 1
        prev = s
    return n


# ---------------------------------------------------------------------
# OEE
# ---------------------------------------------------------------------

@dataclass
class ProductionLine:
    """Parts of one product: ideal cycle seconds, total and rejected count.
    reject may be None (not recorded); ideal_cycle_s may be None (no standard)."""
    ideal_cycle_s: float
    total: float
    reject: float = 0


@dataclass
class OEEResult:
    scheduled_s: float
    excluded_s: float
    planned_s: float
    run_s: float
    ideal_output_s: float
    total: float
    good: float
    reject: float
    availability: float = None
    performance: float = None
    quality: float = None
    oee: float = None
    status: str = "ok"
    issues: list = field(default_factory=list)

    def as_dict(self) -> dict:
        def r(x):
            return None if x is None else round(x, 6)
        return {
            "scheduled_s": round(self.scheduled_s, 3), "excluded_s": round(self.excluded_s, 3),
            "planned_s": round(self.planned_s, 3), "run_s": round(self.run_s, 3),
            "ideal_output_s": round(self.ideal_output_s, 3),
            "total_count": self.total, "good_count": self.good, "reject_count": self.reject,
            "availability": r(self.availability), "performance": r(self.performance),
            "quality": r(self.quality), "oee": r(self.oee),
            "status": self.status, "issues": self.issues,
        }


def _issue(result, code, message, severity="warning"):
    result.issues.append({"code": code, "severity": severity, "message": message})


def compute_oee(scheduled_s: float, excluded_s: float, run_s: float, lines) -> OEEResult:
    """OEE from times (seconds) and production lines. See module docstring."""
    lines = list(lines)
    planned = scheduled_s - excluded_s
    total = sum(l.total for l in lines)
    rejects_known = all(l.reject is not None for l in lines)
    reject = sum(l.reject for l in lines) if rejects_known else None
    ideal_known = all(l.ideal_cycle_s is not None and l.ideal_cycle_s > 0 for l in lines if l.total)
    ideal_output = sum(l.ideal_cycle_s * l.total for l in lines if l.total and l.ideal_cycle_s) if ideal_known else 0.0
    res = OEEResult(scheduled_s, excluded_s, planned, run_s, ideal_output, total,
                    (total - reject) if reject is not None else None, reject)

    # --- input validation -------------------------------------------
    if min(scheduled_s, excluded_s, run_s) < 0 or any(l.total < 0 or (l.reject or 0) < 0 for l in lines):
        _issue(res, "negative_value", "A time or count is negative; the inputs are invalid.", "error")
        res.status = "invalid"
        return res
    if excluded_s > scheduled_s:
        _issue(res, "excluded_exceeds_scheduled",
               "Excluded time is longer than scheduled time.", "error")
    if run_s > planned + 1e-6:
        _issue(res, "run_exceeds_planned",
               "Run time exceeds planned production time: overlapping or mis-classified intervals.", "error")

    # --- availability ------------------------------------------------
    if planned <= 0:
        _issue(res, "zero_planned_time",
               "No planned production time in this selection: availability is undefined.", "info")
    else:
        res.availability = run_s / planned

    # --- performance -------------------------------------------------
    if run_s <= 0:
        if planned > 0:
            _issue(res, "zero_run_time", "The machine never ran: performance is undefined.", "info")
    elif not ideal_known:
        _issue(res, "missing_ideal_cycle",
               "An ideal cycle time is missing for a produced product: performance cannot be calculated.", "error")
    else:
        res.performance = ideal_output / run_s
        if res.performance > 1 + 1e-9:
            _issue(res, "performance_above_100",
                   f"Performance is {res.performance:.1%}: the counts imply cycles faster than the ideal "
                   "cycle time. Check the ideal cycle time or the part counter. Not capped.", "error")

    # --- quality -----------------------------------------------------
    if total <= 0:
        if run_s > 0:
            _issue(res, "zero_production", "Run time without counted parts: quality is undefined.", "warning")
    elif reject is None:
        _issue(res, "missing_reject_count", "Reject count not recorded: quality cannot be calculated.", "error")
    elif reject > total:
        _issue(res, "reject_exceeds_total", "More rejects than parts produced: counts are invalid.", "error")
    else:
        res.quality = (total - reject) / total

    if None not in (res.availability, res.performance, res.quality):
        res.oee = res.availability * res.performance * res.quality
    errors = [i for i in res.issues if i["severity"] == "error"]
    if errors:
        res.status = "invalid" if res.oee is None else "suspect"
    elif res.oee is None:
        res.status = "unavailable"
    return res


def pooled_oee(parts) -> OEEResult:
    """Pool several (scheduled_s, excluded_s, run_s, lines) tuples: sum, then divide."""
    sched = excl = run = 0.0
    lines = []
    for s, e, r, ls in parts:
        sched, excl, run = sched + s, excl + e, run + r
        lines.extend(ls)
    return compute_oee(sched, excl, run, lines)


def oee_from_minutes(shift_min, excluded_min, run_min, total, reject, ideal_cycle_s) -> OEEResult:
    """Convenience for a single shift given in minutes (used by the reference fixture)."""
    return compute_oee(shift_min * 60.0, excluded_min * 60.0, run_min * 60.0,
                       [ProductionLine(ideal_cycle_s, total, reject)])


# ---------------------------------------------------------------------
# Reliability
# ---------------------------------------------------------------------

def mtbf(operating_s: float, failures: int):
    """Mean Time Between Failures = operating (run) exposure / number of failures.
    None when there is no failure in the window (not estimable, not infinite)."""
    if failures <= 0 or operating_s <= 0:
        return None
    return operating_s / failures


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def mttr(repair_durations_s):
    """Mean Time To Repair = mean ACTIVE repair duration per repaired failure."""
    return mean(repair_durations_s)


def failure_rate_per_1000h(failures: int, operating_s: float):
    if operating_s <= 0:
        return None
    return failures / (operating_s / 3600.0) * 1000.0


def mean_elapsed_between(timestamps_s):
    """Average calendar interval between consecutive events (seconds).
    This is NOT MTBF: it ignores whether the machine was operating."""
    t = sorted(timestamps_s)
    if len(t) < 2:
        return None
    return (t[-1] - t[0]) / (len(t) - 1)


def operational_availability(run_s: float, downtime_s: float):
    """Ao = uptime / (uptime + downtime) over planned production time."""
    denom = run_s + downtime_s
    return None if denom <= 0 else run_s / denom
