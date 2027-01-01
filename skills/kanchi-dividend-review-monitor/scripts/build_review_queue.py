#!/usr/bin/env python3
"""
Build Kanchi-style dividend review queue from normalized monitoring input.

This script is intentionally data-source agnostic:
- Upstream jobs fetch dividend/filing/fundamental data.
- This script only applies deterministic T1-T6 rules.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

SEVERITY_RANK = {"OK": 0, "INSUFFICIENT_DATA": 1, "WARN": 2, "REVIEW": 3}
FINDING_STATUS = {"NOT_EVALUATED": "INSUFFICIENT_DATA"}
INSTRUMENT_DENOMINATOR = {
    "stock": "fcf",
    "etf": "fcf",
    "reit": "ffo",
    "bdc": "nii",
}
T4_KEYWORDS = [
    "item 4.02",
    "non-reliance",
    "restatement",
    "material weakness",
    "sec investigation",
]
T6_FLAG_KEYS = ("cut_flag", "variable_policy_flag", "freeze_flag", "special_dividend_flag")


@dataclass
class TriggerFinding:
    trigger: str
    status: str
    reason: str
    evidence: dict[str, Any] = field(default_factory=dict)


def not_evaluated(trigger: str, reason: str, evidence: dict[str, Any] | None = None):
    return TriggerFinding(
        trigger=trigger,
        status="NOT_EVALUATED",
        reason=reason,
        evidence=evidence or {},
    )


def to_float(value: Any) -> float | None:
    """A finite float, or None for missing, non-numeric or non-finite input."""
    try:
        if value is None or isinstance(value, bool):
            return None
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def normalize_dividends_paid(raw: Any) -> tuple[float | None, bool]:
    """Distribution magnitude and whether a negative raw outflow sign was normalized.

    The normalized input uses a positive magnitude; a raw cash-flow-statement
    outflow (negative) is accepted and converted to its magnitude.
    """
    value = to_float(raw)
    if value is None:
        return None, False
    if value < 0:
        return abs(value), True
    return value, False


def float_history(raw: Any) -> list[float | None]:
    """Finite values in order, keeping None placeholders for missing periods.

    A gap must stay visible so consecutive-period rules cannot bridge it.
    """
    if not isinstance(raw, list):
        return []
    return [to_float(item) for item in raw]


def _last_two_finite(history: list[float | None]) -> tuple[float, float] | None:
    """The last two history entries when both are finite, else None."""
    if len(history) < 2:
        return None
    last, prev = history[-1], history[-2]
    if last is None or prev is None:
        return None
    return prev, last


def _coverage_trend(history: list[float | None]) -> tuple[bool, bool]:
    """(falling, weak) from the latest coverage observations; a gap breaks the trend."""
    last = history[-1] if history else None
    prev = history[-2] if len(history) >= 2 else None
    falling = last is not None and prev is not None and last < prev
    weak = last is not None and last < 2.5
    return falling, weak


def rank(status: str) -> int:
    return SEVERITY_RANK.get(status, 0)


def t1_dividend_cut_or_suspension(holding: dict[str, Any]) -> TriggerFinding | None:
    dividend = holding.get("dividend")
    if not isinstance(dividend, dict):
        return not_evaluated("T1", "T1 not evaluated: dividend inputs are missing.")
    latest = to_float(dividend.get("latest_regular"))
    prior = to_float(dividend.get("prior_regular"))
    missing = bool(dividend.get("is_missing", False))
    evidence = {"latest_regular": latest, "prior_regular": prior, "is_missing": missing}

    if missing:
        return TriggerFinding(
            trigger="T1",
            status="REVIEW",
            reason="Dividend data missing; suspension or data integrity issue possible.",
            evidence=evidence,
        )

    if latest is None:
        return not_evaluated(
            "T1",
            "T1 not evaluated: dividend.latest_regular is missing or non-finite.",
            evidence,
        )

    if latest <= 0:
        return TriggerFinding(
            trigger="T1",
            status="REVIEW",
            reason="Latest regular dividend is zero.",
            evidence=evidence,
        )

    if prior is None:
        return not_evaluated(
            "T1",
            "T1 not evaluated: dividend.prior_regular is missing or non-finite.",
            evidence,
        )

    if prior > 0 and latest < prior * 0.99:
        return TriggerFinding(
            trigger="T1",
            status="REVIEW",
            reason="Latest regular dividend is lower than prior regular dividend by more than 1%.",
            evidence=evidence,
        )

    return None


def t2_coverage_deterioration(holding: dict[str, Any]) -> TriggerFinding | None:
    instrument = str(holding.get("instrument_type", "stock")).lower()
    cashflow = holding.get("cashflow")
    denominator_key = INSTRUMENT_DENOMINATOR.get(instrument, "fcf")
    if not isinstance(cashflow, dict):
        return not_evaluated(
            "T2",
            "T2 not evaluated: cashflow inputs are missing.",
            {"instrument_type": instrument, "denominator_key": denominator_key},
        )
    denominator = to_float(cashflow.get(denominator_key))
    dividends_paid, sign_normalized = normalize_dividends_paid(cashflow.get("dividends_paid"))
    ratio_history = float_history(cashflow.get("coverage_ratio_history"))

    evidence = {
        "instrument_type": instrument,
        "denominator_key": denominator_key,
        "denominator_value": denominator,
        "dividends_paid": dividends_paid,
        "dividends_paid_sign_normalized": sign_normalized,
        "coverage_ratio_history": ratio_history,
    }

    if denominator is not None and dividends_paid is not None:
        if denominator <= 0 and dividends_paid > 0:
            return TriggerFinding(
                trigger="T2",
                status="REVIEW",
                reason="Distribution is positive while denominator is non-positive.",
                evidence=evidence,
            )
    current_ratio: float | None = None
    if denominator is not None and dividends_paid is not None and denominator > 0:
        current_ratio = dividends_paid / denominator
        if not math.isfinite(current_ratio):
            raise ValueError("T2 payout ratio is outside the supported numeric range.")
        evidence["current_ratio"] = round(current_ratio, 4)

    pair = _last_two_finite(ratio_history)
    if pair is not None and pair[0] > 1.0 and pair[1] > 1.0:
        return TriggerFinding(
            trigger="T2",
            status="REVIEW",
            reason="Coverage ratio above 1.0 for two consecutive periods.",
            evidence=evidence,
        )

    if current_ratio is not None and current_ratio > 1.0:
        # If the history likely excludes current period, still escalate if prior period is also > 1.0.
        last_ratio = ratio_history[-1] if ratio_history else None
        if last_ratio is not None and last_ratio > 1.0:
            return TriggerFinding(
                trigger="T2",
                status="REVIEW",
                reason="Coverage ratio above 1.0 for two consecutive periods.",
                evidence=evidence,
            )
        # Single-period breach can be noisy; classify as WARN unless sustained.
        return TriggerFinding(
            trigger="T2",
            status="WARN",
            reason="Current period payout coverage ratio exceeds 1.0.",
            evidence=evidence,
        )

    if pair is not None and pair[1] > 0.8 and pair[1] > pair[0]:
        return TriggerFinding(
            trigger="T2",
            status="WARN",
            reason="Coverage ratio is above 0.8 and still rising.",
            evidence=evidence,
        )

    missing = [
        name
        for name, value in (
            (f"cashflow.{denominator_key}", denominator),
            ("cashflow.dividends_paid", dividends_paid),
        )
        if value is None
    ]
    if missing:
        return not_evaluated(
            "T2",
            "T2 not evaluated: missing or non-finite " + ", ".join(missing) + ".",
            evidence,
        )

    return None


def strictly_increasing(values: list[float | None], lookback: int = 3) -> bool:
    if len(values) < lookback:
        return False
    window = values[-lookback:]
    if any(value is None for value in window):
        return False
    return all(window[i] < window[i + 1] for i in range(len(window) - 1))


def t3_credit_stress_proxy(holding: dict[str, Any]) -> TriggerFinding | None:
    balance_sheet = holding.get("balance_sheet")
    capital = holding.get("capital_returns")
    capital = capital if isinstance(capital, dict) else {}
    cashflow = holding.get("cashflow")
    cashflow = cashflow if isinstance(cashflow, dict) else {}
    if not isinstance(balance_sheet, dict):
        return not_evaluated("T3", "T3 not evaluated: balance_sheet inputs are missing.")

    net_debt_history = float_history(balance_sheet.get("net_debt_history"))
    interest_coverage_history = float_history(balance_sheet.get("interest_coverage_history"))

    buybacks = to_float(capital.get("buybacks")) or 0.0
    capital_dividends, capital_sign = normalize_dividends_paid(capital.get("dividends_paid"))
    cashflow_dividends, cashflow_sign = normalize_dividends_paid(cashflow.get("dividends_paid"))
    if capital_dividends:
        dividends_paid, sign_normalized = capital_dividends, capital_sign
    else:
        dividends_paid = cashflow_dividends or 0.0
        sign_normalized = cashflow_sign
    fcf = to_float(capital.get("fcf"))
    if fcf is None:
        fcf = to_float(cashflow.get("fcf"))

    debt_up = strictly_increasing(net_debt_history, lookback=3)
    icov_down, icov_weak = _coverage_trend(interest_coverage_history)

    capital_stretch = False
    if fcf is not None and fcf > 0:
        capital_stretch = (buybacks + dividends_paid) > (fcf * 1.10)

    evidence = {
        "net_debt_history": net_debt_history,
        "interest_coverage_history": interest_coverage_history,
        "buybacks": buybacks,
        "dividends_paid": dividends_paid,
        "dividends_paid_sign_normalized": sign_normalized,
        "fcf": fcf,
        "debt_up_3p": debt_up,
        "icov_down": icov_down,
        "icov_weak": icov_weak,
        "capital_stretch": capital_stretch,
    }

    if debt_up and (icov_down or icov_weak or capital_stretch):
        return TriggerFinding(
            trigger="T3",
            status="REVIEW",
            reason="Debt trend worsens with weakening coverage or aggressive capital returns.",
            evidence=evidence,
        )

    if debt_up or (icov_down and icov_weak):
        return TriggerFinding(
            trigger="T3",
            status="WARN",
            reason="Early proxy credit stress detected.",
            evidence=evidence,
        )

    missing = []
    if sum(value is not None for value in net_debt_history) < 3:
        missing.append("balance_sheet.net_debt_history (needs 3 finite values)")
    if not any(value is not None for value in interest_coverage_history):
        missing.append("balance_sheet.interest_coverage_history")
    if missing:
        return not_evaluated(
            "T3",
            "T3 not evaluated: missing or non-finite " + ", ".join(missing) + ".",
            evidence,
        )

    return None


def t4_governance_or_filing_alert(holding: dict[str, Any]) -> TriggerFinding | None:
    filings = holding.get("filings")
    text_parts: list[str] = []

    if isinstance(filings, dict):
        for key in ("recent_text", "latest_8k_text", "headlines"):
            value = filings.get(key)
            if isinstance(value, str):
                if value.strip():
                    text_parts.append(value)
            elif isinstance(value, list):
                text_parts.extend(item for item in value if isinstance(item, str) and item.strip())

    full_text = " ".join(text_parts).lower()
    if not text_parts:
        return not_evaluated("T4", "T4 not evaluated: no filing text was supplied.")

    hits = [kw for kw in T4_KEYWORDS if kw in full_text]
    if hits:
        return TriggerFinding(
            trigger="T4",
            status="REVIEW",
            reason="Potential governance/accounting red-flag keywords found in filings text.",
            evidence={"keyword_hits": hits},
        )

    return None


def t5_structural_decline(holding: dict[str, Any]) -> TriggerFinding | None:
    ops = holding.get("operations")
    if not isinstance(ops, dict):
        return not_evaluated("T5", "T5 not evaluated: operations inputs are missing.")
    revenue_cagr_5y = to_float(ops.get("revenue_cagr_5y"))
    margin_raw = ops.get("margin_trend")
    guidance_raw = ops.get("guidance_trend")
    margin_trend = margin_raw.strip().lower() if isinstance(margin_raw, str) else ""
    guidance_trend = guidance_raw.strip().lower() if isinstance(guidance_raw, str) else ""
    stalled_raw = ops.get("dividend_growth_stalled")
    dividend_growth_stalled = stalled_raw is True

    score = 0
    reasons: list[str] = []

    if revenue_cagr_5y is not None and revenue_cagr_5y < 0:
        score += 1
        reasons.append("revenue_cagr_5y<0")
    if margin_trend == "down":
        score += 1
        reasons.append("margin_trend=down")
    if guidance_trend == "down":
        score += 1
        reasons.append("guidance_trend=down")
    if dividend_growth_stalled:
        score += 1
        reasons.append("dividend_growth_stalled=true")

    evidence = {
        "score": score,
        "reasons": reasons,
        "revenue_cagr_5y": revenue_cagr_5y,
        "margin_trend": margin_trend,
        "guidance_trend": guidance_trend,
        "dividend_growth_stalled": dividend_growth_stalled,
    }

    if score >= 3:
        return TriggerFinding(
            trigger="T5",
            status="REVIEW",
            reason="Multiple structural decline factors are active.",
            evidence=evidence,
        )
    if score >= 2:
        return TriggerFinding(
            trigger="T5",
            status="WARN",
            reason="Structural decline score indicates rising business-model risk.",
            evidence=evidence,
        )

    missing = []
    if revenue_cagr_5y is None:
        missing.append("operations.revenue_cagr_5y")
    if not margin_trend:
        missing.append("operations.margin_trend")
    if not guidance_trend:
        missing.append("operations.guidance_trend")
    if not isinstance(stalled_raw, bool):
        missing.append("operations.dividend_growth_stalled")
    if missing:
        return not_evaluated(
            "T5",
            "T5 not evaluated: missing or invalid " + ", ".join(missing) + ".",
            evidence,
        )

    return None


def t6_dividend_policy_change(holding: dict[str, Any]) -> TriggerFinding | None:
    """WS-8 slice: consume WS-1 dividend-basis flags.

    Accepts flags from `dividend.flags` (preferred) or, as a convenience,
    directly on the `dividend` object. Unknown extra keys (incl. a
    top-level `schema_version`) are ignored, so a newer build_entry_signals
    schema cannot silently break this monitor (improvement-plan MJ-10).
    """
    dividend = holding.get("dividend")
    if not isinstance(dividend, dict):
        return not_evaluated("T6", "T6 not evaluated: dividend flags are missing.")
    flags = dividend.get("flags")
    if not isinstance(flags, dict):
        flags = dividend

    cut = flags.get("cut_flag") is True
    variable = flags.get("variable_policy_flag") is True
    freeze = flags.get("freeze_flag") is True
    special = flags.get("special_dividend_flag") is True

    if not (cut or variable or freeze or special):
        missing = [key for key in T6_FLAG_KEYS if not isinstance(flags.get(key), bool)]
        if missing:
            return not_evaluated(
                "T6",
                "T6 not evaluated: missing boolean dividend flags: " + ", ".join(missing) + ".",
                {"missing_flags": missing, "schema_version": holding.get("schema_version")},
            )
        return None

    evidence = {
        "cut_flag": cut,
        "variable_policy_flag": variable,
        "freeze_flag": freeze,
        "special_dividend_flag": special,
        "schema_version": holding.get("schema_version"),
    }

    if cut:
        return TriggerFinding(
            trigger="T6",
            status="REVIEW",
            reason="WS-1 cut_flag set: regular dividend rate declined year-over-year.",
            evidence=evidence,
        )
    if variable:
        return TriggerFinding(
            trigger="T6",
            status="REVIEW",
            reason="WS-1 variable_policy_flag set: payout is a variable % of profit; "
            "not a reliable income base.",
            evidence=evidence,
        )
    if freeze:
        return TriggerFinding(
            trigger="T6",
            status="WARN",
            reason="WS-1 freeze_flag set: dividend held flat (policy change); "
            "pause optional adds and re-underwrite growth thesis.",
            evidence=evidence,
        )
    return TriggerFinding(
        trigger="T6",
        status="WARN",
        reason="WS-1 special_dividend_flag set: headline/TTM yield inflated by a "
        "special; verify the regular-only forward yield before any add.",
        evidence=evidence,
    )


def evaluate_holding(holding: dict[str, Any]) -> dict[str, Any]:
    ticker = str(holding.get("ticker", "")).upper().strip()
    instrument_type = str(holding.get("instrument_type", "stock")).lower()

    findings: list[TriggerFinding] = []
    for evaluator in (
        t1_dividend_cut_or_suspension,
        t2_coverage_deterioration,
        t3_credit_stress_proxy,
        t4_governance_or_filing_alert,
        t5_structural_decline,
        t6_dividend_policy_change,
    ):
        finding = evaluator(holding)
        if finding:
            findings.append(finding)

    final_status = "OK"
    for finding in findings:
        candidate = FINDING_STATUS.get(finding.status, finding.status)
        if rank(candidate) > rank(final_status):
            final_status = candidate

    actions: list[str]
    if final_status == "REVIEW":
        actions = [
            "pause_buy_adds",
            "create_review_ticket",
            "human_read_full_disclosure",
        ]
    elif final_status == "WARN":
        actions = [
            "pause_buy_adds_optional",
            "append_next_earnings_checklist",
        ]
    elif final_status == "INSUFFICIENT_DATA":
        actions = [
            "collect_missing_inputs",
            "pause_buy_adds_optional",
        ]
    else:
        actions = []

    return {
        "ticker": ticker,
        "instrument_type": instrument_type,
        "status": final_status,
        "actions": actions,
        "findings": [asdict(f) for f in findings],
    }


def render_markdown(report: dict[str, Any]) -> str:
    as_of = report.get("as_of", "unknown")
    lines = [
        f"# Dividend Review Queue (as_of: {as_of})",
        "",
        f"- Generated at: `{report['generated_at']}`",
        f"- As of: `{report['as_of']}`",
        "",
        "## Summary",
        "",
        f"- OK: `{report['summary']['OK']}`",
        f"- INSUFFICIENT_DATA: `{report['summary'].get('INSUFFICIENT_DATA', 0)}`",
        f"- WARN: `{report['summary']['WARN']}`",
        f"- REVIEW: `{report['summary']['REVIEW']}`",
        "",
        "## Queue",
        "",
        "| Ticker | Status | Triggers | Actions |",
        "|---|---|---|---|",
    ]

    for item in report["results"]:
        triggers = (
            ",".join(f["trigger"] for f in item["findings"] if f["status"] != "NOT_EVALUATED")
            or "-"
        )
        actions = ",".join(item["actions"]) or "-"
        lines.append(f"| {item['ticker']} | {item['status']} | {triggers} | {actions} |")

    lines.append("")
    lines.append("## Findings")
    lines.append("")

    for item in report["results"]:
        if not item["findings"]:
            continue
        lines.append(f"### {item['ticker']} ({item['status']})")
        for finding in item["findings"]:
            lines.append(f"- `{finding['trigger']}` `{finding['status']}`: {finding['reason']}")
        lines.append("")

    return "\n".join(lines)


def build_report(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Input JSON must be an object.")
    as_of = payload.get("as_of")
    if as_of is None or as_of == "":
        as_of = datetime.now(timezone.utc).date().isoformat()
    else:
        # Only canonical dates may contribute to the default report filenames.
        try:
            parsed = date.fromisoformat(as_of)
        except (TypeError, ValueError):
            raise ValueError("as_of must be a valid YYYY-MM-DD date") from None
        if parsed.isoformat() != as_of:
            raise ValueError("as_of must be a valid YYYY-MM-DD date")

    holdings = payload.get("holdings", [])
    if not isinstance(holdings, list):
        raise ValueError("Input JSON field 'holdings' must be a list.")

    for index, holding in enumerate(holdings):
        if not isinstance(holding, dict):
            raise ValueError(f"holdings[{index}] must be an object.")

    results = []
    for index, holding in enumerate(holdings):
        ticker = holding.get("ticker")
        if not isinstance(ticker, str) or not ticker.strip():
            raise ValueError(f"holdings[{index}].ticker must be a nonblank string.")
        try:
            ticker.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError(f"holdings[{index}].ticker must be valid UTF-8.") from None
        try:
            results.append(evaluate_holding(holding))
        except ValueError as exc:
            raise ValueError(f"holdings[{index}]: {exc}") from exc

    summary = {"OK": 0, "INSUFFICIENT_DATA": 0, "WARN": 0, "REVIEW": 0}
    for row in results:
        summary[row["status"]] += 1

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "as_of": as_of,
        "summary": summary,
        "results": results,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Kanchi dividend review queue.")
    parser.add_argument("--input", required=True, help="Path to normalized input JSON.")
    parser.add_argument("--output", help="Path to output JSON report (overrides --output-dir).")
    parser.add_argument(
        "--markdown",
        help="Path to markdown report (overrides --output-dir).",
    )
    parser.add_argument(
        "--output-dir",
        default="reports",
        help="Directory for output files (default: reports). Creates dated filenames.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    input_path = Path(args.input)

    try:
        payload = json.loads(input_path.read_text())
        report = build_report(payload)
        # Finish strict serialization before either file can replace a previous report.
        report_json = json.dumps(report, indent=2, ensure_ascii=True, allow_nan=False)
        json_bytes = (report_json + "\n").encode("utf-8")
        markdown_bytes = (render_markdown(report) + "\n").encode("utf-8")
    except ValueError as exc:
        print(f"Invalid input: {exc}", file=sys.stderr)
        return 1

    as_of = report.get("as_of", datetime.now(timezone.utc).date().isoformat())
    date_suffix = as_of.replace("-", "")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.output:
        output_path = Path(args.output)
    else:
        output_path = output_dir / f"review_queue_{date_suffix}.json"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(json_bytes)

    if args.markdown:
        markdown_path = Path(args.markdown)
    else:
        markdown_path = output_dir / f"review_queue_{date_suffix}.md"

    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_bytes(markdown_bytes)

    print(f"Wrote JSON report: {output_path}")
    print(f"Wrote markdown report: {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
