"""Shared JSON and integrity primitives for the search protocol."""

from __future__ import annotations

import hashlib
import json
import math


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def parse(data):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate JSON key")
        return obj

    def number(value):
        parsed = float(value)
        require(math.isfinite(parsed), "non-finite number")
        if parsed == 0:
            require(
                not any(d in "123456789" for d in value.lower().split("e")[0]), "numeric underflow"
            )
        return parsed

    return json.loads(data, object_pairs_hook=unique, parse_float=number, parse_constant=number)


def read(path, limit=64 << 20):
    require(path.is_file() and not path.is_symlink(), f"expected a regular local file: {path.name}")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    require(0 < len(data) <= limit, f"empty or oversized file: {path.name}")
    return data.decode("utf-8")


def read_json(path, limit=64 << 20):
    return parse(read(path, limit))


def write_bytes(path, data):
    """Replace one file atomically, using the destination's own filesystem."""
    from pathlib import Path
    from tempfile import NamedTemporaryFile

    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
        except OSError:
            stream.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def write_json(path, obj):
    write_bytes(path, canonical(obj) + b"\n")


def write_lines(path, rows):
    write_bytes(path, b"".join(canonical(r) + b"\n" for r in rows))
