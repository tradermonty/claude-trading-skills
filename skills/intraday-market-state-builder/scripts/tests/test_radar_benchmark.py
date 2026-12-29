"""Exercise the synthetic workload without a market feed, API keys or extra packages."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import benchmark


def test_benchmark_sizes_and_coverage(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["benchmark.py"])
    assert benchmark.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "simulation"
    cycles = report["cycles"]
    assert len(cycles) == 6
    for i, size in enumerate((100, 200, 500)):
        first, second = cycles[2 * i : 2 * i + 2]
        for cycle in (first, second):
            assert cycle["symbols"] == size
            assert cycle["coverage"] == {"ok": size, "stale": 0, "missing": 0, "invalid": 0}
            assert cycle["batch_matches"]
            assert cycle["incremental_ms"] >= 0 and cycle["batch_ms"] >= 0
        # One late trade and one correction per breakout. No resend of earlier events.
        assert first["quote_coverage"] == {"ok": size // 2, "missing": size // 2}
        assert second["quote_coverage"] == {"stale": size // 2, "missing": size // 2}
        assert second["new_events"] == size
        assert first["new_events"] + second["new_events"] == len(benchmark.generate(size)["events"])


def test_multiple_sizes_cannot_share_one_export(monkeypatch, tmp_path):
    destination = tmp_path / "demo.json"
    monkeypatch.setattr(sys, "argv", ["benchmark.py", "--save-input", str(destination)])
    with pytest.raises(SystemExit) as exc:
        benchmark.main()
    assert exc.value.code == 2
    assert not destination.exists()


def test_comparison_detects_replay_divergence(monkeypatch):
    monkeypatch.setattr(benchmark, "build_snapshot", lambda *a, **kw: {"rows": []})
    with pytest.raises(ValueError, match="snapshot mismatch"):
        benchmark.measure(benchmark.generate(2))


def test_exported_input_runs_standalone(tmp_path):
    path = tmp_path / "demo.json"
    command = [
        sys.executable,
        "-S",
        SCRIPTS / "benchmark.py",
        "--size",
        "100",
        "--save-input",
        path,
    ]
    proc = subprocess.run(
        command, cwd=tmp_path, capture_output=True, text=True, timeout=30, check=True
    )
    assert len(json.loads(proc.stdout)["cycles"]) == 2
    assert json.loads(path.read_text(encoding="utf-8")) == benchmark.generate(100)
    proc = subprocess.run(
        [sys.executable, "-S", SCRIPTS / "build_intraday_snapshot.py", "--input", path],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert len(json.loads(proc.stdout)["rows"]) == 100
    path.write_text("preserve", encoding="utf-8")
    proc = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 2 and proc.stderr
    assert path.read_text(encoding="utf-8") == "preserve"
