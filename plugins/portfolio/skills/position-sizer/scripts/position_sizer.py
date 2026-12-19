"""Position sizer for long stock trades.

Calculates risk-based position sizes using Fixed Fractional, ATR-based,
or Kelly Criterion methods. Applies portfolio constraints (max position %,
max sector %) and outputs a final recommended share count.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from fractions import Fraction
from pathlib import Path
from uuid import uuid4

CENT = Decimal("0.01")


@dataclass
class SizingParameters:
    account_size: float | Decimal
    entry_price: float | Decimal | None = None
    stop_price: float | Decimal | None = None
    risk_pct: float | None = None
    atr: float | None = None
    atr_multiplier: float = 2.0
    win_rate: float | Decimal | None = None
    avg_win: float | Decimal | None = None
    avg_loss: float | Decimal | None = None
    max_position_pct: float | Decimal | None = None
    max_sector_pct: float | Decimal | None = None
    sector: str | None = None
    current_sector_exposure: float | Decimal = 0.0
    fractional_shares: bool = False
    share_precision: int = 4


FLOAT_FIELDS = (
    "account_size",
    "entry_price",
    "stop_price",
    "risk_pct",
    "atr",
    "win_rate",
    "avg_win",
    "avg_loss",
    "max_position_pct",
    "max_sector_pct",
    "current_sector_exposure",
)


def validate_parameters(params: SizingParameters) -> None:
    """Validate input parameters. Raise ValueError on invalid input."""
    # NaN passes every `<= 0` check below and infinities overflow the share
    # math, so reject non-finite values before any range check.
    for name in FLOAT_FIELDS:
        value = getattr(params, name)
        if value is not None and not math.isfinite(value):
            raise ValueError(f"{name} must be finite")
    if params.account_size <= 0:
        raise ValueError("account_size must be positive")
    if params.entry_price is not None and params.entry_price <= 0:
        raise ValueError("entry_price must be positive")
    if params.stop_price is not None and params.stop_price <= 0:
        raise ValueError("stop_price must be positive (and below entry_price) for long trades")
    if params.stop_price is not None and params.entry_price is not None:
        if to_decimal(params.stop_price) >= to_decimal(params.entry_price):
            raise ValueError("stop_price must be below entry_price for long trades")
    if params.risk_pct is not None and params.risk_pct <= 0:
        raise ValueError("risk_pct must be positive")
    if params.atr is not None and params.atr <= 0:
        raise ValueError("atr must be positive")
    if not math.isfinite(params.atr_multiplier) or params.atr_multiplier <= 0:
        raise ValueError("atr_multiplier must be finite and positive")
    if params.win_rate is not None:
        # win_rate=1.0 makes full Kelly 100% of the account (half Kelly 50%).
        if params.win_rate <= 0 or params.win_rate >= 1.0:
            raise ValueError("win_rate must be between 0 and 1 (exclusive)")
    if params.avg_win is not None and params.avg_win <= 0:
        raise ValueError("avg_win must be positive")
    if params.avg_loss is not None and params.avg_loss <= 0:
        raise ValueError("avg_loss must be positive")
    if params.share_precision < 0 or params.share_precision > 8:
        raise ValueError("share_precision must be between 0 and 8")


def to_decimal(value: int | float | Decimal) -> Decimal:
    """Convert a user-facing numeric input without adding binary float noise."""
    return Decimal(str(value))


def floor_share_quantity(quantity: Decimal | Fraction, params: SizingParameters) -> int | float:
    """Floor shares so the result never exceeds the source budget."""
    if not params.fractional_shares:
        return int(quantity)
    if isinstance(quantity, Fraction):
        scale = 10**params.share_precision
        return math.floor(quantity * scale) / scale
    quantum = Decimal(1).scaleb(-params.share_precision)
    integer_digits = max(quantity.adjusted() + 1, 1)
    with localcontext() as context:
        context.prec = integer_digits + params.share_precision + 2
        floored = quantity.quantize(quantum, rounding=ROUND_FLOOR)
    return float(floored)


def calculate_fixed_fractional(params: SizingParameters) -> dict:
    """Fixed fractional position sizing.

    Calculates shares based on a fixed percentage of account risked per trade.
    risk_per_share = entry_price - stop_price
    dollar_risk = account_size * risk_pct / 100
    shares = floor(dollar_risk / risk_per_share)
    """
    # Narrowing for the type checker; callers validate these are present.
    assert params.entry_price is not None
    assert params.stop_price is not None
    assert params.risk_pct is not None
    risk_per_share = to_decimal(params.entry_price) - to_decimal(params.stop_price)
    dollar_risk = to_decimal(params.account_size) * to_decimal(params.risk_pct) / Decimal(100)
    shares = floor_share_quantity(dollar_risk / risk_per_share, params)
    return {
        "method": "fixed_fractional",
        "shares": shares,
        "risk_per_share": round(float(risk_per_share), 2),
        "dollar_risk": round(float(dollar_risk), 2),
        "stop_price": params.stop_price,
    }


def calculate_atr_based(params: SizingParameters) -> dict:
    """Use ATR to derive the stop, then size against the stop rounded to cents."""
    # Narrowing for the type checker; callers validate these are present.
    assert params.entry_price is not None
    assert params.atr is not None
    assert params.risk_pct is not None
    entry_price = to_decimal(params.entry_price)
    stop_distance = to_decimal(params.atr) * to_decimal(params.atr_multiplier)
    stop_price = round(float(entry_price - stop_distance), 2)
    if not 0 < stop_price < params.entry_price:
        raise ValueError("ATR-derived stop price must be positive and below entry price")

    risk_per_share = entry_price - to_decimal(stop_price)
    dollar_risk = to_decimal(params.account_size) * to_decimal(params.risk_pct) / Decimal(100)
    shares = floor_share_quantity(dollar_risk / risk_per_share, params)
    return {
        "method": "atr_based",
        "shares": shares,
        "risk_per_share": float(risk_per_share),
        "dollar_risk": round(float(dollar_risk), 2),
        "stop_price": stop_price,
        "atr": params.atr,
        "atr_multiplier": params.atr_multiplier,
    }


def _half_kelly_fraction(params: SizingParameters) -> Fraction:
    """Keep decimal inputs exact even when the payoff ratio is recurring."""
    # Narrowing for the type checker; callers validate these are present.
    assert params.win_rate is not None
    assert params.avg_win is not None
    assert params.avg_loss is not None
    w = Fraction(str(params.win_rate))
    r = Fraction(str(params.avg_win)) / Fraction(str(params.avg_loss))
    return max(Fraction(0), w - (1 - w) / r) / 2


def _kelly_report(half: Fraction) -> dict:
    """Convert fractions to JSON percentages only for reporting."""
    return {
        "method": "kelly",
        "kelly_pct": float(half * 200),
        "half_kelly_pct": float(half * 100),
    }


def calculate_kelly(params: SizingParameters) -> dict:
    """Return full and half Kelly percentages, floored at zero."""
    return _kelly_report(_half_kelly_fraction(params))


def _cap_shares(
    params: SizingParameters, limit: float | Decimal, current: float | Decimal = 0
) -> int | float:
    """Apply the same exact floor to a Kelly portfolio cap as to its risk budget."""
    assert params.entry_price is not None
    if params.win_rate is not None:
        remaining = Fraction(str(limit)) - Fraction(str(current))
        dollars = Fraction(str(params.account_size)) * remaining / 100
        return floor_share_quantity(dollars / Fraction(str(params.entry_price)), params)
    remaining_pct = to_decimal(limit) - to_decimal(current)
    remaining_dollars = remaining_pct / Decimal(100) * to_decimal(params.account_size)
    return floor_share_quantity(remaining_dollars / to_decimal(params.entry_price), params)


def apply_constraints(
    shares: int | float, params: SizingParameters
) -> tuple[int | float, list[dict], str | None]:
    """Apply portfolio constraints and return (final_shares, constraints, binding).

    Evaluates max position % and max sector % constraints, then returns
    the minimum of all candidate share counts (strictest constraint wins).
    """
    constraints: list[dict] = []
    candidates: list[int | float] = [shares]
    binding: str | None = None

    if params.max_position_pct is not None and params.entry_price:
        max_by_pos = _cap_shares(params, params.max_position_pct)
        constraints.append(
            {
                "type": "max_position_pct",
                "limit": params.max_position_pct,
                "max_shares": max_by_pos,
                "binding": False,
            }
        )
        candidates.append(max_by_pos)

    if params.max_sector_pct is not None and params.entry_price:
        max_by_sector = max(
            0, _cap_shares(params, params.max_sector_pct, params.current_sector_exposure)
        )
        constraints.append(
            {
                "type": "max_sector_pct",
                "limit": params.max_sector_pct,
                "current": params.current_sector_exposure,
                "max_shares": max_by_sector,
                "binding": False,
            }
        )
        candidates.append(max_by_sector)

    final = max(0, min(candidates))

    # Identify binding constraint
    for c in constraints:
        if c["max_shares"] == final and final < shares:
            c["binding"] = True
            binding = c["type"]

    return final, constraints, binding


def calculate_position(params: SizingParameters) -> dict:
    """Main calculation entry point.

    Determines mode (budget or shares), runs the appropriate sizing method,
    applies constraints, and returns the full result dictionary.
    """
    validate_parameters(params)

    calculations: dict = {
        "fixed_fractional": None,
        "atr_based": None,
        "kelly": None,
    }
    result: dict = {
        "schema_version": "1.0",
        "parameters": {},
        "calculations": calculations,
    }

    kelly_budget = None
    if params.win_rate is not None:
        half_kelly = _half_kelly_fraction(params)
        kelly_budget = Fraction(str(params.account_size)) * half_kelly
        calculations["kelly"] = _kelly_report(half_kelly)

    if kelly_budget is not None and params.entry_price is None:
        # Budget mode: Kelly without entry price
        result["mode"] = "budget"
        result["parameters"] = {
            "win_rate": params.win_rate,
            "avg_win": params.avg_win,
            "avg_loss": params.avg_loss,
            "account_size": params.account_size,
        }
        result["recommended_risk_budget"] = float(round(kelly_budget, 2))
        result["recommended_risk_budget_pct"] = calculations["kelly"]["half_kelly_pct"]
        result["note"] = "To calculate shares, re-run with --entry and --stop"
        return result

    # Shares mode
    assert params.entry_price is not None  # budget mode returned above
    result["mode"] = "shares"
    result["parameters"] = {
        "entry_price": params.entry_price,
        "account_size": params.account_size,
    }

    risk_shares: int | float = 0

    if kelly_budget is not None:
        divisor = Fraction(str(params.entry_price))
        if params.stop_price is not None:
            divisor -= Fraction(str(params.stop_price))
            result["parameters"]["stop_price"] = params.stop_price
        risk_shares = floor_share_quantity(kelly_budget / divisor, params)
    elif params.atr is not None:
        atr_result = calculate_atr_based(params)
        calculations["atr_based"] = atr_result
        risk_shares = atr_result["shares"]
        result["parameters"]["stop_price"] = atr_result["stop_price"]
        result["parameters"]["risk_pct"] = params.risk_pct
    else:
        ff_result = calculate_fixed_fractional(params)
        calculations["fixed_fractional"] = ff_result
        risk_shares = ff_result["shares"]
        result["parameters"]["stop_price"] = params.stop_price
        result["parameters"]["risk_pct"] = params.risk_pct

    if params.fractional_shares:
        result["parameters"]["fractional_shares"] = True
        result["parameters"]["share_precision"] = params.share_precision

    # Apply constraints
    final_shares, constraints, binding = apply_constraints(risk_shares, params)
    result["constraints_applied"] = constraints
    result["final_recommended_shares"] = final_shares
    result["final_position_value"] = round(final_shares * float(params.entry_price), 2)

    # Report the risk at the selected stop. Keep small Kelly percentages visible.
    stop_price = result["parameters"].get("stop_price")
    if stop_price is not None:
        risk_per_share = to_decimal(params.entry_price) - to_decimal(stop_price)
        risk_total = to_decimal(final_shares) * risk_per_share
        result["final_risk_dollars"] = float(risk_total.quantize(CENT, rounding=ROUND_HALF_UP))
        risk_pct = risk_total / to_decimal(params.account_size) * Decimal(100)
        if kelly_budget is None:
            risk_pct = risk_pct.quantize(CENT, rounding=ROUND_HALF_UP)
        result["final_risk_pct"] = float(risk_pct)
    else:
        # Kelly shares mode without stop/ATR: risk per share is undefined
        result["final_risk_dollars"] = None
        result["final_risk_pct"] = None
        result["risk_note"] = "Stop-loss not defined. Specify --stop to calculate risk dollars."
    result["binding_constraint"] = binding

    return result


def generate_markdown_report(result: dict) -> str:
    """Generate a markdown report from the calculation result."""
    lines = [
        "# Position Sizing Report",
        "**Generated:** {}".format(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        "**Mode:** {}".format(result["mode"]),
        "",
        "## Parameters",
    ]
    for k, v in result.get("parameters", {}).items():
        lines.append(f"- **{k}:** {v}")
    for key, value in result.get("exact_input_decimals", {}).items():
        lines.append(f"- **Exact --{key.replace('_', '-')}:** {value}")
    lines.append("")

    if result["mode"] == "budget":
        lines.append("## Kelly Criterion")
        kelly = result["calculations"]["kelly"]
        lines.append("- Full Kelly: {}%".format(kelly["kelly_pct"]))
        lines.append("- Half Kelly (recommended): {}%".format(kelly["half_kelly_pct"]))
        lines.append(
            "- **Recommended Risk Budget:** ${:,.2f}".format(result["recommended_risk_budget"])
        )
        lines.append("  ({}% of account)".format(result["recommended_risk_budget_pct"]))
        lines.append("")
        lines.append("*{}*".format(result["note"]))
    else:
        lines.append("## Calculations")
        for method, calc in result.get("calculations", {}).items():
            if calc:
                lines.append("### {}".format(method.replace("_", " ").title()))
                for k, v in calc.items():
                    if k != "method":
                        lines.append(f"- {k}: {v}")
                lines.append("")

        if result.get("constraints_applied"):
            lines.append("## Constraints")
            for c in result["constraints_applied"]:
                binding_label = " **[BINDING]**" if c.get("binding") else ""
                lines.append(
                    "- {}: limit={}%, max_shares={}{}".format(
                        c["type"], c["limit"], c["max_shares"], binding_label
                    )
                )
            lines.append("")

        lines.append("## Final Recommendation")
        lines.append("- **Shares:** {}".format(result["final_recommended_shares"]))
        lines.append("- **Position Value:** ${:,.2f}".format(result["final_position_value"]))
        if result.get("final_risk_dollars") is not None:
            lines.append(
                "- **Risk:** ${:,.2f} ({}%)".format(
                    result["final_risk_dollars"], result["final_risk_pct"]
                )
            )
        if result.get("risk_note"):
            lines.append("- **Note:** {}".format(result["risk_note"]))
        if result.get("binding_constraint"):
            lines.append("- **Binding Constraint:** {}".format(result["binding_constraint"]))

    return "\n".join(lines) + "\n"


def finite_float(value: str) -> float:
    """argparse type: a float that is not NaN or +/-infinity."""
    try:
        number = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid float value: {value!r}") from None
    if not math.isfinite(number):
        raise argparse.ArgumentTypeError(f"{value!r} must be a finite number")
    return number


def _kelly_input(value: str) -> float | Decimal:
    """Preserve input digits that float parsing would discard before sizing."""
    number = finite_float(value)
    try:
        exact = Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"invalid decimal value: {value!r}") from None
    if number == 0 and exact:
        raise argparse.ArgumentTypeError(f"{value!r} is too small to represent")
    # Keep ordinary arguments in their usual numeric type. For example,
    # 0.50000999999999999 would otherwise become 0.50001 and buy an extra share.
    return number if Decimal(str(number)) == exact else exact


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for CLI usage."""
    parser = argparse.ArgumentParser(
        description=("Calculate risk-based position sizes for long stock trades")
    )
    parser.add_argument(
        "--account-size",
        type=_kelly_input,
        required=True,
        help="Total account value in dollars",
    )
    parser.add_argument("--entry", type=_kelly_input, help="Entry price per share")
    parser.add_argument("--stop", type=_kelly_input, help="Stop-loss price per share")
    parser.add_argument(
        "--risk-pct",
        type=finite_float,
        help="Risk percentage per trade (e.g. 1.0 for 1%%)",
    )
    parser.add_argument("--atr", type=finite_float, help="Average True Range value")
    parser.add_argument(
        "--atr-multiplier",
        type=finite_float,
        default=2.0,
        help="Finite, positive ATR multiplier for stop distance (default: 2.0)",
    )
    parser.add_argument(
        "--win-rate",
        type=_kelly_input,
        help="Historical win rate, between 0 and 1 (exclusive), for Kelly criterion",
    )
    parser.add_argument(
        "--avg-win",
        type=_kelly_input,
        help="Average win amount for Kelly criterion",
    )
    parser.add_argument(
        "--avg-loss",
        type=_kelly_input,
        help="Average loss amount for Kelly criterion",
    )
    parser.add_argument(
        "--max-position-pct",
        type=_kelly_input,
        help="Maximum single position as %% of account",
    )
    parser.add_argument(
        "--max-sector-pct",
        type=_kelly_input,
        help="Maximum sector exposure as %% of account",
    )
    parser.add_argument("--sector", type=str, help="Sector name for concentration check")
    parser.add_argument(
        "--current-sector-exposure",
        type=_kelly_input,
        default=0.0,
        help="Current sector exposure as %% of account",
    )
    parser.add_argument(
        "--fractional",
        action="store_true",
        help="Allow fractional share output, floored to --share-precision",
    )
    parser.add_argument(
        "--share-precision",
        type=int,
        default=4,
        help="Decimal places for --fractional share quantities, 0-8 (default: 4)",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="reports/",
        help="Output directory for reports",
    )
    return parser


def _write_reports(directory: Path, result: dict) -> tuple[Path, Path]:
    """Create one matching pair without truncating any existing report."""
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    stem = f"position_sizer_{timestamp}_{uuid4().hex}"
    paths = directory / f"{stem}.json", directory / f"{stem}.md"
    contents = json.dumps(result, indent=2, default=float), generate_markdown_report(result)
    created = []
    try:
        for path, content in zip(paths, contents):
            with path.open("x", encoding="utf-8") as stream:
                created.append(path)
                stream.write(content)
    except OSError:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return paths


def main() -> None:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args()

    # Validate mutual exclusivity
    if args.risk_pct is not None and args.win_rate is not None:
        parser.error("position sizing requires either risk-pct mode OR kelly mode, not both")

    # Validate required combinations
    if args.win_rate is not None:
        if args.avg_win is None or args.avg_loss is None:
            parser.error("Kelly mode requires --win-rate, --avg-win, and --avg-loss")
    elif args.risk_pct is not None:
        if args.entry is None:
            parser.error("Risk-pct mode requires --entry")
        if args.stop is None and args.atr is None:
            parser.error("Risk-pct mode requires either --stop or --atr")
    else:
        parser.error("Must specify either --risk-pct or --win-rate mode")

    # Keep the pre-existing float semantics of fixed-fractional and ATR runs.
    if args.win_rate is None:
        for name, value in vars(args).items():
            if isinstance(value, Decimal):
                setattr(args, name, float(value))

    params = SizingParameters(
        account_size=args.account_size,
        entry_price=args.entry,
        stop_price=args.stop,
        risk_pct=args.risk_pct,
        atr=args.atr,
        atr_multiplier=args.atr_multiplier,
        win_rate=args.win_rate,
        avg_win=args.avg_win,
        avg_loss=args.avg_loss,
        max_position_pct=args.max_position_pct,
        max_sector_pct=args.max_sector_pct,
        sector=args.sector,
        current_sector_exposure=args.current_sector_exposure,
        fractional_shares=args.fractional,
        share_precision=args.share_precision,
    )

    try:
        result = calculate_position(params)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    # Preserve the original decimal values for replay while keeping existing
    # JSON number fields numeric for downstream consumers.
    precise_inputs = {
        key: str(value) for key, value in vars(args).items() if isinstance(value, Decimal)
    }
    if precise_inputs:
        result["exact_input_decimals"] = precise_inputs

    # Output
    try:
        json_path, md_path = _write_reports(Path(args.output_dir), result)
    except OSError as exc:
        print(f"Error: cannot save reports: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"JSON report: {json_path}")
    print(f"Markdown report: {md_path}")

    # Also print summary to stdout
    if result["mode"] == "shares":
        print(
            "\nFinal: {} shares @ ${}".format(
                result["final_recommended_shares"], params.entry_price
            )
        )
        print("Position: ${:,.2f}".format(result["final_position_value"]))
        if result.get("final_risk_dollars") is not None:
            print(
                "Risk: ${:,.2f} ({}%)".format(
                    result["final_risk_dollars"], result["final_risk_pct"]
                )
            )
        if result.get("risk_note"):
            print("Note: {}".format(result["risk_note"]))
    else:
        print("\nRecommended risk budget: ${:,.2f}".format(result["recommended_risk_budget"]))
        print("({}% of account)".format(result["recommended_risk_budget_pct"]))


if __name__ == "__main__":
    main()
