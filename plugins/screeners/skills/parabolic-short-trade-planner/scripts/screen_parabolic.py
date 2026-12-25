#!/usr/bin/env python3
"""Phase 1 entry point: parabolic short daily screener.

Pipeline:

1. Resolve the universe (S&P 500 by default; CSV override via
   ``--universe finviz-csv --universe-csv path/to/list.csv``).
2. Fetch the earnings calendar, then EOD history and company profiles
   for individual symbols.
3. Apply hard invalidation rules (mode-aware) before any scoring.
4. Score the survivors (5 factors → weighted composite → grade).
5. Evaluate state caps / warnings.
6. Emit JSON + Markdown into ``--output-dir`` (default ``reports/``).

A ``--dry-run`` mode reads a JSON fixture instead of FMP and produces the
same output, so the CLI can be smoke-tested without an API key.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import os
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

# Allow running as a script: scripts/ and scripts/calculators/ on sys.path.
SCRIPTS_DIR = Path(__file__).resolve().parent
CALCULATORS_DIR = SCRIPTS_DIR / "calculators"
for _p in (str(CALCULATORS_DIR), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from _market_calendar import count_sessions, previous_session_before  # noqa: E402
from _report_provenance import capture, documented  # noqa: E402
from bar_normalizer import normalize_bars, row_date, validated_history  # noqa: E402
from evaluation_coverage import (  # noqa: E402
    build_evaluation_coverage,
    validate_evaluation_coverage,
)
from invalidation_rules import check_invalidation  # noqa: E402
from parabolic_report_generator import (  # noqa: E402
    build_json_report,
    build_markdown_report,
    coverage_summary_lines,
    render_candidate,
)
from parabolic_score_calculator import calculate_component_scores  # noqa: E402
from parabolic_scorer import calculate_composite_score, grade_at_or_above  # noqa: E402
from state_caps import evaluate_state_caps  # noqa: E402

logger = logging.getLogger("parabolic_short.screen")

DEFAULT_TOP = 25
DEFAULT_LOOKBACK_DAYS = 60
DEFAULT_MIN_ROC_5D = {"safe_largecap": 30.0, "classic_qm": 100.0}
ET = ZoneInfo("America/New_York")
# FMP returns at most this many calendar rows and drops the oldest days (gh-672).
EARNINGS_CALENDAR_ROW_CAP = 4000

# Machine-readable zero-result reasons (Issue #969). One ZERO_RESULT_REASON=<code> line on
# stderr; an unknown code falls back to exit 1 (docs/dev/provider-contracts.md). The
# fail-closed codes are printed just before the existing SystemExit(message), which keeps
# exit status 1; the rest are decided from per-symbol outcomes after the report is written.
_ZERO_RESULT_REASONS = {
    "universe_unavailable": 1,
    "earnings_calendar_fetch_failed": 1,
    "earnings_calendar_malformed_rows": 1,
    "earnings_calendar_incomplete": 1,
    "max_api_calls_exhausted": 1,
    "price_fetch_failed_all": 1,
    "price_fetch_incomplete": 1,
    "universe_truncated_by_budget": 1,
    "insufficient_history": 1,
    "no_symbols_evaluated": 1,
    "all_rejected_by_thresholds": 0,
    "all_filtered_by_watch_grade": 0,
    "all_truncated_by_top": 0,
}


_COVERAGE_DEFAULT = object()
_EVALUATED_OUTCOMES = frozenset({"candidate", "rejected"})
_PRICE_FAILURE_REASONS = frozenset(
    {
        "provider_error",
        "plan_gated",
        "rate_limited",
        "missing_data",
        "invalid_data",
        "stale_price_data",
    }
)


def _is_evaluated_outcome(value: object) -> bool:
    return value is None or value in _EVALUATED_OUTCOMES


def _record_outcome(ledger: dict, symbol: str, value: object) -> None:
    """Record one symbol decision; evaluated results and first reasons win."""
    if not symbol:
        return
    if symbol not in ledger:
        ledger[symbol] = value
        return
    existing = ledger[symbol]
    if _is_evaluated_outcome(existing):
        return
    if _is_evaluated_outcome(value):
        ledger[symbol] = value


def _record_attempt(
    outcomes: dict[str, str],
    coverage_outcomes: dict | None,
    symbol: str,
    outcome: str,
    coverage_value: object = _COVERAGE_DEFAULT,
) -> None:
    _record_outcome(outcomes, symbol, outcome)
    if coverage_outcomes is None:
        return
    if coverage_value is _COVERAGE_DEFAULT:
        if outcome in _EVALUATED_OUTCOMES:
            coverage_value = None
        elif outcome == "not_attempted":
            coverage_value = "not_requested"
        else:
            coverage_value = outcome
    _record_outcome(coverage_outcomes, symbol, coverage_value)


def _emit_zero_result(reason: str) -> int:
    """Print the single machine-readable reason line to stderr; return its exit code."""
    print(f"ZERO_RESULT_REASON={reason}", file=sys.stderr)
    return _ZERO_RESULT_REASONS.get(reason, 1)


def _fail_closed(reason: str, message: str) -> SystemExit:
    """Print the reason line and return the SystemExit(message) the caller should raise."""
    _emit_zero_result(reason)
    return SystemExit(message)


def explain_empty_result(
    outcomes: dict[str, str], scored_before_watch: int, passed_grade: int = 0
) -> str:
    """Reason code for a run whose final candidate list is empty.

    Decided from per-symbol outcomes, not from intermediate lists: a symbol counts as
    evaluated only if a named criterion rejected it on usable data (outcome ``rejected``)
    or it reached scoring. Any symbol that was not evaluated (price fetch failed, never
    attempted because of --max-api-calls, too little history) makes the run a data
    failure, never a quiet day.
    """
    counts = Counter(outcomes.values())
    if counts["price_fetch_failed"] or any(counts[reason] for reason in _PRICE_FAILURE_REASONS):
        return "price_fetch_incomplete"
    if counts["not_attempted"]:
        return "universe_truncated_by_budget"
    if counts["insufficient_history"]:
        return "insufficient_history"
    if passed_grade:
        return "all_truncated_by_top"
    if scored_before_watch:
        return "all_filtered_by_watch_grade"
    if counts["rejected"]:
        return "all_rejected_by_thresholds"
    return "no_symbols_evaluated"


# ---------- CLI ----------


def _iso_date_arg(value: str) -> str:
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be YYYY-MM-DD") from exc
    if parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("must be zero-padded YYYY-MM-DD")
    return value


def _non_negative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return parsed


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Parabolic Short — daily screener (Phase 1)")
    p.add_argument("--mode", choices=["safe_largecap", "classic_qm"], default="safe_largecap")
    p.add_argument("--universe", default="sp500")
    p.add_argument("--universe-csv", help="CSV path when --universe finviz-csv")
    p.add_argument("--lookback-days", type=int, default=DEFAULT_LOOKBACK_DAYS)
    p.add_argument("--min-roc-5d", type=float, default=None)
    p.add_argument("--min-ma20-extension-pct", type=float, default=25.0)
    p.add_argument("--min-atr-extension", type=float, default=4.0)
    p.add_argument("--min-price", type=float, default=5.00)
    p.add_argument("--min-adv-usd", type=float, default=None)
    p.add_argument("--min-market-cap", type=float, default=None)
    p.add_argument("--max-market-cap", type=float, default=None)
    p.add_argument(
        "--exclude-earnings-within-days",
        type=_non_negative_int,
        default=2,
        help="Calendar days; hard-invalidates a candidate when next earnings is within this window (forward-looking).",
    )
    p.add_argument(
        "--earnings-catalyst-window-days",
        type=int,
        default=10,
        help="Trading days; emits recent_earnings_catalyst warning when last earnings is within this window (backward-looking; negative disables).",
    )
    p.add_argument("--top", type=int, default=DEFAULT_TOP)
    p.add_argument("--watch-min-grade", choices=["A", "B", "C", "D"], default="C")
    p.add_argument("--max-api-calls", type=int, default=800)
    p.add_argument("--api-key")
    p.add_argument("--output-dir", default="reports/")
    p.add_argument("--output-prefix", default="parabolic_short")
    p.add_argument("--as-of", type=_iso_date_arg, default=None, help="YYYY-MM-DD; default: today")
    p.add_argument("--dry-run", action="store_true", help="Read --fixture instead of FMP")
    p.add_argument("--fixture", help="JSON fixture path (used with --dry-run)")
    p.add_argument("--verbose", action="store_true")
    return p


# ---------- Earnings helpers ----------


def _count_trading_days(start: date, end: date) -> int:
    """Count XNYS sessions, exclusive of ``start``, inclusive of ``end``.

    Returns 0 when ``start == end`` and a negative number when
    ``end < start``.
    """
    if end < start:
        return -((start - end).days)
    return count_sessions(
        "XNYS",
        start,
        end,
        include_start=False,
        include_end=True,
    )


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_positive_number(value: object) -> bool:
    return _is_number(value) and value > 0


def _has_usable_inputs(bars: list[dict]) -> bool:
    """Check the chronological bars that scoring reads.

    High, low and close feed the moving averages, ATR and 52-week high. Open and
    volume are only read for the latest 21 sessions, so older gaps do not matter.
    """
    return all(
        _is_positive_number(bar.get(k)) for bar in bars for k in ("high", "low", "close")
    ) and all(
        _is_positive_number(bar.get("open"))
        and _is_number(bar.get("volume"))
        and bar["volume"] >= 0
        for bar in bars[-21:]
    )


def _bars_on_or_before(bars_recent_first: list[dict], as_of_date: date) -> list[dict]:
    """Filter provider or fixture bars at the consumer boundary."""
    filtered: list[dict] = []
    for bar in bars_recent_first:
        if not isinstance(bar, dict):
            continue
        try:
            bar_date = date.fromisoformat(str(bar.get("date", ""))[:10])
        except (TypeError, ValueError):
            continue
        if bar_date <= as_of_date:
            filtered.append(bar)
    return filtered


def _resolve_market_data_as_of(bars_recent_first: list[dict]) -> str | None:
    """Return YYYY-MM-DD of the latest bar, or None if no bar has a usable date."""
    days = (row_date(bar.get("date")) for bar in bars_recent_first)
    return max((day for day in days if day), default=None)


def _index_earnings_events(events: list[dict]) -> dict[str, list[dict]]:
    """Group an FMP earnings_calendar response by symbol.

    Defensive parser: skips rows missing ``symbol`` or ``date``,
    uppercases the symbol, and skips rows with unparsable ISO dates.
    FMP shapes vary by endpoint version (``symbol`` vs ``ticker``,
    ``date`` vs ``fiscalDateEnding``) — accept either.

    Returns ``{symbol: [{"date": "YYYY-MM-DD", "raw": original_event}, ...]}``
    sorted ascending by date.
    """
    by_symbol: dict[str, list[dict]] = {}
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        sym_raw = ev.get("symbol") or ev.get("ticker")
        date_raw = ev.get("date") or ev.get("fiscalDateEnding")
        if not sym_raw or not date_raw:
            continue
        try:
            ev_date = datetime.fromisoformat(str(date_raw)[:10]).date()
        except (TypeError, ValueError):
            continue
        sym = str(sym_raw).upper()
        by_symbol.setdefault(sym, []).append({"date": ev_date.isoformat(), "raw": ev})
    for sym in by_symbol:
        by_symbol[sym].sort(key=lambda e: e["date"])
    return by_symbol


def _count_malformed_earnings_rows(events: list) -> int:
    """Count calendar rows ``_index_earnings_events`` would silently drop.

    A row is usable only when it is a dict with a symbol (``symbol`` or
    ``ticker``) and an ISO date (``date`` or ``fiscalDateEnding``).
    """
    malformed = 0
    for ev in events:
        if not isinstance(ev, dict):
            malformed += 1
            continue
        sym_raw = ev.get("symbol") or ev.get("ticker")
        date_raw = ev.get("date") or ev.get("fiscalDateEnding")
        if not sym_raw or not date_raw:
            malformed += 1
            continue
        try:
            datetime.fromisoformat(str(date_raw)[:10])
        except (TypeError, ValueError):
            malformed += 1
    return malformed


def _compute_earnings_metadata(
    events_for_symbol: list[dict],
    market_data_as_of: date,
) -> dict:
    """Compute earnings metadata for one symbol relative to a reference date.

    ``trading_days_since_earnings`` is in **XNYS sessions**, used
    for the soft ``recent_earnings_catalyst`` warning.

    ``earnings_within_days`` is in **calendar days** to the next earnings
    event, used for the hard forward-looking blackout in
    ``invalidation_rules.check_invalidation``. Calendar days match the
    legacy semantic of ``earnings_blackout_days``.
    """
    last_date: date | None = None
    next_date: date | None = None
    for ev in events_for_symbol or []:
        try:
            ev_date = datetime.fromisoformat(ev["date"]).date()
        except (KeyError, TypeError, ValueError):
            continue
        if ev_date <= market_data_as_of:
            if last_date is None or ev_date > last_date:
                last_date = ev_date
        else:
            if next_date is None or ev_date < next_date:
                next_date = ev_date
    tdse: int | None = None
    if last_date is not None:
        tdse = _count_trading_days(last_date, market_data_as_of)
    cal_days_to_next: int | None = None
    if next_date is not None:
        cal_days_to_next = (next_date - market_data_as_of).days
    return {
        "last_earnings_date": last_date.isoformat() if last_date else None,
        "next_earnings_date": next_date.isoformat() if next_date else None,
        "trading_days_since_earnings": tdse,
        "earnings_within_days": cal_days_to_next,
    }


# ---------- Pipeline ----------


def screen_one_candidate(
    *,
    ticker: str,
    bars_recent_first: list[dict],
    quote: dict,
    profile: dict,
    earnings_meta: dict | None = None,
    market_data_as_of: str | None = None,
    mode: str,
    args: argparse.Namespace,
    outcomes: dict[str, str] | None = None,
    coverage_outcomes: dict | None = None,
    profile_failure_reason: str | None = None,
) -> dict | None:
    """Run the full pipeline on one symbol. Returns the rendered candidate
    dict (schema v1.0), or ``None`` if the symbol fails invalidation or
    scoring.

    ``earnings_meta`` carries the four earnings fields produced by
    :func:`_compute_earnings_metadata` (``last_earnings_date``,
    ``next_earnings_date``, ``trading_days_since_earnings``,
    ``earnings_within_days``). ``earnings_within_days`` (calendar days to
    the next earnings event) feeds the hard blackout in
    :func:`check_invalidation`; ``trading_days_since_earnings`` (trading
    days since the last earnings event) drives the soft
    ``recent_earnings_catalyst`` warning.

    ``market_data_as_of`` is YYYY-MM-DD of the latest bar; surfaced in the
    rendered candidate for downstream callers.

    ``outcomes`` (optional) records why a symbol returned ``None``: ``insufficient_history``
    when it could not be evaluated, ``rejected`` when a named criterion rejected it on
    usable data. Used only for zero-result accounting.
    """
    outcomes = outcomes if outcomes is not None else {}
    bars = normalize_bars(bars_recent_first, output_order="chronological")
    if len(bars) < 21:  # need at least 20 bars for MA / ATR / range expansion
        logger.debug("Rejected %s: insufficient_history (%d bars; need >=21)", ticker, len(bars))
        _record_attempt(outcomes, coverage_outcomes, ticker, "insufficient_history")
        return None

    if not _has_usable_inputs(bars):
        logger.debug("Rejected %s: missing or unusable price or volume in history", ticker)
        _record_attempt(outcomes, coverage_outcomes, ticker, "invalid_data")
        return None

    closes = [b["close"] for b in bars]
    opens = [b["open"] for b in bars]
    highs = [b["high"] for b in bars]
    lows = [b["low"] for b in bars]
    volumes = [b["volume"] for b in bars]

    # Hard invalidation first — a single FMP profile fetch tells us most of
    # what we need; cheap to evaluate before any scoring math.
    market_cap = profile.get("mktCap") if profile else None
    if not _is_positive_number(market_cap):
        # The market-cap floor cannot be checked without it.
        market_cap = None
        profile_failure_reason = profile_failure_reason or "missing_data"
    days_listed = profile.get("days_listed_actual") if profile else None
    earnings_within_days = earnings_meta.get("earnings_within_days") if earnings_meta else None
    candidate_for_invalidation = {
        "ticker": ticker,
        "close": closes[-1],
        "market_cap_usd": market_cap,
        "adv_20d_usd": None,  # filled in below if liquidity passes
        "days_listed": days_listed,
        "earnings_within_days": earnings_within_days,
        "catalyst_blackout": False,
    }

    component_payload = calculate_component_scores(
        closes=closes, opens=opens, highs=highs, lows=lows, volumes=volumes
    )
    raw_metrics = component_payload["raw_metrics"]
    candidate_for_invalidation["adv_20d_usd"] = raw_metrics.get("adv_20d_usd")

    # Plumb the CLI override into the invalidation rules so a non-default
    # --exclude-earnings-within-days is actually honored by the hard
    # blackout (the mode-default would otherwise stay at 2 calendar days).
    invalidation = check_invalidation(
        candidate_for_invalidation,
        mode=mode,
        override={"earnings_blackout_days": args.exclude_earnings_within_days},
    )
    if invalidation["is_invalid"]:
        logger.debug("Rejected %s: invalidation (%s)", ticker, ", ".join(invalidation["reasons"]))
        _record_attempt(outcomes, coverage_outcomes, ticker, "rejected")
        return None

    # Threshold gates from CLI (these are softer than invalidation — they
    # filter watchlist size, not safety). Log per-ticker at DEBUG so
    # `--verbose` runs surface the smoke-runbook Tier-1 PASS evidence
    # ("--verbose documents at least one rejection reason").
    min_roc_5d = args.min_roc_5d if args.min_roc_5d is not None else DEFAULT_MIN_ROC_5D[mode]
    return_5d = raw_metrics.get("return_5d_pct") or 0
    if return_5d < min_roc_5d:
        logger.debug(
            "Rejected %s: min_roc_5d threshold not met (got %.2f%%, need >=%.2f%%)",
            ticker,
            return_5d,
            min_roc_5d,
        )
        _record_attempt(outcomes, coverage_outcomes, ticker, "rejected")
        return None
    ext_pct = raw_metrics.get("ext_20dma_pct") or 0
    if ext_pct < args.min_ma20_extension_pct:
        logger.debug(
            "Rejected %s: min_ma20_extension_pct threshold not met (got %.2f%%, need >=%.2f%%)",
            ticker,
            ext_pct,
            args.min_ma20_extension_pct,
        )
        _record_attempt(outcomes, coverage_outcomes, ticker, "rejected")
        return None
    ext_atr = raw_metrics.get("ext_20dma_atr")
    if ext_atr is None or ext_atr < args.min_atr_extension:
        # ATR undefined = the symbol could not be evaluated; below the floor = rejected.
        _record_attempt(
            outcomes,
            coverage_outcomes,
            ticker,
            "insufficient_history" if ext_atr is None else "rejected",
        )
        logger.debug(
            "Rejected %s: min_atr_extension threshold not met (got %s, need >=%.2f)",
            ticker,
            f"{ext_atr:.2f}" if ext_atr is not None else "None",
            args.min_atr_extension,
        )
        return None

    _record_attempt(
        outcomes,
        coverage_outcomes,
        ticker,
        "candidate",
        coverage_value=profile_failure_reason if profile_failure_reason else None,
    )
    composite = calculate_composite_score(component_payload["components"])

    state = evaluate_state_caps(
        {
            "close": closes[-1],
            "session_high": highs[-1],
            "session_low": lows[-1],
            "is_at_52w_high_recently": (closes[-1] >= max(highs[-min(252, len(highs)) :]) * 0.999),
            "volume_ratio_20d": raw_metrics.get("volume_ratio_20d"),
            "premarket_gap_pct": None,
        }
    )

    # Soft warning: last earnings within the catalyst window. Routes through
    # the existing warnings list so Phase 2 (manual_reasons.py) treats it as
    # an advisory manual reason — Phase 2 still allows trading without
    # forcing trade_allowed_without_manual=False.
    tdse = earnings_meta.get("trading_days_since_earnings") if earnings_meta else None
    if tdse is not None and tdse <= args.earnings_catalyst_window_days:
        if "recent_earnings_catalyst" not in state["warnings"]:
            state["warnings"].append("recent_earnings_catalyst")

    key_levels = {
        "dma_10": raw_metrics.get("dma_10"),
        "dma_20": raw_metrics.get("dma_20"),
        "dma_50": raw_metrics.get("dma_50"),
        "prior_close": closes[-1],
        "prior_close_source": "fmp_historical_eod",
        "session_high": highs[-1],
        "session_low": lows[-1],
    }

    candidate = render_candidate(
        ticker=ticker,
        composite_result=composite,
        component_scores_raw=component_payload["components"],
        raw_metrics=raw_metrics,
        state_caps=state["state_caps"],
        warnings=state["warnings"],
        key_levels=key_levels,
        invalidation_checks_passed=True,
        earnings_meta=earnings_meta,
        earnings_blackout_days=args.exclude_earnings_within_days,
        market_data_as_of=market_data_as_of,
        market_cap_usd=market_cap,
    )
    if profile_failure_reason:
        candidate["evaluation_unavailable"] = {"profile": profile_failure_reason}
    return candidate


def run_dry_run(
    fixture_path: str,
    args: argparse.Namespace,
    run_date: str | None = None,
    outcomes: dict[str, str] | None = None,
    coverage_outcomes: dict | None = None,
) -> list[dict]:
    """Run the pipeline against an in-memory fixture JSON.

    Fixture shape (all earnings/market_data fields are optional)::

        {"symbols": [{"ticker": "...", "bars": [...recent-first OHLCV...],
                      "quote": {...}, "profile": {...},
                      "earnings_within_days": int|null,
                      "last_earnings_date": "YYYY-MM-DD"|null,
                      "next_earnings_date": "YYYY-MM-DD"|null,
                      "trading_days_since_earnings": int|null,
                      "market_data_as_of": "YYYY-MM-DD"|null}, ...]}

    Precedence for ``trading_days_since_earnings``:

    1. If the fixture provides an explicit value, use it as-is.
    2. Otherwise, compute it from ``last_earnings_date`` and
       ``market_data_as_of`` (or the latest bar date) when both are known.
    3. Otherwise, leave as ``None``.

    ``market_data_as_of`` defaults to the latest bar's date when not
    supplied by the fixture.
    """
    with open(fixture_path, encoding="utf-8") as fh:
        fixture = json.load(fh)
    out: list[dict] = []
    outcomes = outcomes if outcomes is not None else {}
    ceiling = date.fromisoformat(run_date) if run_date is not None else None
    for sym in fixture["symbols"]:
        ticker = sym.get("ticker")
        if not ticker:
            continue
        bars = validated_history(sym["bars"])
        if bars is None:
            _record_attempt(outcomes, coverage_outcomes, ticker, "invalid_data")
            continue
        if ceiling is not None:
            bars = _bars_on_or_before(bars, ceiling)
            if not bars:
                _record_attempt(outcomes, coverage_outcomes, ticker, "insufficient_history")
                continue
        market_data_as_of = sym.get("market_data_as_of") or _resolve_market_data_as_of(bars)
        if ceiling is not None and market_data_as_of:
            explicit_date = date.fromisoformat(market_data_as_of)
            if explicit_date > ceiling:
                raise ValueError(
                    f"fixture market_data_as_of {market_data_as_of} exceeds --as-of {run_date}"
                )
        # Build earnings_meta from explicit fixture fields, falling back to
        # computed values where possible.
        last_iso = sym.get("last_earnings_date")
        next_iso = sym.get("next_earnings_date")
        explicit_tdse = sym.get("trading_days_since_earnings")
        explicit_within = sym.get("earnings_within_days")
        tdse = explicit_tdse
        if tdse is None and last_iso and market_data_as_of:
            try:
                tdse = _count_trading_days(
                    datetime.fromisoformat(last_iso).date(),
                    datetime.fromisoformat(market_data_as_of).date(),
                )
            except ValueError:
                tdse = None
        within = explicit_within
        if within is None and next_iso and market_data_as_of:
            try:
                within = (
                    datetime.fromisoformat(next_iso).date()
                    - datetime.fromisoformat(market_data_as_of).date()
                ).days
            except ValueError:
                within = None
        earnings_meta = {
            "last_earnings_date": last_iso,
            "next_earnings_date": next_iso,
            "trading_days_since_earnings": tdse,
            "earnings_within_days": within,
        }
        profile_raw = sym.get("profile")
        profile_failure_reason = _profile_failure_reason(profile_raw, missing_none="missing_data")
        c = screen_one_candidate(
            ticker=ticker,
            bars_recent_first=bars,
            quote=sym.get("quote", {}),
            profile=profile_raw if isinstance(profile_raw, dict) else {},
            earnings_meta=earnings_meta,
            market_data_as_of=market_data_as_of,
            mode=args.mode,
            args=args,
            outcomes=outcomes,
            coverage_outcomes=coverage_outcomes,
            profile_failure_reason=profile_failure_reason,
        )
        if c is not None:
            out.append(c)
    return out


def _fetch_earnings_calendar(client, start: date, end: date, max_api_calls: int) -> list:
    """Fetch the whole calendar window, or raise ``SystemExit``.

    A response at the provider's row cap has lost its oldest days, so its range
    is split and fetched again. No market-wide window of two weeks or more is
    empty, so an empty result means missing data, not a quiet calendar.
    """
    suffix = "; the earnings-blackout exclusion cannot be applied, so no report was written"
    events: list = []
    pending = [(start, end)]
    while pending:
        first, last = pending.pop()
        if client.api_calls_made >= max_api_calls:
            raise _fail_closed(
                "max_api_calls_exhausted",
                "ERROR: --max-api-calls budget was exhausted before the earnings "
                "calendar was complete" + suffix,
            )
        rows = client.get_earnings_calendar(first.isoformat(), last.isoformat())
        # None is a failed request; a non-list 200 body (e.g. an FMP error dict)
        # is equally unusable.
        if not isinstance(rows, list):
            raise _fail_closed(
                "earnings_calendar_fetch_failed",
                "ERROR: earnings calendar fetch failed" + suffix,
            )
        if len(rows) < EARNINGS_CALENDAR_ROW_CAP:
            events.extend(rows)
            continue
        if first == last:
            raise _fail_closed(
                "earnings_calendar_incomplete",
                f"ERROR: earnings calendar for {first} is truncated at the provider row cap"
                + suffix,
            )
        # Retain rows already returned so a later empty half cannot drop them.
        events.extend(rows)
        middle = first + (last - first) // 2
        pending += [(middle + timedelta(days=1), last), (first, middle)]
    if not events:
        raise _fail_closed(
            "earnings_calendar_incomplete",
            f"ERROR: earnings calendar is empty for {start} to {end}" + suffix,
        )
    return events


def run_live(
    args: argparse.Namespace,
    run_date: str,
    data_quality: dict | None = None,
    outcomes: dict[str, str] | None = None,
    coverage_outcomes: dict | None = None,
) -> list[dict]:
    """Pull universe + per-symbol data from FMP and run the pipeline.

    ``run_date`` (YYYY-MM-DD, normally ``args.as_of`` or today) centers
    the bulk earnings-calendar fetch window. Per-symbol
    ``market_data_as_of`` is then derived from each symbol's latest bar.

    Provider failures fail closed: an empty or failed universe fetch, a
    failed, empty or truncated earnings calendar (which would silently
    disable the earnings-blackout exclusion) or a run in which every price
    fetch failed or returned a malformed or stale history
    raises ``SystemExit`` before any report is written. Partial per-symbol
    price failures are recorded in ``data_quality`` when a dict is passed.
    """
    from fmp_client import FMPClient  # local import: only needed in live mode

    api_key = args.api_key or os.getenv("FMP_API_KEY")
    if not api_key:
        raise SystemExit("FMP_API_KEY is required (env or --api-key) unless --dry-run is used")
    client = FMPClient(api_key=api_key)
    outcomes = outcomes if outcomes is not None else {}

    symbols = _resolve_universe(args, client)
    if not symbols:
        raise _fail_closed(
            "universe_unavailable",
            "ERROR: universe fetch returned no symbols (provider failure or empty "
            "universe); refusing to write an empty screen" + _plan_restriction_hint(client),
        )
    logger.info("Universe size: %d", len(symbols))

    # The bulk earnings calendar covers the catalyst window backward
    # and the blackout window forward. The +7 calendar-day buffer absorbs
    # weekends/holidays at the window edges so per-symbol
    # market_data_as_of values that drift slightly from run_date still
    # land inside the fetched range.
    catalyst_window = args.earnings_catalyst_window_days
    exclude_window = args.exclude_earnings_within_days
    center = date.fromisoformat(run_date)
    from_date = center - timedelta(days=max(catalyst_window, 0) + 7)
    to_date = center + timedelta(days=exclude_window + 7)
    raw_events = _fetch_earnings_calendar(client, from_date, to_date, args.max_api_calls)
    malformed = _count_malformed_earnings_rows(raw_events)
    if malformed:
        # A dropped row would leave that symbol with no known earnings date and
        # silently bypass the blackout exclusion.
        raise _fail_closed(
            "earnings_calendar_malformed_rows",
            f"ERROR: earnings calendar has {malformed} unparsable row(s); the "
            "earnings-blackout exclusion cannot be applied, so no report was written",
        )
    earnings_by_symbol = _index_earnings_events(raw_events)

    out: list[dict] = []
    attempted = 0
    price_fetch_failures: list[str] = []
    stale_symbols: list[dict[str, str]] = []
    oldest_fresh_bar = previous_session_before("XNYS", center).session_date
    for sym in symbols:
        if client.api_calls_made >= args.max_api_calls:
            logger.warning("Hit max-api-calls budget at %d", client.api_calls_made)
            break
        attempted += 1
        bars_payload = client.get_historical_prices(sym, days=args.lookback_days)
        rate_limited = bool(getattr(client, "rate_limit_reached", False))
        last_error = getattr(client, "_last_error", None)
        bars_recent_first, reason = _usable_history(
            bars_payload, center, rate_limited=rate_limited, last_error=last_error
        )
        market_data_as_of = _resolve_market_data_as_of(bars_recent_first)
        if market_data_as_of and market_data_as_of < oldest_fresh_bar.isoformat():
            reason = "stale_price_data"
            stale_symbols.append({"symbol": sym, "latest_bar": market_data_as_of})
        # An empty, malformed or stale history is a fetch failure, not an evaluated symbol.
        if reason:
            logger.warning("No usable %s bars for --as-of %s: %s", sym, run_date, reason)
            price_fetch_failures.append(sym)
            _record_attempt(outcomes, coverage_outcomes, sym, reason)
            continue
        profile_raw = client.get_company_profile(sym)
        profile_failure_reason = _profile_failure_reason(profile_raw, client=client)
        profile = profile_raw if isinstance(profile_raw, dict) else {}
        earnings_meta = _compute_earnings_metadata(
            earnings_by_symbol.get(sym.upper(), []),
            date.fromisoformat(market_data_as_of),
        )
        c = screen_one_candidate(
            ticker=sym,
            bars_recent_first=bars_recent_first,
            quote={},
            profile=profile,
            earnings_meta=earnings_meta,
            market_data_as_of=market_data_as_of,
            mode=args.mode,
            args=args,
            outcomes=outcomes,
            coverage_outcomes=coverage_outcomes,
            profile_failure_reason=profile_failure_reason,
        )
        if c is not None:
            out.append(c)

    if attempted == 0:
        raise _fail_closed(
            "max_api_calls_exhausted",
            "ERROR: --max-api-calls budget was exhausted before any price fetch; "
            "refusing to write an empty screen",
        )
    if len(price_fetch_failures) == attempted:
        raise _fail_closed(
            "price_fetch_failed_all",
            f"ERROR: price history fetch failed for all {attempted} attempted "
            f"symbols ({len(stale_symbols)} stale); refusing to write an empty screen"
            + _plan_restriction_hint(client),
        )
    for sym in symbols:  # never reached because of the --max-api-calls break
        _record_attempt(outcomes, coverage_outcomes, sym, "not_attempted")
    if price_fetch_failures:
        logger.warning(
            "Price history unavailable for %d of %d attempted symbols",
            len(price_fetch_failures),
            attempted,
        )
    if data_quality is not None:
        data_quality.update(
            {
                "universe_size": len(symbols),
                "symbols_attempted": attempted,
                "symbols_evaluated": attempted - len(price_fetch_failures),
                "price_fetch_failures": price_fetch_failures,
                "stale_symbols": stale_symbols,
            }
        )
    return out


_PLAN_MARKERS = (
    "subscription",
    "legacy endpoint",
    "restricted endpoint",
    "premium query",
    "not available under your current",
)


def _is_plan_restriction(error: str | None) -> bool:
    """HTTP 402, or a 403 whose body carries an entitlement marker (not a bad key or WAF)."""
    text = (error or "").lower()
    if text.startswith("http 402"):
        return True
    return text.startswith("http 403") and any(m in text for m in _PLAN_MARKERS)


def _plan_restriction_hint(client) -> str:
    """Name an FMP plan restriction (HTTP 402/403) when it was the last failure."""
    last_error = str(getattr(client, "_last_error", None) or "")
    if _is_plan_restriction(last_error):
        return (
            ". The last FMP request was refused with HTTP 402/403: this is a plan "
            "restriction, not an empty market result. See docs/en/getting-started.md#fmp-plans"
        )
    if last_error.startswith("HTTP 403"):
        return ". The last FMP request was refused with HTTP 403; check the API key and plan"
    return ""


def _classify_price_failure(
    payload: object,
    historical: object,
    *,
    rate_limited: bool,
    last_error: object,
) -> str:
    """Classify an unusable live price-history fetch for coverage reasons."""
    if rate_limited:
        return "rate_limited"
    if _is_plan_restriction(str(last_error or "")):
        return "plan_gated"
    if payload is None:
        return "provider_error"
    if payload == [] or payload == {}:
        return "missing_data"
    if not isinstance(payload, dict):
        return "invalid_data"
    if "historical" not in payload or not isinstance(historical, list):
        return "invalid_data"
    return "missing_data"  # empty, or every bar is after the as-of date


def _usable_history(
    payload: object,
    center: date,
    *,
    rate_limited: bool,
    last_error: object,
) -> tuple[list[dict], str | None]:
    """Return the bars on or before ``center``, or ``([], reason)``."""
    historical = payload.get("historical") if isinstance(payload, dict) else None
    if isinstance(historical, list):
        rows = validated_history(historical)
        if rows is None:
            return [], "invalid_data"
        bars = _bars_on_or_before(rows, center)
        if bars:
            return bars, None
    reason = _classify_price_failure(
        payload, historical, rate_limited=rate_limited, last_error=last_error
    )
    return [], reason


def _profile_failure_reason(
    profile_raw: object,
    client=None,
    *,
    missing_none: str = "provider_error",
) -> str | None:
    """Return the coverage reason when profile evidence is unusable, else None."""
    if isinstance(profile_raw, dict) and profile_raw:
        return None
    if client is not None:
        if getattr(client, "rate_limit_reached", False):
            return "rate_limited"
        if _is_plan_restriction(str(getattr(client, "_last_error", None) or "")):
            return "plan_gated"
    if profile_raw is None:
        return missing_none
    if profile_raw == {} or profile_raw == []:
        return "missing_data"
    return "invalid_data"


def _resolve_universe(args: argparse.Namespace, client) -> list[str]:
    if args.universe == "sp500":
        rows = client.get_sp500_constituents() or []
        return [r["symbol"] for r in rows if r.get("symbol")]
    if args.universe == "finviz-csv":
        if not args.universe_csv:
            raise SystemExit("--universe finviz-csv requires --universe-csv")
        with open(args.universe_csv, encoding="utf-8") as fh:
            return [
                name for line in fh if line.strip() for name in [line.strip().split(",")[0]] if name
            ]
    raise SystemExit(f"--universe {args.universe!r} not implemented in MVP")


# ---------- Output ----------


def write_outputs(report: dict, output_dir: str, prefix: str, as_of: str) -> tuple[Path, Path]:
    odir = Path(output_dir)
    odir.mkdir(parents=True, exist_ok=True)
    json_path = odir / f"{prefix}_{as_of}.json"
    md_path = odir / f"{prefix}_{as_of}.md"
    with json_path.open("w", encoding="utf-8") as fh:
        json.dump(documented(report), fh, indent=2, ensure_ascii=False)
    md_path.write_text(build_markdown_report(report), encoding="utf-8")
    return json_path, md_path


# ---------- Main ----------


@capture
def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s %(message)s",
    )
    # Quiet HTTP-library noise so per-ticker rejection logs are
    # visible under --verbose. Without this, urllib3.connectionpool
    # DEBUG lines bury the application-level rejection messages the
    # smoke runbook's Tier 1 PASS criterion looks for.
    for noisy in ("urllib3", "urllib3.connectionpool"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    live_date = datetime.now(ET).date()
    as_of = args.as_of or live_date.isoformat()

    if not args.dry_run and args.as_of is not None and date.fromisoformat(as_of) != live_date:
        print(
            "ERROR: historical --as-of is supported only with --dry-run fixture data; "
            "the live universe and profile endpoints are not point-in-time",
            file=sys.stderr,
        )
        return 2

    data_quality: dict | None = None
    outcomes: dict[str, str] = {}
    coverage_outcomes: dict = {}
    if args.dry_run:
        if not args.fixture:
            raise SystemExit("--dry-run requires --fixture <path>")
        try:
            candidates = run_dry_run(
                args.fixture,
                args,
                run_date=as_of,
                outcomes=outcomes,
                coverage_outcomes=coverage_outcomes,
            )
        except (TypeError, ValueError) as exc:
            raise SystemExit(f"Invalid dry-run data: {exc}") from exc
        data_source = "fixture"
    else:
        data_quality = {}
        candidates = run_live(
            args,
            run_date=as_of,
            data_quality=data_quality,
            outcomes=outcomes,
            coverage_outcomes=coverage_outcomes,
        )
        data_source = "FMP"

    # Apply --watch-min-grade and --top after scoring/grading.
    scored_before_watch = len(candidates)
    candidates = [c for c in candidates if grade_at_or_above(c["rank"], args.watch_min_grade)]
    passed_grade = len(candidates)
    candidates.sort(key=lambda c: -c["score"])
    candidates = candidates[: args.top]

    evaluation_coverage = build_evaluation_coverage(coverage_outcomes)
    coverage_errors = validate_evaluation_coverage(evaluation_coverage)
    if coverage_errors:
        raise SystemExit("ERROR: invalid evaluation coverage: " + "; ".join(coverage_errors))
    report = build_json_report(
        candidates=candidates,
        mode=args.mode,
        universe=args.universe,
        as_of=as_of,
        run_date=as_of,
        data_source=data_source,
        evaluation_coverage=evaluation_coverage,
    )
    if data_quality is not None:
        # Additive, live-only key: lets readers tell "no setups" from a
        # degraded run in which some symbols could not be fetched.
        report["data_quality"] = data_quality
    json_path, md_path = write_outputs(report, args.output_dir, args.output_prefix, as_of)
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")
    for line in coverage_summary_lines(evaluation_coverage):
        print(f"  {line}")
    if not candidates and evaluation_coverage["verdict"] != "complete":
        print("Result undetermined: incomplete evaluation coverage.")
    if not candidates:
        return _emit_zero_result(explain_empty_result(outcomes, scored_before_watch, passed_grade))
    return 0


if __name__ == "__main__":
    from _market_calendar import CalendarDependencyMissingError

    try:
        raise SystemExit(main())
    except CalendarDependencyMissingError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
