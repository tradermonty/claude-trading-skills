"""Which declared Theme Detector inputs were evaluated (docs/dev/evaluation-coverage-contract.md)."""

from __future__ import annotations

import math
import sys

from calculators.industry_ranker import TIMEFRAME_WEIGHTS


def _industry_reason(industry: dict) -> str | None:
    values = [industry.get(key) for key in TIMEFRAME_WEIGHTS]
    if any(value is None for value in values):
        return "missing_data"
    if not all(math.isfinite(value) for value in values):
        return "invalid_data"
    return None


def split_measured_industries(
    industries: list[dict], blank_names: list[str] | tuple = ()
) -> tuple[list[dict], dict[str, str | None]]:
    """Return the rankable industries and one outcome per industry name.

    Run this before outlier capping, which turns an infinite value into a normal one.
    blank_names are industries the provider listed without any performance value.
    """
    measured = []
    outcomes: dict[str, str | None] = dict.fromkeys(blank_names, "missing_data")
    for industry in industries:
        reason = _industry_reason(industry)
        if reason is None:
            measured.append(industry)
        name = industry["name"]
        if reason is None or name not in outcomes:
            outcomes[name] = reason
    unmeasured = sum(reason is not None for reason in outcomes.values())
    if unmeasured:
        print(
            f"  WARNING: {unmeasured} industries lack a usable 1W/1M/3M/6M return; not ranked",
            file=sys.stderr,
        )
    return measured, outcomes


def theme_unavailable(
    theme: dict,
    *,
    volume: float | None,
    sector_uptrend: dict,
    extremity: float | None,
    price_extreme: float | None,
    stocks_expected: bool,
) -> dict[str, str]:
    """Map each applicable scoring input the theme lacks to a reason."""
    unavailable = {}
    if theme.get("proxy_etfs") and volume is None:
        unavailable["volume_intensity"] = "missing_data"
    sectors = set(theme.get("sector_weights", {})) - {"Unknown"}
    if any((sector_uptrend.get(s) or {}).get("ratio") is None for s in sectors):
        unavailable["uptrend_signal"] = "missing_data" if sector_uptrend else "provider_error"
    if stocks_expected and (extremity is None or price_extreme is None):
        unavailable["stock_metrics"] = "missing_data"
    return unavailable


def coverage_line(report: dict) -> str | None:
    """Evaluated / total, verdict, unit split and reasons; None for a report without the block."""
    block = report.get("evaluation_coverage")
    if not block:
        return None
    themes = report["themes"]["all"]
    evaluated_themes = sum(not theme.get("evaluation_unavailable") for theme in themes)
    line = (
        f"{block['evaluated']} / {block['universe_size']} ({block['verdict']}): "
        f"{block['evaluated'] - evaluated_themes} / {block['universe_size'] - len(themes)} "
        f"industries, {evaluated_themes} / {len(themes)} themes"
    )
    reasons = ", ".join(f"{name} {n}" for name, n in block["not_evaluated_reasons"].items())
    return f"{line}; not evaluated: {reasons}" if reasons else line
