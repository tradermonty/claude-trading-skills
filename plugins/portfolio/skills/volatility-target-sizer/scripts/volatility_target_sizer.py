#!/usr/bin/env python3
"""Volatility Target Sizer CLI.

Computes a volatility-targeted holding weight and the trade needed to reach it from a
user-supplied price CSV. Sizing arithmetic only: no trading signal, no performance claim.
Target volatility, cap, band, lookback and periods per year are required inputs.

Usage:
    volatility_target_sizer.py single    --prices-csv PATH --lookback N --periods-per-year P \\
        --target-vol X --cap C --band B --band-mode {posted-target,holdings} [options]
    volatility_target_sizer.py portfolio --prices-csv PATH --weights SYM=W,... \\
        --lookback N --periods-per-year P --target-vol X --cap C --band B --band-mode ...
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import NoReturn

import asymmetric_sizing
import csv_input
import report as rpt
import vol_target_core as core
from vol_target_core import SizingError


class _Parser(argparse.ArgumentParser):
    """Argument errors follow the repo convention: 'Error:' on stderr, exit code 1."""

    def error(self, message: str) -> NoReturn:
        print(f"Error: {message}", file=sys.stderr)
        raise SystemExit(1)


def finite_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid float value: {value!r}") from None
    if not math.isfinite(number):
        raise argparse.ArgumentTypeError(f"{value!r} must be a finite number")
    return number


def _add_common(p: argparse.ArgumentParser, required_group: argparse._ArgumentGroup) -> None:
    required_group.add_argument("--prices-csv", required=True, help="Path to the price CSV")
    required_group.add_argument(
        "--lookback", type=int, required=True, help="Number of returns in the volatility window"
    )
    required_group.add_argument(
        "--periods-per-year",
        type=int,
        required=True,
        help="Annualization periods (user's choice, e.g. 252 for equities, 365 for crypto)",
    )
    required_group.add_argument(
        "--target-vol", type=finite_float, required=True, help="Target annual volatility, decimal"
    )
    required_group.add_argument(
        "--cap", type=finite_float, required=True, help="Maximum weight (1.0 = no borrowing)"
    )
    required_group.add_argument(
        "--band", type=finite_float, required=True, help="No-trade band in weight points, decimal"
    )
    required_group.add_argument(
        "--band-mode",
        choices=list(core.BAND_MODES),
        required=True,
        help="posted-target: trade when the posted target updates; holdings: compare with holdings",
    )
    p.add_argument("--date-column", default="date", help="Date column name (default: date)")
    p.add_argument("--as-of", help="Use rows dated on or before this ISO date; later rows unread")
    p.add_argument(
        "--asset-class",
        choices=list(core.ASSET_CLASSES),
        default="equity",
        help="Only changes the date-gap check (crypto: gaps are errors)",
    )
    p.add_argument("--max-gap-days", type=int, help="Override the date-gap threshold in days")
    p.add_argument(
        "--price-adjustment",
        choices=list(core.PRICE_ADJUSTMENTS),
        default="unknown",
        help="Your declaration about split/dividend adjustment (default: unknown, with a warning)",
    )
    p.add_argument("--account-equity", type=finite_float, help="Account equity for quantities")
    p.add_argument("--fractional", action="store_true", help="Allow fractional share quantities")
    p.add_argument(
        "--share-precision",
        type=int,
        default=4,
        help="Decimal places for --fractional quantities, 0-8 (default: 4)",
    )
    p.add_argument("--output-dir", default="reports/", help="Directory for reports")


def _add_asymmetric(p: argparse.ArgumentParser) -> None:
    p.add_argument("--benchmark-csv", required=True, help="Dated adjusted closes (date,close)")
    p.add_argument("--strategy-csv", required=True, help="Dated strategy NAV (date,nav)")
    p.add_argument(
        "--nav-basis",
        choices=("unitized", "no-external-flows"),
        required=True,
        help="NAV already neutralizes deposits and withdrawals, or none occurred",
    )
    p.add_argument("--as-of", required=True, help="Required closing session YYYY-MM-DD")
    p.add_argument("--next-open", required=True, help="Next session open in ISO format with offset")
    p.add_argument(
        "--prior-weight", required=True, type=finite_float, help="Previous posted weight"
    )
    p.add_argument("--benchmark-lookback", required=True, type=int, help="Returns for increases")
    p.add_argument("--strategy-lookback", required=True, type=int, help="Returns for reductions")
    p.add_argument(
        "--benchmark-target-vol",
        required=True,
        type=finite_float,
        help="Annual target for increases",
    )
    p.add_argument(
        "--strategy-target-vol", required=True, type=finite_float, help="Annual target for cuts"
    )
    p.add_argument(
        "--periods-per-year", required=True, type=int, help="Common annualization periods"
    )
    p.add_argument("--cap", required=True, type=finite_float, help="Maximum weight")
    p.add_argument(
        "--band", required=True, type=finite_float, help="No-trade band in weight points"
    )
    p.add_argument(
        "--max-gap-days",
        type=int,
        default=core.EQUITY_DEFAULT_MAX_GAP_DAYS,
        help="Reject wider calendar gaps in either window (default 5)",
    )
    p.add_argument("--output-dir", default="reports/", help="Directory for research reports")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        description=(
            "Volatility-targeted holding weight and trade quantity from a price CSV. "
            "Sizing arithmetic only; not a trading signal."
        )
    )
    sub = parser.add_subparsers(dest="mode", required=True)

    single = sub.add_parser("single", help="One asset")
    _add_common(single, single.add_argument_group("required arguments"))
    single.add_argument("--price-column", default="close", help="Price column (default: close)")
    single.add_argument("--posted-target", type=finite_float, help="Your recorded posted target")
    single.add_argument("--trend-sma", type=int, help="SMA window for the trend multiplier")
    single.add_argument(
        "--trend-multiplier", type=finite_float, help="Multiplier when weak, 0<M<=1"
    )
    single.add_argument("--trend-delay-sessions", type=int, default=0, help="Delay the trend test")
    single.add_argument(
        "--post-band-multiplier", type=finite_float, help="Multiplier after the band, 0<M2<=1"
    )
    single.add_argument("--current-weight", type=finite_float, help="Current holding weight")
    single.add_argument("--reference-price", type=finite_float, help="Price for quantity math")
    single.add_argument(
        "--leverage-factor", type=finite_float, help="Reference-only exposure multiple (e.g. 2)"
    )

    port = sub.add_parser("portfolio", help="Fixed-weight multi-asset mix")
    _add_common(port, port.add_argument_group("required arguments"))
    port.add_argument(
        "--weights", required=True, help="Fixed long-only weights, e.g. SPY=0.6,TLT=0.4 (sum 1)"
    )
    port.add_argument("--holdings", help="Current weights per asset, e.g. SPY=0.55,TLT=0.30")
    port.add_argument("--posted-scale", type=finite_float, help="Your recorded posted scale k")
    _add_asymmetric(
        sub.add_parser(
            "asymmetric",
            help="Research only: benchmark increases and strategy cuts",
            allow_abbrev=False,
        )
    )
    return parser


def _single_params(args: argparse.Namespace) -> core.SingleParams:
    return core.SingleParams(
        target_vol=args.target_vol,
        cap=args.cap,
        band=args.band,
        lookback=args.lookback,
        periods_per_year=args.periods_per_year,
        band_mode=args.band_mode,
        posted_target=args.posted_target,
        trend_sma=args.trend_sma,
        trend_multiplier=args.trend_multiplier,
        trend_delay_sessions=args.trend_delay_sessions,
        post_band_multiplier=args.post_band_multiplier,
        current_weight=args.current_weight,
        account_equity=args.account_equity,
        reference_price=args.reference_price,
        fractional=args.fractional,
        share_precision=args.share_precision,
        leverage_factor=args.leverage_factor,
        asset_class=args.asset_class,
        max_gap_days=args.max_gap_days,
        price_adjustment=args.price_adjustment,
    )


def run_single(args: argparse.Namespace) -> list[str]:
    params = _single_params(args)
    core.validate_single(params)
    as_of = csv_input.parse_iso_date(args.as_of, "--as-of") if args.as_of else None
    dates, closes, prov = csv_input.read_single_csv(
        args.prices_csv, args.date_column, args.price_column, as_of
    )
    dates, closes, _ = core.truncate_as_of(dates, closes, as_of)
    dropped = int(prov["dropped_rows_after_as_of"])  # type: ignore[call-overload]
    result = core.compute_single(dates, closes, params)
    report = rpt.build_single_report(result, params, prov, args.price_adjustment, dropped)
    return _emit(args, "single", result["signal_date"], report, rpt.render_single_markdown(report))


def run_portfolio(args: argparse.Namespace) -> list[str]:
    weights = csv_input.parse_symbol_map(args.weights, "--weights")
    holdings = csv_input.parse_symbol_map(args.holdings, "--holdings") if args.holdings else None
    params = core.PortfolioParams(
        weights=weights,
        target_vol=args.target_vol,
        cap=args.cap,
        band=args.band,
        lookback=args.lookback,
        periods_per_year=args.periods_per_year,
        band_mode=args.band_mode,
        posted_scale=args.posted_scale,
        holdings=holdings,
        account_equity=args.account_equity,
        fractional=args.fractional,
        share_precision=args.share_precision,
        asset_class=args.asset_class,
        max_gap_days=args.max_gap_days,
        price_adjustment=args.price_adjustment,
    )
    core.validate_portfolio(params)
    as_of = csv_input.parse_iso_date(args.as_of, "--as-of") if args.as_of else None
    symbols = list(weights)
    dates, columns, prov = csv_input.read_wide_csv(
        args.prices_csv, args.date_column, symbols, as_of
    )
    if not dates:
        raise SizingError(
            "INSUFFICIENT_DATA: no common dates remain for the selected assets",
            code="INSUFFICIENT_DATA",
        )
    result = core.compute_portfolio(dates, columns, symbols, params)
    report = rpt.build_portfolio_report(result, params, prov, args.price_adjustment)
    return _emit(
        args, "portfolio", result["signal_date"], report, rpt.render_portfolio_markdown(report)
    )


def run_asymmetric(args: argparse.Namespace) -> list[str]:
    report = asymmetric_sizing.build_report(args)
    return _emit(
        args,
        "asymmetric",
        report["execution"]["signal_date"],
        report,
        rpt.render_asymmetric_markdown(report),
    )


def _emit(
    args: argparse.Namespace, mode: str, signal_date: str, report: dict, markdown: str
) -> list[str]:
    json_text = rpt.to_json_text(report)
    json_path, md_path = rpt.write_reports(args.output_dir, mode, signal_date, json_text, markdown)
    return [json_path, md_path]


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        runners = {"single": run_single, "portfolio": run_portfolio, "asymmetric": run_asymmetric}
        paths = runners[args.mode](args)
    except SizingError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"JSON report: {paths[0]}")
    print(f"Markdown report: {paths[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
