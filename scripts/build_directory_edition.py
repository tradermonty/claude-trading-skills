#!/usr/bin/env python3
"""Build the script-free Claude directory edition from this repository.

The Claude plugin directory accepts only Markdown, text, JSON, YAML and image
files from publishers that are not Verified: no Python, JavaScript, shell,
hooks or local MCP servers. The full plugins under ``plugins/`` keep their
Python tools, so this script generates a second, script-free edition from the
same ``skills/`` sources. The generated tree is published to the
``claude-directory`` branch by ``.github/workflows/claude-directory-edition.yml``.

The edition is described by ``directory/edition.json`` (stdlib JSON only).
Files under ``directory/overrides/<skill>/`` replace or add files in the edition
copy of a skill; ``exclude`` in the manifest drops files.

Usage::

    python3 scripts/build_directory_edition.py --out DIR          # build into an empty/absent DIR
    python3 scripts/build_directory_edition.py --check DIR        # byte-compare DIR (exit 1 on drift)
    python3 scripts/build_directory_edition.py --validate-only    # build to a temp dir, validate
    python3 scripts/build_directory_edition.py --update-hash      # rewrite content_sha256
    python3 scripts/build_directory_edition.py --update-override-base  # rewrite overrides_base

Every validation failure fails the build. See docs/dev/claude-directory-edition.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import re
import shutil
import stat
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

from package_skills import PROJECT_ROOT, iter_package_files, should_include

DEFAULT_MANIFEST = PROJECT_ROOT / "directory" / "edition.json"

# Provenance shared with the existing plugins/*/.claude-plugin/plugin.json files.
AUTHOR = {"name": "tradermonty"}
HOMEPAGE = "https://tradermonty.github.io/claude-trading-skills/"
REPOSITORY = "https://github.com/tradermonty/claude-trading-skills"
SUPPORT_URL = REPOSITORY + "/issues"
OWNER = {"name": "tradermonty", "url": "https://github.com/tradermonty"}
LICENSE_ID = "MIT"
CATEGORY = "productivity"

# The privacy section in docs/en/privacy.md. The anchor is the kramdown heading id
# of "TraderMonty Research plugin (Claude directory edition)".
PRIVACY_URL = HOMEPAGE + "en/privacy/#tradermonty-research-plugin-claude-directory-edition"

ALLOWED_EXTENSIONS = frozenset(
    {".md", ".txt", ".json", ".yaml", ".yml", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"}
)
ALLOWED_FILE_NAMES = frozenset({"LICENSE", "README.md"})
TEXT_EXTENSIONS = frozenset({".md", ".txt", ".json", ".yaml", ".yml"})

FORBIDDEN_DIR_NAMES = frozenset({"hooks", "bin"})
FORBIDDEN_FILE_NAMES = frozenset({".mcp.json", "mcp.json"})

# Claude-only edition: Codex metadata (``agents/openai.yaml``) is dropped. Only a
# skill's top-level ``agents/`` folder is excluded; a nested folder of that name
# (for example ``references/agents/``) is ordinary content and is kept.
EDITION_EXCLUDED_TOP_LEVEL_DIRS = frozenset({"agents"})

OVERRIDES_DIR_NAME = "overrides"
NOTICE_HEADING = "## Edition notice"

NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
# Strict semver core: no prerelease, no build metadata, no leading zeros.
VERSION_RE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---", re.DOTALL)
FRONTMATTER_NAME_RE = re.compile(r"^name:\s*(.+?)\s*$", re.MULTILINE)
FRONTMATTER_KEY_RE = re.compile(r"^(['\"]?)([A-Za-z0-9_-]+)\1\s*:\s*(.*)$")
# Any frontmatter line that declares hooks or allowed-tools, quoted or spaced.
FRONTMATTER_FORBIDDEN_KEY_RE = re.compile(
    r"^\s*['\"]?(hooks|allowed-tools)['\"]?\s*:", re.IGNORECASE
)
BOM = "\ufeff"

# Text scan. Tight on purpose: each pattern names something a script-free
# edition cannot honour. ``requirements.txt`` is skipped only when the text
# directly before it negates it ("no requirements.txt"), which describes the
# absence of Python; the ``\b`` keeps "Mono requirements.txt" from qualifying.
# ``python`` is matched as a lowercase whole word (the command), never the
# capitalised language name. Hosts such as docs.python.org and names such as
# Node.js (leading capital) do not match.
_NOT_AFTER_WORD = r"(?<![\w.-])"
TEXT_SCAN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("reference to scripts/", re.compile(r"(?<![\w-])scripts/")),
    ("reference to python / python3", re.compile(_NOT_AFTER_WORD + r"python3?(?![\w-])")),
    ("reference to pip install", re.compile(r"\bpip3? install\b")),
    ("reference to uv run", re.compile(r"\buv run\b")),
    (
        "reference to requirements.txt",
        re.compile(r"(?<!\b[Nn]o )(?<!\b[Nn]o `)\brequirements\.txt"),
    ),
    ("reference to a .py file", re.compile(r"[\w./-]+\.py\b")),
    (
        "reference to a shell or JavaScript file (.sh .js .ts .mjs .cjs)",
        re.compile(r"(?<![\w.-])(?:[\w./-]*/)?[a-z0-9_-][\w-]*\.(?:sh|js|ts|mjs|cjs)\b"),
    ),
    (
        "reference to running a shell (bash/sh/zsh <file> or -c)",
        re.compile(_NOT_AFTER_WORD + r"(?:ba|z)?sh\s+(?:-c\b|(?:-\w+\s+)*[\w./~$-]+\.\w+)"),
    ),
    (
        "reference to running node",
        re.compile(_NOT_AFTER_WORD + r"node\s+(?:-\S+\s+)*(?:\.{1,2}/|/|~/|[\w./-]+\.\w+)"),
    ),
    ("reference to npx", re.compile(_NOT_AFTER_WORD + r"npx(?:\s|$)")),
    ("pipe into a shell (| sh, | bash)", re.compile(r"\|\s*(?:ba|z)?sh\b")),
    ("reference to subagent_type", re.compile(r"\bsubagent_type\b")),
    ("reference to an agent that is not bundled (agents/)", re.compile(r"(?<![\w-])agents/")),
)

# Directory text policy. The Claude plugin directory refuses a text change in a plugin
# that carries code blocks, install or download words, package manager names, variables,
# web addresses or links that are not plain text. The skill text of the edition therefore
# holds none of these. ``plugin.json`` and the READMEs are generated outside the skills
# tree and keep their support, privacy and homepage addresses.
DIRECTORY_TEXT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("web address (http://, https:// or www.)", re.compile(r"https?://|\bwww\.", re.IGNORECASE)),
    (
        "domain name; use the organisation name instead",
        re.compile(
            r"\b[\w-]+\.(?:com|org|gov|io|net|edu|ai|int|co\.uk|or\.jp|eu|co|jp|uk|cn)\b",
            re.IGNORECASE,
        ),
    ),
    ("markdown link; use plain text", re.compile(r"\[[^\]]*\]\([^)]*\)|\[[^\]]+\]\[[^\]]*\]")),
    ("markdown link reference definition; use plain text", re.compile(r"^\s{0,3}\[[^\]]+\]:\s*\S")),
    ("code fence (``` or ~~~); use plain text", re.compile(r"^[\s>]*(?:`{3,}|~{3,})")),
    ("variable such as $NAME or ${...}", re.compile(r"\$(?:[A-Za-z_]\w*|\{)")),
    ("HTML character code such as &#39;", re.compile(r"&#(?:\d+|[xX][0-9a-fA-F]+);")),
    (
        "install, download or package manager word",
        re.compile(
            r"\b(?:install(?:s|ed|ing|ation)?|download(?:s|ed|ing)?"
            r"|npm|npx|pip3?|yarn|pnpm|curl|wget|brew)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "agent, settings or dependency file name",
        re.compile(
            r"\b(?:CLAUDE|AGENTS)\.md\b|\brequirements\.txt\b|\bsettings\.json\b|(?<!\w)\.env\b"
        ),
    ),
    (
        "hook name",
        re.compile(
            r"\b(?:SessionStart|PreToolUse|PostToolUse|UserPromptSubmit|SubagentStop|PreCompact)\b"
        ),
    ),
    ("command line option flag such as --name", re.compile(r"(?:^|\s)--[a-z]")),
    ("browser script object (window. or document.)", re.compile(r"\b(?:window|document)\.\w")),
    ("subagent word", re.compile(r"sub-?agent", re.IGNORECASE)),
    ("HTML tag (<script or <a )", re.compile(r"<script|<a\s", re.IGNORECASE)),
    # The directory refused 0.2.2 for "WebFetch ... URLs" (download, web address).
    ("fetch tool or URL word", re.compile(r"\bWebFetch\b|\bURLs?\b", re.IGNORECASE)),
)

# Executable content that Markdown itself can carry.
INJECTION_RE = re.compile(r"!`")
INJECTION_FENCE_RE = re.compile(r"^\s*(?:`{3,}|~{3,})!")
SVG_ACTIVE_RE = re.compile(r"<script|\bon\w+\s*=", re.IGNORECASE)

MD_INLINE_LINK_RE = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
MD_REFERENCE_LINK_RE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s|$)")
MD_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


class EditionError(Exception):
    """Raised when the manifest, the sources or the output fail validation."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("\n".join(errors))
        self.errors = errors


# --- file selection -----------------------------------------------------------


def edition_should_include(relative_path: Path) -> bool:
    """True when a skill-relative path belongs in the edition."""
    if not should_include(relative_path):
        return False
    if relative_path.parts and relative_path.parts[0] in EDITION_EXCLUDED_TOP_LEVEL_DIRS:
        return False
    return True


# --- manifest -----------------------------------------------------------------


def _check_string_fields(data: dict, errors: list[str]) -> None:
    for key in ("name", "displayName", "version", "description", "edition_notice"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            errors.append(f"manifest: '{key}' must be a non-empty string")
    name, version = data.get("name"), data.get("version")
    if isinstance(name, str) and not NAME_RE.fullmatch(name):
        errors.append(f"manifest: name '{name}' must match {NAME_RE.pattern}")
    if isinstance(version, str) and not VERSION_RE.fullmatch(version):
        errors.append(
            f"manifest: version '{version}' must be strict semver MAJOR.MINOR.PATCH "
            "(no prerelease, no build metadata, no leading zeros)"
        )
    keywords = data.get("keywords")
    if not isinstance(keywords, list) or not all(isinstance(k, str) and k for k in keywords):
        errors.append("manifest: 'keywords' must be a list of non-empty strings")


def _check_skill_list(data: dict, errors: list[str]) -> list[str]:
    skills = data.get("skills")
    if not isinstance(skills, list) or not skills:
        errors.append("manifest: 'skills' must be a non-empty list")
        return []
    seen: list[str] = []
    for skill in skills:
        if not isinstance(skill, str) or not NAME_RE.fullmatch(skill):
            errors.append(f"manifest: invalid skill name {skill!r}")
        elif skill in seen:
            errors.append(f"manifest: duplicate skill '{skill}'")
        else:
            seen.append(skill)
    return seen


def _check_per_skill_maps(data: dict, skills: list[str], errors: list[str]) -> None:
    for key in ("summaries", "example_prompts"):
        value = data.get(key)
        if not isinstance(value, dict) or set(value) != set(skills):
            errors.append(f"manifest: '{key}' must have exactly one entry per listed skill")
        elif not all(isinstance(v, str) and v.strip() for v in value.values()):
            errors.append(f"manifest: '{key}' entries must be non-empty strings")
    exclude = data.get("exclude", {})
    if not isinstance(exclude, dict) or not set(exclude) <= set(skills):
        errors.append("manifest: 'exclude' must map listed skills to lists of relative paths")
    elif not all(
        isinstance(v, list) and all(isinstance(p, str) and p for p in v) for v in exclude.values()
    ):
        errors.append("manifest: 'exclude' values must be lists of relative paths")
    base = data.get("overrides_base", {})
    if not isinstance(base, dict) or not all(
        isinstance(v, dict) and all(SHA256_RE.fullmatch(str(h)) for h in v.values())
        for v in base.values()
    ):
        errors.append("manifest: 'overrides_base' must map skills to {path: sha256}")
    recorded_version = data.get("content_version")
    if recorded_version is not None and not (
        isinstance(recorded_version, str) and VERSION_RE.fullmatch(recorded_version)
    ):
        errors.append("manifest: 'content_version' must be strict semver MAJOR.MINOR.PATCH")
    digest = data.get("content_sha256")
    if digest is not None and not (isinstance(digest, str) and SHA256_RE.fullmatch(digest)):
        errors.append("manifest: 'content_sha256' must be a lowercase hex sha256")
    live = data.get("live_unchanged", {})
    if not isinstance(live, dict) or not all(
        isinstance(k, str)
        and k.split("/", 1)[0] in skills
        and "/" in k
        and isinstance(v, str)
        and SHA256_RE.fullmatch(v)
        for k, v in live.items()
    ):
        errors.append(
            "manifest: 'live_unchanged' must map '<skill>/<path>' of a listed skill to the "
            "sha256 of that file in the live version"
        )


def load_manifest(path: Path) -> dict:
    """Read and validate the edition manifest."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise EditionError([f"cannot read manifest {path}: {exc}"]) from exc
    except json.JSONDecodeError as exc:
        raise EditionError([f"manifest {path} is not valid JSON: {exc}"]) from exc
    if not isinstance(data, dict):
        raise EditionError([f"manifest {path} must be a JSON object"])

    errors: list[str] = []
    _check_string_fields(data, errors)
    skills = _check_skill_list(data, errors)
    _check_per_skill_maps(data, skills, errors)
    if errors:
        raise EditionError(errors)
    return data


def _write_manifest(path: Path, data: dict) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


# --- generated files ------------------------------------------------------------


def _json_text(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


ICON_PATH = "./.claude-plugin/icon.png"


def plugin_json(manifest: dict, *, has_icon: bool = True) -> dict:
    data = {
        "name": manifest["name"],
        "version": manifest["version"],
        "description": manifest["description"],
        "author": dict(AUTHOR),
        "homepage": HOMEPAGE,
        "repository": REPOSITORY,
        "license": LICENSE_ID,
        "keywords": list(manifest["keywords"]),
        "displayName": manifest["displayName"],
    }
    if has_icon:
        data["icon"] = ICON_PATH
    data["supportUrl"] = SUPPORT_URL
    data["documentationUrl"] = HOMEPAGE
    data["privacyPolicyUrl"] = PRIVACY_URL
    return data


def marketplace_json(manifest: dict) -> dict:
    return {
        "name": manifest["name"],
        "description": manifest["description"],
        "owner": dict(OWNER),
        "plugins": [
            {
                "name": manifest["name"],
                "displayName": manifest["displayName"],
                "source": f"./plugins/{manifest['name']}",
                "description": manifest["description"],
                "category": CATEGORY,
                "keywords": list(manifest["keywords"]),
            }
        ],
    }


def readme_text(manifest: dict) -> str:
    """Branch-root README: the notice that this branch is generated."""
    skills = "\n".join(f"- `{skill}`" for skill in manifest["skills"])
    return (
        f"# {manifest['displayName']}\n"
        "\n"
        f"{manifest['description']}\n"
        "\n"
        "## About this branch\n"
        "\n"
        "This is the script-free edition of the skills in "
        "[tradermonty/claude-trading-skills](https://github.com/tradermonty/claude-trading-skills). "
        "It contains only Markdown, text, JSON, YAML and image files, with no Python, shell, "
        "hooks or MCP servers. It is generated from the main branch of that repository.\n"
        "\n"
        "Included skills:\n"
        "\n"
        f"{skills}\n"
        "\n"
        "## Full edition\n"
        "\n"
        "The full edition, with the Python tools and API-backed screeners, is installed "
        "through the GitHub marketplace:\n"
        "\n"
        "```\n"
        "/plugin marketplace add tradermonty/claude-trading-skills\n"
        "```\n"
        "\n"
        "## Contributing\n"
        "\n"
        "This branch is generated. Do not edit it and do not send pull requests to it. "
        "Make changes in the main repository instead; the next build replaces this branch.\n"
    )


def plugin_readme_text(manifest: dict) -> str:
    """Plugin-folder README required by the directory submission."""
    skill_lines = "\n".join(
        f"- `{skill}`: {manifest['summaries'][skill]}" for skill in manifest["skills"]
    )
    prompt_lines = "\n".join(
        f"- {manifest['example_prompts'][skill]}" for skill in manifest["skills"]
    )
    return (
        f"# {manifest['displayName']}\n"
        "\n"
        f"{manifest['description']}\n"
        "\n"
        "## Skills\n"
        "\n"
        f"{skill_lines}\n"
        "\n"
        "## How it works\n"
        "\n"
        "The plugin contains only instructions and reference text. It uses only Claude's "
        "built-in web search and web fetch to read current information, stores no personal "
        "data, ships no code and runs nothing itself. No API key is needed.\n"
        "\n"
        "## Example prompts\n"
        "\n"
        f"{prompt_lines}\n"
        "\n"
        "## Not investment advice\n"
        "\n"
        "Outputs are AI-generated general research. They are not personalized recommendations "
        "to buy, sell, hold or allocate. Consult a qualified professional before making "
        "investment decisions.\n"
        "\n"
        "## Support and privacy\n"
        "\n"
        f"Report problems at {SUPPORT_URL}. "
        f"The privacy statement is at {PRIVACY_URL}.\n"
        "\n"
        "## Full edition\n"
        "\n"
        f"A full edition with Python tools is available in the [main repository]({REPOSITORY}).\n"
    )


# --- text scanning ----------------------------------------------------------------


def scan_text_lines(lines: list[str]) -> list[tuple[int, str]]:
    """Return ``(line number, label)`` for each forbidden reference in ``lines``."""
    hits: list[tuple[int, str]] = []
    for number, line in enumerate(lines, start=1):
        for label, pattern in TEXT_SCAN_PATTERNS:
            if pattern.search(line):
                hits.append((number, label))
    return hits


def scan_text(path: Path, display: str) -> list[str]:
    """Return ``display:line: message`` for each forbidden reference in a text file."""
    text = path.read_text(encoding="utf-8", errors="replace")
    return [f"{display}:{n}: {label}" for n, label in scan_text_lines(text.splitlines())]


def scan_directory_text_lines(lines: list[str]) -> list[tuple[int, str]]:
    """Return ``(line number, label)`` for each line that breaks the directory text policy."""
    hits: list[tuple[int, str]] = []
    for number, line in enumerate(lines, start=1):
        for label, pattern in DIRECTORY_TEXT_PATTERNS:
            if pattern.search(line):
                hits.append((number, label))
    return hits


def scan_directory_text(path: Path, display: str) -> list[str]:
    """Return ``display:line: message`` for each directory text policy violation."""
    text = path.read_text(encoding="utf-8", errors="replace")
    return [
        f"{display}:{n}: directory text policy: {label}"
        for n, label in scan_directory_text_lines(text.splitlines())
    ]


def parse_frontmatter_keys(text: str) -> dict[str, str]:
    """Top-level YAML frontmatter keys with their raw values (continuations joined)."""
    match = FRONTMATTER_RE.match(text.removeprefix(BOM))
    if not match:
        return {}
    keys: dict[str, str] = {}
    current: str | None = None
    for line in match.group(1).splitlines():
        found = FRONTMATTER_KEY_RE.match(line)
        if found and not line.startswith((" ", "\t")):
            current = found.group(2).lower()
            keys[current] = found.group(3)
        elif current is not None:
            keys[current] += "\n" + line
    return keys


def scan_executable_markdown(path: Path, display: str) -> list[str]:
    """Reject frontmatter hooks, Bash in allowed-tools and shell-injection syntax."""
    text = path.read_text(encoding="utf-8", errors="replace")
    errors: list[str] = []
    if path.name == "SKILL.md":
        keys = parse_frontmatter_keys(text)
        match = FRONTMATTER_RE.match(text.removeprefix(BOM))
        declared = {
            found.group(1).lower()
            for line in (match.group(1).splitlines() if match else [])
            if (found := FRONTMATTER_FORBIDDEN_KEY_RE.match(line))
        }
        if "hooks" in keys or "hooks" in declared:
            errors.append(f"{display}: frontmatter 'hooks' key is not allowed")
        if re.search(r"\bbash\b", keys.get("allowed-tools", ""), re.IGNORECASE):
            errors.append(f"{display}: frontmatter 'allowed-tools' must not include Bash")
    for number, line in enumerate(text.splitlines(), start=1):
        if INJECTION_RE.search(line) or INJECTION_FENCE_RE.match(line):
            errors.append(f"{display}:{number}: shell-injection syntax is not allowed")
    return errors


def _link_targets(text: str) -> list[tuple[int, str]]:
    """Relative-link candidates outside fenced code blocks, with line numbers."""
    targets: list[tuple[int, str]] = []
    fence: str | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        opener = MD_FENCE_RE.match(line)
        if opener:
            marker = opener.group(1)[0]
            fence = None if fence == marker else (fence or marker)
            continue
        if fence:
            continue
        for found in MD_INLINE_LINK_RE.finditer(line):
            targets.append((number, found.group(1)))
        reference = MD_REFERENCE_LINK_RE.match(line)
        if reference:
            targets.append((number, reference.group(1)))
    return targets


def scan_links(path: Path, skill_root: Path, display: str) -> list[str]:
    """Fail when a relative link points to an excluded or missing path."""
    errors: list[str] = []
    text = path.read_text(encoding="utf-8", errors="replace")
    for number, target in _link_targets(text):
        if target.startswith(("#", "/")) or SCHEME_RE.match(target):
            continue
        clean = unquote(re.split(r"[#?]", target, maxsplit=1)[0])
        if not clean:
            continue
        resolved = posixpath.normpath(
            posixpath.join(path.parent.relative_to(skill_root).as_posix(), clean)
        )
        if resolved.startswith("..") or not (skill_root / resolved).exists():
            errors.append(f"{display}:{number}: link to excluded or missing path '{target}'")
    return errors


# --- validation -----------------------------------------------------------------


def _iter_tree(root: Path) -> list[Path]:
    """All paths under ``root`` without following symlinks, in sorted order."""
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for name in dirnames + sorted(filenames):
            found.append(Path(dirpath) / name)
    return sorted(found, key=lambda p: p.relative_to(root).as_posix())


def _validate_file(path: Path, relative: str) -> list[str]:
    errors: list[str] = []
    if path.name in FORBIDDEN_FILE_NAMES:
        errors.append(f"{relative}: '{path.name}' (MCP server config) is not allowed")
    suffix = path.suffix.lower()
    if path.name not in ALLOWED_FILE_NAMES and suffix not in ALLOWED_EXTENSIONS:
        errors.append(f"{relative}: file extension is not allowed in the directory edition")
    if os.name != "nt" and path.stat().st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH):
        errors.append(f"{relative}: executable bit is set")
    if suffix == ".svg" and SVG_ACTIVE_RE.search(
        path.read_text(encoding="utf-8", errors="replace")
    ):
        errors.append(f"{relative}: svg contains <script or an on*= event attribute")
    return errors


def validate_tree(root: Path) -> list[str]:
    """Validate the output tree: file types, modes, symlinks, SVGs and forbidden names."""
    errors: list[str] = []
    for path in _iter_tree(root):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            errors.append(f"{relative}: symlink is not allowed")
        elif path.is_dir():
            if path.name in FORBIDDEN_DIR_NAMES:
                errors.append(f"{relative}/: directory '{path.name}/' is not allowed")
        else:
            errors.extend(_validate_file(path, relative))
    return errors


def validate_skill_text(
    root: Path,
    plugin_name: str,
    skills: list[str],
    live_unchanged: dict[str, str] | None = None,
) -> list[str]:
    """Scan every skill file. A file listed in ``live_unchanged`` skips the directory text
    policy only while its bytes still match the live version's sha256: the directory does
    not re-check text that did not change."""
    errors: list[str] = []
    live = dict(live_unchanged or {})
    for skill in skills:
        skill_root = root / "plugins" / plugin_name / "skills" / skill
        if not skill_root.is_dir():
            continue
        for path in _iter_tree(skill_root):
            if path.is_symlink() or not path.is_file():
                continue
            display = path.relative_to(root).as_posix()
            suffix = path.suffix.lower()
            key = f"{skill}/{path.relative_to(skill_root).as_posix()}"
            expected = live.pop(key, None)
            if expected is not None and _sha256_file(path) != expected:
                errors.append(
                    f"{display}: differs from the live version recorded in 'live_unchanged'; "
                    "restore the live text or remove the entry"
                )
            if suffix in TEXT_EXTENSIONS:
                errors.extend(scan_text(path, display))
                if expected is None:
                    errors.extend(scan_directory_text(path, display))
            if suffix == ".md":
                errors.extend(scan_executable_markdown(path, display))
                errors.extend(scan_links(path, skill_root, display))
    for key in sorted(live):
        errors.append(f"live_unchanged entry {key} names a file that is not in the edition")
    return errors


# --- content hash --------------------------------------------------------------------


def compute_content_hash(plugin_root: Path) -> str:
    """sha256 over sorted relative paths, each followed by its length and bytes.

    ``plugin.json`` is hashed without its ``version`` field, so bumping the version
    alone does not change the hash.
    """
    digest = hashlib.sha256()
    for path in _iter_tree(plugin_root):
        if path.is_dir() or path.is_symlink():
            continue
        relative = path.relative_to(plugin_root).as_posix()
        data = path.read_bytes()
        if relative == ".claude-plugin/plugin.json":
            parsed = json.loads(data.decode("utf-8"))
            parsed.pop("version", None)
            data = _json_text(parsed).encode("utf-8")
        digest.update(relative.encode("utf-8") + b"\0" + str(len(data)).encode() + b"\0" + data)
    return digest.hexdigest()


# --- staging ------------------------------------------------------------------------------


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _copy_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    shutil.copymode(source, destination)


def _is_excluded(relative: str, excluded: list[str]) -> bool:
    return any(relative == item or relative.startswith(item.rstrip("/") + "/") for item in excluded)


def _skill_name(skill_md: Path) -> str | None:
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    match = FRONTMATTER_RE.match(text.removeprefix(BOM))
    if not match:
        return None
    name = FRONTMATTER_NAME_RE.search(match.group(1))
    if not name:
        return None
    return name.group(1).strip().strip("\"'")


def _check_skill_source(skill: str, skill_dir: Path, errors: list[str]) -> bool:
    if not skill_dir.is_dir():
        errors.append(f"skill '{skill}' does not exist at skills/{skill}")
        return False
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        errors.append(f"skill '{skill}' is missing skills/{skill}/SKILL.md")
        return False
    declared = _skill_name(skill_md)
    if declared != skill:
        errors.append(
            f"skills/{skill}/SKILL.md: frontmatter name {declared!r} does not match "
            f"directory name '{skill}'"
        )
    for path in sorted(skill_dir.rglob("*")):
        relative = path.relative_to(skill_dir)
        if path.is_symlink() and edition_should_include(relative):
            errors.append(f"skills/{skill}/{relative.as_posix()}: symlink is not allowed")
    return True


def _override_files(overrides_root: Path, skill: str) -> list[Path]:
    base = overrides_root / skill
    if not base.is_dir():
        return []
    return [p for p in iter_package_files(base) if not p.is_symlink()]


def _apply_overrides(
    skill: str,
    skill_dir: Path,
    dest: Path,
    manifest: dict,
    overrides_root: Path,
    errors: list[str],
) -> None:
    excluded = manifest.get("exclude", {}).get(skill, [])
    recorded = manifest.get("overrides_base", {}).get(skill, {})
    seen: set[str] = set()
    for source in _override_files(overrides_root, skill):
        relative = source.relative_to(overrides_root / skill).as_posix()
        seen.add(relative)
        label = f"{skill}/{relative}"
        if _is_excluded(relative, excluded):
            errors.append(f"override {label} is also listed in 'exclude'")
            continue
        upstream = skill_dir / relative
        if not upstream.is_file():
            if relative in recorded:
                errors.append(
                    f"override {label}: upstream renamed or deleted; re-check the override, "
                    "then remove the override or its overrides_base entry deliberately"
                )
        else:
            if recorded.get(relative) != _sha256_file(upstream):
                errors.append(
                    f"override {label}: upstream file changed or no base is recorded; "
                    "re-check the override, then run --update-override-base"
                )
        _copy_file(source, dest / relative)
    for relative in sorted(set(recorded) - seen):
        errors.append(f"overrides_base entry {skill}/{relative} is stale (no such override file)")


def _append_notice(skill_md: Path, notice: str) -> None:
    body = skill_md.read_text(encoding="utf-8").rstrip()
    _write_text(skill_md, f"{body}\n\n{NOTICE_HEADING}\n\n{notice.strip()}\n")


def _stage_skill(
    skill: str,
    source_root: Path,
    overrides_root: Path,
    plugin_root: Path,
    manifest: dict,
    errors: list[str],
) -> None:
    skill_dir = source_root / "skills" / skill
    if not _check_skill_source(skill, skill_dir, errors):
        return
    excluded = manifest.get("exclude", {}).get(skill, [])
    for item in excluded:
        if not (skill_dir / item).exists():
            errors.append(f"skill '{skill}': 'exclude' path '{item}' does not exist")
    dest = plugin_root / "skills" / skill
    for path in iter_package_files(skill_dir):
        relative = path.relative_to(skill_dir)
        if path.is_symlink() or not edition_should_include(relative):
            continue
        if _is_excluded(relative.as_posix(), excluded):
            continue
        _copy_file(path, dest / relative)
    _apply_overrides(skill, skill_dir, dest, manifest, overrides_root, errors)
    if (dest / "SKILL.md").is_file():
        _append_notice(dest / "SKILL.md", manifest["edition_notice"])


def _check_override_skills(manifest: dict, overrides_root: Path, errors: list[str]) -> None:
    if not overrides_root.is_dir():
        return
    for child in sorted(overrides_root.iterdir()):
        if child.is_dir() and child.name not in manifest["skills"]:
            errors.append(f"overrides/{child.name} is not a skill listed in the manifest")


def _write_generated(manifest: dict, source_root: Path, stage: Path, errors: list[str]) -> None:
    plugin_root = stage / "plugins" / manifest["name"]
    logo = source_root / "assets" / "logo.png"
    _write_text(
        plugin_root / ".claude-plugin" / "plugin.json",
        _json_text(plugin_json(manifest, has_icon=logo.is_file())),
    )
    _write_text(plugin_root / "README.md", plugin_readme_text(manifest))
    _write_text(
        stage / ".claude-plugin" / "marketplace.json", _json_text(marketplace_json(manifest))
    )
    _write_text(stage / "README.md", readme_text(manifest))
    license_file = source_root / "LICENSE"
    if license_file.is_file():
        shutil.copyfile(license_file, stage / "LICENSE")
    else:
        errors.append("LICENSE is missing from the repository root")
    if logo.is_file():
        # The directory listing reads the icon from .claude-plugin/icon.png.
        shutil.copyfile(logo, plugin_root / ".claude-plugin" / "icon.png")


def _version_tuple(version: str) -> tuple[int, int, int]:
    major, minor, patch = (int(part) for part in version.split("."))
    return major, minor, patch


def _hash_errors(manifest: dict, plugin_root: Path) -> list[str]:
    recorded = manifest.get("content_sha256")
    actual = compute_content_hash(plugin_root)
    errors: list[str] = []
    if recorded is not None and manifest.get("content_version") != manifest["version"]:
        errors.append(
            f"manifest: 'content_version' ({manifest.get('content_version')!r}) differs from "
            f"'version' ({manifest['version']!r}); a bump without a recorded hash is half-done, "
            "run --update-hash"
        )
    if recorded == actual:
        return errors
    if recorded is None:
        return errors + [f"manifest has no 'content_sha256'; run --update-hash (computed {actual})"]
    return errors + [
        "edition content changed since 'content_sha256' was recorded: bump `version` "
        f"and run --update-hash (recorded {recorded}, computed {actual})"
    ]


def _stage(
    manifest: dict, source_root: Path, overrides_root: Path, stage: Path, *, verify_hash: bool
) -> list[str]:
    """Assemble the edition into ``stage`` and return every validation error."""
    errors: list[str] = []
    plugin_root = stage / "plugins" / manifest["name"]
    _check_override_skills(manifest, overrides_root, errors)
    for skill in manifest["skills"]:
        _stage_skill(skill, source_root, overrides_root, plugin_root, manifest, errors)
    _write_generated(manifest, source_root, stage, errors)
    errors.extend(validate_tree(stage))
    errors.extend(
        validate_skill_text(
            stage, manifest["name"], manifest["skills"], manifest.get("live_unchanged")
        )
    )
    if verify_hash and not errors:
        errors.extend(_hash_errors(manifest, plugin_root))
    return errors


def _out_dir_problem(out: Path) -> str | None:
    if out.exists() and not out.is_dir():
        return f"output path {out} exists and is not a directory"
    if out.is_dir() and any(out.iterdir()):
        return f"output directory {out} is not empty"
    return None


def _overrides_root(manifest_path: Path) -> Path:
    return manifest_path.parent / OVERRIDES_DIR_NAME


def build_edition(manifest_path: Path, out: Path, *, source_root: Path = PROJECT_ROOT) -> None:
    """Build the edition into ``out`` (empty or absent). Raise EditionError on any problem.

    The tree is assembled and validated in a temporary directory first, so a failed
    build never leaves a partial ``out`` behind.
    """
    manifest = load_manifest(manifest_path)
    problem = _out_dir_problem(out)
    if problem:
        raise EditionError([problem])
    with tempfile.TemporaryDirectory(prefix="directory-edition-") as tmp:
        stage = Path(tmp) / "edition"
        stage.mkdir()
        errors = _stage(
            manifest, source_root, _overrides_root(manifest_path), stage, verify_hash=True
        )
        if errors:
            raise EditionError(errors)
        out.mkdir(parents=True, exist_ok=True)
        shutil.copytree(stage, out, dirs_exist_ok=True)


def validate_only(manifest_path: Path, *, source_root: Path = PROJECT_ROOT) -> None:
    """Build into a temporary directory and discard it."""
    with tempfile.TemporaryDirectory(prefix="directory-edition-check-") as tmp:
        build_edition(manifest_path, Path(tmp) / "edition", source_root=source_root)


def update_hash(manifest_path: Path, *, source_root: Path = PROJECT_ROOT) -> str:
    """Rewrite ``content_sha256`` (only that field) after every other validation passes."""
    manifest = load_manifest(manifest_path)
    with tempfile.TemporaryDirectory(prefix="directory-edition-hash-") as tmp:
        stage = Path(tmp) / "edition"
        stage.mkdir()
        errors = _stage(
            manifest, source_root, _overrides_root(manifest_path), stage, verify_hash=False
        )
        if errors:
            raise EditionError(errors)
        digest = compute_content_hash(stage / "plugins" / manifest["name"])
    version = manifest["version"]
    recorded_version = manifest.get("content_version")
    if recorded_version is not None:
        if _version_tuple(version) < _version_tuple(recorded_version):
            raise EditionError(
                [
                    f"version {version} must be greater than the recorded content_version "
                    f"{recorded_version}; a downgrade is refused"
                ]
            )
        if digest != manifest.get("content_sha256") and version == recorded_version:
            raise EditionError(
                [
                    "edition content changed but `version` is still "
                    f"{version}; bump `version` first, then run --update-hash"
                ]
            )
    manifest["content_sha256"] = digest
    manifest["content_version"] = version
    _write_manifest(manifest_path, manifest)
    return digest


def update_override_base(manifest_path: Path, *, source_root: Path = PROJECT_ROOT) -> dict:
    """Rewrite ``overrides_base`` (only that field) from the current upstream files."""
    manifest = load_manifest(manifest_path)
    overrides_root = _overrides_root(manifest_path)
    base: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    _check_override_skills(manifest, overrides_root, errors)
    if errors:
        raise EditionError(errors)
    for skill in manifest["skills"]:
        entries: dict[str, str] = {}
        recorded = manifest.get("overrides_base", {}).get(skill, {})
        present: set[str] = set()
        for source in _override_files(overrides_root, skill):
            relative = source.relative_to(overrides_root / skill).as_posix()
            present.add(relative)
            upstream = source_root / "skills" / skill / relative
            if upstream.is_file():
                entries[relative] = _sha256_file(upstream)
            elif relative in recorded:
                errors.append(
                    f"override {skill}/{relative}: upstream renamed or deleted; re-check the "
                    "override, then remove the override or its overrides_base entry deliberately"
                )
        for relative in sorted(set(recorded) - present):
            errors.append(
                f"overrides_base entry {skill}/{relative} is stale (no such override file); "
                "remove it deliberately"
            )
        if entries:
            base[skill] = dict(sorted(entries.items()))
    if errors:
        raise EditionError(errors)
    if base or "overrides_base" in manifest:
        manifest["overrides_base"] = base
        _write_manifest(manifest_path, manifest)
    return base


def _read_tree(root: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for path in _iter_tree(root):
        relative = path.relative_to(root)
        if relative.parts[0] == ".git":
            continue
        if path.is_file() and not path.is_symlink():
            files[relative.as_posix()] = path.read_bytes()
    return files


def check_edition(
    manifest_path: Path, check_dir: Path, *, source_root: Path = PROJECT_ROOT
) -> list[str]:
    """Compare ``check_dir`` with a fresh build. Return one line per difference."""
    if not check_dir.is_dir():
        return [f"{check_dir} is not a directory"]
    with tempfile.TemporaryDirectory(prefix="directory-edition-expected-") as tmp:
        expected_dir = Path(tmp) / "edition"
        build_edition(manifest_path, expected_dir, source_root=source_root)
        expected = _read_tree(expected_dir)
    actual = _read_tree(check_dir)

    drift: list[str] = []
    for path in sorted(expected.keys() | actual.keys()):
        if path not in actual:
            drift.append(f"missing: {path}")
        elif path not in expected:
            drift.append(f"unexpected: {path}")
        elif expected[path] != actual[path]:
            drift.append(f"differs: {path}")
    return drift


# --- CLI ------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help="edition manifest (default: directory/edition.json)",
    )
    parser.add_argument(
        "--source-root",
        type=Path,
        default=PROJECT_ROOT,
        help="repository root holding skills/, LICENSE and assets/ (default: this repository)",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, metavar="DIR", help="build into DIR (empty or absent)")
    mode.add_argument(
        "--check", type=Path, metavar="DIR", help="compare DIR byte-for-byte with a fresh build"
    )
    mode.add_argument(
        "--validate-only",
        action="store_true",
        help="build into a temporary directory, run all validations, discard it",
    )
    mode.add_argument(
        "--update-hash",
        action="store_true",
        help="rewrite content_sha256 in the manifest (bump version first)",
    )
    mode.add_argument(
        "--update-override-base",
        action="store_true",
        help="rewrite overrides_base after re-checking the overrides against upstream",
    )
    return parser


def _fail(errors: list[str]) -> int:
    for line in errors:
        print(f"Error: {line}", file=sys.stderr)
    return 1


def _run_check(args: argparse.Namespace, source_root: Path) -> int:
    drift = check_edition(args.manifest, args.check, source_root=source_root)
    if not drift:
        print("Directory edition is up to date")
        return 0
    for line in drift:
        print(f"Drift: {line}", file=sys.stderr)
    print(
        f"Error: {args.check} differs from a fresh build (rerun with --out to regenerate)",
        file=sys.stderr,
    )
    return 1


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    source_root = args.source_root.resolve()
    try:
        if args.out is not None:
            build_edition(args.manifest, args.out, source_root=source_root)
            print(f"Built directory edition into {args.out}")
        elif args.check is not None:
            return _run_check(args, source_root)
        elif args.update_hash:
            digest = update_hash(args.manifest, source_root=source_root)
            print(f"Recorded content_sha256 {digest}")
        elif args.update_override_base:
            base = update_override_base(args.manifest, source_root=source_root)
            print(f"Recorded overrides_base for {sum(len(v) for v in base.values())} file(s)")
        else:
            validate_only(args.manifest, source_root=source_root)
            print("Directory edition validates")
    except EditionError as exc:
        return _fail(exc.errors)
    return 0


if __name__ == "__main__":
    sys.exit(main())
