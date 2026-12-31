#!/usr/bin/env python3
"""Plan, evaluate and freeze a bounded portfolio complement study. Offline research only."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path


def _parser():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    for action, description in (
        ("plan", "validate funding and pin a development-only input bundle"),
        ("evaluate", "compare every funded allocation under the frozen screen"),
        ("freeze", "repeat the screen and export one shortlisted development scenario"),
    ):
        sub = subs.add_parser(action, help=description)
        if action == "plan":
            sub.add_argument("--config", type=Path, required=True)
        else:
            sub.add_argument("--plan", type=Path, required=True)
        if action == "freeze":
            sub.add_argument("--scenario", required=True)
        sub.add_argument("--output-dir", type=Path, required=True, help="a new directory")
    return parser


def _summary(report):
    c = report["counts"]
    lines = [
        "# Portfolio complement search",
        "",
        f"**{report['status']}** · {c['planned']} planned · {c['measured']} measured · "
        f"{c['unscored']} unscored · {c['excluded']} excluded · {c['dominated']} dominated · "
        f"{c['frontier']} on the frontier · {c['shortlisted']} shortlisted",
        "",
        "Development results only. Selection used observed outcomes. No trading authorization.",
        "",
    ]
    if report["status"] == "INCOMPLETE":
        lines += [
            "Required evidence is missing. Resolve the gaps before comparing finalists.",
            ", ".join(report["coverage_errors"]),
            "",
        ]
    elif not report["shortlist"]:
        lines += [
            "No addition met the declared screen. Keep the unchanged base as the reference.",
            "",
        ]
    lines += [
        "Higher net Sharpe and lower drawdown depth define the frontier. "
        "Return and drawdown changes below are percentage points versus the unchanged base.",
        "",
        "| Candidate | Funding | Weight | Net Sharpe | Return change | Drawdown change | Status | Scenario |",
        "|---|---|---:|---:|---:|---:|---|---|",
    ]

    def display(value, scale=1):
        return "n/a" if value is None else f"{value * scale:.3f}"

    for cell in sorted(report["cells"], key=lambda r: r["rank"] or float("inf")):
        base = cell["comparisons"]["base"]
        delta = base["delta"] if base else {}
        lines.append(
            f"| {cell['candidate']} | {cell['funding_id']} | {cell['weight']:.4%} | "
            f"{display(cell['metrics']['sharpe'])} | {display(delta.get('total_return'), 100)} | "
            f"{display(delta.get('max_drawdown'), 100)} | {cell['status']} | {cell['scenario_id']} |"
        )
    lines += [
        "",
        "See comparison.csv for rejection reasons, holdings and activity flags, stress windows "
        "and cash and passive comparisons. Check order funding and settlement separately.",
        "",
    ]
    return "\n".join(lines)


def _execute(args, out):
    import pcs_evidence as evidence
    import pcs_plan as p
    import pcs_ranking as ranking
    import portfolio_analyzer as analyzer
    import spa_report

    if args.action == "plan":
        plan = p.prepare(args.config, out)
        return f"Planned {len(plan['cells'])} allocations" + (
            " with coverage gaps" if plan["coverage_errors"] else ""
        )

    plan, model = p.load_plan(args.plan)
    analysis = None
    if model is not None:
        try:
            computed = spa_report.build_analysis(model, "never", None)
        except analyzer.E.ReconciliationError as exc:
            raise RuntimeError("portfolio reconciliation failed") from exc
        analysis = computed.report
        p.require(
            analysis["manifest_sha256"] == plan["manifest_sha256"], "analysis digest mismatch"
        )
        if args.action == "evaluate":
            analyzer.write_outputs(str(out), "analysis", computed.files)
        del computed
    report = ranking.rank(plan, analysis)
    report.update(
        schema="portfolio_complement_results",
        schema_version="1.0",
        plan_sha256=plan["plan_sha256"],
        manifest_sha256=plan["manifest_sha256"],
        predeclared=plan["predeclared"],
        coverage_errors=plan["coverage_errors"],
        screen=plan["screen"],
        window=plan["window"],
        selection="chosen_after_outcomes",
        trade_authorization="NOT_AUTHORIZED",
    )
    if args.action == "freeze":
        evidence.freeze(
            out, plan, report, args.scenario, args.plan.parent / "manifest.json", p.ANALYZER
        )
        return "Frozen for separate evaluation"
    (out / "search.json").write_bytes(p.encoded(report))
    (out / "summary.md").write_text(_summary(report), encoding="utf-8")
    ranking.write_csv(out / "comparison.csv", report)
    evidence.write_journal(out / "journal-events.jsonl", plan, report)
    return report["status"]


def main(argv=None):
    args = _parser().parse_args(argv)
    destination = args.output_dir
    try:
        if os.path.lexists(destination):
            raise ValueError("output directory already exists, choose a new directory")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
            out = Path(temp) / "result"
            out.mkdir()
            status = _execute(args, out)
            out.rename(destination)
        print(status, destination)
        return 0
    except (OSError, RuntimeError) as exc:
        print(f"error: unable to complete study ({type(exc).__name__})", file=sys.stderr)
        return 1
    except (ValueError, ImportError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        print(f"error: invalid study structure ({type(exc).__name__})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
