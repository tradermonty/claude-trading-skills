"""Offline CLI/report regressions for the Issue #293 coverage ratchet."""

import copy
import json
import sys
from datetime import datetime, timedelta
from types import SimpleNamespace

import analyze_earnings_trades as analyzer
import pytest
import requests
from evaluation_coverage import validate_evaluation_coverage


def _prices(gap, base=100, count=250):
    day = datetime(2026, 10, 2)
    rows = []
    while len(rows) < count:
        if day.weekday() < 5:
            index = len(rows)
            close = base * (1 - index * 0.001)
            rows.append(
                {
                    "date": day.date().isoformat(),
                    "open": close,
                    "high": close * 1.02,
                    "low": close * 0.98,
                    "close": close,
                    "volume": 3_000_000 if index < 20 else 1_000_000,
                }
            )
        day -= timedelta(days=1)
    rows[0]["open"] = rows[1]["close"] * (1 + gap / 100)
    return rows


@pytest.fixture
def cli(monkeypatch, tmp_path):
    monkeypatch.delenv("FMP_API_KEY", raising=False)

    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected HTTP request")

    monkeypatch.setattr(requests.sessions.Session, "request", forbidden)

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 10, 2, 18, 30, tzinfo=tz)

    monkeypatch.setattr(analyzer, "datetime", FixedDatetime)
    histories = {
        "ALPHA": _prices(3),
        "BETA": _prices(9),
        "LOW": _prices(3, base=20),
        "FLAT": _prices(0),
        "SHORT": _prices(3, count=49),
    }
    calendar = [
        {"symbol": symbol, "date": "2026-10-01", "time": "" if symbol == "ALPHA" else "amc"}
        for symbol in [*histories, "TINY"]
    ]
    profiles = {
        row["symbol"]: {
            "companyName": f"{row['symbol']} Inc.",
            "exchange": "NASDAQ",
            "marketCap": 5_000_000_000 if row["symbol"] == "BETA" else 1_000_000_000,
            "price": 100,
            "sector": "Technology",
            "industry": "Software",
        }
        for row in calendar
    }
    profiles["TINY"]["marketCap"] = 100_000_000
    state = {
        "history_calls": [],
        "calendar_calls": [],
        "init": [],
        "profiles": profiles,
        "calendar": calendar,
        "histories": histories,
        "failures": {},
    }

    class Client:
        US_EXCHANGES = analyzer.FMPClient.US_EXCHANGES

        def __init__(self, api_key, max_api_calls):
            state["init"].append((api_key, max_api_calls))
            self.api_calls_made = 0
            self.max_api_calls = max_api_calls

        def get_earnings_calendar(self, start, end):
            state["calendar_calls"].append((start, end))
            self.api_calls_made += 1
            return copy.deepcopy(calendar)

        def get_company_profiles(self, symbols):
            assert set(symbols) == {row["symbol"] for row in calendar}
            self.api_calls_made += 1
            return copy.deepcopy(profiles)

        def get_historical_prices(self, symbol, days):
            state["history_calls"].append((symbol, days))
            self.api_calls_made += 1
            self._last_failure_kind, self._last_error = state["failures"].get(symbol, (None, None))
            return copy.deepcopy(histories[symbol])

        def get_api_stats(self):
            return {
                "api_calls_made": self.api_calls_made,
                "max_api_calls": self.max_api_calls,
                "budget_remaining": self.max_api_calls - self.api_calls_made,
                "rate_limit_reached": False,
            }

    monkeypatch.setattr(analyzer, "FMPClient", Client)
    output = tmp_path / "reports"

    def run(*options):
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "analyze_earnings_trades.py",
                "--api-key",
                "offline",
                "--as-of",
                "2026-10-02",
                "--lookback-days",
                "3",
                "--min-market-cap",
                "500000000",
                "--min-gap",
                "2",
                "--output-dir",
                str(output),
                *options,
            ],
        )
        analyzer.main()
        files = sorted(output.iterdir())
        assert [path.suffix for path in files] == [".json", ".md"]
        assert all("2026-10-02_183000" in path.name for path in files)
        report = json.loads(files[0].read_text())
        assert validate_evaluation_coverage(report["evaluation_coverage"]) == []
        assert "data_provenance" in report
        return report, files[1].read_text()

    return run, state, output


def test_cli_top_limit_preserves_full_summary_and_real_reports(cli, capsys):
    run, state, _ = cli
    report, markdown = run("--top", "1")
    assert report["schema_version"] == "1.0"
    assert [row["symbol"] for row in report["results"]] == ["BETA"]
    assert report["results"][0]["gap_pct"] == pytest.approx(9)
    assert report["results"][0]["current_price"] == 100
    assert report["summary"]["total"] == 3
    # TINY (market cap) and FLAT (measured gap) were evaluated, unlike SHORT.
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"insufficient_history": 1}
    assert "**Total Screened:** 3 · Evaluated: 5 / 6 (partial)" in markdown
    assert report["sector_distribution"] == {"Technology": 3}
    metadata = report["metadata"]
    assert metadata["generated_at"] == "2026-10-02T18:30:00"
    assert metadata["lookback_days"] == 3
    assert metadata["min_market_cap"] == 500_000_000
    assert metadata["min_gap"] == 2
    assert metadata["entry_filter_applied"] is False
    assert metadata["timing_unknown_count"] == 1
    assert metadata["timing_candidates_total"] == 5
    assert state["calendar_calls"] == [("2026-09-29", "2026-10-02")]
    assert state["init"] == [("offline", 200)]
    assert state["history_calls"] == [
        (symbol, 250) for symbol in ["ALPHA", "BETA", "LOW", "FLAT", "SHORT"]
    ]
    assert "Showing top 1 of 3 candidates" in markdown
    assert "**Timing unknown:** 1 of 5" in markdown
    assert "| 1 | **BETA** |" in markdown
    streams = capsys.readouterr()
    assert streams.out == ""
    assert "SKIP (insufficient data: 49 days)" in streams.err
    assert "SKIP (gap 0.0% < min 2.0%)" in streams.err


def test_cli_entry_filter_removes_low_price_and_updates_summary(cli):
    run, _, _ = cli
    report, markdown = run("--apply-entry-filter")
    assert [row["symbol"] for row in report["results"]] == ["BETA", "ALPHA"]
    assert report["results"][0]["composite_score"] > report["results"][1]["composite_score"]
    assert report["results"][1]["earnings_timing"] == "unknown"
    assert report["summary"]["total"] == 2
    assert report["metadata"]["total_screened"] == 2
    assert report["metadata"]["entry_filter_applied"] is True
    assert report["evaluation_coverage"]["evaluated"] == 5
    assert "| 2 | **ALPHA** |" in markdown
    assert "LOW" not in markdown


def test_cli_budget_trims_to_largest_candidate_before_analysis(cli, capsys):
    run, state, _ = cli
    report, _ = run("--max-api-calls", "3")
    assert state["init"] == [("offline", 3)]
    assert state["history_calls"] == [("BETA", 250)]
    assert [row["symbol"] for row in report["results"]] == ["BETA"]
    assert report["metadata"]["api_stats"]["api_calls_made"] == 3
    assert report["metadata"]["api_stats"]["budget_remaining"] == 0
    assert report["metadata"]["timing_candidates_total"] == 1
    assert report["metadata"]["timing_unknown_count"] == 0
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"not_requested": 4}
    assert "Trimmed to 1 candidates (by market cap)." in capsys.readouterr().err


def test_all_history_fetches_fail_is_undetermined(cli, capsys):
    run, state, _ = cli
    state["calendar"].pop()  # Leave only symbols eligible for history.
    for symbol in state["histories"]:
        state["histories"][symbol] = None
    state["failures"] = {
        "ALPHA": ("http_4xx", "HTTP 402 - secret-response"),
        "BETA": ("transport", "request exception: secret-response"),
        "LOW": ("response_contract", None),
        "SHORT": ("http_429", "HTTP 429"),
    }
    report, markdown = run()
    assert report["results"] == []
    assert report["evaluation_coverage"] == {
        "schema_version": "1.0",
        "universe_size": 5,
        "evaluated": 0,
        "not_evaluated": 5,
        "not_evaluated_reasons": {
            "invalid_data": 1,
            "missing_data": 1,
            "plan_gated": 1,
            "provider_error": 1,
            "rate_limited": 1,
        },
        "verdict": "not_evaluable",
    }
    assert "secret-response" not in json.dumps(report)
    for text in (markdown, capsys.readouterr().err):
        assert "Evaluated: 0 / 5 (not_evaluable)" in text
        assert "undetermined" in text
        assert "provider_error (1)" in text
        assert "secret-response" not in text


def test_generated_client_reports_plan_gating_after_both_endpoints_fail(monkeypatch, tmp_path):
    """Exercise the stable and legacy history calls with a real offline client."""
    failed = []

    def get(self, url, params, timeout):
        if url.endswith("/earnings-calendar"):
            body = [{"symbol": symbol, "date": "2026-10-02"} for symbol in ("AAA", "BBB")]
        elif url.endswith("/profile"):
            body = [{"symbol": params["symbol"], "marketCap": 1_000_000_000, "exchange": "NYSE"}]
        else:
            assert "historical-price" in url
            failed.append(url)
            return SimpleNamespace(status_code=402, text="plan restriction: private response")
        return SimpleNamespace(status_code=200, json=lambda: body)

    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.setattr(analyzer.FMPClient, "RATE_LIMIT_DELAY", 0)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "analyzer",
            "--api-key",
            "offline",
            "--as-of",
            "2026-10-02",
            "--lookback-days",
            "0",
            "--output-dir",
            str(tmp_path),
        ],
    )
    analyzer.main()
    assert len(failed) == 4
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    coverage = report["evaluation_coverage"]
    assert validate_evaluation_coverage(coverage) == []
    assert coverage["verdict"] == "not_evaluable"
    assert coverage["not_evaluated_reasons"] == {"plan_gated": 2}
    assert "private response" not in json.dumps(report)
    assert "undetermined" in next(tmp_path.glob("*.md")).read_text()


def test_missing_profiles_and_duplicate_symbols_cannot_hide_partial_zero(cli):
    run, state, _ = cli
    state["calendar"].append(state["calendar"][0])
    del state["profiles"]["ALPHA"]
    state["profiles"]["BETA"]["marketCap"] = float("nan")
    state["profiles"]["LOW"]["exchange"] = "TSX"
    state["profiles"]["SHORT"].pop("exchange")
    report, markdown = run()
    assert report["results"] == []
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {
        "missing_data": 2,
        "invalid_data": 1,
    }
    assert "**Total Screened:** 0 · Evaluated: 3 / 6 (partial)" in markdown
    assert "undetermined" in markdown


def test_completed_filter_rejections_are_a_measured_zero(cli, capsys):
    run, state, _ = cli
    # A measured gap or price can reject a stock even without a 200-day average.
    state["histories"]["SHORT"] = _prices(0, count=60)
    state["histories"]["LOW"] = _prices(3, base=20, count=60)
    state["histories"]["ALPHA"] = _prices(0)
    state["histories"]["BETA"] = _prices(0)
    report, markdown = run("--apply-entry-filter")
    assert report["results"] == []
    assert report["evaluation_coverage"]["verdict"] == "complete"
    assert "Evaluated: 6 / 6 (complete)" in markdown
    assert "undetermined" not in markdown + capsys.readouterr().err


def test_fallback_scores_remain_ranked_without_implying_full_evidence(cli):
    run, state, _ = cli
    state["histories"]["SHORT"] = _prices(3, count=100)
    for bar in state["histories"]["SHORT"]:
        bar["volume"] = 0
    report, markdown = run()
    row = next(r for r in report["results"] if r["symbol"] == "SHORT")
    assert row["evaluation_unavailable"] == {
        "volume_trend": "invalid_data",
        "ma200_position": "insufficient_history",
    }
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"invalid_data": 1}
    assert "**SHORT** used fallback scores for volume_trend, ma200_position" in markdown


def test_only_consumed_price_windows_affect_coverage(cli):
    run, state, _ = cli
    state["histories"]["ALPHA"][240]["close"] = None  # Beyond all measured windows.
    state["histories"]["ALPHA"][60]["volume"] = None  # Outside 60-bar volume.
    state["histories"]["BETA"][199]["close"] = None  # Inside MA200.
    state["histories"]["LOW"][59]["volume"] = None  # Inside 60-bar volume.
    state["histories"]["SHORT"] = _prices(3, count=100)
    state["histories"]["SHORT"][50]["close"] = None  # Outside MA50. No MA200.
    report, _ = run()
    assert {row["symbol"] for row in report["results"]} == {"ALPHA", "SHORT"}
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {
        "missing_data": 2,
        "insufficient_history": 1,
    }


def test_trend_close_outside_ma200_still_matters(cli):
    run, state, _ = cli
    prices = state["histories"]["ALPHA"]
    state["calendar"][0]["date"] = prices[220]["date"]
    prices[219]["open"] = prices[220]["close"] * 1.05
    prices[240]["close"] = float("nan")
    report, _ = run()
    assert "ALPHA" not in {row["symbol"] for row in report["results"]}
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {
        "invalid_data": 1,
        "insufficient_history": 1,
    }


@pytest.mark.parametrize(
    "timing,adjacent,day,reason",
    [
        ("bmo", 1, None, "missing_data"),
        ("bmo", 1, "2026-10-03", "invalid_data"),
        ("amc", 0, "invalid", "invalid_data"),
        ("unknown", 0, "2026-09-30", "invalid_data"),
    ],
)
def test_gap_needs_dated_ordered_sessions(cli, timing, adjacent, day, reason):
    run, state, _ = cli
    state["calendar"][:] = [
        {
            "symbol": "ALPHA",
            "time": timing,
            "date": "2026-10-02" if timing == "bmo" else "2026-10-01",
        }
    ]
    state["histories"]["ALPHA"][adjacent]["date"] = day
    report, markdown = run("--min-gap", "0")
    assert report["results"] == []
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {reason: 1}
    assert "undetermined" in markdown


def test_invalid_prices_never_count_as_measured_decisions(cli):
    run, state, _ = cli
    state["histories"]["ALPHA"][0]["open"] = None
    state["histories"]["BETA"][1]["close"] = 0
    state["histories"]["LOW"][0]["volume"] = float("nan")
    state["histories"]["FLAT"][0]["open"] = float("inf")
    report, markdown = run()
    assert report["results"] == []
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {
        "missing_data": 1,
        "invalid_data": 3,
        "insufficient_history": 1,
    }
    assert "undetermined" in markdown


def test_cli_filtered_universe_exits_without_report_artifacts(cli, capsys):
    run, state, output = cli
    for profile in state["profiles"].values():
        profile["marketCap"] = 100_000_000
    with pytest.raises(SystemExit) as failure:
        run()
    assert failure.value.code == 0
    assert "ZERO_RESULT_REASON=all_below_market_cap_floor" in capsys.readouterr().err
    assert not state["history_calls"]
    assert not output.exists()


@pytest.mark.parametrize(
    "budget,count,scenario,reason",
    [
        (3, 1, "normal", "profiles_budget_exhausted"),
        (4, 1, "normal", "history_budget_exhausted"),
        (5, 1, "normal", None),
        (None, 197, "normal", "history_budget_exhausted"),
        (5, 1, "fallback", "history_budget_exhausted"),
        (4, 1, "small", "all_below_market_cap_floor"),
        (5, 1, "flat", None),
        (7, 2, "flat_then_fallback", None),
        (7, 2, "default_then_fallback", "history_budget_exhausted"),
        (7, 2, "default_mixed", None),
        (7, 2, "amc_then_fallback", "history_budget_exhausted"),
        (6, 2, "short", "history_budget_exhausted"),
    ],
)
def test_history_budget_boundary(monkeypatch, tmp_path, capsys, budget, count, scenario, reason):
    """Use the generated client's per-day calendar, profile and history budget."""
    calls = []

    def get(self, url, params, timeout):
        endpoint = url.split("/stable/")[-1]
        calls.append(endpoint)
        if endpoint == "earnings-calendar":
            timing = "amc" if scenario in ("amc_then_fallback", "default_then_fallback") else "bmo"
            body = [
                {
                    "symbol": f"TST{i}",
                    "date": "2026-10-02",
                    "time": "amc" if scenario == "default_mixed" and i == 0 else timing,
                }
                for i in range(count)
                if params["from"] == "2026-10-02"
            ]
        elif endpoint == "profile":
            cap = 100 if scenario == "small" else 1_000_000_000
            body = [{"symbol": params["symbol"], "marketCap": cap, "exchange": "NASDAQ"}]
        else:
            assert endpoint == "historical-price-eod/full"
            fallback = scenario == "fallback" or (
                scenario.endswith("_then_fallback") and params["symbol"] == "TST1"
            )
            body = [] if fallback else _prices(0 if scenario.startswith("flat") else 5)
            if scenario == "short":
                body = body[:30]
        return SimpleNamespace(status_code=200, json=lambda: body)

    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.setattr(analyzer.FMPClient, "RATE_LIMIT_DELAY", 0)
    argv = ["analyzer", "--api-key", "offline", "--as-of", "2026-10-02", "--min-gap", "3"]
    if scenario.startswith("default"):
        argv = argv[:-2]
    if budget is not None:
        argv.extend(["--max-api-calls", str(budget)])
    monkeypatch.setattr(sys, "argv", [*argv, "--output-dir", str(tmp_path)])

    if reason:
        with pytest.raises(SystemExit) as exc:
            analyzer.main()
        assert exc.value.code == (0 if scenario == "small" else 1)
        assert not list(tmp_path.iterdir())
    else:
        analyzer.main()
        report = json.loads(next(tmp_path.glob("*.json")).read_text())
        if scenario == "default_mixed":
            assert [r["symbol"] for r in report["results"]] == ["TST1"]
            assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"missing_data": 1}
        if scenario == "flat_then_fallback":
            assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"not_requested": 1}
            assert "undetermined" in next(tmp_path.glob("*.md")).read_text()
        assert report["metadata"]["api_stats"]["budget_remaining"] == 0
        assert len(report["results"]) == (0 if scenario.startswith("flat") else 1)
        assert next(tmp_path.glob("*.md")).is_file()
    assert len(calls) == (budget or 200)
    lines = capsys.readouterr().err.splitlines()
    assert [line for line in lines if "ZERO_RESULT_REASON=" in line] == (
        [f"ZERO_RESULT_REASON={reason}"] if reason else []
    )


def test_no_composite_without_amc_open(monkeypatch):
    prices = _prices(5)
    monkeypatch.setattr(
        analyzer, "calculate_composite_score", lambda **kw: pytest.fail("unobserved gap scored")
    )
    result = analyzer.analyze_stock(prices, prices[0]["date"], "amc")
    assert result["gap"]["warning"]
    assert result["composite"] is None
