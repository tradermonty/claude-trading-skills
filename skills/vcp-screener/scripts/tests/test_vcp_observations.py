"""Exercise the real CLI and reporting path without provider calls."""

import json
import sys
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
import screen_vcp
from vcp_observations import classify


def run(tmp, monkeypatch, top, symbols, enabled=True, *, missing_spy=False, observations_dir=None):
    calls = []

    def quotes(names):
        calls.append(tuple(names))
        return {
            n: dict(price=5 if n == "LOW" else 100, yearHigh=105, yearLow=50, volume=500000)
            for n in names
            if n != "NONE"
        }

    def bars(name, days):
        calls.append(name)
        return {
            "historical": []
            if name == "GAP" or (missing_spy and name == "SPY")
            else [
                dict(
                    date=(date(2026, 11, 13) - timedelta(days=i)).isoformat(),
                    close=100 - i * 0.1,
                    high=102 - i * 0.1,
                    low=98 - i * 0.1,
                    volume=500000,
                )
                for i in range(days)
            ]
        }

    client = SimpleNamespace(
        get_batch_quotes=quotes,
        get_historical_prices=bars,
        get_api_stats=lambda: dict(api_calls_made=0, cache_entries=0),
        coverage_failures={},
    )
    monkeypatch.setattr(screen_vcp, "FMPClient", lambda **kw: client)
    argv = ["scan", "--universe", *symbols, "--output-dir", str(tmp), "--top", str(top)]
    if enabled:
        argv.extend(["--observations-dir", str(observations_dir or tmp)])
    monkeypatch.setattr(sys, "argv", argv)
    screen_vcp.main()
    report = json.loads(next(tmp.glob("vcp_screener_*.json")).read_text())
    files = list((observations_dir or tmp).glob("vcp_observations_*.json"))
    if not files:
        return calls, report, None
    assert enabled and len(files) == 1
    obs = json.loads(files[0].read_text())
    assert obs["evaluation_coverage"] == report["evaluation_coverage"]
    assert obs["observed_at"] <= obs["available_at"]
    assert obs["provider_published_at"] is None
    return calls, report, obs


def test_full_archive(tmp_path, monkeypatch):
    names = ["AAA", "BBB", "AAA", "LOW", "NONE", "GAP"]
    calls, report, one = run(tmp_path / "a", monkeypatch, 1, names)
    more, larger, two = run(tmp_path / "b", monkeypatch, 2, names)
    baseline, default, _ = run(tmp_path / "c", monkeypatch, 1, names, False)
    assert calls == more == baseline
    assert report["results"] == default["results"]
    assert len(report["results"]) == 1 and len(larger["results"]) == 2
    assert one["run_id"] != two["run_id"]
    assert one["rows"] == two["rows"] and one["content_sha256"] == two["content_sha256"]
    rows = {r["symbol"]: r for r in one["rows"]}
    assert len(one["rows"]) == len(rows) == 5
    assert rows["AAA"]["score"] == rows["BBB"]["score"] == report["results"][0]["composite_score"]
    assert rows["BBB"]["session"] == "2026-11-13"
    assert rows["LOW"]["reason"] == "prefilter"
    assert rows["GAP"]["status"] == rows["NONE"]["status"] == "unavailable"
    assert rows["LOW"]["score"] is None and rows["GAP"]["pivot"] is None


def test_quiet(tmp_path, monkeypatch):
    _, report, obs = run(tmp_path, monkeypatch, 1, ["LOW"])
    assert not report["results"]
    assert obs["rows"][0]["evaluated"]


def test_export_io_error_preserves_both_reports(tmp_path, monkeypatch, capsys):
    blocked = tmp_path / "existing-file"
    blocked.write_text("keep")
    _, report, obs = run(tmp_path, monkeypatch, 1, ["AAA"], observations_dir=blocked)
    assert report["results"][0]["symbol"] == "AAA"
    assert "AAA" in next(tmp_path.glob("vcp_screener_*.md")).read_text(encoding="utf-8")
    assert obs is None and blocked.read_text() == "keep"
    warning = capsys.readouterr().err
    assert "Warning" in warning and "observations" in warning and blocked.name in warning


def test_missing_benchmark_keeps_only_known_sessions(tmp_path, monkeypatch):
    _, report, obs = run(tmp_path, monkeypatch, 1, ["AAA", "GAP"], missing_spy=True)
    rows = {r["symbol"]: r for r in obs["rows"]}
    assert not report["results"] and report["evaluation_coverage"]["evaluated"] == 0
    assert rows["AAA"]["session"] == "2026-11-13"
    assert rows["AAA"]["reason"] == "benchmark_unavailable"
    assert rows["AAA"]["status"] == "unavailable" and not rows["AAA"]["evaluated"]
    assert rows["AAA"]["score"] is None and not rows["AAA"]["eligible_before_top"]
    assert rows["GAP"]["session"] is None and rows["GAP"]["reason"] == "missing_data"


@pytest.mark.parametrize(
    ("analysis", "expected"),
    [
        ({"setup_candidate": {"candidate": True}}, "setup"),
        ({"breakout_today": {"triggered_today": True}}, "breakout"),
        ({"valid_vcp": False}, "non_setup"),
    ],
)
def test_classification(analysis, expected):
    assert classify(None, None, analysis)[0] == expected
