"""Hand-worked fee, horizon and replay checks."""

import json
from pathlib import Path

import pytest
import start_date_risk as cli


def test_fee_is_charged_after_anchor_and_excludes_short_windows(sample):
    for capital in (1000, 2000):
        path, _ = sample(capital=capital)
        result = cli.analyze(path)
        scenario = result["scenarios"][0]
        for row in scenario["windows"]:
            if row["start"] == "2020-02-29":
                assert row["status"] == "incomplete"
                assert row["net_return"] is None
                continue
            assert row["status"] == "complete"
            amount = row["horizon_months"] * 5
            assert row["ending_capital"] == capital - amount
            assert row["net_return"] == pytest.approx(-amount / capital)
            assert row["max_drawdown"] == pytest.approx(amount / capital)
        for stats in scenario["summary"]:
            assert stats["losing_starts"] == stats["complete_starts"] == 2
            assert stats["incomplete_starts"] == 1
            assert stats["overlapping_windows"]


DEMO = Path(__file__).resolve().parents[2] / "assets/example"


def test_cli_fictional_replays_and_paired_denominators(tmp_path, capsys):
    out = tmp_path / "demo"
    args = ["--manifest", str(DEMO / "manifest.json"), "--output-dir", str(out)]
    assert cli.main(args) == 0
    assert capsys.readouterr().out.strip() == str(out)
    expected = json.loads((DEMO / "expected.json").read_text())
    report = json.loads((out / "report.json").read_text())
    assert report["research_only"] is True
    assert report == cli.analyze(DEMO / "manifest.json")
    ongoing, fresh = report["scenarios"]
    for scenario in report["scenarios"]:
        complete = {
            row["start"]: row["net_return"]
            for row in scenario["windows"]
            if row["horizon_months"] == 12 and row["status"] == "complete"
        }
        assert complete == expected["twelve_month_net_returns"][scenario["id"]]
        last = scenario["windows"][-1]
        assert last["start"] == expected["incomplete_start"]
        assert last["status"] == "incomplete" and last["end"] is None
    jan = expected["january_ongoing"]
    for row in ongoing["windows"][:3]:
        assert row["ending_capital"] == jan[f"capital_{row['horizon_months']}m"]
        for field in ("max_drawdown", "first_loss", "recovered"):
            assert row[field] == jan[field]
        assert row["recovery_days"] == 31
    assert ongoing["cutoff_counts"]["unrecovered"] == 2
    assert ongoing["summary"][-1]["median_net_return"] == 0.019
    assert ongoing["summary"][-1]["worst_net_return"] == -0.06
    missing = [r for r in fresh["windows"] if r["status"] == "missing_replay"]
    assert len(missing) == 3 and all(r["start"] == expected["missing_replay"] for r in missing)
    assert fresh["summary"][-1]["missing_replays"] == 1
    pair = report["comparisons"][-1]
    assert pair["eligible_starts"] == expected["paired_starts_12m"]
    assert pair["a_summary"]["losing_starts"] == 0
    assert pair["b_summary"]["losing_starts"] == 1
    assert pair["median_b_minus_a"] == pytest.approx(-0.0895)
    text = (out / "report.md").read_text()
    assert "Overlapping windows" in text and "1/3 (33.33%)" in text
    assert "1/2 (50.00%)" in text and "31 days" in text
    assert "missing replay" in text and "incomplete" in text
    assert cli.main(args) == 2
    assert "new output directory" in capsys.readouterr().err


def test_rejects_bad_manifest_before_writing(sample, tmp_path, capsys):
    path, _ = sample()
    path.write_text('{"x": 1, "x": 2}')
    args = ["--manifest", str(path), "--output-dir", str(tmp_path / "new")]
    assert cli.main(args) == 2
    assert "duplicate" in capsys.readouterr().err
    assert not (tmp_path / "new").exists()


def test_writer_preserves_previous_state_on_io_failure(tmp_path, monkeypatch, capsys):
    def fail(*args):
        raise OSError("private path")

    monkeypatch.setattr(Path, "write_bytes", fail)
    out = tmp_path / "partial"
    assert cli.main(["--manifest", str(DEMO / "manifest.json"), "--output-dir", str(out)]) == 2
    assert not any(tmp_path.iterdir())
    assert "private path" not in capsys.readouterr().err
