#!/usr/bin/env python3
"""Point-in-time replay and sensitivity analysis for the exposure-coach cap overlay.

Issue #926. The script reads the locally fetched daily index bars in
``examples/exposure-overlay-replay/inputs/`` (S&P 500 and Nasdaq Composite),
replays the ftd-detector market state one session at a time using only bars up
to that session, applies the exposure-coach ``apply_market_status_overlay``
caps, and writes deterministic results:

- the distribution of combined market statuses and applied cap bands,
- forward 20/40-session return and worst-close drawdown per cap band,
- the same statistics for five named regimes (normal uptrend, sharp drawdown,
  failed rally, V-shaped recovery, shortened sessions), and
- how often the overlay ceiling or recommendation changes when each cap
  constant is perturbed by ±10 points or ±5 sessions.

The default constants in ``calculate_exposure.py`` are never changed: each
perturbation is temporary and restored. The output is descriptive evidence for
the uncalibrated caps, not a calibration of them.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from statistics import mean, median
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FTD_SCRIPTS = ROOT / "skills" / "ftd-detector" / "scripts"
COACH_SCRIPTS = ROOT / "skills" / "exposure-coach" / "scripts"
DEFAULT_INPUT_DIR = ROOT / "examples" / "exposure-overlay-replay"

for _path in (FTD_SCRIPTS, COACH_SCRIPTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import _market_calendar as market_calendar  # noqa: E402
import calculate_exposure as exposure  # noqa: E402
import rally_tracker  # noqa: E402
from _price_bars import find_bar_gaps  # noqa: E402
from ftd_lifecycle import assess_lifecycle, select_ftd_source  # noqa: E402
from session_sequence import normalize_sessions  # noqa: E402

OVERLAY_CONSTANTS = (
    "STATUS_CAP_CORRECTION",
    "FTD_AGE_CAPS",
    "FTD_MATURE_CAP",
    "FTD_UNKNOWN_AGE_CAP",
    "UPTREND_RESUMED_CAP",
    "PRESSURE_BAND_PCT",
    "PRESSURE_CAP_FLOOR",
)
STATE_PRIORITY = (
    "FTD_WINDOW",
    "RALLY_ATTEMPT",
    "FTD_INVALIDATED",
    "CORRECTION",
    "RALLY_FAILED",
    "NO_SIGNAL",
)
COLUMNS = ["date", "open", "high", "low", "close", "volume"]


def load_bars(path: Path) -> list[dict[str, Any]]:
    """Load chronological daily bars from a CSV with the committed columns."""
    bars: list[dict[str, Any]] = []
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != COLUMNS:
            raise ValueError(f"{path}: expected columns {','.join(COLUMNS)}")
        for row in reader:
            bar: dict[str, Any] = {"date": row["date"]}
            for key in ("open", "high", "low", "close", "volume"):
                value = float(row[key])
                if not math.isfinite(value):
                    raise ValueError(f"{path}: non-finite {key} on {row['date']}")
                bar[key] = value
            bars.append(bar)
    if not bars:
        raise ValueError(f"{path}: no rows")
    return bars


def _validate_bars(bars: list[dict[str, Any]], label: str) -> None:
    sessions, report = normalize_sessions(bars, as_of=bars[-1]["date"])
    if report["error"] or report["dropped_duplicates"] or len(sessions) != len(bars):
        raise ValueError(f"{label}: invalid session sequence: {report['error'] or 'duplicates'}")
    gaps = find_bar_gaps(bars, ("close", "volume", "low"), order="chronological")
    if gaps["bad_bars"]:
        raise ValueError(f"{label}: {gaps['bad_bars']} bar(s) with invalid close/volume/low")


@contextmanager
def _fast_calendar(start: date, end: date):
    """Replace per-session calendar queries with one precomputed NYSE schedule.

    The vendored calendar queries ``pandas_market_calendars`` once per session,
    which dominates a full-history replay. The replacement returns the same
    session rows from a single schedule covering the input range.
    """
    import pandas_market_calendars as pmc

    schedule = pmc.get_calendar("NYSE").schedule(
        start_date=start - timedelta(days=7),
        end_date=end + timedelta(days=7),
        tz="America/New_York",
        market_times="all",
    )
    original = market_calendar._schedule

    def fast_schedule(venue: str, first: date, last: date):
        normalized, provider, timezone_name = market_calendar._venue_contract(venue)
        if provider != "NYSE":
            return original(venue, first, last)
        subset = schedule.loc[(schedule.index.date >= first) & (schedule.index.date <= last)]
        return normalized, timezone_name, subset

    market_calendar._schedule = fast_schedule
    try:
        yield
    finally:
        market_calendar._schedule = original


def _snapshot(replay: Any, index: int, bars: list[dict[str, Any]]) -> dict[str, Any]:
    state = replay.state()
    snapshot: dict[str, Any] = {
        "state": state.value,
        "market_status": replay.market_status(),
        "last_session_date": bars[index]["date"],
    }
    if state in (
        rally_tracker.MarketState.FTD_CONFIRMED,
        rally_tracker.MarketState.FTD_INVALIDATED,
    ):
        snapshot["ftd"] = dict(replay.ftd)
    elif state == rally_tracker.MarketState.FTD_WINDOW:
        snapshot["ftd"] = {"ftd_detected": False}
    else:
        snapshot["ftd"] = None
    snapshot["rally_attempt"] = (
        replay.rally_attempt(state) if replay.phase != "uptrend_or_none" else None
    )
    return snapshot


def replay_snapshots(bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replay one index once, capturing the point-in-time state after every bar."""
    replay = rally_tracker._Replay(bars, 0, rally_tracker.resolve_parameters({}))
    snapshots: list[dict[str, Any]] = [{} for _ in bars]

    def capture(current: Any, index: int) -> None:
        snapshots[index] = _snapshot(current, index, bars)

    replay.run(on_bar=capture)
    return snapshots


def combine_states(
    sp_snapshot: dict[str, Any], nq_snapshot: dict[str, Any]
) -> tuple[str, str | None]:
    """Combine the two index states exactly like ftd-detector.get_market_state."""
    sp_state = rally_tracker.MarketState(sp_snapshot["state"])
    nq_state = rally_tracker.MarketState(nq_snapshot["state"])
    if (
        sp_state == rally_tracker.MarketState.FTD_CONFIRMED
        or nq_state == rally_tracker.MarketState.FTD_CONFIRMED
    ):
        combined = "FTD_CONFIRMED"
    elif rally_tracker.MarketState.UPTREND_RESUMED in (sp_state, nq_state):
        combined = "UPTREND_RESUMED"
    else:
        combined = "NO_SIGNAL"
        for candidate in STATE_PRIORITY:
            if sp_state.value == candidate or nq_state.value == candidate:
                combined = candidate
                break
    status = rally_tracker._combined_market_status(combined, sp_snapshot, nq_snapshot)
    return combined, status


def build_overlay_input(
    index: int,
    sp_snapshots: list[dict[str, Any]],
    nq_snapshots: list[dict[str, Any]],
    sp_bars: list[dict[str, Any]],
    nq_bars: list[dict[str, Any]],
    sp_dates: dict[str, int],
) -> dict[str, Any]:
    """Build the ftd-detector-shaped input for apply_market_status_overlay at one session."""
    sp_snapshot = sp_snapshots[index]
    nq_snapshot = nq_snapshots[index]
    combined, status = combine_states(sp_snapshot, nq_snapshot)
    market_state = {
        "combined_state": combined,
        "market_status": status,
        "data_gap": False,
        "sp500": {
            "state": sp_snapshot["state"],
            "market_status": sp_snapshot["market_status"],
            "ftd": sp_snapshot["ftd"],
        },
        "nasdaq": {
            "state": nq_snapshot["state"],
            "market_status": nq_snapshot["market_status"],
            "ftd": nq_snapshot["ftd"],
        },
    }
    invalidation: dict[str, Any] = {}
    selected = select_ftd_source(market_state)
    if selected and combined in ("FTD_CONFIRMED", "FTD_INVALIDATED"):
        snapshot = sp_snapshot if selected == "sp500" else nq_snapshot
        bars = sp_bars if selected == "sp500" else nq_bars
        ftd = snapshot.get("ftd") or {}
        ftd_index = sp_dates.get(ftd.get("ftd_date"))
        if ftd.get("ftd_detected") and ftd_index is not None:
            attempt = snapshot.get("rally_attempt") or {}
            reference = attempt.get("reference_low", attempt.get("day1_low"))
            invalidation = assess_lifecycle(bars[: index + 1], ftd_index, reference)
            invalidation["rally_day1_date"] = attempt.get("day1_date")
    data_gap = bool(invalidation.get("data_gap"))
    return {
        "market_state": {
            "combined_state": "NO_SIGNAL" if data_gap else combined,
            "market_status": None if data_gap else status,
            "data_gap": data_gap,
        },
        "data_gap": data_gap,
        "sp500": {"market_status": None if data_gap else sp_snapshot["market_status"]},
        "nasdaq": {"market_status": None if data_gap else nq_snapshot["market_status"]},
        "ftd_invalidation": {} if data_gap else invalidation,
    }


@contextmanager
def _patched_constants(overrides: dict[str, Any]):
    original = {name: getattr(exposure, name) for name in overrides}
    try:
        for name, value in overrides.items():
            setattr(exposure, name, value)
        yield
    finally:
        for name, value in original.items():
            setattr(exposure, name, value)


def default_constants() -> dict[str, Any]:
    return {name: getattr(exposure, name) for name in OVERLAY_CONSTANTS}


def sensitivity_variants() -> list[dict[str, Any]]:
    """Perturb each cap constant by ±10 points or each age bound by ±5 sessions."""
    defaults = default_constants()
    (fresh_bound, fresh_cap), (mid_bound, mid_cap) = defaults["FTD_AGE_CAPS"]
    variants: list[dict[str, Any]] = []

    def add(name: str, constant: str, change: int, **overrides: Any) -> None:
        variants.append(
            {"name": name, "constant": constant, "change": change, "overrides": overrides}
        )

    add(
        "status_cap_correction_minus10",
        "STATUS_CAP_CORRECTION",
        -10,
        STATUS_CAP_CORRECTION=defaults["STATUS_CAP_CORRECTION"] - 10,
    )
    add(
        "status_cap_correction_plus10",
        "STATUS_CAP_CORRECTION",
        10,
        STATUS_CAP_CORRECTION=defaults["STATUS_CAP_CORRECTION"] + 10,
    )
    add(
        "ftd_age_first_bound_minus5",
        "FTD_AGE_CAPS[0][0]",
        -5,
        FTD_AGE_CAPS=((max(0, fresh_bound - 5), fresh_cap), (mid_bound, mid_cap)),
    )
    add(
        "ftd_age_first_bound_plus5",
        "FTD_AGE_CAPS[0][0]",
        5,
        FTD_AGE_CAPS=((fresh_bound + 5, fresh_cap), (mid_bound, mid_cap)),
    )
    add(
        "ftd_age_second_bound_minus5",
        "FTD_AGE_CAPS[1][0]",
        -5,
        FTD_AGE_CAPS=((fresh_bound, fresh_cap), (max(0, mid_bound - 5), mid_cap)),
    )
    add(
        "ftd_age_second_bound_plus5",
        "FTD_AGE_CAPS[1][0]",
        5,
        FTD_AGE_CAPS=((fresh_bound, fresh_cap), (mid_bound + 5, mid_cap)),
    )
    add(
        "ftd_age_fresh_cap_minus10",
        "FTD_AGE_CAPS[0][1]",
        -10,
        FTD_AGE_CAPS=((fresh_bound, fresh_cap - 10), (mid_bound, mid_cap)),
    )
    add(
        "ftd_age_fresh_cap_plus10",
        "FTD_AGE_CAPS[0][1]",
        10,
        FTD_AGE_CAPS=((fresh_bound, fresh_cap + 10), (mid_bound, mid_cap)),
    )
    add(
        "ftd_age_mid_cap_minus10",
        "FTD_AGE_CAPS[1][1]",
        -10,
        FTD_AGE_CAPS=((fresh_bound, fresh_cap), (mid_bound, mid_cap - 10)),
    )
    add(
        "ftd_age_mid_cap_plus10",
        "FTD_AGE_CAPS[1][1]",
        10,
        FTD_AGE_CAPS=((fresh_bound, fresh_cap), (mid_bound, mid_cap + 10)),
    )
    for constant, name in (
        ("FTD_MATURE_CAP", "ftd_mature_cap"),
        ("FTD_UNKNOWN_AGE_CAP", "ftd_unknown_age_cap"),
        ("UPTREND_RESUMED_CAP", "uptrend_resumed_cap"),
        ("PRESSURE_BAND_PCT", "pressure_band_pct"),
        ("PRESSURE_CAP_FLOOR", "pressure_cap_floor"),
    ):
        add(
            f"{name}_minus10",
            constant,
            -10,
            **{constant: defaults[constant] - 10},
        )
        add(
            f"{name}_plus10",
            constant,
            10,
            **{constant: defaults[constant] + 10},
        )
    return variants


def evaluate_overlay(
    overlay_inputs: list[dict[str, Any]],
    baseline: dict[str, Any],
    overrides: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    results = []
    with _patched_constants(overrides or {}):
        for ftd_data in overlay_inputs:
            ceiling, recommendation, block = exposure.apply_market_status_overlay(
                ftd_data, int(baseline["ceiling_pct"]), str(baseline["recommendation"])
            )
            results.append(
                {
                    "ceiling": ceiling,
                    "recommendation": recommendation,
                    "status": block["status"] if block else None,
                    "cap_pct": block["cap_pct"] if block else None,
                    "applied": bool(block["applied"]) if block else False,
                    "days_since_ftd": block["days_since_ftd"] if block else None,
                }
            )
    return results


def forward_outcome(
    closes: list[float], index: int, horizon: int, threshold_pct: float
) -> dict[str, Any] | None:
    """Forward return and worst close from ``index`` over ``horizon`` sessions."""
    end = index + horizon
    if end >= len(closes):
        return None
    start_close = closes[index]
    forward_return_pct = (closes[end] / start_close - 1.0) * 100.0
    worst_close_pct = (min(closes[index + 1 : end + 1]) / start_close - 1.0) * 100.0
    return {
        "return_pct": forward_return_pct,
        "worst_close_pct": worst_close_pct,
        # Float rounding of the percentage can land a hair above an exact boundary.
        "drawdown_event": worst_close_pct <= threshold_pct + 1e-9,
    }


def summarize_outcomes(
    indices: list[int],
    closes: list[float],
    horizons: list[int],
    threshold_pct: float,
) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for horizon in horizons:
        rows = []
        for index in indices:
            outcome = forward_outcome(closes, index, horizon, threshold_pct)
            if outcome is not None:
                rows.append(outcome)
        key = str(horizon)
        if not rows:
            summary[key] = {"n": 0, "pending": len(indices)}
            continue
        returns = [row["return_pct"] for row in rows]
        worst = [row["worst_close_pct"] for row in rows]
        events = sum(1 for row in rows if row["drawdown_event"])
        summary[key] = {
            "n": len(rows),
            "pending": len(indices) - len(rows),
            "mean_return_pct": round(mean(returns), 3),
            "median_return_pct": round(median(returns), 3),
            "mean_worst_close_pct": round(mean(worst), 3),
            "median_worst_close_pct": round(median(worst), 3),
            "drawdown_event_count": events,
            "drawdown_event_rate_pct": round(100.0 * events / len(rows), 2),
        }
    return summary


def _band_key(result: dict[str, Any]) -> str:
    return str(result["cap_pct"]) if result["cap_pct"] is not None else "no_overlay"


def _overlay_summary(results: list[dict[str, Any]], baseline: dict[str, Any]) -> dict[str, Any]:
    statuses = Counter(result["status"] or "no_overlay" for result in results)
    caps = Counter(_band_key(result) for result in results)
    ceiling_changed = sum(
        1 for result in results if result["ceiling"] != int(baseline["ceiling_pct"])
    )
    recommendation_changed = sum(
        1 for result in results if result["recommendation"] != str(baseline["recommendation"])
    )
    return {
        "sessions": len(results),
        "status_counts": dict(sorted(statuses.items())),
        "cap_counts": dict(sorted(caps.items())),
        "applied": sum(1 for result in results if result["applied"]),
        "ceiling_changed_vs_baseline": ceiling_changed,
        "recommendation_changed_vs_baseline": recommendation_changed,
        "recommendation_changed_vs_baseline_pct": round(
            100.0 * recommendation_changed / len(results), 2
        )
        if results
        else 0.0,
    }


def _regime_indices(
    regime: dict[str, Any],
    dates: list[str],
    window_indices: list[int],
) -> list[int]:
    kind = regime["type"]
    if kind == "date_range":
        start, end = regime["start"], regime["end"]
        return [index for index in window_indices if start <= dates[index] <= end]
    if kind == "early_close_and_next":
        selected = set()
        for position, index in enumerate(window_indices):
            session = date.fromisoformat(dates[index])
            if market_calendar.is_early_close("XNYS", session):
                selected.add(index)
                if position + 1 < len(window_indices):
                    selected.add(window_indices[position + 1])
        return sorted(selected)
    raise ValueError(f"unsupported regime type: {kind}")


def _band_outcomes(
    indices: list[int],
    results: list[dict[str, Any]],
    position_by_index: dict[int, int],
    closes: list[float],
    horizons: list[int],
    threshold_pct: float,
) -> dict[str, Any]:
    bands: dict[str, list[int]] = {}
    for index in indices:
        result = results[position_by_index[index]]
        bands.setdefault(_band_key(result), []).append(index)
    return {
        band: summarize_outcomes(band_indices, closes, horizons, threshold_pct)
        for band, band_indices in sorted(bands.items())
    }


def run_replay(input_dir: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    source = manifest["source"]
    paths = {key: input_dir / relative for key, relative in source["files"].items()}
    for key, path in paths.items():
        if not path.is_file():
            raise SystemExit(
                f"Missing {path}. Run python3 scripts/fetch_exposure_overlay_inputs.py first."
            )
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != source["sha256"][key]:
            raise ValueError(f"{path}: SHA-256 does not match the manifest")
    sp_bars = load_bars(paths["sp500"])
    nq_bars = load_bars(paths["nasdaq"])
    _validate_bars(sp_bars, "sp500")
    _validate_bars(nq_bars, "nasdaq")
    dates = [bar["date"] for bar in sp_bars]
    if dates != [bar["date"] for bar in nq_bars]:
        raise ValueError("sp500 and nasdaq inputs must cover the same sessions")

    window = manifest["window"]
    window_indices = [
        index for index, session in enumerate(dates) if window["start"] <= session <= window["end"]
    ]
    if not window_indices:
        raise ValueError("window selects no sessions")
    warmup = window_indices[0]

    horizons = [int(value) for value in manifest["forward_horizons_sessions"]]
    threshold_pct = float(manifest["drawdown_event_threshold_pct"])
    baseline = manifest["baseline"]
    closes = [bar["close"] for bar in sp_bars]

    with _fast_calendar(date.fromisoformat(dates[0]), date.fromisoformat(dates[-1])):
        sp_snapshots = replay_snapshots(sp_bars)
        nq_snapshots = replay_snapshots(nq_bars)
        sp_dates = {session: index for index, session in enumerate(dates)}
        overlay_inputs = [
            build_overlay_input(index, sp_snapshots, nq_snapshots, sp_bars, nq_bars, sp_dates)
            for index in window_indices
        ]
        default_results = evaluate_overlay(overlay_inputs, baseline, {})
        position_by_index = {index: pos for pos, index in enumerate(window_indices)}

        regimes: dict[str, Any] = {}
        regime_indices: dict[str, list[int]] = {}
        for name, regime in manifest["regimes"].items():
            selected = _regime_indices(regime, dates, window_indices)
            regime_indices[name] = selected
            positions = [position_by_index[index] for index in selected]
            regime_results = [default_results[pos] for pos in positions]
            entry: dict[str, Any] = {
                "type": regime["type"],
                "description": regime["description"],
                "sessions": len(selected),
                "default_overlay": _overlay_summary(regime_results, baseline),
                "cap_band_outcomes": _band_outcomes(
                    selected, default_results, position_by_index, closes, horizons, threshold_pct
                ),
            }
            if regime["type"] == "date_range":
                entry["start"] = regime["start"]
                entry["end"] = regime["end"]
            else:
                entry["dates"] = [dates[index] for index in selected]
            regimes[name] = entry

        sensitivity: dict[str, Any] = {}
        for variant in sensitivity_variants():
            variant_results = evaluate_overlay(overlay_inputs, baseline, variant["overrides"])
            changed_ceiling = sum(
                1
                for default, other in zip(default_results, variant_results)
                if default["ceiling"] != other["ceiling"]
            )
            changed_recommendation = sum(
                1
                for default, other in zip(default_results, variant_results)
                if default["recommendation"] != other["recommendation"]
            )
            by_regime = {}
            for name, selected in regime_indices.items():
                positions = [position_by_index[index] for index in selected]
                regime_changed_ceiling = sum(
                    1
                    for pos in positions
                    if default_results[pos]["ceiling"] != variant_results[pos]["ceiling"]
                )
                regime_changed_recommendation = sum(
                    1
                    for pos in positions
                    if default_results[pos]["recommendation"]
                    != variant_results[pos]["recommendation"]
                )
                by_regime[name] = {
                    "changed_ceiling": regime_changed_ceiling,
                    "changed_ceiling_pct": round(100.0 * regime_changed_ceiling / len(positions), 2)
                    if positions
                    else 0.0,
                    "changed_recommendation": regime_changed_recommendation,
                }
            sensitivity[variant["name"]] = {
                "constant": variant["constant"],
                "change": variant["change"],
                "overrides": {
                    key: [list(item) if isinstance(item, tuple) else item for item in value]
                    if isinstance(value, tuple)
                    else value
                    for key, value in variant["overrides"].items()
                },
                "changed_ceiling": changed_ceiling,
                "changed_ceiling_pct": round(100.0 * changed_ceiling / len(window_indices), 2),
                "changed_recommendation": changed_recommendation,
                "changed_recommendation_pct": round(
                    100.0 * changed_recommendation / len(window_indices), 2
                ),
                "by_regime": by_regime,
            }

    return {
        "schema_version": 1,
        "inputs": {
            "source": source["provider"],
            "endpoint": source["endpoint"],
            "symbols": source["symbols"],
            "fetched_at": source["fetched_at"],
            "sha256": source["sha256"],
        },
        "window": {
            "start": dates[window_indices[0]],
            "end": dates[window_indices[-1]],
            "sessions": len(window_indices),
            "warmup_sessions_excluded": warmup,
        },
        "forward_horizons_sessions": horizons,
        "drawdown_event_threshold_pct": threshold_pct,
        "baseline": baseline,
        "default_constants": default_constants(),
        "default_overlay": _overlay_summary(default_results, baseline),
        "cap_band_outcomes": _band_outcomes(
            window_indices, default_results, position_by_index, closes, horizons, threshold_pct
        ),
        "regimes": regimes,
        "sensitivity": sensitivity,
    }


def _md_table(headers: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return lines


def render_summary(results: dict[str, Any]) -> str:
    window = results["window"]
    lines: list[str] = []
    lines.append("# Exposure overlay point-in-time replay")
    lines.append("")
    lines.append(
        f"- Inputs: {results['inputs']['source']} `{results['inputs']['endpoint']}`, "
        f"fetched {results['inputs']['fetched_at']} "
        f"({results['inputs']['symbols']['sp500']} and {results['inputs']['symbols']['nasdaq']})"
    )
    lines.append(
        f"- Window: {window['start']} through {window['end']} "
        f"({window['sessions']} sessions; {window['warmup_sessions_excluded']} warm-up sessions excluded)"
    )
    lines.append(
        f"- Baseline before the overlay: ceiling {results['baseline']['ceiling_pct']}%, "
        f"recommendation {results['baseline']['recommendation']}"
    )
    lines.append(
        f"- Forward horizons: {', '.join(str(h) for h in results['forward_horizons_sessions'])} "
        f"sessions; drawdown event threshold {results['drawdown_event_threshold_pct']}%"
    )
    lines.append("")

    default = results["default_overlay"]
    lines.append("## Default overlay distribution")
    lines.append("")
    lines.append(
        f"- Sessions with an applied overlay: {default['applied']} / {default['sessions']}"
    )
    lines.append(
        f"- Ceiling lowered vs baseline: {default['ceiling_changed_vs_baseline']} sessions; "
        f"recommendation changed vs baseline: {default['recommendation_changed_vs_baseline']} "
        f"sessions ({default['recommendation_changed_vs_baseline_pct']}%)"
    )
    lines.append("")
    lines.extend(
        _md_table(
            ["Status", "Sessions"],
            [[status, str(count)] for status, count in default["status_counts"].items()],
        )
    )
    lines.append("")
    lines.extend(
        _md_table(
            ["Cap band", "Sessions"],
            [[band, str(count)] for band, count in default["cap_counts"].items()],
        )
    )
    lines.append("")

    lines.append("## Forward outcomes per cap band (S&P 500 closes)")
    lines.append("")
    rows = []
    for band, horizons in results["cap_band_outcomes"].items():
        for horizon, stats in horizons.items():
            if not stats.get("n"):
                rows.append(
                    [band, horizon, "0", str(stats.get("pending", 0)), "-", "-", "-", "-", "-"]
                )
                continue
            rows.append(
                [
                    band,
                    horizon,
                    str(stats["n"]),
                    str(stats.get("pending", 0)),
                    f"{stats['mean_return_pct']:+.2f}%",
                    f"{stats['median_return_pct']:+.2f}%",
                    f"{stats['mean_worst_close_pct']:+.2f}%",
                    f"{stats['median_worst_close_pct']:+.2f}%",
                    f"{stats['drawdown_event_rate_pct']:.1f}% ({stats['drawdown_event_count']})",
                ]
            )
    lines.extend(
        _md_table(
            [
                "Cap band",
                "Horizon",
                "n",
                "Pending",
                "Mean return",
                "Median return",
                "Mean worst close",
                "Median worst close",
                "Drawdown event rate",
            ],
            rows,
        )
    )
    lines.append("")
    lines.append(
        "Pending sessions lack a full forward horizon (sessions near the end of the input)."
    )
    lines.append("")

    lines.append("## Regimes")
    lines.append("")
    rows = []
    for name, regime in results["regimes"].items():
        overlay = regime["default_overlay"]
        status_text = ", ".join(f"{k}={v}" for k, v in overlay["status_counts"].items())
        rows.append(
            [
                name,
                str(regime["sessions"]),
                status_text,
                str(overlay["recommendation_changed_vs_baseline"]),
                ", ".join(f"{k}={v}" for k, v in overlay["cap_counts"].items()),
            ]
        )
    lines.extend(
        _md_table(
            [
                "Regime",
                "Sessions",
                "Status counts",
                "Recommendation changed vs baseline",
                "Cap counts",
            ],
            rows,
        )
    )
    lines.append("")

    lines.append("## Sensitivity of the overlay outcome")
    lines.append("")
    rows = []
    for name, variant in results["sensitivity"].items():
        rows.append(
            [
                name,
                variant["constant"],
                f"{variant['change']:+d}",
                f"{variant['changed_ceiling']} ({variant['changed_ceiling_pct']}%)",
                f"{variant['changed_recommendation']} ({variant['changed_recommendation_pct']}%)",
            ]
        )
    lines.extend(
        _md_table(
            ["Variant", "Constant", "Change", "Changed ceiling", "Changed recommendation"],
            rows,
        )
    )
    lines.append("")
    lines.append("## Notes")
    lines.append("")
    lines.append(
        "- Each session is replayed with only the bars up to that session; forward outcomes are "
        "descriptive and never feed the replay."
    )
    lines.append(
        "- The caps remain uncalibrated IBD-inspired heuristics. This replay describes how the "
        "current constants behave on index history; it does not calibrate a probability or "
        "change the defaults."
    )
    lines.append(
        "- Index results are not generalized to ETFs; compare the distribution-day base rates "
        "in #676 before applying these bands to SPY or QQQ."
    )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=DEFAULT_INPUT_DIR,
        help="Directory holding manifest.json, inputs/, results.json and summary.md",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify committed results.json and summary.md match a fresh replay",
    )
    args = parser.parse_args(argv)
    manifest = json.loads((args.input_dir / "manifest.json").read_text(encoding="utf-8"))
    results = run_replay(args.input_dir, manifest)
    results_text = json.dumps(results, indent=2, sort_keys=True) + "\n"
    summary_text = render_summary(results)
    if args.check:
        committed_results = (args.input_dir / "results.json").read_text(encoding="utf-8")
        committed_summary = (args.input_dir / "summary.md").read_text(encoding="utf-8")
        drift = []
        if committed_results != results_text:
            drift.append("results.json")
        if committed_summary != summary_text:
            drift.append("summary.md")
        if drift:
            print("Exposure overlay replay drift: " + ", ".join(drift), file=sys.stderr)
            return 1
        print("OK: exposure overlay replay results match the committed snapshot")
        return 0
    (args.input_dir / "results.json").write_text(results_text, encoding="utf-8")
    (args.input_dir / "summary.md").write_text(summary_text, encoding="utf-8")
    print(f"wrote: {args.input_dir / 'results.json'}")
    print(f"wrote: {args.input_dir / 'summary.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
