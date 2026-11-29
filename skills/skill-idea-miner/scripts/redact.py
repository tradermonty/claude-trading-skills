"""Best-effort redaction of secrets and personal data from session-log text.

Applied to every string before it is sent to an LLM or written to disk.
This is defence in depth, not a guarantee: review output before sharing.
"""

from __future__ import annotations

import re

_PLACEHOLDER = "[REDACTED]"

# (pattern, replacement). Errs towards over-redaction: long digit runs (e.g. ms timestamps)
# and dd-dd-dd dates are masked too.
_RULES: list[tuple[re.Pattern[str], str]] = [
    # Provider-style API keys / tokens
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"), _PLACEHOLDER),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"), _PLACEHOLDER),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), _PLACEHOLDER),
    (re.compile(r"\b[PA]K[0-9A-Z]{18}\b"), _PLACEHOLDER),  # Alpaca key IDs (paper PK…, live AK…)
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b"), _PLACEHOLDER),
    (
        re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
        _PLACEHOLDER,
    ),  # JWT
    # Query-string keys (keep the parameter name)
    (re.compile(r"(?i)([?&](?:apikey|api_key|token|key)=)[^&\s\"']+"), r"\1" + _PLACEHOLDER),
    # key=value / key: value style secrets, incl. env names like APCA_API_SECRET_KEY=...
    (
        re.compile(
            r"(?i)\b\w*(?:api[_-]?key|apikey|secret|token|password|passwd|authorization)\w*"
            r"(?:\s*[:=]\s*|\s+)(?:bearer\s+)?[\"']?[A-Za-z0-9_\-\.\/+=]{8,}[\"']?"
        ),
        _PLACEHOLDER,
    ),
    # Private key blocks
    (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
        _PLACEHOLDER,
    ),
    # Emails
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"), _PLACEHOLDER),
    # IBAN, UK sort code (+ following 8-digit account number), card-like numbers
    (re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}\b"), _PLACEHOLDER),
    (re.compile(r"\b\d{2}-\d{2}-\d{2}\b(?:[\s,:/]+\d{8}\b)?"), _PLACEHOLDER),
    (re.compile(r"(?i)\b(account(?:\s*(?:no|number|#))?[\s.:#]*)\d{8}\b"), r"\1" + _PLACEHOLDER),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), _PLACEHOLDER),
]


def redact(text: str) -> str:
    """Return ``text`` with secrets and common personal identifiers masked."""
    if not text:
        return text
    for pat, repl in _RULES:
        text = pat.sub(repl, text)
    return text


def redact_obj(obj):
    """Recursively redact every string (including dict keys) in a YAML/JSON-like object."""
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {redact_obj(k): redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact_obj(v) for v in obj]
    return obj
