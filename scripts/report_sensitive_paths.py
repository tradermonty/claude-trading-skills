#!/usr/bin/env python3
"""Summarize sensitive paths changed by a pull request (issue #1226).

Read-only and informational. The CI job runs this file from the base commit,
reads ``.github/CODEOWNERS`` from the base commit and gets the changed files
from the GitHub API as JSON lines. It never imports or runs pull-request code.

Only two CODEOWNERS pattern forms are supported, and anything else is rejected:
  * a root-anchored file (``/uv.lock``) or directory (``/scripts/hooks/``);
  * ``**/<glob>`` where the glob has no ``/`` and matches the basename at any depth.

An anchored file pattern matches only that exact path. GitHub would also treat
it as a directory name. No tracked path depends on that difference.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path


@dataclass(frozen=True)
class Rule:
    pattern: str
    owners: tuple[str, ...]


def _supported(pattern: str) -> bool:
    if any(ch in pattern for ch in "![]\\?"):
        return False
    if pattern.startswith("**/"):
        glob = pattern[3:]
        return bool(glob) and "/" not in glob and "**" not in glob
    return pattern.startswith("/") and len(pattern) > 1 and "*" not in pattern


def parse_codeowners(text: str) -> list[Rule]:
    rules = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        pattern, *owners = line.split()
        if not _supported(pattern):
            raise ValueError(f"line {number}: unsupported pattern {pattern!r}")
        if not owners or not all(owner.startswith("@") for owner in owners):
            raise ValueError(f"line {number}: unsupported owner list for {pattern!r}")
        rules.append(Rule(pattern, tuple(owners)))
    return rules


def matches(rule: Rule, path: str) -> bool:
    if rule.pattern.startswith("**/"):
        return fnmatchcase(path.rsplit("/", 1)[-1], rule.pattern[3:])
    anchored = rule.pattern[1:]
    if anchored.endswith("/"):
        return path.startswith(anchored)
    return path == anchored


def _first_match(path: str | None, rules: list[Rule]) -> Rule | None:
    if not isinstance(path, str) or not path:
        return None
    return next((rule for rule in rules if matches(rule, path)), None)


def classify(files: list[dict], rules: list[Rule]) -> list[dict[str, str]]:
    rows = []
    for item in files:
        new, old = item.get("filename"), item.get("previous_filename")
        rule = _first_match(new, rules) or _first_match(old, rules)
        if rule is None:
            continue
        path = f"{old} -> {new}" if old and old != new else str(new)
        rows.append({"status": str(item.get("status")), "path": path, "pattern": rule.pattern})
    return rows


def _code(value: str) -> str:
    cleaned = "".join("?" if ord(ch) < 32 or ord(ch) == 127 else ch for ch in value)
    return "`" + cleaned.replace("`", "'").replace("|", "\\|") + "`"


def render(rows: list[dict[str, str]]) -> str:
    lines = ["## Sensitive paths", ""]
    if not rows:
        return "\n".join([*lines, "No sensitive paths changed.", ""])
    lines += [
        f"{len(rows)} changed path(s) match `.github/CODEOWNERS`. Review them before merging.",
        "",
        "| Status | Path | Pattern |",
        "| --- | --- | --- |",
    ]
    for row in rows:
        lines.append(f"| {_code(row['status'])} | {_code(row['path'])} | {_code(row['pattern'])} |")
    return "\n".join([*lines, ""])


def _read_files(path: Path) -> list[dict]:
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            if not isinstance(item, dict):
                raise ValueError("each --files line must be a JSON object")
            items.append(item)
    return items


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--codeowners", type=Path, required=True)
    parser.add_argument("--files", type=Path, required=True, help="JSON lines from pulls/files")
    parser.add_argument(
        "--snapshot",
        nargs=4,
        metavar=("BASE_SHA", "HEAD_SHA", "BEFORE", "AFTER"),
        help="Verify PR metadata before and after pagination against the event",
    )
    args = parser.parse_args(argv)
    try:
        rules = parse_codeowners(args.codeowners.read_text(encoding="utf-8"))
        files = _read_files(args.files)
        if args.snapshot:
            base, head, before, after = args.snapshot
            expected = {"base": base, "head": head, "count": len(files)}
            snapshots = [json.loads(Path(p).read_text(encoding="utf-8")) for p in (before, after)]
            names = {f["filename"] for f in files if isinstance(f.get("filename"), str)}
            if snapshots != [expected, expected] or len(names - {""}) != len(files):
                print("## Sensitive paths\n")
                print(
                    "**Review incomplete.** PR revision or file count mismatch. "
                    "Check the full diff manually."
                )
                return 0
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(render(classify(files, rules)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
