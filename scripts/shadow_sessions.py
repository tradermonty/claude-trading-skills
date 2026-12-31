"""Reconcile formal observation sessions with a frozen calendar and paired evidence."""

from __future__ import annotations

from datetime import date, datetime
from sys import float_info

_FIELDS = {"date", "recorded_at", "mode", "plan_sha256", "revision_id", "expected", "observed"}
_CHECKS = {
    "session": "Find the missing formal session log or confirm the observation did not run.",
    "recorded_at": "Verify the capture time against the frozen reporting deadline.",
    "signal_id": "Check the eligible signal list against the recorded signals.",
    "event_id": "Check the frozen event grouping rule for this signal.",
    "status": "Compare the recorded decision and simulated fill with the expected status.",
    "outcome": "Check the net outcome, units and costs against the closed signal.",
    "balance": "Reconcile the dated balances against the local account ledger.",
}


def validate_timestamp(value):
    """Require the same UTC representation so lexical ordering also orders instants."""
    if not isinstance(value, str) or len(value) != 20 or not value.endswith("Z"):
        raise ValueError("expected a UTC timestamp YYYY-MM-DDTHH:MM:SSZ")
    if datetime.fromisoformat(value[:-1]).isoformat() != value[:-1]:
        raise ValueError("expected a UTC timestamp YYYY-MM-DDTHH:MM:SSZ")


def _numeric(value, limit):
    # This range check also rejects NaN, infinity and oversized integer inputs.
    return type(value) in (int, float) and -limit <= value <= limit


def _signals(evidence, day):
    """Validate both sides, including signals that will never reach statistical review."""
    if not isinstance(evidence, dict) or evidence.keys() != {"records", "balance"}:
        raise ValueError("expected exactly records and balance")
    if evidence["balance"] is not None and not _numeric(evidence["balance"], float_info.max):
        raise ValueError("balance must be a finite number or null")
    if not isinstance(evidence["records"], list):
        raise ValueError("records must be a list")
    signals = {}
    for row in evidence["records"]:
        if not isinstance(row, list) or len(row) != 5:
            raise ValueError("expected [signal_id, date, event_id, status, outcome]")
        signal, when, event, status, outcome = row
        if any(not isinstance(v, str) or not v.strip() or len(v) > 1000 for v in (signal, event)):
            raise ValueError("invalid signal or event ID")
        if when != day or signal in signals:
            raise ValueError("wrong record date or duplicate signal")
        if status not in ("missed", "unfilled", "open", "closed"):
            raise ValueError("invalid signal status")
        if not (_numeric(outcome, 1e12) if status == "closed" else outcome is None):
            raise ValueError("only closed signals require a finite outcome in [-1e12, 1e12]")
        signals[signal] = row
    return signals


def _validate(row, as_of, plan_hash, revision_id):
    if not isinstance(row, dict) or row.keys() != _FIELDS:
        raise ValueError("missing or unexpected observation fields")
    if row["plan_sha256"] != plan_hash or row["revision_id"] != revision_id:
        raise ValueError("observation plan hash or revision does not match")
    if row["mode"] not in ("formal", "rehearsal"):
        raise ValueError("expected formal or rehearsal mode")
    day, stamp = row["date"], row["recorded_at"]
    validate_timestamp(stamp)
    if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
        raise ValueError("expected an observation date YYYY-MM-DD")
    if day > stamp[:10] or stamp > as_of:
        raise ValueError("recorded_at precedes the session or contains future evidence")
    expected = _signals(row["expected"], day)
    observed = _signals(row["observed"], day)
    return expected, observed


def _index(observations, days, as_of, plan_hash, revision_id):
    if not isinstance(observations, list):
        raise ValueError("observations must be a list")
    by_session, formal, seen = {}, {}, set()
    for row in observations:
        expected, observed = _validate(row, as_of, plan_hash, revision_id)
        mode, day = row["mode"], row["date"]
        key = mode, day
        if key in by_session:
            if row != by_session[key]:
                raise ValueError(f"conflicting duplicate {mode} observation on {day}")
            continue
        by_session[key] = row
        if mode == "rehearsal":
            continue
        if day not in days:
            raise ValueError("formal observation outside the calendar")
        signals = expected.keys() | observed.keys()
        if not seen.isdisjoint(signals):
            raise ValueError("duplicate signal across formal sessions")
        seen.update(signals)
        formal[day] = row, expected, observed
    return formal


def _incident(day, field, expected, observed, **context):
    return {
        "date": day,
        "field": field,
        "expected": expected,
        "observed": observed,
        "next_check": _CHECKS[field],
        **context,
    }


def _differences(row, expected, observed):
    day = row["date"]
    for signal in sorted(expected.keys() | observed.keys()):
        if signal not in expected or signal not in observed:
            left = signal if signal in expected else None
            right = signal if signal in observed else None
            yield _incident(day, "signal_id", left, right)
            continue
        for index, field in enumerate(("event_id", "status", "outcome"), start=2):
            left, right = expected[signal][index], observed[signal][index]
            if left != right:
                yield _incident(day, field, left, right, signal_id=signal)
    left, right = row["expected"]["balance"], row["observed"]["balance"]
    if left != right:
        yield _incident(day, "balance", left, right)


def reconcile(calendar, observations, as_of, plan_hash, revision_id):
    """Return due or observed sessions, discrepancies and actual formal signals in date order.

    The caller validates the ordered calendar and frozen plan. A late session may
    also have mismatches. Keep all incidents and list lateness first in the log.
    """
    validate_timestamp(as_of)
    days = {entry["date"] for entry in calendar}
    formal = _index(observations, days, as_of, plan_hash, revision_id)
    sessions, incidents, records = [], [], []
    for entry in calendar:
        day, deadline = entry["date"], entry["due_at"]
        if day not in formal:
            if deadline <= as_of:
                sessions.append(
                    {"date": day, "status": "missing", "recorded_at": None, "signal_count": None}
                )
                incidents.append(_incident(day, "session", "formal", None))
            continue
        row, expected, observed = formal[day]
        stamp = row["recorded_at"]
        mismatches = list(_differences(row, expected, observed))
        status = "mismatch" if mismatches else "complete"
        if stamp > deadline:
            status = "late"
            incidents.append(_incident(day, "recorded_at", deadline, stamp))
        incidents.extend(mismatches)
        sessions.append(
            {"date": day, "status": status, "recorded_at": stamp, "signal_count": len(observed)}
        )
        records.extend(observed.values())
    return sessions, incidents, records
