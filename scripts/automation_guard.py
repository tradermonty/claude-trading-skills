"""Safety rails shared by the unattended skill jobs.

Used by run_skill_generation_pipeline.py and run_skill_improvement_loop.py:

- `staged_diff_problems()` runs just before `git commit`. The job fails if the
  staged diff touches anything outside skills/**, docs/** or skills-index.yaml
  (the generation pipeline's own testpaths line in pyproject.toml is the one
  exception), or if added lines bring in subprocess, exec/eval, pip install or a
  network host that appears nowhere in the repository at HEAD.
- `disabled()` is the kill switch: SKILL_LOOP_DISABLED=1 stops every launcher.
- `spend_cap_problem()` refuses a run whose worst-case Claude spend (the sum of
  the per-call --max-budget-usd caps it may use) exceeds SKILL_LOOP_MAX_SPEND_USD.

The jobs may open pull requests but never merge them; a human approves.
"""

from __future__ import annotations

import math
import os
import re
import subprocess
from pathlib import Path
from typing import Callable

KILL_SWITCH_ENV = "SKILL_LOOP_DISABLED"
SPEND_CAP_ENV = "SKILL_LOOP_MAX_SPEND_USD"
DEFAULT_SPEND_CAP_USD = 40.0  # above the improvement loop's default worst case ($32)

ALLOWED_PREFIXES = ("skills/", "docs/")
ALLOWED_FILES = {"skills-index.yaml"}
# The only pyproject.toml change allowed: register_testpaths() adding one line.
TESTPATHS_LINE = re.compile(r'    "skills/[a-z0-9][a-z0-9-]*/scripts/tests",')
RISKY_PATTERNS = (
    (re.compile(r"\bsubprocess\b"), "subprocess"),
    (re.compile(r"\b(?:exec|eval)\s*\("), "exec/eval"),
    (re.compile(r"\bpip3?\s+install\b"), "pip install"),
)
URL_HOST = re.compile(r"https?://([A-Za-z0-9.-]+)")


def disabled() -> bool:
    return os.environ.get(KILL_SWITCH_ENV, "").strip() == "1"


def spend_cap_problem(worst_case_usd: float) -> str | None:
    """Return why the run must not start, or None when it fits under the cap."""
    raw = os.environ.get(SPEND_CAP_ENV, "").strip()
    try:
        cap = float(raw) if raw else DEFAULT_SPEND_CAP_USD
    except ValueError:
        return f"{SPEND_CAP_ENV}={raw!r} is not a number"
    if not math.isfinite(cap) or cap < 0:
        return f"{SPEND_CAP_ENV}={raw!r} must be a non-negative number"
    if worst_case_usd > cap + 1e-9:
        return (
            f"worst-case Claude spend ${worst_case_usd:.2f} exceeds "
            f"{SPEND_CAP_ENV}=${cap:.2f}; raise the cap or lower the per-call budgets"
        )
    return None


def _split_files(diff_text: str) -> dict[str, tuple[list[str], list[str]]]:
    """Map each path in a `git diff --no-renames` to (added, removed) lines."""
    files: dict[str, tuple[list[str], list[str]]] = {}
    current: tuple[list[str], list[str]] | None = None
    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            path = line.rsplit(" b/", 1)[-1]
            current = files.setdefault(path, ([], []))
        elif current is None or line.startswith(("+++ ", "--- ")):
            continue
        elif line.startswith("+"):
            current[0].append(line[1:])
        elif line.startswith("-"):
            current[1].append(line[1:])
    return files


def diff_problems(diff_text: str, host_is_known: Callable[[str], bool]) -> list[str]:
    problems: list[str] = []
    for path, (added, removed) in _split_files(diff_text).items():
        if path == "pyproject.toml":
            if removed or not all(TESTPATHS_LINE.fullmatch(line) for line in added):
                problems.append("pyproject.toml: only a skills testpaths line may be added")
            continue
        if not (path.startswith(ALLOWED_PREFIXES) or path in ALLOWED_FILES):
            problems.append(f"{path}: outside skills/**, docs/** and skills-index.yaml")
            continue
        for line in added:
            for pattern, label in RISKY_PATTERNS:
                if pattern.search(line):
                    problems.append(f"{path}: adds {label}: {line.strip()[:120]}")
            for host in URL_HOST.findall(line):
                if not host_is_known(host.lower()):
                    problems.append(f"{path}: adds new network host {host}")
    return problems


def _git_host_known(project_root: Path) -> Callable[[str], bool]:
    def known(host: str) -> bool:
        result = subprocess.run(
            ["git", "grep", "-q", "-i", "-F", "-e", host, "HEAD", "--"],
            cwd=project_root,
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode == 0  # 1 = not found; anything else fails closed

    return known


def staged_diff_problems(project_root: Path) -> list[str]:
    """Problems in the staged diff; an unreadable diff is itself a problem."""
    result = subprocess.run(
        ["git", "diff", "--cached", "--no-renames", "--no-color", "--no-ext-diff", "-U0"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return [f"git diff --cached failed: {(result.stderr or '').strip()[:200]}"]
    return diff_problems(result.stdout or "", _git_host_known(project_root))
