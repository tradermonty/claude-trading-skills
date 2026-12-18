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

    count = {"blocked": 184, "ties": 5, "larger": 5, "late": 2, "no_prior": 2}.get(scenario, 1)
    symbols = [f"TST{i}" for i in reversed(range(count))]
    prices = [
        {
            "date": (date(2026, 10, 16) - timedelta(days=i)).isoformat(),
            "open": 115 if i == 14 and scenario != "flat" else 105,
            "close": 105,
            "high": 117,
            "low": 99,
            "volume": 20_000,
        }
        for i in range(90)
    ]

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
                [{"symbol": s, "date": "2026-10-02", "time": "bmo"} for s in symbols]
                if len(calls) == 1
                else []
            )
        elif endpoint == "company-screener":
            status = 402 if scenario == "blocked" else 200
            body = [profile(s) for s in symbols]
        elif endpoint == "profile":
            body = [profile(params["symbol"])]
        else:
            assert endpoint == "historical-price-eod/full"
            symbol = params["symbol"]
            print(f"HISTORY={symbol}")
            failure = scenario == "fallback" or (
                scenario in {"late", "no_prior"} and symbol == "TST1"
            )
            bars = prices[:15] if scenario == "no_prior" else prices
            body = [] if failure else [dict(bar, symbol=symbol) for bar in bars]
        return SimpleNamespace(status_code=status, json=lambda: body, text="restricted")

    requests.Session.get = get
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
        (17, "flat", None),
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
        assert len(report["results"]) == (0 if scenario == "flat" else 1)
        assert next(tmp_path.glob("*.md")).is_file()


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
        markdown = next(output.glob("*.md")).read_text()
        assert f"**History budget:** {status}" in markdown
        assert f"{eligible} eligible, {retained} retained, {omitted} omitted by budget" in markdown


def test_later_budget_stop_after_valid_gap_rejection(tmp_path):
    run = _run(tmp_path, 18, "late", "--min-gap", "20")
    assert run.returncode == 0, run.stderr
    assert "ZERO_RESULT_REASON=" not in run.stderr
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert report["results"] == []
    assert report["metadata"]["budget_status"] == "partial"
    assert "undetermined" in next(tmp_path.glob("*.md")).read_text()
    assert "undetermined" in run.stdout


@pytest.mark.parametrize("budget", [0, 1])
def test_mode_b_keeps_input_order_and_timing_semantics(tmp_path, budget):
    source = tmp_path / "input.json"
    rows = [
        {
            "symbol": s,
            "earnings_date": "2026-10-02",
            "earnings_timing": "bmo",
            "gap_pct": 5,
            "grade": "B",
        }
        for s in ("ZZZ", "AAA")
    ]
    source.write_text(json.dumps({"schema_version": "1.0", "results": rows}))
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


if __name__ == "__main__":
    _offline_main(sys.argv.pop(1))


def test_disabled_threshold_still_requires_observation(tmp_path):
    run = _run(tmp_path, 17, "no_prior", "--min-gap", "0")
    assert run.returncode == 1
    assert _zero_result_reasons(run.stderr) == ["history_budget_exhausted"]
    run = _run(tmp_path, 17, "flat", "--min-gap", "0")
    assert run.returncode == 0, run.stderr
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert report["results"][0]["gap_pct"] == 0
