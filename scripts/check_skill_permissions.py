#!/usr/bin/env python3
"""Fail if a skill's scripts use network hosts or env vars not declared in its SKILL.md.

Declare per skill, in SKILL.md front matter:
  permissions:
    network: [financialmodelingprep.com]
    env: [FMP_API_KEY]

Skills with no ``permissions`` block are reported as undeclared; use --strict to fail on them.
A malformed front matter or ``permissions`` block always fails.

This is a lint, not a security boundary: it only sees literal ``http(s)://`` URLs and literal
``os.getenv`` / ``os.environ`` names in ``scripts/**/*.py``. Hosts built at runtime, other import
styles, and non-Python files are not checked.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
URL_RE = re.compile(r"https?://([A-Za-z0-9.-]+)")
ENV_RE = re.compile(r"""os\.(?:environ\.get|getenv)\(\s*["']([A-Z0-9_]+)["']|os\.environ\[\s*["']([A-Z0-9_]+)["']""")
# Matched exactly or as a parent domain, never as a substring (so "schemas.evil.io" is still checked).
IGNORED_HOSTS = ["example.com", "example.org", "example.net", "localhost", "127.0.0.1", "invalid", "test", "w3.org"]
SAFE_ENV = {"HOME", "PATH", "USER", "TZ", "LANG", "PYTHONPATH"}
MALFORMED = object()  # front matter or permissions block present but unusable


def read_permissions(skill_md: Path):
    """Return the permissions dict, None if absent, or MALFORMED."""
    text = skill_md.read_text(encoding="utf-8-sig")
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    if not m:
        return None
    try:
        data = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return MALFORMED
    if not isinstance(data, dict):
        return MALFORMED
    if "permissions" not in data:
        return None
    perms = data["permissions"]
    if not isinstance(perms, dict):
        return MALFORMED
    for key in ("network", "env"):
        val = perms.get(key, [])
        if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
            return MALFORMED
    return perms


def scan_scripts(skill_dir: Path) -> tuple[set[str], set[str]]:
    hosts: set[str] = set()
    envs: set[str] = set()
    for py in (skill_dir / "scripts").rglob("*.py") if (skill_dir / "scripts").is_dir() else []:
        if "tests" in py.parts or py.name.startswith("test_"):
            continue
        src = py.read_text(encoding="utf-8", errors="replace")
        for h in URL_RE.findall(src):
            if not host_allowed(h.lower(), IGNORED_HOSTS) and "." in h:
                hosts.add(h.lower())
        for a, b in ENV_RE.findall(src):
            name = a or b
            if name not in SAFE_ENV:
                envs.add(name)
    return hosts, envs


def host_allowed(host: str, allowed: list[str]) -> bool:
    return any(host == a or host.endswith("." + a) for a in allowed)


def check(skills_dir: Path, strict: bool) -> int:
    problems = 0
    for skill_md in sorted(skills_dir.glob("*/SKILL.md")):
        skill_dir = skill_md.parent
        hosts, envs = scan_scripts(skill_dir)
        perms = read_permissions(skill_md)
        if perms is MALFORMED:
            print(f"MALFORMED {skill_dir.name}: front matter or permissions block is invalid")
            problems += 1
            continue
        if perms is None:
            if strict and (hosts or envs):
                print(f"UNDECLARED {skill_dir.name}: hosts={sorted(hosts)} env={sorted(envs)}")
                problems += 1
            continue
        net = [x.lower() for x in perms.get("network", [])]
        env = list(perms.get("env", []))
        for h in sorted(hosts):
            if not host_allowed(h, net):
                print(f"{skill_dir.name}: undeclared network host {h}")
                problems += 1
        for e in sorted(envs - set(env)):
            print(f"{skill_dir.name}: undeclared env var {e}")
            problems += 1
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skills-dir", type=Path, default=ROOT / "skills")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    n = check(args.skills_dir, args.strict)
    print(f"{n} problem(s)")
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
