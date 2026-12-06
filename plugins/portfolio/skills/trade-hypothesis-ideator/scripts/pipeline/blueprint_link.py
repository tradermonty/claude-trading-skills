"""Check a card's reference against the current, independently stored blueprint."""

from __future__ import annotations

import errno
import json
import re
from pathlib import Path

_REF_FIELDS = {"hypothesis_id", "path", "specification_sha256"}


def validate_ref_shape(card: dict) -> list[str]:
    """Validate only the reference envelope. Stored checks are never evidence."""
    if "blueprint_ref" not in card:
        return ["blueprint_check requires blueprint_ref"] if "blueprint_check" in card else []
    if not isinstance(card.get("hypothesis_id"), str):
        return ["blueprint_ref requires a string card hypothesis_id"]
    ref = card["blueprint_ref"]
    if not isinstance(ref, dict) or set(ref) != _REF_FIELDS:
        return ["blueprint_ref must contain only hypothesis_id, path and specification_sha256"]
    if any(not isinstance(v, str) or not v.strip() for v in ref.values()):
        return ["blueprint_ref fields must be nonempty strings"]
    if not re.fullmatch("[a-f0-9]{64}", ref["specification_sha256"]):
        return ["blueprint_ref.specification_sha256 must be 64 lowercase hex digits"]
    return []


def safe_report_paths(directory: Path, path: str, *destinations: Path) -> bool:
    """Never replace the source, even when a contradictory ID prevents a check."""
    try:
        for dest in destinations:
            if dest.is_symlink() or (
                dest.exists() and (not dest.is_file() or dest.stat().st_nlink > 1)
            ):
                return False
        # Avoid resolving network paths and malformed references.
        if not path.isprintable() or path.startswith("//") or "\\" in path or ":" in path:
            return not any(dest.exists() for dest in destinations)
        target = (directory / path).resolve()
        return all(dest.resolve() != target for dest in destinations)
    except (OSError, RuntimeError, ValueError):
        return False


def check_blueprint_ref(card: dict, directory: Path) -> dict:
    """Recheck a linked card even when it already carries a blueprint_check."""
    errors = validate_ref_shape(card)
    result = {
        "readiness": "invalid",
        "execution_support": "unsupported",
        "specification_sha256": None,
        "errors": errors,
        "warnings": [],
    }
    if errors:
        return result
    ref = card["blueprint_ref"]
    if card.get("hypothesis_id") != ref["hypothesis_id"]:
        errors.append("blueprint_ref.hypothesis_id differs from the card ID")
        return result

    path = ref["path"]
    if (
        not path.isprintable()
        or path.startswith("/")
        or "\\" in path
        or ":" in path
        or ".." in path.split("/")
    ):
        errors.append("blueprint_ref.path must be a relative path within the blueprint directory")
        return result

    try:
        root = directory.resolve()
        target = (root / path).resolve()
        if not target.is_relative_to(root):
            errors.append("blueprint_ref.path resolves outside the blueprint directory")
            return result
        if target.exists() and not target.is_file():
            errors.append("blueprint_ref.path must resolve to a regular file")
            return result
        raw = target.read_bytes()
    except RuntimeError:
        errors.append("blueprint_ref.path contains a symlink loop")
        return result
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            errors.append("blueprint_ref.path contains a symlink loop")
            return result
        result["readiness"] = "requires_resolution"
        result["warnings"].append("Referenced blueprint is missing or unreadable")
        return result

    from toolkit import validate_bytes

    check = validate_bytes(raw, profile="composer")
    result["specification_sha256"] = digest = check["specification_sha256"]
    for issue in check["warnings"]:
        prefix = "Blocking: " if issue["blocking"] else ""
        result["warnings"].append(f"{prefix}{issue['path']}: {issue['message']}")
    errors.extend(f"{issue['path']}: {issue['message']}" for issue in check["errors"])
    if digest != ref["specification_sha256"]:
        errors.append("blueprint_ref.specification_sha256 differs from the current specification")
    if not check["errors"]:
        blueprint = json.loads(raw)
        if blueprint.get("hypothesis_id", ref["hypothesis_id"]) != ref["hypothesis_id"]:
            errors.append("Blueprint hypothesis_id differs from the card ID")
    result["readiness"] = "invalid" if errors else check["readiness"]
    return result


def _code(text: str) -> str:
    """Render diagnostics and file names literally, even untrusted ones."""
    clean = "".join(c if c.isprintable() else repr(c)[1:-1] for c in text)
    ticks = "`" * (1 + max(map(len, re.findall(r"`+", clean)), default=0))
    return f"{ticks} {clean} {ticks}"


def blueprint_report_lines(ref: dict, check: dict | None) -> list[str]:
    lines = [
        f"- Blueprint path (relative to blueprint directory): {_code(ref['path'])}",
        f"- Expected specification SHA-256: `{ref['specification_sha256']}`",
        "- Edge Phase I execution support: unsupported (YAML conversion disabled)",
    ]
    if not check:
        return lines + ["- Specification check: requires_resolution (recheck in Pass 2)"]
    lines.append(f"- Specification check (composer): {check['readiness']}")
    if check["specification_sha256"]:
        lines.append(f"- Current specification SHA-256: `{check['specification_sha256']}`")
    lines.extend(f"- Specification error: {_code(issue)}" for issue in check["errors"])
    lines.extend(f"- Specification warning: {_code(issue)}" for issue in check["warnings"])
    return lines
