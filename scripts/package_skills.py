#!/usr/bin/env python3
"""Build distributable .skill archives from source skill directories.

Distribution packages intentionally exclude tests and local build artifacts.
Keep only explicitly public .env.example and .env.template files among dotenv
variants. Never put credentials in these templates. Coverage data and local
environment files are excluded at every depth, including in plugin copies.
"""

from __future__ import annotations

import argparse
import functools
import lzma
import os
import stat
import subprocess
import zlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SKILLS_DIR = PROJECT_ROOT / "skills"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "skill-packages"
FIXED_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

EXCLUDED_DIR_NAMES = {"tests", "__pycache__", ".pytest_cache"}
EXCLUDED_FILE_NAMES = {".DS_Store"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo"}

# Windows os.stat() never reports the exec bit on .py files, so there the git
# index (core.fileMode=false) is the only record of which scripts are 100755.
FILESYSTEM_TRACKS_EXEC_BIT = os.name != "nt"

# Manifest required for every skill with executable scripts (issue #330).
# Presence is enforced here; content is enforced by check_skill_deps.py.
REQUIREMENTS_FILE = "requirements.txt"


def should_include(relative_path: Path) -> bool:
    """Return True when a source path should be included in a .skill archive."""
    for component in relative_path.parts:
        name = component.casefold()
        if name in {".env", ".envrc", ".coverage"} or name.startswith((".coverage.", ".envrc.")):
            return False
        if name.startswith(".env.") and name not in {".env.example", ".env.template"}:
            return False
    if any(part in EXCLUDED_DIR_NAMES for part in relative_path.parts):
        return False
    if relative_path.name in EXCLUDED_FILE_NAMES:
        return False
    if relative_path.suffix in EXCLUDED_SUFFIXES:
        return False
    return True


def iter_package_files(skill_dir: Path) -> list[Path]:
    """List packageable files for a skill in deterministic archive order."""
    return sorted(
        (
            path
            for path in skill_dir.rglob("*")
            if path.is_file() and should_include(path.relative_to(skill_dir))
        ),
        key=lambda path: path.relative_to(skill_dir).as_posix(),
    )


@functools.cache
def _git_executable_paths(directory: Path) -> frozenset[Path]:
    """Resolved paths under ``directory`` that the git index records as 100755.

    Empty when git is unavailable or ``directory`` is not inside a work tree.
    """
    try:
        listing = subprocess.run(  # nosec B607  # use Git from the developer PATH
            ["git", "ls-files", "-s", "-z", "--", "."],
            cwd=directory,
            capture_output=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return frozenset()
    executables = set()
    for entry in listing.split(b"\0"):
        meta, _, name = entry.partition(b"\t")
        if meta.startswith(b"100755 "):
            executables.add((directory / os.fsdecode(name)).resolve())
    return frozenset(executables)


def _file_mode(source_path: Path, skill_dir: Path) -> int:
    """Permission bits to record for ``source_path`` in the archive."""
    mode = source_path.stat().st_mode & 0o777
    if not FILESYSTEM_TRACKS_EXEC_BIT and source_path.resolve() in _git_executable_paths(
        skill_dir.resolve()
    ):
        mode |= 0o111
    return mode


def _zip_info(archive_name: str, source_path: Path, skill_dir: Path) -> ZipInfo:
    info = ZipInfo(archive_name, FIXED_ZIP_DATE)
    info.compress_type = ZIP_DEFLATED
    info.external_attr = _file_mode(source_path, skill_dir) << 16
    return info


def _has_executable_scripts(skill_dir: Path) -> bool:
    """True when the skill ships packaged Python (mirrors check_skill_deps)."""
    scripts_dir = skill_dir / "scripts"
    if not scripts_dir.is_dir():
        return False
    return any(
        path.is_file()
        and path.name != "__init__.py"
        and "tests" not in path.relative_to(scripts_dir).parts
        for path in scripts_dir.rglob("*.py")
    )


def _require_dependency_manifest(skill_dir: Path) -> None:
    """Fail closed when an executable skill declares no dependencies."""
    if _has_executable_scripts(skill_dir) and not (skill_dir / REQUIREMENTS_FILE).is_file():
        raise ValueError(
            f"Missing {REQUIREMENTS_FILE} in {skill_dir} "
            "(every executable skill must declare runtime dependencies; see issue #330)"
        )


def package_skill(skill_dir: Path, output_dir: Path, *, dry_run: bool = False) -> Path:
    """Create one .skill archive and return its path."""
    skill_dir = skill_dir.resolve()
    output_dir = output_dir.resolve()

    if not skill_dir.is_dir():
        raise FileNotFoundError(f"Skill directory not found: {skill_dir}")
    if not (skill_dir / "SKILL.md").is_file():
        raise FileNotFoundError(f"Missing SKILL.md in {skill_dir}")
    _require_dependency_manifest(skill_dir)

    files = iter_package_files(skill_dir)
    if not files:
        raise ValueError(f"No packageable files found in {skill_dir}")

    output_path = output_dir / f"{skill_dir.name}.skill"
    if dry_run:
        return output_path

    output_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    try:
        with ZipFile(tmp_path, "w") as archive:
            for source_path in files:
                rel = source_path.relative_to(skill_dir)
                archive_name = f"{skill_dir.name}/{rel.as_posix()}"
                archive.writestr(
                    _zip_info(archive_name, source_path, skill_dir), source_path.read_bytes()
                )
        os.replace(tmp_path, output_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    return output_path


def _source_logical_contents(skill_dir: Path) -> dict[str, tuple[bytes, bool]]:
    """Logical archive contents from source: name -> (uncompressed bytes, exec bit)."""
    skill_dir = skill_dir.resolve()
    contents: dict[str, tuple[bytes, bool]] = {}
    for source_path in iter_package_files(skill_dir):
        rel = source_path.relative_to(skill_dir)
        name = f"{skill_dir.name}/{rel.as_posix()}"
        contents[name] = (
            source_path.read_bytes(),
            bool(_file_mode(source_path, skill_dir) & 0o111),
        )
    return contents


def _archive_logical_contents(
    archive_path: Path, expected_skill: str
) -> dict[str, tuple[bytes, bool]]:
    """Logical contents of a committed .skill: name -> (uncompressed bytes, exec bit).

    Compares logical content (not raw ZIP_DEFLATED bytes) so the gate does not
    flap when the local and CI zlib versions compress the same input differently.
    """
    contents: dict[str, tuple[bytes, bool]] = {}
    with ZipFile(archive_path) as archive:
        for info in archive.infolist():
            name = info.filename
            parts = name.split("/")
            if (
                name in contents
                or info.is_dir()
                or "\\" in name
                or any(ord(char) < 32 or ord(char) == 127 for char in name)
                or len(parts) < 2
                or parts[0] != expected_skill
                or any(part in {"", ".", ".."} for part in parts)
                or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
            ):
                raise ValueError(f"Unsafe or duplicate archive member: {name!r}")
            exec_bit = bool((info.external_attr >> 16) & 0o111)
            try:
                data = archive.read(info)
            except (
                RuntimeError,
                NotImplementedError,
                EOFError,
                zlib.error,
                lzma.LZMAError,
            ) as exc:
                raise ValueError(f"Unreadable archive member: {name!r}") from exc
            contents[name] = (data, exec_bit)
    return contents


def check_skill(skill_dir: Path, output_dir: Path) -> bool:
    """Return True when the committed .skill matches what packaging would produce."""
    try:
        _require_dependency_manifest(skill_dir.resolve())
    except ValueError as exc:
        print(f"DRIFT: {skill_dir.resolve().name}: {exc}")
        return False
    archive_path = output_dir.resolve() / f"{skill_dir.resolve().name}.skill"
    if not archive_path.is_file():
        return False
    try:
        return _source_logical_contents(skill_dir) == _archive_logical_contents(
            archive_path, skill_dir.resolve().name
        )
    except (BadZipFile, OSError, ValueError) as exc:
        print(f"DRIFT: {archive_path}: {exc}")
        return False


def discover_skill_dirs(skills_dir: Path) -> list[Path]:
    """Return source skill directories that contain SKILL.md."""
    return sorted(
        (path.parent for path in skills_dir.glob("*/SKILL.md")),
        key=lambda path: path.name,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build .skill archives while excluding tests and local build artifacts."
    )
    parser.add_argument(
        "--skill",
        action="append",
        help="Skill name to package. May be repeated. Defaults to all skills.",
    )
    parser.add_argument(
        "--skills-dir",
        type=Path,
        default=DEFAULT_SKILLS_DIR,
        help="Source skills directory.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for generated .skill archives.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print archives that would be generated without writing files.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify committed .skill archives match source (logical content); exit 1 on drift.",
    )
    return parser.parse_args()


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def main() -> int:
    args = parse_args()
    skills_dir = args.skills_dir.resolve()
    output_dir = args.output_dir.resolve()

    if args.skill:
        skill_dirs = [skills_dir / skill for skill in args.skill]
    else:
        skill_dirs = discover_skill_dirs(skills_dir)

    if not skill_dirs:
        raise SystemExit(f"No skills found in {skills_dir}")

    if args.check:
        drift = False
        for skill_dir in skill_dirs:
            archive_path = output_dir / f"{skill_dir.name}.skill"
            if check_skill(skill_dir, output_dir):
                print(f"OK: {_display_path(archive_path)} matches source")
            else:
                print(f"DRIFT: {_display_path(archive_path)} is stale; re-run package_skills.py")
                drift = True
        return 1 if drift else 0

    for skill_dir in skill_dirs:
        output_path = package_skill(skill_dir, output_dir, dry_run=args.dry_run)
        verb = "would write" if args.dry_run else "wrote"
        print(f"{verb}: {_display_path(output_path)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
