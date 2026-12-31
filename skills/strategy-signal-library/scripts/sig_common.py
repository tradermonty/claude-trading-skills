"""Bounded, deterministic local inputs for the daily signal library."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

MAX_FILE = 64 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(obj):
    return json.dumps(obj, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def canonical_hash(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def parse_json(data: bytes, field: str) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"{field}: duplicate JSON key")
            result[key] = value
        return result

    def finite(text):
        number = float(text)
        require(math.isfinite(number), f"{field}: non-finite number")
        if number == 0 and re.search(r"[1-9]", text.lower().split("e")[0]):
            raise ValueError(f"{field}: numeric underflow")
        return number

    try:
        parsed = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=unique,
            parse_constant=finite,
            parse_float=finite,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f"{field}: expected UTF-8 JSON") from exc
    require(isinstance(parsed, dict), f"{field}: expected a JSON object")
    return parsed


def read_file(path: Path, field: str, limit=MAX_FILE):
    require(path.is_file() and not path.is_symlink(), f"{field}: need a regular local file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(0 < len(data) <= limit, f"{field}: empty or too large")
    return data


def read_local(root: Path, spec: dict, field: str) -> bytes:
    require(
        isinstance(spec, dict) and set(spec) == {"path", "sha256"}, f"{field}: need path and sha256"
    )
    name = spec["path"]
    require(
        isinstance(name, str)
        and name
        and "\x00" not in name
        and "\\" not in name
        and ":" not in name
        and not Path(name).is_absolute()
        and ".." not in Path(name).parts,
        f"{field}.path: expected a relative local path",
    )
    path = root
    for part in Path(name).parts:
        path = path / part
        require(not path.is_symlink(), f"{field}.path: symbolic links are not supported")
    digest = spec["sha256"]
    require(
        isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest),
        f"{field}.sha256: required",
    )
    data = read_file(path, field + ".path")
    require(hashlib.sha256(data).hexdigest() == digest, f"{field}.sha256: data digest mismatch")
    return data
