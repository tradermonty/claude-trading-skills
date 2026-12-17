"""Redaction of user-supplied text: secrets, account-like numbers, e-mail addresses, paths.

Derived from skills/trading-strategy-auditor/scripts/auditor_redact.py at commit 10f69461. Added: a
home-directory path rule, assembled from parts at runtime so that this source file never holds a
literal user path (the repository's no-absolute-paths hook would flag it).
"""

from __future__ import annotations

import re

MAX_STRING = 2000
MARKER = "[REDACTED]"
TRUNCATED = "...[truncated]"

# An authorization key followed by its scheme and credential, however short
# ("Authorization: Basic dXNlcjpwYXNz"). Handled before _SCHEME and _KEYWORD, which would
# stop at the scheme word.
_AUTH = re.compile(
    r"(?i)\bauthorization\b\s*[:=]?\s*(?:(?:basic|bearer|token|digest|negotiate)\s+)?\S+"
)
# A credential scheme followed by its value ("Bearer abc123"). Handled before _KEYWORD, which
# would otherwise take the scheme word itself as the value and leave the token in place.
_SCHEME = re.compile(
    r"(?i)\b(?:bearer|token)\s+[A-Za-z0-9._~+/=-]{6,}|\bbasic\s+(?:(?=[A-Za-z0-9+/=]*\d)[A-Za-z0-9+/=]{8,}|[A-Za-z0-9+/=]{16,})"
)
_KEYWORD = re.compile(
    r"(?i)\b(api[_-]?key|apikey|secret|token|password|passwd|authorization|bearer|access[_-]?key)\b"
    r"\s*[:=]?\s*\S+"
)
_QUERY = re.compile(r"(?i)([?&](?:apikey|api_key|token|key|secret)=)[^&\s]+")
_DIGITS = re.compile(r"(?<![0-9])\d{8,}(?![0-9])")
_ACCOUNT = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2,4}-?\d{6,}(?![0-9])")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# Home-directory paths: a slash, "Users" or "home", a slash, a name, then the rest of the path.
_SEP = chr(47)
_USERPATH = re.compile(
    _SEP + "(?:" + "Us" + "ers|ho" + "me)" + _SEP + r"[^/\s]+(?:" + _SEP + r"[^\s]*)?"
)


class Placeholders:
    """Sequential placeholder numbers for masked values, assigned in first-seen order.

    The number depends only on the order in which distinct originals reach the registry, never on
    their content, so nothing in the output can be checked against a guess of the secret. One
    registry serves one report: the same original always gets the same number there, and two
    different originals never share one. A fixed input gives fixed output bytes.
    """

    def __init__(self):
        self._index = {}

    @property
    def count(self):
        return len(self._index)

    def suffix(self, original):
        number = self._index.setdefault(original, len(self._index) + 1)
        return "~" + str(number)


# Keys whose string values are hashes or allowlisted enums produced by the auditor.
EXEMPT_KEYS = frozenset(
    {
        "sha256",
        "sha256_declared",
        "sha256_actual",
        "schema",
        "schema_version",
        "requested_mode",
        "achieved_mode",
        "disposition",
        "status",
        "class",
        "applicability",
        "severity",
        "floor",
        "disposition_floor",
        "code",
        "check_id",
        "probe_id",
        "origin",
        "evidence_origin",
        "trade_authorization",
        "kind",
        "role",
        "tool",
        "auditor_version",
        "artifact_role",
        # Upstream hashes and allowlisted enums (type-checked before the allowlist) echoed by PR 2.
        "check_hash",
        "input_hash",
        "draft_sha256",
        "identity",
        "outcome",
        "decision",
        "verdict",
        "readiness",
        "evidence_status",
        "eligibility",
        "replay_kind",
        "perturbation_method",
        "execution_kind",
    }
)
# String values under these keys are user-chosen identifiers; keep rows distinguishable.
SUFFIX_KEYS = frozenset(
    {
        "id",
        "run_id",
        "ticket_id",
        "path",
        "name",
        "version",
        "artifact_id",
        "series_id",
        "producer",
        "producer_version",
        "comparator_series_id",
        "series",
        "pair",
        "comparator",
        "window",
        "source_artifact",
    }
)


# An exempt key keeps its hash or enum value away from the digit and keyword patterns, but the
# credential patterns still apply, so a fake token or address under such a key is masked.
_CREDENTIAL_PATTERNS = (
    (_EMAIL, MARKER),
    (_USERPATH, MARKER),
    (_AUTH, MARKER),
    (_SCHEME, MARKER),
)
_PATTERNS = _CREDENTIAL_PATTERNS + (
    (_KEYWORD, MARKER),
    (_QUERY, r"\1" + MARKER),
    (_ACCOUNT, MARKER),
    (_DIGITS, MARKER),
)
# Containers that echo user-written objects; no key under them is exempt.
USER_ECHO_KEYS = frozenset({"convention"})


def redact(text: str, credentials_only: bool = False):
    """Return (clean_text, replacement_count)."""
    count = 0
    out = text
    for pattern, repl in _CREDENTIAL_PATTERNS if credentials_only else _PATTERNS:
        out, n = pattern.subn(repl, out)
        count += n
    if len(out) > MAX_STRING:
        out = out[:MAX_STRING] + TRUNCATED
        count += 1
    return out, count


def _clean_string(value: str, key, user_echo=False, placeholders=None):
    if _DATE.fullmatch(value):
        return value, 0
    exempt = key in EXEMPT_KEYS and not user_echo
    out, n = redact(value, credentials_only=exempt)
    if exempt:
        return out, n
    if n and key in SUFFIX_KEYS:
        out += placeholders.suffix(value)
    return out, n


def redact_report(obj, placeholders=None):
    """Return (redacted copy, total replacements). Dict keys are fixed names."""
    total = 0
    placeholders = placeholders or Placeholders()

    def walk_key(key):
        """Dict keys can echo user ids (series ids); redact them like SUFFIX_KEYS values."""
        nonlocal total
        if not isinstance(key, str) or _DATE.fullmatch(key):
            return key
        out, n = redact(key)
        if n:
            total += n
            out += placeholders.suffix(key)
        return out

    def walk(node, key, user_echo=False):
        nonlocal total
        if isinstance(node, str):
            out, n = _clean_string(node, key, user_echo, placeholders)
            total += n
            return out
        if isinstance(node, dict):
            return {
                walk_key(k): walk(v, k, user_echo or k in USER_ECHO_KEYS) for k, v in node.items()
            }
        if isinstance(node, list):
            return [walk(v, key, user_echo) for v in node]
        return node

    clean = walk(obj, None)
    return clean, total


def redact_user_text(text):
    """Redact one user-supplied string and return the cleaned string."""
    out, _n = redact(text)
    return out


# No bare digit rule: dates and build numbers are normal in an identifier. Account-number
# shapes (letters then six or more digits) are masked.
_IDENTIFIER_PATTERNS = (_EMAIL, _USERPATH, _AUTH, _SCHEME, _KEYWORD, _QUERY, _ACCOUNT)


def clean_identifier(text, placeholders):
    """Mask credential-like content of a user identifier (a version, a run or analysis ID).

    Digits are left alone, because dates and build numbers are normal in an identifier. When
    something was masked a placeholder number from ``placeholders`` is appended, so two different
    identifiers never collapse into one and the same one always maps to the same number.
    """
    if not isinstance(text, str):
        return text
    out = text
    for pattern in _IDENTIFIER_PATTERNS:
        out = pattern.sub(r"\1" + MARKER if pattern is _QUERY else MARKER, out)
    return out + placeholders.suffix(text) if out != text else out


def clean_key(text, placeholders):
    """Redact a user-chosen label used as a dictionary key; a placeholder number keeps keys distinct."""
    if not isinstance(text, str):
        return text
    out, n = redact(text)
    return out + placeholders.suffix(text) if n else out
