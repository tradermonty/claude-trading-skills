#!/usr/bin/env python3
"""Collect deterministic dual-axis auto scores for every catalog skill.

The report is uploaded as a CI artifact and consumed by the quality dashboard
refresh. Only the deterministic auto axis is measured; LLM reviews stay local.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

REVIEWER_RELATIVE = Path("skills/dual-axis-skill-reviewer/scripts/run_dual_axis_review.py")
REPORT_SCHEMA_VERSION = 1
DUAL_AXIS_METHOD = "dual_axis_auto_skip_tests"
REVIEWER_MODULE_NAME = "dual_axis_reviewer_collector"


def _load_reviewer(project_root: Path) -> Any:
    path = project_root / REVIEWER_RELATIVE
    if not path.is_file():
        raise ValueError(f"reviewer script not found: {path}")
    spec = importlib.util.spec_from_file_location(REVIEWER_MODULE_NAME, path)
    if spec is None or spec.loader is None:
        raise ValueError("cannot load dual-axis reviewer")
    module = importlib.util.module_from_spec(spec)
    sys.modules[REVIEWER_MODULE_NAME] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(REVIEWER_MODULE_NAME, None)
        raise
    return module


def _catalog_ids(project_root: Path) -> set[str]:
    path = project_root / "skills-index.yaml"
    if not path.is_file():
        raise ValueError(f"catalog not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    skills = data.get("skills") if isinstance(data, dict) else None
    if not isinstance(skills, list):
        raise ValueError("skills-index.yaml has no skills list")
    ids: set[str] = set()
    for row in skills:
        skill_id = row.get("id") if isinstance(row, dict) else None
        if not isinstance(skill_id, str) or not skill_id or skill_id in ids:
            raise ValueError("skills-index.yaml has an invalid or duplicate skill id")
        ids.add(skill_id)
    return ids


def _commit(project_root: Path) -> str | None:
    git = shutil.which("git")
    if not git or not os.path.isabs(git):
        return None
    try:
        result = subprocess.run(
            [git, "rev-parse", "HEAD"],
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    commit = result.stdout.strip()
    return commit if result.returncode == 0 and len(commit) == 40 else None


def collect_scores(project_root: Path, *, reviewer: Any | None = None) -> list[dict[str, Any]]:
    root = project_root.resolve()
    reviewer = reviewer or _load_reviewer(root)
    catalog_ids = _catalog_ids(root)
    skill_files = sorted((root / "skills").glob("*/SKILL.md"))
    if not skill_files:
        raise ValueError("no skills found at skills/*/SKILL.md")
    directory_ids = {path.parent.name for path in skill_files}
    if directory_ids != catalog_ids:
        missing = sorted(catalog_ids - directory_ids)
        extra = sorted(directory_ids - catalog_ids)
        raise ValueError(
            f"skills directory and skills-index.yaml disagree (missing={missing}, extra={extra})"
        )
    rows: list[dict[str, Any]] = []
    for skill_file in skill_files:
        skill_id = skill_file.parent.name
        report = reviewer.score_skill(
            project_root=root, skill_file=skill_file.resolve(), skip_tests=True
        )
        if not isinstance(report, dict):
            raise ValueError(f"reviewer returned no report for {skill_id}")
        returned_id = report.get("skill_name")
        if returned_id != skill_id:
            raise ValueError(f"reviewer returned {returned_id!r} for directory {skill_id!r}")
        score = report.get("score")
        if isinstance(score, bool) or not isinstance(score, int) or not 0 <= score <= 100:
            raise ValueError(f"invalid score for {skill_id}: {score!r}")
        rows.append({"id": skill_id, "score": score})
    return sorted(rows, key=lambda row: row["id"])


def build_report(
    project_root: Path,
    *,
    generated_at: str | None = None,
    reviewer: Any | None = None,
) -> dict[str, Any]:
    root = project_root.resolve()
    timestamp = generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "generated_at": timestamp,
        "commit": _commit(root),
        "method": DUAL_AXIS_METHOD,
        "scores": collect_scores(root, reviewer=reviewer),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Collect deterministic dual-axis auto scores for every skill."
    )
    parser.add_argument("--project-root", default=".")
    parser.add_argument(
        "--output",
        default="reports/dual-axis-score-report.json",
        help="Report path; relative paths resolve from --project-root.",
    )
    parser.add_argument(
        "--require-commit",
        action="store_true",
        help="Fail when the repository commit cannot be resolved.",
    )
    args = parser.parse_args(argv)
    root = Path(args.project_root).resolve()
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    try:
        report = build_report(root)
        if args.require_commit and report["commit"] is None:
            raise ValueError("repository commit is required but could not be resolved")
        output.parent.mkdir(parents=True, exist_ok=True)
        temp = output.with_suffix(output.suffix + ".tmp")
        temp.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temp, output)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"wrote: {output} ({len(report['scores'])} skills)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
