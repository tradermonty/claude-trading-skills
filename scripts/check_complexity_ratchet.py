#!/usr/bin/env python3
"""Enforce a McCabe complexity ratchet across production Python files (issue #925).

Runs Ruff's ``C901`` rule with ``max-complexity = 20`` across ``skills/`` and
``scripts/`` (excluding ``**/tests/**``) and compares findings against
``config/complexity-baseline.json``.

Ratchet contract:
- Any unbaselined function above ``max_complexity`` fails.
- Any baselined function whose complexity increased fails.
- When a function is refactored (lowered complexity or dropped below the
  limit), its baseline entry must be lowered or removed so the baseline can
  only shrink.

Exit codes: 0 when matching the baseline cleanly, 1 on violations or invalid baseline.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASELINE = ROOT / "config" / "complexity-baseline.json"
DEFAULT_MAX_COMPLEXITY = 20
SCAN_TARGETS = ("skills", "scripts")
_RUFF_MSG_RE = re.compile(r"^`([^`]+)` is too complex \((\d+) > (\d+)\)$")


@dataclass(frozen=True)
class Finding:
    path: str
    function: str
    complexity: int
    line: int


def _ruff_cmd() -> list[str]:
    ruff_bin = shutil.which("ruff")
    return [ruff_bin] if ruff_bin else [sys.executable, "-m", "ruff"]


def _parse_finding(item: dict, root: Path) -> Finding:
    raw_path = Path(item["filename"])
    rel_path = (
        raw_path.resolve().relative_to(root).as_posix()
        if raw_path.is_absolute()
        else raw_path.as_posix()
    )
    match = _RUFF_MSG_RE.match(item.get("message", ""))
    if not match:
        raise ValueError(f"Unexpected Ruff C901 message format: {item.get('message')!r}")
    return Finding(
        path=rel_path,
        function=match.group(1),
        complexity=int(match.group(2)),
        line=int(item["location"]["row"]),
    )


def scan_complexity(
    root: Path,
    max_complexity: int = DEFAULT_MAX_COMPLEXITY,
    targets: tuple[str, ...] = SCAN_TARGETS,
) -> list[Finding]:
    """Scan production directories under ``root`` for functions exceeding ``max_complexity``."""
    resolved_root = root.resolve()
    existing_targets = [t for t in targets if (resolved_root / t).exists()]
    if not existing_targets:
        return []
    cmd = [
        *_ruff_cmd(),
        "check",
        *existing_targets,
        "--isolated",
        "--no-cache",
        "--select",
        "C901",
        "--config",
        f"lint.mccabe.max-complexity={max_complexity}",
        "--exclude",
        "**/tests/**",
        "--output-format",
        "json",
    ]
    proc = subprocess.run(cmd, cwd=resolved_root, capture_output=True, text=True, check=False)
    if proc.returncode not in (0, 1):
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"ruff check failed with exit code {proc.returncode}: {detail}")
    raw_items = json.loads(proc.stdout or "[]")
    # Also filter out tests/ in Python because Ruff's --exclude glob can behave
    # inconsistently with explicit directory targets on Windows vs POSIX.
    findings = [
        finding
        for finding in (_parse_finding(item, resolved_root) for item in raw_items)
        if "tests" not in Path(finding.path).parts
    ]
    return sorted(findings, key=lambda f: (f.path, f.function, f.line))


def _validate_entry(entry: object, idx: int, name: str, limit: int) -> str | None:
    if not isinstance(entry, dict):
        return f"{name}: entry {idx} is not an object"
    for field in ("path", "function"):
        val = entry.get(field)
        if not isinstance(val, str) or not val.strip():
            return f"{name}: entry {idx} missing non-empty '{field}'"
    comp = entry.get("complexity")
    if isinstance(comp, bool) or not isinstance(comp, int) or comp <= limit:
        return f"{name}: entry {idx} needs integer 'complexity' > {limit}"
    return None


def load_baseline(path: Path) -> tuple[int, list[dict], list[str]]:
    """Return ``(max_complexity, entries, errors)`` from ``path``."""
    if not path.exists():
        return DEFAULT_MAX_COMPLEXITY, [], []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return DEFAULT_MAX_COMPLEXITY, [], [f"{path.name}: invalid JSON: {exc}"]
    if not isinstance(data, dict):
        return DEFAULT_MAX_COMPLEXITY, [], [f"{path.name}: expected a JSON object"]
    limit = data.get("max_complexity", DEFAULT_MAX_COMPLEXITY)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        return DEFAULT_MAX_COMPLEXITY, [], [f"{path.name}: invalid 'max_complexity'"]
    entries = data.get("entries")
    if not isinstance(entries, list):
        return limit, [], [f"{path.name}: expected an 'entries' list"]
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    valid: list[dict] = []
    for idx, entry in enumerate(entries):
        err = _validate_entry(entry, idx, path.name, limit)
        if err:
            errors.append(err)
            continue
        key = (entry["path"], entry["function"])
        if key in seen:
            errors.append(f"{path.name}: duplicate entry for {key}")
            continue
        seen.add(key)
        valid.append(entry)
    return limit, valid, errors


def _compare_findings(
    findings: list[Finding],
    expected: dict[tuple[str, str], int],
    baseline_name: str,
    limit: int,
) -> list[str]:
    problems: list[str] = []
    actual: dict[tuple[str, str], Finding] = {}
    for finding in findings:
        key = (finding.path, finding.function)
        if key not in expected:
            problems.append(
                f"{finding.path}:{finding.line}: `{finding.function}` has McCabe complexity "
                f"{finding.complexity} > {limit}; refactor it rather than adding to baseline"
            )
            continue
        actual[key] = finding

    for key, base_comp in sorted(expected.items()):
        path, function = key
        finding = actual.get(key)
        if finding is None:
            problems.append(
                f"{baseline_name}: {path} `{function}`: expected complexity {base_comp}, "
                f"now <= {limit}; remove this entry from the baseline"
            )
        elif finding.complexity > base_comp:
            problems.append(
                f"{finding.path}:{finding.line}: `{function}` complexity increased from "
                f"{base_comp} to {finding.complexity} (limit {limit})"
            )
        elif finding.complexity < base_comp:
            problems.append(
                f"{baseline_name}: {path} `{function}`: complexity decreased from "
                f"{base_comp} to {finding.complexity}; lower its baseline entry"
            )
    return problems


def run(
    root: Path,
    baseline_path: Path,
    max_complexity: int | None = None,
) -> tuple[list[str], int, int]:
    """Check ``root`` against ``baseline_path``. Return ``(problems, limit, total_findings)``."""
    limit, entries, errors = load_baseline(baseline_path)
    if errors:
        return errors, limit, 0
    if max_complexity is not None:
        limit = max_complexity
    findings = scan_complexity(root, max_complexity=limit)
    expected = {(e["path"], e["function"]): e["complexity"] for e in entries}
    problems = _compare_findings(findings, expected, baseline_path.name, limit)
    return problems, limit, len(findings)


def write_baseline(
    root: Path, baseline_path: Path, max_complexity: int = DEFAULT_MAX_COMPLEXITY
) -> int:
    """Regenerate ``baseline_path`` from current findings under ``root``."""
    findings = scan_complexity(root, max_complexity=max_complexity)
    payload = {
        "_comment": (
            "Complexity ratchet baseline for scripts/check_complexity_ratchet.py "
            f"(issue #925, max-complexity={max_complexity}). Entries may only be lowered or removed."
        ),
        "max_complexity": max_complexity,
        "entries": [
            {"path": f.path, "function": f.function, "complexity": f.complexity} for f in findings
        ],
    }
    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return len(findings)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=None)
    parser.add_argument("--max-complexity", type=int, default=None)
    parser.add_argument("--write-baseline", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    baseline = args.baseline or (root / "config" / "complexity-baseline.json")

    if args.write_baseline:
        limit = args.max_complexity or DEFAULT_MAX_COMPLEXITY
        count = write_baseline(root, baseline, max_complexity=limit)
        print(f"Wrote {count} complexity baseline entries (max-complexity={limit}) to {baseline}")
        return 0

    problems, limit, total = run(root, baseline, max_complexity=args.max_complexity)
    if problems:
        for line in problems:
            print(line, file=sys.stderr)
        print(f"{len(problems)} complexity ratchet problem(s).", file=sys.stderr)
        return 1
    print(
        f"Complexity ratchet OK (max-complexity={limit}, {total} baselined function(s) pending refactor)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
