#!/usr/bin/env python3
"""Compare two or more offline research_panel snapshots. Never verifies a provider."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from html import escape
from itertools import combinations
from pathlib import Path

from check_research_panel import PanelInputError, dumps_report
from panel_comparison import Pair, Snapshot, tolerance


def compare_panels(manifests, *, abs_tol="0", rel_tol="0"):
    """Return every unordered pair in input order, using the single-panel gate defaults."""
    if len(manifests) < 2:
        raise PanelInputError("supply at least two --manifest paths")
    absolute, relative = tolerance(abs_tol), tolerance(rel_tol)
    panels = [Snapshot(Path(path), i) for i, path in enumerate(manifests)]
    pairs = [Pair(a, b, absolute, relative).reconcile() for a, b in combinations(panels, 2)]
    insufficient = any(s.info["status"] == "INSUFFICIENT_DATA" for s in panels) or any(
        not p["coverage"]["aligned_observations"] for p in pairs
    )
    report = {
        "schema": "research_panel_comparison",
        "schema_version": "1.0",
        "status": "INSUFFICIENT_DATA" if insufficient else "COMPLETE",
        "provider_verification": {"performed": False},
        "tolerances": {
            "absolute": str(absolute),
            "relative": str(relative),
            "scope": "prices_and_dividend_amounts",
        },
        "snapshots": [s.info for s in panels],
        "pairs": pairs,
    }
    identity = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)
    report["comparison_hash"] = hashlib.sha256(identity.encode()).hexdigest()
    return report


def _text(value):
    return escape(" ".join(str(value).split())).replace("`", "&#96;")


def render_markdown(report):
    tol = report["tolerances"]
    lines = [
        "# Research panel comparison",
        "",
        f"**{report['status']}** · Prices and dividend amounts · Absolute tolerance {tol['absolute']} · Relative tolerance {tol['relative']}",
        "",
        "Offline comparison of supplied snapshots only. No direct provider verification "
        "or independent corroboration. Retain all single-panel gates.",
        "",
    ]
    for s in report["snapshots"]:
        flags = ", ".join(s["gate_flags"]) or "none"
        lines.append(
            f"- [{s['index']}] `{_text(s['provider'])}` retrieved {_text(s['retrieved_at'])}, "
            f"{s['currency'] or 'currency unknown'}, {s['status']}, gate flags {flags}"
        )
    for pair in report["pairs"]:
        a, b = pair["snapshots"]
        cov = pair["coverage"]
        days = pair["affected_sessions"]
        lines += [
            "",
            f"## Snapshots {a} and {b}",
            "",
            f"Upstream `{pair['upstream']}`. Aligned {cov['aligned_observations']}/{cov['union_keys']} "
            f"observations across {cov['common_sessions']}/{cov['union_sessions']} common sessions.",
            "",
            f"Discrepancies **{len(pair['discrepancies'])}** · Affected dates **{len(days)}**"
            + (" (" + ", ".join(days[:8]) + (" …" if len(days) > 8 else "") + ")" if days else ""),
            "",
        ]
        if pair["key_issues"]:
            lines.append(
                " · ".join(
                    f"`{kind}` {count}" for kind, count in sorted(pair["key_issues"].items())
                )
            )
        if pair["incompatible_fields"]:
            lines.append("Incompatible basis for " + ", ".join(pair["incompatible_fields"]) + ".")
        first = pair["first_divergence"]
        if first:
            lines.append(
                f"First divergence on {first['date']} for `{_text(first['security_id'])}`, "
                f"`{first['field']}` ({first['kind']})."
            )
        else:
            lines.append("No differences recorded within comparable coverage.")
        lines += [
            "",
            "| Field | Compared / eligible | Different | Unavailable | No event | Largest absolute difference |",
            "|---|---:|---:|---:|---:|---|",
        ]
        for field, counts in sorted(pair["fields"].items()):
            n = sum(counts.get(k, 0) for k in ("exact", "within_tolerance", "different"))
            row = pair["largest_differences"].get(field)
            top = f"{row['absolute_difference']} on {row['date']}" if row else "—"
            lines.append(
                f"| `{field}` | {n}/{counts['eligible']} | {counts.get('different', 0)} | "
                f"{counts.get('unavailable', 0)} "
                f"| {counts.get('no_event', 0)} | {top} |"
            )
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest", required=True, action="append", type=Path, help="repeat for each snapshot"
    )
    parser.add_argument("--abs-tol", default="0", help="absolute tolerance (default 0)")
    parser.add_argument(
        "--rel-tol", default="0", help="relative tolerance as a fraction (default 0)"
    )
    parser.add_argument("--output-dir", type=Path, default=Path("reports"))
    args = parser.parse_args(argv)
    try:
        report = compare_panels(args.manifest, abs_tol=args.abs_tol, rel_tol=args.rel_tol)
        base = args.output_dir / f"research_panel_comparison_{report['comparison_hash'][:12]}"
        data = dumps_report(report)
        summary = render_markdown(report)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        base.with_suffix(".json").write_text(data, encoding="utf-8")
        base.with_suffix(".md").write_text(summary, encoding="utf-8")
    except (PanelInputError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"{report['status']} {base}.json {base}.md")
    return 1 if report["status"] == "INSUFFICIENT_DATA" else 0


if __name__ == "__main__":
    sys.exit(main())
