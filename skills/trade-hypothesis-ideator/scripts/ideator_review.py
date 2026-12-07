"""Shared checks and strict JSON decoding for local strategy designs."""

import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("edge", "property", "indicator", "risk", "execution")
ROLES = ("edge", "context", "selection", "entry", "exit", "sizing", "execution", "evaluation")
STATUSES = ("hypothesis", "design_complete", "backtested", "paper_observed", "live_observed")


def parse_json(raw):
    """Decode the exact bytes used to compute the specification or snapshot digest."""

    def unique_keys(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError(f"Duplicate JSON key {key!r}")
            data[key] = value
        return data

    def invalid_constant(value):
        raise ValueError("Non-finite JSON number: " + value)

    def finite_float(value):
        result = float(value)
        if not math.isfinite(result):
            raise ValueError("Non-finite JSON number: " + value)

        if result == 0 and any(c in "123456789" for c in value.lower().split("e")[0]):
            raise ValueError("JSON number underflows to zero")
        return result

    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique_keys,
        parse_constant=invalid_constant,
        parse_float=finite_float,
    )


def read_json(path):
    return parse_json(Path(path).read_bytes())


def text(value):
    return isinstance(value, str) and bool(value.strip())


def array(obj, name):
    """Safely iterate a field whose structural errors were recorded by Review.fields."""
    value = obj.get(name)
    return value if isinstance(value, list) else []


def number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except (OverflowError, ValueError):
        return False


def integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def catalog():
    obj = read_json(ROOT / "references" / "catalog.json")
    if not isinstance(obj, dict) or not isinstance(obj.get("cards"), list):
        raise ValueError("Catalog must be an object with a cards array")
    return obj


class Review:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, path, message):
        self.errors.append({"path": path, "message": message})

    def warn(self, path, message, blocking=False):
        self.warnings.append({"path": path, "message": message, "blocking": blocking})

    def fields(self, obj, path, strings=(), arrays=(), objects=()):
        if not isinstance(obj, dict):
            self.error(path, "Expected an object")
            return {}
        for name in strings:
            value = obj.get(name)
            if not text(value):
                self.error(path + "." + name, "Expected non-empty text")
        for name in arrays:
            if not isinstance(obj.get(name), list):
                self.error(path + "." + name, "Expected an array")
        for name in objects:
            if not isinstance(obj.get(name), dict):
                self.error(path + "." + name, "Expected an object")
        return obj

    def finite(self, obj, path, names, minimum=0):
        for name in names:
            value = obj.get(name)
            if not number(value) or value < minimum:
                self.error(path + "." + name, "Expected a finite number >= " + str(minimum))

    def boolean(self, obj, path, names):
        for name in names:
            if not isinstance(obj.get(name), bool):
                self.error(path + "." + name, "Expected a boolean")

    def scan(self, value, path="$"):
        if isinstance(value, dict):
            for key, child in value.items():
                self.scan(child, path + "." + str(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                self.scan(child, path + "[" + str(index) + "]")
        elif isinstance(value, str) and re.match(
            r"^(TBD|TODO|UNSET)\b|^<[^>]+>$", value.strip(), re.I
        ):
            self.warn(path, "Unresolved placeholder", True)
        elif isinstance(value, (int, float)) and not isinstance(value, bool) and not number(value):
            self.error(path, "Non-finite or out-of-range numeric value")

    def result(self):
        state = (
            "invalid"
            if self.errors
            else (
                "requires_resolution"
                if any(w["blocking"] for w in self.warnings)
                else "ready_for_research"
            )
        )
        return {
            "readiness": state,
            "errors": self.errors,
            "warnings": self.warnings,
            "scope": "Checks declared research contracts only. Data, formulas, backtest results and profitability are unverified.",
        }
