"""Output redaction: secrets, account-like numbers, e-mail addresses and user paths.

Patterns follow the strategy auditor's redaction and add a user-path rule. The path
prefixes are assembled from parts so this file never contains a literal home directory.
"""

from __future__ import annotations

import hashlib
import re

MAX_STRING = 2000
MARKER = "[REDACTED]"
PATH_MARKER = "[REDACTED-PATH]"
TRUNCATED = "...[truncated]"

_AUTH = re.compile(
    r"(?i)\bauthorization\b\s*[:=]?\s*(?:(?:basic|bearer|token|digest|negotiate)\s+)?\S+"
)
_SCHEME = re.compile(
    r"(?i)\b(?:bearer|token)\s+[A-Za-z0-9._~+/=-]{6,}|\bbasic\s+(?:(?=[A-Za-z0-9+/=]*\d)[A-Za-z0-9+/=]{8,}|[A-Za-z0-9+/=]{16,})"
)
_KEYWORD = re.compile(
    r"(?i)\b(api[_-]?key|apikey|secret|token|password|passwd|authorization|bearer|access[_-]?key)\b"
    r"\s*[:=]?\s*\S+"
)
_ASSIGNED_SECRET = re.compile(
    r"(?i)\b(api[_-]?key|apikey|secret|token|password|passwd|access[_-]?key)\b\s*[:=]\s*\S+"
)
_QUERY = re.compile(r"(?i)([?&](?:apikey|api_key|token|key|secret)=)[^&\s]+")
_DIGITS = re.compile(r"(?<![0-9])\d{8,}(?![0-9])")
_ACCOUNT = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2,4}-?\d{6,}(?![0-9])")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

# A POSIX home prefix or a Windows drive-letter users directory, plus one path component.
_HOME_PARTS = ("/" + "Users" + "/", "/" + "home" + "/")
_USER_PATH = re.compile(
    "(?:"
    + "|".join(re.escape(p) for p in _HOME_PARTS)
    + r"|[A-Za-z]:[\\/]+"
    + "Users"
    + r"[\\/]+)[^\s/\\\"']+(?:[/\\][^\s\"']*)?"
)

EXEMPT_KEYS = frozenset(
    {
        "sha256",
        "schema",
        "schema_version",
        "status",
        "class",
        "severity",
        "code",
        "kind",
        "role",
        "tool",
        "origin",
        "type",
        "capture",
        "content_sha256",
        "line_sha256",
        "prev_line_sha256",
        "log_prefix_sha256",
        "params_sha256",
        "plan_sha256",
        "batch",
        "event_id",
        "supersedes",
        "seq",
        "recorded_at",
        "occurred_at",
        "as_of",
        "predeclaration",
        "freshness",
        "completeness",
        "purpose",
        "category",
        "scope",
        "direction",
        "unit",
        "variation_kind",
    }
)
_CREDENTIAL_PATTERNS = (
    (_EMAIL, MARKER),
    (_AUTH, MARKER),
    (_SCHEME, MARKER),
    (_USER_PATH, PATH_MARKER),
)
_PATTERNS = _CREDENTIAL_PATTERNS + (
    (_KEYWORD, MARKER),
    (_QUERY, r"\1" + MARKER),
    (_ACCOUNT, MARKER),
    (_DIGITS, MARKER),
)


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


def has_sensitive(text: str) -> bool:
    """True when free text carries a credential, e-mail address or user path.

    Used at record time for the few fields that are exported without redaction.
    """
    for pattern in (_EMAIL, _AUTH, _SCHEME, _QUERY, _ASSIGNED_SECRET, _USER_PATH):
        if pattern.search(text):
            return True
    return False


def _is_exempt(key) -> bool:
    if not isinstance(key, str):
        return False
    return key in EXEMPT_KEYS or key.endswith("_event_ids") or key.endswith("_event_id")


def _is_suffix_key(key) -> bool:
    return isinstance(key, str) and (
        key.endswith("_id") or key.endswith("_ids") or key in ("id", "path", "name", "label")
    )


def _clean_string(value: str, key):
    if _DATE.fullmatch(value):
        return value, 0
    exempt = _is_exempt(key)
    out, n = redact(value, credentials_only=exempt)
    if exempt:
        return out, n
    if n and _is_suffix_key(key):
        out += "~" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]
    return out, n


def redact_report(obj):
    """Return (redacted copy, total replacements). Dict keys echoing user ids are redacted."""
    total = 0

    def walk_key(key):
        nonlocal total
        if not isinstance(key, str) or _DATE.fullmatch(key):
            return key
        out, n = redact(key)
        if n:
            total += n
            out += "~" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]
        return out

    def walk(node, key):
        nonlocal total
        if isinstance(node, str):
            out, n = _clean_string(node, key)
            total += n
            return out
        if isinstance(node, dict):
            return {walk_key(k): walk(v, k) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v, key) for v in node]
        return node

    return walk(obj, None), total


_SENSITIVE_KEY = re.compile(
    r"(?i)(api[_\-\s]?key|passw(?:or)?d|passwd|credential|authorization|bearer"
    r"|access[_\-\s]?key|private[_\-\s]?key|session[_\-\s]?id)"
)


_SEGMENT_SPLIT = re.compile(r"[^A-Za-z0-9]+|(?<=[a-z0-9])(?=[A-Z])")
_SHORT_SEGMENTS = frozenset({"pass", "pwd", "passwd", "passphrase"})
_AFFIX_WORDS = ("token", "secret")
# Keys that contain token or secret as a word but name no credential.
_NOT_CREDENTIAL = frozenset(
    {
        "tokenizer",
        "tokenize",
        "tokenized",
        "max_tokens",
        "n_tokens",
        "num_tokens",
        "token_count",
        "max_new_tokens",
        "tokens_per_second",
        "tokenization",
        "secretary",
        "secretariat",
    }
)


def is_sensitive_key(key) -> bool:
    """True for a dictionary key that names a credential.

    Compound forms (``api_key``, ``password``) match anywhere in the key. ``pass``, ``pwd``,
    ``passwd`` and ``passphrase`` match only as a whole segment, so ``bypass`` is not masked.
    A segment that starts or ends with ``token`` or ``secret`` is masked, which covers plurals
    and run-together forms such as ``tokens``, ``mysecret``, ``apitoken`` and ``tokenSecret``.
    The exact keys in ``_NOT_CREDENTIAL`` (``tokenizer``, ``max_tokens``, ``token_count``,
    ``secretary`` and a few more) are the only exclusions.
    """
    if not isinstance(key, str):
        return False
    if "_".join(seg.casefold() for seg in _SEGMENT_SPLIT.split(key) if seg) in _NOT_CREDENTIAL:
        return False
    if _SENSITIVE_KEY.search(key):
        return True
    for seg in _SEGMENT_SPLIT.split(key):
        low = seg.casefold()
        if low in _SHORT_SEGMENTS:
            return True
        if low.startswith(_AFFIX_WORDS) or low.endswith(_AFFIX_WORDS):
            return True
    return False


def _mask_all(obj):
    """Replace every leaf under a sensitive key; the structure is kept."""
    if isinstance(obj, dict):
        return {key: _mask_all(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_mask_all(item) for item in obj]
    return MARKER


def redact_values(obj):
    """Redact every string value; values under a sensitive key are masked whole.

    Dictionary keys are kept as written. The key check applies at every depth.
    """
    if isinstance(obj, str):
        return redact(obj)[0]
    if isinstance(obj, dict):
        return {
            key: _mask_all(value) if is_sensitive_key(key) else redact_values(value)
            for key, value in obj.items()
        }
    if isinstance(obj, list):
        return [redact_values(item) for item in obj]
    return obj
