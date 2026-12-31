"""Validate a self-contained start-date experiment and its local series."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import stat
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

MAX_BYTES = 16 * 1024 * 1024
MAX_ROWS = 200_000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(obj, keys, name):
    require(isinstance(obj, dict) and set(obj) == set(keys.split()), f"invalid {name} fields")


def day(raw):
    require(isinstance(raw, str), "expected an ISO date")
    parsed = date.fromisoformat(raw)
    require(parsed.isoformat() == raw, "expected YYYY-MM-DD")
    return parsed


def _dates(items, name, allow_empty=False):
    require(isinstance(items, list) and (items or allow_empty), f"invalid {name} list")
    out = [day(item) for item in items]
    require(out == sorted(set(out)), f"{name} must be unique and increasing")
    return out


def _object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def _bad_number(_):
    raise ValueError("non-finite JSON number")


def _money(value):
    require(type(value) in (int, Decimal), "expected a numeric monetary amount")
    amount = Decimal(value)
    require(amount.is_finite() and 0 <= amount <= Decimal("1e24"), "invalid monetary amount")
    require(amount == 0 or amount >= Decimal("1e-16"), "monetary amount too small")
    return amount


def _read(path, limit):
    require(path.is_file() and not path.is_symlink(), "expected a regular local file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as handle:
        require(stat.S_ISREG(os.fstat(handle.fileno()).st_mode), "expected a regular file")
        data = handle.read(limit + 1)
    require(len(data) <= limit, "input exceeds byte budget")
    return data


def _config(data):
    fields(
        data,
        "schema as_of calendar starts horizons_months currency capital fixed_fee scenarios",
        "manifest",
    )
    require(data["schema"] == "start_date_risk/1.0", "unsupported schema")
    cutoff = day(data["as_of"])
    calendar = _dates(data["calendar"], "calendar")
    starts = _dates(data["starts"], "starts")
    require(
        len(calendar) <= MAX_ROWS and calendar[0] <= cutoff <= calendar[-1],
        "calendar must cover as_of",
    )
    require(
        starts[-1] <= cutoff and set(starts) <= set(calendar),
        "start outside calendar or after cutoff",
    )
    require(len({(d.year, d.month) for d in starts}) == len(starts), "only one start per month")
    months = data["horizons_months"]
    require(isinstance(months, list) and 1 <= len(months) <= 12, "expected 1 to 12 horizons")
    require(all(type(h) is int and 1 <= h <= 120 for h in months), "invalid month horizon")
    require(months == sorted(set(months)), "horizons must be unique and increasing")
    require(
        isinstance(data["currency"], str) and re.fullmatch("[A-Z]{3}", data["currency"]),
        "invalid currency",
    )
    capital = _money(data["capital"])
    require(capital > 0, "capital must be positive")
    fee = data["fixed_fee"]
    fields(fee, "amount dates included", "fixed_fee")
    charges = _dates(fee["dates"], "fee dates", allow_empty=True)
    require(set(charges) <= set(calendar), "fee outside calendar")
    require(type(fee["included"]) is bool, "declare whether the fixed fee is included")
    amount = _money(fee["amount"])
    require(not amount or charges, "a positive fee needs explicit charge dates")
    return {
        "as_of": cutoff,
        "calendar": calendar,
        "starts": starts,
        "horizons_months": months,
        "currency": data["currency"],
        "capital": capital,
        "fee_dates": set(charges),
        "fee_amount": amount,
        "fee_included": fee["included"],
    }


def _decimal(raw):
    require(
        len(raw) <= 64 and re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", raw),
        "expected a finite decimal",
    )
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal") from exc
    require(
        value.is_finite() and (not value or -30 <= value.adjusted() <= 30),
        "series value out of range",
    )
    return value


def _rows(data, column, anchor, calendar, cutoff):
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader, [])
    require(
        len(set(header)) == len(header) and {"date", column} <= set(header),
        "missing or duplicate CSV columns",
    )
    di, vi = header.index("date"), header.index(column)
    last, depleted, values = None, None, {}
    for i, row in enumerate(reader, 1):
        require(i <= MAX_ROWS and len(row) == len(header), "invalid CSV size or row width")
        stamp = day(row[di])
        require(
            stamp >= anchor and (last is None or stamp > last),
            "CSV dates must increase from the anchor",
        )
        last = stamp
        if stamp == anchor and column == "net_return":
            require(row[vi] == "", "net_return on the anchor must be empty")
            continue
        value = _decimal(row[vi])
        require(value >= (0 if column == "nav" else -1), "NAV below zero or return below -100%")
        if stamp <= cutoff:
            require(stamp in calendar, "observation outside calendar")
            if column == "nav" and depleted is not None:
                require(value == 0, "cannot restart a depleted NAV series")
            if value == (0 if column == "nav" else -1) and depleted is None:
                depleted = stamp
            values[stamp] = value
    if column == "nav":
        require(values.get(anchor, 0) > 0, "positive NAV at the declared anchor required")
    return values, depleted


class SeriesReader:
    """Read each declared source inside the manifest directory within one shared budget."""

    def __init__(self, base, config):
        self.base = base
        self.calendar = set(config["calendar"])
        self.cutoff = config["as_of"]
        self.remaining = 128 * 1024 * 1024
        self.history_paths = set()
        self.replay_paths = set()

    def read(self, spec, *, replay=False):
        fields(spec, "path sha256 value_column anchor flow_adjusted", "series")
        column, anchor = spec["value_column"], day(spec["anchor"])
        require(anchor in self.calendar and anchor <= self.cutoff, "invalid series anchor")
        require(column in ("nav", "net_return"), "select exactly one of nav or net_return")
        require(spec["flow_adjusted"] is True, "flow-adjusted net series required")
        raw = spec["path"]
        require(
            isinstance(raw, str) and re.fullmatch(r"[A-Za-z0-9._/-]+", raw), "invalid series path"
        )
        path = self.base
        for part in raw.split("/"):
            require(part not in ("", ".", ".."), "invalid series path")
            path = path / part
            require(not path.is_symlink(), "series symlinks are not allowed")
        if replay:
            require(path not in self.replay_paths, "provide a separate file for each replay")
            self.replay_paths.add(path)
        else:
            self.history_paths.add(path)
        require(
            path not in self.history_paths & self.replay_paths,
            "a replay cannot reuse a history file",
        )
        data = _read(path, min(MAX_BYTES, self.remaining))
        self.remaining -= len(data)
        require(hashlib.sha256(data).hexdigest() == spec["sha256"], "series hash mismatch")
        values, depleted = _rows(data, column, anchor, self.calendar, self.cutoff)
        return {
            "anchor": anchor,
            "column": column,
            "values": values,
            "sha256": spec["sha256"],
            "depleted": depleted,
        }


def _replays(items, reader, config):
    require(isinstance(items, list) and len(items) <= len(config["starts"]), "invalid replays")
    by_start = {}
    for replay in items:
        fields(replay, "start opening_capital positions funding execution series", "replay")
        start = day(replay["start"])
        require(
            start in config["starts"] and start not in by_start, "unexpected or duplicate replay"
        )
        require(_money(replay["opening_capital"]) == config["capital"], "opening capital mismatch")
        for key in ("positions", "funding", "execution"):
            text = replay[key]
            require(
                isinstance(text, str) and 0 < len(text.strip()) <= 1000, f"declare replay {key}"
            )
        series = reader.read(replay["series"], replay=True)
        require(series["anchor"] == start, "each replay must begin on its own start date")
        if series["column"] == "nav":
            require(
                series["values"][start] == config["capital"],
                "replay NAV differs from opening capital",
            )
        by_start[start] = series
    return by_start


def _scenarios(items, config, reader):
    require(isinstance(items, list) and 1 <= len(items) <= 10, "expected 1 to 10 scenarios")
    require(
        len(items) * len(config["calendar"]) * len(config["starts"]) <= 20_000_000,
        "too many start-session combinations",
    )
    result = {}
    for item in items:
        require(isinstance(item, dict), "expected a scenario")
        mode, sid = item.get("mode"), item.get("id")
        require(
            isinstance(sid, str) and re.fullmatch("[a-z0-9][a-z0-9-]{0,39}", sid),
            "invalid scenario id",
        )
        require(sid not in result, "duplicate scenario id")
        if mode == "existing_history":
            fields(item, "id mode series", "history")
            source = reader.read(item["series"])
            data = {start: source for start in config["starts"]}
        else:
            require(mode == "new_account", "unknown scenario mode")
            fields(item, "id mode replays", "new account")
            data = _replays(item["replays"], reader, config)
        result[sid] = {"id": sid, "mode": mode, "sources": data}
    return list(result.values())


def load(path):
    path = Path(path)
    raw = _read(path, MAX_BYTES)
    data = json.loads(
        raw.decode("utf-8-sig"),
        parse_float=Decimal,
        parse_constant=_bad_number,
        object_pairs_hook=_object,
    )
    config = _config(data)
    config["manifest_sha256"] = hashlib.sha256(raw).hexdigest()
    config["scenarios"] = _scenarios(data["scenarios"], config, SeriesReader(path.parent, config))
    return config
