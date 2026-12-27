"""Reproduce the joint offline example from the execution feasibility guide."""

import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2] / "skills"


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _run(script, output, *args):
    subprocess.run(
        [sys.executable, "-S", SKILLS / script, *args, "--output-dir", output],
        cwd=output.parent,
        check=True,
        timeout=30,
    )


def _balances(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return [(row["date"], float(row["nav"])) for row in csv.DictReader(stream)]


def test_joint_research_evidence_and_isolated_fills_quarantine(tmp_path):
    blind, timing, cash = (tmp_path / name for name in ("blind", "timing", "cash"))
    _run("blind-backtest-replication/scripts/replicate.py", blind, "demo")
    _run(
        "lookahead-bias-tester/scripts/lookahead.py",
        timing,
        "--manifest",
        SKILLS / "lookahead-bias-tester/assets/example.json",
    )
    _run(
        "execution-feasibility-analyzer/scripts/replay_execution.py",
        cash,
        "--manifest",
        SKILLS / "execution-feasibility-analyzer/assets/demo.json",
    )
    shared = shutil.copytree(blind / "comparison/ada", tmp_path / "joint")
    assert _balances(shared / "nav.csv") == _balances(cash / "feasible.csv")
    manifest = _read(shared / "manifest.json")
    execution = _read(cash / "audit-manifest.json")
    manifest["fills"] = execution["fills"]
    fills = next(item for item in execution["artifacts"] if item["role"] == "fills_csv")
    for item in _read(timing / "artifacts.json"):
        shutil.copyfile(timing / item["path"], shared / item["path"])
        manifest["artifacts"].append(item)
    shutil.copyfile(cash / fills["path"], shared / fills["path"])
    manifest["artifacts"].append(fills)

    for variant in ("clean", "wrong_digest"):
        if variant == "wrong_digest":
            fills["sha256"] = "0" * 64
        path = shared / f"{variant}.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        out = tmp_path / variant
        _run("trading-strategy-auditor/scripts/audit.py", out, "--manifest", path)
        audit = _read(next(out.glob("*/audit.json")))
        assert not audit["manifest_errors"]
        assert audit["disposition"] == "INSUFFICIENT_EVIDENCE"
        status = {a["id"]: a["status"] for a in audit["artifacts"]}
        assert len(status) == 9
        assert status.pop("fills") == ("verified" if variant == "clean" else "quarantined")
        assert set(status.values()) == {"verified"}
        probes = {p["id"]: p["status"] for c in audit["checks"] for p in c.get("probes", [])}
        assert probes["replay_divergence"] == probes["future_perturbation"] == "PASS"
        assert probes["trade_reconciliation"] == ("PASS" if variant == "clean" else "NOT_TESTED")
        assert probes["timestamp_trace"] == probes["capacity"] == "NOT_TESTED"
