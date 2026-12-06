"""Subprocess-level CLI tests (no network, no shell)."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import csv_input
from helpers import list_files

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "volatility_target_sizer.py")
SAMPLE = os.path.join(HERE, "..", "..", "assets", "sample_prices_synthetic.csv")
REQUIRED = [
    "--prices-csv", "--lookback", "--periods-per-year", "--target-vol", "--cap", "--band",
    "--band-mode",
]  # fmt: skip


def _run(*args):
    return subprocess.run(
        [sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=60, check=False
    )


def test_help_lists_required_arguments():
    top = _run("--help")
    assert top.returncode == 0 and "single" in top.stdout and "portfolio" in top.stdout
    for sub in ("single", "portfolio"):
        res = _run(sub, "--help")
        assert res.returncode == 0
        for flag in REQUIRED:
            assert flag in res.stdout


def test_missing_required_arguments_exit_code_one_with_error_prefix():
    res = _run("single", "--prices-csv", SAMPLE)
    assert res.returncode == 1
    assert res.stderr.startswith("Error:")
    assert "--lookback" in res.stderr


def test_sample_runs_end_to_end(tmp_path):
    out = str(tmp_path / "reports")
    res = _run(
        "single", "--prices-csv", SAMPLE, "--lookback", "20", "--periods-per-year", "252",
        "--target-vol", "0.20", "--cap", "1.5", "--band", "0.10", "--band-mode", "posted-target",
        "--trend-sma", "200", "--trend-multiplier", "0.5", "--current-weight", "0.8",
        "--account-equity", "100000", "--output-dir", out,
    )  # fmt: skip
    assert res.returncode == 0, res.stderr
    files = list_files(out)
    assert len(files) == 2
    data = json.load(open(os.path.join(out, [f for f in files if f.endswith(".json")][0])))
    assert data["input_provenance"]["file"] == "sample_prices_synthetic.csv"
    assert data["target"]["trend"]["enabled"] is True


def test_portfolio_subprocess(tmp_path):
    wide = str(tmp_path / "wide.csv")
    dates, closes, _ = csv_input.read_single_csv(SAMPLE, "date", "close")
    with open(wide, "w", encoding="utf-8") as fh:
        fh.write("date,AAA,BBB\n")
        for i, d in enumerate(dates):
            fh.write(f"{d},{closes[i]},{closes[(i * 7) % len(closes)] + 50.0}\n")
    out = str(tmp_path / "out")
    res = _run(
        "portfolio", "--prices-csv", wide, "--weights", "AAA=0.5,BBB=0.5", "--lookback", "30",
        "--periods-per-year", "252", "--target-vol", "0.10", "--cap", "1.0", "--band", "0.05",
        "--band-mode", "posted-target", "--output-dir", out,
    )  # fmt: skip
    assert res.returncode == 0, res.stderr
    assert len(list_files(out)) == 2


def test_failure_writes_nothing(tmp_path):
    out = str(tmp_path / "reports")
    res = _run(
        "single", "--prices-csv", SAMPLE, "--lookback", "20", "--periods-per-year", "252",
        "--target-vol", "20", "--cap", "1.5", "--band", "0.10", "--band-mode", "posted-target",
        "--output-dir", out,
    )  # fmt: skip
    assert res.returncode == 1 and res.stderr.startswith("Error:")
    assert not os.path.exists(out)


def test_sample_file_is_marked_synthetic():
    with open(SAMPLE, encoding="utf-8") as fh:
        head = [next(fh) for _ in range(2)]
    assert all(line.startswith("#") and "SYNTHETIC" in head[0] for line in head[:1])
    dates, closes, prov = csv_input.read_single_csv(SAMPLE, "date", "close")
    assert prov["rows"] == len(closes) >= 250


def test_bundled_sample_resolves_from_any_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for rel in (
        "assets/sample_prices_synthetic.csv",
        "skills/volatility-target-sizer/assets/sample_prices_synthetic.csv",
    ):
        _, closes, prov = csv_input.read_single_csv(rel, "date", "close")
        assert prov["file"] == "sample_prices_synthetic.csv" and len(closes) > 250


def test_fallback_does_not_escape_skill_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert csv_input.resolve_input_path("../../../../etc/hosts") == (
        "../../../../etc/hosts",
        "path",
    )
    assert csv_input.resolve_input_path("scripts/../../../README.md")[1] == "path"
    assert not os.path.isfile(csv_input.resolve_input_path("skills/position-sizer/SKILL.md")[0])
