#!/usr/bin/env python3
"""Screen a documented offline snapshot with the frozen G1 dividend-growth rules.

This module performs no HTTP calls and places no orders. Share units, historical
membership and source completeness must be established before supplying input.
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import sys
from datetime import date, datetime
from pathlib import Path

INPUT_VERSION = "g1-snapshot/v1"
OUTPUT_VERSION = "g1-screen/v1"
RULE_VERSION = "g1-2026-12-07-v1"
TOLERANCE = 1e-10
FINANCIAL_EXCLUSIONS = frozenset({"AXP", "GS", "JPM", "TRV", "UNH"})
IDENTITY_EXCLUSIONS = frozenset({"DD", "DWDP"})
SPECIAL_LABELS = ("special", "supplemental", "one-time", "one time", "extra")
SYMBOL_PATTERN = re.compile(r"[A-Z][A-Z0-9.-]{0,15}\Z")
DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}\Z")


class InputError(ValueError):
    """A snapshot cannot safely be interpreted under the declared contract."""


def _mapping(value, label):
    if not isinstance(value, dict):
        raise InputError(f"{label} must be an object")
    return value


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"{label} must be a nonempty string")
    return value.strip()


def _day(value, label):
    if not isinstance(value, str) or not DATE_PATTERN.fullmatch(value):
        raise InputError(f"{label} must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise InputError(f"{label} is not a valid calendar date") from exc


def _positive(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{label} must be a positive finite number")
    try:
        number = float(value)
    except (OverflowError, ValueError) as exc:
        raise InputError(f"{label} must be a positive finite number") from exc
    if not math.isfinite(number) or number <= 0:
        raise InputError(f"{label} must be a positive finite number")
    return number


def _boolean(value, label):
    if not isinstance(value, bool):
        raise InputError(f"{label} must be true or false")
    return value


def _symbol(value, label):
    if not isinstance(value, str) or not SYMBOL_PATTERN.fullmatch(value):
        raise InputError(f"{label} must be an uppercase ticker")
    if value == "BIL":
        raise InputError("BIL is reserved for unfilled portfolio slots")
    return value


def _validate_snapshot(payload):
    _mapping(payload, "snapshot")
    if payload.get("schema_version") != INPUT_VERSION:
        raise InputError(f"schema_version must be {INPUT_VERSION}")
    as_of = _day(payload.get("as_of"), "as_of")
    if as_of.year < 5:
        raise InputError("as_of must allow four earlier completed calendar years")
    profile = payload.get("profile")
    if not isinstance(profile, str) or profile not in {"g1_dow", "custom"}:
        raise InputError("profile must explicitly be g1_dow or custom")
    collected = _text(payload.get("collected_at"), "collected_at")
    try:
        timestamp = datetime.fromisoformat(collected.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InputError("collected_at must be an ISO timestamp with a timezone") from exc
    if timestamp.tzinfo is None or timestamp.date() < as_of:
        raise InputError("collected_at must have a timezone and be on or after as_of")
    universe = _mapping(payload.get("universe"), "universe")
    _text(universe.get("name"), "universe.name")
    _text(universe.get("source"), "universe.source")
    if _day(universe.get("effective_date"), "universe.effective_date") != as_of:
        raise InputError("universe.effective_date must equal as_of")
    if not _boolean(universe.get("complete"), "universe.complete"):
        raise InputError("an incomplete universe cannot produce a ranked screen")
    members = universe.get("members")
    if not isinstance(members, list) or not members:
        raise InputError("universe.members must be a nonempty list")
    members = [_symbol(item, "universe member") for item in members]
    if len(set(members)) != len(members):
        raise InputError("universe.members contains duplicates")
    if profile == "g1_dow" and len(members) != 30:
        raise InputError("g1_dow requires exactly 30 documented members at as_of")
    securities = payload.get("securities")
    if not isinstance(securities, list):
        raise InputError("securities must be a list")
    symbols = [
        _symbol(_mapping(item, "security").get("symbol"), "security.symbol") for item in securities
    ]
    if len(set(symbols)) != len(symbols) or set(symbols) != set(members):
        raise InputError("securities must contain exactly one record for every universe member")
    try:
        canonical = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise InputError("snapshot must contain only finite, JSON-serializable values") from exc
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return as_of, digest


def _base_candidate(security, as_of):
    return {
        "symbol": security["symbol"],
        "company_name": security.get("company_name", security["symbol"]),
        "status": "rejected",
        "eligible": False,
        "selected": False,
        "rank": None,
        "target_weight": 0.0,
        "annual_dps": {str(y): None for y in range(as_of.year - 4, as_of.year)},
        "annual_growth": [None, None, None],
        "dividend_cagr_3y": None,
        "dividend_yield_previous_year": None,
        "latest_regular_ex_date": None,
        "latest_regular_age_days": None,
        "pre_window_latest_regular_ex_date": None,
        "full_first_calendar_year_established": False,
        "reasons": [],
        "data_incomplete": False,
        "economic_rule_failed": False,
        "excluded_special_count": 0,
        "ignored_future_count": 0,
        "duplicate_removed_count": 0,
        "missing_availability_count": 0,
        "decision_close": None,
        "price_source": None,
        "dividend_source": None,
        "input_dividend_basis": None,
        "normalized_basis_date": as_of.isoformat(),
        "split_events_used": [],
        "data_note": None,
    }


def _decision_price(security, as_of, result):
    price = security.get("price")
    if price is None:
        result["reasons"].append("data:decision_split_consistent_price_missing")
        return None
    price = _mapping(price, f"{security['symbol']}.price")
    if _day(price.get("date"), "price.date") != as_of:
        raise InputError(f"{security['symbol']}: price.date must equal as_of")
    if price.get("basis") != "decision_date":
        raise InputError("price.basis must be decision_date; total-return prices are invalid")
    if price.get("currency") != "USD":
        raise InputError("price.currency must be USD for the G1 profile")
    result["price_source"] = _text(price.get("source"), "price.source")
    result["decision_close"] = _positive(price.get("close"), "price.close")
    return result["decision_close"]


def _split_ledger(security, history, as_of):
    ledger = _mapping(security.get("splits"), "as_traded dividends require splits")
    if not _boolean(ledger.get("complete"), "splits.complete"):
        raise InputError("as_traded dividends require a complete verified split ledger")
    _text(ledger.get("source"), "splits.source")
    start = _day(ledger.get("coverage_start"), "splits.coverage_start")
    end = _day(ledger.get("coverage_end"), "splits.coverage_end")
    history_start = _day(history.get("coverage_start"), "dividends.coverage_start")
    if start > history_start or end < as_of:
        raise InputError("split coverage must span the dividend history through as_of")
    rows = ledger.get("events")
    if not isinstance(rows, list):
        raise InputError("splits.events must be a list, including [] when no true splits occurred")
    by_date = {}
    for row in rows:
        row = _mapping(row, "split event")
        effective = _day(row.get("effective_date"), "split.effective_date")
        if effective > as_of:
            continue
        if row.get("event_type") != "share_split" or row.get("verified") is not True:
            raise InputError("only verified true share_split events may normalize dividends")
        if row.get("available_date") is not None:
            available = _day(row["available_date"], "split.available_date")
            if available > as_of:
                raise InputError("a historical split was not available by as_of")
        _text(row.get("source", ledger["source"]), "split.source")
        numerator = _positive(row.get("numerator"), "split.numerator")
        denominator = _positive(row.get("denominator"), "split.denominator")
        ratio = numerator / denominator
        if not math.isfinite(ratio) or ratio <= 0:
            raise InputError("split ratio must be positive and finite")
        if effective in by_date and by_date[effective] != ratio:
            raise InputError("conflicting split ratios on the same effective date")
        by_date[effective] = ratio
    return sorted(by_date.items())


def _history_metadata(security, as_of, result):
    history = security.get("dividends")
    if history is None:
        result["reasons"].append("data:regular_dividend_history_missing")
        return None, []
    history = _mapping(history, "dividends")
    if history.get("currency", "USD") != "USD":
        raise InputError("dividends.currency must be USD when supplied")
    result["dividend_source"] = _text(history.get("source"), "dividends.source")
    if not _boolean(history.get("complete"), "dividends.complete"):
        result["reasons"].append("data:regular_dividend_history_incomplete")
    start = _day(history.get("coverage_start"), "dividends.coverage_start")
    end = _day(history.get("coverage_end"), "dividends.coverage_end")
    if start > end:
        raise InputError("dividend coverage_start must not be after coverage_end")
    if start > date(as_of.year - 4, 1, 1) or end < as_of:
        result["reasons"].append("data:regular_dividend_history_coverage_insufficient")
    basis = history.get("basis")
    result["input_dividend_basis"] = basis
    if basis == "decision_date":
        if _day(history.get("basis_date"), "dividends.basis_date") != as_of:
            raise InputError("dividends.basis_date must equal as_of")
        splits = []
    elif basis == "as_traded":
        splits = _split_ledger(security, history, as_of)
    else:
        raise InputError("dividends.basis must be decision_date or as_traded")
    result["split_events_used"] = [
        {"effective_date": day.isoformat(), "ratio": ratio} for day, ratio in splits
    ]
    if not isinstance(history.get("events"), list):
        raise InputError("dividends.events must be a list")
    return history, splits


def _is_special(event):
    labels = [event.get("label"), event.get("frequency")]
    if any(label is not None and not isinstance(label, str) for label in labels):
        raise InputError("dividend label and frequency must be text when supplied")
    return any(
        word in label.lower() for label in labels if label is not None for word in SPECIAL_LABELS
    )


def _regular_rows(history, splits, as_of, result):
    by_date = {}
    with_availability = set()
    for event in history["events"]:
        event = _mapping(event, "dividend event")
        ex_date = _day(event.get("ex_date"), "dividend.ex_date")
        available = event.get("available_date")
        if ex_date > as_of:
            result["ignored_future_count"] += 1
            continue
        if available is not None and _day(available, "dividend.available_date") > as_of:
            result["ignored_future_count"] += 1
            continue
        if _is_special(event):
            result["excluded_special_count"] += 1
            continue
        if event.get("currency", "USD") != "USD":
            raise InputError("dividend event currency must be USD when supplied")
        _text(event.get("source", history["source"]), "dividend.source")
        amount = _positive(event.get("amount"), "dividend.amount")
        factor = math.prod(ratio for day, ratio in splits if ex_date < day <= as_of)
        if not math.isfinite(factor) or factor <= 0:
            raise InputError("cumulative true split factor is invalid")
        normalized = amount / factor
        if not math.isfinite(normalized) or normalized <= 0:
            raise InputError("normalized dividend amount is invalid")
        if available is not None:
            # Any merged duplicate with a supplied (already filtered) date is evidence.
            with_availability.add(ex_date)
        if ex_date in by_date:
            if by_date[ex_date] != normalized:
                raise InputError("conflicting regular dividend amounts on the same ex-date")
            result["duplicate_removed_count"] += 1
            continue
        by_date[ex_date] = normalized
    result["missing_availability_count"] += len(by_date.keys() - with_availability)
    return sorted(by_date.items())


def _dividend_features(rows, close, as_of, result):
    reasons = result["reasons"]
    years = list(range(as_of.year - 4, as_of.year))
    earlier = [day for day, _ in rows if day.year < years[0]]
    result["full_first_calendar_year_established"] = bool(earlier)
    if earlier:
        result["pre_window_latest_regular_ex_date"] = max(earlier).isoformat()
    else:
        reasons.append("data:full_first_calendar_dividend_year_not_established")
    if rows:
        latest = rows[-1][0]
        age = (as_of - latest).days
        result["latest_regular_ex_date"] = latest.isoformat()
        result["latest_regular_age_days"] = age
        if age > 180:
            reasons.append("rule:regular_dividend_stale")
    else:
        reasons.append("data:no_regular_dividend_before_decision")
    for year in years:
        amounts = [amount for day, amount in rows if day.year == year]
        if amounts:
            try:
                total = math.fsum(amounts)
            except OverflowError as exc:
                raise InputError("annual dividend total overflowed") from exc
            if not math.isfinite(total) or total <= 0:
                raise InputError("annual dividend total must be positive and finite")
            result["annual_dps"][str(year)] = total
    dps = [result["annual_dps"][str(year)] for year in years]
    if any(amount is None for amount in dps):
        reasons.append("data:four_consecutive_completed_dividend_years_missing")
        return
    cagr = (dps[-1] / dps[0]) ** (1 / 3) - 1
    changes = [current / previous - 1 for previous, current in zip(dps, dps[1:])]
    if not all(math.isfinite(value) for value in [cagr, *changes]):
        raise InputError("dividend growth arithmetic is not finite")
    result["dividend_cagr_3y"] = cagr
    result["annual_growth"] = changes
    if cagr + TOLERANCE < 0.05:
        reasons.append("rule:dividend_cagr_below_minimum")
    if any(current + TOLERANCE < previous for previous, current in zip(dps, dps[1:])):
        reasons.append("rule:annual_dividend_decrease")
    if close is not None:
        dividend_yield = dps[-1] / close
        if not math.isfinite(dividend_yield):
            raise InputError("previous-year dividend yield is not finite")
        result["dividend_yield_previous_year"] = dividend_yield
        if dividend_yield + TOLERANCE < 0.005:
            reasons.append("rule:dividend_yield_below_minimum")


def _evaluate_security(security, as_of):
    result = _base_candidate(security, as_of)
    symbol = security["symbol"]
    _text(result["company_name"], "company_name")
    if symbol in FINANCIAL_EXCLUSIONS:
        result["reasons"].append("rule:financial_or_insurance_business_excluded")
    if symbol in IDENTITY_EXCLUSIONS:
        result["reasons"].append("data:historical_security_identity_unresolved")
    status = security.get("data_status", "available")
    if not isinstance(status, str) or status not in {"available", "unavailable"}:
        raise InputError("data_status must be available or unavailable when supplied")
    if status == "unavailable":
        result["reasons"].append("data:security_evidence_unavailable")
        result["data_note"] = _text(security.get("data_reason"), "data_reason")
    else:
        if security.get("identity_verified") is None:
            result["reasons"].append("data:security_identity_unverified")
        elif not _boolean(security["identity_verified"], "identity_verified"):
            result["reasons"].append("data:security_identity_unverified")
        close = _decision_price(security, as_of, result)
        history, splits = _history_metadata(security, as_of, result)
        if history is not None:
            rows = _regular_rows(history, splits, as_of, result)
            _dividend_features(rows, close, as_of, result)
    result["reasons"] = list(dict.fromkeys(result["reasons"]))
    result["data_incomplete"] = any(reason.startswith("data:") for reason in result["reasons"])
    result["economic_rule_failed"] = any(reason.startswith("rule:") for reason in result["reasons"])
    result["eligible"] = not result["reasons"]
    return result


def screen_snapshot(payload: dict) -> dict:
    """Return a deterministic audit and indicative allocation without mutating input."""
    as_of, digest = _validate_snapshot(payload)
    candidates = sorted(
        [_evaluate_security(item, as_of) for item in payload["securities"]],
        key=lambda row: row["symbol"],
    )
    eligible = sorted(
        [row for row in candidates if row["eligible"]],
        key=lambda row: (-row["dividend_cagr_3y"], row["symbol"]),
    )
    for rank, row in enumerate(eligible, 1):
        row["rank"] = rank
        row["selected"] = rank <= 10
        row["status"] = "selected" if row["selected"] else "eligible_not_selected"
        row["target_weight"] = 0.1 if row["selected"] else 0.0
    selected = eligible[:10]
    bil_weight = round(1.0 - len(selected) * 0.1, 10)
    allocations = [{"symbol": row["symbol"], "target_weight": 0.1} for row in selected]
    if bil_weight > 1e-12:
        allocations.append({"symbol": "BIL", "target_weight": bil_weight})
    incomplete = sum(row["data_incomplete"] for row in candidates)
    missing_availability = sum(row["missing_availability_count"] for row in candidates)
    warnings = [
        "Retrospectively collected data is not independently verified as a fully vintage "
        "point-in-time archive. Supplied availability dates are filtered, but source revisions "
        "and historical membership are not independently verified by this calculation.",
        "Allocations are indicative G1 rule outputs, not orders. G1 is a dividend-growth "
        "screen; it does not assess free-cash-flow quality, valuation or future dividend safety.",
    ]
    if missing_availability:
        warnings.append(
            f"{missing_availability} ordinary dividend rows lack publication dates; occurred "
            "ex-dates establish event timing only, not the vintage of the collected data."
        )
    if incomplete:
        warnings.append(
            f"{incomplete} candidates have incomplete evidence. Rankings and the residual BIL "
            "allocation are conditional on these exclusions; BIL does not repair missing data."
        )
    return {
        "schema_version": OUTPUT_VERSION,
        "rule_version": RULE_VERSION,
        "as_of": as_of.isoformat(),
        "profile": payload["profile"],
        "input_sha256": digest,
        "universe": copy.deepcopy(payload["universe"]),
        "summary": {
            "universe_count": len(candidates),
            "eligible_count": len(eligible),
            "selected_count": len(selected),
            "bil_weight": bil_weight,
            "data_incomplete_count": incomplete,
            "indicative_only": True,
        },
        "candidates": candidates,
        "selected": selected,
        "allocations": allocations,
        "warnings": warnings,
        "provenance": {
            "collected_at": payload["collected_at"],
            "availability_basis": "Explicit available_date when supplied; occurred ex-date otherwise",
            "fully_vintage_point_in_time": False,
            "source_membership_independently_verified": False,
        },
        "rules": {
            "completed_calendar_years": list(range(as_of.year - 4, as_of.year)),
            "regular_payment_before_first_year_required": True,
            "dividend_cagr_3y_min": 0.05,
            "annual_dividend_decreases_allowed": 0,
            "previous_completed_calendar_year_yield_min": 0.005,
            "latest_regular_ex_date_max_age_days": 180,
            "numeric_comparison_absolute_tolerance": TOLERANCE,
            "rank": "dividend_cagr_3y descending, symbol ascending",
            "max_positions": 10,
            "selected_weight": 0.1,
            "residual_instrument": "BIL",
            "financial_insurance_exclusions": sorted(FINANCIAL_EXCLUSIONS),
            "historical_identity_exclusions": sorted(IDENTITY_EXCLUSIONS),
            "special_policy": "Explicit labels only; no amount-based outlier inference",
            "fcf_rsi_valuation_filters": False,
        },
    }


def _percent(value):
    return "n/a" if value is None else f"{100 * value:.3f}%"


def _markdown_text(value):
    return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def render_markdown(report):
    """Render the selection and complete audit without implying a forecast."""
    summary = report["summary"]
    lines = [
        "# G1 Dividend Growth Screen",
        "",
        f"**Decision date:** {report['as_of']}  ",
        f"**Profile:** {report['profile']}  ",
        f"**Universe:** {_markdown_text(report['universe']['name'])}  ",
        f"**Collected at:** {report['provenance']['collected_at']}  ",
        f"**Rule version:** {report['rule_version']}",
        "",
        f"Selected {summary['selected_count']} of {summary['universe_count']} members; "
        f"{summary['eligible_count']} eligible; {summary['data_incomplete_count']} with incomplete "
        f"evidence. Indicative residual BIL weight: {_percent(summary['bil_weight'])}.",
        "",
        "## Selected candidates",
        "",
        "Yield below is previous completed calendar-year regular DPS divided by the decision "
        "close. It is not TTM yield, forward yield, or a forecast.",
        "",
        "| Rank | Symbol | Company | 3-year DPS CAGR | Previous-year yield | Last regular ex-date | Weight |",
        "|---:|---|---|---:|---:|---|---:|",
    ]
    for row in report["selected"]:
        lines.append(
            f"| {row['rank']} | {row['symbol']} | {_markdown_text(row['company_name'])} | "
            f"{_percent(row['dividend_cagr_3y'])} | {_percent(row['dividend_yield_previous_year'])} | "
            f"{row['latest_regular_ex_date']} | {_percent(row['target_weight'])} |"
        )
    if not report["selected"]:
        lines.extend(["", "No eligible stock was selected under the supplied evidence."])
    lines.extend(
        [
            "",
            "## Indicative allocation",
            "",
            "| Symbol | Weight |",
            "|---|---:|",
            *[
                f"| {row['symbol']} | {_percent(row['target_weight'])} |"
                for row in report["allocations"]
            ],
            "",
            "## Complete candidate audit",
            "",
            "Annual DPS is normalized to decision-date share units. Missing evidence remains missing.",
            "",
            "| Symbol | Status | Annual regular DPS (oldest to latest) | CAGR | Previous-year yield | Reasons |",
            "|---|---|---|---:|---:|---|",
        ]
    )
    for row in report["candidates"]:
        annual = "; ".join(
            f"{year}: {'n/a' if value is None else format(value, '.8g')}"
            for year, value in row["annual_dps"].items()
        )
        lines.append(
            f"| {row['symbol']} | {row['status']} | {annual} | "
            f"{_percent(row['dividend_cagr_3y'])} | {_percent(row['dividend_yield_previous_year'])} | "
            f"{_markdown_text('; '.join(row['reasons']) or 'Passed G1 rules')} |"
        )
    lines.extend(["", "## Evidence and interpretation", ""])
    lines.extend(f"- {warning}" for warning in report["warnings"])
    lines.extend(
        [
            "",
            f"Universe source: {_markdown_text(report['universe']['source'])}",
            "",
            f"Canonical input SHA-256: `{report['input_sha256']}`",
            "",
            "The JSON includes source fields, filtering counters, annual changes, rejection "
            "codes, and the full rule contract. No broker orders are generated.",
            "",
        ]
    )
    return "\n".join(lines)


def _render_csv(report):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(report["candidates"][0]))
    writer.writeheader()
    for row in report["candidates"]:
        writer.writerow(
            {
                key: json.dumps(value, ensure_ascii=False, sort_keys=True)
                if isinstance(value, (list, dict))
                else value
                for key, value in row.items()
            }
        )
    return buffer.getvalue()


def _write_reports(report, output_dir):
    """Publish JSON, Markdown and CSV as one set; a failed write restores the previous set."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = f"g1_dividend_growth_{report['as_of']}"
    contents = {
        output_dir / f"{stem}.json": json.dumps(
            report, ensure_ascii=False, indent=2, allow_nan=False
        )
        + "\n",
        output_dir / f"{stem}.md": render_markdown(report),
        output_dir / f"{stem}.csv": _render_csv(report),
    }
    for path in contents:
        leftover = path.with_name(f".{path.name}.bak")
        if leftover.exists():
            raise FileExistsError(
                f"{leftover} is left from a failed write; restore or remove it before rerunning"
            )
    staged, backups, replaced, kept = {}, {}, [], set()
    try:
        for path, text in contents.items():
            temp = path.with_name(f".{path.name}.tmp")
            with temp.open("w", encoding="utf-8", newline="") as handle:
                handle.write(text)
            staged[path] = temp
        for path in contents:
            if path.exists():
                backups[path] = path.with_name(f".{path.name}.bak")
                shutil.copy2(path, backups[path])
        for path, temp in staged.items():
            os.replace(temp, path)
            replaced.append(path)
    except BaseException:
        for path in replaced:
            try:
                if path in backups:
                    os.replace(backups[path], path)
                else:
                    path.unlink(missing_ok=True)
            except OSError:
                kept.add(path)  # leave the backup on disk for manual recovery
        raise
    finally:
        for path in contents:
            path.with_name(f".{path.name}.tmp").unlink(missing_ok=True)
            if path not in kept:
                path.with_name(f".{path.name}.bak").unlink(missing_ok=True)
    return list(contents)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-json", required=True, type=Path, help="Documented G1 snapshot JSON"
    )
    parser.add_argument("--output-dir", type=Path, default=Path("reports"), help="Output directory")
    args = parser.parse_args(argv)
    try:
        payload = json.loads(
            args.input_json.read_text(encoding="utf-8"), object_pairs_hook=_unique_object
        )
        report = screen_snapshot(payload)
        paths = _write_reports(report, args.output_dir)
    except (InputError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for path in paths:
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
