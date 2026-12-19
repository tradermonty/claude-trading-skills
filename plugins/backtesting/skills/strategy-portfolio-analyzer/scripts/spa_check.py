"""Validation error collector and small field validators shared by manifest and scenarios."""

from __future__ import annotations

import math
import re

import spa_series as S

MAX_ERRORS = 60
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


class Checker:
    """Collects validation errors as {code, path, detail}; capped at MAX_ERRORS."""

    def __init__(self):
        self.errors = []
        self.notes = []
        self.truncated = False
        self.total = 0  # every error raised, including those dropped by the MAX_ERRORS cap

    def err(self, code, path="", detail=""):
        self.total += 1
        if len(self.errors) >= MAX_ERRORS:
            self.truncated = True
            return
        self.errors.append({"code": code, "path": path, "detail": detail})

    def bad(self, path, detail):
        self.err("field_invalid:" + path, path, detail)

    def note(self, code, detail=""):
        self.notes.append({"code": code, "detail": detail})


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def get_date(chk, raw, key, path, required=True):
    value = raw.get(key) if isinstance(raw, dict) else None
    if value is None and not required:
        return None
    d = S.parse_date(value)
    if d is None:
        chk.bad(path + "." + key if path else key, "must be a YYYY-MM-DD date")
    return d


TEXT_MAX = 500
LONG_TEXT_MAX = 2000


def text_ok(value, maxlen):
    """True for a string within the length cap that encodes as UTF-8 (no lone surrogates)."""
    if not isinstance(value, str) or len(value) > maxlen:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def check_text(chk, value, path, maxlen=TEXT_MAX, required=False):
    """The one validator for user free text. Returns the text, or None (an error is recorded)."""
    if value is None and not required:
        return None
    if not text_ok(value, maxlen) or (required and not value.strip()):
        chk.bad(path, f"must be text of at most {maxlen} characters without lone surrogates")
        return None
    return value


def get_str(chk, raw, key, path, maxlen=300, required=True):
    value = raw.get(key) if isinstance(raw, dict) else None
    full = path + "." + key if path else key
    if value is None and not required:
        return None
    if not text_ok(value, maxlen) or not value.strip():
        chk.bad(full, f"must be a non-empty string of at most {maxlen} characters")
        return None
    return value
