#!/usr/bin/env python3
"""IBD Distribution Day Monitor — CLI entrypoint.

Workflow:
  1. Resolve config (default.yaml under config/, optional --config override).
  2. Fetch OHLCV for each symbol via FMP.
  3. Rebase via prepare_effective_history (as_of normalization).
  4. Detect, enrich, count active DDs (d5/d15/d25).
  5. Compute MA filters (21EMA / 50SMA) -> market_below_ma flag.
  6. Classify per-index risk and combine to overall risk.
  7. Generate portfolio action for the configured instrument.
  8. Write JSON + Markdown reports to --output-dir.

API key resolution order: --api-key > config.data.api_key > $FMP_API_KEY.
"""

from __future__ import annotations

import argparse
import math
import os
import sys
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path

# pyyaml may not be installed in all envs (pyproject does include it).
import yaml  # type: ignore

# Local imports — relative to scripts/ directory.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from _market_calendar import (
    CalendarDependencyMissingError,
    CalendarUnavailableError,
    previous_full_session_index,
)
from _report_provenance import capture, documented  # noqa: E402
from data_loader import (
    FMPPlanRestrictedError,
    build_fmp_client,
    coerce_close,
    fetch_ohlcv,
    normalize_history,
    validate_history_quality,
)  # noqa: E402
from distribution_day_tracker import (  # noqa: E402
    count_active_in_window,
    d25_percentile,
    detect_distribution_days,
    enrich_records,
)
from exposure_policy import generate_portfolio_action  # noqa: E402
from history_utils import AsOfNotFoundError, prepare_effective_history  # noqa: E402
from math_utils import calc_ema, calc_sma  # noqa: E402
from models import DDRecord, DistributionDayRule, IndexResult, PortfolioAction, RiskThresholds  # noqa: E402
from report_generator import write_json, write_markdown  # noqa: E402
from risk_classifier import classify_risk, combine_index_risks, highest_individual_risk  # noqa: E402
from session_sequence import SessionSequenceError, normalize_sessions  # noqa: E402

SKILL_ID = "ibd-distribution-day-monitor"
REPORT_PREFIX = "ibd_distribution_day_monitor"
RULE_VERSION = "ibd_dd_v1.0"
DEFAULT_CONFIG_PATH = HERE.parent / "config" / "default.yaml"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--symbols", default=None, help="Comma-separated, e.g. QQQ,SPY")
    p.add_argument("--lookback-days", type=int, default=None)
    p.add_argument("--instrument", default=None, help="TQQQ or QQQ")
    p.add_argument("--current-exposure", type=int, default=None)
    p.add_argument("--base-trailing-stop", type=int, default=None)
    p.add_argument("--as-of", default=None, help="YYYY-MM-DD; default = latest session")
    p.add_argument("--config", default=None)
    p.add_argument("--api-key", default=None)
    p.add_argument("--output-dir", default="reports/")
    p.add_argument(
        "--stalling-dd",
        default=None,
        help="on/off: count stalling days as distribution days (default off; "
        "falls back to FTD_STALLING_DD)",
    )
    p.add_argument(
        "--stalling-max-gain-pct",
        default=None,
        help="max gain of a stalling day in percent, 0..1.0 (default 0.4; "
        "falls back to FTD_STALLING_MAX_GAIN_PCT)",
    )
    p.add_argument(
        "--stalling-require-lower-half",
        default=None,
        help="on/off: a stalling day must close in the lower half of its range "
        "(default on; falls back to FTD_STALLING_REQUIRE_LOWER_HALF)",
    )
    return p.parse_args(argv)


class ConfigError(ValueError):
    """A configuration-shape diagnostic that never embeds file contents."""


def load_config(path: str | None) -> dict:
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not config_path.exists():
        raise FileNotFoundError(f"config not found: {config_path}")
    with open(config_path, encoding="utf-8") as f:
        try:
            config = yaml.safe_load(f)
        except UnicodeError:
            raise
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            # SafeLoader's scalar constructors can raise plain Python errors
            # (e.g. !!int/!!bool/!!timestamp). Their text may expose a key.
            raise ConfigError("invalid YAML value or excessive nesting") from None
    if config is None:
        return {}  # Preserve empty/comment-only/null YAML as default configuration.
    if not isinstance(config, dict):
        raise ConfigError("top-level YAML must be a mapping (key/value pairs)")
    for field in ("data", "strategy_context"):
        value = config.get(field)
        if value is None:
            if field in config:
                config[field] = {}
        elif not isinstance(value, dict):
            raise ConfigError(f"{field} must be a mapping or null")
    indexes = config.get("indexes")
    if indexes is not None:
        if not isinstance(indexes, list):
            raise ConfigError("indexes must be a list or null")
        for index, entry in enumerate(indexes):
            if not isinstance(entry, dict):
                raise ConfigError(f"indexes[{index}] must be a mapping")
            symbol = entry.get("symbol")
            if not isinstance(symbol, str) or not symbol.strip():
                raise ConfigError(f"indexes[{index}].symbol must be a non-empty string")
    return config


def resolve_api_key(cli_key: str | None, config: dict) -> str:
    """API key precedence: CLI > config.data.api_key > $FMP_API_KEY."""
    if cli_key:
        return cli_key
    cfg_key = ((config.get("data") or {}).get("api_key")) or None
    if cfg_key:
        return cfg_key
    env_key = os.getenv("FMP_API_KEY")
    if env_key:
        return env_key
    raise ValueError("FMP API key required. Pass --api-key or set FMP_API_KEY env var.")


STALLING_MAX_GAIN_RANGE = (0.0, 1.0)


def _stalling_warn(message: str) -> None:
    print(f"ibd-distribution-day-monitor: {message}", file=sys.stderr)


def resolve_stalling_options(args: argparse.Namespace | None = None, environ=None) -> dict:
    """Stalling-day options: a CLI flag wins, then the FTD_STALLING_* environment variable.

    An invalid value warns on stderr and uses the default (off / 0.4 / on).
    """
    environ = os.environ if environ is None else environ

    def pick(flag_name: str, env_name: str):
        value = getattr(args, flag_name, None) if args is not None else None
        if value is not None:
            return value, f"--{flag_name.replace('_', '-')}"
        value = environ.get(env_name)
        return (value if value not in (None, "") else None), env_name

    options = {
        "stalling_dd": False,
        "stalling_max_gain_pct": 0.4,
        "stalling_require_lower_half": True,
    }
    for key, flag, env, default in (
        ("stalling_dd", "stalling_dd", "FTD_STALLING_DD", False),
        (
            "stalling_require_lower_half",
            "stalling_require_lower_half",
            "FTD_STALLING_REQUIRE_LOWER_HALF",
            True,
        ),
    ):
        raw, source = pick(flag, env)
        if raw is None:
            continue
        text = str(raw).strip().lower()
        if text in ("on", "off"):
            options[key] = text == "on"
        else:
            _stalling_warn(
                f"invalid {source}={raw!r} (use on or off); using {'on' if default else 'off'}"
            )
    raw, source = pick("stalling_max_gain_pct", "FTD_STALLING_MAX_GAIN_PCT")
    if raw is not None:
        try:
            gain = float(raw)
        except ValueError:
            gain = None
        if gain is not None and STALLING_MAX_GAIN_RANGE[0] <= gain <= STALLING_MAX_GAIN_RANGE[1]:
            options["stalling_max_gain_pct"] = gain
        else:
            _stalling_warn(f"invalid {source}={raw!r} (use a number 0..1.0); using 0.4")
    return options


def _build_rule(config: dict) -> DistributionDayRule:
    rule_cfg = config.get("distribution_day_rule") or {}
    return DistributionDayRule(
        min_decline_pct=rule_cfg.get("min_decline_pct", -0.002),
        expiration_sessions=rule_cfg.get("expiration_sessions", 25),
        invalidation_gain_pct=rule_cfg.get("invalidation_gain_pct", 0.05),
        invalidation_price_source=rule_cfg.get("invalidation_price_source", "high"),
    )


def _build_thresholds(config: dict) -> RiskThresholds:
    t_cfg = config.get("risk_thresholds") or {}
    high = t_cfg.get("high") or {}
    severe = t_cfg.get("severe") or {}
    return RiskThresholds(
        caution_d25=(t_cfg.get("caution") or {}).get("d25_count", 3),
        high_d25=high.get("d25_count", 5),
        high_d15=high.get("d15_count", 3),
        high_d5=high.get("d5_count", 2),
        severe_d25=severe.get("d25_count", 6),
        severe_d15=severe.get("d15_count", 4),
        severe_ma_d25=severe.get("severe_ma_d25", 5),
    )


def _required_min_sessions(config: dict, rule: DistributionDayRule) -> int:
    lookback = config.get("lookback_days", 80)
    ma_cfg = config.get("moving_average_filters") or {}
    sma_periods = ma_cfg.get("sma_periods") or []
    ema_periods = ma_cfg.get("ema_periods") or []
    return max(
        int(lookback),
        max(sma_periods, default=0),
        max(ema_periods, default=0),
        rule.expiration_sessions + 2,
    )


def _compute_ma_filters(effective_history: list[dict], ma_cfg: dict) -> tuple[dict, list[str]]:
    """Compute close_above_21ema, close_above_50sma, market_below_21ema_or_50ma."""
    audit_flags: list[str] = []
    if not ma_cfg.get("enabled", True) or not effective_history:
        return {
            "close_above_21ema": None,
            "close_above_50sma": None,
            "market_below_21ema_or_50ma": None,
        }, audit_flags

    closes = [coerce_close(row.get("close")) for row in effective_history]
    today_close = closes[0]

    ema_period = (ma_cfg.get("ema_periods") or [21])[0]
    sma_period = (ma_cfg.get("sma_periods") or [50])[0]

    def _ma_or_none(fn, period):
        consumed = closes if fn is calc_ema else closes[:period]
        if period < 1 or len(closes) < period or any(v is None for v in consumed):
            return None
        try:
            value = fn(closes, period)
        except (ValueError, OverflowError):
            value = None
        if value is None or not math.isfinite(value):
            audit_flags.append("non_finite_moving_average")
            return None
        return value

    ema_val = _ma_or_none(calc_ema, ema_period)
    sma_val = _ma_or_none(calc_sma, sma_period)

    close_above_ema = (today_close > ema_val) if ema_val is not None else None
    close_above_sma = (today_close > sma_val) if sma_val is not None else None

    if close_above_ema is None or close_above_sma is None:
        audit_flags.append("insufficient_data_for_moving_average")
        market_below = None
    else:
        # market_below = True only when close is below BOTH MAs
        market_below = (not close_above_ema) and (not close_above_sma)

    return {
        "close_above_21ema": close_above_ema,
        "close_above_50sma": close_above_sma,
        "market_below_21ema_or_50ma": market_below,
    }, audit_flags


def _record_to_dict(r: DDRecord, with_kind: bool = False) -> dict:
    """Output dict; ``kind`` is only emitted when stalling days are enabled."""
    out = asdict(r)
    if not with_kind:
        out.pop("kind", None)
    return out


def _today_dict(effective_history: list[dict], records: list[DDRecord]) -> dict:
    """Return summary fields for the evaluation session."""
    if not effective_history:
        return {}
    today = effective_history[0]
    yesterday = effective_history[1] if len(effective_history) > 1 else None
    reference = None
    reference_basis = "unavailable"
    if yesterday is not None:
        session_dates = [row.get("date") for row in effective_history]
        reference_idx, reference_basis = previous_full_session_index(
            "XNYS", session_dates, 0, order="most_recent_first"
        )
        if reference_idx is not None:
            reference = effective_history[reference_idx]
    pct_change = None
    volume_change_pct = None
    if yesterday and today.get("close") and yesterday.get("close"):
        pct_change = today["close"] / yesterday["close"] - 1
        if not math.isfinite(pct_change):
            pct_change = None
    if reference and today.get("volume") and reference.get("volume"):
        volume_change_pct = today["volume"] / reference["volume"] - 1
    result = {
        "date": today.get("date"),
        "close": today.get("close"),
        "previous_close": yesterday.get("close") if yesterday else None,
        "pct_change": pct_change,
        "volume": today.get("volume"),
        "previous_volume": reference.get("volume") if reference else None,
        "volume_change_pct": volume_change_pct,
    }
    if reference is not None and reference_basis == "previous_full_session":
        result["volume_reference"] = reference_basis
        result["volume_reference_date"] = reference.get("date")
    return result


def _build_explanation(symbol: str, d5: int, d15: int, d25: int, risk: str, today_dd: bool) -> str:
    parts = []
    parts.append(
        f"{symbol}は本日{'Distribution Day該当' if today_dd else 'Distribution Day非該当'}。"
    )
    parts.append(f"5/15/25セッション経過以内の有効Distribution Dayはそれぞれ {d5}/{d15}/{d25} 件。")
    parts.append(f"リスク判定: {risk}。")
    return " ".join(parts)


def _build_cluster_state(d5: int, d15: int, d25: int) -> dict:
    return {
        "has_d5_cluster": d5 >= 2,
        "has_d15_cluster": d15 >= 3,
        "has_d25_cluster": d25 >= 5,
        "cluster_description": (f"5/15/25セッション経過以内: {d5}/{d15}/{d25}"),
    }


def _dedupe_flags(
    dropped: list[dict], sessions: int, required_min: int, audit_flags: list[str]
) -> list[str]:
    """Flags for dropped duplicates; the lookback minimum is rechecked after the drop."""
    if not dropped:
        return []
    flags = ["duplicate_sessions_dropped"]
    if sessions < required_min and "insufficient_lookback" not in audit_flags:
        flags.append("insufficient_lookback")
    return flags


def _mark_unavailable(
    symbol: str,
    reason: str,
    flag: str,
    exc: Exception,
    symbols_unavailable: list[dict],
    audit_flags: list[str],
) -> None:
    """Record a symbol that cannot be evaluated, its audit flag and a warning."""
    symbols_unavailable.append({"symbol": symbol, "reason": reason, "detail": str(exc)})
    if flag not in audit_flags:
        audit_flags.append(flag)
    print(f"WARNING: {symbol} cannot be evaluated: {exc}", file=sys.stderr)


def analyze_index(
    symbol: str,
    benchmark_name: str,
    history: list[dict],
    config: dict,
    rule: DistributionDayRule,
    thresholds: RiskThresholds,
    as_of: str | None,
) -> tuple[IndexResult, list[str]]:
    """Run the full per-index pipeline and return the IndexResult."""
    required_min = _required_min_sessions(config, rule)
    effective_history, hist_audit = prepare_effective_history(history, as_of, required_min)
    audit_flags = list(hist_audit.get("audit_flags", []))
    # One bar per trading day (#921): drop exact duplicates, reject ambiguous sequences.
    effective_history, sequence = normalize_sessions(effective_history)
    if sequence["error"]:
        raise SessionSequenceError(sequence["error"])
    sequence_skipped = [
        {"date": d, "reason": "duplicate_session_dropped"} for d in sequence["dropped_duplicates"]
    ]
    audit_flags.extend(
        _dedupe_flags(sequence_skipped, len(effective_history), required_min, audit_flags)
    )
    quality_flags, quality_skipped = validate_history_quality(effective_history)
    audit_flags.extend(quality_flags)
    effective_history = normalize_history(effective_history)
    if any(item["reason"] in {"missing_close", "invalid_close"} for item in quality_skipped):
        audit_flags.append("invalid_close_data")

    raw_records, skipped = detect_distribution_days(effective_history, rule)
    records = enrich_records(raw_records, effective_history, rule)
    skipped = sequence_skipped + quality_skipped + skipped
    for i, row in enumerate(effective_history[:-1]):
        close, previous = row["close"], effective_history[i + 1]["close"]
        if close is not None and previous is not None and not math.isfinite(close / previous - 1):
            skipped.append({"date": row.get("date"), "reason": "non_finite_price_change"})
            audit_flags.append("non_finite_price_arithmetic")
    for record in records:
        if record.invalidation_price is None:
            skipped.append({"date": record.date, "reason": "non_finite_invalidation_price"})
            audit_flags.append("non_finite_price_arithmetic")

    active = [r for r in records if r.status == "active"]
    removed = [r for r in records if r.status != "active"]

    d5 = count_active_in_window(records, 5)
    d15 = count_active_in_window(records, 15)
    d25 = count_active_in_window(records, 25)

    ma_cfg = config.get("moving_average_filters") or {}
    trend_filters, ma_flags = _compute_ma_filters(effective_history, ma_cfg)
    audit_flags.extend(ma_flags)
    if "non_finite_moving_average" in ma_flags:
        skipped.append(
            {"date": effective_history[0].get("date"), "reason": "non_finite_moving_average"}
        )

    market_below = trend_filters.get("market_below_21ema_or_50ma")
    risk = classify_risk(d5, d15, d25, market_below, thresholds)

    today_is_dd = any(r.dd_index == 0 and r.status == "active" for r in records)
    explanation = _build_explanation(symbol, d5, d15, d25, risk, today_is_dd)

    result = IndexResult(
        symbol=symbol,
        benchmark_name=benchmark_name,
        is_distribution_day_today=today_is_dd,
        today=_today_dict(effective_history, records),
        d5_count=d5,
        d15_count=d15,
        d25_count=d25,
        active_distribution_days=[_record_to_dict(r, rule.stalling_dd) for r in active],
        removed_distribution_days=[_record_to_dict(r, rule.stalling_dd) for r in removed],
        risk_level=risk,
        cluster_state=_build_cluster_state(d5, d15, d25),
        trend_filters=trend_filters,
        explanation=explanation,
        skipped_sessions=skipped,
        d25_percentile=d25_percentile(d25, effective_history, records, rule),
    )
    return result, audit_flags


def _resolve_risk(results: list[IndexResult]) -> tuple[str, str, dict]:
    """Return aggregate risk, risk for exposure limits and effective session evidence."""
    # Session validation accepts time suffixes. Compare the same ISO day
    # after --as-of slicing and duplicate removal, regardless of symbol order.
    dates = {r.symbol: str(r.today["date"])[:10] for r in results}
    latest = max(dates.values())
    lagging = sorted(symbol for symbol, day in dates.items() if day < latest)
    audit = {
        "as_of_resolved": None if lagging else latest,
        "session_dates": dates,
        "lagging_symbols": lagging,
    }
    if lagging:
        # Do not combine signals across sessions. Keep protective reductions
        # and tighter stops justified by any one of the observed readings.
        return "UNAVAILABLE", highest_individual_risk(results), audit
    risk = combine_index_risks(results)
    return risk, risk, audit


def _block_adds(
    action: PortfolioAction, audit_flags: list[str], *, mismatched: bool, incomplete: bool
) -> None:
    """Cap increases without overriding an existing exposure cut or stop."""
    if not mismatched and not incomplete:
        return
    audit_flags.append("incomplete_price_evidence_no_adds")
    if action.exposure_delta_pct > 0 or (mismatched and action.exposure_delta_pct == 0):
        action.target_exposure_pct = action.current_exposure_pct
        action.exposure_delta_pct = 0
        if action.recommended_action == "HOLD_OR_FOLLOW_BASE_STRATEGY":
            action.recommended_action = "AVOID_NEW_ADDS"


def build_payload(
    config: dict,
    rule: DistributionDayRule,
    thresholds: RiskThresholds,
    index_results: list[IndexResult],
    overall_risk: str,
    portfolio_action: dict,
    aggregate_audit: dict,
) -> dict:
    """Assemble the final JSON payload."""
    primary = next((r.symbol for r in index_results if r.symbol == "QQQ"), None)
    if primary is None and index_results:
        primary = index_results[0].symbol

    return {
        "market_distribution_state": {
            "as_of": aggregate_audit.get("as_of_resolved"),
            "generated_at": aggregate_audit.get("generated_at"),
            "overall_risk_level": overall_risk,
            "primary_signal_symbol": None if overall_risk == "UNAVAILABLE" else primary,
            "index_results": [_index_result_to_dict(r) for r in index_results],
        },
        "portfolio_action": portfolio_action,
        "rule_evaluation": {
            "rule_version": RULE_VERSION,
            "distribution_day_rule": {
                "min_decline_pct": rule.min_decline_pct,
                "expiration_sessions": rule.expiration_sessions,
                "invalidation_gain_pct": rule.invalidation_gain_pct,
                "invalidation_price_source": rule.invalidation_price_source,
                **(
                    {
                        "stalling_dd": True,
                        "stalling_max_gain_pct": rule.stalling_max_gain_pct,
                        "stalling_require_lower_half": rule.stalling_require_lower_half,
                    }
                    if rule.stalling_dd
                    else {}
                ),
            },
            "thresholds_used": {
                "caution_d25": thresholds.caution_d25,
                "high_d25": thresholds.high_d25,
                "high_d15": thresholds.high_d15,
                "high_d5": thresholds.high_d5,
                "severe_d25": thresholds.severe_d25,
                "severe_d15": thresholds.severe_d15,
                "severe_ma_d25": thresholds.severe_ma_d25,
            },
        },
        "audit": aggregate_audit,
    }


def _index_result_to_dict(r: IndexResult) -> dict:
    return asdict(r)


@capture
def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config_path = Path(args.config) if args.config else DEFAULT_CONFIG_PATH
    try:
        config = load_config(args.config)
    except OSError as exc:
        print(
            f"ERROR: cannot read configuration {config_path} ({type(exc).__name__}).",
            file=sys.stderr,
        )
        return 1
    except UnicodeError:
        print(f"ERROR: configuration {config_path} must be UTF-8 YAML.", file=sys.stderr)
        return 1
    except yaml.YAMLError as exc:
        # Parser exception text includes source snippets, potentially API keys.
        mark = getattr(exc, "problem_mark", None)
        location = f" (line {mark.line + 1}, column {mark.column + 1})" if mark else ""
        print(f"ERROR: configuration {config_path} has invalid YAML{location}.", file=sys.stderr)
        return 1
    except ConfigError as exc:
        print(f"ERROR: invalid configuration {config_path}: {exc}.", file=sys.stderr)
        return 1

    # CLI overrides
    if args.symbols:
        config["symbols_override"] = [s.strip() for s in args.symbols.split(",") if s.strip()]
    if args.lookback_days is not None:
        config["lookback_days"] = args.lookback_days
    if args.instrument:
        config.setdefault("strategy_context", {})["instrument"] = args.instrument
    if args.current_exposure is not None:
        config.setdefault("strategy_context", {})["current_exposure_pct"] = args.current_exposure
    if args.base_trailing_stop is not None:
        config.setdefault("strategy_context", {})["base_trailing_stop_pct"] = (
            args.base_trailing_stop
        )

    # Symbols / benchmark mapping
    indexes_cfg: list[dict] = config.get("indexes") or [
        {"symbol": "QQQ", "benchmark_name": "QQQ (Nasdaq-100 ETF proxy; not Nasdaq Composite)"},
        {"symbol": "SPY", "benchmark_name": "SPY (S&P 500 ETF proxy)"},
    ]
    if config.get("symbols_override"):
        wanted = {s.upper() for s in config["symbols_override"]}
        indexes_cfg = [i for i in indexes_cfg if i["symbol"].upper() in wanted] or [
            {"symbol": s, "benchmark_name": f"{s} proxy"} for s in config["symbols_override"]
        ]

    # Known ETFs must never inherit an ambiguous index label from config.
    identities = {
        "QQQ": "QQQ (Nasdaq-100 ETF proxy; not Nasdaq Composite)",
        "SPY": "SPY (S&P 500 ETF proxy)",
        "^IXIC": "Nasdaq Composite (^IXIC)",
        "^GSPC": "S&P 500 (^GSPC)",
    }
    indexes_cfg = [
        dict(
            item,
            instrument_name=identities.get(
                item["symbol"].upper(), item.get("benchmark_name", item["symbol"])
            ),
        )
        for item in indexes_cfg
    ]

    # FMP client
    try:
        api_key = resolve_api_key(args.api_key, config)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    client = build_fmp_client(api_key=api_key)

    rule = replace(_build_rule(config), **resolve_stalling_options(args))
    thresholds = _build_thresholds(config)
    lookback = int(config.get("lookback_days", 80))

    aggregate_audit_flags: list[str] = []
    symbols_loaded: list[str] = []
    skipped_sessions_all: list[dict] = []
    index_results: list[IndexResult] = []
    incomplete_price_evidence = False
    symbols_unavailable: list[dict] = []

    for entry in indexes_cfg:
        symbol = entry["symbol"]
        benchmark = entry.get("benchmark_name") or f"{symbol} Proxy"
        try:
            history, fetch_audit = fetch_ohlcv(client, symbol, days=lookback + 5)
        except FMPPlanRestrictedError as exc:
            _mark_unavailable(
                symbol,
                "plan_gated",
                "plan_gated_symbols",
                exc,
                symbols_unavailable,
                aggregate_audit_flags,
            )
            continue
        # Effective-history quality is audited by analyze_index after as-of slicing.
        if not history and args.as_of is None:
            aggregate_audit_flags.extend(fetch_audit.get("audit_flags", []))
            continue

        try:
            result, idx_flags = analyze_index(
                symbol=symbol,
                benchmark_name=benchmark,
                history=history,
                config=config,
                rule=rule,
                thresholds=thresholds,
                as_of=args.as_of,
            )
        except AsOfNotFoundError as exc:
            print(f"ERROR: {symbol}: {exc}", file=sys.stderr)
            return 1
        except SessionSequenceError as exc:
            # One bar per trading day (#921): an unresolvable history is unavailable.
            _mark_unavailable(
                symbol,
                "session_sequence_error",
                "session_sequence_error",
                exc,
                symbols_unavailable,
                aggregate_audit_flags,
            )
            incomplete_price_evidence = True
            continue
        except CalendarDependencyMissingError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        except CalendarUnavailableError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        symbols_loaded.append(symbol)

        # Normalization replaces invalid prices with None. Restore the original
        # safe reason only for dates already present in the effective analysis.
        invalid_close_dates = {
            item["date"]
            for item in fetch_audit.get("skipped_sessions", [])
            if item["reason"] == "invalid_close"
        }
        for item in result.skipped_sessions:
            if item["reason"] == "missing_close" and item["date"] in invalid_close_dates:
                item["reason"] = "invalid_close"
        aggregate_audit_flags.extend(idx_flags)
        incomplete_price_evidence |= bool(
            {
                "invalid_close_data",
                "non_finite_price_arithmetic",
                "non_finite_moving_average",
            }.intersection(idx_flags)
        )
        skipped_sessions_all.extend(result.skipped_sessions)
        index_results.append(result)

    if not index_results:
        print("ERROR: no symbols loaded", file=sys.stderr)
        return 1

    overall_risk, policy_risk, session_audit = _resolve_risk(index_results)
    lagging = session_audit["lagging_symbols"]

    strategy_ctx = config.get("strategy_context") or {}
    instrument = strategy_ctx.get("instrument", "TQQQ")
    current_exposure = int(strategy_ctx.get("current_exposure_pct", 100))
    base_trail = int(strategy_ctx.get("base_trailing_stop_pct", 10))
    portfolio_action_obj = generate_portfolio_action(
        risk_level=policy_risk,
        instrument=instrument,
        current_exposure_pct=current_exposure,
        base_trailing_stop_pct=base_trail,
    )

    if lagging:
        aggregate_audit_flags.append("session_date_mismatch")
        portfolio_action_obj.rationale += (
            f" Session dates differ. Only individual risk readings (highest: {policy_risk})"
            " inform reductions and stop limits. Do not increase exposure until dates align."
        )
    if incomplete_price_evidence:
        portfolio_action_obj.rationale += (
            " Price evidence is incomplete; observed DD counts and risk may understate risk."
            " Do not increase exposure until valid close evidence is available."
        )
    _block_adds(
        portfolio_action_obj,
        aggregate_audit_flags,
        mismatched=bool(lagging),
        incomplete=incomplete_price_evidence,
    )

    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    aggregate_audit = {
        "data_source": "fmp",
        "rule_version": RULE_VERSION,
        **session_audit,
        "lookback_days": lookback,
        "symbols_requested": [i["symbol"] for i in indexes_cfg],
        "symbols_loaded": symbols_loaded,
        "symbols_unavailable": symbols_unavailable,
        "instrument_identity": indexes_cfg,
        "skipped_sessions": skipped_sessions_all,
        "audit_flags": sorted(set(aggregate_audit_flags)),
        "generated_at": generated_at,
        "config_snapshot": {
            "data": config.get("data"),
            "lookback_days": lookback,
            "moving_average_filters": config.get("moving_average_filters"),
            "strategy_context": strategy_ctx,
        },
    }

    payload = build_payload(
        config=config,
        rule=rule,
        thresholds=thresholds,
        index_results=index_results,
        overall_risk=overall_risk,
        portfolio_action=asdict(portfolio_action_obj),
        aggregate_audit=aggregate_audit,
    )

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    json_path = output_dir / f"{REPORT_PREFIX}_{timestamp}.json"
    md_path = output_dir / f"{REPORT_PREFIX}_{timestamp}.md"
    write_json(documented(payload), json_path)
    write_markdown(payload, md_path)
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
