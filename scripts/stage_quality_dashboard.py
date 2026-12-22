"""Bind publication to the three validated files from the read-only refresh job."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

FILES = (
    "assets/quality-dashboard-sources.json",
    "en/quality-dashboard.md",
    "ja/quality-dashboard.md",
)


def read_files(root: Path) -> dict[str, bytes]:
    data = {}
    for name in FILES:
        path = root / name
        if not path.is_file() or path.resolve() != root.resolve() / name:
            raise ValueError("Expected a regular dashboard file")
        content = path.read_bytes()
        text = content.decode("utf-8")
        if not text.strip() or "\x00" in text:
            raise ValueError("Invalid dashboard text")
        data[name] = content
    if not isinstance(json.loads(data[FILES[0]]), dict):
        raise ValueError("Expected a dashboard snapshot object")
    return data


def fingerprint(data: dict[str, bytes]) -> str:
    digest = hashlib.sha256()
    for name in FILES:
        digest.update(hashlib.sha256(data[name]).digest())
    return digest.hexdigest()


def stage(source: Path, expected: str, docs: Path) -> None:
    # The common upload root is docs/. Never derive destinations from the download.
    allowed = set(FILES) | {Path(name).parent.as_posix() for name in FILES}
    if (
        source.is_symlink()
        or {p.relative_to(source).as_posix() for p in source.rglob("*")} != allowed
    ):
        raise ValueError("Unexpected dashboard artifact paths")
    data = read_files(source)
    if fingerprint(data) != expected:
        raise ValueError("Dashboard artifact differs from validated output")
    for name in FILES:
        target = docs / name
        if not target.is_file() or target.resolve() != docs.absolute() / name:
            raise ValueError("Unsafe dashboard destination")
    for name in FILES:
        (docs / name).write_bytes(data[name])


if __name__ == "__main__":
    if len(sys.argv) == 1:
        print(fingerprint(read_files(Path("docs"))))
    else:
        source, expected = sys.argv[1:]
        stage(Path(source), expected, Path("docs"))
