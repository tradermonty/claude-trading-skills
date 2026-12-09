#!/usr/bin/env python3
"""Check EN/JA skill-doc command parity (issue #433).

For each skill with pages under ``docs/en/skills/`` and ``docs/ja/skills/``,
every shell command in the EN page must also appear in the JA page
(directional EN-subset-JA; JA extras are allowed). Code fences that carry
data or output samples (``json``, ``text``, directory trees) are out of
scope; only ``bash``-family fences are compared.

JA pages that still carry the generator's untranslated banner are skipped.
Remaining divergences must be listed in ``ALLOWLIST`` with a reason, or
``--check`` exits 1.
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EN_DIR = ROOT / "docs" / "en" / "skills"
JA_DIR = ROOT / "docs" / "ja" / "skills"

UNTRANSLATED_BANNER = "has not yet been translated into Japanese"

# Tagged fences compared whole (command lines extracted, see _extract_commands).
SHELL_TAGS = {"bash", "sh", "shell", "console", "zsh"}

# Corpus audit (issue #433, 4 flipped pages): commands are `python3 ...` with
# backslash continuations. The prefix list is frozen here; unknown command
# families surface via --verbose "uncompared" output (fail-open, visible).
COMMAND_PREFIXES = ("python3",)


@dataclass
class AllowEntry:
    skill: str
    commands: list[str]
    reason: str
    issue_ref: str
    review_by: str


# Recorded EN/JA command divergences that may be absent from JA, each with a
# review_by deadline. Empty since the Japanese pages were synced with the
# English pages (issue #911); new divergences now fail --check unless listed here.
# Each entry: exact normalized EN commands that may be absent from JA.
_ALLOWLIST: list[AllowEntry] = []


def is_allowlisted(skill: str, command: str) -> bool:
    """True when this exact missing command is a recorded pre-existing divergence."""
    for entry in _ALLOWLIST:
        if entry.skill == skill and command in entry.commands:
            return True
    return False


def expired_allowlist_entries(today: date | None = None) -> list[str]:
    """Report allowlist entries past their review_by date (or with a bad date).

    Expired entries fail ``--check`` so pre-existing divergences cannot hide
    behind the allowlist forever.
    """
    today = today or date.today()
    expired = []
    for entry in _ALLOWLIST:
        try:
            deadline = date.fromisoformat(entry.review_by)
        except ValueError:
            expired.append(f"  [{entry.skill}] invalid review_by: {entry.review_by!r}")
            continue
        if today > deadline:
            expired.append(
                f"  [{entry.skill}] allowlist expired since {entry.review_by}: "
                f"{entry.reason} (see {entry.issue_ref})"
            )
    return expired


def _fetch_issue_state(number: int) -> str:
    """Return 'open' or 'closed' for an issue via the GitHub REST API.

    Uses GITHUB_TOKEN / GH_TOKEN and GITHUB_REPOSITORY when set (CI). Only called
    behind --check-issue-refs; the default run never touches the network.
    """
    import json
    import os
    import urllib.request

    repo = os.environ.get("GITHUB_REPOSITORY", "tradermonty/claude-trading-skills")
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/issues/{number}",
        headers={"Accept": "application/vnd.github+json"},
    )
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 - fixed https URL
        return str(json.load(resp)["state"]).lower()


def closed_issue_ref_entries(fetch_state=_fetch_issue_state) -> list[str]:
    """Report allowlist entries whose issue_ref is not an OPEN issue.

    ``fetch_state(number)`` returns "open"/"closed"; injectable for tests. A lookup
    failure is reported (fail-closed) rather than silently passing.
    """
    problems: list[str] = []
    states: dict[int, str] = {}
    for entry in _ALLOWLIST:
        m = re.fullmatch(r"#(\d+)", entry.issue_ref.strip())
        if not m:
            problems.append(f"  [{entry.skill}] invalid issue_ref: {entry.issue_ref!r}")
            continue
        number = int(m.group(1))
        if number not in states:
            try:
                states[number] = fetch_state(number)
            except Exception as exc:  # noqa: BLE001 - surfaced, not swallowed
                states[number] = f"error: {exc}"
        state = states[number]
        if state.startswith("error"):
            problems.append(f"  [{entry.skill}] could not verify {entry.issue_ref}: {state}")
        elif state != "open":
            problems.append(
                f"  [{entry.skill}] allowlist references {entry.issue_ref} which is {state}; "
                "re-point to an open issue or sync the page"
            )
    return problems


def _strip_inline_comment(line: str) -> str:
    """Remove a trailing ``#`` comment, respecting single/double quotes."""
    out: list[str] = []
    quote: str | None = None
    for ch in line:
        if quote is not None:
            out.append(ch)
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == "#" and out and out[-1] in (" ", "\t"):
            break
        else:
            out.append(ch)
    return "".join(out)


def _join_continuations(lines: list[str]) -> list[str]:
    """Join backslash-continued lines into logical lines."""
    logical: list[str] = []
    buf = ""
    for line in lines:
        stripped = line.rstrip()
        if stripped.endswith("\\"):
            buf += stripped[:-1] + " "
        else:
            buf += line
            logical.append(buf)
            buf = ""
    if buf:
        logical.append(buf)
    return logical


def _normalize_command(line: str) -> str | None:
    """Normalize one command line; return None when not a command."""
    s = line.strip()
    if not s or s.startswith("#!"):
        return None
    if s.startswith("$"):
        rest = s[1:].lstrip()
        if not rest.startswith(COMMAND_PREFIXES):
            return None
        s = rest
    if s.startswith(">"):
        # Prompt marker only when the remainder is a known command; otherwise
        # this may be shell syntax (redirection/continuation) — keep as-is,
        # which then fails the prefix test below and is ignored.
        rest = s[1:].lstrip()
        if rest.startswith(COMMAND_PREFIXES):
            s = rest
        else:
            return None
    if s.startswith("#"):
        return None
    if not s.startswith(COMMAND_PREFIXES):
        return None
    s = _strip_inline_comment(s)
    return re.sub(r"\s+", " ", s).strip() or None


def _extract_commands(page: Path) -> tuple[Counter, list[str]]:
    """Return (command multiset, uncompared-fence notes) for shell fences."""
    text = page.read_text(encoding="utf-8")
    counter: Counter = Counter()
    uncompared: list[str] = []
    for match in re.finditer(r"```([^\n`]*)\n(.*?)```", text, re.S):
        tag, body = match.group(1).strip().lower(), match.group(2)
        if tag not in SHELL_TAGS:
            continue
        found = False
        for line in _join_continuations(body.splitlines()):
            cmd = _normalize_command(line)
            if cmd is not None:
                counter[cmd] += 1
                found = True
        if not found and body.strip():
            uncompared.append(
                f"{page.name}: non-command bash fence ({len(body.splitlines())} lines)"
            )
    return counter, uncompared


def _ja_is_stub(ja: Path) -> bool:
    return UNTRANSLATED_BANNER in ja.read_text(encoding="utf-8")


def check_skill(skill: str) -> list[str]:
    """Return violation messages for one skill (empty when parity holds)."""
    en = EN_DIR / f"{skill}.md"
    ja = JA_DIR / f"{skill}.md"
    if not en.is_file() or not ja.is_file():
        return []
    if _ja_is_stub(ja):
        return []
    en_cmds, _ = _extract_commands(en)
    ja_cmds, _ = _extract_commands(ja)
    violations = []
    for cmd, want in sorted(en_cmds.items()):
        have = ja_cmds.get(cmd, 0)
        if have < want:
            violations.append(f"  [{skill}] missing x{want - have}: {cmd}")
    return violations


def check_all(verbose: bool = False) -> tuple[list[str], list[str]]:
    """Check every skill pair; return (violations, uncompared notes)."""
    skills = sorted(p.stem for p in EN_DIR.glob("*.md") if p.stem != "index")
    violations: list[str] = []
    uncompared: list[str] = []
    for skill in skills:
        ja = JA_DIR / f"{skill}.md"
        if not ja.is_file():
            continue
        violations.extend(check_skill(skill))
        _, notes = _extract_commands(EN_DIR / f"{skill}.md")
        uncompared.extend(notes)
    if verbose:
        for note in uncompared:
            print(f"UNCOMPARED: {note}")
    return violations, uncompared


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Exit 1 on non-allowlisted divergence")
    parser.add_argument("--verbose", action="store_true", help="List uncompared fences")
    parser.add_argument("--skill", default=None, help="Check a single skill only")
    parser.add_argument(
        "--check-issue-refs",
        action="store_true",
        help="CI-only: fail if an allowlist entry references a closed issue (needs network)",
    )
    args = parser.parse_args(argv)

    if args.skill:
        violations = check_skill(args.skill)
    else:
        violations, _ = check_all(verbose=args.verbose)

    effective = []
    for line in violations:
        m = re.match(r"\s*\[(.*?)\] missing x\d+: (.*)", line)
        if m and is_allowlisted(m.group(1), m.group(2)):
            continue
        effective.append(line)

    checked = args.skill or "all"
    print(
        f"PARITY: {checked} checked, {len(violations)} violations ({len(violations) - len(effective)} allowlisted)"
    )
    for line in effective:
        print(line)
    expired = expired_allowlist_entries()
    for line in expired:
        print(f"EXPIRED: {line}")
    stale_refs = closed_issue_ref_entries() if args.check_issue_refs else []
    for line in stale_refs:
        print(f"STALE-REF: {line}")
    if args.check and (effective or expired or stale_refs):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
