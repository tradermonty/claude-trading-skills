#!/usr/bin/env python3
"""Audit a completed backtest from a local manifest (issue #1066).

Reads a ``trading_strategy_audit_manifest`` (JSON) and the daily CSV artifacts it
declares, recomputes metrics, runs the A1-A10 checks that this version implements,
and writes ``audit.json``, ``audit.md`` and ``audit.html``. It never executes
submitted code, never uses the network and never authorizes trading.

Usage:
    python3 audit.py --manifest path/to/manifest.json --output-dir reports/

Exit codes: 0 report written (any disposition), 1 output not writable or internal
error, 2 usage error or unusable manifest.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from auditor_io import ManifestError
from auditor_pipeline import run_audit
from auditor_redact import redact_report
from auditor_render import render_html, render_markdown

OUT_PREFIX = "trading_strategy_audit_"


def _round_floats(obj):
    if isinstance(obj, float):
        return round(obj, 10)
    if isinstance(obj, dict):
        return {k: _round_floats(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_round_floats(v) for v in obj]
    return obj


def build_outputs(manifest_path, generated_at=None):
    """Return (json_text, md_text, html_text, dirname) for a manifest."""
    report = run_audit(manifest_path, generated_at)
    clean, count = redact_report(_round_floats(report))
    clean["redactions"] = count
    text = json.dumps(clean, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
    parsed = json.loads(text)
    dirname = OUT_PREFIX + report["manifest"]["sha256"][:12]
    return text, render_markdown(parsed), render_html(parsed), dirname


def write_outputs(output_dir, dirname, texts):
    """Write the three files through temporary files, then replace them one by one.

    Every file is fully written before the first replace, so a write error leaves the old
    report untouched. The three replaces are not one atomic step: a crash between them can
    leave a mix of old and new files in the folder, so rerun the audit if that happens.
    """
    target = os.path.join(output_dir, dirname)
    os.makedirs(target, exist_ok=True)
    names = ("audit.json", "audit.md", "audit.html")
    temps = []
    try:
        for name, text in zip(names, texts):
            tmp = os.path.join(target, f".{name}.tmp")
            temps.append(tmp)
            with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        for name, tmp in zip(names, temps):
            os.replace(tmp, os.path.join(target, name))
    except OSError:
        for tmp in temps:
            if os.path.exists(tmp):
                os.unlink(tmp)
        try:
            os.rmdir(target)
        except OSError:
            pass
        raise
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description="Audit a completed backtest from a manifest.")
    parser.add_argument("--manifest", required=True, help="path to the audit manifest JSON")
    parser.add_argument("--output-dir", default="reports/", help="directory for the report folder")
    parser.add_argument(
        "--generated-at", default=None, help="optional timestamp echoed in the report"
    )
    args = parser.parse_args(argv)
    try:
        json_text, md_text, html_text, dirname = build_outputs(args.manifest, args.generated_at)
    except ManifestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # unexpected internal error
        print(f"error: internal failure ({type(exc).__name__})", file=sys.stderr)
        return 1
    try:
        target = write_outputs(args.output_dir, dirname, (json_text, md_text, html_text))
    except OSError as exc:
        print(f"error: cannot write output ({type(exc).__name__})", file=sys.stderr)
        return 1
    disposition = json.loads(json_text)["disposition"]
    print(f"disposition: {disposition}")
    print(f"report: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
