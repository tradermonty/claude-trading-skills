"""Audit one final bundle with the real auditor, analyzer and robustness exporter."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from rs_audit import _summary, audit
from rs_common import SKILLS, read, sha, sibling

AUDITOR = SKILLS / "trading-strategy-auditor/assets/examples/standard-positive"
POOL = SKILLS / "portfolio-complement-search/assets/example"
ROBUSTNESS = SKILLS / "strategy-robustness-tester/assets/example"


def _returns(sleeve):
    with (POOL / f"series/{sleeve}.csv").open(encoding="utf-8") as stream:
        return [[r["date"], float(r["net_return"])] for r in csv.DictReader(stream)]


def _case():
    cfg = {
        "run_id": "final-20250112",
        "strategy_version": "v1",
        "runner": "external-v1",
        "decision_inputs": ["close_price"],
        "capital": 10000,
        "currency": "USD",
        "periods": {"final": {"start": "2024-01-01", "end": "2024-07-15"}},
        "scope": "standalone",
        "calendar": {"kind": "weekdays", "holidays": []},
        "seed": 17,
        "final_checks": ["A1", "A2", "A4", "A6", "A7"],
        "objective": "total_return",
        "comparator": "benchmark",
        "checks": {"min_improvement": 0.0, "tolerance": 1e-8, "max_drawdown": 0.20},
        "costs": {"fee_bps": 2, "slippage_bps": 3},
    }
    winner = {"candidate_id": "buffer", "params": {}}
    result = {
        "candidate_id": winner["candidate_id"],
        "run_id": cfg["run_id"],
        "strategy_version": cfg["strategy_version"],
        "status": "completed",
        "net": _returns("buffer"),
        "comparator": _returns("index"),
        "evidence": {},
    }
    return cfg, winner, result


def test_hold_even_with_zero_exit_and_preserve_all_blockers(tmp_path):
    out = tmp_path / "audit"
    summary = audit(*_case(), None, out)
    cli = sibling("trading-strategy-auditor", "audit")
    code = cli.main(["--manifest", str(out / "manifest.json"), "--output-dir", str(tmp_path)])
    assert code == 0
    full = read(next(tmp_path.glob("trading_strategy_audit_*/audit.json")))
    assert full["manifest_errors"] == []
    assert full["disposition"] == summary["disposition"] == "HOLD"
    assert not summary["human_review"]
    assert summary["trade_authorization"] == "NOT_AUTHORIZED"
    assert len(summary["blocking_reasons"]) > 1
    assert full["claims"]["reported_metrics"] == []
    for key in ("blocking_reasons", "missing_evidence", "next_actions"):
        assert summary[key] == full[key]
    assert summary["audit_sha256"] == sha(out / "audit.json")
    assert summary["manifest_sha256"] == sha(out / "manifest.json")


@pytest.mark.parametrize("absent", [("comparator",), ("net", "comparator")])
def test_no_dated_comparison_is_insufficient(tmp_path, absent):
    cfg, winner, result = _case()
    for key in absent:
        result[key] = []
    result["reported_metrics"] = {"improvement": 1.0}
    summary = audit(cfg, winner, result, None, tmp_path)
    assert summary["disposition"] == "INSUFFICIENT_EVIDENCE"
    assert any(row["check_id"] == "A5" for row in summary["missing_evidence"])
    assert not summary["human_review"]


def test_real_contradiction_and_an_archive_survive_adapter(tmp_path):
    cfg, winner, result = _case()
    result["reported_metrics"] = {"total_return": 0.92}
    record = audit(cfg, winner, result, None, tmp_path / "wrong")
    assert record["disposition"] == "INVALID_BACKTEST"
    assert not record["human_review"]
    result.pop("reported_metrics")
    cfg["checks"]["max_drawdown"] = 0.0001
    record = audit(cfg, winner, result, None, tmp_path / "archive")
    assert record["disposition"] == "ARCHIVE"
    assert not record["human_review"]


def test_shadow_review_requires_a_complete_report_and_no_blockers():
    manifest = read(AUDITOR / "manifest.json")
    full = read(AUDITOR / "expected/audit.json")
    checksum = sha(AUDITOR / "manifest.json")
    record = _summary(full, manifest, checksum)
    assert record["disposition"] == "SHADOW_REVIEW_CANDIDATE"
    assert record["human_review"]
    for field in ("blocking_reasons", "missing_evidence"):
        assert not _summary({**full, field: [{}]}, manifest, checksum)["human_review"]
    full["artifacts"][0]["sha256_actual"] = "e" * 64
    with pytest.raises(ValueError, match="Mismatched audit"):
        _summary(full, manifest, checksum)
    with pytest.raises(ValueError, match="Incomplete"):
        _summary({**full, "checks": full["checks"][:-1]}, manifest, checksum)
    for field, value in (
        ("trade_authorization", "YES"),
        ("disposition", "PASS"),
        ("run_id", "old"),
    ):
        with pytest.raises(ValueError, match="Invalid audit"):
            _summary({**full, field: value}, manifest, checksum)


def test_run_identity_and_missing_attestations(tmp_path):
    cfg, winner, result = _case()
    for key in ("run_id", "candidate_id", "strategy_version", "status"):
        with pytest.raises(ValueError, match="frozen final"):
            audit(cfg, winner, {**result, key: "other"}, None, tmp_path)
    with pytest.raises(ValueError, match="Unsupported"):
        audit(cfg, winner, {**result, "evidence": {"decision": "PASS"}}, None, tmp_path)
    with pytest.raises(ValueError, match="Malformed"):
        audit(cfg, winner, {**result, "evidence": {"portfolio": {}}}, None, tmp_path)
    with pytest.raises(ValueError, match="another run"):
        audit(
            cfg,
            winner,
            {**result, "evidence": {"perturbation": {"run_id": "early"}}},
            None,
            tmp_path,
        )


def test_a1_a2_a4_and_a6_are_bound_and_read_by_auditor(tmp_path):
    cfg, winner, result = _case()
    identity = {"run_id": cfg["run_id"], "strategy_version": cfg["strategy_version"]}
    ledger = {**read(AUDITOR / "ledger.json"), **identity}
    ledger["holdout"]["period"] = cfg["periods"]["final"]
    result["evidence"] = {
        "replay": {
            **identity,
            "schema": "strategy_replay_evidence",
            "schema_version": "1.0",
            "replay_kind": "same_code_replay",
            "replayed_series_id": "replayed",
            "data_artifact_ids": [],
            "producer_claimed_result": {"first_divergence_date": None, "max_abs_nav_rel_diff": 0.0},
        },
        "replayed": result["net"],
        "perturbation": {**read(AUDITOR / "per.json"), **identity},
        "fills": "date,symbol,side,quantity,price,fees,decision_date\n2024-01-03,FAKE,buy,1,10,0,2024-01-02\n",
    }
    audit(cfg, winner, result, ledger, tmp_path)
    full = read(tmp_path / "audit.json")
    assert full["manifest_errors"] == []
    assert full["claims"]["decision_inputs"] == ["close_price"]
    statuses = {a["id"]: a["status"] for a in full["artifacts"]}
    for key in ("series-replayed_strategy", "replay", "perturbation", "fills", "ledger"):
        assert statuses[key] == "verified"
    probes = {p["id"]: p["status"] for c in full["checks"] for p in c["probes"]}
    for key in ("replay_divergence", "future_perturbation", "fills_sanity", "trial_count"):
        assert probes[key] == "PASS"
    ledger["holdout"]["period"] = {"start": "2023-01-01", "end": "2023-06-30"}
    with pytest.raises(ValueError, match="A6: wrong holdout"):
        audit(cfg, winner, result, ledger, tmp_path / "old")


def test_a7_frozen_robustness_artifact_and_reject_development(tmp_path):
    cfg, winner, result = _case()
    study = read(ROBUSTNESS / "study.json")
    study.update(run_id=cfg["run_id"], strategy_version=cfg["strategy_version"], fold="final")
    cfg["capital"] = study["capital"]
    cfg["periods"]["final"] = {"start": study["bars"][0][0], "end": study["bars"][-1][0]}
    result.update(net=study["baseline"], comparator=study["comparator"])
    api = sibling("strategy-robustness-tester", "robustness")
    plan = api.prepare(study)
    results = [
        api.make_result(c["request"], api.simulate(study, c["request"]))
        for c in plan["cells"]
        if c["request"]
    ]
    assert api.write_evidence(tmp_path, plan, api.evaluate(plan, results))["exported"]
    bundle = {name: read(tmp_path / f"{name}.json") for name in ("artifact", "sensitivity")}
    result["evidence"]["sensitivity"] = bundle
    out = tmp_path / "audit"
    audit(cfg, winner, result, None, out)
    full = read(out / "audit.json")
    assert next(a["status"] for a in full["artifacts"] if a["id"] == "sensitivity") == "verified"
    assert any(b["code"] == "sensitivity_grid_retrospective" for b in full["blocking_reasons"])
    bundle["sensitivity"]["base_improvement"] += 0.1
    with pytest.raises(ValueError, match="hash mismatch"):
        audit(cfg, winner, result, None, tmp_path / "changed")
    bundle["artifact"]["scope"]["period"]["start"] = "2023-01-01"
    with pytest.raises(ValueError, match="expected a scoped"):
        audit(cfg, winner, result, None, tmp_path / "old")


def _portfolio_case(tmp_path):
    cfg, winner, result = _case()
    cfg["scope"] = "portfolio"
    cfg["final_checks"].append("A10")
    pcs = sibling("portfolio-complement-search", "pcs_plan")
    spa = sibling("strategy-portfolio-analyzer", "portfolio_analyzer")
    pcs.prepare(POOL / "search.json", tmp_path)
    source = tmp_path / "manifest.json"
    study = read(source)
    base, cell = study["scenarios"][:2]
    assert cell["candidate"] == winner["candidate_id"]
    winner["params"] = {
        "scenario_id": cell["id"],
        "base_weights": base["weights"],
        "base_versions": {"bond": "v1", "equity": "v1"},
        "moves": cell["moves"],
        "costs": study["costs"],
        "rebalance": study["rebalance"],
    }
    model, errors = spa.M.load(str(source))
    assert not errors
    analysis = spa.R.build_analysis(model, "never", None, include_timing=False)
    files, _ = spa.XA.build_export(model, analysis.sims, cell["id"], audit_run_id=cfg["run_id"])
    result["evidence"]["portfolio"] = {
        "manifest_fragment": pcs.io.strict_loads_bytes(files["manifest_fragment.json"]),
        "analysis_manifest": source.read_text(),
        "candidate_csv": (POOL / "series/buffer.csv").read_text(),
        "base_portfolio.csv": files["base_portfolio.csv"].decode(),
        "portfolio_with_candidate.csv": files["portfolio_with_candidate.csv"].decode(),
    }
    return cfg, winner, result


def test_a10_rejects_a_different_version_of_a_base_strategy(tmp_path):
    cfg, winner, result = _portfolio_case(tmp_path)
    bundle = result["evidence"]["portfolio"]
    source = json.loads(bundle["analysis_manifest"])
    next(row for row in source["strategies"] if row["id"] == "equity")["version"] = "v2"
    bundle["analysis_manifest"] = json.dumps(source)
    export = bundle["manifest_fragment"]["spa_export"]
    export["analysis_sha256"] = hashlib.sha256(bundle["analysis_manifest"].encode()).hexdigest()
    with pytest.raises(ValueError, match="wrong frozen"):
        audit(cfg, winner, result, None, tmp_path / "changed")


def test_real_a10_export_checks_frozen_pair_scope_and_hashes(tmp_path):
    cfg, winner, result = _portfolio_case(tmp_path)
    out = tmp_path / "audit"
    audit(cfg, winner, result, None, out)
    full = read(out / "audit.json")
    assert not full["manifest_errors"]
    checks = next(c for c in full["checks"] if c["id"] == "A10")
    assert next(p["status"] for p in checks["probes"] if p["id"] == "funded_identity") == "PASS"
    bundle = result["evidence"]["portfolio"]
    fragment = bundle["manifest_fragment"]
    manifest = read(out / "manifest.json")
    assert manifest["stress_windows"] == fragment["stress_windows"]
    assert "stress_windows" not in manifest["claim"]["provenance"]
    fragment["spa_export"]["selection_status"] = "hindsight"
    with pytest.raises(ValueError, match="wrong frozen"):
        audit(cfg, winner, result, None, tmp_path / "diagnostic")
    fragment["spa_export"]["selection_status"] = "predeclared"
    before = bundle.pop("candidate_csv")
    # A byte-for-byte mismatch is fatal, even if the decimal formatting is equivalent.
    with pytest.raises(ValueError, match="wrong frozen"):
        audit(cfg, winner, result, None, tmp_path / "precision")
    bundle["candidate_csv"] = before
    for key in ("base_portfolio.csv", "analysis_manifest"):
        saved = bundle[key]
        bundle[key] += "\n"
        with pytest.raises(ValueError, match="A10"):
            audit(cfg, winner, result, None, tmp_path / "changed")
        bundle[key] = saved
    bundle["manifest_fragment"]["series"][1]["cost_model"] = "other"
    with pytest.raises(ValueError, match="A10: inconsistent"):
        audit(cfg, winner, result, None, tmp_path / "model")
    winner["params"]["moves"][0]["weight"] = 0.999
    with pytest.raises(ValueError, match="wrong frozen"):
        audit(cfg, winner, result, None, tmp_path / "moves")
