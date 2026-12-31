"""JSON and Markdown report assembly for the volatility-target-sizer skill.

JSON values are not rounded (Python float repr); Markdown shows four decimals. Only the
trade quantity is rounded, toward zero, by vol_target_core.trade_quantity.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Sequence
from datetime import datetime
from typing import Any

SCHEMA_VERSION = "1.0"
TOOL = "volatility-target-sizer"
DISCLAIMER = (
    "Sizing arithmetic only. Not a trading signal, not investment advice, no performance "
    "claim. Costs, slippage and taxes are not modelled."
)
USER_INPUT_NOTE = (
    "Every parameter value in this report (target volatility, cap, band, lookback, periods "
    "per year, multipliers) was supplied by the user. None is a recommendation or has been "
    "validated by this tool."
)
EXECUTION = {
    "convention": "signal_at_close_execute_next_open",
    "executes_on": "next_session_open",
}
BORROWING_WARNING = (
    "A target above 100% requires borrowing (margin or leverage). Borrowing cost, margin "
    "maintenance and forced-liquidation risk are not included in this calculation."
)
REPLAY_WARNING = (
    "The posted target was rebuilt by replaying the CSV history, so it depends on the CSV "
    "start date (path dependence). If you keep your own record, pass it with --posted-target "
    "(or --posted-scale in portfolio mode)."
)
ARITHMETIC_WARNING = (
    "This is holding-weight arithmetic, not a trade recommendation or a performance "
    "guarantee. Transaction costs, slippage and taxes are not included."
)
LEVERAGE_WARNING = (
    "Leveraged ETFs reset daily, so their path-dependent behaviour does not match a fixed "
    "multiple of the underlying. implied_underlying_exposure is a reference figure only."
)
CRYPTO_NOTE = (
    "Series supplied by the user; daily close convention and venue are the user's responsibility."
)


def fmt(value: object, digits: int = 4) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return "{:.{d}f}".format(value, d=digits)
    return str(value)


def fmt_quantity(value: object) -> str:
    """Quantity as already rounded toward zero: no re-rounding, integers stay integers."""
    if value is None:
        return "n/a"
    return str(value)


def _adjustment_warning(adjustment: str) -> str | None:
    if adjustment == "unknown":
        return (
            "Price adjustment is unknown (--price-adjustment not declared). Use split- and "
            "dividend-adjusted closes; unadjusted prices make volatility jump on split dates."
        )
    if adjustment == "declared-unadjusted":
        return (
            "Prices were declared unadjusted. Splits and dividends distort returns and "
            "volatility; use adjusted closes."
        )
    return None


def common_warnings(
    cap: float,
    adjustment: str,
    origin: str,
    cap_binding: bool,
    gap_warnings: Sequence[str],
    asset_class: str,
) -> list[str]:
    out: list[str] = []
    if cap > 1.0:
        out.append(BORROWING_WARNING)
    if origin == "replayed_from_csv":
        out.append(REPLAY_WARNING)
    adj = _adjustment_warning(adjustment)
    if adj:
        out.append(adj)
    out.extend(gap_warnings)
    if cap_binding:
        out.append(
            "The cap is binding: realized volatility is below the level at which the raw target equals the cap."
        )
    if asset_class == "crypto":
        out.append(CRYPTO_NOTE)
    out.append(ARITHMETIC_WARNING)
    return out


def single_warnings(result: dict[str, Any], params: Any, adjustment: str) -> list[str]:
    target = result["target"]
    rebalance = result["rebalance"]
    out = common_warnings(
        params.cap,
        adjustment,
        target["band_state"]["origin"],
        bool(target["cap_binding"]),
        result["gap_warnings"],
        params.asset_class,
    )
    if params.leverage_factor is not None:
        out.append(LEVERAGE_WARNING)
    delta = rebalance["delta_weight"]
    if (
        delta is not None
        and not rebalance["needed"]
        and abs(delta) > params.band
        and rebalance["rule"] != "holdings_gap"
    ):
        out.append(
            f"Current weight differs from the final target by {delta:.4f}, more than the band, but "
            "the posted target did not update; in posted-target mode trades follow target "
            "updates only."
        )
    if rebalance["needed"] and rebalance["trade_quantity"] is None:
        out.append(
            "A rebalance is indicated but no quantity was computed; provide --current-weight "
            "and --account-equity."
        )
    return out


def _parameters_single(params: Any) -> dict[str, Any]:
    p = params
    trend = None
    if p.trend_sma is not None:
        trend = {
            "sma_window": p.trend_sma,
            "multiplier": p.trend_multiplier,
            "delay_sessions": p.trend_delay_sessions,
        }
    return {
        "source": "user_supplied",
        "target_vol": p.target_vol,
        "cap": p.cap,
        "band": p.band,
        "lookback": p.lookback,
        "periods_per_year": p.periods_per_year,
        "band_mode": p.band_mode,
        "asset_class": p.asset_class,
        "trend": trend,
        "post_band_multiplier": p.post_band_multiplier,
        "leverage_factor": p.leverage_factor,
    }


def build_single_report(
    result: dict[str, Any],
    params: Any,
    provenance: dict[str, Any],
    adjustment: str,
    dropped_after_as_of: int,
) -> dict[str, Any]:
    prov = dict(provenance)
    prov["price_adjustment"] = adjustment
    prov["dropped_rows_after_as_of"] = dropped_after_as_of
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL,
        "mode": "single",
        "status": "OK",
        "disclaimer": DISCLAIMER,
        "input_provenance": prov,
        "parameters": _parameters_single(params),
        "execution": dict(EXECUTION, signal_date=result["signal_date"]),
        "volatility": result["volatility"],
        "target": result["target"],
        "rebalance": result["rebalance"],
        "implied_underlying_exposure": result["implied_underlying_exposure"],
        "warnings": single_warnings(result, params, adjustment),
    }
    if params.asset_class == "crypto":
        report["price_source_note"] = "user-supplied series"
    return report


def build_portfolio_report(
    result: dict[str, Any],
    params: Any,
    provenance: dict[str, Any],
    adjustment: str,
) -> dict[str, Any]:
    prov = dict(provenance)
    prov["price_adjustment"] = adjustment
    p = params
    scale = result["scale"]
    rebalance = dict(result["rebalance"])
    per_asset = rebalance.pop("per_asset")
    warnings = common_warnings(
        p.cap,
        adjustment,
        scale["band_state"]["origin"],
        bool(scale["cap_binding"]),
        result["gap_warnings"],
        p.asset_class,
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL,
        "mode": "portfolio",
        "status": "OK",
        "disclaimer": DISCLAIMER,
        "input_provenance": prov,
        "parameters": {
            "source": "user_supplied",
            "target_vol": p.target_vol,
            "cap": p.cap,
            "band": p.band,
            "lookback": p.lookback,
            "periods_per_year": p.periods_per_year,
            "band_mode": p.band_mode,
            "asset_class": p.asset_class,
        },
        "execution": dict(EXECUTION, signal_date=result["signal_date"]),
        "weights": dict(p.weights),
        "portfolio_vol": result["volatility"],
        "scale_k": scale,
        "cash_weight": result["cash_weight"],
        "target_weights": result["target_weights"],
        "rebalance": rebalance,
        "per_asset": per_asset,
        "warnings": warnings,
    }


# --------------------------------------------------------------------------- markdown
def _table(header: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(fmt(c) for c in row) + " |")
    return lines


def _head(report: dict[str, Any]) -> list[str]:
    return [
        "# Volatility Target Sizer ({})".format(report["mode"]),
        "",
        "> " + str(report["disclaimer"]),
        "",
        USER_INPUT_NOTE,
        "",
        "Execution convention: the signal is fixed at the close of {} and executed at the "
        "next session open (`signal_at_close_execute_next_open`).".format(
            report["execution"]["signal_date"]
        ),
        "",
    ]


def _warnings_section(report: dict[str, Any]) -> list[str]:
    lines = ["## Warnings", ""]
    lines.extend("- " + w for w in report["warnings"])
    lines.append("")
    return lines


def _provenance_section(report: dict[str, Any]) -> list[str]:
    lines = ["## Input provenance", ""]
    for key, value in report["input_provenance"].items():
        lines.append(f"- {key}: {fmt(value)}")
    lines.append("")
    return lines


def _params_table(report: dict[str, Any]) -> list[str]:
    params = report["parameters"]
    rows = [(k, json.dumps(v) if isinstance(v, dict) else v) for k, v in params.items()]
    return ["## Parameters (user supplied)", ""] + _table(["name", "value"], rows) + [""]


def render_asymmetric_markdown(report: dict[str, Any]) -> str:
    p = report["parameters"]
    execution, decision = report["execution"], report["decision"]
    lines = [
        "# Volatility Target Sizer (asymmetric research)",
        "",
        "> " + report["disclaimer"],
        "",
        f"**{decision['branch'].capitalize()}** from {fmt(p['prior_weight'])} to "
        f"**{fmt(decision['final_target_weight'])}**. {decision['reason']}",
        "",
        f"Value to pass next time: `--prior-weight {decision['final_target_weight']!r}`",
        "",
        f"Observed at the close of {execution['signal_date']}. The weight is effective "
        f"at the next session open ({execution['effective_at']}). No orders are generated.",
        "",
        "## Same-date comparison",
        "",
        f"Use simple returns on adjusted closes and strategy NAV (`{p['nav_basis']}`), "
        f"sample standard deviation and {p['periods_per_year']} periods per year. "
        f"Reject gaps over {p['max_gap_days']} calendar days in either window.",
        "",
        f"Cap each weight at {fmt(p['cap'])} before comparing it with the prior weight. "
        f"The absolute gap must exceed {p['band']} + {report['policy']['band_epsilon']}. "
        "A strategy reduction takes priority over a benchmark increase. "
        "Keep the prior weight when neither qualifies.",
        "",
    ]
    rows = []
    for source, candidate in report["candidates"].items():
        rows.append(
            [
                source.capitalize() + " only",
                candidate["anchor_date"],
                candidate["window_start"] + " to " + candidate["window_end"],
                candidate["window_returns"],
                candidate["realized_annualized"],
                candidate["target_vol"],
                candidate["raw_uncapped"],
                candidate["capped"],
                candidate["cap_binding"],
                candidate["band_triggered"],
                candidate["symmetric_weight"],
            ]
        )
    lines.extend(
        _table(
            [
                "Source",
                "Anchor",
                "Return dates",
                "N",
                "Annual vol",
                "Target vol",
                "Raw",
                "Capped",
                "Cap binds",
                "Outside band",
                "Weight after band",
            ],
            rows,
        )
    )
    lines.extend(["", *_warnings_section(report)])
    return "\n".join(lines)


def render_single_markdown(report: dict[str, Any]) -> str:
    t = report["target"]
    r = report["rebalance"]
    v = report["volatility"]
    lines = _head(report) + _params_table(report)
    trend = t["trend"]
    lines += [
        "## Volatility",
        "",
        "- Window: {} returns starting {}".format(v["window_returns"], v["window_start"]),
        "- Realized annualized volatility: {}".format(fmt(v["realized_annualized"])),
        "",
        "## Target (stage by stage)",
        "",
    ]
    rows = [
        ("raw (target_vol / realized_vol)", t["raw_uncapped"]),
        ("after cap", t["capped"]),
        ("posted target before", t["posted_before"]),
        ("posted target after band", t["posted_after"]),
        ("trend multiplier applied", trend.get("multiplier_applied") if trend["enabled"] else None),
        ("post-band multiplier", t["post_band_multiplier"]),
        ("final target weight", t["final_target_weight"]),
        ("cash weight", t["cash_weight"]),
    ]
    lines += _table(["stage", "value"], rows)
    lines += [
        "",
        "Cap binding: {}. Band triggered: {}. Band state origin: {}.".format(
            fmt(t["cap_binding"]),
            fmt(t["band_triggered"]),
            t["band_state"]["origin"],
        ),
        "",
        "## Rebalance",
        "",
        "- Needed: {} (rule: {})".format(fmt(r["needed"]), r["rule"]),
        "- Current weight: {}".format(fmt(r["current_weight"])),
        "- Delta weight: {}".format(fmt(r["delta_weight"])),
        "- Side: {}".format(fmt(r["side"])),
        "- Trade notional: {}".format(fmt(r["trade_notional"])),
        "- Trade quantity (toward zero): {} at reference price {}".format(
            fmt_quantity(r["trade_quantity"]),
            fmt(r["reference_price"]),
        ),
        "",
    ]
    if report["implied_underlying_exposure"] is not None:
        lines += [
            "Implied underlying exposure (reference only): {}".format(
                fmt(report["implied_underlying_exposure"])
            ),
            "",
        ]
    lines += _warnings_section(report) + _provenance_section(report)
    if t["posted_after"] is not None:
        lines.append("Value to pass next time: `--posted-target {!r}`".format(t["posted_after"]))
        lines.append("")
    return "\n".join(lines)


def render_portfolio_markdown(report: dict[str, Any]) -> str:
    s = report["scale_k"]
    v = report["portfolio_vol"]
    r = report["rebalance"]
    lines = _head(report) + _params_table(report)
    lines += [
        "## Portfolio volatility",
        "",
        "- Window: {} returns starting {}".format(v["window_returns"], v["window_start"]),
        "- Portfolio realized annualized volatility (fixed weights): {}".format(
            fmt(v["portfolio_realized_annualized"])
        ),
        "",
        "## Scale (stage by stage)",
        "",
    ]
    rows = [
        ("raw k (target_vol / portfolio vol)", s["raw_uncapped"]),
        ("k after cap", s["capped"]),
        ("posted k before", s["posted_before"]),
        ("posted k after band", s["posted_after"]),
        ("applied k", s["applied"]),
        ("cash weight", report["cash_weight"]),
    ]
    lines += _table(["stage", "value"], rows)
    lines += [
        "",
        "Cap binding: {}. Band triggered: {}. Band state origin: {}.".format(
            fmt(s["cap_binding"]),
            fmt(s["band_triggered"]),
            s["band_state"]["origin"],
        ),
        "",
        "## Per-asset targets",
        "",
    ]
    per_rows = [
        (
            a["symbol"],
            a["base_weight"],
            a["target_weight"],
            a["current_weight"],
            a["delta_weight"],
            a["side"],
            fmt_quantity(a["trade_quantity"]),
        )
        for a in report["per_asset"]
    ]
    lines += _table(
        ["symbol", "base weight", "target weight", "current", "delta", "side", "quantity"],
        per_rows,
    )
    lines += [
        "",
        "Rebalance needed: {} (rule: {}).".format(fmt(r["needed"]), r["rule"]),
        "",
    ]
    lines += _warnings_section(report) + _provenance_section(report)
    if s["posted_after"] is not None:
        lines.append("Value to pass next time: `--posted-scale {!r}`".format(s["posted_after"]))
        lines.append("")
    return "\n".join(lines)


def to_json_text(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, allow_nan=False) + "\n"


# --------------------------------------------------------------------------- output files
def _unique_stem(out_dir: str, stem: str) -> str:
    if not any(os.path.exists(os.path.join(out_dir, stem + ext)) for ext in (".json", ".md")):
        return stem
    stamped = "{}_{}".format(stem, datetime.now().strftime("%H%M%S"))
    candidate, counter = stamped, 1
    while any(os.path.exists(os.path.join(out_dir, candidate + ext)) for ext in (".json", ".md")):
        counter += 1
        candidate = f"{stamped}_{counter}"
    return candidate


def write_reports(
    out_dir: str, mode: str, as_of: str, json_text: str, md_text: str
) -> tuple[str, str]:
    """Write both files atomically (temp file + rename). Call only after all checks passed."""
    os.makedirs(out_dir, exist_ok=True)
    stem = _unique_stem(out_dir, f"volatility_target_sizer_{mode}_{as_of}")
    paths = []
    temps = []
    try:
        for ext, text in ((".json", json_text), (".md", md_text)):
            fd, tmp = tempfile.mkstemp(prefix=".vts_", suffix=ext, dir=out_dir)
            temps.append(tmp)
            os.chmod(tmp, 0o644)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
            paths.append(os.path.join(out_dir, stem + ext))
        published: list[str] = []
        try:
            for tmp, final in zip(temps, paths):
                os.replace(tmp, final)
                published.append(final)
        except OSError:
            for final in published:
                if os.path.exists(final):
                    os.unlink(final)
            raise
    except OSError:
        for tmp in temps:
            if os.path.exists(tmp):
                os.unlink(tmp)
        raise
    return paths[0], paths[1]
