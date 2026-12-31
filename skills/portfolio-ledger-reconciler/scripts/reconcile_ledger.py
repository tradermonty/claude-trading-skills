#!/usr/bin/env python3
"""Rebuild a research account from local events and compare independent closing snapshots."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from ledger_engine import reconcile
from ledger_inputs import load, require


def _decimal(n):
    if isinstance(n, Decimal):
        return format(n, "f")
    raise TypeError("unsupported ledger value")


def _display(value):
    return "—" if value is None else format(value, "f")


def render(ledger, report):
    lines = [
        "# Portfolio ledger reconciliation",
        "",
        f"**{report['status']}** · {report['currency']} · "
        f"{report['reconstructed_days']} of {report['scheduled_days']} closes reconstructed.",
        "",
        "Research only. Differences equal recorded minus reconstructed amounts. "
        "For funding exceptions the required amount is compared with available funds.",
        "",
    ]
    first = report["first_divergence"]
    if first:
        lines += [
            f"The first confirmed difference was in `{first['field']}` on {first['date']}.",
            "",
        ]
    if report["findings"]:
        lines += [
            "## Findings",
            "",
            "| Date | Finding | Field | Expected | Recorded | Difference | Related IDs |",
            "|---|---|---|---:|---:|---:|---|",
        ]
        for issue in report["findings"]:
            lines.append(
                f"| {issue['date']} | {issue['code']} | {issue['field']} "
                f"| {_display(issue['expected'])} | {_display(issue['recorded'])} "
                f"| {_display(issue['difference'])} | {', '.join(issue['event_ids']) or '—'} |"
            )
        lines += [
            "",
            "Related IDs identify records to inspect. A missing event may leave no ID. "
            "Review the original evidence before attributing a cause.",
            "",
        ]
    else:
        lines += ["All supplied closes agree with the reconstruction.", ""]
    lines += [
        "## Daily balances",
        "",
        "| Date | Settled | Pending sales | Owed | Spendable | Dividends due | Market value | NAV | Flow | Investment P&L | Status |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    fields = (
        "settled_cash",
        "pending_proceeds",
        "pending_obligations",
        "spendable_cash",
        "dividend_receivable",
        "market_value",
        "nav",
        "external_flow",
        "investment_pnl",
    )
    for row in ledger["days"]:
        cells = " | ".join(_display(row[key]) for key in fields)
        lines.append(f"| {row['date']} | {cells} | {row['status']} |")
    return "\n".join(lines) + "\n"


def publish(folder, ledger, report):
    require(not folder.exists() and not folder.is_symlink(), "use a new output directory")
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".reconcile-") as tmp:
        stage = Path(tmp)
        for name, data in (("ledger", ledger), ("report", report)):
            raw = json.dumps(data, indent=2, sort_keys=True, default=_decimal, allow_nan=False)
            (stage / (name + ".json")).write_bytes((raw + "\n").encode())
        (stage / "report.md").write_bytes(render(ledger, report).encode())
        stage.rename(folder)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True, help="local account JSON")
    parser.add_argument("--output-dir", type=Path, required=True, help="new report directory")
    args = parser.parse_args(argv)
    try:
        ledger, report = reconcile(load(args.manifest))
        publish(args.output_dir, ledger, report)
    except (ValueError, OSError, ArithmeticError, RecursionError) as exc:
        detail = "file access failed" if isinstance(exc, OSError) else str(exc)
        print(f"reconcile-ledger: {detail}", file=sys.stderr)
        return 2
    print(f"{report['status']}  {args.output_dir}")
    return 0 if report["status"] == "MATCH" else 1


if __name__ == "__main__":
    sys.exit(main())
