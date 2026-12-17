"""Safe file access, strict JSON and CSV helpers.

Copied from skills/trading-strategy-auditor/scripts/auditor_io.py at commit 10f69461 so that this
skill package is self-contained. test_auditor_parity.py guards against drift.

One documented divergence from the auditor (review of PR 1087, R01): ``read_csv_rows`` rejects any
data row whose column count differs from the header, and reports the line number. The auditor copy
lets the value column be read from a row that has extra fields, so an unquoted thousands separator
("1,000.00") is read as 1 and the remaining fields are ignored. Fixing the auditor is a follow-up.

Everything read here is untrusted data. Nothing is executed or imported from it.
"""

from __future__ import annotations

import csv
import errno
import hashlib
import io
import json
import math
import os
import re
import stat

MAX_ARTIFACT_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024
MAX_CSV_ROWS = 200_000

PATH_RE = re.compile(r"^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NUMBER_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")


class ManifestError(Exception):
    """The manifest file is unusable (CLI exit code 2)."""


class JsonRejected(ValueError):
    """Strict JSON loading rejected the document."""


# ---------------------------------------------------------------------------
# Strict JSON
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


def scan_finite(obj) -> None:
    """Iteratively require every number to be a finite float-convertible value."""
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
        elif isinstance(cur, dict):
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


# ---------------------------------------------------------------------------
# Descriptor reads
# ---------------------------------------------------------------------------


def _read_fd(fd: int, limit: int) -> bytes:
    """Read at most ``limit`` bytes from a descriptor (patched by tests)."""
    chunks = []
    remaining = limit
    while remaining > 0:
        chunk = os.read(fd, min(remaining, 1 << 20))
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_regular_fd(path: str, cap: int, follow_symlinks: bool):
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
        try:
            data = _read_fd(fd, cap + 1)
        except OSError:
            return "unreadable", b""
        if len(data) > cap:
            return "too_large", b""
        return None, data
    finally:
        os.close(fd)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ReadBudget:
    """Tracks the 128 MiB total across artifacts."""

    def __init__(self, total: int = MAX_TOTAL_BYTES):
        self.remaining = total


def safe_read(base_dir: str, rel_path: str, budget: ReadBudget, cap: int = MAX_ARTIFACT_BYTES):
    """Read an artifact under ``base_dir``. Returns (reason, bytes)."""
    if not isinstance(rel_path, str) or not PATH_RE.fullmatch(rel_path):
        return "path_invalid", b""
    parts = rel_path.split("/")
    if any(p in (".", "..") for p in parts):
        return "path_invalid", b""
    cur = base_dir
    for part in parts:
        cur = os.path.join(cur, part)
        try:
            st = os.lstat(cur)
        except OSError:
            return "unreadable", b""
        if stat.S_ISLNK(st.st_mode):
            return "symlink_rejected", b""
    effective = min(cap, max(budget.remaining, 0))
    reason, data = read_regular_fd(cur, effective, follow_symlinks=False)
    if reason == "too_large" and effective < cap:
        reason = "too_large"
    if reason is None:
        budget.remaining -= len(data)
    return reason, data


def load_manifest_file(path: str):
    """Read and strictly parse the manifest. Raises ManifestError."""
    reason, data = read_regular_fd(path, MAX_ARTIFACT_BYTES, follow_symlinks=True)
    if reason is not None:
        raise ManifestError("manifest unusable: " + reason)
    try:
        obj = strict_loads_bytes(data)
    except JsonRejected as exc:
        raise ManifestError("manifest unusable: " + str(exc)) from exc
    if not isinstance(obj, dict):
        raise ManifestError("manifest unusable: top level must be an object")
    return obj, data


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


class CsvError(Exception):
    def __init__(self, reason: str, detail: str = ""):
        super().__init__(detail or reason)
        self.reason = reason
        self.detail = detail


def read_csv_rows(raw: bytes):
    """Decode and split a CSV. Returns (header, rows). Raises CsvError."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise CsvError("parse_error", "not valid UTF-8") from exc
    records, lines = [], []
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        for record in reader:
            if record:
                records.append(record)
                lines.append(reader.line_num)
    except csv.Error as exc:
        raise CsvError("parse_error", "malformed CSV") from exc
    if not records:
        raise CsvError("parse_error", "empty file")
    header = [h.strip() for h in records[0]]
    if len(set(header)) != len(header):
        raise CsvError("schema_invalid", "duplicate header name")
    rows = records[1:]
    for row, line in zip(rows, lines[1:]):
        if len(row) != len(header):
            raise CsvError(
                "ragged_row",
                f"line {line}: expected {len(header)} columns, found {len(row)}",
            )
    if len(rows) > MAX_CSV_ROWS:
        raise CsvError("too_large", "row cap exceeded")
    return header, rows


def parse_number(text: str):
    """Strict decimal parse. Returns a finite float or None."""
    if not isinstance(text, str) or not NUMBER_RE.fullmatch(text):
        return None
    try:
        value = float(text)
    except (ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None
