#!/usr/bin/env python3
"""
Report Generator for Earnings Trade Analyzer

Generates JSON and Markdown reports from scored earnings trade results.
JSON output uses schema_version "1.0" for pead-screener compatibility.
"""

import json
import os
from datetime import datetime

from _report_provenance import documented


def _format_market_cap(market_cap):
    """Format market cap in human-readable format."""
    if not market_cap or market_cap == 0:
        return "N/A"
    if market_cap >= 1e12:
        return f"${market_cap / 1e12:.1f}T"
    elif market_cap >= 1e9:
        return f"${market_cap / 1e9:.1f}B"
    elif market_cap >= 1e6:
        return f"${market_cap / 1e6:.0f}M"
    else:
        return f"${market_cap:,.0f}"


def _generate_summary(results: list[dict]) -> dict:
    """Generate summary statistics from results.

    Args:
        results: List of scored stock result dicts

    Returns:
        Summary dict with counts by grade.
    """
    summary = {
        "total": len(results),
        "grade_a": 0,
        "grade_b": 0,
        "grade_c": 0,
        "grade_d": 0,
    }

    for r in results:
        grade = r.get("grade", "D")
        if grade == "A":
            summary["grade_a"] += 1
        elif grade == "B":
            summary["grade_b"] += 1
        elif grade == "C":
            summary["grade_c"] += 1
        else:
            summary["grade_d"] += 1

    return summary


def coverage_summary(coverage: dict, total: int) -> str:
    """Describe coverage next to the post-filter count, before the display limit."""
    message = (
        f"Evaluated: {coverage['evaluated']} / {coverage['universe_size']} ({coverage['verdict']})."
    )
    if coverage["verdict"] != "complete":
        if not total:
            message += " The result is undetermined because evaluation is incomplete."
        else:
            message += " Coverage is incomplete. Ranked rows may include fallback scores."
    reasons = coverage["not_evaluated_reasons"]
    if reasons:
        message += " Not evaluated: " + ", ".join(
            f"{name} ({count})" for name, count in reasons.items()
        )
    return message


def generate_json_report(
    results: list[dict],
    metadata: dict,
    output_path: str,
    all_results: list[dict] = None,
    evaluation_coverage: dict = None,
) -> str:
    """Generate JSON report with schema_version "1.0".

    Args:
        results: List of top scored results to include
        metadata: Metadata dict (generated_at, lookback_days, etc.)
        output_path: Path to write JSON file
        all_results: All results for summary counts (defaults to results)
        evaluation_coverage: Outcomes across the full calendar universe

    Returns:
        Path to the generated JSON file.
    """
    if all_results is None:
        all_results = results

    summary = _generate_summary(all_results)

    # Build sector distribution
    sector_distribution = {}
    for r in all_results:
        sector = r.get("sector", "Unknown")
        sector_distribution[sector] = sector_distribution.get(sector, 0) + 1

    report = {
        "schema_version": "1.0",
        "metadata": metadata,
        "results": [
            {
                "symbol": r.get("symbol"),
                "company_name": r.get("company_name"),
                "earnings_date": r.get("earnings_date"),
                "earnings_timing": r.get("earnings_timing"),
                "gap_pct": r.get("gap_pct"),
                "composite_score": r.get("composite_score"),
                "grade": r.get("grade"),
                "current_price": r.get("current_price"),
                "market_cap": r.get("market_cap"),
                "sector": r.get("sector"),
                "components": r.get("components", {}),
                **(
                    {"evaluation_unavailable": r["evaluation_unavailable"]}
                    if "evaluation_unavailable" in r
                    else {}
                ),
            }
            for r in results
        ],
        "summary": summary,
        "sector_distribution": sector_distribution,
    }
    if evaluation_coverage is not None:
        report["evaluation_coverage"] = evaluation_coverage

    os.makedirs(
        os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True
    )

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(documented(report), f, indent=2)

    return output_path


def generate_markdown_report(
    results: list[dict],
    metadata: dict,
    output_path: str,
    all_results: list[dict] = None,
    evaluation_coverage: dict = None,
) -> str:
    """Generate Markdown report with tables.

    Args:
        results: List of top scored results to include
        metadata: Metadata dict
        output_path: Path to write Markdown file
        all_results: All results for summary counts (defaults to results)
        evaluation_coverage: Outcomes across the full calendar universe

    Returns:
        Path to the generated Markdown file.
    """
    if all_results is None:
        all_results = results

    summary = _generate_summary(all_results)
    now = metadata.get("generated_at", datetime.now().isoformat())
    lookback_days = metadata.get("lookback_days", "N/A")

    lines = []
    lines.append("# Earnings Trade Analyzer Report")
    lines.append("")
    lines.append(f"**Generated:** {now}")
    lines.append(f"**Lookback:** {lookback_days} days")
    headline = f"**Total Screened:** {summary['total']}"
    if evaluation_coverage is not None:
        headline += " · " + coverage_summary(evaluation_coverage, summary["total"])
    lines.append(headline)
    timing_unknown_count = metadata.get("timing_unknown_count")
    timing_candidates_total = metadata.get("timing_candidates_total")
    if timing_unknown_count is not None and timing_candidates_total is not None:
        lines.append(
            f"**Timing unknown:** {timing_unknown_count} of {timing_candidates_total} "
            "(gap window assumed AMC)"
        )
    lines.append("")

    # Show top count if limited
    if len(results) < len(all_results):
        lines.append(f"*Showing top {len(results)} of {len(all_results)} candidates*")
        lines.append("")

    # Summary
    lines.append("## Summary")
    lines.append("")
    lines.append("| Grade | Count |")
    lines.append("|-------|-------|")
    lines.append(f"| A (85+) | {summary['grade_a']} |")
    lines.append(f"| B (70-84) | {summary['grade_b']} |")
    lines.append(f"| C (55-69) | {summary['grade_c']} |")
    lines.append(f"| D (<55) | {summary['grade_d']} |")
    lines.append(f"| **Total** | **{summary['total']}** |")
    lines.append("")

    # Results table
    lines.append("## Top Results")
    lines.append("")
    lines.append(
        "| Rank | Symbol | Grade | Score | Gap% | Trend% | Vol Ratio | MA200 | MA50 | Mkt Cap |"
    )
    lines.append(
        "|------|--------|-------|-------|------|--------|-----------|-------|------|---------|"
    )

    for i, r in enumerate(results, 1):
        symbol = r.get("symbol", "???")
        grade = r.get("grade", "D")
        # `or 0` also coerces an explicit None (e.g. an upstream component that
        # failed to compute) so the numeric format specs below never blow up.
        score = r.get("composite_score", 0) or 0
        gap_pct = r.get("gap_pct", 0) or 0
        components = r.get("components", {}) or {}

        trend_pct = components.get("pre_earnings_trend", {}).get("return_20d_pct", 0) or 0
        vol_ratio = components.get("volume_trend", {}).get("vol_ratio_20_60", 0) or 0
        ma200_dist = components.get("ma200_position", {}).get("distance_pct", 0) or 0
        ma50_dist = components.get("ma50_position", {}).get("distance_pct", 0) or 0
        market_cap = r.get("market_cap", 0) or 0

        lines.append(
            f"| {i} | **{symbol}** | {grade} | {score:.1f} | "
            f"{gap_pct:+.1f}% | {trend_pct:+.1f}% | {vol_ratio:.2f}x | "
            f"{ma200_dist:+.1f}% | {ma50_dist:+.1f}% | {_format_market_cap(market_cap)} |"
        )

    lines.append("")

    for row in results:
        if row.get("evaluation_unavailable"):
            components = ", ".join(row["evaluation_unavailable"])
            lines.append(f"- **{row['symbol']}** used fallback scores for {components}.")
            lines.append("")

    # Detailed cards for Grade A and B
    grade_ab = [r for r in results if r.get("grade") in ("A", "B")]
    if grade_ab:
        lines.append("## Grade A & B Details")
        lines.append("")

        for r in grade_ab:
            symbol = r.get("symbol", "???")
            company = r.get("company_name", symbol)
            grade = r.get("grade", "?")
            score = r.get("composite_score", 0) or 0
            gap_pct = r.get("gap_pct", 0) or 0
            earnings_date = r.get("earnings_date", "N/A")
            # `or "unknown"` also handles an explicit None timing (the earnings
            # source may not specify before/after-market), avoiding .upper() on None.
            timing = r.get("earnings_timing", "unknown") or "unknown"
            sector = r.get("sector", "N/A")
            guidance = r.get("guidance", "")
            weakest = r.get("weakest_component", "N/A")
            strongest = r.get("strongest_component", "N/A")
            components = r.get("components", {})

            lines.append(f"### {symbol} - {company} (Grade {grade}, Score {score:.1f})")
            lines.append("")
            lines.append(f"- **Earnings Date:** {earnings_date} ({timing.upper()})")
            lines.append(f"- **Gap:** {gap_pct:+.1f}%")
            lines.append(f"- **Sector:** {sector}")
            lines.append(f"- **Strongest Factor:** {strongest}")
            lines.append(f"- **Weakest Factor:** {weakest}")
            lines.append(f"- **Guidance:** {guidance}")
            lines.append("")

            # Component scores
            lines.append("| Component | Score | Weight | Weighted |")
            lines.append("|-----------|-------|--------|----------|")
            breakdown = r.get("component_breakdown", {})
            for comp_name, comp_data in breakdown.items():
                comp_score = comp_data.get("score", 0) or 0
                comp_weight = comp_data.get("weight", 0) or 0
                comp_weighted = comp_data.get("weighted_score", 0) or 0
                lines.append(
                    f"| {comp_name} | {comp_score:.0f} | {comp_weight:.0%} | {comp_weighted:.1f} |"
                )
            lines.append("")

    # Sector distribution
    sector_distribution = {}
    for r in all_results:
        sector = r.get("sector", "Unknown")
        sector_distribution[sector] = sector_distribution.get(sector, 0) + 1

    if sector_distribution:
        lines.append("## Sector Distribution")
        lines.append("")
        lines.append("| Sector | Count |")
        lines.append("|--------|-------|")
        for sector, count in sorted(sector_distribution.items(), key=lambda x: -x[1]):
            lines.append(f"| {sector} | {count} |")
        lines.append("")

    # Methodology reference
    lines.append("---")
    lines.append("")
    lines.append("*Scoring methodology reference: see `references/scoring_methodology.md`*")
    lines.append("")

    os.makedirs(
        os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True
    )

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    return output_path
