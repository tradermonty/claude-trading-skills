#!/usr/bin/env python3
"""Rank a declared stock universe using dated, comparable adjusted prices.

Pure Python standard-library engine. No network, broker calls, or estimated IBD
ratings. See references/input-schema.md for the snapshot and methodology.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

PERIODS = {"3m": 63, "6m": 126, "9m": 189, "12m": 252}
METHODS = {
    "weighted": {"3m": 0.4, "6m": 0.2, "9m": 0.2, "12m": 0.2},
    "3m": {"3m": 1.0},
    "6m": {"6m": 1.0},
    "12m": {"12m": 1.0},
}
OUTPUT_NAMES = ("rs_ranking.json", "rs_ranking.csv", "rs_report.md", "watchlist.txt")


class InputError(ValueError):
    """Global input or option error: a new ranking must not be published."""


class StockError(ValueError):
    """A stock cannot participate in the comparable ranking population."""


class OutputError(OSError):
    """Publication failed; describe whether the previous output set survived."""

    def __init__(self, message, *, remaining_outputs=(), recovery_directory=None):
        super().__init__(message)
        self.remaining_outputs = tuple(remaining_outputs)
        self.previous_reports_preserved = not self.remaining_outputs
        self.new_ranking_published = "rs_ranking.json" in self.remaining_outputs
        self.recovery_directory = recovery_directory


def _finite(value, *, positive=False, nonnegative=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        valid = math.isfinite(value)
    except (ValueError, OverflowError):
        return False
    return valid and (not positive or value > 0) and (not nonnegative or value >= 0)


def _iso_date(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise InputError(f"{field} must be an ISO YYYY-MM-DD date")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise InputError(f"{field} is not a valid date") from exc
    return value


def _symbol(value):
    if not isinstance(value, str):
        raise InputError("Symbols must be strings")
    value = value.strip().upper()
    if not re.fullmatch(r"[A-Z0-9^][A-Z0-9.^=_-]{0,39}", value):
        raise InputError("Invalid symbol syntax")
    return value


def _redact_text(value):
    value = re.sub(
        r"(?i)(apikey|api_key|access_token|token|signature|sig)=([^&\s]+)",
        r"\1=[REDACTED]",
        str(value),
    )
    return re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~-]+", "Bearer [REDACTED]", value)


def _safe_data(value):
    """Retain useful JSON provenance without reproducing credentials."""
    if isinstance(value, dict):
        return {
            str(k): "[REDACTED]"
            if re.search(
                r"(?i)^(api.?key|authorization|access.?token|token|secret|password)$", str(k)
            )
            else _safe_data(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_safe_data(v) for v in value]
    if isinstance(value, str):
        return _redact_text(value)
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value if _finite(value) else None
    return _redact_text(value)


def _symbol_map(value, field):
    if not isinstance(value, dict):
        raise InputError(f"{field} must be an object keyed by symbol")
    result = {}
    for key, item in value.items():
        symbol = _symbol(key)
        if symbol in result:
            raise InputError(f"{field} contains duplicate normalized symbol {symbol}")
        result[symbol] = item
    return result


def _bars_by_date(bars, as_of):
    if not isinstance(bars, list) or not bars:
        raise StockError("missing_price_history")
    rows = {}
    ignored_future = 0
    for bar in bars:
        if not isinstance(bar, dict):
            raise StockError("invalid_price_bar")
        try:
            day = _iso_date(bar.get("date"), "price date")
        except InputError as exc:
            raise StockError("invalid_price_date") from exc
        if day > as_of:
            ignored_future += 1
            continue
        if day in rows:
            raise StockError(f"duplicate_price_date:{day}")
        rows[day] = bar
    return rows, ignored_future


def _window_closes(rows, calendar, size):
    """Return a complete aligned window, or None for unavailable diagnostics."""
    if len(calendar) < size:
        return None
    values = []
    for day in calendar[-size:]:
        bar = rows.get(day)
        value = bar.get("close") if isinstance(bar, dict) else None
        if not _finite(value, positive=True):
            return None
        values.append(float(value))
    return values


def _period_return(rows, calendar, intervals):
    values = _window_closes(rows, calendar, intervals + 1)
    if values is None:
        return None
    result = (values[-1] / values[0] - 1.0) * 100.0
    return result if _finite(result) else None


def _diagnostics(rows, calendar, close):
    result = {
        "sma50": None,
        "sma200": None,
        "above_sma50": None,
        "above_sma200": None,
        "high_52w_close": None,
        "pct_below_52w_high_close": None,
        "avg_volume20": None,
    }
    for size in (50, 200):
        values = _window_closes(rows, calendar, size)
        if values is not None:
            mean = math.fsum(v / size for v in values)
            result[f"sma{size}"] = mean
            result[f"above_sma{size}"] = close > mean
    high_window = _window_closes(rows, calendar, 252)
    if high_window is not None:
        high = max(high_window)
        result["high_52w_close"] = high
        result["pct_below_52w_high_close"] = max(0.0, (1.0 - close / high) * 100.0)
    if len(calendar) >= 20:
        volumes = [rows.get(day, {}).get("volume") for day in calendar[-20:]]
        if all(_finite(v, nonnegative=True) for v in volumes):
            result["avg_volume20"] = math.fsum(v / 20 for v in volumes)
    return result


def _options(method, top, min_percentile, min_excess_pp, min_price, above_sma200, within_high_pct):
    if method not in METHODS:
        raise InputError(f"Unknown method: {method}")
    if isinstance(top, bool) or not isinstance(top, int) or top < 1:
        raise InputError("top must be a positive integer")
    for name, value in (
        ("min_percentile", min_percentile),
        ("min_excess_pp", min_excess_pp),
        ("min_price", min_price),
        ("within_high_pct", within_high_pct),
    ):
        if value is not None and not _finite(value):
            raise InputError(f"{name} must be a finite number")
    if min_percentile is not None and not 0 <= min_percentile <= 100:
        raise InputError("min_percentile must be between 0 and 100")
    if min_price is not None and min_price < 0:
        raise InputError("min_price cannot be negative")
    if within_high_pct is not None and not 0 <= within_high_pct <= 100:
        raise InputError("within_high_pct must be between 0 and 100")
    if not isinstance(above_sma200, bool):
        raise InputError("above_sma200 must be boolean")


def _assign_ranks(rows):
    rows.sort(key=lambda row: (-round(row["weighted_return_pct"], 10), row["symbol"]))
    count = len(rows)
    i = 0
    while i < count:
        score = round(rows[i]["weighted_return_pct"], 10)
        j = i + 1
        while j < count and round(rows[j]["weighted_return_pct"], 10) == score:
            j += 1
        # Descending positions i+1..j map to ascending positions N-j+1..N-i.
        ascending_midrank = ((count - j + 1) + (count - i)) / 2.0
        percentile = 100.0 * (ascending_midrank - 1) / (count - 1) if count > 1 else None
        for row in rows[i:j]:
            row["rank"] = i + 1
            row["rs_percentile"] = percentile
        i = j


def _attach_fetch_errors(exclusions, fetch_errors):
    """Add the recorded acquisition reason to matching exclusions (new field only)."""
    if not isinstance(fetch_errors, list):
        return
    reasons = {}
    for entry in fetch_errors:
        if not isinstance(entry, dict):
            continue
        symbol, reason = entry.get("symbol"), entry.get("reason")
        if isinstance(symbol, str) and isinstance(reason, str) and reason.strip():
            reasons.setdefault(symbol.strip().upper(), _redact_text(reason.strip()))
    for row in exclusions:
        if row["symbol"] in reasons:
            row["fetch_error"] = reasons[row["symbol"]]


def _validate_universe(snapshot):
    """Validate the snapshot header and roster; return the parsed fields."""
    if not isinstance(snapshot, dict):
        raise InputError("Snapshot must be an object")
    if type(snapshot.get("schema_version")) is not int or snapshot["schema_version"] != 1:
        raise InputError("schema_version must be 1")
    as_of = _iso_date(snapshot.get("as_of"), "as_of")
    benchmark = _symbol(snapshot.get("benchmark"))
    basis = snapshot.get("price_basis")
    if basis not in ("split_adjusted", "total_return"):
        raise InputError(
            "price_basis must be split_adjusted or total_return; raw/unknown prices are unsupported"
        )
    source = snapshot.get("data_source")
    if not isinstance(source, str) or not source.strip():
        raise InputError("data_source is required")
    universe = snapshot.get("universe")
    if not isinstance(universe, dict):
        raise InputError("universe is required")
    if not isinstance(universe.get("name"), str) or not universe["name"].strip():
        raise InputError("universe.name is required")
    membership = _iso_date(universe.get("membership_as_of"), "universe.membership_as_of")
    for key in ("point_in_time", "complete"):
        if not isinstance(universe.get(key), bool):
            raise InputError(f"universe.{key} must be boolean")
    if universe["point_in_time"] and membership > as_of:
        raise InputError("Point-in-time membership cannot be dated after as_of")
    supplied_symbols = universe.get("symbols")
    if not isinstance(supplied_symbols, list) or not supplied_symbols:
        raise InputError("universe.symbols must be a nonempty explicit roster")
    normalized = [_symbol(s) for s in supplied_symbols]
    unique = list(dict.fromkeys(normalized))
    symbols = [s for s in unique if s != benchmark]
    if not symbols:
        raise InputError("The universe contains no stocks after removing the benchmark")
    return {
        "as_of": as_of,
        "benchmark": benchmark,
        "basis": basis,
        "source": source,
        "universe": universe,
        "membership": membership,
        "supplied_symbols": supplied_symbols,
        "duplicate_count": len(normalized) - len(unique),
        "benchmark_in_roster": benchmark in unique,
        "symbols": symbols,
    }


def _benchmark_context(prices, metadata, head, method):
    """Build the benchmark session grid and returns; raise InputError if unusable."""
    benchmark, basis, as_of = head["benchmark"], head["basis"], head["as_of"]
    benchmark_meta = metadata.get(benchmark, {})
    if not isinstance(benchmark_meta, dict):
        raise InputError("Benchmark metadata must be an object")
    if benchmark_meta.get("price_basis", basis) != basis:
        raise InputError("Benchmark price basis differs from snapshot price_basis")
    try:
        benchmark_rows, benchmark_future = _bars_by_date(prices.get(benchmark), as_of)
    except StockError as exc:
        raise InputError(f"Benchmark unavailable: {exc}") from exc
    if as_of not in benchmark_rows:
        raise InputError("Benchmark has no bar on as_of; do not silently use an older session")
    calendar = sorted(benchmark_rows)
    weights = METHODS[method]
    required_bars = max(PERIODS[p] for p in weights) + 1
    if len(calendar) < required_bars:
        raise InputError(f"Benchmark needs {required_bars} dated prices for method {method}")
    if _window_closes(benchmark_rows, calendar, required_bars) is None:
        raise InputError("Benchmark contains invalid closes in the required comparison window")
    benchmark_returns = {
        label: _period_return(benchmark_rows, calendar, n) for label, n in PERIODS.items()
    }
    if any(benchmark_returns[label] is None for label in weights):
        raise InputError("Benchmark returns are unavailable or non-finite")
    weighted_benchmark = math.fsum(
        benchmark_returns[label] * weight for label, weight in weights.items()
    )
    if not _finite(weighted_benchmark):
        raise InputError("Benchmark weighted return is non-finite")
    return {
        "calendar": calendar,
        "weights": weights,
        "required_bars": required_bars,
        "required_dates": calendar[-required_bars:],
        "returns": benchmark_returns,
        "weighted": weighted_benchmark,
        "future": benchmark_future,
    }


def _rank_row(symbol, prices, metadata, head, ctx):
    """Return (row, future_count) for one stock; raise StockError when ineligible."""
    basis, as_of = head["basis"], head["as_of"]
    calendar, weights = ctx["calendar"], ctx["weights"]
    required_bars, benchmark_returns = ctx["required_bars"], ctx["returns"]
    info = metadata.get(symbol, {})
    if not isinstance(info, dict):
        raise StockError("invalid_metadata")
    if info.get("price_basis", basis) != basis:
        raise StockError("mixed_price_basis")
    rows, future_count = _bars_by_date(prices.get(symbol), as_of)
    if as_of not in rows:
        raise StockError("missing_as_of_price", future_count)
    if len(rows) < required_bars:
        raise StockError(f"insufficient_history:need_{required_bars}_bars", future_count)
    missing = [day for day in ctx["required_dates"] if day not in rows]
    if missing:
        raise StockError(
            f"missing_required_sessions:{len(missing)}:first_{missing[0]}", future_count
        )
    bad = [
        day for day in ctx["required_dates"] if not _finite(rows[day].get("close"), positive=True)
    ]
    if bad:
        raise StockError(f"invalid_required_close:{bad[0]}", future_count)
    stock_returns = {label: _period_return(rows, calendar, n) for label, n in PERIODS.items()}
    if any(stock_returns[label] is None for label in weights):
        raise StockError("non_finite_return", future_count)
    weighted_return = math.fsum(stock_returns[label] * weight for label, weight in weights.items())
    excess = weighted_return - ctx["weighted"]
    if not _finite(weighted_return) or not _finite(excess):
        raise StockError("non_finite_return", future_count)
    periods = {
        label: {
            "intervals": n,
            "return_pct": stock_returns[label],
            "benchmark_return_pct": benchmark_returns[label],
            "excess_pp": stock_returns[label] - benchmark_returns[label]
            if stock_returns[label] is not None and benchmark_returns[label] is not None
            else None,
        }
        for label, n in PERIODS.items()
    }
    close = float(rows[as_of]["close"])
    row = {
        "symbol": symbol,
        "name": _redact_text(info.get("name", "")),
        "sector": _redact_text(info.get("sector", "")),
        "close": close,
        "weighted_return_pct": weighted_return,
        "weighted_excess_pp": excess,
        "periods": periods,
        "diagnostics": _diagnostics(rows, calendar, close),
        "future_bars_ignored": future_count,
    }
    return row, future_count


def _failed_filters(row, filters):
    """List the display filters a ranked row fails; ranks are never changed."""
    failed = []
    min_percentile = filters["min_percentile"]
    if min_percentile is not None and (
        row["rs_percentile"] is None or row["rs_percentile"] < min_percentile
    ):
        failed.append("min_percentile")
    if (
        filters["min_excess_pp"] is not None
        and row["weighted_excess_pp"] < filters["min_excess_pp"]
    ):
        failed.append("min_excess_pp")
    if filters["min_price"] is not None and row["close"] < filters["min_price"]:
        failed.append("min_price")
    if filters["above_sma200"] and row["diagnostics"]["above_sma200"] is not True:
        failed.append("above_sma200")
    high_distance = row["diagnostics"]["pct_below_52w_high_close"]
    within_high_pct = filters["within_high_pct"]
    if within_high_pct is not None and (high_distance is None or high_distance > within_high_pct):
        failed.append("within_high_pct")
    return failed


def _warnings(status, universe, count, membership, as_of, future_counts, eligible, selected, top):
    warnings = []
    if status == "partial":
        warnings.append(
            "Partial coverage: ranks and percentiles describe only the valid retrieved subset, not the complete requested universe."
        )
    if not universe["complete"]:
        warnings.append("The supplied universe enumeration is incomplete.")
    if count < 20:
        warnings.append(
            f"Small comparison population: N={count}; percentiles are descriptive and unstable for small groups."
        )
    if count == 1:
        warnings.append("A single stock has no comparative percentile; rs_percentile is null.")
    if not universe["point_in_time"]:
        warnings.append(
            "Membership is not verified point-in-time; do not use this roster as a survivorship-free historical backtest universe."
        )
    if membership > as_of:
        warnings.append(
            "Membership date is later than price as_of; selection may contain later additions or omit earlier constituents."
        )
    if sum(future_counts.values()):
        warnings.append("Bars after as_of were ignored; see future_bars_ignored_by_symbol.")
    if (
        len(eligible) > top
        and selected
        and round(eligible[top]["weighted_return_pct"], 10)
        == round(selected[-1]["weighted_return_pct"], 10)
    ):
        warnings.append(
            "The top display limit splits a tied score group; symbols break display ties alphabetically. All tied ranks remain in the full output."
        )
    return warnings


def rank_snapshot(
    snapshot,
    *,
    method="weighted",
    top=20,
    min_percentile=None,
    min_excess_pp=None,
    min_price=None,
    above_sma200=False,
    within_high_pct=None,
):
    """Return a complete ranking document; raise InputError for global failures.

    A partial document still ranks only the explicitly identified valid subset.
    Its coverage and exclusions must accompany any published selected list.
    """
    _options(method, top, min_percentile, min_excess_pp, min_price, above_sma200, within_high_pct)
    head = _validate_universe(snapshot)
    as_of, benchmark, universe = head["as_of"], head["benchmark"], head["universe"]
    membership, symbols = head["membership"], head["symbols"]
    prices = _symbol_map(snapshot.get("prices"), "prices")
    metadata = _symbol_map(snapshot.get("metadata", {}), "metadata")
    ctx = _benchmark_context(prices, metadata, head, method)

    ranked = []
    exclusions = []
    future_counts = {benchmark: ctx["future"]}
    for symbol in symbols:
        try:
            row, future_counts[symbol] = _rank_row(symbol, prices, metadata, head, ctx)
            ranked.append(row)
        except (StockError, OverflowError, ZeroDivisionError) as exc:
            if isinstance(exc, StockError) and len(exc.args) > 1:
                future_counts[symbol] = exc.args[1]
            reason = str(exc.args[0]) if isinstance(exc, StockError) else "non_finite_calculation"
            exclusions.append({"symbol": symbol, "reason": reason})

    _attach_fetch_errors(exclusions, snapshot.get("fetch_errors", []))
    _assign_ranks(ranked)
    filters = {
        "min_percentile": min_percentile,
        "min_excess_pp": min_excess_pp,
        "min_price": min_price,
        "above_sma200": above_sma200,
        "within_high_pct": within_high_pct,
    }
    eligible = []
    for row in ranked:
        failed = _failed_filters(row, filters)
        row["passes_filters"] = not failed
        row["failed_filters"] = failed
        row["selected"] = False
        if not failed:
            eligible.append(row)
    selected = eligible[:top]
    for row in selected:
        row["selected"] = True
    count = len(ranked)
    status = "complete" if universe["complete"] and not exclusions else "partial"
    warnings = _warnings(
        status, universe, count, membership, as_of, future_counts, eligible, selected, top
    )
    weights = ctx["weights"]
    return {
        "schema_version": 1,
        "status": status,
        "as_of": as_of,
        "benchmark": benchmark,
        "price_basis": head["basis"],
        "data_source": _redact_text(head["source"]),
        "universe": {
            "name": _redact_text(universe["name"]),
            "symbols": symbols,
            "membership_as_of": membership,
            "point_in_time": universe["point_in_time"],
            "complete": universe["complete"],
            "selection_notes": _safe_data(universe.get("selection_notes", [])),
        },
        "settings": {
            "method": method,
            "weights": dict(weights),
            "period_intervals": dict(PERIODS),
            "required_bars": ctx["required_bars"],
            "rank_basis": "weighted_stock_return",
            "rank_tie_decimals": 10,
            "percentile_method": "normalized_ascending_midrank_0_to_100",
            "filters_applied_after_ranking": True,
            "top": top,
            "filters": filters,
        },
        "coverage": {
            "supplied_entries": len(head["supplied_symbols"]),
            "duplicate_entries_removed": head["duplicate_count"],
            "benchmark_removed_from_roster": head["benchmark_in_roster"],
            "requested": len(symbols),
            "ranked": count,
            "excluded": len(exclusions),
            "passes_filters": len(eligible),
            "displayed": len(selected),
            "ranked_pct": 100.0 * count / len(symbols),
            "universe_enumeration_complete": universe["complete"],
        },
        "benchmark_returns_pct": ctx["returns"],
        "weighted_benchmark_return_pct": ctx["weighted"],
        "future_bars_ignored_by_symbol": {k: v for k, v in future_counts.items() if v},
        "warnings": warnings,
        "ranking": ranked,
        "selected": selected,
        "exclusions": exclusions,
        "fetch_errors": _safe_data(snapshot.get("fetch_errors", [])),
        "provenance": _safe_data(snapshot.get("provenance", {})),
    }


def _format(value, digits=2):
    if value is None:
        return "N/A"
    text = f"{value:.{digits}f}"
    # Values that round to zero print without a sign ("-0.00" -> "0.00").
    return text[1:] if text.startswith("-") and float(text) == 0 else text


def _md(value):
    return (
        _redact_text(value)
        .replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\r", " ")
        .replace("\n", " ")
    )


def _csv_safe(value):
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + value
    return value


def report_markdown(result):
    c = result["coverage"]
    scope = (
        "Complete supplied universe"
        if result["status"] == "complete"
        else "PARTIAL — valid retrieved subset only"
    )
    lines = [
        "# Relative Strength Ranking",
        "",
        f"**Scope:** {scope}",
        "",
        f"**Universe:** {_md(result['universe']['name'])}  ",
        f"**As of:** {result['as_of']} | **Benchmark:** {_md(result['benchmark'])} | **Method:** {result['settings']['method']}  ",
        f"**Price basis:** {result['price_basis']} | **Source:** {_md(result['data_source'])}",
        "",
        f"Requested **{c['requested']}** · Ranked **{c['ranked']}** · Excluded **{c['excluded']}** · Displayed **{c['displayed']}** · Price coverage **{c['ranked_pct']:.1f}%**",
        "",
        "Ranks and 0–100 percentiles are calculated across all valid stocks before display filters. Percentiles use normalized midranks and are not official IBD ratings. Excess return is measured in percentage points (pp).",
        "",
        "## Selected stocks",
        "",
        "| Rank | Symbol | Name | RS percentile | Weighted return % | Excess pp | 3m excess pp | 6m excess pp | 12m excess pp | Above SMA200 | Below 52w highest close % |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    for row in result["selected"]:
        above = row["diagnostics"]["above_sma200"]
        lines.append(
            "| "
            + " | ".join(
                [
                    str(row["rank"]),
                    _md(row["symbol"]),
                    _md(row["name"]),
                    _format(row["rs_percentile"]),
                    _format(row["weighted_return_pct"]),
                    _format(row["weighted_excess_pp"]),
                    *[
                        _format(row["periods"][period]["excess_pp"])
                        for period in ("3m", "6m", "12m")
                    ],
                    "N/A" if above is None else "Yes" if above else "No",
                    _format(row["diagnostics"]["pct_below_52w_high_close"]),
                ]
            )
            + " |"
        )
    if not result["selected"]:
        lines.extend(
            [
                "",
                "No stocks passed the requested display filters, or no comparable prices were available.",
            ]
        )
    if result["warnings"]:
        lines.extend(["", "## Coverage and interpretation", ""])
        lines.extend(f"- {_md(item)}" for item in result["warnings"])
    lines.extend(
        [
            "",
            "## Method",
            "",
            f"Weights: {_md(json.dumps(result['settings']['weights'], sort_keys=True))}. Required history: {result['settings']['required_bars']} common dated prices.",
            "",
            "The benchmark provides the common session calendar and excess-return comparison. Subtracting the same benchmark return does not change cross-sectional ranking. A high percentile can still have a negative absolute return or lag the benchmark; inspect return and excess columns.",
            "",
            "SMA diagnostics require complete aligned windows. The high-proximity diagnostic uses the highest adjusted closing price in the trailing 252 sessions, not the intraday high. Unavailable diagnostics are N/A.",
            "",
            "All ranked stocks, their original universe ranks, and selection flags remain in rs_ranking.json and rs_ranking.csv. watchlist.txt contains only the displayed selection.",
        ]
    )
    if result["exclusions"]:
        lines.extend(
            [
                "",
                "## Excluded stocks",
                "",
                "Acquisition error is the fetcher's reason when the price history could not be retrieved; `-` means the data was retrieved but failed a calculation check.",
                "",
                "| Symbol | Reason | Acquisition error |",
                "|---|---|---|",
            ]
        )
        lines.extend(
            f"| {_md(row['symbol'])} | {_md(row['reason'])} | {_md(row.get('fetch_error') or '-')} |"
            for row in result["exclusions"]
        )
    return "\n".join(lines) + "\n"


def ranking_csv(result):
    fields = [
        "symbol",
        "name",
        "sector",
        "rank",
        "rs_percentile",
        "close",
        "weighted_return_pct",
        "weighted_excess_pp",
    ]
    fields += [
        f"{label}_{suffix}"
        for label in PERIODS
        for suffix in ("return_pct", "benchmark_return_pct", "excess_pp")
    ]
    fields += [
        "sma50",
        "sma200",
        "above_sma50",
        "above_sma200",
        "high_52w_close",
        "pct_below_52w_high_close",
        "avg_volume20",
        "passes_filters",
        "selected",
        "failed_filters",
        "as_of",
        "benchmark",
        "price_basis",
        "method",
        "coverage_status",
        "requested_count",
        "ranked_count",
    ]
    handle = io.StringIO(newline="")
    writer = csv.DictWriter(handle, fieldnames=fields)
    writer.writeheader()
    for row in result["ranking"]:
        record = {key: row[key] for key in fields[:8]}
        for label in PERIODS:
            for suffix in ("return_pct", "benchmark_return_pct", "excess_pp"):
                record[f"{label}_{suffix}"] = row["periods"][label][suffix]
        record.update(row["diagnostics"])
        record.update(
            passes_filters=row["passes_filters"],
            selected=row["selected"],
            failed_filters=",".join(row["failed_filters"]),
            as_of=result["as_of"],
            benchmark=result["benchmark"],
            price_basis=result["price_basis"],
            method=result["settings"]["method"],
            coverage_status=result["status"],
            requested_count=result["coverage"]["requested"],
            ranked_count=result["coverage"]["ranked"],
        )
        writer.writerow({key: _csv_safe(value) for key, value in record.items()})
    return handle.getvalue()


def _atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".rs-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_outputs(result, output_dir):
    output_dir = Path(output_dir)
    # Serialize and stage every payload before replacing any published file.
    # Individual replacements are atomic; the output set is not a filesystem
    # transaction. JSON is published last, and caught failures trigger rollback.
    payloads = {
        "rs_ranking.csv": ranking_csv(result),
        "rs_report.md": report_markdown(result),
        "watchlist.txt": "".join(row["symbol"] + "\n" for row in result["selected"]),
        "rs_ranking.json": json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".rs-publish-", dir=output_dir))
    retain_recovery = False
    try:
        for name, payload in payloads.items():
            _atomic_text(staging / name, payload)
        backups = {}
        for name in payloads:
            target = output_dir / name
            backup = None
            if target.exists() or target.is_symlink():
                backup = staging / ("previous-" + name)
                shutil.copy2(target, backup, follow_symlinks=False)
            backups[name] = backup

        published = []
        try:
            for name in payloads:
                os.replace(staging / name, output_dir / name)
                published.append(name)
            error_path = output_dir / "rs_error.json"
            if error_path.exists() or error_path.is_symlink():
                error_path.unlink()
        except OSError as exc:
            remaining = []
            for name in reversed(published):
                try:
                    if backups[name] is None:
                        (output_dir / name).unlink()
                    else:
                        os.replace(backups[name], output_dir / name)
                except OSError:
                    remaining.append(name)
            retain_recovery = bool(remaining)
            raise OutputError(
                f"Output publication failed: {exc}",
                remaining_outputs=remaining,
                recovery_directory=str(staging) if retain_recovery else None,
            ) from exc
    finally:
        if not retain_recovery:
            shutil.rmtree(staging, ignore_errors=True)
    return {name: str(output_dir / name) for name in OUTPUT_NAMES}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"Duplicate JSON key: {_redact_text(key)}")
        result[key] = value
    return result


def load_snapshot(path):
    def reject_constant(value):
        raise InputError(f"Invalid JSON numeric constant: {value}")

    try:
        with Path(path).open(encoding="utf-8") as handle:
            return json.load(
                handle, object_pairs_hook=_unique_object, parse_constant=reject_constant
            )
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InputError(f"Cannot read snapshot: {type(exc).__name__}") from exc


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", required=True, help="Dated JSON snapshot with complete intended roster"
    )
    parser.add_argument("--output-dir", required=True, help="Use a fresh directory for each run")
    parser.add_argument("--method", choices=METHODS, default="weighted")
    parser.add_argument(
        "--top", type=int, default=20, help="Display limit only; full ranking is retained"
    )
    parser.add_argument("--min-percentile", type=float)
    parser.add_argument("--min-excess-pp", type=float)
    parser.add_argument("--min-price", type=float)
    parser.add_argument("--above-sma200", action="store_true")
    parser.add_argument(
        "--within-high-pct",
        type=float,
        help="Maximum %% below the trailing 252-session highest adjusted close",
    )
    parser.add_argument(
        "--require-complete",
        action="store_true",
        help="Return exit 2 on partial coverage after writing coverage diagnostics",
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = rank_snapshot(
            load_snapshot(args.input),
            method=args.method,
            top=args.top,
            min_percentile=args.min_percentile,
            min_excess_pp=args.min_excess_pp,
            min_price=args.min_price,
            above_sma200=args.above_sma200,
            within_high_pct=args.within_high_pct,
        )
        paths = write_outputs(result, args.output_dir)
    except (InputError, OSError, ValueError, OverflowError) as exc:
        publication_error = isinstance(exc, OutputError)
        preserved = exc.previous_reports_preserved if publication_error else True
        error = {
            "status": "error",
            "error": _redact_text(exc),
            "new_ranking_published": exc.new_ranking_published if publication_error else False,
            "previous_reports_preserved": preserved,
            "outputs_may_be_mixed": not preserved,
        }
        if publication_error and exc.recovery_directory:
            error["recovery_directory"] = _redact_text(exc.recovery_directory)
            error["rollback_failed_outputs"] = list(exc.remaining_outputs)
        try:
            _atomic_text(
                Path(args.output_dir) / "rs_error.json", json.dumps(error, indent=2) + "\n"
            )
        except OSError:
            pass
        if preserved:
            print(
                f"ERROR: {error['error']}. No new ranking published; previous reports, if any, are preserved.",
                file=sys.stderr,
            )
        else:
            print(
                f"ERROR: {error['error']}. Output publication could not be fully rolled back; report files may belong to different runs. Do not use this output set. Recovery files: {error['recovery_directory']}",
                file=sys.stderr,
            )
        return 2
    c = result["coverage"]
    print(
        f"{result['status'].upper()}: {c['ranked']}/{c['requested']} ranked; {c['excluded']} excluded; {c['displayed']} displayed. As of {result['as_of']}."
    )
    print(paths["rs_report.md"])
    if c["ranked"] == 0:
        print(
            "ZERO_RESULT_REASON=no_rankable_stocks: every roster symbol was excluded; see exclusions in rs_ranking.json.",
            file=sys.stderr,
        )
        return 1
    if args.require_complete and result["status"] != "complete":
        print(
            "Incomplete coverage: --require-complete was requested. Outputs describe a partial subset only.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
