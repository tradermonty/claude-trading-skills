#!/usr/bin/env python3
"""Sync plugins/<theme>/skills/ from top-level skills/ per plugin manifests.

Codex (and installers that cache only the plugin directory) require skill paths
to resolve inside the plugin root. This script materializes packageable skill
files as regular copies under plugins/<theme>/skills/ (same exclusions as
package_skills.py: no tests or local build artifacts) and copies
assets/logo.png into each plugin's assets/ directory so plugins/ contains no
symlinks.

Membership source of truth: plugins/<theme>/.codex-plugin/plugin.json
``skills`` entries (must be ``./skills/<name>``). ``--check`` also compares the
"(N skills" count in each plugin description (Codex and Claude manifests, and
the plugin's entry in .claude-plugin/marketplace.json) with that list (#1073).

Usage::

    python3 scripts/sync_plugin_skills.py            # regenerate copies
    python3 scripts/sync_plugin_skills.py --check    # drift gate (exit 1)
    python3 scripts/sync_plugin_skills.py --dry-run  # print planned writes
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

from package_skills import PROJECT_ROOT, iter_package_files, should_include

DEFAULT_PLUGINS_DIR = PROJECT_ROOT / "plugins"
DEFAULT_SKILLS_DIR = PROJECT_ROOT / "skills"
DEFAULT_LOGO = PROJECT_ROOT / "assets" / "logo.png"
CODEX_MANIFEST = ".codex-plugin/plugin.json"
CLAUDE_MANIFEST = ".claude-plugin/plugin.json"
MARKETPLACE = ".claude-plugin/marketplace.json"
STATED_SKILL_COUNT = re.compile(r"\((\d+) skills\b")


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def _skill_name_from_manifest_path(raw: str) -> str:
    """Return skill name from a ``./skills/<name>`` manifest entry."""
    if not isinstance(raw, str) or not raw.startswith("./skills/"):
        raise ValueError(f"Unsupported plugin skill path (expected ./skills/<name>): {raw!r}")
    rest = raw[len("./skills/") :]
    if not rest or "/" in rest or "\\" in rest or rest in {".", ".."} or Path(rest).name != rest:
        raise ValueError(f"Unsupported plugin skill path (expected ./skills/<name>): {raw!r}")
    return rest


def discover_plugin_skill_map(plugins_dir: Path) -> dict[str, list[str]]:
    """Map theme directory name -> ordered skill names from Codex manifests."""
    mapping: dict[str, list[str]] = {}
    if not plugins_dir.is_dir():
        return mapping

    for theme_dir in sorted(plugins_dir.iterdir(), key=lambda p: p.name):
        if not theme_dir.is_dir() or theme_dir.is_symlink():
            continue
        manifest = theme_dir / CODEX_MANIFEST
        if not manifest.is_file() or manifest.is_symlink():
            continue
        data = json.loads(manifest.read_text(encoding="utf-8"))
        skills = data.get("skills")
        if not isinstance(skills, list) or not skills:
            raise ValueError(f"Missing skills list in {_display_path(manifest)}")
        names = [_skill_name_from_manifest_path(entry) for entry in skills]
        if len(names) != len(set(names)):
            raise ValueError(f"Duplicate skill entries in {_display_path(manifest)}")
        mapping[theme_dir.name] = names
    return mapping


def stated_skill_counts(plugins_dir: Path) -> list[tuple[Path, str, int]]:
    """(file, theme, N) for each plugin description that says "(N skills".

    Reads both manifests of every theme and the theme's entry (``source`` of
    ``./plugins/<theme>``) in the marketplace file beside ``plugins/``, when
    that file exists. A description without a count is not listed.
    """
    found: list[tuple[Path, str, list[str]]] = []
    for theme_dir in sorted(plugins_dir.iterdir(), key=lambda p: p.name):
        if not theme_dir.is_dir() or theme_dir.is_symlink():
            continue
        for name in (CODEX_MANIFEST, CLAUDE_MANIFEST):
            manifest = theme_dir / name
            if manifest.is_file() and not manifest.is_symlink():
                data = json.loads(manifest.read_text(encoding="utf-8"))
                found.append((manifest, theme_dir.name, [data.get("description")]))
    marketplace = plugins_dir.parent / MARKETPLACE
    if marketplace.is_file():
        data = json.loads(marketplace.read_text(encoding="utf-8"))
        for entry in data.get("plugins") or []:
            source = entry.get("source") if isinstance(entry, dict) else None
            if isinstance(source, str) and source.startswith("./plugins/"):
                found.append(
                    (marketplace, source.removeprefix("./plugins/"), [entry.get("description")])
                )
    counts = []
    for path, theme, (description,) in found:
        match = STATED_SKILL_COUNT.search(description) if isinstance(description, str) else None
        if match:
            counts.append((path, theme, int(match.group(1))))
    return counts


def check_stated_skill_counts(plugins_dir: Path, mapping: dict[str, list[str]]) -> bool:
    """Return True when every stated "(N skills" count matches the theme's Codex list."""
    try:
        counts = stated_skill_counts(plugins_dir)
    except (OSError, ValueError) as exc:
        print(f"DRIFT: plugin descriptions: {exc}", file=sys.stderr)
        return False
    ok = True
    for path, theme, stated in counts:
        listed = len(mapping.get(theme, []))
        if theme in mapping and stated != listed:
            print(
                f"DRIFT: {_display_path(path)} says {stated} skills for {theme}; "
                f"{theme}/{CODEX_MANIFEST} lists {listed}",
                file=sys.stderr,
            )
            ok = False
    return ok


def expected_skill_files(skill_dir: Path) -> dict[str, bytes]:
    """Relative path -> bytes for packageable skill content."""
    return {
        path.relative_to(skill_dir).as_posix(): path.read_bytes()
        for path in iter_package_files(skill_dir)
    }


def actual_skill_files(dest_dir: Path) -> dict[str, bytes] | None:
    """Relative path -> bytes for a materialized skill copy, or None if invalid."""
    if dest_dir.is_symlink() or not dest_dir.is_dir():
        return None
    contents: dict[str, bytes] = {}
    for path in sorted(dest_dir.rglob("*"), key=lambda p: p.as_posix()):
        if path.is_symlink():
            return None
        if not path.is_file():
            continue
        rel = path.relative_to(dest_dir)
        if not should_include(rel):
            # Non-packageable leftovers (tests, caches) count as drift.
            return None
        contents[rel.as_posix()] = path.read_bytes()
    return contents


def sync_skill_copy(skill_dir: Path, dest_dir: Path, *, dry_run: bool = False) -> None:
    """Replace ``dest_dir`` with a packageable copy of ``skill_dir``."""
    if not skill_dir.is_dir():
        raise FileNotFoundError(f"Skill directory not found: {skill_dir}")
    if not (skill_dir / "SKILL.md").is_file():
        raise FileNotFoundError(f"Missing SKILL.md in {skill_dir}")

    files = iter_package_files(skill_dir)
    if not files:
        raise ValueError(f"No packageable files found in {skill_dir}")

    if dry_run:
        return

    if dest_dir.exists() or dest_dir.is_symlink():
        if dest_dir.is_symlink() or dest_dir.is_file():
            dest_dir.unlink()
        else:
            shutil.rmtree(dest_dir)

    for source_path in files:
        rel = source_path.relative_to(skill_dir)
        target = dest_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_path, target, follow_symlinks=True)


def sync_logo(logo_src: Path, dest: Path, *, dry_run: bool = False) -> None:
    """Materialize a regular-file logo copy (never a symlink)."""
    if not logo_src.is_file() or logo_src.is_symlink():
        raise FileNotFoundError(f"Logo source not found: {logo_src}")
    if dry_run:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink() or dest.is_file():
        dest.unlink()
    elif dest.exists():
        shutil.rmtree(dest)
    shutil.copyfile(logo_src, dest, follow_symlinks=True)


def iter_symlinks(root: Path) -> list[Path]:
    """Return symlink paths under ``root`` (files or dirs)."""
    if not root.exists():
        return []
    found: list[Path] = []
    if root.is_symlink():
        return [root]
    for path in root.rglob("*"):
        if path.is_symlink():
            found.append(path)
    return found


def check_plugins(
    *,
    plugins_dir: Path,
    skills_dir: Path,
    logo_src: Path,
) -> bool:
    """Return True when plugin skill copies and logos match sources with no symlinks."""
    ok = True
    try:
        mapping = discover_plugin_skill_map(plugins_dir)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"DRIFT: plugin manifests: {exc}", file=sys.stderr)
        return False

    if not mapping:
        print(f"DRIFT: no plugin manifests under {_display_path(plugins_dir)}", file=sys.stderr)
        return False

    if not logo_src.is_file() or logo_src.is_symlink():
        print(f"DRIFT: missing logo source {_display_path(logo_src)}", file=sys.stderr)
        return False
    logo_bytes = logo_src.read_bytes()

    if not check_stated_skill_counts(plugins_dir, mapping):
        ok = False

    for theme, skill_names in mapping.items():
        theme_dir = plugins_dir / theme
        skills_root = theme_dir / "skills"
        logo_dest = theme_dir / "assets" / "logo.png"

        for link in iter_symlinks(theme_dir):
            print(f"DRIFT: symlink under plugin root: {_display_path(link)}", file=sys.stderr)
            ok = False

        if (
            logo_dest.is_symlink()
            or not logo_dest.is_file()
            or logo_dest.read_bytes() != logo_bytes
        ):
            print(
                f"DRIFT: {_display_path(logo_dest)} is stale; "
                "re-run python3 scripts/sync_plugin_skills.py",
                file=sys.stderr,
            )
            ok = False
        else:
            print(f"OK: {_display_path(logo_dest)} matches source", file=sys.stderr)

        expected_names = set(skill_names)
        actual_names: set[str] = set()
        if skills_root.is_dir() and not skills_root.is_symlink():
            actual_names = {path.name for path in skills_root.iterdir()}
        elif skills_root.exists() or skills_root.is_symlink():
            print(
                f"DRIFT: {_display_path(skills_root)} must be a regular directory", file=sys.stderr
            )
            ok = False

        extras = sorted(actual_names - expected_names)
        missing = sorted(expected_names - actual_names)
        for name in extras:
            print(
                f"DRIFT: unexpected skill copy {_display_path(skills_root / name)}",
                file=sys.stderr,
            )
            ok = False
        for name in missing:
            print(
                f"DRIFT: missing skill copy {_display_path(skills_root / name)}; "
                "re-run python3 scripts/sync_plugin_skills.py",
                file=sys.stderr,
            )
            ok = False

        for name in skill_names:
            src = skills_dir / name
            dest = skills_root / name
            try:
                expected = expected_skill_files(src)
            except OSError as exc:
                print(f"DRIFT: {_display_path(src)}: {exc}", file=sys.stderr)
                ok = False
                continue
            if not expected:
                print(f"DRIFT: no packageable files in {_display_path(src)}", file=sys.stderr)
                ok = False
                continue
            actual = actual_skill_files(dest)
            if actual == expected:
                print(f"OK: {_display_path(dest)} matches source", file=sys.stderr)
            else:
                print(
                    f"DRIFT: {_display_path(dest)} is stale; "
                    "re-run python3 scripts/sync_plugin_skills.py",
                    file=sys.stderr,
                )
                ok = False

    return ok


def sync_plugins(
    *,
    plugins_dir: Path,
    skills_dir: Path,
    logo_src: Path,
    dry_run: bool = False,
) -> int:
    """Regenerate plugin skill copies and logos. Return process exit code."""
    mapping = discover_plugin_skill_map(plugins_dir)
    if not mapping:
        raise SystemExit(f"No plugin manifests found under {plugins_dir}")

    for theme, skill_names in mapping.items():
        theme_dir = plugins_dir / theme
        skills_root = theme_dir / "skills"
        logo_dest = theme_dir / "assets" / "logo.png"

        # Drop skill entries not listed in the manifest (including old symlinks).
        if skills_root.exists() or skills_root.is_symlink():
            if skills_root.is_symlink():
                if not dry_run:
                    skills_root.unlink()
            elif skills_root.is_dir():
                keep = set(skill_names)
                for child in list(skills_root.iterdir()):
                    if child.name not in keep:
                        verb = "would remove" if dry_run else "removed"
                        print(f"{verb}: {_display_path(child)}")
                        if not dry_run:
                            if child.is_symlink() or child.is_file():
                                child.unlink()
                            else:
                                shutil.rmtree(child)

        sync_logo(logo_src, logo_dest, dry_run=dry_run)
        verb = "would write" if dry_run else "wrote"
        print(f"{verb}: {_display_path(logo_dest)}")

        for name in skill_names:
            src = skills_dir / name
            dest = skills_root / name
            sync_skill_copy(src, dest, dry_run=dry_run)
            print(f"{verb}: {_display_path(dest)}")

    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sync plugins/<theme>/skills/ copies from top-level skills/."
    )
    parser.add_argument(
        "--plugins-dir",
        type=Path,
        default=DEFAULT_PLUGINS_DIR,
        help="Plugins directory (default: repository plugins/).",
    )
    parser.add_argument(
        "--skills-dir",
        type=Path,
        default=DEFAULT_SKILLS_DIR,
        help="Source skills directory (default: repository skills/).",
    )
    parser.add_argument(
        "--logo",
        type=Path,
        default=DEFAULT_LOGO,
        help="Logo source copied into each plugin assets/ directory.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print paths that would be written without changing files.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify plugin skill copies match source; exit 1 on drift.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    plugins_dir = args.plugins_dir.resolve()
    skills_dir = args.skills_dir.resolve()
    logo_src = args.logo.resolve()

    if args.check:
        return (
            0
            if check_plugins(plugins_dir=plugins_dir, skills_dir=skills_dir, logo_src=logo_src)
            else 1
        )

    return sync_plugins(
        plugins_dir=plugins_dir,
        skills_dir=skills_dir,
        logo_src=logo_src,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
