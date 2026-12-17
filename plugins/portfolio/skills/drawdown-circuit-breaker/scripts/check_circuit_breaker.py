#!/usr/bin/env python3
"""
Drawdown Circuit Breaker - account-level risk gate for new trade risk.

Reads trader-memory-core thesis YAML files, aggregates realized P&L from each
thesis status_history ledger, and emits a TRADING_ALLOWED / COOLDOWN / HALTED
decision for today's new entries.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

# Keep sibling imports working for direct CLI execution and importlib-based
# workflow replay tests that do not add this directory to ``sys.path``.
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _market_calendar import (
    CalendarDependencyMissingError,
    next_session_after,
    next_session_on_or_after,
)

ET = ZoneInfo("America/New_York")
TERMINAL_STATUSES = {"CLOSED", "INVALIDATED"}
THESIS_STATUSES = {"IDEA", "ENTRY_READY", "ACTIVE", "PARTIALLY_CLOSED", *TERMINAL_STATUSES}
REQUIRED_HISTORY_STATUSES = {"ACTIVE", "PARTIALLY_CLOSED", *TERMINAL_STATUSES}
RECOMMENDATION_RANK = {"TRADING_ALLOWED": 0, "COOLDOWN": 1, "HALTED": 2}
DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PRODUCER_UTC_MIDNIGHT_RE = re.compile(
    r"^(?P<day>\d{4}-\d{2}-\d{2})T00:00:00(?:\.0+)?(?:Z|\+00:00)$"
)
RECOVERABLE_DATA_WARNING_PREFIXES = ("Inferred missing realized_pnl from outcome.pnl_dollars",)
LEDGER_EVENT_FIELDS = {"shares_sold", "quantity_sold", "price", "proceeds"}


@dataclass(frozen=True)
class CircuitConfig:
    max_daily_loss_pct: float | Decimal = 2.0
    losing_streak_n: int = 2
    cooldown_hours: float = 24.0
    weekly_drawdown_pct: float | Decimal = 5.0
    monthly_drawdown_pct: float | Decimal = 8.0


@dataclass(frozen=True)
class LedgerEntry:
    realized_pnl: float | Decimal
    at: datetime


@dataclass(frozen=True)
class TerminalResult:
    pnl: float | Decimal
    event_key: str
    event_at: datetime | None
    thesis_id: str
    ticker: str


def _positive_finite_decimal(value: Any, *, name: str) -> Decimal:
    """Parse a positive finite risk input or raise a user-facing error."""
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number, not a boolean")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} must be a number") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{name} must be finite")
    if parsed <= 0:
        raise ValueError(f"{name} must be positive")
    # The float check bounds the supported range, not the input precision.
    return Decimal(str(value))


def _finite_number(value: Any, *, name: str) -> float | Decimal:
    """Parse an already-typed finite P&L number without bool/string coercion."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError(f"{name} must be an int or float")
    try:
        if not math.isfinite(value):
            raise ValueError(f"{name} must be finite; non-finite values are not allowed")
        if isinstance(value, Decimal):
            if not value:
                return 0
            if not float(value):
                raise ValueError(f"{name} is too small to represent")
        return value
    except OverflowError as exc:
        raise ValueError(f"{name} must be finite; non-finite values are not allowed") from exc


def _positive_int(value: Any, *, name: str) -> int:
    """Require an exact positive integer without boolean or float coercion."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if value < 1:
        raise ValueError(f"{name} must be at least 1")
    return value


def _positive_finite_arg(value: str) -> Decimal:
    try:
        return _positive_finite_decimal(value, name="value")
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _warning_blocks_new_risk(warning: str) -> bool:
    """Return whether a data warning means risk inputs were lost or conflicted."""
    return not warning.startswith(RECOVERABLE_DATA_WARNING_PREFIXES)


def _is_ledger_event_missing_pnl(event: dict[str, Any]) -> bool:
    """Identify trim/final-leg events that must carry realized_pnl."""
    return event.get("status") == "PARTIALLY_CLOSED" or bool(LEDGER_EVENT_FIELDS & event.keys())


def _parseable_history_event_error(event: Any) -> str | None:
    if not isinstance(event, dict):
        return "status_history event expected object"
    status = event.get("status")
    if status not in THESIS_STATUSES:
        return f"missing or unrecognized status: {status!r}"
    try:
        _parse_event_datetime(event.get("at"))
    except ValueError as exc:
        return f"invalid at: {exc}"
    return None


def _validate_open_thesis_fields(data: dict, *, status: str) -> None:
    entry = data.get("entry")
    if not isinstance(entry, dict):
        raise ValueError(f"{status} thesis requires entry")
    if entry.get("actual_price") is None:
        raise ValueError(f"{status} thesis requires entry.actual_price")
    _finite_number(entry["actual_price"], name="entry.actual_price")
    if entry.get("actual_date") is None:
        raise ValueError(f"{status} thesis requires entry.actual_date")
    _parse_event_datetime(entry["actual_date"])
    if status == "PARTIALLY_CLOSED":
        position = data.get("position")
        if not isinstance(position, dict) or not position:
            raise ValueError(f"{status} thesis requires position")


def _exact_amount(value: float | Decimal) -> Fraction:
    """Use source decimals directly and the decimal spelling of Python floats."""
    return Fraction(str(value)) if isinstance(value, float) else Fraction(value)


def _loss_threshold(
    account_size: float | Decimal, percentage: float | Decimal, *, name: str
) -> Fraction:
    """Preserve sub-cent limits and reject non-reportable dollar thresholds."""
    # Keep the existing float range checks, but never compare P&L to the
    # binary product (e.g. 10007 * 0.02 lands just above 200.14).
    probe = float(account_size) * (float(percentage) / 100.0)
    if not math.isfinite(probe) or probe <= 0:
        raise ValueError(f"{name} derived threshold must be positive and finite")
    return _exact_amount(account_size) * _exact_amount(percentage) / 100


def _format_amount(amount: float | Decimal | Fraction) -> str:
    """Keep extra digits when two decimal places would hide a boundary."""
    value = float(amount)
    if isinstance(amount, Fraction) and _exact_amount(value) != amount:
        # These fractions come from decimal inputs. The denominator contains
        # only factors of two and five, so its bit length bounds decimal places.
        with localcontext() as context:
            context.prec = amount.numerator.bit_length() + amount.denominator.bit_length()
            return str(Decimal(amount.numerator) / Decimal(amount.denominator))
    if isinstance(amount, Decimal) and Decimal(str(value)) != amount:
        return str(amount)
    return f"{value:.2f}" if round(value, 2) == value else str(value)


def _parse_datetime(
    value: Any,
    *,
    default_tz: ZoneInfo | timezone = timezone.utc,
) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected non-empty datetime string")
    normalized = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        parsed_date = date.fromisoformat(normalized)
        parsed = datetime.combine(parsed_date, time.min)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=default_tz)
    return parsed


def _parse_event_datetime(value: Any) -> datetime:
    """Parse trader-memory-core event timestamps into ET accounting time.

    trader-memory-core widens bare dates (for example trim --date 2026-07-02)
    to 2026-07-02T00:00:00+00:00. Treat that producer artifact as the named
    ET accounting date instead of the prior ET evening.
    """
    if isinstance(value, str):
        stripped = value.strip()
        match = PRODUCER_UTC_MIDNIGHT_RE.match(stripped)
        if match:
            return datetime.combine(date.fromisoformat(match.group("day")), time.min, tzinfo=ET)
    return _parse_datetime(value).astimezone(ET)


def parse_as_of(value: str | None) -> datetime:
    if not value:
        return datetime.now(ET)
    stripped = value.strip()
    if DATE_ONLY_RE.match(stripped):
        return datetime.combine(date.fromisoformat(stripped), time.max, tzinfo=ET)
    parsed = _parse_datetime(value, default_tz=ET)
    return parsed.astimezone(ET)


def _load_config_file(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    with path.open(encoding="utf-8") as f:
        data = json.load(f, parse_float=Decimal)
    if not isinstance(data, dict):
        raise ValueError("--config must be a JSON object")
    allowed_keys = set(asdict(CircuitConfig()))
    unknown_keys = sorted(set(data) - allowed_keys)
    if unknown_keys:
        raise ValueError(f"Unknown config key(s): {', '.join(unknown_keys)}")
    return data


def build_config(args: argparse.Namespace) -> CircuitConfig:
    raw = asdict(CircuitConfig())
    raw.update(_load_config_file(args.config))
    cli_overrides = {
        "max_daily_loss_pct": args.max_daily_loss_pct,
        "losing_streak_n": args.losing_streak_n,
        "cooldown_hours": args.cooldown_hours,
        "weekly_drawdown_pct": args.weekly_drawdown_pct,
        "monthly_drawdown_pct": args.monthly_drawdown_pct,
    }
    raw.update({key: value for key, value in cli_overrides.items() if value is not None})
    config = CircuitConfig(
        max_daily_loss_pct=_positive_finite_decimal(
            raw["max_daily_loss_pct"], name="max_daily_loss_pct"
        ),
        losing_streak_n=_positive_int(raw["losing_streak_n"], name="losing_streak_n"),
        cooldown_hours=float(
            _positive_finite_decimal(raw["cooldown_hours"], name="cooldown_hours")
        ),
        weekly_drawdown_pct=_positive_finite_decimal(
            raw["weekly_drawdown_pct"], name="weekly_drawdown_pct"
        ),
        monthly_drawdown_pct=_positive_finite_decimal(
            raw["monthly_drawdown_pct"], name="monthly_drawdown_pct"
        ),
    )
    return config


class _ThesisSafeLoader(yaml.SafeLoader):
    """Retain the original decimal scalars for P&L without changing other fields."""

    def construct_mapping(self, node, deep=False):
        data = super().construct_mapping(node, deep=deep)
        # Use the same last-key-wins handling as SafeLoader, including YAML merges.
        amounts = {
            key.value: value
            for key, value in node.value
            if key.value in ("realized_pnl", "pnl_dollars")
        }
        for key, scalar in amounts.items():
            value = data.get(key)
            if isinstance(value, float) and math.isfinite(value):
                data[key] = Decimal(scalar.value)
        return data


def _load_thesis_file(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        loader = _ThesisSafeLoader(f)
        try:
            data = loader.get_single_data()
        finally:
            loader.dispose()
    if not isinstance(data, dict):
        raise ValueError("thesis file must contain a YAML object")
    status = data.get("status")
    if status not in THESIS_STATUSES:
        raise ValueError(f"thesis file has missing or unrecognized status: {status!r}")
    history = data.get("status_history")
    if not isinstance(history, list):
        raise ValueError("thesis status_history must be a list")
    for field in ("thesis_id", "ticker"):
        if not isinstance(data.get(field), str) or not data[field].strip():
            raise ValueError(f"thesis file has missing or empty {field}")
    if status in REQUIRED_HISTORY_STATUSES:
        if not history:
            raise ValueError(f"{status} thesis has no status_history events")
        for index, event in enumerate(history):
            event_error = _parseable_history_event_error(event)
            if event_error:
                raise ValueError(f"status_history[{index}] is malformed: {event_error}")
        if history[-1]["status"] != status:
            raise ValueError(
                "thesis status_history does not reach current status: "
                f"last={history[-1]['status']!r}, current={status!r}"
            )
    if status in {"ACTIVE", "PARTIALLY_CLOSED"}:
        _validate_open_thesis_fields(data, status=status)
    if status == "PARTIALLY_CLOSED":
        has_valid_ledger_entry = False
        for event in history:
            if not isinstance(event, dict) or not _is_ledger_event_missing_pnl(event):
                continue
            try:
                _finite_number(event["realized_pnl"], name="realized_pnl")
                _parse_event_datetime(event.get("at"))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            has_valid_ledger_entry = True
            break
        if not has_valid_ledger_entry:
            raise ValueError(
                "PARTIALLY_CLOSED thesis has no valid ledger event "
                "(missing or non-finite realized_pnl/at)"
            )
    return data


def _finite_sum(values: Iterable[float | Decimal]) -> Fraction | None:
    """Sum the decimal values of all legs without rounding before the gate."""
    try:
        total = sum((_exact_amount(value) for value in values), Fraction())
        if not math.isfinite(total):
            return None
    except OverflowError:
        return None
    return total


def load_theses(state_dir: Path) -> tuple[list[dict], str, list[str]]:
    """Load thesis YAMLs, returning (valid theses, data_quality, warnings)."""
    if not state_dir.exists():
        return [], "EMPTY_STATE", []
    if not state_dir.is_dir():
        return [], "PARTIAL", [f"State path is not a directory: {state_dir}"]
    paths = sorted(state_dir.glob("th_*.yaml"))
    if not paths:
        return [], "EMPTY_STATE", []

    candidates: list[tuple[Path, dict]] = []
    warnings: list[str] = []
    for path in paths:
        try:
            thesis = _load_thesis_file(path)
            # The enumerated path is authoritative. Never allow an untrusted
            # YAML field to forge the source named in audit warnings.
            thesis["_source_path"] = str(path)
            candidates.append((path, thesis))
        except Exception as exc:  # noqa: BLE001 - degrade partially on local state issues.
            warnings.append(f"Skipped {path}: {exc}")

    candidates_by_id: dict[str, list[tuple[Path, dict]]] = {}
    for candidate in candidates:
        normalized_id = candidate[1]["thesis_id"].strip()
        candidates_by_id.setdefault(normalized_id, []).append(candidate)

    duplicate_ids = {
        thesis_id for thesis_id, grouped in candidates_by_id.items() if len(grouped) > 1
    }
    for thesis_id in sorted(duplicate_ids):
        duplicate_paths = sorted(path for path, _thesis in candidates_by_id[thesis_id])
        warnings.append(
            f"Duplicate thesis_id {thesis_id!r} in valid thesis files; excluded all copies: "
            + ", ".join(str(path) for path in duplicate_paths)
        )

    theses = [
        thesis for _path, thesis in candidates if thesis["thesis_id"].strip() not in duplicate_ids
    ]
    if warnings:
        return theses, "PARTIAL", warnings
    return theses, "OK", []


def _iter_ledger_entries(theses: Iterable[dict]) -> tuple[list[LedgerEntry], list[str]]:
    entries: list[LedgerEntry] = []
    warnings: list[str] = []
    for thesis in theses:
        source = thesis.get("_source_path") or thesis.get("thesis_id", "<unknown>")
        thesis_entries: list[LedgerEntry] = []
        thesis_ledger_invalid = False
        history = thesis.get("status_history", [])
        if not isinstance(history, list):
            warnings.append(f"Skipped status_history for {source}: expected list")
            thesis_ledger_invalid = True
            history = []
        for event in history:
            if not isinstance(event, dict):
                warnings.append(
                    f"Skipped malformed status_history event for {source}: expected object"
                )
                thesis_ledger_invalid = True
                continue
            if "realized_pnl" not in event:
                if _is_ledger_event_missing_pnl(event):
                    warnings.append(
                        f"Skipped malformed status_history event for {source}: "
                        "ledger-shaped event missing realized_pnl"
                    )
                    thesis_ledger_invalid = True
                continue
            try:
                realized_pnl = _finite_number(event["realized_pnl"], name="realized_pnl")
                at = _parse_event_datetime(event.get("at"))
            except Exception as exc:  # noqa: BLE001 - record all malformed local ledger values.
                warnings.append(f"Skipped realized_pnl event for {source}: {exc}")
                thesis_ledger_invalid = True
                continue
            entry = LedgerEntry(realized_pnl=realized_pnl, at=at)
            thesis_entries.append(entry)

        ledger_total = _finite_sum(entry.realized_pnl for entry in thesis_entries)
        if thesis_entries and ledger_total is None:
            warnings.append(f"Skipped realized_pnl ledger for {source}: aggregate is non-finite")
            thesis_ledger_invalid = True
            thesis_entries = []
        else:
            entries.extend(thesis_entries)

        if thesis.get("status") in TERMINAL_STATUSES:
            outcome = thesis.get("outcome") or {}
            outcome_pnl = outcome.get("pnl_dollars") if isinstance(outcome, dict) else None
            if outcome_pnl is None:
                continue
            try:
                outcome_amount = _finite_number(outcome_pnl, name="outcome.pnl_dollars")
            except (TypeError, ValueError, OverflowError) as exc:
                warnings.append(f"Skipped outcome.pnl_dollars for {source}: {exc}")
                continue

            if thesis_entries:
                assert ledger_total is not None
                if abs(ledger_total - _exact_amount(outcome_amount)) >= Fraction(1, 100):
                    warnings.append(
                        "Ledger/outcome P&L mismatch for "
                        f"{thesis.get('thesis_id')}: ledger={_format_amount(ledger_total)}, "
                        f"outcome={_format_amount(outcome_amount)}; using ledger entries"
                    )
                continue

            if thesis_ledger_invalid:
                warnings.append(
                    "Could not infer missing realized_pnl from outcome.pnl_dollars for "
                    f"{thesis.get('thesis_id')}: malformed ledger history"
                )
                continue

            event_at = _terminal_event_datetime(thesis)
            if event_at is None:
                warnings.append(
                    "Could not infer missing realized_pnl from outcome.pnl_dollars for "
                    f"{thesis.get('thesis_id')}: no valid terminal date"
                )
                continue
            entries.append(LedgerEntry(realized_pnl=outcome_amount, at=event_at))
            warnings.append(
                "Inferred missing realized_pnl from outcome.pnl_dollars for "
                f"{thesis.get('thesis_id')}: {_format_amount(outcome_amount)}"
            )
    return entries, warnings


def _terminal_event_datetime(thesis: dict) -> datetime | None:
    exit_data = thesis.get("exit") or {}
    exit_date = exit_data.get("actual_date") if isinstance(exit_data, dict) else None
    if exit_date:
        try:
            return _parse_event_datetime(exit_date)
        except ValueError:
            return None
    history = thesis.get("status_history", [])
    if not isinstance(history, list):
        return None
    for event in reversed(history):
        if isinstance(event, dict) and event.get("status") in TERMINAL_STATUSES and event.get("at"):
            try:
                return _parse_event_datetime(event["at"])
            except ValueError:
                return None
    return None


def collect_terminal_results(theses: Iterable[dict]) -> tuple[list[TerminalResult], list[str]]:
    results: list[TerminalResult] = []
    warnings: list[str] = []
    for thesis in theses:
        if thesis.get("status") not in TERMINAL_STATUSES:
            continue
        outcome = thesis.get("outcome", {})
        if not isinstance(outcome, dict) or outcome.get("pnl_dollars") is None:
            warnings.append(
                f"Skipped terminal thesis with missing pnl_dollars: {thesis.get('thesis_id')}"
            )
            continue
        event_at = _terminal_event_datetime(thesis)
        if event_at is None:
            warnings.append(
                f"Skipped terminal thesis without valid exit date: {thesis.get('thesis_id')}"
            )
            continue
        try:
            pnl = _finite_number(outcome["pnl_dollars"], name="pnl_dollars")
        except (TypeError, ValueError, OverflowError) as exc:
            warnings.append(
                f"Skipped terminal thesis with invalid pnl: {thesis.get('thesis_id')}: {exc}"
            )
            continue
        results.append(
            TerminalResult(
                pnl=pnl,
                event_key=event_at.date().isoformat(),
                event_at=event_at,
                thesis_id=str(thesis.get("thesis_id", "")),
                ticker=str(thesis.get("ticker", "")),
            )
        )
    results.sort(key=lambda item: (item.event_at, item.ticker))
    return results, warnings


def _sum_realized_between(
    entries: Iterable[LedgerEntry],
    start_date: date,
    end_date: date,
    as_of: datetime,
) -> tuple[Fraction, str | None]:
    as_of_et = as_of.astimezone(ET)
    total = _finite_sum(
        entry.realized_pnl
        for entry in entries
        if entry.at <= as_of_et and start_date <= entry.at.date() <= end_date
    )
    if total is None:
        return Fraction(), "aggregate is non-finite"
    return total, None


def _next_weekday(day: date) -> date:
    """Compatibility name: return the next real XNYS session date."""
    return next_session_after("XNYS", day).session_date


def _next_monday(day: date) -> date:
    """Return the first XNYS session in the next calendar week."""
    days_ahead = 7 - day.weekday()
    if days_ahead <= 0:
        days_ahead += 7
    boundary = day + timedelta(days=days_ahead)
    return next_session_on_or_after("XNYS", boundary).session_date


def _first_next_month(day: date) -> date:
    """Return the first XNYS session on/after next month's first day."""
    if day.month == 12:
        boundary = date(day.year + 1, 1, 1)
    else:
        boundary = date(day.year, day.month + 1, 1)
    return next_session_on_or_after("XNYS", boundary).session_date


def _start_of_day_et(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=ET)


def _iso_or_none(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _consecutive_losses(results: list[TerminalResult]) -> tuple[int, datetime | None]:
    count = 0
    last_loss_exit_at: datetime | None = None
    for result in reversed(results):
        if result.pnl >= 0:
            break
        count += 1
        if last_loss_exit_at is None:
            last_loss_exit_at = result.event_at
    return count, last_loss_exit_at


def evaluate_circuit_breaker(
    theses: list[dict],
    account_size: float | Decimal,
    as_of: datetime,
    config: CircuitConfig,
    initial_quality: str = "OK",
    initial_warnings: list[str] | None = None,
) -> dict:
    warnings = list(initial_warnings or [])
    ledger_entries, ledger_warnings = _iter_ledger_entries(theses)
    terminal_results, terminal_warnings = collect_terminal_results(theses)
    warnings.extend(ledger_warnings)
    warnings.extend(terminal_warnings)

    as_of_et = as_of.astimezone(ET)
    as_of_date = as_of_et.date()
    week_start = as_of_date - timedelta(days=as_of_date.weekday())
    month_start = as_of_date.replace(day=1)

    terminal_results = [
        result
        for result in terminal_results
        if result.event_at is not None and result.event_at <= as_of_et
    ]

    realized_today, today_sum_error = _sum_realized_between(
        ledger_entries, as_of_date, as_of_date, as_of_et
    )
    realized_wtd, wtd_sum_error = _sum_realized_between(
        ledger_entries, week_start, as_of_date, as_of_et
    )
    realized_mtd, mtd_sum_error = _sum_realized_between(
        ledger_entries, month_start, as_of_date, as_of_et
    )
    for period, error in (
        ("today", today_sum_error),
        ("week-to-date", wtd_sum_error),
        ("month-to-date", mtd_sum_error),
    ):
        if error:
            warnings.append(f"Could not aggregate realized_pnl for {period}: {error}")

    incomplete_state_data = initial_quality == "PARTIAL" or any(
        _warning_blocks_new_risk(warning) for warning in warnings
    )
    quality = initial_quality
    if warnings and quality == "OK":
        quality = "PARTIAL"
    consecutive_losses, last_loss_exit_at = _consecutive_losses(terminal_results)

    triggered_rules: list[dict] = []

    daily_threshold = _loss_threshold(
        account_size, config.max_daily_loss_pct, name="max_daily_loss"
    )
    if realized_today <= -daily_threshold:
        active_until = _start_of_day_et(_next_weekday(as_of_date))
        triggered_rules.append(
            {
                "rule": "max_daily_loss",
                "threshold": float(daily_threshold),
                "observed": float(realized_today),
                "active_until": active_until.isoformat(),
                "severity": "HALTED",
                "detail": (
                    f"Realized P&L today is {_format_amount(realized_today)}, breaching the "
                    f"{_format_amount(config.max_daily_loss_pct)}% daily loss limit."
                ),
            }
        )

    if consecutive_losses >= config.losing_streak_n and last_loss_exit_at is not None:
        # The cooldown measures elapsed hours across changes in the ET offset.
        cooldown_end_utc = last_loss_exit_at.astimezone(timezone.utc) + timedelta(
            hours=config.cooldown_hours
        )
        if as_of_et.astimezone(timezone.utc) < cooldown_end_utc:
            triggered_rules.append(
                {
                    "rule": "losing_streak_cooldown",
                    "threshold": config.losing_streak_n,
                    "observed": consecutive_losses,
                    "active_until": cooldown_end_utc.astimezone(ET).isoformat(),
                    "severity": "COOLDOWN",
                    "detail": (
                        f"{consecutive_losses} consecutive losing closes; last loss exit "
                        f"{last_loss_exit_at.isoformat()}."
                    ),
                }
            )

    weekly_threshold = _loss_threshold(
        account_size, config.weekly_drawdown_pct, name="weekly_drawdown"
    )
    if realized_wtd <= -weekly_threshold:
        active_until = _start_of_day_et(_next_monday(as_of_date))
        triggered_rules.append(
            {
                "rule": "weekly_drawdown_halt",
                "threshold": float(weekly_threshold),
                "observed": float(realized_wtd),
                "active_until": active_until.isoformat(),
                "severity": "HALTED",
                "detail": (
                    f"Week-to-date realized P&L is {_format_amount(realized_wtd)}, breaching the "
                    f"{_format_amount(config.weekly_drawdown_pct)}% weekly loss limit."
                ),
            }
        )

    monthly_threshold = _loss_threshold(
        account_size, config.monthly_drawdown_pct, name="monthly_drawdown"
    )
    if realized_mtd <= -monthly_threshold:
        active_until = _start_of_day_et(_first_next_month(as_of_date))
        triggered_rules.append(
            {
                "rule": "monthly_drawdown_halt",
                "threshold": float(monthly_threshold),
                "observed": float(realized_mtd),
                "active_until": active_until.isoformat(),
                "severity": "HALTED",
                "detail": (
                    f"Month-to-date realized P&L is {_format_amount(realized_mtd)}, breaching the "
                    f"{_format_amount(config.monthly_drawdown_pct)}% monthly loss limit."
                ),
            }
        )

    if incomplete_state_data:
        triggered_rules.append(
            {
                "rule": "incomplete_state_data",
                "threshold": "OK_OR_EMPTY_STATE",
                "observed": "PARTIAL",
                "active_until": None,
                "severity": "HALTED",
                "detail": (
                    "Trader-memory state is incomplete; repair the reported data warnings "
                    "and rerun the circuit breaker before taking new trade risk."
                ),
            }
        )

    recommendation = "TRADING_ALLOWED"
    for rule in triggered_rules:
        severity = rule.pop("severity")
        if RECOMMENDATION_RANK[severity] > RECOMMENDATION_RANK[recommendation]:
            recommendation = severity

    if recommendation == "TRADING_ALLOWED":
        rationale = "No account-level circuit breaker rules are active; new trade risk may proceed."
    elif recommendation == "COOLDOWN":
        rationale = "Recent losing closes triggered a cooldown. Avoid new entries until the cooldown expires."
    elif any(rule["rule"] == "incomplete_state_data" for rule in triggered_rules):
        rationale = (
            "Trader-memory state is incomplete. Halt new entries until the reported data "
            "warnings are repaired and the circuit breaker is rerun."
        )
    else:
        rationale = "Realized losses breached one or more drawdown limits. Halt new entries and focus on review."

    # JSON numeric fields retain their existing types. Explain any apparent
    # equality caused by converting a higher-precision comparison to floats.
    for period, loss, limit in (
        ("Daily", -realized_today, daily_threshold),
        ("Weekly", -realized_wtd, weekly_threshold),
        ("Monthly", -realized_mtd, monthly_threshold),
    ):
        if loss != limit and float(loss) == float(limit):
            rationale += (
                f" {period} loss was {_format_amount(loss)} against a limit of "
                f"{_format_amount(limit)} before display rounding."
            )

    return {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "as_of_date": as_of_date.isoformat(),
        "recommendation": recommendation,
        "triggered_rules": triggered_rules,
        "metrics": {
            "realized_pnl_today": float(realized_today),
            "realized_pnl_wtd": float(realized_wtd),
            "realized_pnl_mtd": float(realized_mtd),
            "consecutive_losses": consecutive_losses,
            "last_loss_exit_at": _iso_or_none(last_loss_exit_at),
            "theses_scanned": len(theses),
        },
        "account_size": float(account_size),
        "config": {
            key: float(value) if isinstance(value, Decimal) else value
            for key, value in asdict(config).items()
        },
        "data_quality": quality,
        "warnings": warnings,
        "rationale": rationale,
    }


def generate_markdown_report(result: dict) -> str:
    metrics = result["metrics"]
    lines = [
        "# Drawdown Circuit Breaker Decision",
        f"**As of:** {result['as_of_date']}",
        f"**Recommendation:** {result['recommendation']}",
        f"**Data quality:** {result['data_quality']}",
        "",
        "## Metrics",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Realized P&L today | {_format_amount(metrics['realized_pnl_today'])} |",
        f"| Realized P&L WTD | {_format_amount(metrics['realized_pnl_wtd'])} |",
        f"| Realized P&L MTD | {_format_amount(metrics['realized_pnl_mtd'])} |",
        f"| Consecutive losses | {metrics['consecutive_losses']} |",
        f"| Last loss exit | {metrics['last_loss_exit_at'] or 'None'} |",
        f"| Theses scanned | {metrics['theses_scanned']} |",
        "",
        "## Rationale",
        "",
        result["rationale"],
        "",
    ]

    if result["triggered_rules"]:
        lines.extend(["## Triggered Rules", ""])
        for rule in result["triggered_rules"]:
            active_until = rule["active_until"] or "state is repaired and the decision is rerun"
            lines.append(
                "- {rule}: observed {observed}, threshold {threshold}, active until {until}. {detail}".format(
                    rule=rule["rule"],
                    observed=rule["observed"],
                    threshold=rule["threshold"],
                    until=active_until,
                    detail=rule["detail"],
                )
            )
        lines.append("")

    if result["warnings"]:
        lines.extend(["## Data Warnings", ""])
        lines.extend(f"- {warning}" for warning in result["warnings"])
        lines.append("")

    return "\n".join(lines)


def write_reports(result: dict, output_dir: Path, json_only: bool) -> tuple[Path, Path | None]:
    json_text = json.dumps(result, indent=2, allow_nan=False) + "\n"
    markdown_text = None if json_only else generate_markdown_report(result)
    output_dir.mkdir(parents=True, exist_ok=True)
    generated_at = _parse_datetime(result["generated_at"]).astimezone(timezone.utc)
    timestamp = generated_at.strftime("%Y-%m-%d_%H%M%S")
    json_path = output_dir / f"circuit_breaker_decision_{timestamp}.json"
    json_path.write_text(json_text, encoding="utf-8")

    md_path = None
    if markdown_text is not None:
        md_path = output_dir / f"circuit_breaker_decision_{timestamp}.md"
        md_path.write_text(markdown_text, encoding="utf-8")
    return json_path, md_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Evaluate account-level drawdown circuit breaker rules"
    )
    parser.add_argument("--state-dir", type=Path, default=Path("state/theses"))
    parser.add_argument("--account-size", type=_positive_finite_arg, required=True)
    parser.add_argument(
        "--as-of", help="Evaluation date/time; date-only values cover the full ET day"
    )
    parser.add_argument("--config", type=Path, help="JSON config overriding circuit thresholds")
    parser.add_argument("--max-daily-loss-pct", type=_positive_finite_arg)
    parser.add_argument("--losing-streak-n", type=int)
    parser.add_argument("--cooldown-hours", type=_positive_finite_arg)
    parser.add_argument("--weekly-drawdown-pct", type=_positive_finite_arg)
    parser.add_argument("--monthly-drawdown-pct", type=_positive_finite_arg)
    parser.add_argument("--output-dir", type=Path, default=Path("reports"))
    parser.add_argument("--json-only", action="store_true", help="Write only JSON artifact")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        config = build_config(args)
        as_of = parse_as_of(args.as_of)
        theses, data_quality, warnings = load_theses(args.state_dir)
        result = evaluate_circuit_breaker(
            theses,
            args.account_size,
            as_of,
            config,
            initial_quality=data_quality,
            initial_warnings=warnings,
        )
        json_path, md_path = write_reports(result, args.output_dir, args.json_only)
    except CalendarDependencyMissingError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - CLI should return a clear message.
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"JSON report: {json_path}")
    if md_path is not None:
        print(f"Markdown report: {md_path}")
    print(f"\nRecommendation: {result['recommendation']}")
    print(f"Data quality: {result['data_quality']}")
    print(result["rationale"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
