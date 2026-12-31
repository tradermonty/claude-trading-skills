"""Research-only comparison of benchmark-led increases and strategy-led cuts."""

from __future__ import annotations

import csv
import math
import re
from argparse import Namespace
from datetime import datetime

import csv_input
import report as rpt
import vol_target_core as core
from vol_target_core import SizingError

# The caller provides a calendar timestamp. Never infer it from a future price or NAV row.
_OPEN = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:[0-5]\d)")


def _validate_open(value: str, cutoff: str) -> None:
    if not _OPEN.fullmatch(value):
        raise SizingError("--next-open must be an ISO timestamp with a UTC offset or Z")
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise SizingError("Invalid --next-open timestamp") from None
    if timestamp.date().isoformat() <= cutoff:
        raise SizingError("--next-open must be on a session after --as-of")


def _read_series(path: str, column: str, cutoff: str):
    try:
        dates, levels, provenance = csv_input.read_single_csv(
            path, "date", column, cutoff, strict=True
        )
    except csv.Error as exc:
        raise SizingError(f"Invalid {column} CSV: {exc}") from None
    if dates[-1] != cutoff:
        raise SizingError(f"Stale {column} series ends on {dates[-1]}, expected {cutoff}")
    return dates, levels, provenance


def _candidate(
    dates: list[str], levels: list[float], lookback: int, target_vol: float, args: Namespace
) -> dict:
    # Each baseline starts from the same recorded weight, without a replay or multipliers.
    params = core.SingleParams(
        lookback=lookback,
        target_vol=target_vol,
        periods_per_year=args.periods_per_year,
        cap=args.cap,
        band=args.band,
        band_mode="posted-target",
        posted_target=args.prior_weight,
        max_gap_days=args.max_gap_days,
    )
    try:
        result = core.compute_single(dates[-lookback - 1 :], levels[-lookback - 1 :], params)
    except ArithmeticError as exc:
        raise SizingError("Cannot compute finite volatility and weight from these levels") from exc
    vol = result["volatility"]
    target = result["target"]
    if not all(
        math.isfinite(v) and v > 0 for v in (vol["realized_annualized"], target["raw_uncapped"])
    ):
        raise SizingError("Volatility and uncapped weight must be finite and positive")
    return {
        "anchor_date": dates[-lookback - 1],
        **vol,
        "window_end": dates[-1],
        "target_vol": target_vol,
        "raw_uncapped": target["raw_uncapped"],
        "cap_binding": target["cap_binding"],
        "capped": target["capped"],
        "band_triggered": target["band_triggered"],
        "symmetric_weight": target["posted_after"],
    }


def _decide(benchmark: dict, strategy: dict, prior: float) -> dict:
    increase = benchmark["symmetric_weight"] > prior
    reduce = strategy["symmetric_weight"] < prior
    if reduce:
        branch, weight = "reduce", strategy["symmetric_weight"]
        reason = (
            "Both directions qualify. The strategy reduction takes precedence."
            if increase
            else "Only the strategy reduction qualifies."
        )
    elif increase:
        branch, weight = "increase", benchmark["symmetric_weight"]
        reason = "Only the benchmark increase qualifies."
    else:
        branch, weight = "hold", prior
        reason = (
            "Both capped candidates are inside or at the no-trade band."
            if not benchmark["band_triggered"] and not strategy["band_triggered"]
            else "Neither candidate crosses the band in its permitted direction."
        )
    return {
        "branch": branch,
        "reason": reason,
        "conflict": increase and reduce,
        "increase_eligible": increase,
        "reduction_eligible": reduce,
        "final_target_weight": weight,
    }


def build_report(args: Namespace) -> dict:
    cutoff = csv_input.parse_iso_date(args.as_of, "--as-of")
    _validate_open(args.next_open, cutoff)
    if args.max_gap_days < 1:
        raise SizingError("--max-gap-days must be >= 1")
    if not 0 <= args.prior_weight <= args.cap:
        raise SizingError("--prior-weight must be between zero and --cap")
    dates, prices, price_prov = _read_series(args.benchmark_csv, "close", cutoff)
    nav_dates, nav, nav_prov = _read_series(args.strategy_csv, "nav", cutoff)
    if dates != nav_dates:
        raise SizingError("Benchmark and strategy dates must match through --as-of")
    span = max(args.benchmark_lookback, args.strategy_lookback) + 1
    gaps = core.check_date_gaps(dates[-span:], "equity", args.max_gap_days)
    if gaps:
        raise SizingError(gaps[0], code="DATE_GAP")

    benchmark = _candidate(dates, prices, args.benchmark_lookback, args.benchmark_target_vol, args)
    strategy = _candidate(dates, nav, args.strategy_lookback, args.strategy_target_vol, args)
    return {
        "schema_version": rpt.SCHEMA_VERSION,
        "tool": rpt.TOOL,
        "mode": "asymmetric",
        "research_only": True,
        "status": "OK",
        "disclaimer": rpt.DISCLAIMER,
        "input_provenance": {"benchmark": price_prov, "strategy": nav_prov},
        "parameters": {
            "source": "user_supplied",
            "prior_weight": args.prior_weight,
            "periods_per_year": args.periods_per_year,
            "cap": args.cap,
            "band": args.band,
            "max_gap_days": args.max_gap_days,
            "nav_basis": args.nav_basis,
            "benchmark_basis": "adjusted_close",
        },
        "execution": {
            **rpt.EXECUTION,
            "signal_date": cutoff,
            "effective_at": args.next_open,
            "timestamp_source": "user_supplied",
        },
        "policy": {
            "returns": "simple",
            "ddof": 1,
            "increase_source": "benchmark",
            "reduction_source": "strategy",
            "conflict": "strategy_reduction_first",
            "neither": "hold_prior",
            "order": "cap_then_strict_band_against_prior",
            "band_epsilon": core.BAND_EPSILON,
        },
        "candidates": {"benchmark": benchmark, "strategy": strategy},
        "comparisons": {
            "benchmark_only": benchmark["symmetric_weight"],
            "strategy_only": strategy["symmetric_weight"],
        },
        "decision": _decide(benchmark, strategy, args.prior_weight),
        "warnings": [
            "The next open, benchmark adjustments and external flow treatment are user declarations.",
            *([rpt.BORROWING_WARNING] if args.cap > 1 else []),
        ],
    }
