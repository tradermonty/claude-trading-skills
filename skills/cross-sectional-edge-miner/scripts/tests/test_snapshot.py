"""Fictional monthly panels; the test double does not attest source quality."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mine_edges as miner


def build(root):
    days = [f"{2020 + i // 12}-{1 + i % 12:02d}-{d:02d}" for i in range(55) for d in (3, 9, 14, 23)]
    rng = np.random.default_rng(77)
    market = 100 * np.exp(rng.normal(0, 0.01, len(days)).cumsum())
    membership = ["security_id,start_date,end_date,industry"]
    master = [
        "security_id,symbol,security_type,listing_date,delisting_date,delisting_reason,terminal_outcome"
    ]
    obs = ["date,security_id,open,high,low,close,volume,available_at,market_close,market_cap"]
    for i in range(20):
        last = days[-7] if i == 0 else ""
        master.append(
            f"S{i},ZZ{i},common_stock,2010-01-01,{last}," + ("bankrupt,-1" if last else ",")
        )
        membership.append(f"S{i},{days[0]},{last},industry{i % 3}")
        for d, b, c in zip(days, market, 100 * np.exp(rng.normal(0, 0.02, len(days)).cumsum())):
            if last and d > last:
                break
            obs.append(
                f"{d},S{i},{c * 0.99},{c * 1.01},{c * 0.98},{c},1000,{d}T22:00:00Z,{b},{c * (10 + i)}"
            )
    panel = {
        "contract": "research_panel",
        "schema_version": "1.0",
        "source": {
            "provider": "synthetic",
            "dataset": "fixture",
            "retrieved_at": "2025-01-01T00:00:00Z",
        },
        "as_of_clock": {
            "timezone": "America/New_York",
            "observation_time": "close",
            "decision_rule": "next_session_open",
            "decision_time": "09:30",
            "availability_column": "available_at",
        },
        "universe": {
            "membership_kind": "point_in_time",
            "membership_file": "membership.csv",
            "security_master_file": "master.csv",
            "allowed_security_types": ["common_stock"],
            "name": "fixture",
        },
        "corporate_actions": {
            "price_adjustment": "split_and_dividend_adjusted",
            "total_return": True,
            "delisting_returns": "included",
        },
        "calendar_file": "calendar.csv",
        "observations_file": "bars.csv",
        "period": {"start": days[0], "end": days[-1]},
    }
    (root / "manifest.json").write_text(json.dumps(panel))
    for name, rows in [
        ("calendar", ["date", *days, "2024-08-01"]),
        ("membership", membership),
        ("master", master),
        ("bars", obs),
    ]:
        (root / f"{name}.csv").write_text("\n".join(rows) + "\n")


def digest(b):
    return hashlib.sha256(b).hexdigest()


def mock_report(root):
    files = {
        role: {"sha256": digest((root / f"{name}.csv").read_bytes())}
        for role, name in zip(
            ("calendar_file", "membership_file", "security_master_file", "observations_file"),
            ("calendar", "membership", "master", "bars"),
        )
    }
    manifest = digest((root / "manifest.json").read_bytes())
    hashes = sorted([manifest] + [r["sha256"] for r in files.values()])
    key = digest("\n".join(hashes).encode())
    identity = {
        "input_hash": key,
        "thresholds": {},
        "gate_flags": [],
        "checker_version": "test",
        "report_schema": "research_panel_check",
        "report_schema_version": "1.0",
    }
    pin = digest(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode())
    report = {
        "inputs": {"input_hash": key, "manifest": {"sha256": manifest}, "files": files},
        "check_hash": pin,
        "status": "PASS",
        "schema": "research_panel_check",
        "schema_version": "1.0",
        "thresholds": {},
        "checker_version": "test",
        "blocking_reasons": [],
        "structural_checks": {"checks_skipped": [], "findings": []},
        "gate_flags": [],
    }
    (root / "report.json").write_text(json.dumps(report))
    return pin


def test_cli(tmp_path, monkeypatch, capsys):
    build(tmp_path)
    pin = mock_report(tmp_path)
    args = [
        "mine_edges.py",
        "--manifest",
        str(tmp_path / "manifest.json"),
        "--report",
        str(tmp_path / "report.json"),
        "--check-hash",
        pin,
        "--horizon",
        "6",
    ]
    monkeypatch.setattr(sys, "argv", args)
    assert miner.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert len(report["dates"]) == 16
    assert report["dates"][-1]["eligible"] == 20
    for name in miner.NAMES:
        signal = report["dates"][0]["signals"][name]
        assert signal["net_top"]["20"] < signal["net_top"]["5"]
        assert report["summary"][name]["mean_target_turnover"] >= 0
    args[6] = "wrong"
    assert miner.main() == 2
    args[6] = pin
    with (tmp_path / "bars.csv").open("a") as f:
        f.write("\n")
    assert miner.main() == 2
    assert "File mismatch" in capsys.readouterr().err


@pytest.mark.parametrize(
    "patch",
    [
        {"gate_flags": ["survivorship_unchecked"]},
        {"status": "INSUFFICIENT_DATA"},
        {"thresholds": {"a": 2}},
    ],
)
def test_bad_report(tmp_path, patch):
    build(tmp_path)
    pin = mock_report(tmp_path)
    path = tmp_path / "report.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), **patch}))
    with pytest.raises(ValueError):
        miner.equity_inputs.load(tmp_path / "manifest.json", path, pin)


def test_common_cohort_and_exit(tmp_path):
    build(tmp_path)
    pin = mock_report(tmp_path)
    panel = miner.equity_inputs.load(tmp_path / "manifest.json", tmp_path / "report.json", pin)
    days, _, master, bars, _, _ = panel
    first = miner.analyze(panel, 6)["dates"][0]
    master["S1"]["listing_date"] = days[5]
    changed = miner.analyze(panel, 6)["dates"][0]
    assert changed["eligible"] == 19
    assert changed["coverage"]["short_history"] == 1
    master["S1"]["listing_date"] = "2010-01-01"
    bars["S1"][first["exit"]] = (1e6, 1e6, 1e6, 1)
    replay = miner.analyze(panel, 6)["dates"][0]
    for name in miner.NAMES:
        assert first["signals"][name]["top_weights"] == replay["signals"][name]["top_weights"]
    del bars["S1"][first["exit"]]
    with pytest.raises(ValueError, match="Missing execution"):
        miner.analyze(panel, 6)


def test_invalid_availability_and_duplicates(tmp_path):
    build(tmp_path)
    path = tmp_path / "bars.csv"
    original = path.read_text()
    for bad in (
        original.replace("T22:", "T09:"),
        original + original.splitlines()[1] + "\n",
        original.replace("open,high", "open,open"),
    ):
        path.write_text(bad)
        pin = mock_report(tmp_path)
        with pytest.raises(ValueError):
            miner.equity_inputs.load(tmp_path / "manifest.json", tmp_path / "report.json", pin)
