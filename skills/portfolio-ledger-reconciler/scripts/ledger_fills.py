"""Read a frozen execution-feasibility-analyzer fills.csv and explicit row metadata."""

from __future__ import annotations

import csv
import io
import os
import re
import stat
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

HEADER = "date,symbol,side,quantity,price,fees,decision_date".split(",")
MAX_BYTES = 16 * 1024**2
MAX_ROWS = 50_000


def _read(base, name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,254}", name):
        raise ValueError("expected a plain fill export filename")
    path = base / name
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError("expected a regular fill export file")
        with os.fdopen(os.open(path, flags), "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise ValueError("expected a regular fill export file")
            raw = handle.read(MAX_BYTES + 1)
    except OSError:
        raise ValueError("cannot read fill export") from None
    if len(raw) > MAX_BYTES:
        raise ValueError("fill export exceeds 16 MiB")
    return raw


def _day(text):
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise ValueError("invalid fill export date") from None
    if day.isoformat() != text:
        raise ValueError("expected YYYY-MM-DD in fill export")
    return day


def _amount(text):
    # Slippage and commissions in the source CSV can have sub-cent precision.
    if len(text) > 64 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]{1,3})?", text):
        raise ValueError("invalid fill export amount")
    return Decimal(text)


def _event(row, meta):
    keys = {"id", "instrument", "sequence", "settlement_date"}
    if not isinstance(meta, dict) or set(meta) != keys:
        raise ValueError("invalid fill export row metadata")
    if len(row) != len(HEADER):
        raise ValueError("invalid fill export row width")
    when, symbol, side, units, price, fees, decision = row
    if (
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,31}", symbol)
        or symbol != meta["instrument"]
    ):
        raise ValueError("fill export instrument mismatch")
    if _day(decision) > _day(when):
        raise ValueError("fill export decision follows trade")
    if side not in ("buy", "sell"):
        raise ValueError("invalid fill export side")
    if not re.fullmatch(r"[1-9][0-9]{0,9}", units) or int(units) > 10**9:
        raise ValueError("invalid fill export quantity")
    price = _amount(price)
    if price <= 0:
        raise ValueError("fill export price must be positive")
    return {
        **meta,
        "type": "fill",
        "date": when,
        "side": side,
        "quantity": int(units),
        "price": price,
        "fees": _amount(fees),
    }


def import_fills(base: Path, spec: dict) -> list[dict]:
    """Bind IDs and settlement dates by CSV row, then pass through normal event validation."""
    if not isinstance(spec, dict) or set(spec) != {"path", "sha256", "rows"}:
        raise ValueError("invalid fill_export fields")
    rows = spec["rows"]
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError("expected a fill export metadata list of at most 50000 rows")
    raw = _read(base, spec["path"])
    if sha256(raw).hexdigest() != spec["sha256"]:
        raise ValueError("fill export SHA-256 mismatch")
    events = []
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, None) != HEADER:
            raise ValueError("invalid fill export header")
        for index, row in enumerate(reader):
            if index >= len(rows):
                raise ValueError("missing fill export row metadata")
            events.append(_event(row, rows[index]))
    except (csv.Error, UnicodeDecodeError):
        raise ValueError("invalid UTF-8 CSV fill export") from None
    if len(events) != len(rows):
        raise ValueError("extra fill export row metadata")
    return events
