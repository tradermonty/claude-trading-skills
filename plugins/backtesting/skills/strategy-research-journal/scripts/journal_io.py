"""Strict JSON, canonical bytes, hashing, time parsing and safe file reads.

Everything read here is untrusted data. Nothing is executed or imported from it.
"""

from __future__ import annotations

import errno
import hashlib
import json
import math
import os
import re
import stat
from datetime import date, datetime, timezone

MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_INT = 10**12

PATH_RE = re.compile(r"^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
ZERO_HASH = "0" * 64


class Rejected(Exception):
    """An input was rejected (CLI exit code 2). Nothing was written."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code + (": " + detail if detail else ""))
        self.code = code
        self.detail = detail


class StoreError(Exception):
    """A store or I/O condition stops the command (CLI exit code 1)."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code + (": " + detail if detail else ""))
        self.code = code
        self.detail = detail


class JsonRejected(ValueError):
    """Strict JSON loading rejected the document."""


# ---------------------------------------------------------------------------
# Strict JSON and canonical bytes
# ---------------------------------------------------------------------------


def _reject_constant(name: str):
    raise JsonRejected("non-finite JSON constant: " + name)


def _unique_pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise JsonRejected("duplicate JSON key")
        out[key] = value
    return out


def _require_utf8(text: str) -> None:
    """Reject strings that cannot be encoded as UTF-8 (lone surrogates)."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise JsonRejected("string is not valid Unicode text") from None


def require_utf8_text(text: str, what: str = "argument") -> str:
    """Return ``text`` or raise Rejected when it cannot be encoded as UTF-8."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise Rejected("usage", what + " is not valid UTF-8 text") from None
    return text


def scan_finite(obj) -> None:
    """Iteratively require every number to be finite."""
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, bool):
            continue
        if isinstance(cur, float):
            if not math.isfinite(cur):
                raise JsonRejected("non-finite number")
        elif isinstance(cur, int):
            try:
                ok = math.isfinite(float(cur))
            except (OverflowError, ValueError):
                ok = False
            if not ok:
                raise JsonRejected("number out of range")
        elif isinstance(cur, str):
            _require_utf8(cur)
        elif isinstance(cur, dict):
            for key in cur:
                _require_utf8(key)
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)


def strict_loads(text: str):
    """Parse JSON rejecting NaN/Infinity, duplicate keys and out-of-range numbers."""
    try:
        obj = json.loads(text, parse_constant=_reject_constant, object_pairs_hook=_unique_pairs)
    except JsonRejected:
        raise
    except (ValueError, RecursionError, UnicodeError) as exc:
        raise JsonRejected("invalid JSON: " + type(exc).__name__) from exc
    scan_finite(obj)
    return obj


def strict_loads_bytes(raw: bytes):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise JsonRejected("not valid UTF-8") from exc
    return strict_loads(text)


def canonical_bytes(obj) -> bytes:
    """Canonical JSON bytes, one line, without the trailing newline."""
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def pretty_bytes(obj) -> bytes:
    """Stable human-readable JSON for reports: indent 2, sorted keys, trailing newline."""
    text = json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False)
    return (text + "\n").encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def int_total(values) -> int:
    """Exact integer total (the scripts never call the builtin sum)."""
    out = 0
    for value in values:
        out += value
    return out


def json_depth(obj, limit: int = 64) -> int:
    """Maximum nesting depth, computed iteratively (a scalar has depth 0)."""
    best = 0
    stack = [(obj, 0)]
    while stack:
        cur, depth = stack.pop()
        best = max(best, depth)
        if best > limit:
            return best
        if isinstance(cur, dict):
            stack.extend((v, depth + 1) for v in cur.values())
        elif isinstance(cur, list):
            stack.extend((v, depth + 1) for v in cur)
    return best


# ---------------------------------------------------------------------------
# Time
# ---------------------------------------------------------------------------


def valid_date(text) -> bool:
    if not isinstance(text, str) or not DATE_RE.fullmatch(text):
        return False
    try:
        date(int(text[0:4]), int(text[5:7]), int(text[8:10]))
    except ValueError:
        return False
    return True


def valid_datetime(text) -> bool:
    if not isinstance(text, str) or not DATETIME_RE.fullmatch(text):
        return False
    try:
        datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def valid_when(text) -> bool:
    return valid_date(text) or valid_datetime(text)


def when_key(text: str):
    """Sort key: (date, time). A date-only value sorts after every datetime that day."""
    if len(text) == 10:
        return (text, "~")
    return (text[:10], text[11:19])


def when_date(text: str) -> str:
    return text[:10]


def when_after(a: str, b: str) -> str:
    """Is ``a`` after ``b``? Returns ``yes``, ``no`` or ``ambiguous`` (same-day date-only)."""
    da, db = a[:10], b[:10]
    if da != db:
        return "yes" if da > db else "no"
    if len(a) == 10 or len(b) == 10:
        return "ambiguous"
    return "yes" if a > b else "no"


def recorded_not_before(occurred: str, recorded: str) -> bool:
    """``occurred_at`` <= ``recorded_at`` (a date means any time that day)."""
    if len(occurred) == 10:
        return occurred <= recorded[:10]
    return occurred <= recorded


def parse_as_of(text: str) -> str:
    """Normalize an as-of bound to a UTC datetime string (a bare date means end of day)."""
    if valid_date(text):
        return text + "T23:59:59Z"
    if valid_datetime(text):
        return text
    raise Rejected("as_of_invalid", "use YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ")


def system_clock() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# Safe reads
# ---------------------------------------------------------------------------


def read_regular_fd(path: str, cap: int, follow_symlinks: bool = True):
    """Open ``path`` and return (reason, bytes). reason is None on success."""
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
    if not follow_symlinks:
        flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1)) and not follow_symlinks:
            return "symlink_rejected", b""
        return "unreadable", b""
    try:
        try:
            st = os.fstat(fd)
        except OSError:
            return "unreadable", b""
        if not stat.S_ISREG(st.st_mode):
            return "not_regular_file", b""
        if st.st_size > cap:
            return "too_large", b""
        chunks = []
        remaining = cap + 1
        try:
            while remaining > 0:
                chunk = os.read(fd, min(remaining, 1 << 20))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
        except OSError:
            return "unreadable", b""
        data = b"".join(chunks)
        if len(data) > cap:
            return "too_large", b""
        return None, data
    finally:
        os.close(fd)


def read_input_file(path: str):
    """Read a user-named input (a file path or ``-`` for stdin) as bytes."""
    if path == "-":
        import sys

        data = sys.stdin.buffer.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise Rejected("input_unreadable", "too_large")
        return data
    reason, data = read_regular_fd(path, MAX_FILE_BYTES, follow_symlinks=True)
    if reason is not None:
        raise Rejected("input_unreadable", reason)
    return data


def hash_evidence(root: str, rel_path: str):
    """Hash one evidence file under ``root`` with an lstat walk. Returns (sha256, bytes).

    The file contents are never parsed or stored. Symlinks are refused.
    """
    if not isinstance(rel_path, str) or not PATH_RE.fullmatch(rel_path):
        raise Rejected("evidence_path_invalid", "path must be relative")
    parts = rel_path.split("/")
    if any(p in (".", "..") for p in parts):
        raise Rejected("evidence_path_invalid", "path must be relative")
    cur = root
    for part in parts:
        cur = os.path.join(cur, part)
        try:
            st = os.lstat(cur)
        except OSError:
            raise Rejected("evidence_unreadable", rel_path) from None
        if stat.S_ISLNK(st.st_mode):
            raise Rejected("evidence_symlink_rejected", rel_path)
    reason, data = read_regular_fd(cur, MAX_FILE_BYTES, follow_symlinks=False)
    if reason is not None:
        raise Rejected("evidence_" + reason, rel_path)
    return sha256_hex(data), len(data)
