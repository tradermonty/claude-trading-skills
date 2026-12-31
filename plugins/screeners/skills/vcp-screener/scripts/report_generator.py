#!/usr/bin/env python3
"""
VCP Screener Report Generator

Generates JSON and Markdown reports for VCP screening results.

Outputs:
- JSON: Structured data for programmatic use
- Markdown: Human-readable ranked list with VCP pattern details
"""

import html
import json
import re
from typing import Optional

from _report_provenance import documented
from calculators.pattern_classifier import is_strict_vcp
from calculators.setup_rank_calculator import (
    breakouts_today,
    focus_candidates,
    ordered_setup_candidates,
    report_finviz_urls,
)


def _md(value) -> str:
    """Escape provider text so it stays plain text in Markdown paragraphs and tables."""
    text = html.escape(" ".join(str(value).split()), quote=False)
    text = re.sub(r"([\\`*_\[\]|~])", r"\\\1", text)
    # GFM would autolink these; escaping keeps provider text plain text.
    text = text.replace("://", "\\://").replace("@", "\\@")
    return text.replace("www.", "www\\.")


def generate_json_report(
    results: list[dict],
    metadata: dict,
    output_file: str,
    all_results: Optional[list[dict]] = None,
    evaluation_coverage: Optional[dict] = None,
):
    """Generate JSON report with screening results.

    Args:
        results: Top results to include in report detail
        metadata: Screening metadata
        output_file: Output file path
        all_results: Full candidate list for summary stats (defaults to results)
    """
    summary_source = all_results if all_results is not None else results
    sector_counts = {}
    for stock in summary_source:
        s = stock.get("sector", "Unknown")
        sector_counts[s] = sector_counts.get(s, 0) + 1

    report = {
        "schema_version": "1.0",
        "metadata": metadata,
        "results": results,
        "summary": _generate_summary(summary_source),
        "sector_distribution": sector_counts,
        "finviz_urls": report_finviz_urls(summary_source),
    }
    if evaluation_coverage is not None:
        report["evaluation_coverage"] = evaluation_coverage

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(documented(report), f, indent=2, default=str)

    print(f"  JSON report saved to: {output_file}")


def generate_markdown_report(
    results: list[dict],
    metadata: dict,
    output_file: str,
    all_results: Optional[list[dict]] = None,
    evaluation_coverage: Optional[dict] = None,
):
    """Generate Markdown report with VCP screening results.

    Args:
        results: Top results to include in report detail
        metadata: Screening metadata
        output_file: Output file path
        all_results: Full candidate list for summary stats (defaults to results)
    """
    lines = []

    # Header
    lines.append("# VCP Screener Report - Minervini Volatility Contraction Pattern")
    lines.append(f"**Generated:** {metadata.get('generated_at', 'N/A')}")
    lines.append(f"**Universe:** {metadata.get('universe_description', 'S&P 500')}")
    lines.append("")
    lines.append("---")
    lines.append("")

    exclusions = metadata.get("price_bar_gap_exclusions", [])
    if exclusions:
        lines.append(
            f"> Data quality warning: incomplete screening. {len(exclusions)} candidate(s) "
            "excluded for missing or invalid consumed price-bar data."
        )
        lines.append("")
        for exclusion in exclusions:
            lines.append(f"- **{exclusion['symbol']}:** {_md(exclusion['reason'])}")
        lines.append("")

    # Screening funnel
    funnel = metadata.get("funnel", {})
    lines.append("## Screening Funnel")
    lines.append("")
    lines.append("| Stage | Count |")
    lines.append("|-------|-------|")
    lines.append(f"| Universe | {funnel.get('universe', 'N/A')} |")
    lines.append(f"| Pre-filter passed | {funnel.get('pre_filter_passed', 'N/A')} |")
    lines.append(f"| Trend Template passed | {funnel.get('trend_template_passed', 'N/A')} |")
    lines.append(f"| VCP candidates | {funnel.get('vcp_candidates', len(results))} |")
    lines.append("")
    incomplete = evaluation_coverage is not None and evaluation_coverage["verdict"] != "complete"
    if evaluation_coverage is not None:
        lines.append(
            f"**Evaluation coverage:** {evaluation_coverage['evaluated']}/"
            f"{evaluation_coverage['universe_size']} evaluated ({evaluation_coverage['verdict']})."
        )
        if evaluation_coverage["not_evaluated_reasons"]:
            reasons = ", ".join(
                f"{key}: {count}"
                for key, count in evaluation_coverage["not_evaluated_reasons"].items()
            )
            lines.append(f"Not evaluated: {reasons}. Missing members may change the conclusion.")
        if incomplete:
            lines.append(
                "Result undetermined for the full universe; shown candidates cover only evaluated members."
            )
        lines.append("")

    # Show "top X of Y" when not all results are displayed
    total_candidates = len(all_results) if all_results is not None else len(results)
    showing_count = len(results)
    if showing_count < total_candidates:
        lines.append(
            f"**Showing top {showing_count} of {total_candidates} candidates** (sorted by composite score)"
        )
        lines.append("")

    lines.append("---")
    lines.append("")

    full = all_results if all_results is not None else results
    lines.extend(_finviz_section(full))
    lines.extend(_breakouts_today_section(full))
    lines.extend(_focus_section(full))
    lines.extend(_setup_candidates_section(full))

    # Quick-scan summary table (all displayed candidates at a glance)
    if results:
        lines.append("## Quick Scan")
        lines.append("")
        lines.append("| # | Symbol | Quality | State | Type | Price | Pivot Dist |")
        lines.append("|---|--------|---------|-------|------|-------|------------|")
        for i, stock in enumerate(results, 1):
            sym = stock.get("symbol", "?")
            q_rating = stock.get("quality_rating", stock.get("rating", "N/A"))
            quality = f"{stock.get('composite_score', 0):.0f} ({q_rating})"
            state = stock.get("execution_state", "—")
            ptype = stock.get("pattern_type", "—")
            price = stock.get("price", 0) or 0
            dist = stock.get("distance_from_pivot_pct")
            dist_str = f"{dist:+.1f}%" if dist is not None else "—"
            cap_marker = "★" if stock.get("state_cap_applied") else ""
            lines.append(
                f"| {i} | {sym} | {quality}{cap_marker} | {state} | {ptype} | ${price:.2f} | {dist_str} |"
            )
        lines.append("")
        lines.append("★ = State Cap applied (rating downgraded from raw score)")
        lines.append("")

    lines.append("---")
    lines.append("")

    # Split results into entry_ready sections
    section_a = [s for s in results if s.get("entry_ready", False)]
    section_b = [s for s in results if not s.get("entry_ready", False)]

    # Section A: Pre-Breakout Watchlist
    count_label_a = f"{len(section_a)} stock{'s' if len(section_a) != 1 else ''}"
    lines.append(f"## Section A: Pre-Breakout Watchlist ({count_label_a})")
    lines.append("")
    if section_a:
        for i, stock in enumerate(section_a, 1):
            lines.extend(_format_stock_entry(i, stock))
    else:
        lines.append(
            "Result undetermined: incomplete evaluation coverage."
            if incomplete
            else "No actionable pre-breakout candidates found."
        )
        lines.append("")

    # Section B: Extended / Quality VCP
    count_label_b = f"{len(section_b)} stock{'s' if len(section_b) != 1 else ''}"
    lines.append(f"## Section B: Extended / Quality VCP ({count_label_b})")
    lines.append("")
    if section_b:
        for i, stock in enumerate(section_b, 1):
            lines.extend(_format_stock_entry(i, stock))
    else:
        lines.append(
            "Result undetermined: incomplete evaluation coverage."
            if incomplete
            else "No extended VCP candidates."
        )
        lines.append("")

    # Summary statistics
    lines.append("---")
    lines.append("")
    lines.append("## Summary Statistics")
    summary_source = all_results if all_results is not None else results
    summary = _generate_summary(summary_source)
    lines.append(f"- **Total VCP Candidates:** {summary['total']}")
    lines.append(f"- **Textbook VCP:** {summary['textbook']}")
    lines.append(f"- **Strong VCP:** {summary['strong']}")
    lines.append(f"- **Good VCP:** {summary['good']}")
    lines.append(f"- **Developing VCP:** {summary['developing']}")
    lines.append(f"- **Weak / No VCP:** {summary['weak']}")
    lines.append("")
    lines.append("*Counts are based on final rating (after state caps).*")
    lines.append("")

    # Sector distribution (use all_results for full picture)
    sectors = {}
    for stock in summary_source:
        s = stock.get("sector", "Unknown")
        sectors[s] = sectors.get(s, 0) + 1

    if sectors:
        lines.append("### Sector Distribution")
        lines.append("")
        lines.append("| Sector | Count |")
        lines.append("|--------|-------|")
        for sector, count in sorted(sectors.items(), key=lambda x: -x[1]):
            lines.append(f"| {_md(sector)} | {count} |")
        lines.append("")

    # API usage
    api_stats = metadata.get("api_stats", {})
    if api_stats:
        lines.append("### API Usage")
        lines.append(f"- **API Calls Made:** {api_stats.get('api_calls_made', 'N/A')}")
        lines.append(f"- **Cache Entries:** {api_stats.get('cache_entries', 'N/A')}")
        lines.append("")

    # Methodology
    lines.append("---")
    lines.append("")
    lines.append("## Methodology")
    lines.append("")
    lines.append("This screener implements Mark Minervini's Volatility Contraction Pattern (VCP):")
    lines.append("")
    lines.append("1. **Trend Template** (25%) - 7-point Stage 2 uptrend filter")
    lines.append(
        "2. **Contraction Quality** (25%) - VCP pattern with successive tighter corrections"
    )
    lines.append("3. **Volume Pattern** (20%) - Volume dry-up near pivot point")
    lines.append("4. **Pivot Proximity** (15%) - Distance from breakout level")
    lines.append("5. **Relative Strength** (15%) - Minervini-weighted RS vs S&P 500")
    lines.append("")
    lines.append(
        "For detailed methodology, see the VCP methodology reference in the vcp-screener skill directory."
    )
    lines.append("")

    # Disclaimer
    lines.append("---")
    lines.append("")
    lines.append(
        "**Disclaimer:** This screener is for educational and informational purposes only. "
        "Not investment advice. Always conduct your own research and consult a financial "
        "advisor before making investment decisions. Past patterns do not guarantee future results."
    )
    lines.append("")

    with open(output_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"  Markdown report saved to: {output_file}")


def _breakouts_today_section(results: list[dict]) -> list[str]:
    """Names that broke out on the screening day: early entry, setup pivot, or both."""
    hits = breakouts_today(results)
    if not hits:
        return []
    lines = [
        "## Breakouts Today",
        "",
        "Closed above a level known the day before, on volume of at least 1.4x the 50-day "
        "average. Early: the high of the shortest tight pause (3-10 sessions, range <= 8%, "
        "quiet volume). Pivot: yesterday's setup-candidate pivot. These names often leave the "
        "setup table on the breakout day because they close above its band. Minervini's entries "
        "cluster on such days; how the breakouts performed afterwards was not measured.",
        "",
        "| Symbol | Trigger | Level | Close | Above level | Volume |",
        "|--------|---------|-------|-------|-------------|--------|",
    ]
    for r in hits:
        e, p = r.get("early_entry") or {}, r.get("breakout_today") or {}
        early, pivot = bool(e.get("triggered_today")), bool(p.get("triggered_today"))
        trigger = "both" if early and pivot else "early" if early else "pivot"
        level = p.get("pivot_price") if pivot else e.get("pause_high")
        close = e.get("close") or r.get("price")  # the evaluated bar's close, not the quote
        above = (close / level - 1) * 100 if close and level else None
        vol = max(e.get("trigger_volume_ratio") or 0, p.get("volume_ratio") or 0)
        lines.append(
            f"| {r.get('symbol', '?')} | {trigger} | {f'${level:.2f}' if level else 'N/A'} | "
            f"{f'${close:.2f}' if close else 'N/A'} | {f'{above:+.1f}%' if above is not None else 'N/A'} | "
            f"{vol:.2f}x |"
        )
    lines.extend(["", "---", ""])
    return lines


def _finviz_section(results: list[dict]) -> list[str]:
    """Finviz chart links for the strict VCP names and the setup tier."""
    urls = report_finviz_urls(results)
    if not any(urls.values()):
        return []
    lines = ["## Finviz Charts", ""]
    for label, key in (
        ("Breakouts today", "breakouts_today"),
        ("Focus list", "focus"),
        ("Strict VCP", "strict_vcp"),
        ("Setup candidates (rank order)", "setup_candidates"),
    ):
        for i, url in enumerate(urls[key], 1):
            part = f" ({i}/{len(urls[key])})" if len(urls[key]) > 1 else ""
            lines.append(f"- {label}{part}: {url}")
    lines.extend(["", "---", ""])
    return lines


def _focus_section(results: list[dict]) -> list[str]:
    """Setup candidates marked focus: RS top half, near the pivot, shallow base."""
    cands = focus_candidates(results)
    if not cands:
        return []
    lines = [
        "## Focus List",
        "",
        "Setup candidates whose 12-month return versus SPY is in the top half of the day's "
        "candidates, whose close is within -5% to +3% of the pivot, and whose base is at most "
        "8% deep (a nearby stop). In research on periods not used to choose the rule it kept "
        "about a third of the candidates and 13 of 17 Minervini entries (about 6 by chance). "
        "A short list to read first, not a buy signal.",
        "",
        "| Rank | Symbol | Setup | Pivot | Dist | Base depth | 12M RS vs SPY |",
        "|------|--------|-------|-------|------|------------|---------------|",
    ]
    for r in cands:
        sc = r["setup_candidate"]
        pivot, dist = sc.get("pivot_price"), sc.get("distance_to_pivot_pct")
        depth, rs = sc.get("base_depth_pct"), sc.get("rs_252_vs_spy")
        lines.append(
            f"| {sc.get('rank') or '-'} | {r.get('symbol', '?')} | {sc.get('setup_type') or '-'} | "
            f"{f'${pivot:.2f}' if pivot else 'N/A'} | {f'{dist:+.1f}%' if dist is not None else 'N/A'} | "
            f"{f'{depth:.1f}%' if depth is not None else 'N/A'} | {f'{rs:+.1f}' if rs is not None else 'N/A'} |"
        )
    lines.extend(["", "---", ""])
    return lines


def _setup_candidates_section(results: list[dict]) -> list[str]:
    """Broader candidate tier: VCP-variant or cup/cheat bases at their pivot (not buy signals)."""
    cands = ordered_setup_candidates(results)
    if not cands:
        return []
    lines = [
        "## Setup Candidates (broader tier)",
        "",
        "Bases at or just below their pivot (-8% to +3%) from a relaxed VCP, a cup with "
        "handle / cheat pause, or a short base after a power move. This is a watchlist tier, "
        "wider than the strict VCP criteria; it is not a buy signal on its own.",
        "",
        "Ordered by the mean of three ranks: 12-month return versus SPY, 50-day average dollar "
        "volume, and volume dry-up (10-day / 50-day). Focus names are listed separately above.",
        "",
        "| Rank | Symbol | Setup | Entry zone | Pivot | Dist | Strict VCP | Young stock |",
        "|------|--------|-------|------------|-------|------|------------|-------------|",
    ]
    for r in cands:
        sc = r["setup_candidate"]
        pivot = sc.get("pivot_price")
        dist = sc.get("distance_to_pivot_pct")
        rank = sc.get("rank")
        lines.append(
            f"| {rank if rank is not None else '-'} | "
            f"{r.get('symbol', '?')} | {sc.get('setup_type') or '-'} | {sc.get('entry_zone') or '-'} | "
            f"{f'${pivot:.2f}' if pivot else 'N/A'} | {f'{dist:+.1f}%' if dist is not None else 'N/A'} | "
            f"{'yes' if is_strict_vcp(r) else 'no'} | {'yes' if sc.get('young_stock') else 'no'} |"
        )
    lines.extend(["", "---", ""])
    return lines


def _format_stock_entry(rank: int, stock: dict) -> list[str]:
    """Format a single stock entry for the Markdown report."""
    lines = []

    # Header — symbol + company name only
    lines.append(f"### {rank}. {stock['symbol']} - {_md(stock.get('company_name', 'N/A'))}")

    # 2-axis quality line: Quality (pre-cap) | State | Type + final rating
    quality_rating = stock.get("quality_rating", stock.get("rating", "N/A"))
    final_rating = stock.get("rating", "N/A")
    composite = stock.get("composite_score", 0)
    execution_state = stock.get("execution_state", "—")
    pattern_type = stock.get("pattern_type", "—")
    cap_note = ""
    if stock.get("state_cap_applied"):
        cap_note = f" ★ → {final_rating}"
    lines.append(
        f"**Quality:** {composite:.0f}/100 ({quality_rating}){cap_note} | "
        f"**State:** {execution_state} | "
        f"**Type:** {pattern_type}"
    )

    validation = (stock.get("vcp_pattern") or {}).get("validation") or {}
    if validation.get("tail_invalidated"):
        lines.append("**Broken base:** " + _md("; ".join(validation["issues"])))

    # Basic info
    price = stock.get("price", 0) or 0
    mcap = stock.get("market_cap", 0) or 0
    mcap_str = (
        f"${mcap / 1e9:.1f}B" if mcap >= 1e9 else (f"${mcap / 1e6:.0f}M" if mcap > 0 else "N/A")
    )
    lines.append(
        f"**Price:** ${price:.2f} | **Market Cap:** {mcap_str} | "
        f"**Sector:** {_md(stock.get('sector', 'N/A'))}"
    )
    lines.append("")

    # Component breakdown table
    lines.append("| Component | Score | Details |")
    lines.append("|-----------|-------|---------|")

    # Trend Template
    tt = stock.get("trend_template", {})
    tt_score = tt.get("score", 0)
    tt_pass = f"{tt.get('criteria_passed', 0)}/7 criteria"
    ext_penalty = tt.get("extended_penalty", 0)
    if ext_penalty < 0:
        raw = tt.get("raw_score", tt_score)
        tt_pass += f" (raw {raw:.0f}, ext {ext_penalty:+d})"
    lines.append(f"| Trend Template | {tt_score:.0f}/100 | {tt_pass} |")

    # Contraction Quality
    vcp = stock.get("vcp_pattern", {})
    vcp_score = vcp.get("score", 0)
    num_c = vcp.get("num_contractions", 0)
    contractions = vcp.get("contractions", [])
    depths = ", ".join([f"{c['label']}={c['depth_pct']:.1f}%" for c in contractions[:4]])
    lines.append(f"| Contraction Quality | {vcp_score:.0f}/100 | {num_c} contractions: {depths} |")

    # Volume Pattern
    vol = stock.get("volume_pattern", {})
    vol_score = vol.get("score", 0)
    dry_up = vol.get("dry_up_ratio")
    dry_up_str = f"Dry-up: {dry_up:.3f}" if dry_up is not None else "N/A"
    lines.append(f"| Volume Pattern | {vol_score:.0f}/100 | {dry_up_str} |")

    # Pivot Proximity
    piv = stock.get("pivot_proximity", {})
    piv_score = piv.get("score", 0)
    dist = piv.get("distance_from_pivot_pct")
    status = piv.get("trade_status", "N/A")
    dist_str = f"{dist:+.1f}% from pivot" if dist is not None else "N/A"
    lines.append(f"| Pivot Proximity | {piv_score:.0f}/100 | {dist_str} ({status}) |")

    # Relative Strength
    rs = stock.get("relative_strength", {})
    rs_score = rs.get("score", 0)
    rs_rank = rs.get("rs_rank_estimate", "N/A")
    rs_percentile = rs.get("rs_percentile")
    weighted_rs = rs.get("weighted_rs")
    if rs_percentile is not None:
        rs_str = f"RS Percentile: {rs_percentile}"
    else:
        rs_str = f"RS Rank ~{rs_rank}"
    if weighted_rs is not None:
        rs_str += f", Weighted RS: {weighted_rs:+.1f}%"
    lines.append(f"| Relative Strength | {rs_score:.0f}/100 | {rs_str} |")

    lines.append("")

    # Trade setup (distance-aware)
    pivot_price = vcp.get("pivot_price")
    stop_loss = piv.get("stop_loss_price")
    risk_pct = piv.get("risk_pct")
    dist = piv.get("distance_from_pivot_pct")
    trade_status = piv.get("trade_status", "")

    lines.append("**Trade Setup:**")

    if trade_status == "BELOW STOP LEVEL":
        # Stop violated: setup is invalidated
        lines.append(f"- Pivot: ${pivot_price:.2f}" if pivot_price else "- Pivot: N/A")
        lines.append(f"- Stop-loss: ${stop_loss:.2f}" if stop_loss else "- Stop-loss: N/A")
        lines.append("- **STOP VIOLATED:** Price is below stop-loss level — setup invalidated.")
        lines.append("- Action: Do not enter. Wait for a new base to form.")
    elif dist is not None and dist > 10:
        # Overextended: trade missed
        lines.append(
            f"- Original pivot: ${pivot_price:.2f} (current price is +{dist:.1f}% above)"
            if pivot_price
            else "- Pivot: N/A"
        )
        if risk_pct is not None:
            lines.append(
                f"- TRADE MISSED: Entry at current level requires {risk_pct:.1f}% "
                "stop distance — not a valid setup."
            )
        else:
            lines.append("- TRADE MISSED: Too far above pivot for a valid entry.")
        lines.append("- Action: Wait for new base formation and a new pivot point.")
    elif dist is not None and 5 < dist <= 10:
        # Chase warning zone
        lines.append(f"- Pivot: ${pivot_price:.2f}" if pivot_price else "- Pivot: N/A")
        lines.append(f"- Stop-loss: ${stop_loss:.2f}" if stop_loss else "- Stop-loss: N/A")
        lines.append(
            f"- Risk from current price: {risk_pct:.1f}%" if risk_pct is not None else "- Risk: N/A"
        )
        lines.append(
            f"- WARNING: +{dist:.1f}% above pivot — consider waiting for pullback to pivot."
        )
    else:
        # Normal range (-8% to +5%) or below
        lines.append(f"- Pivot: ${pivot_price:.2f}" if pivot_price else "- Pivot: N/A")
        lines.append(f"- Stop-loss: ${stop_loss:.2f}" if stop_loss else "- Stop-loss: N/A")
        lines.append(f"- Risk: {risk_pct:.1f}%" if risk_pct is not None else "- Risk: N/A")

    guidance = stock.get("guidance", "N/A")

    if trade_status == "BELOW STOP LEVEL":
        guidance = "STOP VIOLATED — setup invalidated. Do not enter."
    elif "EXTENDED" in trade_status or "OVEREXTENDED" in trade_status:
        dist_val = piv.get("distance_from_pivot_pct", 0)
        guidance += (
            f" | WARNING: Stock is +{dist_val:.1f}% above pivot - "
            "Minervini advises against chasing >5% above pivot"
        )

    lines.append(f"- Guidance: {guidance}")
    lines.append("")
    lines.append("---")
    lines.append("")

    return lines


def _rating_indicator(score: float, valid_vcp: bool = True) -> str:
    """Get indicator for rating."""
    if not valid_vcp:
        return "[PATTERN NOT CONFIRMED]"
    if score >= 90:
        return "[TEXTBOOK]"
    elif score >= 80:
        return "[STRONG]"
    elif score >= 70:
        return "[GOOD]"
    elif score >= 60:
        return "[DEVELOPING]"
    else:
        return ""


def _generate_summary(results: list[dict]) -> dict:
    """Generate summary statistics based on rating (not raw composite_score).

    Uses the ``rating`` field so that valid_vcp-capped stocks are counted
    correctly (e.g. composite=72 but rating='Developing VCP' counts as
    developing, not good).
    """
    total = len(results)
    textbook = sum(1 for s in results if s.get("rating") == "Textbook VCP")
    strong = sum(1 for s in results if s.get("rating") == "Strong VCP")
    good = sum(1 for s in results if s.get("rating") == "Good VCP")
    developing = sum(1 for s in results if s.get("rating") == "Developing VCP")
    weak = sum(1 for s in results if s.get("rating") in ("Weak VCP", "No VCP"))

    return {
        "total": total,
        "textbook": textbook,
        "strong": strong,
        "good": good,
        "developing": developing,
        "weak": weak,
    }
