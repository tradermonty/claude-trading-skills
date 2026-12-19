"""Exercise PEAD's real request budget and ranking under different hash seeds."""

import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest


def _offline_main(scenario):
    """Run in a fresh interpreter with only the HTTP transport replaced."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import requests
    import screen_pead

    failures = {"outage": 503, "gated": 402, "limited": 429}
    count = {"blocked": 184, "ties": 5, "larger": 5, "late": 2, "no_prior": 2}.get(scenario, 1)
    if scenario in failures:
        count = 4  # Outage also exercises both endpoint breakers on the last symbol.
    symbols = [f"TST{i}" for i in reversed(range(count))]
    prices = [
        {
            "date": (date(2026, 10, 16) - timedelta(days=i)).isoformat(),
            "open": 115 if i == 14 and scenario != "flat_bmo" else 105,
            "close": 105,
            "high": 117,
            "low": 99,
            "volume": 20_000,
        }
        for i in range(90)
    ]

    timing = "amc" if scenario.endswith("_amc") else "bmo"
    if scenario == "duplicate_bmo":
        # No earlier session. The event close cannot serve as the prior close.
        prices = prices[:15] + [prices[14].copy()]
    elif scenario == "duplicate_amc":
        prices.insert(13, prices[13].copy())  # Two opens for the next session.
    elif scenario in {"reversed_bmo", "reversed_amc"}:
        prices[13], prices[15] = prices[15], prices[13]
    elif scenario == "bad_date":
        prices[0]["date"] = "2026-10-32"

    def profile(symbol):
        cap = 2_000_000_000 if scenario == "larger" and symbol == "TST4" else 1_000_000_000
        return {"symbol": symbol, "marketCap": 100 if scenario == "small" else cap}

    calls = []

    def get(self, url, params, timeout):
        endpoint = url.split("/stable/")[-1]
        calls.append(endpoint)
        status = 200
        if endpoint == "earnings-calendar":
            body = (
                [{"symbol": s, "date": "2026-10-02", "time": timing} for s in symbols]
                if len(calls) == 1
                else []
            )
        elif endpoint == "company-screener":
            status = 402 if scenario == "blocked" else 200
            body = [profile(s) for s in symbols]
        elif endpoint == "profile":
            body = [profile(params["symbol"])]
        elif "/api/v3/historical-price-full/" in url:
            status = failures.get(scenario, 200)
            body = []
        else:
            assert endpoint == "historical-price-eod/full"
            symbol = params["symbol"]
            status = failures.get(scenario, 200)
            print(f"HISTORY={symbol}")
            failure = scenario == "fallback" or (
                scenario in {"late", "no_prior"} and symbol == "TST1"
            )
            bars = prices[:15] if scenario == "no_prior" else prices
            if scenario == "short":
                bars = prices[:3]
            body = [] if failure else [dict(bar, symbol=symbol) for bar in bars]
        return SimpleNamespace(status_code=status, json=lambda: body, text="restricted")

    requests.Session.get = get
    if scenario == "limited":
        import time

        time.sleep = lambda _: None
    screen_pead.FMPClient.RATE_LIMIT_DELAY = 0
    try:
        screen_pead.main()
    finally:
        print(f"CALLS={len(calls)}")


def _run(output, budget, scenario, *extra, seed=1):
    argv = [sys.executable, __file__, scenario, "--api-key", "offline", "--output-dir", str(output)]
    if budget is not None:
        argv.extend(["--max-api-calls", str(budget)])
    return subprocess.run(
        [*argv, *extra],
        env={**os.environ, "PYTHONHASHSEED": str(seed)},
        capture_output=True,
        text=True,
        timeout=20,
    )


def _assert_coverage(report, verdict, evaluated, total, reasons):
    from evaluation_coverage import validate_evaluation_coverage

    coverage = report["evaluation_coverage"]
    assert validate_evaluation_coverage(coverage) == []
    assert coverage["verdict"] == verdict
    assert coverage["evaluated"] == evaluated
    assert coverage["universe_size"] == total
    assert coverage["not_evaluated_reasons"] == reasons
    assert "data_provenance" in report


def _zero_result_reasons(stderr):
    prefix = "ZERO_RESULT_REASON="
    return [line.removeprefix(prefix) for line in stderr.splitlines() if line.startswith(prefix)]


@pytest.mark.parametrize(
    "budget,scenario,reason",
    [
        (15, "normal", "profiles_budget_exhausted"),
        (16, "normal", "history_budget_exhausted"),
        (17, "normal", None),
        (None, "blocked", "history_budget_exhausted"),
        (17, "fallback", "history_budget_exhausted"),
        (17, "no_prior", "history_budget_exhausted"),
        (18, "no_prior", "history_budget_exhausted"),
        (16, "small", "all_below_market_cap_floor"),
        (17, "flat_bmo", None),
    ],
)
def test_history_budget_boundary(tmp_path, budget, scenario, reason):
    run = _run(tmp_path, budget, scenario)
    assert run.returncode == (1 if reason and scenario != "small" else 0), run.stderr
    assert f"CALLS={budget or 200}" in run.stdout.splitlines()
    assert _zero_result_reasons(run.stderr) == ([reason] if reason else [])
    if reason:
        assert not list(tmp_path.iterdir())
    else:
        report = json.loads(next(tmp_path.glob("*.json")).read_text())
        assert report["metadata"]["api_stats"]["budget_remaining"] == 0
        assert len(report["results"]) == (0 if scenario == "flat_bmo" else 1)
        _assert_coverage(report, "complete", 1, 1, {})
        assert "undetermined" not in run.stdout
        assert "undetermined" not in next(tmp_path.glob("*.md")).read_text()


@pytest.mark.parametrize(
    "scenario,budget,eligible,expected",
    [
        ("ties", 18, 5, ["TST0", "TST1"]),
        ("ties", 21, 5, ["TST0", "TST1", "TST2", "TST3", "TST4"]),
        ("larger", 18, 5, ["TST4", "TST0"]),
        ("late", 18, 2, ["TST0"]),
    ],
)
def test_mode_a_budget_order_and_counts(tmp_path, scenario, budget, eligible, expected):
    for seed in (1, 2, 3):
        output = tmp_path / str(seed)
        run = _run(output, budget, scenario, seed=seed)
        assert run.returncode == 0, run.stderr
        history = [line[8:] for line in run.stdout.splitlines() if line.startswith("HISTORY=")]
        assert history == (["TST0", "TST1"] if scenario == "late" else expected)
        assert f"CALLS={budget}" in run.stdout.splitlines()
        report = json.loads(next(output.glob("*.json")).read_text())
        assert [r["symbol"] for r in report["results"]] == expected
        assert len({r["composite_score"] for r in report["results"]}) == 1
        meta = report["metadata"]
        retained = len(expected)
        omitted = eligible - retained
        status = "partial" if omitted else "complete"
        assert meta["candidates_eligible"] == eligible
        assert meta["candidates_retained"] == retained == meta["timing_candidates_total"]
        assert meta["candidates_omitted_by_budget"] == omitted
        assert meta["budget_status"] == status
        reasons = {"not_requested": omitted} if omitted else {}
        _assert_coverage(report, status, retained, eligible, reasons)
        markdown = next(output.glob("*.md")).read_text()
        assert f"**History budget:** {status}" in markdown
        assert f"{eligible} eligible, {retained} retained, {omitted} omitted by budget" in markdown


@pytest.mark.parametrize(
    "budget,status,reason", [(18, "partial", "not_requested"), (19, "complete", "missing_data")]
)
def test_partial_coverage_after_valid_gap_rejection(tmp_path, budget, status, reason):
    run = _run(tmp_path, budget, "late", "--min-gap", "20")
    assert run.returncode == 0, run.stderr
    assert "ZERO_RESULT_REASON=" not in run.stderr
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert report["results"] == []
    assert report["metadata"]["budget_status"] == status
    _assert_coverage(report, "partial", 1, 2, {reason: 1})
    for text in (next(tmp_path.glob("*.md")).read_text(), run.stdout):
        assert "1 / 2" in text and "undetermined" in text
        assert "No PEAD candidates found" not in text


def _mode_b_source(tmp_path, symbols):
    source = tmp_path / "input.json"
    rows = [
        {
            "symbol": s,
            "earnings_date": "2026-10-02",
            "earnings_timing": "bmo",
            "gap_pct": 5,
            "grade": "B",
        }
        for s in symbols
    ]
    source.write_text(json.dumps({"schema_version": "1.0", "results": rows}))
    return source


@pytest.mark.parametrize("budget", [0, 1])
def test_mode_b_keeps_input_order_and_timing_semantics(tmp_path, budget):
    source = _mode_b_source(tmp_path, ["ZZZ", "AAA"])
    output = tmp_path / "reports"
    run = _run(output, budget, "normal", "--candidates-json", str(source))
    if not budget:
        assert run.returncode == 1
        assert _zero_result_reasons(run.stderr) == ["history_budget_exhausted"]
        assert not output.exists()
        return
    assert run.returncode == 0, run.stderr
    report = json.loads(next(output.glob("*.json")).read_text())
    assert [r["symbol"] for r in report["results"]] == ["ZZZ"]
    assert report["metadata"]["timing_candidates_total"] is None
    assert report["metadata"]["candidates_omitted_by_budget"] == 1
    _assert_coverage(report, "partial", 1, 2, {"not_requested": 1})


@pytest.mark.parametrize(
    "scenario,mode,reason",
    [
        ("outage", "A", "provider_error"),
        ("outage", "B", "provider_error"),
        ("limited", "A", "rate_limited"),
        ("gated", "B", "plan_gated"),
    ],
)
def test_all_history_fetches_fail(tmp_path, scenario, mode, reason):
    output = tmp_path / "reports"
    extra = []
    if mode == "B":
        source = _mode_b_source(tmp_path, ["TST0", "TST1", "TST2", "TST3"])
        extra = ["--candidates-json", str(source)]
    run = _run(output, None, scenario, *extra)
    assert run.returncode == 0, run.stderr
    assert _zero_result_reasons(run.stderr) == []
    report = json.loads(next(output.glob("*.json")).read_text())
    assert report["results"] == []
    assert report["metadata"]["budget_status"] == "complete"
    _assert_coverage(report, "not_evaluable", 0, 4, {reason: 4})
    assert "restricted" not in json.dumps(report)
    for text in (next(output.glob("*.md")).read_text(), run.stdout):
        assert "0 / 4" in text and "undetermined" in text
        assert "No PEAD candidates found" not in text
        assert "No stocks in this stage" not in text


@pytest.mark.parametrize(
    "scenario,reason",
    [
        ("bad_date", "invalid_data"),
        ("duplicate_bmo", "invalid_data"),
        ("short", "insufficient_history"),
    ],
)
def test_mode_b_unusable_history(tmp_path, scenario, reason):
    source = _mode_b_source(tmp_path, ["TST0"])
    output = tmp_path / "reports"
    run = _run(output, None, scenario, "--candidates-json", str(source))
    assert run.returncode == 0, run.stderr
    report = json.loads(next(output.glob("*.json")).read_text())
    _assert_coverage(report, "not_evaluable", 0, 1, {reason: 1})


def test_mode_b_requires_prices_after_announcement(tmp_path):
    # The fixture ends Friday Oct 16. An upstream gap alone cannot make
    # these prices usable for Monday or for a Friday after-close event.
    events = {
        "FUTURE": ("2026-10-19", "bmo"),
        "LATE": ("2026-10-16", "amc"),
        "UNKNOWN": ("2026-10-16", "unknown"),
        "EARLY": ("2026-10-16", "bmo"),
        "PREVIOUS": ("2026-10-15", "amc"),
        "OLDER": ("2026-04-01", "bmo"),
    }
    source = _mode_b_source(tmp_path, events)
    data = json.loads(source.read_text())
    for row in data["results"]:
        row["earnings_date"], row["earnings_timing"] = events[row["symbol"]]
    source.write_text(json.dumps(data))
    output = tmp_path / "reports"
    run = _run(output, None, "normal", "--candidates-json", str(source))
    assert run.returncode == 0, run.stderr
    report = json.loads(next(output.glob("*.json")).read_text())
    assert {row["symbol"] for row in report["results"]} == {"EARLY", "PREVIOUS", "OLDER"}
    _assert_coverage(report, "partial", 3, 6, {"insufficient_history": 3})


def test_mode_b_coverage_counts_events_before_top(tmp_path):
    source = _mode_b_source(tmp_path, ["ZZZ", "ZZZ", "AAA"])
    data = json.loads(source.read_text())
    data["results"][1]["earnings_date"] = "2026-08-05"
    data["results"][2]["grade"] = "D"
    source.write_text(json.dumps(data))
    output = tmp_path / "reports"
    run = _run(output, None, "normal", "--candidates-json", str(source), "--top", "1")
    assert run.returncode == 0, run.stderr
    report = json.loads(next(output.glob("*.json")).read_text())
    assert len(report["results"]) == 1
    assert report["metadata"]["api_stats"]["api_calls_made"] == 1
    _assert_coverage(report, "complete", 2, 2, {})
    assert "2 / 2" in next(output.glob("*.md")).read_text()


def test_disabled_threshold_still_requires_observation(tmp_path):
    run = _run(tmp_path, 17, "no_prior", "--min-gap", "0")
    assert run.returncode == 1
    assert _zero_result_reasons(run.stderr) == ["history_budget_exhausted"]


@pytest.mark.parametrize("timing", ["bmo", "amc"])
@pytest.mark.parametrize("problem", ["duplicate", "reversed"])
def test_mode_a_rejects_ambiguous_sessions(tmp_path, problem, timing):
    run = _run(tmp_path, 17, f"{problem}_{timing}", "--min-gap", "0")
    assert run.returncode == 0, run.stderr
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert report["results"] == []
    _assert_coverage(report, "not_evaluable", 0, 1, {"invalid_data": 1})


@pytest.mark.parametrize("timing", ["bmo", "amc"])
def test_mode_a_measured_zero_gap(tmp_path, timing):
    run = _run(tmp_path, 17, f"flat_{timing}", "--min-gap", "0")
    assert run.returncode == 0, run.stderr
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    _assert_coverage(report, "complete", 1, 1, {})
    assert report["results"][0]["earnings_timing"] == timing
    assert report["results"][0]["gap_pct"] == 0


if __name__ == "__main__":
    _offline_main(sys.argv.pop(1))
