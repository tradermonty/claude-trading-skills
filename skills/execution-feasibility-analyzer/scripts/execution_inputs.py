"""Validate one self-contained, frozen execution replay. No references to external data."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _unique(items):
    result = dict(items)
    require(len(result) == len(items), "duplicate JSON key")
    return result


def _fields(row, fields):
    require(isinstance(row, dict) and set(row) == set(fields.split()), f"expected fields: {fields}")


def _identifier(value, symbol=False):
    pattern = (
        r"[A-Za-z0-9][A-Za-z0-9._:-]{0,31}" if symbol else r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}"
    )
    require(isinstance(value, str) and re.fullmatch(pattern, value), "invalid identifier")


def _number(value, *, positive=False, integer=False, maximum=10**12):
    require(type(value) in (int, Decimal), "expected a JSON number")
    number = Decimal(value)
    require(number.is_finite() and 0 <= number <= maximum, "numeric input out of range")
    require(number.as_tuple().exponent >= -8, "at most eight decimal places")
    require(not integer or type(value) is int, "whole units required")
    require(not positive or number > 0, "positive amount required")


def _timestamp(value):
    require(
        isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value),
        "expected UTC timestamp YYYY-MM-DDTHH:MM:SSZ",
    )
    datetime.fromisoformat(value[:-1])


def _calendars(plan):
    days = plan["settlement_days"]
    require(
        all(isinstance(d, str) and date.fromisoformat(d).isoformat() == d for d in days),
        "invalid settlement date",
    )
    require(days == sorted(set(days)), "settlement dates must be unique and increasing")
    sessions = {}
    for row in plan["sessions"]:
        _fields(row, "open close marks")
        start, end = row["open"], row["close"]
        _timestamp(start)
        _timestamp(end)
        day = start[:10]
        require(day == end[:10] and start < end and day not in sessions, "invalid session")
        sessions[day] = row
        require(isinstance(row["marks"], dict), "expected closing marks")
        for symbol, price in row["marks"].items():
            _identifier(symbol, symbol=True)
            _number(price, positive=True)
    require(
        2 <= len(sessions) <= 10000 and list(sessions) == sorted(sessions),
        "supply ordered sessions including one initial closing anchor",
    )
    return sessions


def _account(plan):
    account = plan["account"]
    _fields(account, "settled_cash positions credit_limit annual_interest")
    _number(account["settled_cash"])
    _number(account["credit_limit"])
    _number(account["annual_interest"], maximum=1)
    require(isinstance(account["positions"], dict), "expected positions by symbol")
    for symbol, quantity in account["positions"].items():
        _identifier(symbol, symbol=True)
        _number(quantity, positive=True, integer=True)
    _fields(plan["costs"], "commission_bps slippage_bps")
    for amount in plan["costs"].values():
        _number(amount, maximum=9999)
    _number(plan["delay_seconds"], integer=True, maximum=86400)
    _number(plan["settlement_lag"], integer=True, maximum=30)
    _number(plan["minimum_lag_sessions"], integer=True, maximum=10000)


def _quotes(rows, sessions):
    seen = set()
    for row in rows:
        _fields(row, "symbol at bid ask bid_size ask_size")
        _identifier(row["symbol"], symbol=True)
        _timestamp(row["at"])
        session = sessions.get(row["at"][:10])
        require(session and session["open"] <= row["at"] <= session["close"], "off-session quote")
        key = row["symbol"], row["at"]
        require(key not in seen, "duplicate quote")
        seen.add(key)
        for side in ("bid", "ask"):
            _number(row[side], positive=True)
            size = row[side + "_size"]
            if size is not None:
                _number(size, integer=True)
        require(row["bid"] <= row["ask"], "crossed quote")


def _orders(plan, sessions):
    seen = set()
    anchor = next(iter(sessions))
    for row in plan["orders"]:
        _fields(
            row,
            "id strategy symbol side signal_at sizing_price_at sized_at submitted_at "
            "quantity reserve_price ideal_price limit",
        )
        _identifier(row["id"])
        require(row["id"] not in seen, "duplicate order id")
        seen.add(row["id"])
        _identifier(row["symbol"], symbol=True)
        require(row["strategy"] in plan["priority"], "strategy absent from priority list")
        require(row["side"] in ("buy", "sell"), "expected long-only order")
        for key in ("signal_at", "sized_at", "submitted_at"):
            _timestamp(row[key])
            require(row[key][:10] in sessions, "order timestamp outside trading calendar")
        submitted = row["submitted_at"]
        require(
            submitted[:10] != anchor and submitted <= sessions[submitted[:10]]["close"],
            "submit after anchor session and by session close",
        )
        if row["sizing_price_at"] is not None:
            _timestamp(row["sizing_price_at"])
        _number(row["quantity"], positive=True, integer=True, maximum=10**9)
        _number(row["ideal_price"], positive=True)
        if row["limit"] is not None:
            _number(row["limit"], positive=True)
        if row["side"] == "buy":
            _number(row["reserve_price"], positive=True)
        else:
            require(row["reserve_price"] is None, "a sell reserves shares only")


def _document(path: Path):
    require(path.is_file() and path.stat().st_size <= 16 * 1024**2, "expected a file up to 16 MiB")
    raw = path.read_bytes()
    plan = json.loads(
        raw.decode("utf-8-sig"),
        parse_float=Decimal,
        parse_constant=Decimal,
        object_pairs_hook=_unique,
    )
    return plan, sha256(raw).hexdigest()


def load_plan(path: Path):
    plan, digest = _document(path)
    _fields(
        plan,
        "schema run_id strategy_version currency priority base_strategies account costs "
        "delay_seconds minimum_lag_sessions settlement_lag settlement_days sessions quotes orders",
    )
    require(
        plan["schema"] == "execution_replay/1.0" and plan["currency"] == "USD",
        "expected execution_replay/1.0 in USD",
    )
    _identifier(plan["run_id"])
    _identifier(plan["strategy_version"])
    for key in ("sessions", "quotes", "orders", "settlement_days", "priority", "base_strategies"):
        require(isinstance(plan[key], list), f"expected array: {key}")
    for key in ("priority", "base_strategies"):
        for name in plan[key]:
            _identifier(name)
        require(len(set(plan[key])) == len(plan[key]), "duplicate strategy")
    require(
        plan["priority"] and set(plan["base_strategies"]) <= set(plan["priority"]),
        "declare priority for every strategy",
    )
    _account(plan)
    sessions = _calendars(plan)
    _quotes(plan["quotes"], sessions)
    _orders(plan, sessions)
    return plan, digest


def _identifiers(values):
    require(isinstance(values, list), "expected an array of identifiers")
    for value in values:
        _identifier(value)
    require(len(values) == len(set(values)), "duplicate identifier")
    return set(values)


def _scenario(row, order_ids, charge_dates):
    _fields(row, "settled_cash delay_seconds skip_order_ids fixed_fee")
    _number(row["settled_cash"])
    _number(row["delay_seconds"], integer=True, maximum=86400)
    require(_identifiers(row["skip_order_ids"]) <= order_ids, "unknown skipped order")
    fee = row["fixed_fee"]
    _fields(fee, "amount dates charge_ids included paid_by")
    # Raw orders/tape cannot establish which embedded payments have already been made.
    require(fee["included"] is False, "use inputs before fixed fees, never deduct embedded fees")
    require(fee["paid_by"] in ("external", "internal"), "declare who pays the fee")
    _number(fee["amount"])
    ids = _identifiers(fee["charge_ids"])
    dates = fee["dates"]
    require(isinstance(dates, list) and len(dates) == len(ids), "one ID per charge date")
    require(
        all(isinstance(d, str) and d in charge_dates for d in dates),
        "expected post-anchor session dates",
    )
    require(dates == sorted(set(dates)), "charge dates must be unique and increasing")
    require(bool(dates) == bool(fee["amount"]), "supply explicit dates for a positive fee only")


def load_conditions(path: Path, plan):
    data, digest = _document(path)
    _fields(data, "schema conditions")
    require(data["schema"] == "execution_comparison/1.0", "expected execution_comparison/1.0")
    rows = data["conditions"]
    require(isinstance(rows, list) and 1 <= len(rows) <= 32, "supply 1 to 32 conditions")
    order_ids = {order["id"] for order in plan["orders"]}
    dates = {s["close"][:10] for s in plan["sessions"][1:]}
    require(len(order_ids) * len(rows) <= 100000, "too many paired orders")
    for row in rows:
        _fields(row, "id a b")
        _scenario(row["a"], order_ids, dates)
        _scenario(row["b"], order_ids, dates)
    _identifiers([row["id"] for row in rows])
    return rows, digest
