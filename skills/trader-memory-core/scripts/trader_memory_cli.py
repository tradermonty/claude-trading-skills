#!/usr/bin/env python3
"""Stdlib-only launcher for the trader-memory-core CLI scripts.

Resolves a usable Python environment for ``thesis_store.py`` /
``thesis_ingest.py`` / ``thesis_review.py`` so the CLI works unattended
under environments that don't have the repo's ``jsonschema`` available
to the plain ``python3`` interpreter (e.g. Hermes cron from a profile cwd).

Resolution order:

1. Repo root = ``$CLAUDE_TRADING_SKILLS_REPO`` if set, else derived from
   ``__file__`` (this script lives at
   ``<repo>/skills/trader-memory-core/scripts/trader_memory_cli.py``).
2. If the target belongs to a repository with ``pyproject.toml`` (and the
   ``skills-index.yaml`` marker for automatic detection), ``uv`` is on
   ``PATH`` and the recursion-guard env var
   ``TRADER_MEMORY_CLI_INNER`` is not ``"1"``, re-exec via
   ``uv run --project <repo-root> python <target> [args...]`` with the
   guard set, so dependencies declared in ``pyproject.toml`` (including
   ``jsonschema``) are available.
3. Otherwise (installed skill, no uv, or inside the guarded inner run): use
   the current interpreter and adjacent scripts. If ``jsonschema`` or
   ``yaml`` cannot be imported, emit actionable dependency guidance.
   An explicit repo override still selects that repository's target scripts.

The launcher is stdlib-only on purpose: it must run before the project's
dependencies are reachable.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

RECURSION_GUARD_ENV = "TRADER_MEMORY_CLI_INNER"
REPO_ENV = "CLAUDE_TRADING_SKILLS_REPO"

SUBCOMMAND_TO_SCRIPT = {
    "store": "thesis_store.py",
    "ingest": "thesis_ingest.py",
    "review": "thesis_review.py",
}


def find_repo_root() -> Path:
    env = os.environ.get(REPO_ENV)
    if env:
        return Path(env).resolve()
    # <repo>/skills/trader-memory-core/scripts/trader_memory_cli.py
    return Path(__file__).resolve().parents[3]


def _usage() -> str:
    subs = "|".join(SUBCOMMAND_TO_SCRIPT)
    return (
        f"usage: trader_memory_cli.py {{{subs}}} [args...]\n"
        f"  store  -> thesis_store.py   (e.g. store --state-dir state/theses list)\n"
        f"  ingest -> thesis_ingest.py  (register screener output as thesis)\n"
        f"  review -> thesis_review.py  (review-due / postmortem / summary)"
    )


def _missing_deps_error(missing: list[str]) -> str:
    return (
        f"trader-memory-core: required dependencies not importable: {', '.join(missing)}\n"
        f"Current Python interpreter: {sys.executable}\n"
        f"Resolution options:\n"
        f"  1. Install dependencies into this interpreter, e.g. "
        f"`python3 -m pip install jsonschema PyYAML`, or use this skill's requirements.txt.\n"
        f"  2. To use a repository environment, install uv "
        f"(https://docs.astral.sh/uv/) and set {REPO_ENV}=<repo> to a checkout "
        f"containing pyproject.toml, then re-run the launcher.\n"
        f"Do NOT skip schema validation — thesis state integrity depends on it."
    )


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(_usage(), file=sys.stderr)
        return 0 if argv and argv[0] in ("-h", "--help") else 2

    sub, *rest = argv
    target_script_name = SUBCOMMAND_TO_SCRIPT.get(sub)
    if target_script_name is None:
        print(
            f"trader_memory_cli.py: unknown subcommand {sub!r}; "
            f"expected one of: {', '.join(SUBCOMMAND_TO_SCRIPT)}\n\n{_usage()}",
            file=sys.stderr,
        )
        return 2

    repo_root = find_repo_root()
    repo_target = repo_root / "skills" / "trader-memory-core" / "scripts" / target_script_name
    target = (
        repo_target
        if os.environ.get(REPO_ENV)
        else Path(__file__).resolve().with_name(target_script_name)
    )
    if not target.is_file():
        print(
            f"trader_memory_cli.py: target script not found at {target}\n"
            f"(repo root resolved as {repo_root}; "
            f"set {REPO_ENV} to override)",
            file=sys.stderr,
        )
        return 2

    inner = os.environ.get(RECURSION_GUARD_ENV) == "1"
    uv = shutil.which("uv") if not inner else None

    # A different project can also install this skill under its own skills/.
    # Only the explicit override may select a project without our catalog marker.
    repository = bool(os.environ.get(REPO_ENV)) or (repo_root / "skills-index.yaml").is_file()
    if (
        uv is not None
        and repository
        and target == repo_target
        and (repo_root / "pyproject.toml").is_file()
    ):
        env = os.environ.copy()
        env[RECURSION_GUARD_ENV] = "1"
        # Keep the child CLI's Unicode status/report output usable on
        # Windows, where a non-console pipe may otherwise select a legacy
        # ``charmap`` encoding for stdout/stderr.
        env["PYTHONIOENCODING"] = "utf-8"
        cmd = [uv, "run", "--project", str(repo_root), "python", str(target), *rest]
        return subprocess.call(cmd, env=env)

    # Installed skill, no uv or guarded inner run: keep this interpreter.
    missing = []
    for name, label in (("jsonschema", "jsonschema"), ("yaml", "PyYAML (yaml)")):
        try:
            __import__(name)
        except ImportError:
            missing.append(label)
    if missing:
        print(_missing_deps_error(missing), file=sys.stderr)
        return 3

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.call([sys.executable, str(target), *rest], env=env)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
