"""Trader Memory Core — review, postmortem, and MAE/MFE calculation."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import thesis_store  # noqa: E402

logger = logging.getLogger(__name__)

JOURNAL_DIR_NAME = "journal"
TERMINAL_STATUSES = {"CLOSED", "INVALIDATED"}


# -- MAE / MFE ----------------------------------------------------------------


def compute_mae_mfe(thesis: dict, price_adapter: Any | None = None) -> dict[str, float | None]:
    """Compute Maximum Adverse Excursion and Maximum Favorable Excursion.

    Args:
        thesis: Thesis dict (must be CLOSED or ACTIVE with entry data).
        price_adapter: Object with get_daily_closes(ticker, from_date, to_date).
                       If None, returns nulls.

    Returns:
        {"mae_pct": float|None, "mfe_pct": float|None, "mae_mfe_source": str|None}
    """
    thesis_store._validate_equity_long_only(thesis)
    result: dict[str, Any] = {"mae_pct": None, "mfe_pct": None, "mae_mfe_source": None}

    if price_adapter is None:
        return result

    entry_price = thesis.get("entry", {}).get("actual_price")
    entry_date = thesis.get("entry", {}).get("actual_date")
    if not entry_price or not entry_date:
        return result

    # Determine end date
    exit_date = thesis.get("exit", {}).get("actual_date")
    if not exit_date:
        # Use today for active theses
        exit_date = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")

    # Normalize dates to YYYY-MM-DD
    from_date = entry_date[:10]
    to_date = exit_date[:10]

    try:
        prices = price_adapter.get_daily_closes(thesis["ticker"], from_date, to_date)
    except Exception as e:
        logger.warning("Failed to fetch prices for %s: %s", thesis["ticker"], e)
        return result

    if not prices:
        return result

    closes = [p["close"] for p in prices]
    min_close = min(closes)
    max_close = max(closes)

    mae_pct = ((min_close - entry_price) / entry_price) * 100
    mfe_pct = ((max_close - entry_price) / entry_price) * 100

    result["mae_pct"] = round(mae_pct, 2)
    result["mfe_pct"] = round(mfe_pct, 2)
    result["mae_mfe_source"] = "fmp_eod"

    return result


# -- Postmortem ----------------------------------------------------------------


def generate_postmortem(
    thesis_id: str,
    state_dir: str,
    price_adapter: Any | None = None,
    journal_dir: str | None = None,
) -> str:
    """Generate a postmortem markdown report for a closed thesis.

    Args:
        thesis_id: Thesis ID to generate postmortem for.
        state_dir: Path to state/theses/ directory.
        price_adapter: Optional FMPPriceAdapter for MAE/MFE.
        journal_dir: Path to journal directory (default: state/journal/).

    Returns:
        Path to the generated postmortem file.
    """
    state_path = Path(state_dir)
    thesis = thesis_store.get(state_path, thesis_id)

    if thesis["status"] not in ("CLOSED", "INVALIDATED"):
        raise ValueError(
            f"Postmortem requires CLOSED or INVALIDATED thesis, got status={thesis['status']}"
        )

    # Validate the output location before mutating the thesis.
    if journal_dir:
        j_dir = Path(journal_dir)
    else:
        j_dir = state_path.parent / JOURNAL_DIR_NAME
    pm_path = j_dir / f"pm_{thesis_id}.md"
    if pm_path.is_symlink():
        raise ValueError("Output path must not be a symbolic link")

    # Unsupported legacy shorts remain inspectable after retirement. Do not
    # calculate long-side metrics or relax update()'s write-time validation.
    # Their historical report masks untrusted accounting without changing state.
    if not thesis_store._has_unsupported_equity_short(thesis):
        # Compute MAE/MFE if possible
        mae_mfe = compute_mae_mfe(thesis, price_adapter)
        outcome_update = {
            "mae_pct": mae_mfe["mae_pct"],
            "mfe_pct": mae_mfe["mfe_pct"],
            "mae_mfe_source": mae_mfe["mae_mfe_source"],
        }
        thesis["outcome"].update(outcome_update)

        # Update thesis with MAE/MFE
        thesis_store.update(state_path, thesis_id, {"outcome": outcome_update})

    # Generate postmortem from template
    j_dir.mkdir(parents=True, exist_ok=True)

    content = _render_postmortem(thesis)
    pm_path.write_text(content, encoding="utf-8", newline="\n")

    logger.info("Generated postmortem: %s", pm_path)
    return str(pm_path)


def _render_postmortem(thesis: dict) -> str:
    """Render postmortem markdown from thesis data."""
    entry = thesis.get("entry", {})
    exit_data = thesis.get("exit", {})
    outcome = thesis.get("outcome", {})
    position = thesis.get("position") or {}

    accounting_note = ""
    if thesis_store._has_unsupported_equity_short(thesis):
        # Mask only the rendering view. Persisted outcomes/provenance are audit
        # evidence, and may contain old long-side values for a legacy short.
        outcome = {
            **outcome,
            "pnl_dollars": None,
            "pnl_pct": None,
            "mae_pct": None,
            "mfe_pct": None,
        }
        position = {**position, "position_value": None, "risk_dollars": None}
        accounting_note = (
            "Historical record only: unsupported legacy equity short. "
            "P&L, MAE/MFE, position valuation and risk are unavailable (—); "
            "stored values were not changed or validated.\n\n"
        )

    evidence_list = "\n".join(f"- {e}" for e in thesis.get("evidence", [])) or "- (none recorded)"

    kill_list = "\n".join(f"- {k}" for k in thesis.get("kill_criteria", [])) or "- (none recorded)"

    def _fmt(val, suffix=""):
        if val is None:
            return "—"
        return f"{val}{suffix}"

    # Position table is unit-aware (D7): position_value/risk_dollars are
    # equity-only fields, just like "shares" — a futures thesis shows its
    # own audit fields (Contracts/Multiplier/Risk-per-contract/Total risk)
    # instead of three blank "—" rows.
    if thesis_store._is_futures(thesis):
        position_rows = (
            f"| Contracts | {_fmt(position.get('quantity'))} |\n"
            f"| Multiplier | {_fmt(position.get('multiplier'))} |\n"
            f"| Risk/Contract ($) | {_fmt(position.get('risk_per_contract_usd'))} |\n"
            f"| Total Risk ($) | {_fmt(position.get('total_risk_usd'))} |"
        )
    else:
        position_rows = (
            f"| Shares | {_fmt(position.get('shares'))} |\n"
            f"| Position Value | {_fmt(position.get('position_value'))} |\n"
            f"| Risk ($) | {_fmt(position.get('risk_dollars'))} |"
        )

    return f"""# Postmortem: {thesis["thesis_id"]}

**Ticker:** {thesis["ticker"]}
**Type:** {thesis["thesis_type"]}
**Status:** {thesis["status"]}

## Thesis

{thesis.get("thesis_statement", "(no statement)")}

## Timeline

| Event | Date | Price |
|-------|------|-------|
| Created | {thesis.get("created_at", "—")} | — |
| Entry | {_fmt(entry.get("actual_date"))} | {_fmt(entry.get("actual_price"))} |
| Exit | {_fmt(exit_data.get("actual_date"))} | {_fmt(exit_data.get("actual_price"))} |

## Outcome

{accounting_note}| Metric | Value |
|--------|-------|
| P&L ($) | {_fmt(outcome.get("pnl_dollars"))} |
| P&L (%) | {_fmt(outcome.get("pnl_pct"), "%")} |
| Holding Days | {_fmt(outcome.get("holding_days"))} |
| Exit Reason | {_fmt(exit_data.get("exit_reason"))} |
| MAE (%) | {_fmt(outcome.get("mae_pct"), "%")} |
| MFE (%) | {_fmt(outcome.get("mfe_pct"), "%")} |

## Position

| Metric | Value |
|--------|-------|
{position_rows}

## Evidence at Entry

{evidence_list}

## Kill Criteria

{kill_list}

## Lessons Learned

{outcome.get("lessons_learned") or "(not yet recorded)"}
"""


# -- Summary Stats -------------------------------------------------------------


def _is_win(outcome: dict) -> bool:
    """Return True when realized P&L is above zero.

    The sign comes from pnl_dollars, because pnl_pct is rounded to two decimals
    and can store a small gain or loss as zero. pnl_pct is the fallback when
    dollars are missing. Breakeven is not a win.
    """
    pnl = outcome.get("pnl_dollars")
    if pnl is None:
        pnl = outcome.get("pnl_pct")
    return pnl is not None and pnl > 0


def _is_winning_trade(thesis: dict) -> bool:
    """Apply _is_win, reading past rounding in records without a position.

    Those records store pnl_dollars per share, so a gain below half a cent is
    saved as zero. The recorded prices are not rounded and decide the sign;
    pnl_pct is used when a price is missing.
    """
    outcome = thesis.get("outcome", {})
    position = thesis.get("position") or {}
    has_quantity = position.get("shares") or position.get("quantity")
    if has_quantity or outcome.get("pnl_dollars") != 0:
        return _is_win(outcome)
    entry_price = thesis.get("entry", {}).get("actual_price")
    exit_price = thesis.get("exit", {}).get("actual_price")
    if entry_price is not None and exit_price is not None:
        return exit_price > entry_price
    return _is_win({"pnl_pct": outcome.get("pnl_pct")})


def _lacks_only_pnl_pct(thesis: dict) -> bool:
    """Return True for a trade with pnl_dollars but no pnl_pct."""
    outcome = thesis.get("outcome", {})
    return outcome.get("pnl_pct") is None and outcome.get("pnl_dollars") is not None


def summary_stats(state_dir: str) -> dict:
    """Compute summary statistics across all terminal theses with P&L.

    Includes CLOSED theses and INVALIDATED theses that have recorded P&L.

    Returns:
        Dict with win_rate, avg_pnl_pct, count, and per-type breakdown.
    """
    state_path = Path(state_dir)
    closed = thesis_store.query(state_path, status="CLOSED")
    invalidated = thesis_store.query(state_path, status="INVALIDATED")
    all_terminal = closed + invalidated

    if not all_terminal:
        return {"count": 0, "win_rate": None, "avg_pnl_pct": None, "by_type": {}}

    stats: dict[str, Any] = {
        "count": 0,
        "wins": 0,
        "total_pnl_pct": 0.0,
        "by_type": {},
    }

    excluded = 0
    missing_pct = 0
    for entry in all_terminal:
        thesis = thesis_store.get(state_path, entry["thesis_id"])
        if thesis_store._has_unsupported_equity_short(thesis):
            excluded += 1
            continue
        outcome = thesis.get("outcome", {})
        pnl_pct = outcome.get("pnl_pct")
        if pnl_pct is None:
            missing_pct += _lacks_only_pnl_pct(thesis)
            continue
        is_win = _is_winning_trade(thesis)

        stats["count"] += 1
        stats["total_pnl_pct"] += pnl_pct
        if is_win:
            stats["wins"] += 1

        ttype = thesis.get("thesis_type", "unknown")
        if ttype not in stats["by_type"]:
            stats["by_type"][ttype] = {"count": 0, "wins": 0, "total_pnl_pct": 0.0}
        stats["by_type"][ttype]["count"] += 1
        stats["by_type"][ttype]["total_pnl_pct"] += pnl_pct
        if is_win:
            stats["by_type"][ttype]["wins"] += 1

    result = {
        "count": stats["count"],
        "win_rate": round(stats["wins"] / stats["count"], 4) if stats["count"] else None,
        "avg_pnl_pct": round(stats["total_pnl_pct"] / stats["count"], 2)
        if stats["count"]
        else None,
        "by_type": {},
    }

    for ttype, ts in stats["by_type"].items():
        result["by_type"][ttype] = {
            "count": ts["count"],
            "win_rate": round(ts["wins"] / ts["count"], 4) if ts["count"] else None,
            "avg_pnl_pct": round(ts["total_pnl_pct"] / ts["count"], 2) if ts["count"] else None,
        }

    if excluded:
        result["excluded_unsupported_equity_shorts"] = excluded
    if missing_pct:
        result["excluded_missing_pnl_pct"] = missing_pct
    return result


def _matches_as_of(entry: dict, as_of: str | None) -> bool:
    if not as_of:
        return True
    if entry.get("status") in TERMINAL_STATUSES:
        return True
    next_review = entry.get("next_review_date")
    return bool(next_review and next_review <= as_of)


def summary_entries(
    state_dir: str,
    *,
    ticker: str | None = None,
    status: str | None = None,
    since: str | None = None,
    as_of: str | None = None,
    by: str | None = None,
) -> dict:
    """Build filtered review-summary data from the lightweight index."""
    state_path = Path(state_dir)
    entries = thesis_store.query(
        state_path,
        ticker=ticker,
        status=status,
        date_from=since,
    )
    entries = [e for e in entries if _matches_as_of(e, as_of)]

    result = {
        "count": len(entries),
        "filters": {
            "ticker": ticker,
            "status": status,
            "since": since,
            "as_of": as_of,
        },
        "entries": entries,
    }
    if by:
        grouped: dict[str, int] = {}
        for entry in entries:
            key = str(entry.get(by) or "unknown")
            grouped[key] = grouped.get(key, 0) + 1
        result["by"] = by
        result["groups"] = grouped
    return result


def format_compact_summary(summary: dict) -> str:
    """Render one line per thesis for CLI scanning."""
    lines = []
    for entry in summary["entries"]:
        parts = [
            entry["thesis_id"],
            entry.get("ticker", "?"),
            entry.get("status", "?"),
            entry.get("thesis_type", "?"),
            f"created={entry.get('created_at', '—')}",
        ]
        next_review = entry.get("next_review_date")
        if next_review:
            parts.append(f"next_review={next_review}")
        lines.append(" | ".join(parts))
    return "\n".join(lines) if lines else "(no theses matched)"


def _terminal_event_date(thesis: dict) -> str | None:
    exit_date = thesis.get("exit", {}).get("actual_date")
    if exit_date:
        return exit_date[:10]
    for event in reversed(thesis.get("status_history", [])):
        if event.get("status") in TERMINAL_STATUSES:
            at = event.get("at")
            if at:
                return at[:10]
    return None


def _month_bounds(month: str) -> tuple[str, str]:
    try:
        start = datetime.strptime(month, "%Y-%m").date()
    except ValueError as e:
        raise ValueError("--month must be YYYY-MM") from e
    if start.month == 12:
        next_month = start.replace(year=start.year + 1, month=1)
    else:
        next_month = start.replace(month=start.month + 1)
    end = next_month - timedelta(days=1)
    return start.isoformat(), end.isoformat()


def monthly_report(
    state_dir: str,
    month: str,
    *,
    journal_dir: str | None = None,
    output: str | None = None,
) -> str:
    """Generate a monthly review markdown report for terminal theses."""
    start, end = _month_bounds(month)
    state_path = Path(state_dir)

    terminal_entries = thesis_store.query(state_path, status="CLOSED") + thesis_store.query(
        state_path, status="INVALIDATED"
    )
    theses = []
    excluded = 0
    for entry in terminal_entries:
        thesis = thesis_store.get(state_path, entry["thesis_id"])
        event_date = _terminal_event_date(thesis)
        if event_date and start <= event_date <= end:
            if thesis_store._has_unsupported_equity_short(thesis):
                excluded += 1
                continue
            theses.append((event_date, thesis))
    theses.sort(key=lambda item: (item[0], item[1]["ticker"]))

    content = _render_monthly_report(month, start, end, theses)
    if excluded:
        content += f"\nExcluded unsupported equity shorts: {excluded}\n"
    missing_pct = sum(_lacks_only_pnl_pct(thesis) for _, thesis in theses)
    if missing_pct:
        content += f"\nExcluded from win rate and average (no pnl_pct): {missing_pct}\n"
    if output:
        out_path = Path(output)
    else:
        j_dir = Path(journal_dir) if journal_dir else state_path.parent / JOURNAL_DIR_NAME
        out_path = j_dir / f"monthly-review-{month}.md"
    if out_path.is_symlink():
        raise ValueError("Output path must not be a symbolic link")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    return str(out_path)


def _render_monthly_report(month: str, start: str, end: str, theses: list[tuple[str, dict]]) -> str:
    counted = [t for _, t in theses if t.get("outcome", {}).get("pnl_pct") is not None]
    pnl_values = [t["outcome"]["pnl_pct"] for t in counted]
    wins = sum(1 for t in counted if _is_winning_trade(t))
    avg_pnl = round(sum(pnl_values) / len(pnl_values), 2) if pnl_values else None

    distribution: dict[Any, int] = {}
    lessons = []
    rows = []
    for event_date, thesis in theses:
        outcome = thesis.get("outcome", {})
        exit_data = thesis.get("exit", {})
        reason = exit_data.get("exit_reason") or thesis.get("status")
        distribution[reason] = distribution.get(reason, 0) + 1
        lesson = outcome.get("lessons_learned")
        if lesson:
            lessons.append(f"- {thesis['ticker']}: {lesson}")
        rows.append(
            "| {date} | {ticker} | {status} | {ttype} | {pnl} | {reason} |".format(
                date=event_date,
                ticker=thesis["ticker"],
                status=thesis["status"],
                ttype=thesis["thesis_type"],
                pnl=outcome.get("pnl_pct", "—"),
                reason=reason,
            )
        )

    if not rows:
        rows.append("| — | — | — | — | — | — |")
    distribution_lines = [f"- {key}: {count}" for key, count in sorted(distribution.items())]
    if not distribution_lines:
        distribution_lines = ["- (none)"]
    if not lessons:
        lessons = ["- (none recorded)"]

    win_rate = round(wins / len(pnl_values), 4) if pnl_values else None
    return f"""# Monthly Review: {month}

**Window:** {start} to {end}

## P&L Summary

- Closed/invalidated theses: {len(theses)}
- Theses with P&L: {len(pnl_values)}
- Win rate: {win_rate}
- Average P&L (%): {avg_pnl}

## Closed Trade Roster

| Date | Ticker | Status | Type | P&L (%) | Outcome |
|------|--------|--------|------|---------|---------|
{chr(10).join(rows)}

## Postmortem Outcome Distribution

{chr(10).join(distribution_lines)}

## Top Lessons

{chr(10).join(lessons)}
"""


# -- CLI -----------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    parser = argparse.ArgumentParser(description="Trader Memory Core — review tools")
    parser.add_argument("--state-dir", default="state/theses")
    sub = parser.add_subparsers(dest="command")

    # review-due
    due_p = sub.add_parser("review-due", help="List theses due for review")
    due_p.add_argument("--as-of", default=None)

    # postmortem
    pm_p = sub.add_parser("postmortem", help="Generate postmortem for a thesis")
    pm_p.add_argument("thesis_id")
    pm_p.add_argument("--journal-dir", default=None)

    # summary
    summary_p = sub.add_parser("summary", help="Show summary statistics")
    summary_p.add_argument("--ticker", default=None)
    summary_p.add_argument("--status", default=None)
    summary_p.add_argument("--since", default=None, help="Filter by created_at >= YYYY-MM-DD")
    summary_p.add_argument("--as-of", default=None, help="Review-due snapshot date YYYY-MM-DD")
    summary_p.add_argument("--by", choices=["status", "thesis_type"], default=None)
    summary_p.add_argument("--compact", action="store_true")

    monthly_p = sub.add_parser("monthly-report", help="Generate monthly review markdown")
    monthly_p.add_argument("--month", required=True, help="Month in YYYY-MM")
    monthly_p.add_argument("--journal-dir", default=None)
    monthly_p.add_argument("--output", default=None)

    args = parser.parse_args(argv)

    if args.command == "review-due":
        as_of = args.as_of or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        results = thesis_store.list_review_due(Path(args.state_dir), as_of)
        print(json.dumps(results, indent=2))
    elif args.command == "postmortem":
        path = generate_postmortem(args.thesis_id, args.state_dir, journal_dir=args.journal_dir)
        print(f"Postmortem generated: {path}")
    elif args.command == "summary":
        if not any([args.ticker, args.status, args.since, args.as_of, args.by, args.compact]):
            s = summary_stats(args.state_dir)
        else:
            s = summary_entries(
                args.state_dir,
                ticker=args.ticker,
                status=args.status,
                since=args.since,
                as_of=args.as_of,
                by=args.by,
            )
        if args.compact:
            print(format_compact_summary(s))
        else:
            print(json.dumps(s, indent=2))
    elif args.command == "monthly-report":
        path = monthly_report(
            args.state_dir,
            args.month,
            journal_dir=args.journal_dir,
            output=args.output,
        )
        print(f"Monthly report generated: {path}")
    else:
        parser.print_help()
        return 1
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        raise SystemExit(1) from None
