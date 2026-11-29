from __future__ import annotations

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "redact", Path(__file__).resolve().parents[1] / "redact.py"
)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
redact = _mod.redact


def test_masks_secrets_and_pii():
    text = (
        "key sk-abcdef1234567890abcd, url https://x/api?apikey=SECRET123456&a=1, "
        "mail bob@example.com, password: hunter2hunter2, sort 12-34-56, "
        "card 4111 1111 1111 1111, GB82 WEST 1234 5698 7654 32"
    )
    out = redact(text)
    for leaked in (
        "sk-abcdef",
        "SECRET123456",
        "bob@example.com",
        "hunter2hunter2",
        "12-34-56",
        "4111 1111",
        "GB82 WEST",
    ):
        assert leaked not in out
    assert "a=1" in out


def test_masks_account_numbers_and_alpaca_keys():
    text = (
        "sort 12-34-56 12345678, account no: 87654321, "
        "APCA_API_KEY_ID=PKABCDEFGHIJ12345678 APCA_API_SECRET_KEY=abcDEF123456ghiJKL789012mnoPQR345678stuv, "
        "bare id AKZYXWVUTSRQPONMLK12, sk-ant-api03-abcdefghijklmnop-qrst"
    )
    out = redact(text)
    for leaked in (
        "12345678",
        "87654321",
        "PKABCDEFGHIJ",
        "abcDEF123456",  # pragma: allowlist secret
        "AKZYXWVU",
        "sk-ant",
        "qrst",
    ):
        assert leaked not in out, leaked


def test_query_param_name_kept():
    assert redact("https://x/api?apikey=SECRET123456&a=1") == "https://x/api?apikey=[REDACTED]&a=1"


def test_plain_text_untouched():
    assert (
        redact("run the breadth screener on the S&P 500")
        == "run the breadth screener on the S&P 500"
    )


def test_empty():
    assert redact("") == ""
