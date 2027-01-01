"""Run the public contract against the fictional study and adversarial variants."""

import csv
import io
import json
import shutil
from contextlib import redirect_stderr
from pathlib import Path

import pytest
from adaptive import accounts, evaluate, main, varied_sizes
from aps_evidence import decide, paired_interval, shuffle
from aps_inputs import load_study
from aps_model import predict

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def study(tmp_path):
    return shutil.copytree(ROOT / "assets" / "example", tmp_path / "data")


def invoke(study, output, plan=None, *, success=True):
    args = [
        "prepare" if plan is None else "evaluate",
        "--study",
        str(study),
        "--output-dir",
        str(output),
    ]
    if plan is not None:
        args.extend(["--plan", str(plan)])
    messages = io.StringIO()
    with redirect_stderr(messages):
        code = main(args)
    assert code == (0 if success else 2), messages.getvalue()
    if not success:
        assert not (output / "results.json").exists()
        return messages.getvalue()
    return json.loads((output / ("plan.json" if plan is None else "results.json")).read_text())


def change(study, **values):
    path = study / "study.json"
    config = json.loads(path.read_text())
    path.write_text(json.dumps({**config, **values}))


def experiment(study, case="one"):
    folder = study.parent / case
    plan = invoke(study, folder)
    results = invoke(study, folder / "run", folder / "plan.json")
    assert plan["plan_digest"] == results["plan_digest"]
    return results


def test_demo(study):
    result = experiment(study)
    assert result == experiment(study, "two")
    assert result["status"] == "COMPLETE"
    assert result["decision"] == "KEEP_FIXED"
    assert result["reference_max_error"] < 0.01
    assert result["shuffle"]["distinct"] > 0
    assert result["interval"]["lower"] <= result["interval"]["upper"]
    folder = study.parent / "one" / "run"
    rows = list(csv.DictReader((folder / "decisions.csv").read_text().splitlines()))
    assert len(rows) == 4 * (len((study / "signals.csv").read_text().splitlines()) - 1)
    assert {r["policy"] for r in rows} == {"fixed", "ridge", "rule", "matched"}
    assert result["plan_digest"] in (folder / "report.md").read_text()


def test_frozen_files(study):
    dst = study.parent / "plan"
    invoke(study, dst)
    change(study, seed=1008)
    assert "digest" in invoke(study, dst / "out", dst / "plan.json", success=False)


def test_reference_mismatch(study):
    path = study / "reference.csv"
    lines = path.read_text().splitlines()
    lines[-1] = lines[-1].split(",")[0] + ",123"
    path.write_text("\n".join(lines) + "\n")
    result = experiment(study)
    assert result["status"] == "BASELINE_MISMATCH"
    assert result["decision"] == "INCONCLUSIVE"


@pytest.mark.parametrize(
    "override", [{"complete_opportunities": False}, {"holdout_used": True}, {"min_train": 10000}]
)
def test_insufficient_evidence(study, override):
    change(study, **override)
    assert experiment(study)["decision"] == "INCONCLUSIVE"


@pytest.mark.parametrize(
    ("name", "replacement", "reason"),
    [
        ("signals.csv", ("d01-2", "d01-1"), "duplicate signal"),
        ("signals.csv", ("T14:59:00Z", "T15:00:01Z"), "late feature"),
        ("signals.csv", (",44,", ",nan,"), "nonfinite"),
        ("signals.csv", ("T14:59:00Z", "T14:00:00"), "UTC"),
        ("outcomes.csv", ("d01-1,", "unknown,"), "unknown or duplicate outcome"),
        ("outcomes.csv", ("19:31:00Z", "12:00:00Z"), "label clock"),
        ("reference.csv", ("2024-01-02", "2024-01-03"), "calendar"),
    ],
)
def test_bad_inputs(study, name, replacement, reason):
    path = study / name
    path.write_text(path.read_text().replace(*replacement, 1))
    assert reason in invoke(study, study.parent / "bad", success=False)


def test_overnight_and_missing_marks(study):
    outcomes = study / "outcomes.csv"
    outcomes.write_text(outcomes.read_text().replace("2024-01-02", "2024-01-03", 2))
    with pytest.raises(ValueError, match="missing mark"):
        load_study(study)
    marks = study / "marks.csv"
    marks.write_text("date,symbol,close\n2024-01-02,DEMOA,0\n")
    with pytest.raises(ValueError, match="nonpositive"):
        load_study(study)
    marks.write_text("date,symbol,close\n2024-01-02,DEMOA,103\n")
    assert load_study(study)[2][("2024-01-02", "DEMOA")] == 103


def test_force_all_policies_to_one(study):
    plan, signals, marks, _ = load_study(study)
    config = plan["config"]
    fixed = accounts(signals, marks, config, {}, "fixed")
    pred = {s["signal_id"]: {"multiplier": 1, "rule": 1, "matched": 1} for s in signals}
    for policy in ("matched", "ridge", "rule"):
        assert accounts(signals, marks, config, pred, policy) == fixed


def test_future_changes_and_maturity(study):
    plan, ss, marks, _ = load_study(study)
    c = plan["config"]

    def snapshots():
        p = predict(ss, c)
        rows, _ = accounts(ss, marks, c, p, "ridge")
        return [(p[r["signal_id"]], r["shares"]) for r in rows]

    before = snapshots()
    ss[-1].update(exit_price=1, net_r=-20)
    assert snapshots() == before


def test_no_exchangeable_group(study):
    plan, ss, marks, _ = load_study(study)
    c = plan["config"]
    pred = predict(ss, c)
    sim = shuffle(ss[::2], c["sessions"], marks, c, pred, 1)
    assert sim["groups"] == sim["distinct"] == 0
    assert sim["percentile"] is None


def test_realized_winner_removed_across_policies(study):
    plan, ss, marks, reference = load_study(study)
    out, runs = evaluate(plan, ss, marks, reference)
    winner = max(
        (r for r in runs["ridge"][0] if r["fold"] == out["holdout_start"]),
        key=lambda r: r["realized_pnl"],
    )
    assert out["sensitivity"]["removed_id"] == winner["signal_id"]
    for arm in out["sensitivity"]["without_largest_winner"].values():
        assert arm["signals"] == 39


def test_missed_or_cap_compressed_orders_cannot_establish_variation():
    only_large = {
        "multiplier": 1.5,
        "shares": 150,
        "base_shares_same_book": 100,
        "high_shares_same_book": 150,
    }
    missed = {
        "multiplier": 0.5,
        "shares": 0,
        "base_shares_same_book": 0,
        "high_shares_same_book": 0,
    }
    assert not varied_sizes([only_large, missed])
    capped = dict(missed, shares=25, base_shares_same_book=25, high_shares_same_book=25)
    assert not varied_sizes([only_large, capped])
    assert varied_sizes(
        [only_large, dict(capped, base_shares_same_book=50, high_shares_same_book=75)]
    )


def test_advancement_requires_every_gate(study):
    c = load_study(study)[0]["config"]
    base = dict(risk_pct=0.5, signals=100, missed=0, sessions=100, sharpe=0.7, max_drawdown=0.15)
    metrics = {k: base.copy() for k in ("fixed", "matched", "rule", "ridge")}
    metrics["ridge"]["sharpe"] = 1.5

    def verdict(lower=0.1, varied=True):
        return decide(metrics, {"lower": lower}, c, 0.8, varied)[0]

    assert verdict() == "FORWARD_TEST_CANDIDATE"
    assert verdict(0) == verdict(varied=False) == "KEEP_FIXED"
    assert verdict(None) == "INCONCLUSIVE"
    metrics["ridge"]["risk_pct"] = 0.6
    assert verdict() == "INCONCLUSIVE"
    metrics["ridge"].update(risk_pct=0.5, max_drawdown=0.151)
    assert verdict() == "KEEP_FIXED"
    metrics["ridge"]["max_drawdown"] = 0.13
    metrics["rule"]["sharpe"] = 1.7
    assert verdict() == "KEEP_FIXED"


def test_paired_dates_and_flat_series(study):
    c = load_study(study)[0]["config"]
    rows = [{"date": day, "net_return": 0} for day in c["sessions"]]
    assert paired_interval(rows, rows, c)["lower"] is None
    with pytest.raises(ValueError, match="unpaired"):
        paired_interval(rows, rows[::-1], c)


def test_study_tags_and_schema(study):
    change(study, features=["features"], rule_feature="features")
    with pytest.raises(ValueError, match="reserved"):
        load_study(study)
    change(study, holdout_used="false")
    with pytest.raises(ValueError, match="boolean"):
        load_study(study)
