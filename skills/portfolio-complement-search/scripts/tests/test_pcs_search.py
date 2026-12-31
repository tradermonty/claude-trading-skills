"""Exercise the public entry points against real, dated analyzer inputs."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
SOURCE = SCRIPTS.parent / "assets/example"
sys.path.insert(0, str(SCRIPTS))
import pcs_plan
import search


def read(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    path.write_bytes(pcs_plan.encoded(obj))


@pytest.fixture
def example(tmp_path):
    return shutil.copytree(SOURCE, tmp_path / "example")


def plan(example, label="plan", expected=0):
    out = example.parent / label
    assert (
        search.main(["plan", "--config", str(example / "search.json"), "--output-dir", str(out)])
        == expected
    )
    if expected:
        assert not out.exists()
    return out / "search-plan.json"


def evaluate(study, expected=0):
    out = study.parent / "search"
    assert search.main(["evaluate", "--plan", str(study), "--output-dir", str(out)]) == expected
    if expected:
        assert not out.exists()
        return None
    return read(out / "search.json")


def replace_series(example, key, change):
    base = read(example / "base.json")
    entry = next(s for s in base["strategies"] if s["id"] == key)
    file = example / entry["path"]
    lines = file.read_text(encoding="utf-8").splitlines()
    file.write_bytes(("\n".join([lines[0], *change(lines[1:])]) + "\n").encode())
    entry["sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
    save(example / "base.json", base)


def test_twelve_trials_match_direct_analyzer_and_export(example, tmp_path):
    study = plan(example)
    result = evaluate(study)
    expected = read(example / "expected.json")
    outcomes = expected.pop("outcomes")
    assert {k: result[k] for k in expected} == expected
    assert [{k: c[k] for k in outcomes[0]} for c in result["cells"]] == outcomes
    assert len({c["trial_id"] for c in result["cells"]}) == 12
    assert len({c["run_id"] for c in result["cells"]}) == 12
    manifest = study.parent / "manifest.json"
    output = study.parent / "search"
    subprocess.run(
        [
            sys.executable,
            pcs_plan.ANALYZER,
            "analyze",
            "--manifest",
            manifest,
            "--audit-trail",
            "never",
            "--output-dir",
            tmp_path / "direct",
        ],
        check=True,
        timeout=60,
    )
    (direct,) = (tmp_path / "direct").iterdir()
    actual = output / "analysis"
    assert (direct / "analysis.json").read_bytes() == (actual / "analysis.json").read_bytes()
    scenarios = read(direct / "analysis.json")["scenarios"]
    assert len(scenarios) == 37
    for row in scenarios:
        name = row["id"] + "_nav.csv"
        assert (actual / "scenarios" / name).read_bytes() == (
            direct / "scenarios" / name
        ).read_bytes()
    balanced = next(
        c
        for c in result["cells"]
        if c["candidate"] == "buffer" and c["weight"] == 0.1 and c["funding_id"] == "balanced"
    )
    target = next(row for row in scenarios if row["id"] == balanced["scenario_id"])
    assert {k: v for k, v in target["weights"].items() if v} == {
        "bond": 0.36,
        "equity": 0.54,
        "buffer": 0.1,
    }
    assert balanced["metrics"]["total_costs"] == target["metrics"]["total_costs"]
    assert balanced["correlations"]["equity"]["both_active"]["n"] == 138
    assert balanced["correlations"]["equity"]["unknown_days"] == 2
    assert "uncertain_holdings:buffer" in balanced["flags"]
    assert all(
        "clone_of_held_strategy" in c["reasons"]
        for c in result["cells"]
        if c["candidate"] == "clone"
    )
    assert len((output / "journal-events.jsonl").read_bytes().splitlines()) == 24
    with (output / "comparison.csv").open(encoding="utf-8", newline="") as stream:
        assert len(list(csv.DictReader(stream))) == 12
    frozen = tmp_path / "frozen"
    args = ["freeze", "--plan", str(study), "--output-dir", str(frozen), "--scenario"]
    assert search.main([*args, balanced["scenario_id"]]) == 2
    assert not frozen.exists()
    assert search.main([*args, result["shortlist"][0]]) == 0
    assert read(frozen / "frozen-scenario.json")["selection"] == "chosen_after_outcomes"
    assert read(frozen / "a10/manifest_fragment.json")["spa_export"]["candidate"]["id"] == "buffer"
    assert search.main([*args, result["shortlist"][0]]) == 2


def test_fee_reverses_gain(example):
    def costly(result):
        cell = next(
            c
            for c in result["cells"]
            if c["candidate"] == "costly" and c["weight"] == 0.1 and c["funding_id"] == "balanced"
        )
        return cell["comparisons"]["cash_alternative"]["delta"]["sharpe"]

    assert costly(evaluate(plan(example))) < 0
    base = read(example / "base.json")
    base["costs"]["incremental_turnover_bps"]["by_strategy"]["costly"] = 0
    save(example / "base.json", base)
    assert costly(evaluate(plan(example, "cheap"))) > 0


def test_order_and_reserved_data_have_no_effect(example):
    reserved = example / "unseen.csv"
    reserved.write_bytes(b"date,net_return\n2024-07-16,0.1\n")
    before = plan(example)
    r = evaluate(before)
    config = read(example / "search.json")
    for k in ("amounts", "candidates", "funding"):
        config[k].reverse()
    config["funding"][1]["donors"].reverse()
    save(example / "search.json", config)
    base = read(example / "base.json")
    base["strategies"].reverse()
    save(example / "base.json", base)
    reserved.write_bytes(b"date,net_return\n2024-07-16,-0.9\n")
    after = plan(example, "reordered")
    assert before.read_bytes() == after.read_bytes()
    assert r == evaluate(after)
    replace_series(example, "buffer", lambda rows: rows + ["2024-07-16,-0.9"])
    plan(example, "leak", 2)


@pytest.mark.parametrize("change", ["gap", "short", "minimum", "retrospective", "strict"])
def test_coverage_and_no_survivor_are_distinct(example, change):
    config = read(example / "search.json")
    if change == "gap":
        replace_series(example, "buffer", lambda rows: rows[:8] + rows[9:])
    elif change == "short":
        replace_series(example, "buffer", lambda rows: rows[:-1])
    elif change == "minimum":
        config["screen"]["minimum_days"] = 141
    elif change == "retrospective":
        base = read(example / "base.json")
        base["scenarios"][0]["selection"] = "chosen_after_outcomes"
        save(example / "base.json", base)
    else:
        config["screen"]["min_sharpe_gain"] = 99.0
    save(example / "search.json", config)
    report = evaluate(plan(example))
    assert not report["shortlist"] and len(report["cells"]) == 12
    assert report["status"] == (
        "NO_SURVIVOR" if change in ("strict", "retrospective") else "INCOMPLETE"
    )
    if change in ("gap", "short"):
        assert report["coverage_errors"]
        assert all(c["metrics"]["total_return"] is None for c in report["cells"])
    if change == "retrospective":
        assert all("retrospective_selection" in c["reasons"] for c in report["cells"])


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("trial_cap", 11),
        ("trial_cap", True),
        ("amounts", [0.61]),
        ("amounts", [0.0]),
        ("amounts", [0.1, 0.1]),
        ("candidates", ["equity"]),
        ("candidates", ["index"]),
        ("funding", [{"id": "bad", "donors": ["bond", "bond"], "split": "equal"}]),
        ("base_manifest", "../other.json"),
        ("predeclared", "true"),
        ("screen", {}),
        ("unexpected", True),
    ],
)
def test_reject_before_scoring(example, key, value):
    config = read(example / "search.json")
    config[key] = value
    save(example / "search.json", config)
    plan(example, expected=2)


@pytest.mark.parametrize("target", ["config", "series", "manifest", "plan", "forged"])
def test_digest_and_identity_checks(example, target):
    if target == "config":
        (example / "series/bond.csv").write_bytes(b"changed")
        plan(example, expected=2)
        return
    study = plan(example)
    if target == "series":
        (study.parent / "inputs/000.csv").write_bytes(b"changed")
    elif target == "manifest":
        (study.parent / "manifest.json").write_bytes(b"{}")
    else:
        data = read(study)
        data["cells"][0]["candidate"] = "another"
        if target == "forged":
            del data["plan_sha256"]
            data["plan_sha256"] = hashlib.sha256(pcs_plan.encoded(data)).hexdigest()
        save(study, data)
    evaluate(study, 2)


def test_gap_does_not_hide_late_snapshot_or_missing_activity(example):
    replace_series(example, "buffer", lambda rows: rows[:-1])
    base = read(example / "base.json")
    base["sector_exposures"] = [
        {"strategy_id": "buffer", "as_of": "2024-07-16", "exposures": {"future": 1.0}}
    ]
    save(example / "base.json", base)
    plan(example, "bad", 2)
    del base["sector_exposures"]
    save(example / "base.json", base)
    study = plan(example)
    activity = read(study.parent / "manifest.json")["activity"]["path"]
    (study.parent / activity).unlink()
    evaluate(study, 2)


def test_non_verifiable_candidate_version_is_refused(example):
    base = read(example / "base.json")
    next(s for s in base["strategies"] if s["id"] == "buffer")["version"] = "RC20261231"
    save(example / "base.json", base)
    plan(example, expected=2)


def test_held_file_is_never_a_new_a10_addition(example):
    config = read(example / "search.json")
    config["candidates"] = ["clone"]
    config["screen"].update(exclude_clones=False, min_sharpe_gain=-5.0, max_drawdown_increase=1.0)
    save(example / "search.json", config)
    result = evaluate(plan(example))
    assert result["status"] == "NO_SURVIVOR"
    assert all("already_held_input" in c["reasons"] for c in result["cells"])
