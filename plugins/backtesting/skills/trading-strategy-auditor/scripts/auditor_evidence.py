"""Evidence CSV imports: fills, episodes, distributions.

The trial ledger, perturbation, replay and sensitivity JSON imports live in auditor_imports.py.
"""

from __future__ import annotations

import math
import re

from auditor_io import CsvError, parse_number, read_csv_rows
from auditor_series import parse_date

SYMBOL_RE = re.compile(r"[A-Za-z0-9._:-]{1,32}")
SIDES = ("buy", "sell", "short", "cover")
FILL_COLUMNS = ("date", "symbol", "side", "quantity", "price", "fees", "decision_date")


class Fill:
    __slots__ = ("date", "symbol", "side", "quantity", "price", "fees", "decision_date")

    def __init__(self, date, symbol, side, quantity, price, fees, decision_date):
        self.date = date
        self.symbol = symbol
        self.side = side
        self.quantity = quantity
        self.price = price
        self.fees = fees
        self.decision_date = decision_date


def parse_fills(raw):
    """Return (fills, error). Numeric domain problems are kept for fills_sanity."""
    try:
        header, rows = read_csv_rows(raw)
    except CsvError as exc:
        return None, exc.detail or exc.reason
    if tuple(header) != FILL_COLUMNS:
        return None, "header must be " + ",".join(FILL_COLUMNS)
    fills = []
    for row in rows:
        if len(row) != len(FILL_COLUMNS):
            return None, "wrong column count"
        d, sym, side, qty, price, fees, dd = [c.strip() for c in row]
        fill = Fill(
            parse_date(d),
            sym,
            side,
            parse_number(qty),
            parse_number(price),
            parse_number(fees),
            parse_date(dd),
        )
        bad = (
            fill.date is None
            or fill.decision_date is None
            or not SYMBOL_RE.fullmatch(sym)
            or side not in SIDES
            or fill.quantity is None
            or fill.price is None
            or fill.fees is None
            or fill.fees < 0
        )
        if bad:
            return None, "row with an invalid date, symbol, side or number"
        fills.append(fill)
    return fills, None


def _fill_key(f):
    """Deterministic order: by date, openings before closings, then every remaining field."""
    opening = 0 if f.side in ("buy", "short") else 1
    return (f.date, opening, f.symbol, f.side, f.quantity, f.price, f.fees, f.decision_date)


def round_trips(fills):
    """Completed open/close pairs per symbol, FIFO over a date-sorted copy (file order is irrelevant)."""
    books = {}
    closed = 0
    for f in sorted(fills, key=_fill_key):
        if f.quantity is None or f.quantity <= 0:
            continue
        opening = f.side in ("buy", "short")
        direction = "long" if f.side in ("buy", "sell") else "short"
        book = books.setdefault((f.symbol, direction), [])
        if opening:
            book.append(f.quantity)
            continue
        remaining = f.quantity
        while remaining > 1e-12 and book:
            take = min(book[0], remaining)
            book[0] -= take
            remaining -= take
            if book[0] <= 1e-12:
                book.pop(0)
                closed += 1
    return closed


def round_trip_attribution(fills, start, end):
    """Return (closed_in_period, ambiguous) for FIFO round trips closed in [start, end].

    Fills before ``start`` only rebuild the positions carried into the period; fills after
    ``end`` are ignored. A closing fill in the period with more quantity than any opening fill
    on record makes the attribution ambiguous.
    """
    books = {}
    closed = 0
    ambiguous = False
    for f in sorted(fills, key=_fill_key):
        if f.date > end:
            break
        if f.quantity is None or f.quantity <= 0:
            continue
        opening = f.side in ("buy", "short")
        direction = "long" if f.side in ("buy", "sell") else "short"
        book = books.setdefault((f.symbol, direction), [])
        if opening:
            book.append(f.quantity)
            continue
        remaining = f.quantity
        while remaining > 1e-12 and book:
            take = min(book[0], remaining)
            book[0] -= take
            remaining -= take
            if book[0] <= 1e-12:
                book.pop(0)
                if f.date >= start:
                    closed += 1
        if remaining > 1e-12 and f.date >= start:
            ambiguous = True
    return closed, ambiguous


def fee_total(fills):
    return math.fsum(f.fees for f in fills)


def distinct_symbols(fills):
    return len({f.symbol for f in fills})


def parse_episodes(raw):
    try:
        header, rows = read_csv_rows(raw)
    except CsvError as exc:
        return None, exc.detail or exc.reason
    if header != ["entry_date", "exit_date"]:
        return None, "header must be entry_date,exit_date"
    out = []
    for row in rows:
        if len(row) != 2:
            return None, "wrong column count"
        a, b = parse_date(row[0].strip()), parse_date(row[1].strip())
        if a is None or b is None or b < a:
            return None, "row with an invalid date or exit before entry"
        out.append((a, b))
    return out, None


def parse_distributions(raw):
    try:
        header, rows = read_csv_rows(raw)
    except CsvError as exc:
        return None, exc.detail or exc.reason
    if header != ["date", "amount_per_unit"]:
        return None, "header must be date,amount_per_unit"
    out = []
    for row in rows:
        if len(row) != 2:
            return None, "wrong column count"
        d, v = parse_date(row[0].strip()), parse_number(row[1].strip())
        if d is None or v is None or v < 0:
            return None, "row with an invalid date or amount"
        out.append((d, v))
    return out, None
