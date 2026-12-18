import json
import runpy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equity_pipeline as ep


@pytest.fixture
def bundle(sample_draft_pass):
    discovery = dict(
        input_hash="a" * 64, check_hash="b" * 64, panel_status="PASS", status="RESEARCH_ONLY"
    )
    draft = sample_draft_pass
    draft["thesis"] = (
        "Stock breakouts on higher relative volume indicate persistent institutional demand over the next 20 sessions."
    )
    draft["invalidation_signals"] = [
        "Breakout fails within 3 days",
        "Relative volume falls below one",
        "Market enters risk-off regime",
    ]
    draft["validation_plan"] = dict(
        period="2016-01-01 to latest",
        entry_timing="next_open",
        hold_days=[5, 20, 60],
        success_criteria=["expected_value_after_costs > 0", "stable across regimes and subperiods"],
    )
    draft["research"] = dict(
        hypothesis="Demand persists",
        controls=["sector"],
        family="breakout",
        parent=None,
        seen_periods=["2020"],
        kind="rule",
        panel_hash=discovery["input_hash"],
        discovery_sha256=ep.digest(ep.encode(discovery)),
    )
    h = ep.digest(ep.encode(draft))
    return dict(
        draft=draft,
        discovery=discovery,
        evidence=dict(
            draft_sha256=h,
            expected_events=30,
            observations=[
                dict(
                    security_id=f"S{i}",
                    date=f"2020-01-{i + 1:02d}",
                    gross_excess_bps=20,
                    factor_adjusted_bps=15,
                    cost_bps=5,
                )
                for i in range(30)
            ],
        ),
        downstream=dict(
            draft_sha256=h,
            revision="e" * 40,
            interface="edge-finder-candidate/v1",
            passed=True,
            entry_family="pivot_breakout",
            dispatch="vcp_detection",
        ),
    )


def test_resume_and_duplicate(bundle, tmp_path):
    proof = bundle.pop("downstream")
    first = ep.record(bundle, tmp_path)
    assert first["status"] == "blocked", first
    bundle["downstream"] = proof
    result = ep.record(bundle, tmp_path, resume=True)
    assert result["status"] == "eligible", result
    assert ep.record(bundle, tmp_path)["status"] == "duplicate"
    assert len(list(tmp_path.rglob("strategy.yaml"))) == 1
    assert len(list(tmp_path.rglob("result.json"))) == 3


@pytest.mark.parametrize("kind", ["ranking", "event"])
def test_blueprints(bundle, tmp_path, kind):
    bundle.pop("evidence")
    bundle["draft"]["research"]["kind"] = kind
    assert ep.record(bundle, tmp_path)["status"] == "research_only"
    assert json.loads(next(tmp_path.rglob("bundle.json")).read_bytes()) == bundle
    assert not list(tmp_path.rglob("strategy.yaml"))


def test_reject_and_block(bundle, tmp_path):
    for row in bundle["evidence"]["observations"]:
        row["cost_bps"] = 100
    result = ep.record(bundle, tmp_path / "bad")
    assert result["status"] == "rejected", result
    assert result["review"]["empirical_review"]["decision"] == "cost_erosion"
    bundle["discovery"]["input_hash"] = "e" * 64
    assert ep.record(bundle, tmp_path / "wrong")["status"] == "blocked"
    assert not list(tmp_path.rglob("strategy.yaml"))


def test_wrong_dispatch_and_no_override(bundle, tmp_path):
    bundle["downstream"]["dispatch"] = "gap_up_detection"
    assert ep.record(bundle, tmp_path)["status"] == "blocked"
    bundle["draft"]["strategy_overrides"] = {"signals": {}}
    assert ep.record(bundle, tmp_path / "other")["status"] == "blocked"
    assert not list(tmp_path.rglob("strategy.yaml"))


def test_metadata_and_pivot(bundle, tmp_path):
    result = ep.record(bundle, tmp_path)
    assert result["followup"]["parent"] == bundle["draft"]["id"]
    metadata = json.loads(next(tmp_path.rglob("metadata.json")).read_bytes())
    assert metadata["research_context"]["research"] == bundle["draft"]["research"]
    assert (
        json.loads(next(tmp_path.rglob("ledger.json")).read_bytes())["entries"][0]["status"]
        == "tested"
    )


def test_miner_output_cannot_be_relabelled_as_rule(bundle, tmp_path):
    bundle["discovery"]["events_hash"] = "c" * 64
    bundle["draft"]["research"]["discovery_sha256"] = ep.digest(ep.encode(bundle["discovery"]))
    sha = ep.digest(ep.encode(bundle["draft"]))
    bundle["evidence"]["draft_sha256"] = sha
    bundle["downstream"]["draft_sha256"] = sha
    result = ep.record(bundle, tmp_path)
    assert result["status"] == "research_only"
    assert result["review"]["empirical_review"]["decision"] == "ready_for_backtest"
    assert not list(tmp_path.rglob("strategy.yaml"))


def test_block_missing_measurements_and_stale_proof(bundle, tmp_path):
    bundle["evidence"]["expected_events"] = 31
    result = ep.record(bundle, tmp_path)
    assert result["status"] == "blocked"
    assert result["followup"]["action"] == "repair_universe"
    bundle["evidence"]["expected_events"] = 30
    bundle["downstream"]["draft_sha256"] = "c" * 64
    assert ep.record(bundle, tmp_path, resume=True)["status"] == "blocked"
    assert not list(tmp_path.rglob("strategy.yaml"))


def test_local_contract_dispatch_map():
    sys.path.insert(0, str(ep.ROOT / "edge-candidate-agent" / "scripts"))
    try:
        from candidate_contract import DISPATCH_BLOCK_BY_ENTRY_FAMILY

        assert {k: v for k, v in DISPATCH_BLOCK_BY_ENTRY_FAMILY.items() if v} == ep.DISPATCH
    finally:
        sys.path.pop(0)


def test_resume_preserves_population_and_prior_observations(bundle, tmp_path):
    evidence = bundle["evidence"]
    evidence["expected_events"] = 31
    assert ep.record(bundle, tmp_path)["status"] == "blocked"
    evidence["expected_events"] = 30
    for _ in range(2):
        assert ep.record(bundle, tmp_path, resume=True)["status"] == "blocked"
    evidence["expected_events"] = 31
    rows = evidence["observations"]
    rows.append(dict(rows[-1], security_id="S30", date="2020-01-31"))
    rows[0]["cost_bps"] = 1
    assert ep.record(bundle, tmp_path, resume=True)["status"] == "blocked"
    assert not list(tmp_path.rglob("strategy.yaml"))
    rows[0]["cost_bps"] = 5
    assert ep.record(bundle, tmp_path, resume=True)["status"] == "eligible"


def test_resume_repairs_null_and_absent_measurements_only(bundle, tmp_path):
    rows = bundle["evidence"]["observations"]
    row = rows[0]
    cost = row.pop("cost_bps")
    adjusted = row["factor_adjusted_bps"]
    row["factor_adjusted_bps"] = None
    assert ep.record(bundle, tmp_path)["status"] == "blocked"
    row["cost_bps"] = cost
    assert ep.record(bundle, tmp_path, resume=True)["status"] == "blocked"
    row["factor_adjusted_bps"] = adjusted
    row["cost_bps"] = cost + 1
    assert ep.record(bundle, tmp_path, resume=True)["resume_conflict"]
    row["cost_bps"] = cost
    rows.reverse()
    assert ep.record(bundle, tmp_path, resume=True)["status"] == "eligible"


@pytest.fixture
def prior_trial(bundle):
    bundle["draft"]["research"]["parent"] = "old"
    for key in ("evidence", "downstream"):
        bundle[key]["draft_sha256"] = ep.digest(ep.encode(bundle["draft"]))
    bundle["ledger"] = dict(
        version=1,
        entries=[
            dict(
                family="breakout",
                variant="old",
                parent=None,
                status="rejected",
                seen_periods=[],
                evidence="No data",
                blockers=["before testing"],
            )
        ],
    )
    return bundle


def test_v1_round_trip(prior_trial, tmp_path):
    reader = (
        Path(__file__).resolve().parents[3] / "trade-hypothesis-ideator/scripts/equity_search.py"
    )
    history = runpy.run_path(str(reader))["history"]
    names = {"breakout": "breakout"}
    history(prior_trial["ledger"], names)
    result = ep.record(prior_trial, tmp_path)
    assert result["status"] == "eligible", result
    ledger = json.loads(next(tmp_path.rglob("ledger.json")).read_bytes())
    _, variants = history(ledger, names)
    assert len(variants) == 2
    assert result["followup"]["seen_periods"] == ["2020"]


@pytest.mark.parametrize("field", ["evidence", "blockers"])
def test_missing_history_fields_block_export(prior_trial, tmp_path, field):
    item = prior_trial["ledger"]["entries"][0]
    item["seen_periods"] = ["2019"]
    del item[field]
    assert ep.record(prior_trial, tmp_path)["status"] == "blocked"
    assert not list(tmp_path.rglob("strategy.yaml"))
