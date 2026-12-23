"""Exercise the real CLI and reporting path without provider calls."""

import json
import sys
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
import screen_vcp
from vcp_observations import classify


def early_only_bars():
    """Advance, dip, then a close above a tight quiet pause that is below the base high."""
    closes = [50 + 50 * i / 219 for i in range(220)]
    closes += [100 - 10 * i / 19 for i in range(20)] + [90 + 2 * i / 11 for i in range(12)]
    closes += [92.0] * 7 + [94.5]
    volumes = [1_000_000] * 252 + [500_000] * 7 + [2_000_000]
    newest = date(2026, 11, 13)
    return [
        dict(
            date=(newest - timedelta(days=i)).isoformat(),
            close=close,
            high=close + 0.5,
            low=close - 0.5,
            volume=volume,
        )
        for i, (close, volume) in enumerate(zip(closes[::-1], volumes[::-1]))
    ]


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
        if name == "EARLY":
            return {"historical": early_only_bars()[:days]}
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


def test_early_only_breakout_matches_report(tmp_path, monkeypatch):
    _, report, obs = run(tmp_path, monkeypatch, 1, ["EARLY", "LOW"])
    markdown = next(tmp_path.glob("vcp_screener_*.md")).read_text(encoding="utf-8")
    assert "| EARLY | early | $92.50 |" in markdown
    assert not report["results"][0]["breakout_today"]["triggered_today"]
    rows = {r["symbol"]: r for r in obs["rows"]}
    assert (rows["EARLY"]["status"], rows["EARLY"]["reason"]) == ("breakout", "early_entry_today")
    assert rows["EARLY"]["early_entry_today"] is True
    assert rows["EARLY"]["early_entry_level"] == 92.5
    assert rows["LOW"]["early_entry_today"] is None and rows["LOW"]["early_entry_level"] is None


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


@pytest.mark.parametrize(
    ("pivot", "reason"), [(False, "early_entry_today"), (True, "pivot_cross_today")]
)
def test_early_trigger_outranks_setup_and_yields_to_pivot(pivot, reason):
    analysis = {
        "setup_candidate": {"candidate": True},
        "early_entry": {"triggered_today": True},
        "breakout_today": {"triggered_today": pivot},
    }
    assert classify(None, None, analysis) == ("breakout", reason)
