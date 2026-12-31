"""Fail-closed CSV readers for the volatility-target-sizer skill (standard library only).

Rules: ISO dates, strictly ascending and unique, prices finite and
> 0. Missing or non-positive prices are errors, never zero-filled. Lines starting with '#'
are comments (the synthetic sample carries its provenance note there).
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
import os
import re
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from vol_target_core import SizingError

MAX_ROWS = 1_000_000
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def file_sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resolve_input_path(path: str) -> tuple[str, str]:
    """Return (path, source). Source is `path` or `bundled_assets`.

    A path that exists (or is absolute) is used as given. Otherwise only the bundled sample
    lookup applies: the relative path must resolve, after symlinks are followed, to a file
    inside this skill's `assets/` directory. Nothing else in the skill is reachable.
    """
    if os.path.isfile(path) or os.path.isabs(path):
        return path, "path"
    assets = Path(SKILL_ROOT, "assets").resolve()
    for base in (SKILL_ROOT, os.path.dirname(os.path.dirname(SKILL_ROOT))):
        resolved = Path(base, path).resolve()
        if resolved.is_file() and assets in resolved.parents:
            return str(resolved), "bundled_assets"
    return path, "path"


def _load(
    path: str, *, strict_date_column: str | None = None, as_of: str | None = None
) -> tuple[bytes, list[dict[str, str]], list[str], str]:
    path, source = resolve_input_path(path)
    if not os.path.isfile(path):
        raise SizingError(f"Price CSV not found: {os.path.basename(path) or path}")
    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SizingError("Price CSV must be UTF-8 encoded") from None
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if len(lines) < 2:
        raise SizingError("Price CSV needs a header row and at least one data row")
    if len(lines) - 1 > MAX_ROWS:
        raise SizingError(f"Price CSV has more than {MAX_ROWS} rows")
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    header = [h.strip() for h in (reader.fieldnames or [])]
    seen = set()
    for h in header:
        if h in seen:
            raise SizingError(f"Duplicate column name {h!r} in price CSV header")
        seen.add(h)
    reader.fieldnames = header
    rows = []
    for rec in reader:
        # DictReader puts surplus cells under None. Discarding them can turn 1,045 into 1.
        if strict_date_column and (None in rec or None in rec.values()):
            day = parse_iso_date(rec.get(strict_date_column) or "")
            if as_of is None or day <= as_of:
                raise SizingError(f"CSV row width differs from header on {day}")
        rows.append({k: (v if v is not None else "") for k, v in rec.items() if k is not None})
    return raw, rows, header, source


def parse_iso_date(text: str, label: str = "date") -> str:
    value = text.strip()
    if not _ISO.match(value):
        raise SizingError(f"Invalid {label} {text!r}: expected YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise SizingError(f"Invalid {label} {text!r}: not a calendar date") from None
    return value


def _check_dates(dates: Sequence[str]) -> None:
    for prev, cur in zip(dates, dates[1:]):
        if cur == prev:
            raise SizingError(f"Duplicate date {cur} in price CSV")
        if cur < prev:
            raise SizingError(
                f"Dates must be ascending: {cur} comes after {prev} (the tool never re-sorts)"
            )


def parse_price(text: str, when: str, column: str) -> float:
    cell = text.strip()
    if cell == "":
        raise SizingError(f"Empty {column} value on {when}")
    try:
        value = float(cell)
    except ValueError:
        raise SizingError(f"Non-numeric {column} value {cell!r} on {when}") from None
    if not math.isfinite(value) or value <= 0:
        raise SizingError(f"{column} must be finite and > 0; got {cell!r} on {when}")
    return value


def _need_columns(header: Sequence[str], wanted: Sequence[str]) -> None:
    for col in wanted:
        if col not in header:
            raise SizingError(
                "Column {!r} not found in price CSV (columns: {})".format(col, ", ".join(header))
            )


INTRADAY_COLUMNS = frozenset({"open", "high", "low"})


def read_single_csv(
    path: str,
    date_column: str,
    price_column: str,
    as_of: str | None = None,
    *,
    strict: bool = False,
) -> tuple[list[str], list[float], dict[str, object]]:
    """Read dates and closes. Dates are always validated for the whole file; prices are
    validated only for rows dated on or before `as_of`, so later rows cannot affect success."""
    if price_column.strip().lower() in INTRADAY_COLUMNS:
        raise SizingError(
            f"--price-column {price_column!r} is an intraday column; the tool is close-based "
            "(signal at the close, execution at the next open). Use a closing-price column."
        )
    raw, rows, header, source = _load(
        path, strict_date_column=date_column if strict else None, as_of=as_of
    )
    _need_columns(header, [date_column, price_column])
    if strict and not rows:
        raise SizingError("Price CSV contains no data rows", code="INSUFFICIENT_DATA")
    all_dates = [parse_iso_date(r[date_column], "date") for r in rows]
    _check_dates([d for d in all_dates if as_of is None or d <= as_of])
    dates: list[str] = []
    closes: list[float] = []
    for rec, d in zip(rows, all_dates):
        if as_of is not None and d > as_of:
            continue
        if strict and "_" in rec[price_column]:
            raise SizingError(f"Invalid numeric separator in {price_column} on {d}")
        dates.append(d)
        closes.append(parse_price(rec[price_column], d, price_column))
    if not dates:
        raise SizingError(
            f"--as-of {as_of} is earlier than the first row ({all_dates[0]})",
            code="INSUFFICIENT_DATA",
        )
    prov: dict[str, object] = {
        "file": os.path.basename(path),
        "sha256": file_sha256(raw),
        "rows": len(rows),
        "first_date": all_dates[0],
        "last_date": all_dates[-1],
        "price_column": price_column,
        "resolved_from": source,
        "dropped_rows_after_as_of": len(rows) - len(dates),
    }
    return dates, closes, prov


def read_wide_csv(
    path: str, date_column: str, symbols: Sequence[str], as_of: str | None = None
) -> tuple[list[str], list[list[float]], dict[str, object]]:
    """Wide CSV (date, SYM1, SYM2, ...). Rows where any used asset is blank are dropped
    (inner join on common dates); malformed values are errors."""
    raw, rows, header, source = _load(path)
    _need_columns(header, [date_column] + list(symbols))
    dates_all = [parse_iso_date(r[date_column], "date") for r in rows]
    _check_dates([d for d in dates_all if as_of is None or d <= as_of])
    kept_dates: list[str] = []
    columns: list[list[float]] = [[] for _ in symbols]
    dropped_missing = 0
    dropped_after = 0
    for rec, d in zip(rows, dates_all):
        if as_of is not None and d > as_of:
            dropped_after += 1
            continue
        cells = [rec[s].strip() for s in symbols]
        values = [None if c == "" else parse_price(c, d, sym) for c, sym in zip(cells, symbols)]
        if any(v is None for v in values):
            dropped_missing += 1
            continue
        for idx, value in enumerate(values):
            columns[idx].append(value)  # type: ignore[arg-type]
        kept_dates.append(d)
    prov: dict[str, object] = {
        "file": os.path.basename(path),
        "sha256": file_sha256(raw),
        "rows": len(rows),
        "first_date": dates_all[0],
        "last_date": dates_all[-1],
        "price_columns": list(symbols),
        "resolved_from": source,
        "dropped_rows_after_as_of": dropped_after,
        "dropped_rows_missing_common_date": dropped_missing,
    }
    return kept_dates, columns, prov


def parse_symbol_map(text: str, label: str) -> dict[str, float]:
    """Parse 'SPY=0.6,TLT=0.4' into an ordered dict; duplicates and bad numbers are errors."""
    out: dict[str, float] = {}
    for part in text.split(","):
        item = part.strip()
        if not item:
            raise SizingError(f"{label} has an empty entry")
        if "=" not in item:
            raise SizingError(f"{label} entries must look like SYMBOL=value; got {item!r}")
        sym, _, num = item.partition("=")
        sym = sym.strip()
        if not sym:
            raise SizingError(f"{label} has an entry without a symbol")
        if sym in out:
            raise SizingError(f"{label} lists {sym} more than once")
        try:
            value = float(num)
        except ValueError:
            raise SizingError(f"{label} value for {sym} is not a number: {num!r}") from None
        if not math.isfinite(value):
            raise SizingError(f"{label} value for {sym} must be finite")
        out[sym] = value
    return out
