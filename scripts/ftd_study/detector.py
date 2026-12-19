"""Replay the production detector independently at each paired US close."""

from __future__ import annotations

import hashlib
import os
import sys
from datetime import date, datetime, timezone
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "skills" / "ftd-detector" / "scripts"
SOURCES = sorted(SKILL.glob("*.py"))


def _load_detector():
    """Isolate the skill's standalone imports from other skills with the same names."""
    names = [p.stem for p in SOURCES]
    previous = {name: sys.modules.pop(name) for name in names if name in sys.modules}
    paths = sys.path[:]
    try:
        sys.path.insert(0, str(SKILL))
        import _market_calendar
        import ftd_detector
        import post_ftd_monitor
        import rally_tracker

        return ftd_detector, rally_tracker, post_ftd_monitor, _market_calendar
    finally:
        sys.path[:] = paths
        for name in names:
            sys.modules.pop(name, None)
        sys.modules.update(previous)


def _require_defaults(tracker):
    for key in (
        tracker.ENV_RESUME_NEW_HIGH,
        tracker.ENV_CORRECTION_DD_COUNT,
        tracker.ENV_CORRECTION_MIN_DRAWDOWN,
    ):
        if os.environ.get(key):
            raise ValueError(f"Unset {key} before running the frozen FTD study")


def detector_config() -> dict:
    """Fingerprint the local implementation and record its effective defaults."""
    cli, tracker, _, _ = _load_detector()
    _require_defaults(tracker)
    return {
        "lookback_sessions": cli.FETCH_SESSIONS,
        "parameters": {
            **tracker.resolve_parameters({}),
            "min_correction_pct": tracker.MIN_CORRECTION_PCT,
            "min_down_days": tracker.MIN_DOWN_DAYS,
            "ftd_day_start": tracker.FTD_DAY_START,
            "ftd_day_end": tracker.FTD_DAY_END,
            "ftd_gain_minimum_pct": tracker.FTD_GAIN_MINIMUM,
        },
        "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in SOURCES},
        "calendar_version": version("pandas-market-calendars"),
    }


@lru_cache(maxsize=4)
def _sessions(first: str, last: str) -> dict:
    # Only the exchange schedule is prefetched, never any price or volume observation.
    _, _, _, calendar = _load_detector()
    start, stop = date.fromisoformat(first), date.fromisoformat(last)
    if start > stop or start.isoformat() != first or stop.isoformat() != last:
        raise ValueError("Expected ordered YYYY-MM-DD calendar bounds")
    venue, timezone_name, schedule = calendar._schedule("XNYS", start, stop)
    return {
        stamp.date(): calendar._session_from_row(venue, timezone_name, stamp.date(), row)
        for stamp, row in schedule.iterrows()
    }


def session_dates(first: str, last: str) -> list[str]:
    """Return XNYS sessions in the inclusive range, including shortened sessions."""
    return [d.isoformat() for d in _sessions(first, last)]


def require_closed(first, last, *, now=None):
    """Reject a provisional final session, including on a shortened trading day."""
    current = now or datetime.now(timezone.utc)
    final = _sessions(first, last).get(date.fromisoformat(last))
    if final is None or current < final.market_close:
        raise ValueError("The last session must have closed")


def _decision(index, today, symbol, score):
    state = index["state"]
    ftd = index.get("ftd") or {}
    attempt = index.get("rally_attempt") or {}
    ftd_date = ftd.get("ftd_date")
    kind = "other"
    if state == "FTD_CONFIRMED" and ftd_date == today:
        kind = "event"
    elif state == "FTD_WINDOW":
        kind = "control"
    stage = ftd.get("ftd_day_number") if ftd_date else None
    if state in ("RALLY_ATTEMPT", "FTD_WINDOW"):
        stage = attempt["current_day_count"]
    return {
        "kind": kind,
        "state": state,
        "stage": stage,
        "rally_low": attempt.get("reference_low") if stage else None,
        "ftd_date": ftd_date,
        "score": score,
        "score_source": symbol if score is not None else None,
    }


def _exclude(result, reason):
    for rows in result.values():
        rows.append({"kind": "excluded", "reason": reason})


def decisions(dates: list[str], series: dict[str, list]) -> dict[str, list[dict]]:
    """Replay rolling windows, excluding both legs when a required bar is unavailable."""
    if set(series) not in ({"^GSPC", "^IXIC"}, {"^GSPC", "QQQ"}):
        raise ValueError("Pair ^GSPC with exactly one of ^IXIC and QQQ")
    if not dates or any(len(rows) != len(dates) for rows in series.values()):
        raise ValueError("Expected two series aligned to a nonempty session grid")
    cli, tracker, monitor, calendar = _load_detector()
    _require_defaults(tracker)
    if dates != session_dates(dates[0], dates[-1]):
        raise ValueError("Expected a complete XNYS grid with missing bars marked None")
    sessions = _sessions(dates[0], dates[-1])
    # Supply the detector's private calendar instance with the same sessions in
    # bulk. Its reference-volume rule still handles early closes and their peers.
    calendar.session_for_date = lambda venue, day: sessions.get(day)
    peer = "^IXIC" if "^IXIC" in series else "QQQ"
    result = {symbol: [] for symbol in series}
    lookback = cli.FETCH_SESSIONS
    last_gap, gap_reason = -lookback, ""
    for i, today in enumerate(dates):
        pair = [series[s][i] for s in ("^GSPC", peer)]
        if None in pair:
            last_gap, gap_reason = i, "missing_bar"
        elif any(bar.get("date") != today for bar in pair):
            last_gap, gap_reason = i, "misaligned_bar"
        if i + 1 < lookback or i - last_gap < lookback:
            _exclude(result, "warmup" if i + 1 < lookback else gap_reason)
            continue

        start = i + 1 - lookback
        sp, nasdaq = series["^GSPC"][start : i + 1], series[peer][start : i + 1]
        state = tracker.get_market_state(sp[::-1], nasdaq[::-1], nasdaq_label=peer, as_of=today)
        monitor.assess_post_ftd_health(state, sp, nasdaq)
        if state["data_gap"] or state.get("session_mismatch"):
            _exclude(result, "detector_gap")
            continue

        # The combined score belongs to just one event, even on dual confirmations.
        source = monitor.select_ftd_source(state)
        for key, symbol in (("sp500", "^GSPC"), ("nasdaq", peer)):
            score = state["quality_score"]["total_score"] if key == source else None
            result[symbol].append(_decision(state[key], today, symbol, score))
    return result
