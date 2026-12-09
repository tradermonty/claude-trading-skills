"""ZERO_RESULT_REASON codes for screen_parabolic.py (Issue #969)."""

from __future__ import annotations

import json
from pathlib import Path

import fmp_client
import pytest
import screen_parabolic

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "dry_run_minimal.json"
AS_OF = "2026-04-30"


def _fixture() -> dict:
    return json.loads(FIXTURE_PATH.read_text())


def _bars(ticker: str) -> list[dict]:
    for sym in _fixture()["symbols"]:
        if sym["ticker"] == ticker:
            return sym["bars"]
    raise AssertionError(ticker)


def _write_fixture(tmp_path, tickers, mutate=None) -> str:
    data = _fixture()
    data["symbols"] = [s for s in data["symbols"] if s["ticker"] in tickers]
    if mutate:
        mutate(data)
    path = tmp_path / "fx.json"
    path.write_text(json.dumps(data))
    return str(path)


def _reasons(err: str) -> list[str]:
    return [line for line in err.splitlines() if line.startswith("ZERO_RESULT_REASON=")]


def _dry(tmp_path, capsys, fixture, *extra):
    rc = screen_parabolic.main(
        [
            "--dry-run",
            "--fixture",
            fixture,
            "--output-dir",
            str(tmp_path / "out"),
            "--as-of",
            AS_OF,
            *extra,
        ]
    )
    return rc, capsys.readouterr().err


# ---------- dry-run classification ----------


def test_all_rejected_by_thresholds_exits_zero(tmp_path, capsys):
    rc, err = _dry(tmp_path, capsys, _write_fixture(tmp_path, {"CALM"}))
    assert rc == 0
    assert _reasons(err) == ["ZERO_RESULT_REASON=all_rejected_by_thresholds"]
    assert list((tmp_path / "out").glob("*.json"))  # report still written


def test_all_filtered_by_watch_grade_exits_zero(tmp_path, capsys):
    rc, err = _dry(tmp_path, capsys, _write_fixture(tmp_path, {"XYZ"}), "--watch-min-grade", "A")
    assert rc == 0
    assert _reasons(err) == ["ZERO_RESULT_REASON=all_filtered_by_watch_grade"]


def test_insufficient_history_exits_one(tmp_path, capsys):
    def shorten(data):
        data["symbols"][0]["bars"] = data["symbols"][0]["bars"][:10]

    rc, err = _dry(tmp_path, capsys, _write_fixture(tmp_path, {"CALM"}, shorten))
    assert rc == 1
    assert _reasons(err) == ["ZERO_RESULT_REASON=insufficient_history"]


def test_unevaluated_symbol_beats_quiet_rejections(tmp_path, capsys):
    def shorten(data):
        for sym in data["symbols"]:
            if sym["ticker"] == "XYZ":
                sym["bars"] = sym["bars"][:10]

    rc, err = _dry(tmp_path, capsys, _write_fixture(tmp_path, {"CALM", "XYZ"}, shorten))
    assert rc == 1
    assert _reasons(err) == ["ZERO_RESULT_REASON=insufficient_history"]


def test_no_bars_on_or_before_as_of_exits_one(tmp_path, capsys):
    rc, err = _dry(tmp_path, capsys, _write_fixture(tmp_path, {"CALM"}), "--as-of", "2001-01-01")
    assert rc == 1
    assert _reasons(err) == ["ZERO_RESULT_REASON=insufficient_history"]


def test_empty_fixture_is_not_a_quiet_day(tmp_path, capsys):
    rc, err = _dry(tmp_path, capsys, _write_fixture(tmp_path, set()))
    assert rc == 1
    assert _reasons(err) == ["ZERO_RESULT_REASON=no_symbols_evaluated"]


def test_non_empty_result_emits_no_reason(tmp_path, capsys):
    rc, err = _dry(tmp_path, capsys, _write_fixture(tmp_path, {"XYZ", "CALM"}))
    assert rc == 0
    assert _reasons(err) == []


# ---------- live-mode classification ----------


class FakeClient:
    universe: list = [{"symbol": "XYZ"}, {"symbol": "CALM"}]
    earnings: list | None = []
    prices: dict = {}

    def __init__(self, api_key=None):
        self.api_key = api_key
        self.api_calls_made = 0
        self._last_error = None

    def get_sp500_constituents(self):
        return self.universe

    def get_earnings_calendar(self, from_date, to_date):
        return self.earnings

    def get_historical_prices(self, symbol, days=365):
        self.api_calls_made += 1
        return self.prices.get(symbol)

    def get_company_profile(self, symbol):
        return {"mktCap": 5_000_000_000}


@pytest.fixture
def live(monkeypatch):
    class Client(FakeClient):
        universe = [{"symbol": "XYZ"}, {"symbol": "CALM"}]
        earnings = []
        prices = {
            "XYZ": {"symbol": "XYZ", "historical": _bars("XYZ")},
            "CALM": {"symbol": "CALM", "historical": _bars("CALM")},
        }

    monkeypatch.setattr(fmp_client, "FMPClient", Client)
    monkeypatch.setenv("FMP_API_KEY", "fixture-key")
    monkeypatch.setattr(screen_parabolic, "datetime", _FixedDatetime)
    return Client


class _FixedDatetime(screen_parabolic.datetime):
    @classmethod
    def now(cls, tz=None):
        base = screen_parabolic.datetime(2026, 4, 30, 12, 0)
        return base.replace(tzinfo=tz) if tz else base


def _live(tmp_path, capsys, *extra):
    argv = ["--output-dir", str(tmp_path / "out"), *extra]
    try:
        rc = screen_parabolic.main(argv)
    except SystemExit as exc:
        rc = exc.code
    return rc, capsys.readouterr().err


def test_live_all_rejected_exits_zero(live, tmp_path, capsys):
    live.prices = {s: {"symbol": s, "historical": _bars("CALM")} for s in ("XYZ", "CALM")}
    rc, err = _live(tmp_path, capsys)
    assert rc == 0
    assert _reasons(err) == ["ZERO_RESULT_REASON=all_rejected_by_thresholds"]


def test_live_watch_grade_filter_exits_zero(live, tmp_path, capsys):
    live.universe = [{"symbol": "XYZ"}]
    rc, err = _live(tmp_path, capsys, "--watch-min-grade", "A")
    assert rc == 0, err
    assert _reasons(err) == ["ZERO_RESULT_REASON=all_filtered_by_watch_grade"]


def test_live_partial_price_failure_on_empty_run_exits_one(live, tmp_path, capsys):
    live.prices = {"XYZ": None, "CALM": {"symbol": "CALM", "historical": _bars("CALM")}}
    rc, err = _live(tmp_path, capsys)
    assert rc == 1
    assert _reasons(err) == ["ZERO_RESULT_REASON=price_fetch_incomplete"]
    assert list((tmp_path / "out").glob("*.json"))  # report still written


def test_live_budget_truncation_on_empty_run_exits_one(live, tmp_path, capsys):
    live.prices = {s: {"symbol": s, "historical": _bars("CALM")} for s in ("XYZ", "CALM")}
    rc, err = _live(tmp_path, capsys, "--max-api-calls", "1")
    assert rc == 1
    assert _reasons(err) == ["ZERO_RESULT_REASON=universe_truncated_by_budget"]


def test_live_short_history_on_empty_run_exits_one(live, tmp_path, capsys):
    live.prices = {s: {"symbol": s, "historical": _bars("CALM")[:10]} for s in ("XYZ", "CALM")}
    rc, err = _live(tmp_path, capsys)
    assert rc == 1
    assert _reasons(err) == ["ZERO_RESULT_REASON=insufficient_history"]


def test_live_non_empty_run_emits_no_reason(live, tmp_path, capsys):
    rc, err = _live(tmp_path, capsys)
    assert rc == 0
    assert _reasons(err) == []


# ---------- fail-closed paths keep exit 1 and print their code ----------


@pytest.mark.parametrize(
    "attr,value,code,args",
    [
        ("universe", [], "universe_unavailable", []),
        ("universe", None, "universe_unavailable", []),
        ("earnings", None, "earnings_calendar_fetch_failed", []),
        ("earnings", {"Error Message": "x"}, "earnings_calendar_fetch_failed", []),
        ("earnings", ["XYZ"], "earnings_calendar_malformed_rows", []),
        ("prices", {"XYZ": None, "CALM": None}, "price_fetch_failed_all", []),
        ("prices", {}, "max_api_calls_exhausted", ["--max-api-calls", "0"]),
    ],
)
def test_fail_closed_paths_print_code_and_exit_one(live, tmp_path, capsys, attr, value, code, args):
    setattr(live, attr, value)
    rc, err = _live(tmp_path, capsys, *args)
    assert isinstance(rc, str) and rc  # SystemExit(message) -> exit status 1
    assert _reasons(err) == [f"ZERO_RESULT_REASON={code}"]
    assert not (tmp_path / "out").exists()


# ---------- helpers ----------


def test_unknown_reason_falls_back_to_exit_1():
    assert screen_parabolic._emit_zero_result("something_new") == 1


def test_emit_writes_single_line(capsys):
    assert screen_parabolic._emit_zero_result("all_rejected_by_thresholds") == 0
    expected = "ZERO_RESULT_REASON=all_rejected_by_thresholds\n"  # pragma: allowlist secret
    assert capsys.readouterr().err == expected


def test_top_zero_is_not_a_watch_grade_filter(tmp_path, capsys):
    rc, err = _dry(tmp_path, capsys, _write_fixture(tmp_path, {"XYZ"}), "--top", "0")
    assert rc == 0
    assert _reasons(err) == ["ZERO_RESULT_REASON=all_truncated_by_top"]  # pragma: allowlist secret
