"""Exercise the public, dependency-free command and its reusable artifacts."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from judgment_demo import example
from judgment_study import evaluate

ROOT = Path(__file__).resolve().parents[2]


def cli(*args):
    return subprocess.run(
        [sys.executable, "-S", ROOT / "scripts/backtest_judgments.py", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )


def test_cli_demo_and_offline_replay(tmp_path):
    dest = tmp_path / "first"
    run = cli("--demo", "--output-dir", dest)
    assert run.returncode == 0, run.stderr
    report = (dest / "report.md").read_text(encoding="utf-8")
    assert report == run.stdout
    assert all(
        s in report
        for s in (
            "SIM001",
            "SIM027",
            "SIM002",
            "SIM007",
            "entry_cap",
            "36.82",
            "timeout",
            "simulation",
            "incomplete_coverage",
        )
    )
    result = json.loads((dest / "results.json").read_text())
    assert result["schema_version"] == "1.0"
    assert result["arms"]["ai"]["metrics"]["selected_only"]["known"] == 7
    next_run = tmp_path / "second"
    rerun = cli("--input", dest / "experiment.json", "--output-dir", next_run)
    assert rerun.returncode == 0 and rerun.stdout == run.stdout
    assert (next_run / "results.json").read_bytes() == (dest / "results.json").read_bytes()
    assert cli("--demo", "--output-dir", dest).returncode == 2
    assert report == (dest / "report.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "payload", ['{"plan": {}, "plan": {}}', '{"secret":NaN}', "null", "[]", "{"]
)
def test_bad_input_does_not_publish_or_echo_private_contents(tmp_path, payload):
    source = tmp_path / "source"
    source.write_text(payload)
    dest = tmp_path / "outputs"
    run = cli("--input", source, "--output-dir", dest)
    assert run.returncode == 2 and not dest.exists() and not run.stdout
    assert "secret" not in run.stderr and "Traceback" not in run.stderr


def test_timing_comparison_has_same_shortlist_when_another_symbol_appears():
    data = example()
    row = data["cycles"][2]["candidates"][0]
    row.update(eligible=True, feature_score=99, reasons=[])
    row["judgment"].update(status="ok", timing="now", fit=95)
    result = evaluate(data)
    assert result["arms"]["features"]["rows"][60]["selected"]
    for name in ("fixed_features", "timing_only"):
        assert result["arms"][name]["rows"][60]["reason"] == "outside_fixed_cohort"
    assert result["comparisons"]["timing_only_vs_fixed_features"]["days"][1]["complete"]


def test_expiry_cannot_turn_an_outage_into_observed_flat():
    data = example()
    data["cycles"][-2]["candidates"][1].update(expires_at="2025-01-09T14:35:01Z")
    pair = evaluate(data)["comparisons"]["ai_vs_features"]
    assert pair["days"][3]["delta"] is None
    assert pair["days"][3]["treatment_missing"] == 1


def test_duplicate_snapshot_ids_across_sessions_fail_early():
    data = example()
    data["cycles"][-1]["snapshot_id"] = data["cycles"][0]["snapshot_id"]
    with pytest.raises(ValueError):
        evaluate(data)


def test_markdown_escapes_untrusted_watchlist(tmp_path):
    data = example()
    label = "<img src=x>|[!](url)"
    data["plan"]["watchlist"][0] = label
    for c in data["cycles"]:
        c["candidates"][0]["symbol"] = label
    for q in data["observations"]:
        if q["symbol"] == "SIM001":
            q["symbol"] = label
    source = tmp_path / "data.json"
    source.write_text(json.dumps(data))
    run = cli("--input", source, "--output-dir", tmp_path / "out")
    assert run.returncode == 0 and "<img" not in run.stdout and "](url)" not in run.stdout


def test_published_example_is_reproducible():
    run = cli("--demo")
    assert run.returncode == 0
    assert run.stdout == (ROOT / "assets/example-report.md").read_text(encoding="utf-8")
