"""Determinism, output layout and atomic writes.

Acceptance mapping (PR 1):

| Requirement | Test |
|---|---|
| deterministic versioned JSON, Markdown, net NAV CSVs, weight/turnover trail, overlap matrix | test_output_layout, test_json_is_versioned_and_strict |
| same bytes in-process and in a new process | test_same_bytes_in_process_and_subprocess |
| scenario order in the manifest changes nothing but the order | test_manifest_scenario_order_changes_only_order |
| a failed write leaves no partial set | test_failed_write_leaves_no_partial_set |
| large analyses skip the audit trail unless asked | test_audit_trail_threshold |
"""

from __future__ import annotations

import json
import subprocess  # nosec B404 - test only; runs this skill's own CLI
import sys
from pathlib import Path

import portfolio_analyzer as CLI
import pytest
from spa_fixtures import funded, issue_workspace

SCRIPT = Path(__file__).resolve().parent.parent / "portfolio_analyzer.py"


def analyze(ws, out, *extra):
    code = CLI.main(["analyze", "--manifest", str(ws.path), "--output-dir", str(out), *extra])
    assert code == 0
    folders = [p for p in Path(out).iterdir() if p.name.startswith("strategy_portfolio_analysis_")]
    assert len(folders) == 1
    return folders[0]


def tree(folder):
    return {
        str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()
    }


def test_output_layout(tmp_path):
    folder = analyze(issue_workspace(tmp_path / "in"), tmp_path / "out")
    files = tree(folder)
    for name in (
        "analysis.json",
        "analysis.md",
        "returns_correlation.csv",
        "rolling_correlation.csv",
        "overlap_matrix.csv",
        "scenarios/base_nav.csv",
        "scenarios/funded_nav.csv",
        "scenarios/alt-cash-funded_nav.csv",
        "audit_trail/funded_weights.csv",
    ):
        assert name in files, name
    assert not any(n.endswith(".html") for n in files)
    head = files["scenarios/funded_nav.csv"].decode().splitlines()
    assert (
        head[0]
        == "date,nav,net_return,nav_before_incremental_costs,incremental_cost,turnover_one_way"
    )
    assert head[1].split(",")[1] == "100.0"


def test_json_is_versioned_and_strict(tmp_path):
    folder = analyze(issue_workspace(tmp_path / "in"), tmp_path / "out")
    text = (folder / "analysis.json").read_text(encoding="utf-8")
    report = json.loads(text)
    assert report["schema"] == "strategy_portfolio_analysis_report"
    assert report["schema_version"] == "1.0"
    assert "generated_at" not in report
    assert (
        text
        == json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )


def test_generated_at_only_when_asked(tmp_path):
    folder = analyze(
        issue_workspace(tmp_path / "in"), tmp_path / "out", "--generated-at", "2026-12-16"
    )
    assert json.loads((folder / "analysis.json").read_text())["generated_at"] == "2026-12-16"


def test_same_bytes_in_process_and_subprocess(tmp_path):
    ws = issue_workspace(tmp_path / "in")
    one = tree(analyze(ws, tmp_path / "o1"))
    two = tree(analyze(ws, tmp_path / "o2"))
    assert one == two
    proc = subprocess.run(  # nosec B603 - fixed argv built from sys.executable and local paths
        [
            sys.executable,
            str(SCRIPT),
            "analyze",
            "--manifest",
            str(ws.path),
            "--output-dir",
            str(tmp_path / "o3"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    three = tree(Path(proc.stdout.strip()))
    assert three == one


def test_manifest_scenario_order_changes_only_order(tmp_path):
    ws = issue_workspace(tmp_path / "in")
    ws.manifest["scenarios"].append(
        funded("second", "cand", [{"from": "equity", "to": "cand", "weight": 0.05}])
    )
    ws.save()
    a = json.loads((analyze(ws, tmp_path / "o1") / "analysis.json").read_text())
    ws.manifest["scenarios"][1], ws.manifest["scenarios"][2] = (
        ws.manifest["scenarios"][2],
        ws.manifest["scenarios"][1],
    )
    ws.save()
    b = json.loads((analyze(ws, tmp_path / "o2") / "analysis.json").read_text())
    rows_a = {s["id"]: s for s in a["scenarios"]}
    rows_b = {s["id"]: s for s in b["scenarios"]}
    assert rows_a == rows_b
    assert [s["id"] for s in a["scenarios"]] != [s["id"] for s in b["scenarios"]]


def test_failed_write_leaves_no_partial_set(tmp_path, monkeypatch):
    ws = issue_workspace(tmp_path / "in")
    out = tmp_path / "out"

    def boom(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr(CLI, "_replace_dir", boom)
    code = CLI.main(["analyze", "--manifest", str(ws.path), "--output-dir", str(out)])
    assert code == 1
    leftovers = [p.name for p in out.iterdir()] if out.exists() else []
    assert not any(n.startswith("strategy_portfolio_analysis_") for n in leftovers)
    assert leftovers == []


def test_rerun_replaces_existing_folder(tmp_path):
    ws = issue_workspace(tmp_path / "in")
    first = analyze(ws, tmp_path / "out")
    (first / "stale.txt").write_text("old")
    again = analyze(ws, tmp_path / "out")
    assert again == first and not (again / "stale.txt").exists()


def test_audit_trail_threshold(tmp_path, monkeypatch):
    ws = issue_workspace(tmp_path / "in")
    monkeypatch.setattr(CLI, "AUDIT_TRAIL_AUTO_MAX_CELLS", 10)
    skipped = analyze(ws, tmp_path / "o1")
    assert not (skipped / "audit_trail").exists()
    report = json.loads((skipped / "analysis.json").read_text())
    assert report["audit_trail"]["status"] == "skipped_above_threshold"
    forced = analyze(ws, tmp_path / "o2", "--audit-trail", "always")
    assert (forced / "audit_trail" / "base_weights.csv").exists()


def test_analysis_too_large_is_rejected(tmp_path, monkeypatch, capsys):
    import spa_manifest

    ws = issue_workspace(tmp_path / "in")
    monkeypatch.setattr(spa_manifest, "MAX_CELLS", 100)
    code = CLI.main(["analyze", "--manifest", str(ws.path), "--output-dir", str(tmp_path / "o")])
    assert code == 2
    assert "analysis_too_large" in capsys.readouterr().err


@pytest.mark.parametrize("flag", ["never"])
def test_audit_trail_never(tmp_path, flag):
    folder = analyze(issue_workspace(tmp_path / "in"), tmp_path / "o", "--audit-trail", flag)
    assert not (folder / "audit_trail").exists()
