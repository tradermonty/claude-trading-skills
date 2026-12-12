#!/usr/bin/env python3
"""Offline snapshot client: read FMP data saved to files instead of calling the API.

Use this when no ``FMP_API_KEY`` is available but the same data can be fetched
another way (for example through the FMP connector in a Claude conversation)
and saved to disk. The client exposes the subset of ``FMPClient`` that
``ftd_detector.py`` uses and returns the same shapes, so the analysis code is
unchanged:

- ``get_historical_prices(symbol, days)`` -> ``{"symbol": s, "historical": [...]}``
  with bars newest-first, truncated to ``days`` sessions, or ``None``.
- ``get_quote(symbol)`` -> ``[{...}]`` (FMP quote list), or ``None``.
- ``get_api_stats()`` -> same keys as ``FMPClient.get_api_stats()``.

Directory layout (``<SYMBOL>`` is the exact FMP symbol, caret included)::

    <input-dir>/
      history/<SYMBOL>.csv    # header: date,open,high,low,close,volume
      history/<SYMBOL>.json   # or the FMP EOD response saved as-is
      quote/<SYMBOL>.json     # optional: FMP quote response saved as-is

CSV rows may be in any date order; extra numeric columns (adjClose, vwap,
change, changePercent) are kept. An optional ``symbol`` column must name the requested
symbol (a blank symbol cell counts as it), or the file is ignored. A blank cell stays missing (never 0), so the
skill's data-gap handling reports it. A value that is present but not a number,
a date that is not YYYY-MM-DD, or two different bars for one date raise
``SnapshotInputError`` naming the file and line, because a silently wrong file
would yield a wrong signal. A missing file returns ``None``, exactly like a
failed API request. See ``references/offline_snapshot.md``.

Standard library only.
"""

from __future__ import annotations

import csv
import json
import math
import os
from datetime import date, datetime

# Numeric bar fields: read from CSV and validated in JSON. Other CSV columns are ignored.
NUMERIC_FIELDS = (
    "open",
    "high",
    "low",
    "close",
    "adjClose",
    "volume",
    "change",
    "changePercent",
    "vwap",
)
REQUIRED_CSV_COLUMNS = ("date", "close")


class SnapshotInputError(ValueError):
    """A snapshot file exists but cannot be trusted as written."""


def _same_symbol(a: str, b: str) -> bool:
    # FMP writes class shares both ways (BRK-B / BRK.B).
    return a.replace("-", ".").upper() == b.replace("-", ".").upper()


def _check_date(value, where: str) -> str:
    text = str(value).strip() if value is not None else ""
    try:
        parsed = date.fromisoformat(text[:10])
        if len(text) > 10:
            datetime.fromisoformat(text)  # a trailing time is fine, other text is not
    except ValueError:
        raise SnapshotInputError(f"{where}: date {value!r} is not YYYY-MM-DD") from None
    if parsed.isoformat() != text[:10]:
        raise SnapshotInputError(f"{where}: date {value!r} is not YYYY-MM-DD")
    return parsed.isoformat()


def _check_price(value, where: str) -> None:
    """A saved quote must carry a usable price; a bad one is not a missing file.

    Without a quote file the detector falls back to the latest close, but a
    present file with an unusable price is a transcription mistake: reject it
    with the file and field rather than crash later or guess silently.
    """
    usable = (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )
    if not usable:
        raise SnapshotInputError(
            f"{where}: 'price' must be a positive finite number, got {value!r} "
            "(fix the value, or delete the quote file to use the latest close)"
        )


def _parse_number(raw: str, field: str, where: str):
    text = raw.strip()
    if text == "":
        return None
    try:
        value = float(text)
    except ValueError:
        raise SnapshotInputError(f"{where}: {field} {raw!r} is not a number") from None
    if not math.isfinite(value):
        raise SnapshotInputError(f"{where}: {field} {raw!r} is not finite")
    if field == "volume" and value.is_integer():
        return int(value)
    return value


class SnapshotClient:
    """Read-only stand-in for ``FMPClient`` backed by files in ``input_dir``."""

    def __init__(self, input_dir: str):
        self.input_dir_arg = os.fspath(input_dir)
        self.input_dir = os.path.abspath(self.input_dir_arg)
        if not os.path.isdir(self.input_dir):
            raise SnapshotInputError(f"snapshot directory does not exist: {self.input_dir}")
        self.cache: dict = {}
        self.files_read: list[str] = []
        self.latest_bar_date: dict[str, str] = {}

    # ------------------------------------------------------------------ paths

    def _path(self, kind: str, symbol: str, ext: str) -> str:
        if not symbol or "/" in symbol or "\\" in symbol or symbol in (".", ".."):
            raise SnapshotInputError(f"invalid symbol for a file name: {symbol!r}")
        return os.path.join(self.input_dir, kind, f"{symbol}{ext}")

    def _rel(self, path: str) -> str:
        return os.path.relpath(path, self.input_dir).replace(os.sep, "/")

    def _record(self, path: str) -> None:
        rel = self._rel(path)
        if rel not in self.files_read:
            self.files_read.append(rel)

    # ---------------------------------------------------------------- history

    def get_historical_prices(self, symbol: str, days: int = 365) -> dict | None:
        cache_key = ("history", symbol)
        if cache_key not in self.cache:
            self.cache[cache_key] = self._load_history(symbol)
        bars = self.cache[cache_key]
        if not bars:
            return None
        return {"symbol": symbol, "historical": [dict(b) for b in bars[: max(int(days), 0)]]}

    def _load_history(self, symbol: str) -> list[dict] | None:
        csv_path = self._path("history", symbol, ".csv")
        json_path = self._path("history", symbol, ".json")
        has_csv, has_json = os.path.isfile(csv_path), os.path.isfile(json_path)
        if has_csv and has_json:
            raise SnapshotInputError(
                f"both {self._rel(csv_path)} and {self._rel(json_path)} exist; keep one"
            )
        if has_csv:
            bars = self._read_csv(csv_path, symbol)
            self._record(csv_path)
        elif has_json:
            bars = self._read_history_json(json_path, symbol)
            self._record(json_path)
        else:
            return None
        if not bars:
            return None
        bars = self._sorted_unique(bars, self._rel(csv_path if has_csv else json_path))
        self.latest_bar_date[symbol] = bars[0]["date"]
        return bars

    def _read_csv(self, path: str, symbol: str) -> list[dict]:
        rel = self._rel(path)
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            columns = [c.strip() for c in (reader.fieldnames or [])]
            missing = [c for c in REQUIRED_CSV_COLUMNS if c not in columns]
            if missing:
                raise SnapshotInputError(f"{rel}: missing column(s) {', '.join(missing)}")
            repeated = sorted({c for c in columns if c and columns.count(c) > 1})
            if repeated:
                raise SnapshotInputError(f"{rel}: repeated column(s) {', '.join(repeated)}")
            bars = []
            for line_no, row in enumerate(reader, start=2):
                if None in row:
                    raise SnapshotInputError(
                        f"{rel} line {line_no}: more cells than columns "
                        "(quote numbers that contain commas)"
                    )
                row = {(k or "").strip(): (v if v is not None else "") for k, v in row.items()}
                if not any(str(v).strip() for v in row.values()):
                    continue  # blank line
                # An optional symbol column must name the requested symbol on
                # every row (blank = this symbol), like the JSON reader: a file
                # for another or mixed symbols is not this index's history.
                row_symbol = str(row.get("symbol", "")).strip()
                if row_symbol and not _same_symbol(row_symbol, symbol):
                    return []
                where = f"{rel} line {line_no}"
                bar = {"date": _check_date(row.get("date"), where)}
                for field in NUMERIC_FIELDS:
                    if field in row:
                        value = _parse_number(str(row[field]), field, where)
                        if value is not None:
                            bar[field] = value
                bars.append(bar)
        return bars

    def _read_history_json(self, path: str, symbol: str) -> list[dict]:
        rel = self._rel(path)
        data = self._read_json(path)
        if isinstance(data, dict) and "historicalStockList" in data:
            data = next(
                (
                    e
                    for e in data["historicalStockList"]
                    if isinstance(e, dict) and _same_symbol(str(e.get("symbol", "")), symbol)
                ),
                None,
            )
            if data is None:
                return []
        if isinstance(data, dict):
            if data.get("symbol") and not _same_symbol(str(data["symbol"]), symbol):
                return []
            rows = data.get("historical")
        else:
            rows = data
        if not isinstance(rows, list):
            raise SnapshotInputError(
                f"{rel}: expected a list of bars or an object with 'historical'"
            )
        bars = []
        for i, row in enumerate(rows):
            where = f"{rel} row {i}"
            if not isinstance(row, dict):
                raise SnapshotInputError(f"{where}: expected an object, got {row!r}")
            # The stable endpoint repeats the symbol on every row; a row with
            # no symbol belongs to the requested one (single-symbol endpoint).
            row_symbol = row.get("symbol")
            if row_symbol and not _same_symbol(str(row_symbol), symbol):
                continue
            bar = {k: v for k, v in row.items() if k != "symbol"}
            bar["date"] = _check_date(row.get("date"), where)
            for field in NUMERIC_FIELDS:
                if field not in bar:
                    continue
                value = bar[field]
                if value is None:
                    del bar[field]  # missing, like a blank CSV cell
                elif isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise SnapshotInputError(f"{where}: {field} {value!r} is not a number")
                elif not math.isfinite(value):
                    raise SnapshotInputError(f"{where}: {field} {value!r} is not finite")
            bars.append(bar)
        return bars

    @staticmethod
    def _sorted_unique(bars: list[dict], rel: str) -> list[dict]:
        by_date: dict[str, dict] = {}
        for bar in bars:
            seen = by_date.get(bar["date"])
            if seen is None:
                by_date[bar["date"]] = bar
            elif seen != bar:
                raise SnapshotInputError(f"{rel}: two different bars for {bar['date']}")
        return [by_date[d] for d in sorted(by_date, reverse=True)]  # newest-first, like FMP

    # ------------------------------------------------------------------ quote

    def get_quote(self, symbol: str) -> list[dict] | None:
        cache_key = ("quote", symbol)
        if cache_key not in self.cache:
            self.cache[cache_key] = self._load_quote(symbol)
        quotes = self.cache[cache_key]
        return [dict(q) for q in quotes] if quotes else None

    def _load_quote(self, symbol: str) -> list[dict] | None:
        path = self._path("quote", symbol, ".json")
        if not os.path.isfile(path):
            return None
        data = self._read_json(path)
        rows = [data] if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise SnapshotInputError(f"{self._rel(path)}: expected a quote object or list")
        for i, quote in enumerate(rows):
            if not isinstance(quote, dict):
                raise SnapshotInputError(
                    f"{self._rel(path)} quote {i}: expected an object, got {quote!r}"
                )
        matched = [q for q in rows if _same_symbol(str(q.get("symbol") or symbol), symbol)]
        for i, quote in enumerate(matched):
            _check_price(quote.get("price"), f"{self._rel(path)} quote {i}")
        self._record(path)
        return matched or None

    # ------------------------------------------------------------------ misc

    def _read_json(self, path: str):
        try:
            with open(path, encoding="utf-8-sig") as f:
                return json.load(f)
        except json.JSONDecodeError as exc:
            raise SnapshotInputError(f"{self._rel(path)}: invalid JSON ({exc})") from None

    def get_api_stats(self) -> dict:
        return {
            "cache_entries": len(self.cache),
            "api_calls_made": 0,
            "rate_limit_reached": False,
        }

    def describe(self) -> dict:
        """Provenance for the report metadata."""
        return {
            "mode": "offline_snapshot",
            "input_dir": self.input_dir_arg,
            "files": list(self.files_read),
            "latest_bar_date": dict(self.latest_bar_date),
        }
