#!/usr/bin/env python3
"""Offline, signal-only VCP entry assessment. No provider or broker calls."""

import argparse
import hashlib
import json
import re
import statistics
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Add scripts dir to path for the vendored shared calendar
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from _market_calendar import (
    CalendarDependencyMissingError,
    CalendarUnavailableError,
    previous_session_before,
    session_for_date,
)

VENUE = "XNYS"
# Longest closure between two XNYS sessions is a few days; 14 is a safe bound.
PREVIOUS_SESSION_SEARCH_DAYS = 14
STEP = timedelta(minutes=5)
NORMAL = timedelta(hours=6, minutes=30)
REFERENCE_COUNT = 20
ZERO = Decimal(0)


def timestamp(value, label):
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)", value
    ):
        raise ValueError(f"{label} must be an offset-aware ISO 8601 timestamp")
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def number(value):
    if type(value) not in (int, float, Decimal):
        raise ValueError("prices, volume and slippage must be JSON numbers")
    x = Decimal(str(value))
    if not x.is_finite() or abs(x) > Decimal("1e15"):
        raise ValueError("number is non-finite or out of range")
    return x


_HOURS = {}
_PREVIOUS = {}


def clear_calendar_cache():
    _HOURS.clear()
    _PREVIOUS.clear()


def _utc_hours(session):
    """UTC keeps the five-minute slot arithmetic free of wall-clock/DST ambiguity."""
    return (
        session.market_open.astimezone(timezone.utc),
        session.market_close.astimezone(timezone.utc),
    )


def session_hours(day):
    """Return (open, close) in UTC for an XNYS session date, or None if not a session."""
    if day not in _HOURS:
        session = session_for_date(VENUE, day)
        _HOURS[day] = None if session is None else _utc_hours(session)
    return _HOURS[day]


def require_session_hours(day):
    hours = session_hours(day)
    if hours is None:
        raise ValueError("session is not an XNYS trading session")
    return hours


def previous_session_date(day):
    """Last XNYS session strictly before `day`; also primes the hours cache."""
    if day not in _PREVIOUS:
        session = previous_session_before(VENUE, day, max_search_days=PREVIOUS_SESSION_SEARCH_DAYS)
        _HOURS[session.session_date] = _utc_hours(session)
        _PREVIOUS[day] = session.session_date
    return _PREVIOUS[day]


def session_grid(session):
    op, close = require_session_hours(session)
    return [op + i * STEP for i in range((close - op) // STEP)]


def validated_plan(packet):
    """Validate the snapshot header and frozen levels; return them as typed values."""
    if not isinstance(packet, dict) or packet.get("schema_version") != "1.0":
        raise ValueError("schema_version must be 1.0")
    sym, day, source = packet["symbol"], packet["session"], packet["source"]
    if not isinstance(sym, str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,11}", sym):
        raise ValueError("invalid symbol")
    if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError("session must be YYYY-MM-DD")
    date.fromisoformat(day)
    if not isinstance(source, str) or not source.strip() or len(source) > 128:
        raise ValueError("source must be a nonempty label up to 128 characters")
    pivot, stop, cap = (number(packet[k]) for k in ("pivot", "stop", "max_entry"))
    if not ZERO < stop < pivot < cap:
        raise ValueError("require 0 < stop < pivot < max_entry")
    if (cap - stop) / cap > Decimal(".08"):
        raise ValueError("max_entry to stop distance exceeds 8%")
    return sym, day, source, pivot, stop, cap


def reference_grids(previous):
    """Slot grids of the most recent REFERENCE_COUNT full sessions, newest first."""
    refs = []
    day_index = previous
    while len(refs) < REFERENCE_COUNT:
        ref_open, ref_close = require_session_hours(day_index)
        if ref_close - ref_open == NORMAL:
            refs.append(session_grid(day_index))
        if len(refs) < REFERENCE_COUNT:
            day_index = previous_session_date(day_index)
    return refs


def load_bars(rows, needed):
    """Parse the bars the decision needs; ignore everything else (e.g. extended hours)."""
    if not isinstance(rows, list):
        raise ValueError("bars must be a list")
    bars = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("bar must be an object")
        start = timestamp(row["start"], "bar start")
        if start not in needed:
            continue
        o, h, lo, c, v = values = tuple(
            number(row[k]) for k in ("open", "high", "low", "close", "volume")
        )
        if not (ZERO < lo <= min(o, c) <= max(o, c) <= h and v >= ZERO):
            raise ValueError("invalid OHLCV bar")
        if start in bars and bars[start] != values:
            raise ValueError("conflicting duplicate bar")
        bars[start] = values
    return bars


def reference_rvol(refs, bars, j, volume, reference_policy):
    """Return (rvol, None), or (None, reason) when the reference cannot be used."""
    required = (
        (t for ref in refs for t in ref)
        if reference_policy == "strict"
        else (ref[j] for ref in refs)
    )
    if any(t not in bars for t in required):
        return None, "REFERENCE_SESSION_INCOMPLETE"
    median = statistics.median(bars[reference[j]][4] for reference in refs)
    if median <= ZERO:
        return None, "REFERENCE_VOLUME_NONPOSITIVE"
    return volume / median, None


def after_signal(result, ctx, j, info):
    """Decide what a qualifying signal bar at slot j means in the selected mode."""
    grid, stamp, finish, bars = ctx["grid"], ctx["stamp"], ctx["finish"], ctx["bars"]
    if j + 1 == len(grid):
        return result("SKIP", "NO_NEXT_REGULAR_BAR", **info)
    next_start = grid[j + 1]
    if ctx["mode"] == "signal":
        if stamp >= next_start + STEP or stamp >= finish:
            return result("EXPIRED", "SIGNAL_WINDOW_ENDED", **info)
        return result("CONFIRMED", "CHECK_CURRENT_EXECUTABLE_PRICE_MANUALLY", **info)
    if next_start + STEP > stamp:
        return result("WAIT", "AWAITING_COMPLETED_NEXT_BAR_FOR_REPLAY", **info)
    if next_start not in bars:
        return result("DATA_INSUFFICIENT", "NEXT_BAR_MISSING", **info)
    raw_open = bars[next_start][0]
    modeled = raw_open * (1 + ctx["slip"])
    info.update(next_bar_start=next_start.isoformat(), next_open=float(raw_open))
    if raw_open <= ctx["pivot"] or modeled > ctx["cap"]:
        return result("SKIP", "NEXT_OPEN_OUTSIDE_BUY_RANGE", **info)
    return result(
        "REPLAY_ELIGIBLE",
        "MODELED_NEXT_OPEN_NOT_AN_ACTUAL_FILL",
        modeled_fill=float(modeled),
        **info,
    )


def evaluate(packet, mode="signal", slippage_bps=5, reference_policy="strict"):
    """Evaluate one symbol-session snapshot. Results are analytical, not orders."""
    if mode not in ("signal", "replay"):
        raise ValueError("unsupported mode")
    if reference_policy not in ("strict", "same_slot"):
        raise ValueError("unsupported reference policy")
    if reference_policy == "same_slot" and mode != "replay":
        # The relaxed policy is a research comparison only; never mix it into signals.
        raise ValueError("same_slot reference policy is accepted only with --mode replay")
    slip = number(slippage_bps) / 10000
    if not ZERO <= slip <= Decimal("0.05"):
        raise ValueError("slippage_bps must be between 0 and 500")
    sym, day, source, pivot, stop, cap = validated_plan(packet)
    day_date = date.fromisoformat(day)
    op, finish = require_session_hours(day_date)
    previous = previous_session_date(day_date)
    stamp, freeze = timestamp(packet["as_of"], "as_of"), timestamp(packet["frozen_at"], "frozen_at")
    if not require_session_hours(previous)[1] <= freeze < op:
        raise ValueError("frozen_at must be between prior close and session open")
    if stamp < freeze:
        raise ValueError("as_of precedes frozen_at")
    refs = reference_grids(previous)
    grid = session_grid(day_date)
    completed = [start for start in grid if start + STEP <= stamp]
    bars = load_bars(packet["bars"], set(completed).union(*refs))

    out = dict(
        schema_version="1.0",
        mode=mode,
        symbol=sym,
        session=day,
        as_of=stamp.isoformat(),
        source=source,
        pivot=float(pivot),
        stop=float(stop),
        max_entry=float(cap),
        risk_per_share_at_cap=float(cap - stop),
        order_submitted=False,
    )

    def result(status, reason, **fields):
        return dict(out, status=status, reason=reason, **fields)

    ctx = dict(
        grid=grid, stamp=stamp, finish=finish, bars=bars, mode=mode, slip=slip, pivot=pivot, cap=cap
    )
    prev_price = None
    for j, start in enumerate(completed):
        if start not in bars:
            return result(
                "DATA_INSUFFICIENT", "SESSION_SLOT_MISSING", first_missing_slot=start.isoformat()
            )
        o, h, lo, c, v = bars[start]
        if lo <= stop:
            return result("INVALIDATED", "STRUCTURAL_STOP_TOUCHED_BEFORE_CONFIRMATION")
        before = o if prev_price is None else prev_price
        prev_price = c
        if not (before <= pivot < c and h > lo and (c - lo) / (h - lo) >= Decimal(".60")):
            continue
        rvol, problem = reference_rvol(refs, bars, j, v, reference_policy)
        if problem:
            return result("DATA_INSUFFICIENT", problem)
        if rvol < Decimal("1.5"):
            continue
        info = dict(
            signal_start=start.isoformat(),
            signal_close_at=(start + STEP).isoformat(),
            rvol=float(rvol),
            reference_sessions=len(refs),
        )
        return after_signal(result, ctx, j, info)
    if stamp >= finish:
        return result("SKIP", "SESSION_ENDED_WITHOUT_CONFIRMATION")
    return result("WAIT", "NO_COMPLETED_QUALIFYING_CROSS")


def source_time(value, zone):
    if (
        zone
        and isinstance(value, str)
        and re.fullmatch(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d", value)
    ):
        local = datetime.fromisoformat(value)
        a = local.replace(tzinfo=ZoneInfo(zone), fold=0)
        if a.utcoffset() != a.replace(fold=1).utcoffset():
            raise ValueError("ambiguous or nonexistent screener local time")
        return a.astimezone(timezone.utc)
    return timestamp(
        value, "screener source timestamp; supply --screener-timezone for verified naive stamps"
    )


def bind_plan(packet, planner, screener, screener_timezone=None):
    """Use approved levels only; never load an order template into the result."""
    sym, day = packet["symbol"], packet["session"]
    if planner.get("schema_version") != "1.0":
        raise ValueError("unsupported planner schema")
    plans = [r for r in planner["actionable_orders"] if r["symbol"] == sym]
    if len(plans) != 1:
        raise ValueError("expected exactly one actionable plan for symbol")
    plan = plans[0]
    if (
        plan["decision_code"] != "ACTIONABLE_PREBREAKOUT"
        or plan["plan_valid_for_session"] != day
        or plan.get("execution_state") != "Pre-breakout"
    ):
        raise ValueError("plan is not approved for this session")
    generated = planner["generated_at"]
    scan_date = screener["metadata"]["generated_at"]
    scan_time = source_time(scan_date, screener_timezone)
    if scan_time != source_time(
        planner["input_metadata"]["screener_generated_at"], screener_timezone
    ):
        raise ValueError("screener provenance does not match planner")
    day_date = date.fromisoformat(day)
    session_open = require_session_hours(day_date)[0]
    prior = require_session_hours(previous_session_date(day_date))[1]
    if not prior <= scan_time <= timestamp(generated, "plan generated_at") < session_open:
        raise ValueError("screener and plan must be frozen in the pre-session window")
    matches = [r for r in screener["results"] if r["symbol"] == sym]
    if (
        len(matches) != 1
        or matches[0].get("valid_vcp") is not True
        or matches[0].get("execution_state") != "Pre-breakout"
    ):
        raise ValueError("expected one valid pre-breakout screener result")
    raw = matches[0]["vcp_pattern"]
    pivot = number(raw["pivot_price"])
    low = number(raw["contractions"][-1]["low_price"])
    levels, params = plan["trade_plan"], planner["parameters"]

    def rounded(x):
        return Decimal(str(round(x, 2 if x >= 1 else 4)))

    cap, stop = number(levels["worst_entry"]), number(levels["stop_loss_price"])
    expected = (
        rounded(float(pivot) * (1 + float(number(params["max_chase_pct"])) / 100)),
        rounded(float(low) * (1 - float(number(params["stop_buffer_pct"])) / 100)),
        rounded(float(pivot) * (1 + float(number(params["pivot_buffer_pct"])) / 100)),
    )
    if (cap, stop, number(levels["signal_entry"])) != expected:
        raise ValueError("planner levels do not agree with screener and parameters")
    return dict(packet, frozen_at=generated, pivot=pivot, stop=stop, max_entry=cap)


def evaluate_live(packet, now, clock=None):
    """Live alert decision. ``clock`` is re-read after evaluation so the 90-second
    freshness limit holds at decision time, not only when processing started."""
    if now.tzinfo is None:
        raise ValueError("live clock must be timezone-aware")
    observed = timestamp(packet["as_of"], "as_of")
    received = timestamp(packet["received_at"], "received_at")
    if not observed <= received <= now or now - observed > timedelta(seconds=90):
        return dict(
            status="STALE", reason="SNAPSHOT_TIME_INVALID_OR_TOO_OLD", order_submitted=False
        )
    out = evaluate(packet)
    if clock is not None:
        now = clock()
        if now.tzinfo is None:
            raise ValueError("live clock must be timezone-aware")
    if out["status"] == "CONFIRMED":
        close = timestamp(out["signal_close_at"], "signal_close_at")
        if now >= close + STEP:
            out.update(status="EXPIRED", reason="WALL_CLOCK_SIGNAL_WINDOW_ENDED")
        elif received - close > timedelta(seconds=90):
            out.update(status="STALE", reason="SIGNAL_DATA_ARRIVED_TOO_LATE")
        elif now - close > timedelta(seconds=90):
            out.update(status="STALE", reason="SIGNAL_AGE_EXCEEDS_90_SECONDS")
        else:
            key = ":".join(out[k] for k in ("symbol", "session", "signal_start"))
            out.update(status="ALERT_READY", alert_id=hashlib.sha256(key.encode()).hexdigest())
    out["mode"] = "live"
    return out


def claim_alert(out, state):
    if out["status"] != "ALERT_READY":
        return out
    state.mkdir(parents=True, exist_ok=True)
    try:
        with (state / out["alert_id"]).open("x", encoding="utf-8") as marker:
            marker.write(out["as_of"] + "\n")
    except FileExistsError:
        return dict(out, status="DUPLICATE", reason="ALERT_ALREADY_CLAIMED")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, help="Snapshot JSON path, or - for stdin")
    ap.add_argument("--mode", choices=("signal", "replay", "live"), default="signal")
    ap.add_argument("--reference-policy", choices=("strict", "same_slot"), default="strict")
    ap.add_argument("--planner", type=Path)
    ap.add_argument("--screener", type=Path)
    ap.add_argument(
        "--screener-timezone", help="Verified producer IANA timezone for naive screener metadata"
    )
    ap.add_argument("--state-dir", type=Path)
    ap.add_argument("--slippage-bps", type=Decimal, default=Decimal(5))
    ap.add_argument("--output", type=Path, help="Create a new JSON file; otherwise print to stdout")
    args = ap.parse_args(argv)
    try:
        payload = (
            sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
        )
        packet = json.loads(payload, parse_float=Decimal)
        if args.mode == "live":
            if (
                not all((args.planner, args.screener, args.state_dir))
                or args.reference_policy != "strict"
                or args.output
            ):
                raise ValueError(
                    "live requires --planner --screener --state-dir, strict references and stdout"
                )
            planner, screener = (
                json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
                for path in (args.planner, args.screener)
            )
            out = claim_alert(
                evaluate_live(
                    bind_plan(packet, planner, screener, args.screener_timezone),
                    datetime.now(timezone.utc),
                    clock=lambda: datetime.now(timezone.utc),
                ),
                args.state_dir,
            )
        else:
            out = evaluate(packet, args.mode, args.slippage_bps, args.reference_policy)
        text = json.dumps(out, indent=2, allow_nan=False) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(text)
        else:
            sys.stdout.write(text)
    except (
        ZoneInfoNotFoundError,
        ValueError,
        KeyError,
        TypeError,
        OSError,
        InvalidOperation,
        IndexError,
        AttributeError,
    ) as exc:
        print(json.dumps(dict(status="INVALID_INPUT", error=str(exc))), file=sys.stderr)
        return 2
    return 0


def run(argv=None):
    """Entry point mapping calendar failures to the repo's exit-code convention."""
    try:
        return main(argv)
    except CalendarDependencyMissingError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except CalendarUnavailableError as exc:
        print(json.dumps(dict(status="CALENDAR_UNAVAILABLE", error=str(exc))), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
