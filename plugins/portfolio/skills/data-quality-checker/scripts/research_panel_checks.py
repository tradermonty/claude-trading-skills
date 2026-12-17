"""Structural checks for the research panel contract (issue #1026).

Every check is offline and structural. Nothing here verifies a provider claim;
the report's ``provider_verification`` block says so explicitly.
"""

from __future__ import annotations

import bisect
import math
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from research_panel_io import (
    SECURITY_TYPES,
    FindingSet,
    Panel,
    parse_clock_time,
    parse_number,
    parse_timestamp,
)

RESOLVED_TERMINAL_CODES = {
    "acquired_cash",
    "acquired_stock",
    "merged",
    "bankrupt",
    "liquidated",
    "went_private",
    "moved_to_otc",
    "continues_trading",
    "other_resolved",
}


@dataclass
class Options:
    min_coverage: float = 0.98
    min_delisting_period_days: int = 730
    min_security_coverage: float = 0.95
    min_turnover_period_days: int = 365
    min_annual_turnover: float = 0.01
    max_missing_sessions_per_security: int = 2
    stop_tolerance_sessions: int = 2
    max_tail_gap_securities: int = 2

    def as_thresholds(self, max_examples: int) -> dict:
        return {
            "min_coverage": self.min_coverage,
            "max_examples": max_examples,
            "min_delisting_period_days": self.min_delisting_period_days,
            "min_security_coverage": self.min_security_coverage,
            "min_turnover_period_days": self.min_turnover_period_days,
            "min_annual_turnover": self.min_annual_turnover,
            "max_missing_sessions_per_security": self.max_missing_sessions_per_security,
            "stop_tolerance_sessions": self.stop_tolerance_sessions,
            "max_tail_gap_securities": self.max_tail_gap_securities,
        }


@dataclass
class Scope:
    """Period sessions and the observation rows that fall on them."""

    sessions: list[date]
    session_set: set[date]
    rows: list[dict]


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day else None


def is_member(roster: dict, sid: str, day: date) -> bool:
    return any(iv.contains(day) for iv in roster.get(sid, ()))


# ---------------------------------------------------------------------------
# Declarations
# ---------------------------------------------------------------------------


def check_declarations(panel: Panel, findings: FindingSet) -> None:
    if not panel.decl_ok:
        return
    actions = panel.manifest["corporate_actions"]
    if actions["delisting_returns"] == "excluded":
        findings.add(
            "delisting_returns_excluded",
            "warning",
            "Delisting returns are declared excluded; terminal losses are missing from returns",
            [{"delisting_returns": "excluded"}],
        )
    if actions["total_return"] and actions["price_adjustment"] != "split_and_dividend_adjusted":
        findings.add(
            "total_return_without_dividend_adjustment",
            "warning",
            "total_return is true but prices are not declared split_and_dividend_adjusted",
            [{"total_return": True, "price_adjustment": actions["price_adjustment"]}],
        )
    if panel.period[1] > panel.retrieved_at.astimezone(timezone.utc).date():
        findings.add(
            "retrieved_before_data",
            "blocking",
            "Data became available after source.retrieved_at, or the period ends after it",
            [
                {
                    "period_end": _iso(panel.period[1]),
                    "retrieved_at": panel.manifest["source"]["retrieved_at"],
                }
            ],
        )
    _check_self_declarations(panel, findings)


def _check_self_declarations(panel: Panel, findings: FindingSet) -> None:
    """Checks that a declaration skips or downgrades surface as findings and gate flags."""
    if not panel.availability_column:
        attested = panel.availability_attested
        findings.add(
            "look_ahead_unchecked",
            "warning" if attested else "blocking",
            "No availability_column: late data cannot be checked"
            + (
                "; the manifest attests availability is assumed from the decision rule"
                if attested
                else ". Declare the column, or attest as_of_clock.availability "
                "assumed_from_decision_rule"
            ),
            [{"availability_column": None, "availability": panel.availability_attested or None}],
        )
        if attested:
            findings.gate_flags.add("look_ahead_unchecked")
    if panel.manifest["universe"].get("membership_kind") == "fixed_basket":
        findings.add(
            "survivorship_unchecked",
            "warning",
            "membership_kind fixed_basket: the roster is declared fixed, so survivorship "
            "and turnover are not checked as a point-in-time universe",
            [{"membership_kind": "fixed_basket"}],
        )
        findings.gate_flags.add("survivorship_unchecked")


def build_scope(panel: Panel, findings: FindingSet) -> Scope | None:
    """Validate the period against the calendar and select in-scope rows."""
    if not panel.decl_ok or panel.calendar is None:
        return None
    start, end = panel.period
    calendar = panel.calendar
    sessions = [d for d in calendar if start <= d <= end]
    covered = bool(calendar) and calendar[0] <= start and calendar[-1] >= end and bool(sessions)
    if not covered:
        findings.add(
            "period_outside_calendar",
            "blocking",
            "Evaluation period is not covered by the declared trading calendar",
            [
                {
                    "period_start": _iso(start),
                    "period_end": _iso(end),
                    "calendar_first": _iso(calendar[0]) if calendar else None,
                    "calendar_last": _iso(calendar[-1]) if calendar else None,
                    "sessions_in_period": len(sessions),
                }
            ],
        )
        return None
    session_set = set(sessions)
    rows: list[dict] = []
    if panel.observations is not None:
        rows = [r for r in panel.observations if r["date"] in session_set]
        _check_observation_dates(panel, findings, set(calendar), start, end)
    return Scope(sessions, session_set, rows)


def _check_observation_dates(
    panel: Panel, findings: FindingSet, calendar_set: set[date], start: date, end: date
) -> None:
    outside_calendar, outside_period = [], []
    for row in panel.observations:
        if row["date"] not in calendar_set:
            outside_calendar.append({"date": _iso(row["date"]), "security_id": row["security_id"]})
        elif not start <= row["date"] <= end:
            outside_period.append({"date": _iso(row["date"]), "security_id": row["security_id"]})
    findings.add(
        "observation_outside_calendar",
        "warning",
        "Observation dated on a day that is not a declared trading session (ignored)",
        sorted(outside_calendar, key=lambda x: (x["date"], x["security_id"])),
    )
    findings.add(
        "observations_outside_period",
        "info",
        "Observation on a declared session outside the evaluation period (ignored)",
        sorted(outside_period, key=lambda x: (x["date"], x["security_id"])),
    )


# ---------------------------------------------------------------------------
# Security master
# ---------------------------------------------------------------------------


def _master_duplicates(panel: Panel, findings: FindingSet) -> None:
    counts = Counter(r["security_id"] for r in panel.master_rows)
    findings.add(
        "master_duplicate_security_id",
        "blocking",
        "security_id appears more than once in the security master",
        [{"security_id": s, "rows": n} for s, n in sorted(counts.items()) if n > 1],
    )


def _master_types(panel: Panel, findings: FindingSet) -> None:
    unknown, not_allowed = [], []
    for sid in sorted(panel.roster):
        row = panel.master.get(sid)
        if row is None:
            continue
        kind = row["security_type"]
        if kind not in SECURITY_TYPES:
            unknown.append({"security_id": sid, "security_type": kind})
        elif panel.decl_ok and kind not in panel.allowed_types:
            not_allowed.append({"security_id": sid, "security_type": kind})
    findings.add(
        "security_type_unknown",
        "blocking",
        f"security_type is not one of {list(SECURITY_TYPES)}",
        unknown,
    )
    findings.add(
        "security_type_not_allowed",
        "blocking",
        "Roster security has a type outside allowed_security_types",
        not_allowed,
    )


def _master_dates_and_symbols(panel: Panel, findings: FindingSet) -> None:
    inverted = [
        {
            "security_id": r["security_id"],
            "listing_date": _iso(r["listing_date"]),
            "delisting_date": _iso(r["delisting_date"]),
        }
        for r in panel.master_rows
        if r["listing_date"] and r["delisting_date"] and r["listing_date"] > r["delisting_date"]
    ]
    findings.add(
        "master_date_inversion",
        "blocking",
        "listing_date is after delisting_date",
        sorted(inverted, key=lambda x: x["security_id"]),
    )
    by_symbol: dict[str, set[str]] = {}
    for row in panel.master_rows:
        if row["symbol"]:
            by_symbol.setdefault(row["symbol"], set()).add(row["security_id"])
    findings.add(
        "symbol_shared_across_security_ids",
        "info",
        "Same symbol used by several security_ids (allowed; security_id is the key)",
        [
            {"symbol": s, "security_ids": sorted(ids)}
            for s, ids in sorted(by_symbol.items())
            if len(ids) > 1
        ],
    )


def check_security_master(panel: Panel, findings: FindingSet) -> None:
    _master_duplicates(panel, findings)
    findings.add(
        "roster_security_not_in_master",
        "blocking",
        "Roster security_id is absent from the security master",
        [{"security_id": s} for s in sorted(panel.roster) if s not in panel.master],
    )
    _master_types(panel, findings)
    _master_dates_and_symbols(panel, findings)
    _member_after_delisting(panel, findings)


def _next_session(calendar: list[date] | None, day: date) -> date | None:
    if not calendar:
        return None
    idx = bisect.bisect_right(calendar, day)
    return calendar[idx] if idx < len(calendar) else None


def _member_after_delisting(panel: Panel, findings: FindingSet) -> None:
    """A roster interval must not stay open past a delisting inside or before the period."""
    if panel.period is None:
        return
    found = []
    for sid in sorted(panel.roster):
        record = panel.master.get(sid)
        delisted = record["delisting_date"] if record else None
        if delisted is None or delisted > panel.period[1]:
            continue
        allowed_end = _next_session(panel.calendar, delisted) or delisted
        for iv in panel.roster[sid]:
            if iv.end is None or iv.end > allowed_end:
                found.append(
                    {
                        "security_id": sid,
                        "membership": [_iso(iv.start), _iso(iv.end)],
                        "delisting_date": _iso(delisted),
                    }
                )
    findings.add(
        "member_after_delisting",
        "blocking",
        "Roster interval extends more than one session past the security's delisting_date "
        "(the last trading day)",
        found,
    )


# ---------------------------------------------------------------------------
# Roster
# ---------------------------------------------------------------------------


def check_roster(panel: Panel, findings: FindingSet) -> None:
    overlaps, inverted, missing, changes = [], [], [], []
    for sid in sorted(panel.roster):
        ordered = sorted(panel.roster[sid], key=lambda iv: (iv.start, iv.end or date.max))
        valid = []
        for iv in ordered:
            if iv.end is not None and iv.end < iv.start:
                inverted.append(
                    {"security_id": sid, "start_date": _iso(iv.start), "end_date": _iso(iv.end)}
                )
                continue
            valid.append(iv)
            if not iv.industry:
                missing.append({"security_id": sid, "start_date": _iso(iv.start)})
        overlaps.extend(_overlaps(sid, valid))
        industries = []
        for iv in valid:
            if iv.industry and iv.industry not in industries:
                industries.append(iv.industry)
        if len(industries) > 1:
            changes.append({"security_id": sid, "industries": industries})
    findings.add(
        "roster_interval_overlap",
        "blocking",
        "Membership intervals of one security overlap",
        overlaps,
    )
    findings.add(
        "roster_interval_inverted",
        "blocking",
        "Membership interval ends before it starts",
        inverted,
    )
    findings.add(
        "roster_industry_missing",
        "blocking",
        "Membership interval has no point-in-time industry",
        missing,
    )
    findings.add(
        "industry_changes",
        "info",
        "Securities whose point-in-time industry changes across intervals",
        changes,
    )


def _overlaps(sid: str, valid: list) -> list[dict]:
    found = []
    for prev, nxt in zip(valid, valid[1:]):
        if prev.end is None or nxt.start <= prev.end:
            found.append(
                {
                    "security_id": sid,
                    "first": [_iso(prev.start), _iso(prev.end)],
                    "second": [_iso(nxt.start), _iso(nxt.end)],
                }
            )
    return found


# ---------------------------------------------------------------------------
# Observations: duplicates, coverage
# ---------------------------------------------------------------------------

_PRICE_FIELDS = ("open", "high", "low", "close", "volume")


def _row_signature(row: dict) -> tuple:
    sig = []
    for name in _PRICE_FIELDS:
        value, _ = parse_number(row[name])
        sig.append(value if value is not None else row[name])
    return tuple(sig)


def check_duplicates(scope: Scope, findings: FindingSet) -> None:
    groups: dict[tuple, list[dict]] = {}
    for row in scope.rows:
        groups.setdefault((row["date"], row["security_id"]), []).append(row)
    identical, conflicting = [], []
    for key in sorted(groups):
        rows = groups[key]
        if len(rows) < 2:
            continue
        item = {"date": _iso(key[0]), "security_id": key[1], "rows": len(rows)}
        same = len({_row_signature(r) for r in rows}) == 1
        (identical if same else conflicting).append(item)
    findings.add(
        "duplicate_keys_identical",
        "warning",
        "(date, security_id) repeated with identical values",
        identical,
    )
    findings.add(
        "duplicate_keys_conflicting",
        "blocking",
        "(date, security_id) repeated with conflicting values",
        conflicting,
    )


def _expected_by_session(
    roster: dict, sessions: list[date], delisted: dict[str, date]
) -> dict[date, set[str]]:
    """Members per session; a delisted security is not expected after its last trading day."""
    return {
        d: {
            sid
            for sid in roster
            if is_member(roster, sid, d) and (sid not in delisted or d <= delisted[sid])
        }
        for d in sessions
    }


def _classify_extra(panel: Panel, sid: str, day: date) -> str:
    """Label an observation of a non-member: pre_inclusion, post_exit or unexpected."""
    intervals = panel.roster.get(sid)
    if not intervals:
        return "unexpected"
    if day < min(iv.start for iv in intervals):
        return "pre_inclusion"
    record = panel.master.get(sid) if panel.master else None
    if record is None or record["terminal_outcome"].strip().lower() != "continues_trading":
        return "unexpected"
    ends = [iv.end for iv in intervals]
    listed, delisted = record["listing_date"], record["delisting_date"]
    in_window = (listed is None or day >= listed) and (delisted is None or day <= delisted)
    if in_window and None not in ends and day > max(ends):
        return "post_exit"
    return "unexpected"


def check_coverage(panel: Panel, scope: Scope, findings: FindingSet, opts: Options) -> list[dict]:
    delisted = (
        {sid: r["delisting_date"] for sid, r in panel.master.items() if r["delisting_date"]}
        if panel.master
        else {}
    )
    expected = _expected_by_session(panel.roster, scope.sessions, delisted)
    observed: dict[date, set[str]] = {d: set() for d in scope.sessions}
    for row in scope.rows:
        observed[row["date"]].add(row["security_id"])
    table, missing, below, empty, unmapped = [], [], [], [], {}
    extras: dict[str, list] = {"unexpected": [], "pre_inclusion": [], "post_exit": []}
    for day in scope.sessions:
        exp, obs = expected[day], observed[day]
        miss, extra = sorted(exp - obs), sorted(obs - exp)
        ratio = (len(exp) - len(miss)) / len(exp) if exp else None
        table.append(
            {
                "date": _iso(day),
                "expected": len(exp),
                "observed": len(exp) - len(miss),
                "missing": len(miss),
                "unexpected": len(extra),
                "ratio": round(ratio, 6) if ratio is not None else None,
            }
        )
        missing.extend({"date": _iso(day), "security_id": s} for s in miss)
        for sid in extra:
            extras[_classify_extra(panel, sid, day)].append({"date": _iso(day), "security_id": sid})
        for sid in extra:
            if sid not in panel.master:
                unmapped.setdefault(sid, _iso(day))
        if not exp:
            empty.append({"date": _iso(day)})
        elif ratio < opts.min_coverage:
            below.append(
                {
                    "date": _iso(day),
                    "ratio": round(ratio, 6),
                    "expected": len(exp),
                    "missing": len(miss),
                }
            )
    findings.add(
        "missing_observations",
        "warning",
        "Roster member without an observation on a session",
        missing,
    )
    findings.add(
        "unexpected_observations",
        "warning",
        "Observation for a security that is not a roster member that day",
        extras["unexpected"],
    )
    findings.add(
        "pre_inclusion_observations",
        "warning",
        "Observation dated before the security's first roster interval; do not use it to "
        "form the cross-section",
        extras["pre_inclusion"],
    )
    findings.add(
        "post_exit_observations",
        "info",
        "Observation after a continues_trading exit; use it only for forward returns of "
        "positions formed while the security was a member",
        extras["post_exit"],
    )
    findings.add(
        "observation_security_unmapped",
        "blocking",
        "Observed security_id is absent from the security master",
        [{"security_id": s, "first_date": d} for s, d in sorted(unmapped.items())],
    )
    findings.add(
        "empty_roster_session",
        "blocking",
        "Session has no roster members, so coverage cannot be computed",
        empty,
    )
    findings.add(
        "coverage_below_threshold",
        "blocking",
        f"Coverage ratio below min_coverage {opts.min_coverage} on a session",
        below,
    )
    _check_security_coverage(expected, observed, opts, findings)
    return table


def _check_security_coverage(
    expected: dict[date, set[str]],
    observed: dict[date, set[str]],
    opts: Options,
    findings: FindingSet,
) -> None:
    member_days: Counter = Counter()
    seen_days: Counter = Counter()
    for day, members in expected.items():
        for sid in members:
            member_days[sid] += 1
            seen_days[sid] += sid in observed[day]
    never, low = [], []
    for sid in sorted(member_days):
        total, seen = member_days[sid], seen_days[sid]
        if seen == 0:
            never.append({"security_id": sid, "member_sessions": total})
        elif (
            seen / total < opts.min_security_coverage
            and total - seen > opts.max_missing_sessions_per_security
        ):
            low.append(
                {
                    "security_id": sid,
                    "member_sessions": total,
                    "observed_sessions": seen,
                    "ratio": round(seen / total, 6),
                }
            )
    findings.add(
        "member_never_observed",
        "blocking",
        "Roster member has no observation on any of its member sessions in the period",
        never,
    )
    findings.add(
        "security_coverage_below_threshold",
        "blocking",
        f"A member's own coverage is below min_security_coverage {opts.min_security_coverage} "
        f"and it misses more than {opts.max_missing_sessions_per_security} sessions",
        low,
    )


# ---------------------------------------------------------------------------
# Late data
# ---------------------------------------------------------------------------


def _decision_resolver(panel: Panel):
    clock = panel.manifest["as_of_clock"]
    hour, minute = parse_clock_time(clock["decision_time"])
    calendar = panel.calendar
    rule = clock["decision_rule"]

    def resolve(day: date) -> datetime | None:
        target = day
        if rule == "next_session_open":
            idx = bisect.bisect_right(calendar, day)
            if idx >= len(calendar):
                return None
            target = calendar[idx]
        return datetime(target.year, target.month, target.day, hour, minute, tzinfo=panel.tz)

    return resolve


def _classify_availability(panel: Panel, row: dict, resolve, buckets: dict) -> None:
    column = panel.availability_column
    stamp = parse_timestamp(row.get(column), panel.tz)
    item = {"date": _iso(row["date"]), "security_id": row["security_id"], "line": row["_line"]}
    if stamp is None:
        buckets["invalid"].append({**item, "available_at": row.get(column, "")})
        return
    if stamp.astimezone(panel.tz).date() < row["date"]:
        buckets["before"].append({**item, "available_at": row[column]})
        return
    if panel.retrieved_at is not None and stamp > panel.retrieved_at:
        buckets["after_retrieval"].append({**item, "available_at": row[column]})
    decision = resolve(row["date"])
    if decision is None:
        buckets["unevaluable"].append(item)
    elif stamp > decision:
        buckets["late"].append(
            {
                **item,
                "available_at": row[column],
                "decision_time_utc": decision.astimezone(timezone.utc).isoformat(),
            }
        )


def check_late_data(panel: Panel, scope: Scope, findings: FindingSet) -> int:
    """Return the number of rows whose decision time could not be derived."""
    resolve = _decision_resolver(panel)
    buckets: dict[str, list] = {
        k: [] for k in ("invalid", "before", "after_retrieval", "unevaluable", "late")
    }
    for row in sorted(scope.rows, key=lambda r: (r["date"], r["security_id"], r["_line"])):
        _classify_availability(panel, row, resolve, buckets)
    findings.add(
        "availability_invalid",
        "blocking",
        "available_at is blank, date-only or not an ISO-8601 timestamp",
        buckets["invalid"],
    )
    findings.add(
        "availability_before_observation",
        "blocking",
        "available_at is earlier than the observation's own date",
        buckets["before"],
    )
    findings.add(
        "retrieved_before_data",
        "blocking",
        "Data became available after source.retrieved_at, or the period ends after it",
        buckets["after_retrieval"],
    )
    findings.add(
        "late_check_not_evaluable",
        "blocking",
        "No later declared session exists for these rows; extend the calendar past period.end",
        buckets["unevaluable"],
    )
    findings.add(
        "late_data",
        "blocking",
        "Observation became available after the decision time implied for its date",
        buckets["late"],
    )
    return len(buckets["unevaluable"])


# ---------------------------------------------------------------------------
# Invalid prices
# ---------------------------------------------------------------------------


def _price_reasons(row: dict) -> list[str]:
    values, reasons = {}, []
    for name in _PRICE_FIELDS:
        value, why = parse_number(row[name])
        if why:
            reasons.append(why)
        else:
            values[name] = value
    prices = [values[n] for n in ("open", "high", "low", "close") if n in values]
    if any(p <= 0 for p in prices):
        reasons.append("non_positive")
    if "volume" in values and values["volume"] < 0:
        reasons.append("negative_volume")
    if all(n in values for n in ("open", "high", "low", "close")):
        reasons.extend(_range_reasons(values))
    return sorted(set(reasons))


def _range_reasons(v: dict) -> list[str]:
    if v["high"] < v["low"]:
        return ["high_below_low"]
    reasons = []
    if not v["low"] <= v["open"] <= v["high"]:
        reasons.append("open_outside_range")
    if not v["low"] <= v["close"] <= v["high"]:
        reasons.append("close_outside_range")
    return reasons


def check_invalid_prices(panel: Panel, scope: Scope, findings: FindingSet) -> None:
    members, others = [], []
    counts = {"members": Counter(), "others": Counter()}
    for row in sorted(scope.rows, key=lambda r: (r["date"], r["security_id"], r["_line"])):
        reasons = _price_reasons(row)
        if not reasons:
            continue
        member = is_member(panel.roster, row["security_id"], row["date"])
        item = {
            "date": _iso(row["date"]),
            "security_id": row["security_id"],
            "line": row["_line"],
            "reasons": reasons,
        }
        (members if member else others).append(item)
        counts["members" if member else "others"].update(reasons)
    findings.add(
        "invalid_prices_members",
        "blocking",
        "Roster member observation has an invalid price or volume",
        members,
        details={"by_reason": dict(sorted(counts["members"].items()))},
    )
    findings.add(
        "invalid_prices_non_members",
        "warning",
        "Non-member observation has an invalid price or volume",
        others,
        details={"by_reason": dict(sorted(counts["others"].items()))},
    )


# ---------------------------------------------------------------------------
# Terminal outcomes and survivorship
# ---------------------------------------------------------------------------


MIN_RETURN = Decimal(-1)
MAX_RETURN = Decimal(10)


def terminal_outcome_kind(value: str) -> str | None:
    """Return "numeric", "code" or None when the outcome is unresolved or invalid."""
    text = (value or "").strip().lower()
    if not text:
        return None
    if text in RESOLVED_TERMINAL_CODES:
        return "code"
    if "_" in text:
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if number.is_finite() and MIN_RETURN <= number <= MAX_RETURN:
        return "numeric"
    return None


def terminal_outcome_resolved(value: str, require_numeric: bool = False) -> bool:
    kind = terminal_outcome_kind(value)
    return kind == "numeric" or (kind == "code" and not require_numeric)


def _membership_end(intervals: list) -> date | None:
    if any(iv.end is None for iv in intervals):
        return None
    return max(iv.end for iv in intervals)


def _overlaps_period(intervals: list, start: date, end: date) -> bool:
    return any(iv.start <= end and (iv.end is None or iv.end >= start) for iv in intervals)


def _last_observations(scope: Scope) -> dict[str, date]:
    last_obs: dict[str, date] = {}
    for row in scope.rows:
        sid = row["security_id"]
        if sid not in last_obs or row["date"] > last_obs[sid]:
            last_obs[sid] = row["date"]
    return last_obs


def _terminal_for_security(panel, scope, sid, record, last_obs, buckets, opts) -> None:
    start, end = panel.period
    delisted = record["delisting_date"]
    ended = _membership_end(panel.roster[sid])
    delisted_in_period = delisted is not None and start <= delisted <= end
    exited_in_period = ended is not None and start <= ended < end
    outcome = record["terminal_outcome"]
    if delisted_in_period or exited_in_period:
        included = panel.manifest["corporate_actions"]["delisting_returns"] == "included"
        if not terminal_outcome_resolved(outcome, delisted_in_period and included):
            buckets["unresolved"].append(
                {
                    "security_id": sid,
                    "reasons": [
                        r
                        for r, hit in (
                            ("delisting_in_period", delisted_in_period),
                            ("membership_ended_in_period", exited_in_period),
                        )
                        if hit
                    ],
                    "delisting_date": _iso(delisted),
                    "membership_end": _iso(ended),
                    "terminal_outcome": outcome,
                    "numeric_return_required": delisted_in_period and included,
                }
            )
    if (
        exited_in_period
        and not delisted_in_period
        and terminal_outcome_resolved(outcome)
        and outcome.strip().lower() != "continues_trading"
    ):
        buckets["exit_invalid"].append(
            {"security_id": sid, "membership_end": _iso(ended), "terminal_outcome": outcome}
        )
    if outcome.strip().lower() == "continues_trading":
        if delisted_in_period:
            buckets["contradiction"].append(
                {"security_id": sid, "delisting_date": _iso(delisted), "terminal_outcome": outcome}
            )
        elif exited_in_period and last_obs.get(sid, date.min) <= ended:
            buckets["no_post_exit"].append({"security_id": sid, "membership_end": _iso(ended)})
    kind, item = _stop_without_delisting(panel, scope, sid, record, last_obs, opts)
    if item:
        buckets[kind].append(item)


def check_terminal_outcomes(
    panel: Panel, scope: Scope, findings: FindingSet, opts: Options
) -> None:
    start, end = panel.period
    last_obs = _last_observations(scope)
    buckets: dict[str, list] = {
        k: []
        for k in (
            "unresolved",
            "exit_invalid",
            "contradiction",
            "no_post_exit",
            "stopped",
            "before_delisting",
            "tail",
        )
    }
    for sid in sorted(panel.roster):
        record = panel.master.get(sid)
        if record is None or not _overlaps_period(panel.roster[sid], start, end):
            continue
        _terminal_for_security(panel, scope, sid, record, last_obs, buckets, opts)
    findings.add(
        "unresolved_terminal_outcome",
        "blocking",
        "Security left the universe or was delisted in the period without a resolved "
        "terminal_outcome (numeric return in [-1, 10]; with delisting_returns included a "
        "delisting needs a numeric return)",
        buckets["unresolved"],
    )
    findings.add(
        "exit_outcome_invalid",
        "blocking",
        "Membership ended inside the period without a delisting: terminal_outcome must be "
        "continues_trading, with post-exit prices",
        buckets["exit_invalid"],
    )
    findings.add(
        "terminal_outcome_contradiction",
        "blocking",
        "continues_trading contradicts a delisting_date inside the period",
        buckets["contradiction"],
    )
    findings.add(
        "exit_without_post_exit_prices",
        "blocking",
        "continues_trading exit has no observation after the membership end",
        buckets["no_post_exit"],
    )
    findings.add(
        "observations_stop_without_delisting",
        "blocking",
        "Observations stop more than stop_tolerance_sessions before the last member session "
        "and no in-period delisting is recorded",
        buckets["stopped"],
    )
    findings.add(
        "observations_stop_before_delisting",
        "blocking",
        "A delisted security is missing bars up to its delisting_date (the last trading "
        "day); no tolerance applies before a delisting",
        buckets["before_delisting"],
    )
    findings.add(
        "tail_gap_within_tolerance",
        "warning",
        "Bars stop within stop_tolerance_sessions of the period end with no delisting",
        buckets["tail"],
    )
    if len(buckets["tail"]) > opts.max_tail_gap_securities:
        findings.add(
            "tail_gap_cluster",
            "blocking",
            f"More than {opts.max_tail_gap_securities} securities share a tail gap at the "
            "period end; this looks like missing data, not trading halts",
            [
                {
                    "securities": len(buckets["tail"]),
                    "max_tail_gap_securities": opts.max_tail_gap_securities,
                }
            ],
        )


def _stop_without_delisting(panel, scope, sid, record, last_obs, opts) -> tuple[str, dict | None]:
    """Classify a tail gap: ("stopped" | "before_delisting" | "tail", item) or ("", None)."""
    if sid not in last_obs:
        return "", None
    delisted = record["delisting_date"]
    in_period_delisting = delisted is not None and delisted <= panel.period[1]
    member_days = [
        d
        for d in scope.sessions
        if is_member(panel.roster, sid, d) and (delisted is None or d <= delisted)
    ]
    if not member_days:
        return "", None
    missing_tail = sum(1 for d in member_days if d > last_obs[sid])
    item = {
        "security_id": sid,
        "last_observation": _iso(last_obs[sid]),
        "last_member_session": _iso(member_days[-1]),
        "missing_tail_sessions": missing_tail,
        "delisting_date": _iso(delisted),
    }
    if in_period_delisting:
        return ("before_delisting", item) if missing_tail > 0 else ("", None)
    if missing_tail > opts.stop_tolerance_sessions:
        return "stopped", item
    if missing_tail > 0 and member_days[-1] == scope.sessions[-1]:
        return "tail", item
    return "", None


def check_listing_window(panel: Panel, scope: Scope, findings: FindingSet) -> None:
    outside = []
    for row in sorted(scope.rows, key=lambda r: (r["date"], r["security_id"])):
        record = panel.master.get(row["security_id"])
        if record is None:
            continue
        listed, delisted = record["listing_date"], record["delisting_date"]
        if (listed and row["date"] < listed) or (delisted and row["date"] > delisted):
            outside.append({"date": _iso(row["date"]), "security_id": row["security_id"]})
    findings.add(
        "observation_outside_listing_window",
        "warning",
        "Observation dated before listing_date or after delisting_date",
        outside,
    )


def _in_period_delistings(panel: Panel) -> int:
    start, end = panel.period
    return sum(
        1
        for sid in panel.roster
        if sid in panel.master
        and panel.master[sid]["delisting_date"]
        and start <= panel.master[sid]["delisting_date"] <= end
    )


def check_survivorship(panel: Panel, findings: FindingSet, opts: Options) -> None:
    start, end = panel.period
    span = (end - start).days
    delistings = _in_period_delistings(panel)
    if not delistings and span >= opts.min_delisting_period_days:
        findings.add(
            "no_delistings_over_long_period",
            "warning",
            "Roster has no delistings inside a multi-year period; it cannot be survivorship-free",
            [{"period_days": span, "min_delisting_period_days": opts.min_delisting_period_days}],
        )
    _check_turnover(panel, findings, opts, span, delistings)


def _merged_intervals(calendar: list[date] | None, intervals: list) -> list[tuple]:
    """Merge intervals that touch on consecutive sessions, whatever the industry."""
    merged: list[list] = []
    for iv in sorted(
        (i for i in intervals if i.end is None or i.end >= i.start), key=lambda i: i.start
    ):
        if merged and merged[-1][1] is not None:
            nxt = _next_session(calendar, merged[-1][1]) or merged[-1][1]
            if iv.start <= nxt:
                merged[-1][1] = None if iv.end is None else max(merged[-1][1], iv.end)
                continue
        elif merged and merged[-1][1] is None:
            continue
        merged.append([iv.start, iv.end])
    return [tuple(m) for m in merged]


def _turnover_events(panel: Panel) -> tuple[int, int]:
    """Return (events, members): exits and delistings; entries never count."""
    start, end = panel.period
    events = members = 0
    for sid, intervals in panel.roster.items():
        merged = _merged_intervals(panel.calendar, intervals)
        if not any(a <= end and (b is None or b >= start) for a, b in merged):
            continue
        members += 1
        exits = sum(1 for _, b in merged if b is not None and start <= b < end)
        record = panel.master.get(sid) if panel.master else None
        delisted = record is not None and record["delisting_date"] is not None
        in_period_delisting = delisted and start <= record["delisting_date"] <= end
        events += exits + (1 if in_period_delisting and not exits else 0)
    return events, members


def _check_turnover(panel: Panel, findings: FindingSet, opts: Options, span: int, delistings: int):
    """A roster with too little turnover for its size looks like a current list."""
    kind = panel.manifest["universe"].get("membership_kind")
    if opts.min_annual_turnover == 0:
        if kind != "fixed_basket":
            findings.add(
                "survivorship_unchecked",
                "warning",
                "min_annual_turnover is 0: the static-roster survivorship check is disabled",
                [{"min_annual_turnover": 0}],
            )
            findings.gate_flags.add("survivorship_unchecked")
        return
    if span < opts.min_turnover_period_days:
        return
    events, members = _turnover_events(panel)
    required = max(1, math.ceil(members * (span / 365.25) * opts.min_annual_turnover))
    if events >= required:
        return
    findings.add(
        "roster_static_no_turnover",
        "warning" if kind == "fixed_basket" else "blocking",
        "Roster has too few exits or delistings for its size over a long period (entries "
        "do not count); it looks like a current list applied to history (declare universe.membership_kind "
        "fixed_basket if the basket is fixed on purpose)",
        [
            {
                "period_days": span,
                "turnover_events": events,
                "required_events": required,
                "members": members,
                "min_turnover_period_days": opts.min_turnover_period_days,
                "min_annual_turnover": opts.min_annual_turnover,
                "membership_kind": kind,
            }
        ],
    )


__all__ = [
    "Options",
    "Scope",
    "build_scope",
    "check_coverage",
    "check_declarations",
    "check_duplicates",
    "check_invalid_prices",
    "check_late_data",
    "check_listing_window",
    "check_roster",
    "check_security_master",
    "check_survivorship",
    "check_terminal_outcomes",
]
