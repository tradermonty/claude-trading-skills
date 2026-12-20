"""Daily series validation, calendar handling, alignment and metric formulas.

Derived from skills/trading-strategy-auditor/scripts/auditor_series.py at commit 10f69461.
test_auditor_parity.py checks shared behavior. The analyzer guards date arithmetic at the
calendar bounds and adds Calendar.next_session_after for the rebalance schedule.

Float rule: never use builtin ``sum`` on floats; use ``math.fsum`` or index-order loops.
"""

from __future__ import annotations

import bisect
import math
from datetime import date, timedelta

from spa_io import DATE_RE, CsvError, parse_number, read_csv_rows

SERIES_PROBES = (
    "columns",
    "date_format",
    "order",
    "duplicates",
    "finite",
    "gaps",
    "off_calendar",
    "coverage",
    "initial_capital",
    "flows",
    "basis",
)
MAX_LISTED = 20
MAX_CALENDAR_SPAN_DAYS = 366 * 80
CALENDAR_END_SLACK_DAYS = 7


def parse_date(text):
    if not isinstance(text, str) or not DATE_RE.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def fmt(x, digits=6):
    """Short stable number formatting for messages (never long digit runs)."""
    if x is None:
        return "n/a"
    return f"{x:.{digits}g}"


# ---------------------------------------------------------------------------
# Calendar
# ---------------------------------------------------------------------------


class Calendar:
    """Trading calendar: weekdays (minus holidays), all days, or an explicit list."""

    def __init__(self, kind, holidays=(), sessions=()):
        self.kind = kind
        self.holidays = set(holidays)
        self.sessions = sorted(set(sessions))
        self._session_set = set(self.sessions)
        self.scope_end = None  # end of the calendar artifact's declared scope.period

    @property
    def periods_per_year(self):
        return 365 if self.kind == "all_days" else 252

    def is_session(self, d):
        if self.kind == "all_days":
            return True
        if self.kind == "weekdays":
            return d.weekday() < 5 and d not in self.holidays
        return d in self._session_set

    def sessions_between(self, start, end):
        """Sessions s with start <= s <= end, ascending; None if the span is unsupported."""
        if self.kind == "sessions_artifact":
            lo = bisect.bisect_left(self.sessions, start)
            hi = bisect.bisect_right(self.sessions, end)
            return self.sessions[lo:hi]
        if (end - start).days > MAX_CALENDAR_SPAN_DAYS:
            return None
        out = []
        cur = start
        while cur <= end:
            if self.is_session(cur):
                out.append(cur)
            if cur == end:
                break
            cur += timedelta(days=1)
        return out

    def covers(self, start, end):
        """True when the calendar reaches both ends of the claim period."""
        return self.cover_problem(start, end) is None

    def cover_problem(self, start, end):
        """None when a sessions calendar covers the claim, else the reason it does not.

        The last session must fall within CALENDAR_END_SLACK_DAYS of the claim end (a claim
        may end on a weekend), and a declared scope period must reach the claim end.
        """
        if self.kind != "sessions_artifact":
            return None
        if not self.sessions or self.sessions[0] > start:
            return "the sessions calendar starts after the claim period start"
        if self.scope_end is not None and self.scope_end < end:
            return "the calendar artifact scope period ends before the claim period end"
        if (end - self.sessions[-1]).days > CALENDAR_END_SLACK_DAYS:
            return (
                "the last calendar session is more than "
                f"{CALENDAR_END_SLACK_DAYS} days before the claim period end"
            )
        return None

    def next_session_after(self, d, skip=frozenset()):
        """First session strictly after d that is not in ``skip``; None when unknown."""
        if self.kind == "sessions_artifact":
            idx = bisect.bisect_right(self.sessions, d)
            while idx < len(self.sessions) and self.sessions[idx] in skip:
                idx += 1
            return self.sessions[idx] if idx < len(self.sessions) else None
        # Even a long run of holidays or explained gaps can cross a rebalance boundary.
        cur = d
        while cur < date.max:
            cur += timedelta(days=1)
            if self.is_session(cur) and cur not in skip:
                return cur
        return None

    def last_session_on_or_before(self, d):
        """Most recent session through d, including across long holiday closures."""
        if self.kind == "sessions_artifact":
            idx = bisect.bisect_right(self.sessions, d)
            return self.sessions[idx - 1] if idx else None
        cur = d
        while not self.is_session(cur):
            if cur == date.min:
                return None
            cur -= timedelta(days=1)
        return cur


def parse_calendar_csv(raw):
    """Parse a sessions CSV with header ``date``. Returns (dates, error_detail)."""
    try:
        header, rows = read_csv_rows(raw)
    except CsvError as exc:
        return None, exc.detail or exc.reason
    if "date" not in header:
        return None, "missing date column"
    idx = header.index("date")
    out = []
    for row in rows:
        d = parse_date(row[idx].strip()) if idx < len(row) else None
        if d is None:
            return None, "invalid date value"
        out.append(d)
    if not out:
        return None, "no sessions"
    return out, None


# ---------------------------------------------------------------------------
# Series parsing
# ---------------------------------------------------------------------------


class SeriesData:
    """Parsed daily CSV. ``rows`` holds (date, value, turnover) in file order."""

    def __init__(self):
        self.value_column = None
        self.rows = []
        self.extra_columns = []
        self.bad_dates = 0
        self.bad_values = 0
        self.structure_error = None


def parse_series_csv(raw):
    """Parse a series CSV. Structural problems set ``structure_error`` (a short text)."""
    data = SeriesData()
    try:
        header, rows = read_csv_rows(raw)
    except CsvError as exc:
        data.structure_error = (exc.reason, exc.detail or exc.reason)
        return data
    if "gross_return" in header:
        data.structure_error = ("schema_invalid", "gross_return column is not accepted")
        return data
    has_nav, has_ret = "nav" in header, "net_return" in header
    if "date" not in header or has_nav == has_ret:
        data.structure_error = (
            "schema_invalid",
            "need a date column and exactly one of nav or net_return",
        )
        return data
    data.value_column = "nav" if has_nav else "net_return"
    di, vi = header.index("date"), header.index(data.value_column)
    ti = header.index("turnover") if "turnover" in header else None
    known = {"date", "nav", "net_return", "turnover", "net_exposure"}
    data.extra_columns = sorted(h for h in header if h not in known)
    for row in rows:
        d = parse_date(row[di]) if di < len(row) else None
        v = parse_number(row[vi]) if vi < len(row) else None
        if d is None:
            data.bad_dates += 1
        if (
            v is None
            or (data.value_column == "nav" and v <= 0)
            or (data.value_column == "net_return" and v <= -1)
        ):
            data.bad_values += 1
        t = parse_number(row[ti]) if ti is not None and ti < len(row) else None
        data.rows.append((d, v, t))
    return data


def _probe(pid, status, reason="", observed=None):
    return {"id": pid, "status": status, "reason": reason, "observed": observed}


def _dup_dates(dates):
    seen, dups = set(), []
    for d in dates:
        if d in seen and d not in dups:
            dups.append(d)
        seen.add(d)
    return dups


def validate_series(meta, data, calendar, claim, explained):
    """Return (probes, usable_rows). usable_rows is a sorted [(date, value, turnover)] or None."""
    probes = {}
    if data.structure_error:
        probes["columns"] = _probe("columns", "FAIL", data.structure_error[1])
        return _finish(probes), None
    if meta.get("value_column") != data.value_column:
        probes["columns"] = _probe(
            "columns", "FAIL", "value_column in the manifest does not match the CSV column"
        )
    else:
        probes["columns"] = _probe("columns", "PASS")
    probes["date_format"] = (
        _probe("date_format", "FAIL", f"{data.bad_dates} row(s) with an invalid date")
        if data.bad_dates
        else _probe("date_format", "PASS")
    )
    probes["finite"] = (
        _probe(
            "finite", "FAIL", f"{data.bad_values} row(s) with a non-finite or out-of-range value"
        )
        if data.bad_values
        else _probe("finite", "PASS")
    )
    dates = [r[0] for r in data.rows]
    if data.bad_dates:
        probes["order"] = _probe("order", "NOT_TESTED", "dates unparsed")
        probes["duplicates"] = _probe("duplicates", "NOT_TESTED", "dates unparsed")
    else:
        dups = _dup_dates(dates)
        probes["duplicates"] = (
            _probe(
                "duplicates", "FAIL", "duplicate dates", [d.isoformat() for d in dups[:MAX_LISTED]]
            )
            if dups
            else _probe("duplicates", "PASS")
        )
        increasing = all(dates[i] < dates[i + 1] for i in range(len(dates) - 1))
        probes["order"] = (
            _probe("order", "PASS")
            if increasing
            else _probe("order", "FAIL", "dates are not strictly increasing")
        )
    usable = (
        not data.bad_dates
        and not data.bad_values
        and probes["columns"]["status"] == "PASS"
        and probes["order"]["status"] == "PASS"
        and probes["duplicates"]["status"] == "PASS"
    )
    rows = list(data.rows) if usable else None
    probes["initial_capital"] = _initial_capital(meta, data, rows)
    _calendar_probes(probes, meta, rows, dates if not data.bad_dates else [], calendar, explained)
    if probes["initial_capital"]["status"] != "PASS":
        rows = None
    probes["flows"] = (
        _probe(
            "flows",
            "FAIL",
            "nav series with flow_treatment other than none; supply a flow-adjusted net_return series",
        )
        if meta.get("value_column") == "nav" and meta.get("flow_treatment") != "none"
        else _probe("flows", "PASS")
    )
    probes["basis"] = (
        _probe("basis", "PASS")
        if meta.get("basis") == "net"
        else _probe("basis", "FAIL", "basis must be net")
    )
    return _finish(probes), rows


def _finish(probes):
    out = []
    for pid in SERIES_PROBES:
        out.append(probes.get(pid) or _probe(pid, "NOT_TESTED", "not evaluated"))
    return out


def _initial_capital(meta, data, rows):
    if meta.get("value_column") != "net_return" and data.value_column != "net_return":
        return _probe("initial_capital", "PASS", "not needed for nav series")
    cap = meta.get("initial_capital")
    start = parse_date(meta.get("start_date")) if meta.get("start_date") else None
    first = min((r[0] for r in data.rows if r[0]), default=None)
    ok = (
        isinstance(cap, (int, float))
        and not isinstance(cap, bool)
        and cap > 0
        and math.isfinite(cap)
        and start is not None
        and first is not None
        and start < first
    )
    if ok:
        return _probe("initial_capital", "PASS")
    return _probe(
        "initial_capital",
        "FAIL",
        "net_return series needs a positive initial_capital and a start_date before the first row",
    )


def _calendar_probes(probes, meta, rows, dates, calendar, explained):
    if calendar is None:
        for pid in ("gaps", "off_calendar", "coverage"):
            probes[pid] = _probe(pid, "NOT_TESTED", "no calendar declared")
        return
    if rows is None or not dates:
        for pid in ("gaps", "off_calendar"):
            probes[pid] = _probe(pid, "NOT_TESTED", "series rows not usable")
        probes["coverage"] = _probe("coverage", "NOT_TESTED", "series rows not usable")
        return
    off = [d for d in dates if not calendar.is_session(d)]
    probes["off_calendar"] = (
        _probe(
            "off_calendar",
            "FAIL",
            "rows dated on a non-session",
            [d.isoformat() for d in off[:MAX_LISTED]],
        )
        if off
        else _probe("off_calendar", "PASS")
    )
    have = set(dates)
    first = dates[0]
    start = parse_date(meta.get("start_date")) if meta.get("value_column") == "net_return" else None
    if start is not None and start < first:
        # The anchor must be the session immediately before the first return row.
        sessions = calendar.sessions_between(start + timedelta(days=1), dates[-1])
    else:
        sessions = calendar.sessions_between(first, dates[-1])
    if sessions is None:
        probes["gaps"] = _probe(
            "gaps", "FAIL", "date span exceeds the supported calendar span; gaps cannot be checked"
        )
        return
    missing = [s for s in sessions if s not in have]
    unexplained = [s for s in missing if s not in explained]
    if unexplained:
        probes["gaps"] = _probe(
            "gaps",
            "FAIL",
            f"{len(unexplained)} session(s) absent and not explained",
            [d.isoformat() for d in unexplained[:MAX_LISTED]],
        )
    elif missing:
        probes["gaps"] = _probe("gaps", "PASS", f"{len(missing)} explained gap(s)", None)
    else:
        probes["gaps"] = _probe("gaps", "PASS")


# ---------------------------------------------------------------------------
# Window, alignment and metrics
# ---------------------------------------------------------------------------


def build_points(meta, data_rows):
    """Return [(date, nav, ret_or_None)] for the full series (anchor row first)."""
    points = []
    if meta["value_column"] == "nav":
        prev = None
        for d, v, _t in data_rows:
            ret = None if prev is None else v / prev - 1.0
            points.append((d, v, ret))
            prev = v
        return points
    nav = float(meta["initial_capital"])
    points.append((parse_date(meta["start_date"]), nav, None))
    for d, r, _t in data_rows:
        nav = nav * (1.0 + r)
        points.append((d, nav, r))
    return points


def truncate(points, start, end):
    """Apply the 3.3 truncation. Returns dict or None when no anchor exists."""
    anchor = None
    for i, p in enumerate(points):
        if p[0] <= start:
            anchor = i
    if anchor is None:
        return None
    kept = [p for p in points[anchor + 1 :] if p[0] <= end]
    return {
        "anchor_date": points[anchor][0],
        "nav0": points[anchor][1],
        "dates": [p[0] for p in kept],
        "navs": [p[1] for p in kept],
        "rets": [p[2] for p in kept],
    }


def coverage_probe(window, calendar, end, start=None, as_of=None):
    if calendar is None:
        return _probe("coverage", "NOT_TESTED", "no calendar declared")
    if window is None:
        return _probe("coverage", "FAIL", "no row on or before the claim period start")
    if not window["dates"]:
        return _probe("coverage", "FAIL", "no returns inside the claim period")
    if as_of is not None and as_of < end:
        return _probe(
            "coverage",
            "FAIL",
            "the evidence cut-off (as_of) is before the claim period end; rows after as_of are not used",
        )
    problem = calendar.cover_problem(start, end) if start is not None else None
    if problem:
        return _probe(
            "coverage", "FAIL", "the sessions calendar does not cover the claim: " + problem
        )
    last_session = calendar.last_session_on_or_before(end)
    if window["dates"][-1] != last_session:
        return _probe("coverage", "FAIL", "series ends before the last session of the claim period")
    observed = (
        {"calendar_end_slack_days": CALENDAR_END_SLACK_DAYS}
        if calendar.kind == "sessions_artifact"
        else None
    )
    return _probe("coverage", "PASS", "", observed)


def alignment(win_a, win_b):
    """Return (ok, differing_dates) comparing kept return-date sets."""
    sa, sb = set(win_a["dates"]), set(win_b["dates"])
    diff = sorted(sa ^ sb)
    return (not diff), [d.isoformat() for d in diff[:MAX_LISTED]]


def product(values):
    """Index-order product (no builtin sum or prod on floats)."""
    acc = 1.0
    for v in values:
        acc = acc * v
    return acc


def mean(values):
    return math.fsum(values) / len(values)


ZERO_VOL_ABS = 1e-15
ZERO_VOL_REL = 1e-12


def zero_volatility(sd, mean_value):
    """True when a sample stdev is numerical noise: equal returns give sd 0 up to rounding."""
    return sd <= ZERO_VOL_ABS or sd <= ZERO_VOL_REL * abs(mean_value)


def sample_stdev(values):
    n = len(values)
    if n < 2:
        return None
    m = mean(values)
    var = math.fsum((v - m) ** 2 for v in values) / (n - 1)
    return math.sqrt(var)


def max_drawdown(window):
    """Peak-to-trough drawdown with running peak that includes NAV_0."""
    dates = [window["anchor_date"]] + window["dates"]
    navs = [window["nav0"]] + window["navs"]
    peak, peak_i = navs[0], 0
    best, best_peak_i, best_trough_i = 0.0, 0, 0
    for i, nav in enumerate(navs):
        if nav > peak:
            peak, peak_i = nav, i
        dd = 1.0 - nav / peak
        if dd > best:
            best, best_peak_i, best_trough_i = dd, peak_i, i
    recovery = None
    if best > 0:
        level = navs[best_peak_i]
        for j in range(best_trough_i + 1, len(navs)):
            if navs[j] >= level:
                recovery = dates[j].isoformat()
                break
    return {
        "max_drawdown": best,
        "peak_date": dates[best_peak_i].isoformat() if best > 0 else None,
        "trough_date": dates[best_trough_i].isoformat() if best > 0 else None,
        "recovery_date": recovery,
    }


def _finite_or_none(fn):
    """Evaluate fn(); overflow or a non-finite result becomes None, never inf."""
    try:
        value = fn()
    except (OverflowError, ValueError, ZeroDivisionError):
        return None
    if value is None or not math.isfinite(value):
        return None
    return value


def compute_metrics(window, periods_per_year):
    """Metrics per the 3.4 conventions. Absent or overflowing values are None, never guessed."""
    navs = [window["nav0"]] + window["navs"]
    rets = window_returns(window)
    n = len(rets)
    days = (window["dates"][-1] - window["anchor_date"]).days
    cum = _finite_or_none(lambda: navs[-1] / navs[0] - 1.0)
    cagr = None
    if days >= 365:
        cagr = _finite_or_none(lambda: (navs[-1] / navs[0]) ** (365.25 / days) - 1.0)
    ann = _finite_or_none(lambda: product([1.0 + r for r in rets]) ** (periods_per_year / n) - 1.0)
    sd = _finite_or_none(lambda: sample_stdev(rets))
    sharpe = None
    if sd is not None and not zero_volatility(sd, mean(rets)):
        sharpe = _finite_or_none(lambda: mean(rets) / sd * math.sqrt(periods_per_year))
    out = {
        "start_anchor": window["anchor_date"].isoformat(),
        "end_date": window["dates"][-1].isoformat(),
        "return_count": n,
        "calendar_days": days,
        "total_return": cum,
        "cagr": cagr,
        "annualized_return": ann,
        "sharpe": sharpe,
        "periods_per_year": periods_per_year,
    }
    out.update(max_drawdown(window))
    if not math.isfinite(out["max_drawdown"]):
        out["max_drawdown"] = None
    return out


def window_returns(window):
    """Daily returns for a kept window as a list aligned with window['dates']."""
    navs = [window["nav0"]] + window["navs"]
    out = []
    for i in range(1, len(navs)):
        r = window["rets"][i - 1]
        out.append(r if r is not None else navs[i] / navs[i - 1] - 1.0)
    return out


def points_finite(points):
    """True when every NAV and return of a built series is a finite number."""
    for _d, nav, ret in points:
        if not math.isfinite(nav) or nav <= 0 or (ret is not None and not math.isfinite(ret)):
            return False
    return True


def compound(returns):
    return product([1.0 + r for r in returns]) - 1.0
