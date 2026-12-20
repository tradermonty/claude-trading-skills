"""Compare two local close-review notes without fetching data or scoring signals."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.market_calendar.market_calendar import (
    CalendarUnavailableError,
    parse_aware_datetime,
    previous_session_before,
    previous_session_on_or_before,
    session_for_date,
)

INDEXES = ("^GSPC", "^IXIC")
ETFS = ("QQQ", "SPY")
FTD_STATES = {
    "CORRECTION",
    "RALLY_ATTEMPT",
    "FTD_WINDOW",
    "RALLY_FAILED",
    "UPTREND_RESUMED",
    "FTD_CONFIRMED",
    "FTD_INVALIDATED",
    "NO_SIGNAL",
}


def completed_sessions(as_of: str) -> tuple[str, str]:
    local = parse_aware_datetime(as_of).astimezone(ZoneInfo("America/New_York"))
    current = previous_session_on_or_before("XNYS", local.date())
    if local < current.market_close:
        current = previous_session_before("XNYS", current.session_date)
    prior = previous_session_before("XNYS", current.session_date)
    return prior.session_date.isoformat(), current.session_date.isoformat()


def _dated(value, session):
    try:
        if not isinstance(value, str):
            return False
        day = date.fromisoformat(value)
        return day.isoformat() == value <= session and session_for_date("XNYS", day) is not None
    except (ValueError, CalendarUnavailableError):
        return False


def _check_index(row, session):
    state = row.get("state")
    if not isinstance(state, str) or state not in FTD_STATES:
        return "check index state"
    if state not in {"FTD_CONFIRMED", "FTD_INVALIDATED"}:
        if any(
            row.get(key) is not None for key in ("ftd_date", "warning_date", "invalidation_date")
        ):
            return "check conflicting lifecycle dates"
        return None
    start = row.get("ftd_date")
    if not _dated(start, session):
        return "check confirmation date"
    for key in ("warning_date", "invalidation_date"):
        if key not in row:
            return "check lifecycle fields"
        when = row[key]
        if when is not None and not (_dated(when, session) and when > start):
            return "check lifecycle dates"
    warning, failure = row["warning_date"], row["invalidation_date"]
    if (failure is not None) != (state == "FTD_INVALIDATED"):
        return "check failure date"
    if warning and failure and warning > failure:
        return "check warning after invalidation"
    return None


def _check_etf(row, session):
    active, removed = row.get("active"), row.get("removed")
    if not isinstance(active, list) or not isinstance(removed, dict):
        return "verify both DD lists"
    if session in removed or not all(_dated(d, session) for d in [*active, *removed]):
        return "check DD dates"
    if len(set(active)) != len(active) or set(active).intersection(removed):
        return "reconcile duplicate or conflicting DD records"
    if any(reason not in ("expired", "invalidated") for reason in removed.values()):
        return "verify DD removal reasons"
    return None


def _mixed_bars(note, symbols):
    dates = {
        row["last_bar"]
        for symbol in symbols
        if isinstance(row := note.get(symbol), dict)
        and "unavailable" not in row
        and isinstance(row.get("last_bar"), str)
        and row["last_bar"]
    }
    return len(dates) > 1


def _readings(note, session, checks):
    valid = {}
    mixed = {"ftd_session": _mixed_bars(note, INDEXES), "dd_session": _mixed_bars(note, ETFS)}
    for symbol in INDEXES + ETFS:
        row = note.get(symbol)
        key = "ftd_session" if symbol in INDEXES else "dd_session"
        if not isinstance(row, dict):
            reason = "missing evidence"
        elif "unavailable" in row:
            reason = (
                "plan_gated, check access"
                if row["unavailable"] == "plan_gated"
                else "data unavailable"
            )
        elif row.get("last_bar") != session or row.get("final") is not True:
            reason = "refresh stale, mixed or unconfirmed bar"
        elif mixed[key]:
            reason = f"check {key}, mixed bar dates"
        elif note.get(key) != session:
            reason = f"check {key}"
        else:
            validate = _check_index if symbol in INDEXES else _check_etf
            reason = validate(row, session)
        if reason:
            checks.append(f"{symbol} {session} — {reason}")
        else:
            valid[symbol] = row
    return valid


def _index_change(symbol, previous, current, session, checks):
    new_ftd = current.get("ftd_date") == session
    failed_attempt = current["state"] == "RALLY_FAILED" and previous["state"] != "RALLY_FAILED"
    if (new_ftd or failed_attempt) and previous["state"] not in {"RALLY_ATTEMPT", "FTD_WINDOW"}:
        checks.append(f"{symbol} {session} — verify prior rally state")
        return "change unknown"
    if current.get("ftd_date") and not new_ftd:
        # Only a first warning or failure can be added to an existing FTD today.
        for key in ("ftd_date", "warning_date", "invalidation_date"):
            prior = previous.get(key)
            if current[key] != prior and (prior is not None or current[key] != session):
                checks.append(f"{symbol} {session} — reconcile revised {key}")
                return "change unknown"
    events = []
    if new_ftd:
        events.append("new FTD")
    if current.get("warning_date") == session:
        events.append("close below FTD-day low")
    if current.get("invalidation_date") == session or failed_attempt:
        events.append("rally failure")
    return ", ".join([f"{previous['state']} → {current['state']}", *events])


def _etf_change(symbol, previous, current, session, checks):
    before, after = set(previous["active"]), set(current["active"])
    changes = [f"{len(before)} → {len(after)} active DDs"]
    if session in after:
        changes.append(f"added {session}")
    for day in sorted((after - before) - {session}):
        checks.append(f"{symbol} {day} — reconcile backfilled DD")
    for day in sorted(before - after):
        reason = current["removed"].get(day)
        if not reason:
            checks.append(f"{symbol} {day} — verify missing DD removal reason")
        else:
            changes.append(f"{reason} {day}")
    return ", ".join(changes)


def review(previous, current, as_of):
    """Return a replacement Markdown note. No persistent state or accumulating counts."""
    prior, session = completed_sessions(as_of)
    checks, lines = [], []
    old = _readings(previous, prior, checks)
    new = _readings(current, session, checks)
    for symbol in INDEXES + ETFS:
        if symbol not in new or symbol not in old:
            which = "current" if symbol in new else "prior"
            row = new.get(symbol) or old.get(symbol)
            summary = "unavailable"
            if row:
                reading = row["state"] if symbol in INDEXES else f"{len(row['active'])} active DDs"
                summary = f"{which} only, {reading}, change unknown"
        elif symbol in INDEXES:
            summary = _index_change(symbol, old[symbol], new[symbol], session, checks)
        else:
            summary = _etf_change(symbol, old[symbol], new[symbol], session, checks)
        lines.append(f"- {symbol} — {summary}")
    status = "INCOMPLETE" if checks else "COMPLETE"
    return "\n".join(
        [
            f"# Close review {prior} → {session} ET ({status})",
            "",
            *lines,
            "",
            "## Next morning",
            "",
            *(f"- [ ] {item}" for item in checks),
            "- [ ] Check final bars for revisions and review unresolved items before using the comparison.",
        ]
    )


def _unique(items):
    if len(dict(items)) != len(items):
        raise ValueError("duplicate keys in note")
    return dict(items)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=True, help="Review instant with UTC offset or Z")
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    args = parser.parse_args(argv)
    try:
        notes = [
            json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=_unique)
            for p in (args.previous, args.current)
        ]
        if not all(isinstance(note, dict) for note in notes):
            raise ValueError("expected two JSON objects")
        print(review(*notes, args.as_of))
    except (OSError, ValueError, TypeError, CalendarUnavailableError, ZoneInfoNotFoundError) as exc:
        print(f"Cannot compare notes — {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
