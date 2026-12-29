#!/usr/bin/env python3
"""Check a point-in-time equity research panel (issue #1026).

Reads a ``research_panel`` manifest (JSON) that references a dated roster, a
security master, a trading calendar and an observation panel (CSV), runs
structural checks only, and writes a versioned machine-readable report plus a
markdown summary. It never verifies a provider claim and never states that a
strategy has no edge: incomplete inputs yield ``INSUFFICIENT_DATA``.

Usage:
    python3 check_research_panel.py --manifest panel/manifest.json --output-dir reports/

Exit codes: 0 PASS or WARN, 1 INSUFFICIENT_DATA, 2 usage or input errors.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from datetime import date, datetime
from pathlib import Path

import research_panel_checks as checks
from research_panel_io import SCHEMA_VERSION, FindingSet, Panel, load_panel, safe_name

REPORT_SCHEMA = "research_panel_check"
REPORT_VERSION = "1.0"
# Bump whenever check logic changes; it is part of check_hash.
CHECKER_VERSION = "1.2.0"

NOT_CHECKED = [
    "roster matches the real index or universe membership history",
    "prices and volumes match the provider's or exchange's records",
    "corporate-action adjustments (splits, dividends) are correct and consistently applied",
    "delisting returns and terminal outcomes are accurate",
    "symbols and security IDs map to the intended companies",
    "the retrieved data is the dataset version and retrieval time claimed in source",
    "available_at timestamps reflect when the data was truly knowable",
    "the calendar is an independent exchange calendar, not derived from the observations",
    "point-in-time industry labels follow the classification scheme the provider claims",
]


class PanelInputError(Exception):
    """Raised for conditions that are usage or input errors (exit code 2)."""


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def _skip(skipped: list, check: str, reason: str) -> None:
    skipped.append({"check": check, "reason": reason})


def _run_checks(panel: Panel, findings: FindingSet, opts: checks.Options) -> dict:
    skipped: list[dict] = []
    summary: dict = {}
    checks.check_declarations(panel, findings)
    scope = checks.build_scope(panel, findings)
    have_roster = panel.roster is not None
    have_master = panel.master is not None
    if have_roster:
        checks.check_roster(panel, findings)
    else:
        _skip(skipped, "roster", "membership_file unavailable")
    if have_roster and have_master:
        checks.check_security_master(panel, findings)
    else:
        _skip(skipped, "security_master", "membership_file or security_master_file unavailable")
    if scope is None:
        reason = (
            "declarations invalid"
            if not panel.decl_ok
            else "calendar unavailable or period not covered"
        )
        for name in ("duplicates", "coverage", "late_data", "invalid_prices", "terminal_outcomes"):
            _skip(skipped, name, reason)
        _skip(skipped, "survivorship", reason)
        return {"skipped": skipped, "summary": summary, "coverage": []}
    summary["sessions_in_period"] = len(scope.sessions)
    summary["observation_rows_in_scope"] = len(scope.rows)
    coverage = _run_row_checks(panel, scope, findings, opts, skipped, summary)
    if have_roster and have_master:
        checks.check_survivorship(panel, findings, opts)
    else:
        _skip(skipped, "survivorship", "membership_file or security_master_file unavailable")
    return {"skipped": skipped, "summary": summary, "coverage": coverage}


def _run_row_checks(panel, scope, findings, opts, skipped, summary) -> list[dict]:
    if panel.observations is None:
        for name in ("duplicates", "coverage", "late_data", "invalid_prices", "terminal_outcomes"):
            _skip(skipped, name, "observations_file unavailable")
        return []
    checks.check_duplicates(scope, findings)
    if panel.availability_column:
        summary["late_check_not_evaluable_rows"] = checks.check_late_data(panel, scope, findings)
    else:
        _skip(skipped, "late_data", "availability_column not declared")
    if panel.roster is None:
        for name in ("coverage", "invalid_prices", "terminal_outcomes"):
            _skip(skipped, name, "membership_file unavailable")
        return []
    coverage = checks.check_coverage(panel, scope, findings, opts)
    checks.check_invalid_prices(panel, scope, findings)
    if panel.master is None:
        _skip(skipped, "terminal_outcomes", "security_master_file unavailable")
    else:
        checks.check_terminal_outcomes(panel, scope, findings, opts)
        checks.check_listing_window(panel, scope, findings)
    return coverage


def _inputs_block(panel: Panel) -> dict:
    files = {}
    hashes = [panel.manifest_sha256]
    for role in sorted(panel.files):
        loaded = panel.files[role]
        files[role] = {"path": loaded.path, "sha256": loaded.sha256, "rows": loaded.rows}
        if loaded.sha256:
            hashes.append(loaded.sha256)
    combined = hashlib.sha256("\n".join(sorted(hashes)).encode("ascii")).hexdigest()
    return {
        "manifest": {"path": panel.manifest_name, "sha256": panel.manifest_sha256},
        "files": files,
        "input_hash": combined,
    }


def _status(findings: list[dict]) -> str:
    severities = {f["severity"] for f in findings}
    if "blocking" in severities:
        return "INSUFFICIENT_DATA"
    return "WARN" if "warning" in severities else "PASS"


def _reject_constant(name: str) -> None:
    raise ValueError(f"{name} is not valid JSON; use a finite number or a string")


def _json_default(value: object) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def dumps_report(report: dict) -> str:
    """Serialise a report deterministically; dates become ISO strings, NaN is rejected."""
    return (
        json.dumps(
            report,
            indent=2,
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
            default=_json_default,
        )
        + "\n"
    )


def compute_check_hash(input_hash: str, thresholds: dict, gate_flags: list[str]) -> str:
    """Identity of one check: data hash, thresholds, gate flags, checker and report versions."""
    payload = json.dumps(
        {
            "checker_version": CHECKER_VERSION,
            "gate_flags": gate_flags,
            "input_hash": input_hash,
            "report_schema": REPORT_SCHEMA,
            "report_schema_version": REPORT_VERSION,
            "thresholds": {k: str(v) for k, v in thresholds.items()},
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_manifest(path: Path) -> tuple[dict, bytes]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise PanelInputError(f"cannot read manifest {path}: {exc.strerror or exc}") from exc
    try:
        manifest = json.loads(raw.decode("utf-8-sig"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError) as exc:
        raise PanelInputError(f"manifest {path} is not valid JSON: {exc}") from exc
    if not isinstance(manifest, dict):
        raise PanelInputError(f"manifest {path} must contain a JSON object")
    return manifest, raw


def run_check(
    manifest_path: Path,
    *,
    min_coverage: float = 0.98,
    max_examples: int = 20,
    min_delisting_period_days: int = 730,
    min_security_coverage: float = 0.95,
    min_turnover_period_days: int = 365,
    min_annual_turnover: float = 0.01,
    max_missing_sessions_per_security: int = 2,
    stop_tolerance_sessions: int = 2,
    max_tail_gap_securities: int = 2,
    generated_at: str | None = None,
) -> dict:
    """Run every structural check and return the report dict.

    Raises PanelInputError for unusable input; only the CLI maps errors to exit codes.
    """
    manifest_path = Path(manifest_path)
    manifest, raw = load_manifest(manifest_path)
    findings = FindingSet()
    panel = load_panel(manifest, manifest_path, raw, findings)
    opts = checks.Options(
        min_coverage,
        min_delisting_period_days,
        min_security_coverage,
        min_turnover_period_days,
        min_annual_turnover,
        max_missing_sessions_per_security,
        stop_tolerance_sessions,
        max_tail_gap_securities,
    )
    return check_loaded_panel(panel, findings, opts, max_examples, generated_at)


def check_loaded_panel(
    panel: Panel,
    findings: FindingSet,
    opts: checks.Options,
    max_examples: int = 20,
    generated_at: str | None = None,
) -> dict:
    """Run the gate on the same in-memory rows used for any subsequent comparison."""
    manifest = panel.manifest
    thresholds = opts.as_thresholds(max_examples)
    inputs = _inputs_block(panel)
    outcome = _run_checks(panel, findings, opts)
    listed = findings.as_list(max_examples)
    gate_flags = sorted(findings.gate_flags)
    status = _status(listed)
    generated_by = {
        "tool": "check_research_panel.py",
        "contract": "research_panel",
        "contract_version": SCHEMA_VERSION,
    }
    if generated_at:
        generated_by["generated_at"] = generated_at
    return {
        "schema": REPORT_SCHEMA,
        "schema_version": REPORT_VERSION,
        "generated_by": generated_by,
        "status": status,
        "blocking_reasons": [
            f"{f['code']}: {f['message']} (count={f['count']})"
            for f in listed
            if f["severity"] == "blocking"
        ],
        "inputs": inputs,
        "checker_version": CHECKER_VERSION,
        "gate_flags": gate_flags,
        "check_hash": compute_check_hash(inputs["input_hash"], thresholds, gate_flags),
        "declarations": copy.deepcopy(manifest),
        "structural_checks": {
            "findings": listed,
            "coverage_by_date": outcome["coverage"],
            "checks_skipped": outcome["skipped"],
            "summary": outcome["summary"],
        },
        "provider_verification": {
            "performed": False,
            "note": "Structural checks only. Nothing here verifies the provider's data.",
            "not_checked": list(NOT_CHECKED),
        },
        "thresholds": thresholds,
    }


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _md_findings(findings: list[dict]) -> list[str]:
    if not findings:
        return ["No findings.", ""]
    lines = ["| Severity | Code | Count | Message |", "|---|---|---|---|"]
    for f in findings:
        lines.append(f"| {f['severity']} | `{f['code']}` | {f['count']} | {f['message']} |")
    lines.append("")
    for f in findings:
        if f["severity"] == "info" or not f["examples"]:
            continue
        lines.append(f"### `{f['code']}` examples (first {len(f['examples'])} of {f['count']})")
        lines.extend(
            f"- `{json.dumps(e, sort_keys=True, ensure_ascii=False)}`" for e in f["examples"]
        )
        lines.append("")
    return lines


def _md_coverage(rows: list[dict], limit: int) -> list[str]:
    if not rows:
        return ["Coverage table unavailable.", ""]
    ratios = [r["ratio"] for r in rows if r["ratio"] is not None]
    lowest = min(ratios) if ratios else None
    imperfect = [r for r in rows if r["ratio"] != 1.0 or r["unexpected"]]
    lines = [f"Sessions: {len(rows)}; lowest coverage ratio: {lowest}.", ""]
    if imperfect:
        lines += [
            "| Date | Expected | Observed | Missing | Unexpected | Ratio |",
            "|---|---|---|---|---|---|",
        ]
        for r in imperfect[:limit]:
            lines.append(
                f"| {r['date']} | {r['expected']} | {r['observed']} | {r['missing']} | "
                f"{r['unexpected']} | {r['ratio']} |"
            )
        if len(imperfect) > limit:
            lines.append(
                f"\n(first {limit} of {len(imperfect)} sessions with gaps; full table in the JSON report)"
            )
    else:
        lines.append("Every session is fully covered with no unexpected names.")
    lines.append("")
    return lines


def render_markdown(report: dict) -> str:
    decl = report["declarations"]
    universe = (
        decl.get("universe", {}).get("name", "unknown")
        if isinstance(decl.get("universe"), dict)
        else "unknown"
    )
    sc = report["structural_checks"]
    lines = [
        f"# Research Panel Check: {universe}",
        "",
        f"- Status: **{report['status']}**",
        f"- Contract: research_panel {report['generated_by']['contract_version']}; "
        f"report schema {report['schema']} {report['schema_version']}",
        f"- Input hash: `{report['inputs']['input_hash']}`",
        "",
        "## Blocking reasons",
        "",
    ]
    lines += [f"- {r}" for r in report["blocking_reasons"]] or ["None."]
    lines += ["", "## Inputs", "", "| Role | Path | Rows | SHA-256 |", "|---|---|---|---|"]
    for role, info in report["inputs"]["files"].items():
        lines.append(f"| {role} | {info['path']} | {info['rows']} | `{info['sha256']}` |")
    lines += ["", "## Structural findings", ""]
    lines += _md_findings(sc["findings"])
    lines += ["## Coverage by date", ""]
    lines += _md_coverage(sc["coverage_by_date"], report["thresholds"]["max_examples"])
    if sc["checks_skipped"]:
        lines += ["## Checks skipped", ""]
        lines += [f"- `{s['check']}`: {s['reason']}" for s in sc["checks_skipped"]]
        lines.append("")
    lines += [
        "## Provider verification",
        "",
        "Provider verification was **not performed**. Structural checks cannot prove:",
        "",
    ]
    lines += [f"- {item}" for item in report["provider_verification"]["not_checked"]]
    lines += ["", "## Thresholds", ""]
    lines += [f"- {k}: {v}" for k, v in report["thresholds"].items()]
    lines += [
        "",
        "This report never concludes that a strategy has no edge. "
        "INSUFFICIENT_DATA means the inputs cannot support an evaluation.",
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _coverage_arg(text: str) -> float:
    try:
        value = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from exc
    if not 0 < value <= 1:
        raise argparse.ArgumentTypeError("must be greater than 0 and at most 1")
    return value


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from exc
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def _nonneg_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from exc
    if value < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return value


def _nonneg_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from exc
    if not value >= 0 or value == float("inf"):
        raise argparse.ArgumentTypeError("must be a finite number, 0 or more")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Structural check of a point-in-time equity research panel (contract research_panel 1.0)."
    )
    parser.add_argument(
        "--manifest", required=True, help="Path to the research panel manifest JSON"
    )
    parser.add_argument(
        "--output-dir", default="reports/", help="Directory for report files (default: reports/)"
    )
    parser.add_argument(
        "--min-coverage",
        type=_coverage_arg,
        default=0.98,
        help="Minimum per-session coverage ratio before blocking (default: 0.98)",
    )
    parser.add_argument(
        "--max-examples",
        type=_positive_int,
        default=20,
        help="Maximum examples kept per finding (default: 20)",
    )
    parser.add_argument(
        "--min-delisting-period-days",
        type=_positive_int,
        default=730,
        help="Period length above which zero delistings is flagged (default: 730)",
    )
    parser.add_argument(
        "--min-security-coverage",
        type=_coverage_arg,
        default=0.95,
        help="Minimum per-security coverage over its member sessions before blocking (default: 0.95)",
    )
    parser.add_argument(
        "--min-turnover-period-days",
        type=_positive_int,
        default=365,
        help="Period length above which a roster with no entries, exits or delistings is "
        "flagged as static (default: 365)",
    )
    parser.add_argument(
        "--min-annual-turnover",
        type=_nonneg_float,
        default=0.01,
        help="Required roster events per member per year on a long period (default: 0.01)",
    )
    parser.add_argument(
        "--max-missing-sessions-per-security",
        type=_nonneg_int,
        default=2,
        help="A member below --min-security-coverage blocks only when it misses more "
        "sessions than this, so short trading halts pass (default: 2)",
    )
    parser.add_argument(
        "--stop-tolerance-sessions",
        type=_nonneg_int,
        default=2,
        help="Sessions a last bar may precede the expected end before the stop check "
        "blocks (default: 2)",
    )
    parser.add_argument(
        "--max-tail-gap-securities",
        type=_nonneg_int,
        default=2,
        help="Securities whose bars stop within the stop tolerance at the period end before "
        "the tail gap blocks as a cluster (default: 2)",
    )
    parser.add_argument(
        "--generated-at",
        default=None,
        help="Optional timestamp echoed in the report; omitted by default for determinism",
    )
    return parser


def _report_stem(report: dict) -> str:
    decl = report["declarations"]
    universe = decl.get("universe") if isinstance(decl.get("universe"), dict) else {}
    period = decl.get("period") if isinstance(decl.get("period"), dict) else {}
    end = period.get("end") if isinstance(period.get("end"), str) else "unknown"
    name, tag = safe_name(universe.get("name")), report["check_hash"][:12]
    return f"research_panel_check_{name}_{safe_name(end)}_{tag}"


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2
    try:
        report = run_check(
            Path(args.manifest),
            min_coverage=args.min_coverage,
            max_examples=args.max_examples,
            min_delisting_period_days=args.min_delisting_period_days,
            min_security_coverage=args.min_security_coverage,
            min_turnover_period_days=args.min_turnover_period_days,
            min_annual_turnover=args.min_annual_turnover,
            max_missing_sessions_per_security=args.max_missing_sessions_per_security,
            stop_tolerance_sessions=args.stop_tolerance_sessions,
            max_tail_gap_securities=args.max_tail_gap_securities,
            generated_at=args.generated_at,
        )
        out_dir = Path(args.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = _report_stem(report)
        (out_dir / f"{stem}.json").write_text(dumps_report(report), encoding="utf-8")
        (out_dir / f"{stem}.md").write_text(render_markdown(report), encoding="utf-8")
    except (PanelInputError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # exit 1 is reserved for INSUFFICIENT_DATA
        print(f"Error: unexpected failure: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(f"status: {report['status']}")
    for reason in report["blocking_reasons"]:
        print(f"  blocking: {reason}")
    print(f"input_hash: {report['inputs']['input_hash']}")
    print(f"check_hash: {report['check_hash']}")
    if report["gate_flags"]:
        print(f"gate_flags: {', '.join(report['gate_flags'])}")
    print(f"report: {out_dir / (stem + '.json')}")
    return 1 if report["status"] == "INSUFFICIENT_DATA" else 0


if __name__ == "__main__":
    sys.exit(main())
