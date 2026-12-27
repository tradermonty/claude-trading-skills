#!/usr/bin/env python3
"""Deterministic trade performance coach.

Reviews closed trades / partial closes / monthly aggregates for process,
risk, execution, and possible behavior-pattern findings. This script is
advisory process-review tooling only; it does not produce trade signals or
broker instructions.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import secrets
import stat
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

DISCLAIMER = (
    "This review is for trading-process improvement only. It is not financial "
    "advice, investment advice, therapy, mental-health diagnosis, or a trading "
    "signal. The human trader remains responsible for all decisions and risk."
)

ALLOWED_ACTIONS = ["accept_rules", "modify_rules", "defer", "journal_only"]


@dataclass(frozen=True)
class Finding:
    rule: str
    status: str
    evidence: str
    severity: str

    def to_dict(self) -> dict[str, str]:
        return {
            "rule": self.rule,
            "status": self.status,
            "evidence": self.evidence,
            "severity": self.severity,
        }


@dataclass(frozen=True)
class RiskNote:
    topic: str
    finding: str
    severity: str
    evidence: str

    def to_dict(self) -> dict[str, str]:
        return {
            "topic": self.topic,
            "finding": self.finding,
            "severity": self.severity,
            "evidence": self.evidence,
        }


@dataclass(frozen=True)
class ExecutionFinding:
    phase: str
    finding: str
    evidence: str
    severity: str

    def to_dict(self) -> dict[str, str]:
        return {
            "phase": self.phase,
            "finding": self.finding,
            "evidence": self.evidence,
            "severity": self.severity,
        }


@dataclass(frozen=True)
class BehaviorTag:
    tag: str
    confidence: str
    evidence: str
    reflection_question: str

    def to_dict(self) -> dict[str, str]:
        return {
            "tag": self.tag,
            "confidence": self.confidence,
            "evidence": self.evidence,
            "reflection_question": self.reflection_question,
        }


class MissingDependencyError(RuntimeError):
    """A runtime dependency required by the selected input format is not installed."""


MAX_DEPTH = 50
MAX_NODES = 200_000
MAX_TEXT = 5_000_000


def check_size(root: Any) -> None:
    """Reject records that are nested too deeply or expand too far.

    Shared YAML aliases are counted on every use, because turning them into text
    repeats them. Accepts loaded data or a PyYAML node graph.
    """
    stack = [(root, 1)]
    nodes = text = 0
    while stack:
        item, depth = stack.pop()
        value = getattr(item, "value", item)
        nodes += 1
        if isinstance(value, str):
            text += len(value)
        if depth > MAX_DEPTH or nodes > MAX_NODES or text > MAX_TEXT:
            raise ValueError("record is nested too deeply or too large")
        if isinstance(value, dict):
            children = [*value.keys(), *value.values()]
        elif isinstance(value, (list, tuple)):
            children = list(value)
        else:
            continue
        if nodes + len(stack) + len(children) > MAX_NODES:
            raise ValueError("record is nested too deeply or too large")
        stack.extend((child, depth + 1) for child in children)


def unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("record repeats a key in one object")
    return result


def check_yaml_keys(root: Any) -> None:
    """Reject repeated keys, which PyYAML would silently resolve to the last value."""
    stack, seen = [root], set()
    while stack:
        node = stack.pop()
        if id(node) in seen or not isinstance(getattr(node, "value", None), list):
            continue
        seen.add(id(node))
        keys = []
        for child in node.value:
            if isinstance(child, tuple):
                if not isinstance(child[0].value, str):
                    raise ValueError("record keys must be plain text")
                # Ignore the tag: a retagged key can still load as the same text.
                keys.append(child[0].value)
                stack.extend(child)
            else:
                stack.append(child)
        if len(set(keys)) != len(keys):
            raise ValueError("record repeats a key in one object")


def parse_yaml(text: str, yaml: Any) -> Any:
    class RecordLoader(yaml.SafeLoader):
        """Bound the record while it is read, and keep 1:30 as text instead of 90."""

        nodes = 0

        def compose_node(self, parent: Any, index: Any) -> Any:
            self.nodes += 1
            if self.nodes > MAX_NODES:
                raise ValueError("record is nested too deeply or too large")
            return super().compose_node(parent, index)

        def construct_yaml_int(self, node: Any) -> Any:
            return node.value if ":" in node.value else super().construct_yaml_int(node)

        def construct_yaml_float(self, node: Any) -> Any:
            return node.value if ":" in node.value else super().construct_yaml_float(node)

    RecordLoader.add_constructor("tag:yaml.org,2002:int", RecordLoader.construct_yaml_int)
    RecordLoader.add_constructor("tag:yaml.org,2002:float", RecordLoader.construct_yaml_float)
    try:
        loader = RecordLoader(text)
        root = loader.get_single_node()
    except yaml.YAMLError as exc:
        raise ValueError("invalid YAML") from exc
    # Check before construction: merge keys multiply while they are resolved.
    check_size(root)
    check_yaml_keys(root)
    if root is None:
        return None
    try:
        return loader.construct_document(root)
    except RecursionError:
        raise
    except Exception as exc:
        # PyYAML raises many types for a bad tagged value, and some repeat the value.
        raise ValueError("invalid YAML value") from exc


def load_record(path: Path) -> dict[str, Any]:
    """Load JSON, or YAML if PyYAML is available."""
    # Bound the read itself: a device reports no size.
    with path.open("rb") as handle:
        content = handle.read(MAX_TEXT + 1)
    if len(content) > MAX_TEXT:
        raise ValueError(f"{path}: record is too large")
    text = content.decode("utf-8")
    try:
        if path.suffix.lower() in {".yaml", ".yml"}:
            try:
                import yaml  # type: ignore
            except ImportError as exc:  # pragma: no cover - environment dependent
                raise MissingDependencyError(
                    "PyYAML library not found (required for YAML input). "
                    "Install this skill's dependencies: "
                    f"pip install -r {Path(__file__).resolve().parents[1] / 'requirements.txt'} "
                    "or supply the record as JSON"
                ) from exc
            data = parse_yaml(text, yaml)
        else:
            data = json.loads(text, object_pairs_hook=unique_pairs)
        check_size(data)
    except RecursionError as exc:
        raise ValueError(f"{path}: record is nested too deeply") from exc
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON/YAML object")
    return data


def deep_get(data: dict[str, Any], *keys: str, default: Any = None) -> Any:
    current: Any = data
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return default
        current = current[key]
    return current


def number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or (isinstance(value, str) and "_" in value):
        return None
    try:
        exact = Decimal(str(value))
        if not exact.is_finite() or exact < 0:
            return None
        result = float(value)
    except (TypeError, ValueError, OverflowError, InvalidOperation):
        return None
    if result == 0 and exact != 0:
        return None
    return result if math.isfinite(result) and result >= 0 else None


NUMERIC_FIELDS = (
    ("planned", "risk_r"),
    ("actual", "risk_r"),
    ("risk_plan", "max_risk_per_trade_r"),
    ("actual", "portfolio_heat_r"),
    ("risk_plan", "max_portfolio_heat_r"),
    ("actual", "weekly_loss_r"),
    ("risk_plan", "max_weekly_loss_r"),
    ("monthly", "consecutive_losses"),
    ("monthly", "rule_violations"),
)
COUNT_FIELDS = {"consecutive_losses", "rule_violations"}
PRICE_FIELDS = (
    ("planned", "entry"),
    ("planned", "stop"),
    ("planned", "target"),
    ("actual", "entry"),
    ("actual", "exit"),
    ("actual", "partial_exit"),
)
EXIT_FIELDS = {"exit", "partial_exit"}  # A position can expire or be written off at zero.


def validate_numeric_inputs(record: dict[str, Any]) -> None:
    """Reject invalid supplied evidence before it can look like missing data."""
    for section, key in NUMERIC_FIELDS:
        value = deep_get(record, section, key)
        if value is None:
            continue
        parsed = number(value)
        if parsed is None or (
            key in COUNT_FIELDS and Decimal(str(value)) != Decimal(str(value)).to_integral_value()
        ):
            requirement = "a finite nonnegative number"
            if key in COUNT_FIELDS:
                requirement = "a finite nonnegative whole number"
            raise ValueError(f"{section}.{key} must be {requirement}; booleans are invalid")
    for section, key in PRICE_FIELDS:
        value = deep_get(record, section, key)
        if value is None:
            continue
        parsed = number(value)
        if parsed is None or (parsed == 0 and key not in EXIT_FIELDS):
            requirement = "nonnegative" if key in EXIT_FIELDS else "positive"
            raise ValueError(f"{section}.{key} must be a finite {requirement} price")


def boolish(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, (bool, int)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        tag = value.strip().lower()
        if tag in {"1", "true", "yes", "y"}:
            return True
        if tag in {"0", "false", "no", "n"}:
            return False
    raise ValueError("expected a boolean flag")


def record_outcome(record: dict[str, Any]) -> Any:
    outcome = record.get("outcome")
    if outcome in (None, ""):
        outcome = deep_get(record, "summary", "outcome")
    return "unknown" if outcome in (None, "") else outcome


def record_id(record: dict[str, Any]) -> str | None:
    """Return the supplied ID. It becomes a filename and a Markdown heading."""
    for key in ("review_id", "trade_id"):
        value = record.get(key)
        if value in (None, ""):
            continue
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            raise ValueError(f"{key} must be a string or whole number")
        text = str(value)
        if len(text) > 200 or not text.isprintable() or re.search(r"[<>\[\]`]", text):
            raise ValueError(
                f"{key} must be at most 200 printable characters on one line, "
                "without angle brackets, square brackets or backticks"
            )
        return text
    return None


def market_regime(record: dict[str, Any]) -> str | None:
    """Return the documented regime, "unknown" when not recorded, or None if unrecognized."""
    value = deep_get(record, "planned", "market_regime")
    if value is None:
        return "unknown"
    if not isinstance(value, str):
        raise ValueError("planned.market_regime must be a string")
    regime = re.sub(r"[\s-]+", "_", value.strip().lower())
    if regime in {"", "unknown"}:
        return "unknown"
    return regime if regime in {"allowed", "restrictive", "cash_priority"} else None


def validate_record(record: dict[str, Any]) -> None:
    for section in (
        "planned",
        "actual",
        "risk_plan",
        "monthly",
        "postmortem",
        "journal",
        "summary",
    ):
        if record.get(section) is not None and not isinstance(record[section], dict):
            raise ValueError(f"{section} must be an object")
    for section, fields in {
        "planned": ("setup_confirmed", "thesis_recorded_before_entry"),
        "actual": (
            "entry_before_confirmation",
            "traded_against_regime",
            "stop_moved",
            "stop_move_planned",
            "premature_exit",
            "hesitated",
        ),
    }.items():
        for field in fields:
            try:
                boolish(deep_get(record, section, field))
            except ValueError as exc:
                raise ValueError(f"{section}.{field}: {exc}") from exc
    if record.get("review_type") not in (
        None,
        "single_trade",
        "partial_close",
        "monthly_aggregate",
    ):
        raise ValueError("invalid review_type")
    record_id(record)
    market_regime(record)
    if record_outcome(record) not in (
        "win",
        "loss",
        "breakeven",
        "open",
        "mixed",
        "unknown",
        "TRUE_POSITIVE",
        "FALSE_POSITIVE",
        "FALSE_POSITIVE_SEVERE",
        "REGIME_MISMATCH",
        "NEUTRAL",
    ):
        raise ValueError("invalid outcome")
    if deep_get(record, "postmortem", "root_cause") not in (
        None,
        "thesis_quality",
        "execution",
        "risk_sizing",
        "market_environment",
        "rule_violation",
        "randomness",
        "unknown",
    ):
        raise ValueError("invalid postmortem.root_cause")
    validate_numeric_inputs(record)


def report_filename(name: str) -> str:
    if (
        not name.endswith(".json")
        or len(name) <= 5
        or name.startswith(".")
        or re.search(r"[\\/:\x00-\x1f]", name)
    ):
        raise ValueError("expected a plain .json filename without directory components")
    return name


def text_items(value: Any) -> list[str]:
    """Return every text in a value, each on one line so a wrapped phrase still matches."""
    if isinstance(value, dict):
        return [text for pair in value.items() for item in pair for text in text_items(item)]
    if isinstance(value, (list, tuple)):
        return [text for item in value for text in text_items(item)]
    return [] if value is None else [" ".join(str(value).split())]


def collect_text(record: dict[str, Any]) -> str:
    parts: list[str] = []
    for path in [
        ("journal", "reflection"),
        ("journal", "notes"),
        ("postmortem", "notes"),
        ("postmortem", "root_cause_notes"),
        ("planned", "thesis"),
        ("summary",),
        ("journal", "emotions"),
    ]:
        parts.extend(text_items(deep_get(record, *path)))
    return "\n".join(parts).lower().replace("\u2019", "'")


def evaluate_process_adherence(record: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    thesis_recorded = deep_get(record, "planned", "thesis_recorded_before_entry")
    if thesis_recorded is not None and not boolish(thesis_recorded):
        findings.append(
            Finding(
                "pre_entry_thesis_record",
                "missed",
                "planned.thesis_recorded_before_entry is false",
                "warning",
            )
        )
    elif thesis_recorded is None:
        findings.append(
            Finding(
                "pre_entry_thesis_record",
                "unclear",
                "No explicit thesis_recorded_before_entry field was provided",
                "warning",
            )
        )
    else:
        findings.append(
            Finding(
                "pre_entry_thesis_record",
                "met",
                "A pre-entry thesis record is present",
                "info",
            )
        )

    setup_confirmed = deep_get(record, "planned", "setup_confirmed")
    entry_flag = deep_get(record, "actual", "entry_before_confirmation")
    entry_before_confirmation = boolish(entry_flag)
    if entry_before_confirmation or (setup_confirmed is not None and not boolish(setup_confirmed)):
        findings.append(
            Finding(
                "setup_confirmation",
                "missed",
                "Entry appears to have occurred before planned setup confirmation",
                "critical",
            )
        )
    elif setup_confirmed is None or entry_flag is None:
        findings.append(
            Finding(
                "setup_confirmation",
                "unclear",
                "No explicit planned.setup_confirmed field was provided"
                if setup_confirmed is None
                else "No explicit actual.entry_before_confirmation field was provided",
                "warning",
            )
        )

    regime = market_regime(record)
    regime_flag = deep_get(record, "actual", "traded_against_regime")
    if boolish(regime_flag) or regime in {"restrictive", "cash_priority"}:
        findings.append(
            Finding(
                "market_regime_gate",
                "missed",
                f"Trade was taken while market_regime={regime or 'unrecognized'!r} "
                "or actual.traded_against_regime=true",
                "critical",
            )
        )
    elif regime is None or (regime == "unknown" and regime_flag is None):
        findings.append(
            Finding(
                "market_regime_gate",
                "unclear",
                "planned.market_regime is not recognized; use allowed, restrictive or cash_priority"
                if regime is None
                else "Neither a known planned.market_regime nor actual.traded_against_regime "
                "was provided",
                "warning",
            )
        )

    stop_flag = deep_get(record, "actual", "stop_moved")
    stop_moved = boolish(stop_flag)
    stop_move_planned = boolish(deep_get(record, "actual", "stop_move_planned", default=False))
    if stop_moved and not stop_move_planned:
        findings.append(
            Finding(
                "stop_change_rule",
                "missed",
                "Stop was moved after entry without evidence of a pre-defined stop-change rule",
                "critical",
            )
        )
    elif stop_flag is None:
        findings.append(
            Finding(
                "stop_change_rule",
                "unclear",
                "No explicit actual.stop_moved field was provided",
                "warning",
            )
        )

    violations = number(deep_get(record, "monthly", "rule_violations"))
    if violations:
        findings.append(
            Finding(
                "recorded_rule_violations",
                "missed",
                f"monthly.rule_violations={violations:g}",
                "warning",
            )
        )
    elif violations is None and record.get("review_type") == "monthly_aggregate":
        findings.append(
            Finding(
                "recorded_rule_violations",
                "unclear",
                "No monthly.rule_violations count was provided for a monthly review",
                "warning",
            )
        )

    root_cause = deep_get(record, "postmortem", "root_cause")
    if root_cause in PROCESS_ROOT_CAUSES:
        findings.append(
            Finding(
                "recorded_root_cause",
                "missed",
                f"postmortem.root_cause={root_cause}",
                "warning",
            )
        )

    price_problem = contradictory_prices(record)
    if price_problem:
        findings.append(Finding("price_consistency", "unclear", price_problem, "warning"))

    return findings


# The trader's own postmortem already says the process failed.
PROCESS_ROOT_CAUSES = {"rule_violation", "execution", "risk_sizing"}


def contradictory_prices(record: dict[str, Any]) -> str | None:
    """Describe prices that disagree with each other. A gap can be real, so never reject."""

    def price(section: str, key: str) -> Decimal | None:
        value = number(deep_get(record, section, key))
        return None if value is None else Decimal(str(value))

    entry, stop, target = (price("planned", key) for key in ("entry", "stop", "target"))
    if entry is None or stop is None:
        return None
    if stop == entry:
        return "planned.stop equals planned.entry"
    side = 1 if stop < entry else -1
    if target is not None and (target - entry) * side <= 0:
        return "planned.stop and planned.target are on the same side of planned.entry"
    leaving = price("actual", "exit")
    limit = abs(entry - stop) * Decimal("0.25")
    for key, value in (("exit", leaving), ("partial_exit", price("actual", "partial_exit"))):
        if value is not None and (stop - value) * side > limit:
            return (
                f"actual.{key} is beyond planned.stop by more than 25% of the planned stop distance; "
                "check for a gap, a moved stop or a wrong price"
            )
    entered = price("actual", "entry")
    if (
        leaving is not None
        and entered is not None
        and record.get("review_type") in (None, "single_trade")
    ):
        gain = (leaving - entered) * side
        outcome = record_outcome(record)
        if (outcome == "win" and gain < 0) or (outcome == "loss" and gain > 0):
            return "outcome disagrees with actual.entry and actual.exit"
    return None


def evaluate_risk_discipline(record: dict[str, Any]) -> list[RiskNote]:
    notes: list[RiskNote] = []
    actual_r = number(deep_get(record, "actual", "risk_r"))
    planned_r = number(deep_get(record, "planned", "risk_r"))
    max_r = number(deep_get(record, "risk_plan", "max_risk_per_trade_r"))
    reference_r = max_r if max_r is not None else planned_r
    if actual_r is not None and reference_r is not None:
        # Compare decimal thresholds without rounding a boundary down in binary.
        if Decimal(str(actual_r)) > Decimal(str(reference_r)) * Decimal("1.25"):
            notes.append(
                RiskNote(
                    "position_size",
                    "Actual risk materially exceeded the planned or maximum risk.",
                    "critical",
                    f"actual.risk_r={actual_r:g}, reference_r={reference_r:g}",
                )
            )
        elif actual_r > reference_r:
            notes.append(
                RiskNote(
                    "position_size",
                    "Actual risk exceeded the plan by a small amount.",
                    "warning",
                    f"actual.risk_r={actual_r:g}, reference_r={reference_r:g}",
                )
            )
        elif planned_r is not None and actual_r > planned_r:
            notes.append(
                RiskNote(
                    "position_size",
                    "Actual risk exceeded the planned risk but stayed within the maximum.",
                    "warning",
                    f"actual.risk_r={actual_r:g}, planned.risk_r={planned_r:g}, "
                    f"reference_r={reference_r:g}",
                )
            )
        else:
            notes.append(
                RiskNote(
                    "position_size",
                    "Actual risk was within the provided risk limit.",
                    "info",
                    f"actual.risk_r={actual_r:g}, reference_r={reference_r:g}",
                )
            )
    else:
        notes.append(
            RiskNote(
                "position_size",
                "Risk comparison is unclear because actual risk or risk plan is missing.",
                "warning",
                "Missing actual.risk_r, planned.risk_r, or risk_plan.max_risk_per_trade_r",
            )
        )

    heat = number(deep_get(record, "actual", "portfolio_heat_r"))
    max_heat = number(deep_get(record, "risk_plan", "max_portfolio_heat_r"))
    if heat is not None and max_heat is not None:
        if heat > max_heat:
            notes.append(
                RiskNote(
                    "portfolio_heat",
                    "Portfolio heat exceeded the provided maximum.",
                    "critical",
                    f"portfolio_heat_r={heat:g}, max_portfolio_heat_r={max_heat:g}",
                )
            )
        elif Decimal(str(heat)) > Decimal(str(max_heat)) * Decimal("0.9"):
            notes.append(
                RiskNote(
                    "portfolio_heat",
                    "Portfolio heat is close to the provided maximum.",
                    "warning",
                    f"portfolio_heat_r={heat:g}, max_portfolio_heat_r={max_heat:g}",
                )
            )

    elif heat is not None or max_heat is not None:
        notes.append(
            RiskNote(
                "portfolio_heat",
                "Portfolio heat comparison is unclear because the actual value or the limit is missing.",
                "warning",
                "Only one of actual.portfolio_heat_r and risk_plan.max_portfolio_heat_r was provided",
            )
        )

    weekly_loss = number(deep_get(record, "actual", "weekly_loss_r"))
    max_weekly_loss = number(deep_get(record, "risk_plan", "max_weekly_loss_r"))
    if weekly_loss is not None and max_weekly_loss is not None:
        breached = weekly_loss > 0 and weekly_loss >= max_weekly_loss
        if breached or Decimal(str(weekly_loss)) > Decimal(str(max_weekly_loss)) * Decimal("0.9"):
            notes.append(
                RiskNote(
                    "loss_limit",
                    "Weekly loss reached the provided maximum."
                    if breached
                    else "Weekly loss is close to the provided maximum.",
                    "critical" if breached else "warning",
                    f"weekly_loss_r={weekly_loss:g}, max_weekly_loss_r={max_weekly_loss:g}",
                )
            )
    elif weekly_loss is not None or max_weekly_loss is not None:
        notes.append(
            RiskNote(
                "loss_limit",
                "Weekly loss comparison is unclear because the actual value or the limit is missing.",
                "warning",
                "Only one of actual.weekly_loss_r and risk_plan.max_weekly_loss_r was provided",
            )
        )

    consecutive_losses = number(deep_get(record, "monthly", "consecutive_losses"))
    if consecutive_losses is not None and consecutive_losses >= 3:
        notes.append(
            RiskNote(
                "drawdown",
                "Consecutive losses are elevated; consider temporary review-only mode.",
                "critical" if consecutive_losses >= 4 else "warning",
                f"monthly.consecutive_losses={consecutive_losses:g}",
            )
        )
    elif consecutive_losses is None and record.get("review_type") == "monthly_aggregate":
        notes.append(
            RiskNote(
                "drawdown",
                "Drawdown is unclear because the consecutive-loss count is missing.",
                "warning",
                "Missing monthly.consecutive_losses for a monthly review",
            )
        )

    return notes


def evaluate_execution_quality(record: dict[str, Any]) -> list[ExecutionFinding]:
    findings: list[ExecutionFinding] = []
    entry_flag = deep_get(record, "actual", "entry_before_confirmation")
    if boolish(entry_flag):
        findings.append(
            ExecutionFinding(
                "entry",
                "Entry appears to have occurred before planned confirmation.",
                "actual.entry_before_confirmation is true",
                "critical",
            )
        )
    elif entry_flag is None:
        findings.append(
            ExecutionFinding(
                "entry",
                "Entry timing is unclear because the record does not say whether entry came "
                "before confirmation.",
                "actual.entry_before_confirmation is missing",
                "warning",
            )
        )
    else:
        findings.append(
            ExecutionFinding(
                "entry",
                "No explicit early-entry issue was detected from the provided record.",
                "actual.entry_before_confirmation is false",
                "info",
            )
        )

    if boolish(deep_get(record, "actual", "stop_moved", default=False)):
        severity = (
            "warning"
            if boolish(deep_get(record, "actual", "stop_move_planned", default=False))
            else "critical"
        )
        findings.append(
            ExecutionFinding(
                "stop",
                "Stop was moved after entry."
                if severity == "warning"
                else "Stop was moved without a documented pre-defined rule.",
                "actual.stop_moved is true",
                severity,
            )
        )

    if boolish(deep_get(record, "actual", "premature_exit", default=False)):
        findings.append(
            ExecutionFinding(
                "exit",
                "Exit appears to have occurred before planned invalidation or target rules.",
                "actual.premature_exit is true",
                "warning",
            )
        )

    return findings


# Whole words only: "purchase" contains "chase", and JPMorgan Chase is a bank.
CHASED = r"(?<!morgan )\bchase\b|\bchas(?:ed|ing)\b"

# The size of a loss, in digits or words: "1.5r", "$1,500", "2%", "one-r", "about two percent".
LOSS_AMOUNT = r"(?:-?\$?\d[\d,]*(?:\.\d+)?(?:[a-z]\w*)?%?|(?:one|two|three|four|five|half)-r)"
SPELLED_AMOUNT = (
    r"(?:(?:about|around|nearly|almost|roughly|approximately|over|under|just|only|more|less|than)\s+)*"
    r"(?:-?\$?\d|(?:[a-z-]+\s+){1,4}(?:r|percent|dollars?|bucks)\b)"
)

# A loss that came before the trade: "after two losses", "after 1R loss", "after a loss of one R".
# Not "after entry I placed the stop loss" or "after the loss of support".
AFTER_A_LOSS = (
    r"\bafter\s+(?:(?:i\s+)?(?:took|taking|had|having|booked|booking)\s+"
    r"|(?:being|getting|i\s+was|i\s+got)\s+stopped\s+out\s+(?:for|at|with)\s+)?"
    r"(?:(?:an?|the|my|that|this|these|those|another|one|two|three|four|five|several|multiple"
    r"|prior|previous|last|recent|consecutive|back-to-back|big|large|small|\w+['\u2019]s"
    rf"|{LOSS_AMOUNT})\s+"
    rf"(?:(?!(?:stop|an?|the|my|its?)\b)(?:{LOSS_AMOUNT}|[\w-]+)\s+){{0,2}})?"
    rf"loss(?:es)?\b(?!\s+of\s+(?!{SPELLED_AMOUNT})[a-z])"
)


def has_any(text: str, patterns: list[str]) -> bool:
    return any(re.search(pattern, text) for pattern in patterns)


def detect_behavioral_patterns(
    record: dict[str, Any], findings: list[Finding], notes: list[RiskNote]
) -> list[BehaviorTag]:
    text = collect_text(record)
    tags: list[BehaviorTag] = []

    def add(tag: str, confidence: str, evidence: str, question: str) -> None:
        if tag not in {t.tag for t in tags}:
            tags.append(BehaviorTag(tag, confidence, evidence, question))

    if boolish(deep_get(record, "actual", "entry_before_confirmation", default=False)) or has_any(
        text,
        [r"did(?:n'?t| not) want to miss", r"fomo", CHASED, r"miss the move", r"moving fast"],
    ):
        add(
            "fomo_entry",
            "medium" if "fomo" not in text else "high",
            "Entry/journal evidence suggests fear of missing a move or entry before confirmation.",
            "What evidence did you have before entry that would not have been available after waiting for confirmation?",
        )

    if has_any(text, [r"revenge", r"make it back", r"win it back", AFTER_A_LOSS]):
        add(
            "revenge_trade",
            "medium",
            "Journal language suggests a possible attempt to recover prior losses.",
            "Would you have taken this trade if the prior trade had been a winner?",
        )

    if boolish(deep_get(record, "actual", "premature_exit", default=False)) or has_any(
        text, [r"got scared", r"took it off early", r"could(?:n'?t| not) hold"]
    ):
        add(
            "premature_exit",
            "medium",
            "Exit/journal evidence suggests the trade may have been closed before planned invalidation or target rules.",
            "What rule did the exit satisfy, or was it driven by discomfort?",
        )

    if has_any(
        text, [r"easy money", r"can(?:'?t|not) lose", r"sure thing", r"increased size after win"]
    ):
        add(
            "overconfidence_after_winner",
            "medium",
            "Journal language suggests possible confidence escalation after a winner.",
            "Did a prior win change the size or quality threshold for this trade?",
        )

    if boolish(deep_get(record, "actual", "stop_moved", default=False)) and not boolish(
        deep_get(record, "actual", "stop_move_planned", default=False)
    ):
        add(
            "stop_moved",
            "high",
            "actual.stop_moved is true and no pre-planned stop-change rule was provided.",
            "Was the new stop part of the plan before entry?",
        )

    # size_creep must require actual evidence that actual.risk_r > reference_r,
    # not just any position_size warning (e.g. missing risk data also produces a warning,
    # but that is not "size creep" — see Blocker 2 from the 2026-05-24 PR-F review).
    actual_r = number(deep_get(record, "actual", "risk_r"))
    max_r = number(deep_get(record, "risk_plan", "max_risk_per_trade_r"))
    planned_r = number(deep_get(record, "planned", "risk_r"))
    # Risk above the plan counts even when a looser maximum still allows it.
    reference_r = min((r for r in (max_r, planned_r) if r is not None), default=None)
    if actual_r is not None and reference_r is not None and actual_r > reference_r:
        add(
            "size_creep",
            "high",
            f"Actual risk exceeded the planned or maximum risk (actual.risk_r={actual_r:g} > reference_r={reference_r:g}).",
            "What would this trade have looked like at the planned risk size?",
        )
    elif any(
        n.topic == "position_size" and n.severity in {"warning", "critical"} for n in notes
    ) and (actual_r is None or reference_r is None):
        add(
            "unknown_size_discipline",
            "medium",
            "Risk discipline could not be assessed because actual.risk_r or risk_plan/planned risk reference is missing.",
            "Can the risk plan or actual risk be recorded for the next trade so size discipline is verifiable?",
        )

    if boolish(deep_get(record, "actual", "hesitated", default=False)) or has_any(
        text, [r"hesitat", r"\bfroze\b", r"missed my entry"]
    ):
        add(
            "hesitation",
            "medium",
            "Journal/action evidence suggests planned execution may have been delayed or missed.",
            "What objective trigger would have removed the need for discretion?",
        )

    # Missing evidence is not a deviation, so only missed rules count.
    # The recorded root cause restates another finding, so it is left out.
    missed = [f for f in findings if f.status == "missed" and f.rule != "recorded_root_cause"]
    if len(missed) >= 3:
        add(
            "rule_drift",
            "medium",
            "Multiple process findings suggest possible rule drift.",
            "Which single rule should be simplified and enforced next session?",
        )

    if not tags:
        tags.append(
            BehaviorTag(
                "no_pattern_detected",
                "low",
                "No behavior pattern was detected from the available evidence.",
                "Is there any additional journal context that should be added before finalizing this review?",
            )
        )

    return tags


def compute_score(findings: list[Any]) -> int:
    score = 100
    for item in findings:
        severity = getattr(item, "severity", "info")
        if severity == "critical":
            score -= 30
        elif severity == "warning":
            score -= 15
        elif severity == "info":
            score -= 0
    return max(0, min(100, score))


def determine_verdict(
    findings: list[Finding],
    notes: list[RiskNote],
    tags: list[BehaviorTag],
    record: dict[str, Any],
    execution: list[ExecutionFinding] | None = None,
) -> str:
    # Blocker 1 (2026-05-24 PR-F review): execution warnings/critical must also escalate
    # the verdict — previously a premature_exit produced an execution finding + behavior
    # tag but the verdict still came out OK because only process/risk were inspected.
    all_severities = [*findings, *notes, *(execution or [])]
    critical_count = sum(1 for x in all_severities if getattr(x, "severity", "") == "critical")
    revenge = any(t.tag == "revenge_trade" for t in tags)
    consecutive_losses = number(deep_get(record, "monthly", "consecutive_losses")) or 0
    if critical_count >= 2 or (revenge and consecutive_losses >= 2) or consecutive_losses >= 4:
        return "COOL_DOWN"
    if critical_count >= 1 or deep_get(record, "postmortem", "root_cause") == "rule_violation":
        return "RULE_VIOLATION"
    if any(getattr(x, "severity", "") == "warning" for x in all_severities) or any(
        t.tag != "no_pattern_detected" for t in tags
    ):
        return "REVIEW_REQUIRED"
    return "OK"


def infer_root_cause(record: dict[str, Any], findings: list[Finding], notes: list[RiskNote]) -> str:
    provided = deep_get(record, "postmortem", "root_cause")
    if provided:
        return str(provided)
    if any(n.topic == "position_size" and n.severity in {"warning", "critical"} for n in notes):
        return "risk_sizing"
    if any(
        f.rule in {"setup_confirmation", "stop_change_rule"} and f.severity == "critical"
        for f in findings
    ):
        return "execution"
    if any(f.rule == "market_regime_gate" and f.severity == "critical" for f in findings):
        return "market_environment"
    return "unknown"


def next_session_rules(
    verdict: str, notes: list[RiskNote], tags: list[BehaviorTag], record: dict[str, Any]
) -> list[dict[str, str]]:
    rules: list[dict[str, str]] = []

    def add(rule: str, duration: str, trigger: str, reason: str) -> None:
        if rule not in {r["rule"] for r in rules}:
            rules.append({"rule": rule, "duration": duration, "trigger": trigger, "reason": reason})

    # Blocker 2 follow-up (2026-05-24 PR-F review): the cap-risk rule must
    # only fire when there is explicit evidence that actual risk exceeded the
    # plan (size_creep tag). The missing-risk-data case (unknown_size_discipline)
    # is "unverifiable", not "exceeded", so it gets a different rule asking the
    # trader to record planned/actual risk next time.
    if any(t.tag == "size_creep" for t in tags):
        # Never propose more risk than the trader already allows.
        limits = [
            number(deep_get(record, "planned", "risk_r")),
            number(deep_get(record, "risk_plan", "max_risk_per_trade_r")),
        ]
        cap = min([Decimal("0.5"), *(Decimal(str(x)) for x in limits if x is not None)])
        add(
            f"Cap risk at {cap.normalize()}R for the next two trades unless the trader explicitly modifies the risk plan in the journal.",
            "next_two_trades",
            "size_creep tag",
            "Actual risk exceeded the stated risk plan.",
        )
    elif any(t.tag == "unknown_size_discipline" for t in tags):
        add(
            "On the next trade, record both planned risk_r and actual risk_r in the journal so risk discipline becomes verifiable.",
            "next_trade",
            "unknown_size_discipline tag",
            "Risk discipline could not be assessed because planned or actual risk was missing.",
        )
    if any(t.tag == "fomo_entry" for t in tags):
        add(
            "No new entry without a pre-entry thesis record, invalidation point, and setup-confirmation note.",
            "next_week",
            "possible FOMO entry pattern",
            "The review found evidence of entry before confirmation or fear of missing a move.",
        )
    if any(t.tag == "revenge_trade" for t in tags) or verdict == "COOL_DOWN":
        add(
            "Switch to review-only mode for the next session; do not add new risk until the rule review is journaled.",
            "next_session",
            "possible revenge/cool-down condition",
            "Repeated losses or revenge-trade evidence can escalate risk-taking.",
        )
    if any(t.tag == "stop_moved" for t in tags):
        add(
            "Any stop adjustment must be written before entry; unplanned stop changes require immediate post-trade review.",
            "next_month",
            "unplanned stop move",
            "Stop discipline protects the loss limit and keeps outcomes reviewable.",
        )
    if not rules and verdict != "OK":
        add(
            "Before the next similar trade, resolve each warning or possible pattern in this review in the journal.",
            "next_trade",
            f"{verdict} verdict",
            "The review found missing evidence, a deviation or a possible behavior pattern.",
        )
    if not rules:
        add(
            "Keep the current process rules unchanged and continue journaling every trade outcome.",
            "next_session",
            "no material process issue detected",
            "The available evidence did not show a rule violation.",
        )
    return rules


def build_review(record: dict[str, Any], source_records: list[str]) -> dict[str, Any]:
    validate_record(record)
    process = evaluate_process_adherence(record)
    risk_notes = evaluate_risk_discipline(record)
    execution = evaluate_execution_quality(record)
    tags = detect_behavioral_patterns(record, process, risk_notes)
    verdict = determine_verdict(process, risk_notes, tags, record, execution=execution)
    root_cause = infer_root_cause(record, process, risk_notes)
    review_id = record_id(record) or f"review_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    review_type = str(record.get("review_type") or "single_trade")
    outcome = str(record_outcome(record))

    scores = {
        "process_score": compute_score(process),
        "risk_score": compute_score(risk_notes),
        "execution_score": compute_score(execution),
        "review_quality_score": review_quality_score(record),
    }

    return {
        "schema_version": 1,
        "review_type": review_type,
        "review_id": review_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_records": source_records,
        "overall_verdict": verdict,
        "summary": {
            "outcome": outcome,
            "primary_root_cause": root_cause,
            "secondary_root_causes": infer_secondary_causes(process, risk_notes, tags),
            "confidence": infer_confidence(scores["review_quality_score"], process, risk_notes),
        },
        "scores": scores,
        "process_adherence_findings": [f.to_dict() for f in process],
        "risk_manager_notes": [n.to_dict() for n in risk_notes],
        "execution_quality_assessment": [e.to_dict() for e in execution],
        "behavioral_pattern_tags": [t.to_dict() for t in tags],
        "next_session_operating_rules": next_session_rules(verdict, risk_notes, tags, record),
        "coach_questions": [t.reflection_question for t in tags[:4]],
        "human_decision_gate": {
            "question": "Do you accept these temporary operating rules, modify them, defer the decision, or journal this review only?",
            "allowed_actions": ALLOWED_ACTIONS,
            "default_action": "journal_only",
        },
        "disclaimer": DISCLAIMER,
    }


def review_quality_score(record: dict[str, Any]) -> int:
    expected = [
        ("planned", "risk_r"),
        ("actual", "risk_r"),
        ("risk_plan", "max_risk_per_trade_r"),
        ("postmortem", "root_cause"),
        ("journal", "reflection"),
    ]
    values = [deep_get(record, *path) for path in expected]
    # Blank text and an "unknown" root cause are not evidence.
    present = sum(1 for value in values if any(t not in {"", "unknown"} for t in text_items(value)))
    return int(40 + 60 * (present / len(expected)))


def infer_secondary_causes(
    process: list[Finding], notes: list[RiskNote], tags: list[BehaviorTag]
) -> list[str]:
    causes: list[str] = []
    if any(f.rule == "market_regime_gate" and f.severity == "critical" for f in process):
        causes.append("market_environment")
    if any(n.topic == "position_size" and n.severity in {"warning", "critical"} for n in notes):
        causes.append("risk_sizing")
    if any(t.tag in {"fomo_entry", "revenge_trade", "stop_moved"} for t in tags):
        causes.append("behavior_pattern")
    return list(dict.fromkeys(causes))


def infer_confidence(review_quality: int, process: list[Finding], notes: list[RiskNote]) -> str:
    if review_quality < 60:
        return "low"
    if review_quality >= 85 and (process or notes):
        return "high"
    return "medium"


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# Trade Performance Coach Report: `{report['review_id']}`",
        "",
        f"**Verdict:** `{report['overall_verdict']}`",
        f"**Review type:** `{report['review_type']}`",
        f"**Primary root cause:** `{report['summary']['primary_root_cause']}`",
        "",
        "## Scores",
        "",
    ]
    for key, value in report["scores"].items():
        lines.append(f"- `{key}`: {value}")
    lines.extend(["", "## Process Adherence", ""])
    for item in report["process_adherence_findings"]:
        lines.append(
            f"- **{item['severity'].upper()}** `{item['rule']}` — {item['status']}: {item['evidence']}"
        )
    lines.extend(["", "## Risk Manager Notes", ""])
    for item in report["risk_manager_notes"]:
        lines.append(
            f"- **{item['severity'].upper()}** `{item['topic']}` — {item['finding']} Evidence: {item['evidence']}"
        )
    lines.extend(["", "## Execution Quality", ""])
    for item in report["execution_quality_assessment"]:
        lines.append(
            f"- **{item['severity'].upper()}** `{item['phase']}` — {item['finding']} Evidence: {item['evidence']}"
        )
    lines.extend(["", "## Possible Behavioral Patterns", ""])
    for item in report["behavioral_pattern_tags"]:
        lines.append(f"- `{item['tag']}` ({item['confidence']}): {item['evidence']}")
        lines.append(f"  - Reflection: {item['reflection_question']}")
    lines.extend(["", "## Next-Session Operating Rules", ""])
    for item in report["next_session_operating_rules"]:
        lines.append(f"- **{item['duration']}**: {item['rule']}")
        lines.append(f"  - Trigger: {item['trigger']}")
        lines.append(f"  - Reason: {item['reason']}")
    lines.extend(["", "## Coach Questions", ""])
    for question in report["coach_questions"]:
        lines.append(f"- {question}")
    gate = report["human_decision_gate"]
    lines.extend(
        [
            "",
            "## Human Decision Gate",
            "",
            gate["question"],
            "",
            f"Allowed actions: {', '.join(gate['allowed_actions'])}",
            f"Default action: `{gate['default_action']}`",
            "",
            "## Disclaimer",
            "",
            report["disclaimer"],
            "",
        ]
    )
    return "\n".join(lines)


def write_all(outputs: list[tuple[Path, bytes]]) -> None:
    """Write every report beside its target first, so a failed write changes nothing."""
    staged: list[tuple[Path, Path]] = []
    try:
        for target, content in outputs:
            mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else None
            temporary = target.with_name(f".{secrets.token_hex(8)}.tmp")

            def opener(name: str, flags: int, mode: int | None = mode) -> int:
                return os.open(name, flags, 0o666 if mode is None else mode)

            # "x" refuses an existing file or link at the temporary path.
            with open(temporary, "xb", opener=opener) as handle:
                staged.append((target, temporary))
                handle.write(content)
            if mode is not None:
                temporary.chmod(mode)
        for target, temporary in staged:
            os.replace(temporary, target)
    finally:
        for _, temporary in staged:
            temporary.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Review trade performance records.")
    parser.add_argument(
        "--input",
        action="append",
        required=True,
        help="Input JSON/YAML record. Use one pre-aggregated record for monthly reviews.",
    )
    parser.add_argument(
        "--output-dir",
        default="reports/trade-performance-coach",
        help="Directory for output reports.",
    )
    parser.add_argument("--json-name", default=None, help="Optional JSON output filename.")
    parser.add_argument("--markdown", action="store_true", help="Also write Markdown report.")
    parser.add_argument("--stdout", action="store_true", help="Print JSON report to stdout.")
    args = parser.parse_args(argv)

    input_paths = [Path(p) for p in args.input]
    try:
        records = [load_record(path) for path in input_paths]
        if len(records) != 1:
            for source_record in records:
                validate_record(source_record)
            raise ValueError("supply a single pre-aggregated monthly record for multiple trades")
        report = build_review(records[0], [input_paths[0].as_posix()])
        default_name = f"trade_performance_coach_{report['review_id']}.json"
        name = report_filename(default_name if args.json_name is None else args.json_name)
        out_dir = Path(args.output_dir)
        json_path = out_dir / name
        md_path = json_path.with_suffix(".md")
        for target in [json_path, md_path] if args.markdown else [json_path]:
            if target.is_symlink() or (
                target.exists() and (not target.is_file() or target.samefile(input_paths[0]))
            ):
                raise ValueError("output must be a regular file distinct from the input")
            if target.exists() and not os.access(target, os.W_OK):
                raise ValueError("an existing output file is not writable")
        # Encode both reports first so bad text cannot leave a partial pair.
        outputs = [(json_path, json.dumps(report, indent=2, sort_keys=True) + "\n")]
        if args.markdown:
            outputs.append((md_path, render_markdown(report)))
        encoded = [(target, text.encode("utf-8")) for target, text in outputs]
        out_dir.mkdir(parents=True, exist_ok=True)
        write_all(encoded)
    except MissingDependencyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    if args.stdout:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(json_path)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
