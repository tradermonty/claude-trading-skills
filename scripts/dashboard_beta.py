"""Measure uninterrupted beta periods from the published catalog's Git history."""

from __future__ import annotations

import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml
from validate_skills_index import VALID_STATUSES

INDEX = "skills-index.yaml"


class _CatalogLoader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
    """Reject ambiguous history, including duplicate status keys."""

    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep=deep)
        if len(result) != len(node.value):
            raise ValueError("duplicate catalog key")
        return result


def _beta_ids(content: bytes) -> set[str]:
    rows = yaml.load(content, Loader=_CatalogLoader)["skills"]  # nosec B506  # safe loader with duplicate key checks
    if not isinstance(rows, list):
        raise ValueError("invalid catalog")
    statuses = {}
    for row in rows:
        sid, status = row["id"], row["status"]
        if (
            not isinstance(sid, str)
            or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", sid)
            or sid in statuses
            or status not in VALID_STATUSES
        ):
            raise ValueError("inconsistent catalog entry")
        statuses[sid] = status
    return {sid for sid, status in statuses.items() if status == "beta"}


def _git(root: Path, *args: str) -> bytes:
    return subprocess.run(  # nosec B607  # use Git from the developer PATH
        ["git", *args],
        cwd=root,
        capture_output=True,
        check=True,
        timeout=15,
        env={key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
    ).stdout


def beta_since(root: Path, commit: str, ids: set[str]) -> dict[str, str]:
    """Return UTC entry dates only when a preceding non-beta catalog is observed."""
    dates: dict[str, str] = {}
    if not ids or not re.fullmatch(r"[0-9a-f]{40}", commit):
        return dates
    try:
        if _git(root, "rev-parse", "--is-shallow-repository").strip() != b"false":
            return dates
        _git(root, "diff", "--quiet", "--no-ext-diff", commit, "--", INDEX)
        # Main sees a new skill at merge time. Walk only first-parent catalog changes,
        # newest first, so a previous, separate beta period cannot extend this one.
        log = _git(root, "log", "--first-parent", "--format=%H %ct", commit, "--", INDEX)
        pending = ids.copy()
        newer_date = None
        for line in log.decode().splitlines():
            revision, timestamp = line.split()
            active = _beta_ids(_git(root, "show", f"{revision}:{INDEX}"))
            if newer_date is not None:
                for sid in pending - active:
                    dates[sid] = newer_date
            pending &= active
            if not pending:
                break
            newer_date = datetime.fromtimestamp(int(timestamp), timezone.utc).date().isoformat()
    except (
        OSError,
        subprocess.SubprocessError,
        yaml.YAMLError,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
    ):
        # Never bridge gaps in the catalog. Keep transitions already proven above a gap.
        return dates
    return dates
