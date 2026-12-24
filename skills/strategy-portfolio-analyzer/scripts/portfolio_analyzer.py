#!/usr/bin/env python3
"""Compare explicit, fully funded, long-only allocations of one capital across strategies.

Offline and standard-library only. Reads a ``strategy_portfolio_analysis_manifest`` (JSON) and the
dated net series it declares, and writes deterministic JSON, Markdown and CSV files.

Usage:
    python3 portfolio_analyzer.py validate --manifest path/to/manifest.json
    python3 portfolio_analyzer.py analyze --manifest path/to/manifest.json --output-dir reports/
    python3 portfolio_analyzer.py export-auditor --manifest path/to/manifest.json --scenario ID

Descriptive estimates only: no uncertainty test, no research disposition, no trade instruction.
Exit codes: 0 success, 1 output not writable, reconciliation failure or internal error, 2 usage
error or rejected input. The auditor A10 pair export ships here; the journal export
arrives in a follow-up change.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import sys
import tempfile

import spa_check as C
import spa_engine as E
import spa_export_auditor as XA
import spa_manifest as M
import spa_report as R

OUT_PREFIX = "strategy_portfolio_analysis_"
XA_PREFIX = "strategy_portfolio_auditor_export_"
AUDIT_TRAIL_AUTO_MAX_CELLS = 2_000_000
PRIVACY_NOTE = (
    "Raw look-through holdings of the snapshots used for the overlap analysis. This file is "
    "private working data; do not publish it."
)


def _valid_timestamp(text):
    """True for an ISO-8601 date or date-time of at most 64 characters (a trailing Z is allowed)."""
    if not C.text_ok(text, 64) or not text:
        return False
    try:
        datetime.datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
    except ValueError:
        return False
    return True


def _usage_error(message):
    print(f"error: {message}", file=sys.stderr)
    return 2


def _check_args(args):
    """Reject string arguments that cannot be printed or stored as UTF-8. Returns an error or None."""
    for name in ("manifest", "output_dir", "generated_at", "scenario", "audit_run_id"):
        value = getattr(args, name, None)
        if value is not None and not C.text_ok(value, 4096):
            return f"--{name.replace('_', '-')} is not valid text"
    stamp = getattr(args, "generated_at", None)
    if stamp is not None and not _valid_timestamp(stamp):
        return "--generated-at must be an ISO-8601 date or timestamp"
    return None


def _resolve_trail(mode, model):
    if mode in ("always", "never"):
        return mode
    cells = len(model.scenarios) * len(model.dates) * len(model.sleeve_ids)
    return "always" if cells <= AUDIT_TRAIL_AUTO_MAX_CELLS else "skipped"


def _replace_dir(staging, final):
    """Move the staged folder into place; an existing folder is swapped out and then removed."""
    old = None
    if os.path.lexists(final):
        old = final + ".old-" + str(os.getpid())
        os.rename(final, old)
    try:
        os.rename(staging, final)
    except OSError:
        if old is not None:
            os.rename(old, final)
        raise
    if old is not None:
        shutil.rmtree(old, ignore_errors=True)


def _write_tree(root, files):
    for rel, data in files.items():
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)


def write_outputs(output_dir, dirname, files):
    """Write every file into a staging folder, then rename it. Returns the final folder."""
    os.makedirs(output_dir, exist_ok=True)
    staging = tempfile.mkdtemp(prefix=".spa_staging_", dir=output_dir)
    final = os.path.join(output_dir, dirname)
    try:
        _write_tree(staging, files)
        _replace_dir(staging, final)
    except OSError:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return final


def _print_errors(errors):
    for e in errors:
        print("error: {} {} {}".format(e["code"], e["path"], e["detail"]), file=sys.stderr)


def _holdings_detail(analysis):
    detail = {"note": PRIVACY_NOTE, "snapshots": {}}
    for sid, snap in sorted(analysis.selected.items()):
        if snap["weights"] is not None:
            detail["snapshots"][sid] = {"as_of": snap["as_of"], "weights": snap["weights"]}
    return (json.dumps(detail, sort_keys=True, indent=2) + "\n").encode("utf-8")


def cmd_validate(args):
    model, errors = M.load(args.manifest)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 2
    print(json.dumps({"ok": True}))
    return 0


def cmd_analyze(args):
    model, errors = M.load(args.manifest)
    if errors:
        _print_errors(errors)
        return 2
    trail = _resolve_trail(args.audit_trail, model)
    try:
        analysis = R.build_analysis(model, trail, args.generated_at)
    except E.ReconciliationError as exc:
        print(f"error: reconciliation_failed ({exc})", file=sys.stderr)
        return 1
    files = dict(analysis.files)
    if args.holdings_detail:
        files["holdings_detail.json"] = _holdings_detail(analysis)
    dirname = OUT_PREFIX + model.manifest_sha256[:12]
    try:
        final = write_outputs(args.output_dir, dirname, files)
    except OSError as exc:
        print(f"error: cannot write output ({type(exc).__name__})", file=sys.stderr)
        return 1
    print(final)
    return 0


def cmd_export_auditor(args):
    model, errors = M.load(args.manifest)
    if errors:
        _print_errors(errors)
        return 2
    try:
        analysis = R.build_analysis(model, "never", None)
    except E.ReconciliationError as exc:
        print(f"error: reconciliation_failed ({exc})", file=sys.stderr)
        return 1
    try:
        files, summary = XA.build_export(
            model,
            analysis.sims,
            args.scenario,
            audit_run_id=args.audit_run_id,
            generated_at=args.generated_at,
            redundancy_pairs=analysis.report["redundancy"]["returns"]["pairs"],
        )
    except XA.ExportError as exc:
        print(f"error: {exc.code} {exc.detail}", file=sys.stderr)
        return 2
    for caveat in summary["caveats"]:
        print(f"note: {caveat}", file=sys.stderr)
    dirname = f"{XA_PREFIX}{model.manifest_sha256[:12]}_{args.scenario}"
    if args.audit_run_id is not None:
        dirname += "_r" + hashlib.sha256(args.audit_run_id.encode("utf-8")).hexdigest()[:8]
    try:
        final = write_outputs(args.output_dir, dirname, files)
    except OSError as exc:
        print(f"error: cannot write output ({type(exc).__name__})", file=sys.stderr)
        return 1
    print(final)
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        description="Compare funded multi-strategy allocations from a local manifest."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    val = sub.add_parser("validate", help="validate a manifest and its series files")
    val.add_argument("--manifest", required=True, help="path to the manifest JSON")
    ana = sub.add_parser("analyze", help="analyze every scenario and write the report folder")
    ana.add_argument("--manifest", required=True, help="path to the manifest JSON")
    ana.add_argument("--output-dir", default="reports/", help="directory for the report folder")
    ana.add_argument(
        "--generated-at", default=None, help="optional ISO-8601 timestamp echoed in the report"
    )
    ana.add_argument(
        "--holdings-detail",
        action="store_true",
        help="also write holdings_detail.json (private raw snapshot weights)",
    )
    ana.add_argument(
        "--audit-trail",
        choices=("auto", "always", "never"),
        default="auto",
        help="weight and turnover audit-trail files (auto skips very large analyses)",
    )
    exp = sub.add_parser(
        "export-auditor", help="export one scenario and its parent as an A10 pair for the auditor"
    )
    exp.add_argument("--manifest", required=True, help="path to the manifest JSON")
    exp.add_argument("--scenario", required=True, help="scenario id to compare with its parent")
    exp.add_argument("--output-dir", default="reports/", help="directory for the export folder")
    exp.add_argument(
        "--generated-at", default=None, help="optional ISO-8601 timestamp echoed in the export"
    )
    exp.add_argument(
        "--audit-run-id",
        default=None,
        help="audit manifest run_id to bind into each artifact scope (optional)",
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    problem = _check_args(args)
    if problem:
        return _usage_error(problem)
    try:
        if args.command == "validate":
            return cmd_validate(args)
        if args.command == "export-auditor":
            return cmd_export_auditor(args)
        return cmd_analyze(args)
    except Exception as exc:  # unexpected internal error: report the type only
        print(f"error: internal failure ({type(exc).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
