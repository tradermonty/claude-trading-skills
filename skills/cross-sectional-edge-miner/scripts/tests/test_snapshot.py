"""Fictional monthly panels; the test double does not attest source quality."""

import hashlib
import json
import shutil
import subprocess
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


def mock_report(root, version="1.2.0"):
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
        "checker_version": version,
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
        "checker_version": version,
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


def test_unknown_checker_with_matching_hash(tmp_path):
    build(tmp_path)
    pin = mock_report(tmp_path, version="unknown")
    with pytest.raises(ValueError, match=r"checker 1\.2\.0"):
        miner.equity_inputs.load(tmp_path / "manifest.json", tmp_path / "report.json", pin)


def test_missing_numpy():
    result = subprocess.run([sys.executable, "-S", miner.__file__], capture_output=True, text=True)
    assert result.returncode == 2
    assert "requirements.txt" in result.stderr
    assert "Traceback" not in result.stderr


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


CHECKER = Path(__file__).resolve().parents[3] / "data-quality-checker"
CLEAN = CHECKER / "assets/research_panel_example/clean"


def checked_run(root, monkeypatch, capsys, expected):
    manifest = root / "manifest.json"
    out = root / "reports"
    result = subprocess.run(
        [
            sys.executable,
            str(CHECKER / "scripts/check_research_panel.py"),
            "--manifest",
            str(manifest),
            "--output-dir",
            str(out),
            "--min-coverage",
            "0.95",
        ],
        capture_output=True,
        text=True,
    )
    report_path = next(out.glob("*.json"))
    report = json.loads(report_path.read_text())
    assert result.returncode == 0, (result.stderr, report["structural_checks"]["findings"])
    assert report["status"] in ("PASS", "WARN")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "mine_edges.py",
            "--manifest",
            str(manifest),
            "--report",
            str(report_path),
            "--check-hash",
            report["check_hash"],
            "--horizon",
            "6",
        ],
    )
    code = miner.main()
    streams = capsys.readouterr()
    assert code == expected, streams.err
    if expected:
        assert not streams.out
        return json.loads(streams.err)["reason"]
    output = json.loads(streams.out)
    assert output["checker_version"] == report["checker_version"]
    assert output["thresholds"] == report["thresholds"]
    return output["dates"][0]


def test_clean_example_needs_longer_history(tmp_path, monkeypatch, capsys):
    shutil.copytree(CLEAN, tmp_path, dirs_exist_ok=True)
    path = tmp_path / "observations.csv"
    header, *rows = path.read_text().splitlines()
    path.write_text(
        header + ",market_close,market_cap\n" + "".join(row + ",100,1000\n" for row in rows)
    )
    assert "38 observed" in checked_run(tmp_path, monkeypatch, capsys, 1)


@pytest.mark.parametrize(
    "case", ["default", "delist", "gap", "late", "exit", "join", "industry", "reentry"]
)
def test_checker_contract(tmp_path, monkeypatch, capsys, case):
    build(tmp_path)
    # Expand the example manifest to 55 months and 20 fictional names.
    manifest = tmp_path / "manifest.json"
    panel = json.loads((CLEAN / "manifest.json").read_text())
    panel["period"] = json.loads(manifest.read_text())["period"]
    manifest.write_text(json.dumps(panel))
    master = tmp_path / "security_master.csv"
    (tmp_path / "master.csv").rename(master)
    path = tmp_path / "observations.csv"
    rows = (tmp_path / "bars.csv").read_text().splitlines()
    membership = tmp_path / "membership.csv"
    decision = "2023-02-23"
    expected = 0
    if case in ("delist", "exit"):
        last = decision if case == "delist" else ""
        outcome = "bankrupt,-1" if last else ",continues_trading"
        master.write_text(
            master.read_text().replace(
                "ZZ1,common_stock,2010-01-01,,,", f"ZZ1,common_stock,2010-01-01,{last},{outcome}"
            )
        )
        membership.write_text(
            membership.read_text().replace("S1,2020-01-03,,", f"S1,2020-01-03,{decision},")
        )
        cutoff = decision if last else "2023-03-03"
        rows = [r for r in rows if ",S1," not in r or r[:10] <= cutoff]
        expected = 0 if last else 1
    elif case == "gap":
        rows = [r for r in rows if not r.startswith("2022-02-09,S1,")]
        expected = 2
    elif case == "late":
        rows[1] = rows[1].replace("2020-01-03T22:00:00Z", "2020-01-09T13:00:00Z")
        expected = 2
    elif case in ("join", "industry", "reentry"):
        prefix = {
            "join": "",
            "industry": "S1,2020-01-03,2022-01-23,old\n",
            "reentry": "S1,2020-01-03,2022-01-14,old\n",
        }[case]
        membership.write_text(
            membership.read_text().replace("S1,2020-01-03,,", prefix + "S1,2022-02-03,,")
        )
        if case == "join":
            rows = [
                r.rsplit(",", 2)[0] + ",999,100" if r.startswith("2020-01-23,S1,") else r
                for r in rows
            ]
    path.write_text("\n".join(rows) + "\n")
    first = checked_run(tmp_path, monkeypatch, capsys, expected)
    if expected:
        assert {"gap": "missing_observations", "late": "same-day", "exit": "post-exit"}[
            case
        ] in first
    else:
        assert first["date"] == decision
        assert first["coverage"]["delisted_by_decision"] == int(case == "delist")
        assert first["coverage"]["short_history"] == int(case in ("join", "reentry"))
        assert first["eligible"] == (19 if case in ("join", "reentry", "delist") else 20)


def test_weekend_delisting_after_decision(tmp_path):
    """Issue #1068: a delisting date between the decision and the next open."""
    build(tmp_path)
    gap = "2024-05-25"  # Saturday after the 2024-05-23 month-end decision
    for name in ("master.csv", "membership.csv"):
        path = tmp_path / name
        path.write_text(path.read_text().replace("2024-06-09", gap))
    pin = mock_report(tmp_path)
    panel = miner.equity_inputs.load(tmp_path / "manifest.json", tmp_path / "report.json", pin)
    days, _, master, _, _, _ = panel
    assert gap not in days
    assert master["S0"]["delisting_date"] == "2024-05-23"
    row = next(r for r in miner.analyze(panel, 6)["dates"] if r["date"] == "2024-05-23")
    assert row["coverage"]["delisted_by_decision"] == 1
