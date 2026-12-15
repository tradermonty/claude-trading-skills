#!/usr/bin/env python3
"""Build the script-free Claude directory edition from this repository.

The Claude plugin directory accepts only Markdown, text, JSON, YAML and image
files from publishers that are not Verified: no Python, JavaScript, shell,
hooks or local MCP servers. The full plugins under ``plugins/`` keep their
Python tools, so this script generates a second, script-free edition from the
same ``skills/`` sources. The generated tree is published to the
``claude-directory`` branch by ``.github/workflows/claude-directory-edition.yml``.

The edition is described by ``directory/edition.json`` (stdlib JSON only).

Usage::

    python3 scripts/build_directory_edition.py --out DIR          # build into an empty/absent DIR
    python3 scripts/build_directory_edition.py --check DIR        # byte-compare DIR (exit 1 on drift)
    python3 scripts/build_directory_edition.py --validate-only    # build to a temp dir, validate

Every validation failure fails the build. See docs/dev/claude-directory-edition.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from pathlib import Path

from package_skills import PROJECT_ROOT, iter_package_files, should_include

DEFAULT_MANIFEST = PROJECT_ROOT / "directory" / "edition.json"

# Provenance shared with the existing plugins/*/.claude-plugin/plugin.json files.
AUTHOR = {"name": "tradermonty"}
HOMEPAGE = "https://tradermonty.github.io/claude-trading-skills/"
REPOSITORY = "https://github.com/tradermonty/claude-trading-skills"
OWNER = {"name": "tradermonty", "url": "https://github.com/tradermonty"}
LICENSE_ID = "MIT"
CATEGORY = "productivity"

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

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---", re.DOTALL)
FRONTMATTER_NAME_RE = re.compile(r"^name:\s*(.+?)\s*$", re.MULTILINE)

# Text scan. Tight on purpose: each pattern names something a script-free
# edition cannot honour. ``requirements.txt`` is skipped only when the line
# negates it ("no requirements.txt"), which describes the absence of Python.
TEXT_SCAN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("reference to scripts/", re.compile(r"(?<![\w-])scripts/")),
    ("reference to python / python3", re.compile(r"\bpython3? ")),
    ("reference to pip install", re.compile(r"\bpip3? install\b")),
    ("reference to uv run", re.compile(r"\buv run\b")),
    (
        "reference to requirements.txt",
        re.compile(r"(?<![Nn]o )(?<![Nn]o `)\brequirements\.txt"),
    ),
    ("reference to a .py file", re.compile(r"[\w./-]+\.py\b")),
    ("reference to subagent_type", re.compile(r"\bsubagent_type\b")),
    ("reference to an agent that is not bundled (agents/)", re.compile(r"(?<![\w-])agents/")),
)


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


def load_manifest(path: Path) -> dict:
    """Read and validate the edition manifest."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise EditionError([f"cannot read manifest {path}: {exc}"]) from exc
    except json.JSONDecodeError as exc:
        raise EditionError([f"manifest {path} is not valid JSON: {exc}"]) from exc

    errors: list[str] = []
    if not isinstance(data, dict):
        raise EditionError([f"manifest {path} must be a JSON object"])

    for key in ("name", "displayName", "version", "description"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            errors.append(f"manifest: '{key}' must be a non-empty string")
    if isinstance(data.get("name"), str) and not NAME_RE.match(data["name"]):
        errors.append(f"manifest: name '{data['name']}' must match {NAME_RE.pattern}")
    if isinstance(data.get("version"), str) and not VERSION_RE.match(data["version"]):
        errors.append(f"manifest: version '{data['version']}' must be MAJOR.MINOR.PATCH")

    keywords = data.get("keywords")
    if not isinstance(keywords, list) or not all(isinstance(k, str) and k for k in keywords):
        errors.append("manifest: 'keywords' must be a list of non-empty strings")

    skills = data.get("skills")
    if not isinstance(skills, list) or not skills:
        errors.append("manifest: 'skills' must be a non-empty list")
    else:
        seen: set[str] = set()
        for skill in skills:
            if not isinstance(skill, str) or not NAME_RE.match(skill):
                errors.append(f"manifest: invalid skill name {skill!r}")
            elif skill in seen:
                errors.append(f"manifest: duplicate skill '{skill}'")
            else:
                seen.add(skill)

    if errors:
        raise EditionError(errors)
    return data


# --- generated files ------------------------------------------------------------


def _json_text(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def plugin_json(manifest: dict) -> dict:
    return {
        "name": manifest["name"],
        "version": manifest["version"],
        "description": manifest["description"],
        "author": dict(AUTHOR),
        "homepage": HOMEPAGE,
        "repository": REPOSITORY,
        "license": LICENSE_ID,
        "keywords": list(manifest["keywords"]),
    }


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


# --- source collection ----------------------------------------------------------


def _skill_name(skill_md: Path) -> str | None:
    match = FRONTMATTER_RE.match(skill_md.read_text(encoding="utf-8", errors="replace"))
    if not match:
        return None
    name = FRONTMATTER_NAME_RE.search(match.group(1))
    if not name:
        return None
    return name.group(1).strip().strip("\"'")


def _copy_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    shutil.copymode(source, destination)


def _copy_skill(skill: str, source_root: Path, plugin_root: Path, errors: list[str]) -> None:
    skill_dir = source_root / "skills" / skill
    if not skill_dir.is_dir():
        errors.append(f"skill '{skill}' does not exist at skills/{skill}")
        return
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        errors.append(f"skill '{skill}' is missing skills/{skill}/SKILL.md")
        return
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

    for path in iter_package_files(skill_dir):
        relative = path.relative_to(skill_dir)
        if path.is_symlink() or not edition_should_include(relative):
            continue
        _copy_file(path, plugin_root / "skills" / skill / relative)


# --- validation -----------------------------------------------------------------


def _iter_tree(root: Path) -> list[Path]:
    """All paths under ``root`` without following symlinks, in sorted order."""
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for name in dirnames + sorted(filenames):
            found.append(Path(dirpath) / name)
    return sorted(found, key=lambda p: p.relative_to(root).as_posix())


def scan_text(path: Path, display: str) -> list[str]:
    """Return ``display:line: message`` for each forbidden reference in a text file."""
    hits: list[str] = []
    text = path.read_text(encoding="utf-8", errors="replace")
    for number, line in enumerate(text.splitlines(), start=1):
        for label, pattern in TEXT_SCAN_PATTERNS:
            if pattern.search(line):
                hits.append(f"{display}:{number}: {label}")
    return hits


def validate_tree(root: Path) -> list[str]:
    """Validate the output tree: file types, modes, symlinks and forbidden names."""
    errors: list[str] = []
    for path in _iter_tree(root):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            errors.append(f"{relative}: symlink is not allowed")
            continue
        if path.is_dir():
            if path.name in FORBIDDEN_DIR_NAMES:
                errors.append(f"{relative}/: directory '{path.name}/' is not allowed")
            continue
        if path.name in FORBIDDEN_FILE_NAMES:
            errors.append(f"{relative}: '{path.name}' (MCP server config) is not allowed")
        if path.name not in ALLOWED_FILE_NAMES and path.suffix.lower() not in ALLOWED_EXTENSIONS:
            errors.append(f"{relative}: file extension is not allowed in the directory edition")
        if os.name != "nt" and path.stat().st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH):
            errors.append(f"{relative}: executable bit is set")
    return errors


def validate_skill_text(root: Path, plugin_name: str, skills: list[str]) -> list[str]:
    errors: list[str] = []
    for skill in skills:
        skill_root = root / "plugins" / plugin_name / "skills" / skill
        if not skill_root.is_dir():
            continue
        for path in _iter_tree(skill_root):
            if path.is_symlink() or not path.is_file():
                continue
            if path.suffix.lower() in TEXT_EXTENSIONS:
                errors.extend(scan_text(path, path.relative_to(root).as_posix()))
    return errors


# --- build ----------------------------------------------------------------------


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _stage(manifest: dict, source_root: Path, stage: Path) -> list[str]:
    """Assemble the edition into ``stage`` and return every validation error."""
    errors: list[str] = []
    name = manifest["name"]
    plugin_root = stage / "plugins" / name

    for skill in manifest["skills"]:
        _copy_skill(skill, source_root, plugin_root, errors)

    _write_text(plugin_root / ".claude-plugin" / "plugin.json", _json_text(plugin_json(manifest)))
    _write_text(
        stage / ".claude-plugin" / "marketplace.json", _json_text(marketplace_json(manifest))
    )
    _write_text(stage / "README.md", readme_text(manifest))

    license_file = source_root / "LICENSE"
    if license_file.is_file():
        shutil.copyfile(license_file, stage / "LICENSE")
    else:
        errors.append("LICENSE is missing from the repository root")

    logo = source_root / "assets" / "logo.png"
    if logo.is_file():
        (plugin_root / "assets").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(logo, plugin_root / "assets" / "logo.png")

    errors.extend(validate_tree(stage))
    errors.extend(validate_skill_text(stage, name, manifest["skills"]))
    return errors


def _out_dir_problem(out: Path) -> str | None:
    if out.exists() and not out.is_dir():
        return f"output path {out} exists and is not a directory"
    if out.is_dir() and any(out.iterdir()):
        return f"output directory {out} is not empty"
    return None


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
        errors = _stage(manifest, source_root, stage)
        if errors:
            raise EditionError(errors)
        out.mkdir(parents=True, exist_ok=True)
        shutil.copytree(stage, out, dirs_exist_ok=True)


def validate_only(manifest_path: Path, *, source_root: Path = PROJECT_ROOT) -> None:
    """Build into a temporary directory and discard it."""
    with tempfile.TemporaryDirectory(prefix="directory-edition-check-") as tmp:
        build_edition(manifest_path, Path(tmp) / "edition", source_root=source_root)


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
    return parser


def _fail(errors: list[str]) -> int:
    for line in errors:
        print(f"Error: {line}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    source_root = args.source_root.resolve()
    try:
        if args.out is not None:
            build_edition(args.manifest, args.out, source_root=source_root)
            print(f"Built directory edition into {args.out}")
        elif args.check is not None:
            drift = check_edition(args.manifest, args.check, source_root=source_root)
            if drift:
                for line in drift:
                    print(f"Drift: {line}", file=sys.stderr)
                print(
                    f"Error: {args.check} differs from a fresh build "
                    "(rerun with --out to regenerate)",
                    file=sys.stderr,
                )
                return 1
            print("Directory edition is up to date")
        else:
            validate_only(args.manifest, source_root=source_root)
            print("Directory edition validates")
    except EditionError as exc:
        return _fail(exc.errors)
    return 0


if __name__ == "__main__":
    sys.exit(main())
