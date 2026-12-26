"""evaluation_coverage for parabolic-short-trade-planner Phase 1 (#923)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import fmp_client
import parabolic_report_generator as report_generator
import pytest
import screen_parabolic
from evaluation_coverage import validate_evaluation_coverage
from parabolic_live_support import CALENDAR, frozen_datetime, shift_bars

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "dry_run_minimal.json"
AS_OF = "2026-04-30"


def _fixture() -> dict:
    return json.loads(FIXTURE_PATH.read_text())


def _symbol(ticker: str) -> dict:
    for sym in _fixture()["symbols"]:
        if sym["ticker"] == ticker:
            sym = copy.deepcopy(sym)
            sym["bars"] = shift_bars(sym["bars"])
            return sym
    raise AssertionError(ticker)


def _fixture_file(tmp_path: Path, symbols: list[dict], name: str = "fx.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps({"symbols": symbols}), encoding="utf-8")
    return path


def _dry_run(tmp_path: Path, capsys, fixture: Path, *extra: str):
    rc = screen_parabolic.main(
        [
            "--dry-run",
            "--fixture",
            str(fixture),
            "--output-dir",
            str(tmp_path / "out"),
            "--as-of",
            AS_OF,
            *extra,
        ]
    )
    out = capsys.readouterr()
    reports = sorted((tmp_path / "out").glob("*.json"))
    report = json.loads(reports[0].read_text()) if reports else None
    md = sorted((tmp_path / "out").glob("*.md"))[0].read_text() if reports else ""
    if report is not None:
        assert validate_evaluation_coverage(report["evaluation_coverage"]) == []
    return rc, out.out, out.err, report, md


class TestDryRunCoverage:
    def test_complete_candidate_and_rejected(self, tmp_path, capsys):
        fixture = _fixture_file(tmp_path, [_symbol("XYZ"), _symbol("CALM")])
        rc, out, err, report, md = _dry_run(tmp_path, capsys, fixture)

        assert rc == 0
        assert report["evaluation_coverage"] == {
            "schema_version": "1.0",
            "universe_size": 2,
            "evaluated": 2,
            "not_evaluated": 0,
            "not_evaluated_reasons": {},
            "verdict": "complete",
        }
        assert report["candidates_total"] == 1
        assert "ZERO_RESULT_REASON" not in err
        assert "Evaluation coverage: 2/2 evaluated (complete)" in out
        assert "Evaluation coverage: 2/2 evaluated (complete)" in md
        assert "Result undetermined" not in md
        assert "Result undetermined" not in out

    def test_short_history_only_is_not_evaluable_and_undetermined(self, tmp_path, capsys):
        calm = _symbol("CALM")
        calm["bars"] = calm["bars"][:10]
        fixture = _fixture_file(tmp_path, [calm])
        rc, out, err, report, md = _dry_run(tmp_path, capsys, fixture)

        assert rc == 1
        assert report["candidates_total"] == 0
        assert report["evaluation_coverage"] == {
            "schema_version": "1.0",
            "universe_size": 1,
            "evaluated": 0,
            "not_evaluated": 1,
            "not_evaluated_reasons": {"insufficient_history": 1},
            "verdict": "not_evaluable",
        }
        assert "ZERO_RESULT_REASON=insufficient_history" in err
        assert "Result undetermined: incomplete evaluation coverage." in out
        assert "**Result undetermined: incomplete evaluation coverage.**" in md
        assert "Evaluation coverage: 0/1 evaluated (not_evaluable)" in md
        assert "Not evaluated: insufficient_history: 1" in md

    def test_all_price_data_unusable_nonempty_universe_is_not_evaluable(self, tmp_path, capsys):
        symbols = []
        for ticker in ("XYZ", "CALM"):
            sym = _symbol(ticker)
            sym["bars"] = []
            symbols.append(sym)
        fixture = _fixture_file(tmp_path, symbols)
        rc, out, err, report, md = _dry_run(tmp_path, capsys, fixture)

        assert rc == 1
        assert report["evaluation_coverage"]["universe_size"] == 2
        assert report["evaluation_coverage"]["evaluated"] == 0
        assert report["evaluation_coverage"]["verdict"] == "not_evaluable"
        assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"insufficient_history": 2}
        assert "Result undetermined" in out
        assert "Result undetermined" in md
        assert "ZERO_RESULT_REASON=insufficient_history" in err

    def test_rejected_only_is_complete_and_not_undetermined(self, tmp_path, capsys):
        fixture = _fixture_file(tmp_path, [_symbol("CALM")])
        rc, out, err, report, md = _dry_run(tmp_path, capsys, fixture)

        assert rc == 0
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["verdict"] == "complete"
        assert "ZERO_RESULT_REASON=all_rejected_by_thresholds" in err
        assert "Result undetermined" not in md
        assert "Result undetermined" not in out

    def test_empty_fixture_is_not_evaluable(self, tmp_path, capsys):
        fixture = _fixture_file(tmp_path, [])
        rc, out, err, report, md = _dry_run(tmp_path, capsys, fixture)

        assert rc == 1
        assert report["evaluation_coverage"] == {
            "schema_version": "1.0",
            "universe_size": 0,
            "evaluated": 0,
            "not_evaluated": 0,
            "not_evaluated_reasons": {},
            "verdict": "not_evaluable",
        }
        assert "ZERO_RESULT_REASON=no_symbols_evaluated" in err
        assert "Result undetermined" in md

    @pytest.mark.parametrize(
        "extra",
        [
            ("--top", "0"),
            ("--top", "1"),
            ("--top", "30"),
            ("--watch-min-grade", "A"),
            ("--watch-min-grade", "D"),
        ],
    )
    def test_display_filters_do_not_change_coverage(self, tmp_path, capsys, extra):
        fixture = _fixture_file(tmp_path, [_symbol("XYZ"), _symbol("CALM")])
        rc, out, err, report, _md = _dry_run(tmp_path, capsys, fixture, *extra)

        assert report["evaluation_coverage"] == {
            "schema_version": "1.0",
            "universe_size": 2,
            "evaluated": 2,
            "not_evaluated": 0,
            "not_evaluated_reasons": {},
            "verdict": "complete",
        }
        if extra == ("--watch-min-grade", "A") or extra == ("--top", "0"):
            assert rc == 0
            assert (
                "ZERO_RESULT_REASON=all_filtered_by_watch_grade" in err
                or "ZERO_RESULT_REASON=all_truncated_by_top" in err
            )

    def test_duplicate_symbols_count_once(self, tmp_path, capsys):
        fixture = _fixture_file(tmp_path, [_symbol("XYZ"), _symbol("XYZ")])
        rc, _out, _err, report, _md = _dry_run(tmp_path, capsys, fixture)
        assert rc == 0
        assert report["evaluation_coverage"]["universe_size"] == 1
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["verdict"] == "complete"

    def test_duplicate_evaluated_then_unevaluated_keeps_evaluated(self, tmp_path, capsys):
        short = _symbol("XYZ")
        short["bars"] = short["bars"][:10]
        fixture = _fixture_file(tmp_path, [_symbol("XYZ"), short])
        rc, _out, _err, report, _md = _dry_run(tmp_path, capsys, fixture)
        assert rc == 0
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["verdict"] == "complete"

    def test_duplicate_unevaluated_then_evaluated_replaces_reason(self, tmp_path, capsys):
        short = _symbol("XYZ")
        short["bars"] = short["bars"][:10]
        fixture = _fixture_file(tmp_path, [short, _symbol("XYZ")])
        rc, _out, _err, report, _md = _dry_run(tmp_path, capsys, fixture)
        assert rc == 0
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["not_evaluated_reasons"] == {}

    def test_missing_dry_run_profile_marks_candidate_unavailable(self, tmp_path, capsys):
        xyz = _symbol("XYZ")
        xyz["profile"] = {}
        calm = _symbol("CALM")
        fixture = _fixture_file(tmp_path, [xyz, calm])
        rc, out, err, report, md = _dry_run(tmp_path, capsys, fixture)

        assert rc == 0
        assert report["candidates_total"] == 1
        candidate = report["candidates"][0]
        assert candidate["evaluation_unavailable"] == {"profile": "missing_data"}
        assert report["evaluation_coverage"] == {
            "schema_version": "1.0",
            "universe_size": 2,
            "evaluated": 1,
            "not_evaluated": 1,
            "not_evaluated_reasons": {"missing_data": 1},
            "verdict": "partial",
        }
        assert "Evaluation unavailable: profile: missing_data" in md
        assert "ZERO_RESULT_REASON" not in err
        assert "Evaluation coverage: 1/2 evaluated (partial)" in out

    @pytest.mark.parametrize(
        "profile,expected",
        [
            (None, "missing_data"),
            ({}, "missing_data"),
            (["bad"], "invalid_data"),
        ],
    )
    def test_dry_run_profile_failure_reasons(self, tmp_path, capsys, profile, expected):
        xyz = _symbol("XYZ")
        xyz["profile"] = profile
        fixture = _fixture_file(tmp_path, [xyz])
        rc, _out, _err, report, _md = _dry_run(tmp_path, capsys, fixture)
        assert rc == 0
        assert report["candidates"][0]["evaluation_unavailable"] == {"profile": expected}
        assert report["evaluation_coverage"]["not_evaluated_reasons"] == {expected: 1}

    def test_dry_run_rejected_symbol_without_profile_stays_evaluated(self, tmp_path, capsys):
        calm = _symbol("CALM")
        calm["profile"] = None
        fixture = _fixture_file(tmp_path, [calm])
        rc, _out, _err, report, _md = _dry_run(tmp_path, capsys, fixture)
        assert rc == 0
        assert report["candidates"] == []
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["verdict"] == "complete"

    def test_empty_ticker_is_not_a_universe_member(self, tmp_path, capsys):
        empty = _symbol("CALM")
        empty["ticker"] = ""
        fixture = _fixture_file(tmp_path, [empty, _symbol("XYZ")])
        rc, _out, _err, report, _md = _dry_run(tmp_path, capsys, fixture)
        assert rc == 0
        assert report["evaluation_coverage"]["universe_size"] == 1
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["verdict"] == "complete"
        assert [c["ticker"] for c in report["candidates"]] == ["XYZ"]

    def test_live_universe_csv_skips_empty_first_columns(self, tmp_path):
        csv_path = tmp_path / "universe.csv"
        csv_path.write_text(",empty\nXYZ,Valid\n\n", encoding="utf-8")
        args = screen_parabolic.build_arg_parser().parse_args(
            ["--universe", "finviz-csv", "--universe-csv", str(csv_path)]
        )
        assert screen_parabolic._resolve_universe(args, None) == ["XYZ"]


class TestOutcomeTransitions:
    def test_evaluated_to_evaluated_keeps_first(self):
        ledger = {}
        screen_parabolic._record_outcome(ledger, "AAA", "rejected")
        screen_parabolic._record_outcome(ledger, "AAA", "candidate")
        assert ledger["AAA"] == "rejected"

    def test_unevaluated_to_unevaluated_keeps_first_reason(self):
        ledger = {}
        screen_parabolic._record_outcome(ledger, "AAA", "missing_data")
        screen_parabolic._record_outcome(ledger, "AAA", "provider_error")
        assert ledger["AAA"] == "missing_data"

    def test_evaluated_coverage_result_is_not_overwritten(self):
        ledger = {}
        screen_parabolic._record_outcome(ledger, "AAA", None)
        screen_parabolic._record_outcome(ledger, "AAA", "provider_error")
        assert ledger["AAA"] is None
        screen_parabolic._record_outcome(ledger, "BBB", "provider_error")
        screen_parabolic._record_outcome(ledger, "BBB", None)
        assert ledger["BBB"] is None


class FakeClient:
    universe: list | None = [{"symbol": "XYZ"}, {"symbol": "CALM"}]
    earnings: list | None = CALENDAR
    prices: dict = {}
    profiles: dict = {}
    fail_state: dict = {}

    def __init__(self, api_key=None):
        self.api_key = api_key
        self.api_calls_made = 0
        self.rate_limit_reached = False
        self._last_error = None

    def get_sp500_constituents(self):
        return self.universe

    def get_earnings_calendar(self, from_date, to_date):
        return self.earnings

    def get_historical_prices(self, symbol, days=365):
        self.api_calls_made += 1
        state = self.fail_state.get(symbol)
        if state:
            self.rate_limit_reached = bool(state.get("rate_limit_reached", False))
            self._last_error = state.get("last_error")
        else:
            self.rate_limit_reached = False
            self._last_error = None
        return self.prices.get(symbol)

    def get_company_profile(self, symbol):
        state = self.fail_state.get(f"profile:{symbol}")
        if state:
            self.rate_limit_reached = bool(state.get("rate_limit_reached", False))
            self._last_error = state.get("last_error")
            return state.get("payload")
        self.rate_limit_reached = False
        self._last_error = None
        return self.profiles.get(symbol, {"mktCap": 5_000_000_000, "exchangeShortName": "NASDAQ"})


@pytest.fixture
def live(monkeypatch):
    class Client(FakeClient):
        universe = [{"symbol": "XYZ"}, {"symbol": "CALM"}]
        prices = {
            "XYZ": {"symbol": "XYZ", "historical": _symbol("XYZ")["bars"]},
            "CALM": {"symbol": "CALM", "historical": _symbol("CALM")["bars"]},
        }
        profiles = {}
        fail_state = {}

    monkeypatch.setattr(fmp_client, "FMPClient", Client)
    monkeypatch.setenv("FMP_API_KEY", "fixture-key")
    monkeypatch.setattr(screen_parabolic, "datetime", frozen_datetime())
    return Client


def _live(tmp_path: Path, capsys, *extra: str):
    rc = screen_parabolic.main(["--output-dir", str(tmp_path / "out"), *extra])
    out = capsys.readouterr()
    reports = sorted((tmp_path / "out").glob("*.json"))
    report = json.loads(reports[0].read_text()) if reports else None
    md = sorted((tmp_path / "out").glob("*.md"))[0].read_text() if reports else ""
    if report is not None:
        assert validate_evaluation_coverage(report["evaluation_coverage"]) == []
    return rc, out.out, out.err, report, md


class TestLiveCoverage:
    def test_non_mapping_history_is_isolated(self, live, tmp_path, capsys):
        live.prices["CALM"]["historical"] = [None]
        rc, _, _, report, _ = _live(tmp_path, capsys)
        assert rc == 0
        coverage = report["evaluation_coverage"]
        assert coverage["verdict"] == "partial"
        assert coverage["evaluated"] == 1
        assert coverage["not_evaluated_reasons"] == {"invalid_data": 1}
        assert report["data_quality"]["price_fetch_failures"] == ["CALM"]

    @pytest.mark.parametrize("position", [0, 5, None])
    def test_mixed_history_is_invalid_data(self, live, tmp_path, capsys, position):
        # The malformed row may be the latest session, so the rest is not usable.
        bars = list(live.prices["XYZ"]["historical"])
        bars.insert(len(bars) if position is None else position, "malformed")
        live.prices["XYZ"]["historical"] = bars
        rc, _, err, report, _ = _live(tmp_path, capsys)
        assert rc == 1
        assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"invalid_data": 1}
        assert report["data_quality"]["price_fetch_failures"] == ["XYZ"]
        assert report["candidates"] == []
        assert "ZERO_RESULT_REASON=price_fetch_incomplete" in err

    def test_all_non_mapping_histories_fail_closed(self, live, tmp_path, capsys):
        for payload in live.prices.values():
            payload["historical"] = [None]
        with pytest.raises(SystemExit, match="price history fetch failed for all"):
            _live(tmp_path, capsys)
        assert "ZERO_RESULT_REASON=price_fetch_failed_all" in capsys.readouterr().err
        assert not list((tmp_path / "out").glob("*"))

    def test_partial_price_failure_records_provider_error_and_legacy_quality(
        self, live, tmp_path, capsys
    ):
        live.prices = {
            "XYZ": {"symbol": "XYZ", "historical": _symbol("XYZ")["bars"]},
            "CALM": None,
        }
        rc, out, err, report, _md = _live(tmp_path, capsys)
        assert rc == 0
        assert report["evaluation_coverage"] == {
            "schema_version": "1.0",
            "universe_size": 2,
            "evaluated": 1,
            "not_evaluated": 1,
            "not_evaluated_reasons": {"provider_error": 1},
            "verdict": "partial",
        }
        assert report["data_quality"]["symbols_evaluated"] == 1
        assert report["data_quality"]["price_fetch_failures"] == ["CALM"]
        assert "Evaluation coverage: 1/2 evaluated (partial)" in out
        assert "ZERO_RESULT_REASON" not in err

    def test_budget_truncation_marks_unattempted_not_requested(self, live, tmp_path, capsys):
        rc, _out, _err, report, _md = _live(tmp_path, capsys, "--max-api-calls", "1")
        assert rc == 0
        assert report["evaluation_coverage"]["universe_size"] == 2
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"not_requested": 1}
        assert report["evaluation_coverage"]["verdict"] == "partial"

    @pytest.mark.parametrize(
        "state,expected",
        [
            ({"rate_limit_reached": True}, "rate_limited"),
            ({"last_error": "HTTP 402 - Restricted Endpoint"}, "plan_gated"),
            ({"last_error": "HTTP 403 - Restricted Endpoint"}, "plan_gated"),
        ],
    )
    def test_rate_limit_and_plan_gated_reasons(self, live, tmp_path, capsys, state, expected):
        fail_state = {"CALM": dict(state)}
        live.fail_state = fail_state
        live.prices["CALM"] = None
        _rc, _out, _err, report, _md = _live(tmp_path, capsys)
        assert report["evaluation_coverage"]["not_evaluated_reasons"] == {expected: 1}

    @pytest.mark.parametrize(
        "payload,expected",
        [
            (None, "provider_error"),
            ({}, "missing_data"),
            ([], "missing_data"),
            ({"symbol": "CALM"}, "invalid_data"),
            ({"symbol": "CALM", "historical": "bad"}, "invalid_data"),
            ({"symbol": "CALM", "historical": [{"date": "bad"}]}, "invalid_data"),
            (
                {"symbol": "CALM", "historical": [{"date": "2026-05-01", "close": 1}]},
                "missing_data",
            ),
        ],
    )
    def test_price_payload_failure_reasons(self, live, tmp_path, capsys, payload, expected):
        live.prices["CALM"] = payload
        _rc, _out, _err, report, _md = _live(tmp_path, capsys)
        assert report["evaluation_coverage"]["not_evaluated_reasons"] == {expected: 1}

    def test_short_history_reason_is_insufficient_history(self, live, tmp_path, capsys):
        live.prices["CALM"] = {"symbol": "CALM", "historical": _symbol("CALM")["bars"][:10]}
        _rc, _out, _err, report, _md = _live(tmp_path, capsys)
        assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"insufficient_history": 1}

    def test_cached_usable_payload_wins_over_rate_limit_flag(self, live, tmp_path, capsys):
        live.universe = [{"symbol": "XYZ"}]
        live.fail_state = {"XYZ": {"rate_limit_reached": True}}
        live.prices = {"XYZ": {"symbol": "XYZ", "historical": _symbol("XYZ")["bars"]}}
        rc, _out, _err, report, _md = _live(tmp_path, capsys)
        assert rc == 0
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["verdict"] == "complete"

    @pytest.mark.parametrize(
        "state,expected",
        [
            ({"payload": None}, "provider_error"),
            ({"payload": {}}, "missing_data"),
            ({"payload": []}, "missing_data"),
            ({"payload": ["bad"]}, "invalid_data"),
            ({"payload": None, "rate_limit_reached": True}, "rate_limited"),
            ({"payload": None, "last_error": "HTTP 402 - Limited"}, "plan_gated"),
        ],
    )
    def test_profile_failure_marks_candidate_unavailable(
        self, live, tmp_path, capsys, state, expected
    ):
        live.universe = [{"symbol": "XYZ"}]
        live.fail_state = {"profile:XYZ": dict(state)}
        rc, _out, _err, report, md = _live(tmp_path, capsys)
        assert rc == 0
        assert report["candidates_total"] == 1
        assert report["candidates"][0]["evaluation_unavailable"] == {"profile": expected}
        assert report["evaluation_coverage"] == {
            "schema_version": "1.0",
            "universe_size": 1,
            "evaluated": 0,
            "not_evaluated": 1,
            "not_evaluated_reasons": {expected: 1},
            "verdict": "not_evaluable",
        }
        assert f"Evaluation unavailable: profile: {expected}" in md

    def test_profile_failure_does_not_change_zero_result_codes(self, live, tmp_path, capsys):
        live.universe = [{"symbol": "XYZ"}]
        live.fail_state = {"profile:XYZ": {"payload": None}}
        rc, _out, err, _report, _md = _live(tmp_path, capsys, "--watch-min-grade", "A")
        assert rc == 0
        assert "ZERO_RESULT_REASON=all_filtered_by_watch_grade" in err
        assert "price_fetch_incomplete" not in err

        top0_dir = tmp_path / "top0"
        top0_dir.mkdir()
        rc, _out, err, _report, _md = _live(top0_dir, capsys, "--top", "0")
        assert rc == 0
        assert "ZERO_RESULT_REASON=all_truncated_by_top" in err
        assert "price_fetch_incomplete" not in err

    def test_profile_failure_on_rejected_symbol_stays_evaluated(self, live, tmp_path, capsys):
        live.universe = [{"symbol": "CALM"}]
        live.fail_state = {"profile:CALM": {"payload": None}}
        rc, _out, _err, report, _md = _live(tmp_path, capsys)
        assert rc == 0
        assert report["evaluation_coverage"]["universe_size"] == 1
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["verdict"] == "complete"

    def test_profile_without_optional_fields_still_evaluates_candidate(
        self, live, tmp_path, capsys
    ):
        live.universe = [{"symbol": "XYZ"}]
        live.profiles = {"XYZ": {"mktCap": 5_000_000_000}}
        rc, _out, _err, report, _md = _live(tmp_path, capsys)
        assert rc == 0
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["verdict"] == "complete"
        assert "evaluation_unavailable" not in report["candidates"][0]

    def test_cached_valid_profile_wins_over_rate_limit_flag(self, live, tmp_path, capsys):
        live.universe = [{"symbol": "XYZ"}]
        live.fail_state = {
            "profile:XYZ": {
                "payload": {"mktCap": 5_000_000_000},
                "rate_limit_reached": True,
            }
        }
        rc, _out, _err, report, _md = _live(tmp_path, capsys)
        assert rc == 0
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["verdict"] == "complete"
        assert "evaluation_unavailable" not in report["candidates"][0]

    def test_duplicate_profile_success_and_failure_order(self, live, tmp_path, capsys, monkeypatch):
        def sequence(*results):
            remaining = list(results)

            def profile(self, symbol):
                self.rate_limit_reached = False
                self._last_error = None
                return remaining.pop(0)

            return profile

        monkeypatch.setattr(live, "get_company_profile", sequence({"mktCap": 5_000_000_000}, None))
        live.universe = [{"symbol": "XYZ"}, {"symbol": "XYZ"}]
        rc, _out, _err, report, _md = _live(tmp_path, capsys)
        assert rc == 0
        assert report["evaluation_coverage"]["universe_size"] == 1
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["verdict"] == "complete"

        reverse_dir = tmp_path / "reverse"
        reverse_dir.mkdir()
        monkeypatch.setattr(live, "get_company_profile", sequence(None, {"mktCap": 5_000_000_000}))
        rc, _out, _err, report, _md = _live(reverse_dir, capsys)
        assert rc == 0
        assert report["evaluation_coverage"]["evaluated"] == 1
        assert report["evaluation_coverage"]["verdict"] == "complete"


class TestLegacyReportCompatibility:
    def test_build_json_report_without_coverage_has_no_block(self):
        report = report_generator.build_json_report(
            candidates=[],
            mode="safe_largecap",
            universe="sp500",
            as_of="2026-04-30",
        )
        assert "evaluation_coverage" not in report
        md = report_generator.build_markdown_report(report)
        assert "Evaluation coverage" not in md
        assert "Result undetermined" not in md
