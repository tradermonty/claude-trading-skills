"""Validate an offline, single-currency account and order its dated evidence."""

from __future__ import annotations

import json
import os
import re
import stat
from collections import defaultdict
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from ledger_fills import import_fills

MONEY = (
    "settled_cash",
    "pending_proceeds",
    "pending_obligations",
    "spendable_cash",
    "dividend_receivable",
    "market_value",
    "nav",
)
UNITS = ("positions", "fractions")
OPTIONAL = ("fees", "market_values")
PHASES = ("split", "dividend", "dividend_payment", "cash_in_lieu", "flow", "fee", "fill")
FIELDS = {
    "split": "instrument numerator denominator",
    "dividend": "instrument per_share payment_date",
    "dividend_payment": "source_id amount",
    "cash_in_lieu": "source_id amount",
    "flow": "amount",
    "fee": "amount",
    "fill": "instrument side quantity price fees settlement_date sequence",
}
LIMIT = 16 * 1024 * 1024


def require(valid, message):
    if not valid:
        raise ValueError(message)


def _fields(obj, required, optional=""):
    require(
        isinstance(obj, dict)
        and set(required.split()) <= obj.keys() <= set(required.split() + optional.split()),
        "missing or unexpected fields",
    )


def _object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def _reject(_):
    raise ValueError("non-finite number")


def _date(value):
    require(
        isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value),
        "date must be YYYY-MM-DD",
    )
    date.fromisoformat(value)
    return value


def _id(value):
    require(
        isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}", value),
        "invalid identifier",
    )


def _number(value, places, *, signed=False, positive=False):
    require(type(value) in (int, Decimal), "expected a JSON number")
    n = Decimal(value)
    require(
        n.is_finite() and n.copy_abs() <= 10**18 and -places <= n.as_tuple().exponent <= 18,
        "amount outside supported range or precision",
    )
    require(signed or n >= 0, "unexpected negative number")
    require(not positive or n > 0, "positive number required")
    return n


def _map(obj, *, marks=False, places=8):
    require(isinstance(obj, dict), "expected instrument mapping")
    for symbol, value in obj.items():
        _id(symbol)
        if marks and value is None:
            continue
        obj[symbol] = _number(value, 20 if marks else places, positive=marks)
    return obj


def _days(items):
    require(isinstance(items, list) and 1 <= len(items) <= 10000, "invalid day count")
    dates = []
    for item in items:
        _fields(item, "date", "marks snapshot")
        dates.append(_date(item["date"]))
        item["marks"] = _map({} if item.get("marks") is None else item["marks"], marks=True)
        row = item.get("snapshot")
        if row is None:
            continue
        _fields(row, "", " ".join(MONEY + UNITS + OPTIONAL))
        for field, value in row.items():
            if value is None:
                continue
            if field in UNITS or field == "market_values":
                row[field] = _map(value, places=8 if field in UNITS else 2)
            else:
                row[field] = _number(value, 2, signed=True)
    require(dates == sorted(set(dates)), "days must be unique and increasing")
    return dates


def _event_fields(event):
    kind = event["type"]
    if kind not in FIELDS:
        return "unsupported_event", "type"
    expected = set(FIELDS[kind].split()) | {"type", "id", "date"}
    optional = {"payment_date"} if kind == "split" else set()
    if set(event) - expected - optional:
        return "unsupported_field", "event"
    for k in sorted(expected):
        if event.get(k) is None:
            return "missing_event_field", k
    return None


def _normalize(event, calendar, last):
    for key in ("instrument", "source_id"):
        if key in event:
            _id(event[key])
    for key in ("numerator", "denominator", "sequence"):
        if key in event:
            n = event[key]
            require(type(n) is int and 0 < n <= 10**9, "positive integer required")
    for key in ("settlement_date", "payment_date"):
        if key in event:
            due = _date(event[key])
            require(due >= event["date"], "due date before event")
            if due <= last and due not in calendar:
                return "missing_calendar_date", key
    if "side" in event:
        require(event["side"] in ("buy", "sell"), "invalid fill side")
    if "amount" in event:
        flow = event["type"] == "flow"
        event["amount"] = _number(event["amount"], 2, signed=flow, positive=not flow)
    for key, places in (("quantity", 8), ("price", 20), ("per_share", 8), ("fees", 32)):
        if key in event:
            event[key] = _number(event[key], places, positive=key != "fees")
    return None


def _ordered(events, dates):
    """Resolve ambiguity before applying any events from an affected date."""
    calendar = set(dates)
    by_date, blockers = defaultdict(list), defaultdict(list)
    seen, slots = {}, set()
    for event in events:
        require(isinstance(event, dict) and isinstance(event.get("type"), str), "invalid event")
        _id(event.get("id"))
        eid, day = event["id"], _date(event.get("date"))
        require(day in calendar, "event date outside supplied days")
        if eid in seen:
            other = seen[eid]
            code = "duplicate_id" if event == other else "conflicting_id"
            blockers[min(day, other["date"])].append((code, "id", [eid]))
            continue
        seen[eid] = event
    for event in seen.values():
        kind, day, eid = event["type"], event["date"], event["id"]
        error = _event_fields(event) or _normalize(event, calendar, dates[-1])
        if error:
            blockers[day].append((*error, [eid]))
            continue
        if kind in ("fill", "split"):
            slot = (day, kind, event.get("sequence") if kind == "fill" else event["instrument"])
            if slot in slots:
                blockers[day].append(("ambiguous_order", kind, [eid]))
            slots.add(slot)
        by_date[day].append(event)
    for batch in by_date.values():
        batch.sort(key=lambda e: (PHASES.index(e["type"]), e.get("sequence", 0), e["id"]))
    return by_date, blockers


def _read(path):
    require(path.is_file() and not path.is_symlink(), "expected a regular manifest")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as f:
        require(stat.S_ISREG(os.fstat(f.fileno()).st_mode), "expected a regular manifest")
        raw = f.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "manifest exceeds 16 MiB")
    return raw


def load(path):
    path = Path(path)
    raw = _read(path)
    data = json.loads(
        raw.decode("utf-8-sig"),
        object_pairs_hook=_object,
        parse_float=Decimal,
        parse_constant=_reject,
    )
    _fields(data, "schema currency price_basis cash_policy opening days events", "fill_export")
    require(data["schema"] == "portfolio_ledger/1.0", "unsupported schema")
    require(
        isinstance(data["currency"], str) and re.fullmatch("[A-Z]{3}", data["currency"]),
        "invalid currency",
    )
    require(data["price_basis"] == "unadjusted", "only unadjusted marks are supported")
    require(data["cash_policy"] == "settled_only", "only settled_only funding is supported")
    opening = data["opening"]
    _fields(opening, "settled_cash positions")
    opening["settled_cash"] = _number(opening["settled_cash"], 2)
    opening["positions"] = _map(opening["positions"])
    dates = _days(data["days"])
    events = data["events"]
    require(isinstance(events, list), "expected an event list")
    if "fill_export" in data:
        require(data["currency"] == "USD", "execution replay export requires USD")
        events.extend(import_fills(path.parent, data["fill_export"]))
    require(len(events) <= 50000, "too many events")
    data["batches"], data["blockers"] = _ordered(events, dates)
    data["manifest_sha256"] = sha256(raw).hexdigest()
    return data
