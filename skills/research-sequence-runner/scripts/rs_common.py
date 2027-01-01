"""Strict local data, installed adapters and atomic writes for research sequences."""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import os
import sys
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile

PATH_PRECISION = 34  # Match strategy-robustness-tester's compounded paths.
SKILLS = Path(__file__).resolve().parents[2]
ADAPTERS = (
    "research-sequence-runner",
    "portfolio-complement-search",
    "strategy-portfolio-analyzer",
    "strategy-signal-library",
    "genetic-strategy-search",
    "strategy-robustness-tester",
    "strategy-research-journal",
    "trading-strategy-auditor",
)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def net_path(rates):
    """Keep compounding and the caller's limit comparisons in one decimal context."""
    peak = nav = Decimal(1)
    depth = Decimal(0)
    for rate in rates:
        nav *= 1 + Decimal(str(rate))
        require(math.isfinite(float(nav)) and nav > 0, "Invalid wealth path")
        peak = max(peak, nav)
        depth = max(depth, 1 - nav / peak)
    return nav - 1, depth


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def content(path):
    require(path.is_file() and not path.is_symlink(), f"Missing or unsafe file: {path.name}")
    with path.open("rb") as f:
        data = f.read(64 * 1024**2 + 1)
    require(len(data) <= 64 * 1024**2, f"File too large: {path.name}")
    return data


def sha(path):
    return hashlib.sha256(content(path)).hexdigest()


def parse(data):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "Duplicate JSON key")
        return obj

    def number(s):
        v = float(s)
        require(math.isfinite(v), "Non-finite JSON value")
        if v == 0:
            require(not any(c in "123456789" for c in s.lower().split("e")[0]), "Numeric underflow")
        return v

    return json.loads(data, object_pairs_hook=unique, parse_constant=number, parse_float=number)


def read(path):
    return parse(content(path).decode("utf-8"))


def sync_dir(path):
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def save(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        src = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except OSError:
            f.close()
            src.unlink(missing_ok=True)
            raise
    try:
        src.replace(path)
        sync_dir(path.parent)
    finally:
        src.unlink(missing_ok=True)


def write(path, obj):
    save(path, canonical(obj) + b"\n")


def base_versions(manifest, weights):
    """Bind funded sleeves by strategy version. Cash has no strategy input."""
    active = {name for name, weight in weights.items() if weight and name != "cash"}
    rows = [row for row in manifest["strategies"] if row["id"] in active]
    versions = {row["id"]: row["version"] for row in rows}
    require(len(rows) == len(active) and versions.keys() == active, "Invalid base strategies")
    return versions


def sibling(skill, module):
    """Only reviewed adapters call this function, using literal names."""
    scripts = SKILLS / skill / "scripts"
    target = scripts / (module + ".py")
    require(
        skill in ADAPTERS
        and module.isidentifier()
        and target.is_file()
        and target.resolve() == target,
        f"Install {skill} alongside research-sequence-runner",
    )
    sys.path.insert(0, str(scripts))
    try:
        imported = importlib.import_module(module)
    finally:
        sys.path.pop(0)
    require(Path(imported.__file__).resolve() == target, f"Unexpected module: {module}")
    return imported
