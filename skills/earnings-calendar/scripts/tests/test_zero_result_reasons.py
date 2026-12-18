"""ZERO_RESULT_REASON codes for fetch_earnings_fmp.py (Issue #969)."""

import json
import sys

import fetch_earnings_fmp as fetcher
import pytest
import requests

FMPClient = fetcher.FMPClient


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.delenv("FMP_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)

    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected network request")

    monkeypatch.setattr(requests.sessions.Session, "request", forbidden)


def run_main(monkeypatch, capsys, calendar, profiles, calendar_failure=None):
    """Run main() against a fake transport; return (exit_code, stdout, stderr)."""

    def fake(self, url, params=None, quiet=False):
        if url.endswith("/earnings-calendar"):
            if calendar_failure is not None:
                self._last_error = calendar_failure
                return None
            self._last_error = None
            return calendar if params["from"] == "2026-09-07" else []
        symbol = params["symbol"]
        self._last_error = None
        if symbol not in profiles:
            return []
        return [profiles[symbol]]

    monkeypatch.setattr(FMPClient, "_rate_limited_get", fake)
    monkeypatch.setattr(sys, "argv", ["fetch_earnings_fmp.py", "2026-09-07", "2026-09-11", "k"])
    code = 0
    try:
        fetcher.main()
    except SystemExit as exc:
        code = exc.code
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def reasons(stderr):
    return [line for line in stderr.splitlines() if line.startswith("ZERO_RESULT_REASON=")]


ROWS = [
    {"symbol": "AAA", "date": "2026-09-07"},
    {"symbol": "BBB", "date": "2026-09-07"},
]


def p(symbol, cap, exchange):
    row = {"symbol": symbol}
    if cap is not ...:
        row["marketCap"] = cap
    if exchange is not ...:
        row["exchange"] = exchange
    return row


@pytest.mark.parametrize(
    "failure",
    ["HTTP 401 - invalid key", "HTTP 429 (daily rate limit)", "HTTP 503 - outage"],
)
def test_calendar_fetch_failed(monkeypatch, capsys, failure):
    code, out, err = run_main(monkeypatch, capsys, ROWS, {}, calendar_failure=failure)
    assert code == 1
    assert reasons(err) == ["ZERO_RESULT_REASON=calendar_fetch_failed"]
    assert out == ""


def test_calendar_error_message_payload(monkeypatch, capsys):
    code, out, err = run_main(monkeypatch, capsys, {"Error Message": "boom"}, {})
    assert code == 1
    assert reasons(err) == ["ZERO_RESULT_REASON=calendar_fetch_failed"]


def test_empty_calendar_is_quiet_but_unverified(monkeypatch, capsys):
    code, out, err = run_main(monkeypatch, capsys, [], {})
    assert code == 0
    assert json.loads(out) == []
    assert reasons(err) == [
        "ZERO_RESULT_REASON=earnings_calendar_empty_unverified"  # pragma: allowlist secret
    ]


def test_rows_without_symbol(monkeypatch, capsys):
    code, out, err = run_main(monkeypatch, capsys, [{"date": "2026-09-07"}], {})
    assert code == 0
    assert reasons(err) == ["ZERO_RESULT_REASON=no_earnings_rows"]


def test_no_profiles_returned(monkeypatch, capsys):
    code, out, err = run_main(monkeypatch, capsys, ROWS, {})
    assert code == 1
    assert reasons(err) == ["ZERO_RESULT_REASON=no_profiles_returned"]
    assert json.loads(out) == []


def test_profiles_missing_market_cap(monkeypatch, capsys):
    profiles = {"AAA": p("AAA", ..., "NYSE"), "BBB": p("BBB", None, "NYSE")}
    code, out, err = run_main(monkeypatch, capsys, ROWS, profiles)
    assert code == 1
    assert reasons(err) == ["ZERO_RESULT_REASON=profiles_missing_required_field:marketCap"]


def test_profiles_missing_exchange(monkeypatch, capsys):
    profiles = {"AAA": p("AAA", 5e9, ...), "BBB": p("BBB", 6e9, None)}
    code, out, err = run_main(monkeypatch, capsys, ROWS, profiles)
    assert code == 1
    assert reasons(err) == ["ZERO_RESULT_REASON=profiles_missing_required_field:exchange"]


def test_partial_profile_failure_is_incomplete(monkeypatch, capsys):
    # AAA is rejected on usable data, BBB's profile never came back.
    profiles = {"AAA": p("AAA", 1e9, "NYSE")}
    code, out, err = run_main(monkeypatch, capsys, ROWS, profiles)
    assert code == 1
    assert reasons(err) == [
        "ZERO_RESULT_REASON=incomplete_profile_evaluation"  # pragma: allowlist secret
    ]


def test_partial_missing_cap_is_incomplete(monkeypatch, capsys):
    profiles = {"AAA": p("AAA", 1e9, "NYSE"), "BBB": p("BBB", ..., "NYSE")}
    code, out, err = run_main(monkeypatch, capsys, ROWS, profiles)
    assert code == 1
    assert reasons(err) == [
        "ZERO_RESULT_REASON=incomplete_profile_evaluation"  # pragma: allowlist secret
    ]


def test_all_below_market_cap_floor(monkeypatch, capsys):
    profiles = {"AAA": p("AAA", 1e9, "NYSE"), "BBB": p("BBB", 5e8, "NASDAQ")}
    code, out, err = run_main(monkeypatch, capsys, ROWS, profiles)
    assert code == 0
    assert json.loads(out) == []
    assert reasons(err) == ["ZERO_RESULT_REASON=all_below_market_cap_floor"]


def test_all_non_us_exchange(monkeypatch, capsys):
    profiles = {"AAA": p("AAA", 5e9, "LSE"), "BBB": p("BBB", 6e9, "TSX")}
    code, out, err = run_main(monkeypatch, capsys, ROWS, profiles)
    assert code == 0
    assert reasons(err) == ["ZERO_RESULT_REASON=all_non_us_exchange"]


def test_mixed_filters(monkeypatch, capsys):
    profiles = {"AAA": p("AAA", 1e9, "NYSE"), "BBB": p("BBB", 6e9, "TSX")}
    code, out, err = run_main(monkeypatch, capsys, ROWS, profiles)
    assert code == 0
    assert reasons(err) == ["ZERO_RESULT_REASON=mixed_filters_rejected_all"]


def test_low_cap_with_missing_exchange_counts_as_evaluated(monkeypatch, capsys):
    # The cap floor rejected it on usable data, so the missing exchange is moot.
    profiles = {"AAA": p("AAA", 1e9, ...), "BBB": p("BBB", 5e8, "NYSE")}
    code, out, err = run_main(monkeypatch, capsys, ROWS, profiles)
    assert code == 0
    assert reasons(err) == ["ZERO_RESULT_REASON=all_below_market_cap_floor"]


@pytest.mark.parametrize(
    "second",
    [None, p("BBB", None, "NYSE"), p("BBB", 6e9, ...), p("BBB", 6e9, "  ")],
)
def test_passing_symbol_cannot_mask_missing_profile_or_field(monkeypatch, capsys, second):
    profiles = {"AAA": p("AAA", 5e9, "NYSE")}
    if second is not None:
        profiles["BBB"] = second
    code, out, err = run_main(monkeypatch, capsys, ROWS, profiles)
    assert code == 1
    assert out == ""
    assert reasons(err) == [
        "ZERO_RESULT_REASON=incomplete_profile_evaluation"  # pragma: allowlist secret
    ]


def test_non_empty_run_emits_no_reason(monkeypatch, capsys):
    profiles = {"AAA": p("AAA", 5e9, "NYSE"), "BBB": p("BBB", 1e9, ...)}
    code, out, err = run_main(monkeypatch, capsys, ROWS, profiles)
    assert code == 0
    assert [r["symbol"] for r in json.loads(out)] == ["AAA"]
    assert reasons(err) == []


def test_unknown_reason_falls_back_to_exit_1():
    assert fetcher._emit_zero_result("something_new") == 1


def test_emit_writes_single_line(capsys):
    assert fetcher._emit_zero_result("no_earnings_rows") == 0
    assert capsys.readouterr().err == "ZERO_RESULT_REASON=no_earnings_rows\n"
