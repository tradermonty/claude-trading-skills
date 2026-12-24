"""Round trip: the exported pair goes through the REAL trading-strategy-auditor A10 path.

Nothing of the auditor is mocked. The auditor's scripts and its fixture builder are imported from
the repository, so a change of the consumer contract shows up here as a failure.

| Requirement | Test |
|---|---|
| the real auditor accepts the pair; funded identity passes | test_real_auditor_accepts_pair |
| the auditor's own metrics equal ours | test_auditor_metrics_equal_ours |
| the hedge split runs on the exported pair | test_hedge_split_runs |
| a tampered capital fails funded identity | test_tampered_capital_fails_funded_identity |
| a bound CSV that was edited is quarantined | test_edited_csv_is_quarantined |
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from datetime import date
from pathlib import Path

import portfolio_analyzer as CLI
import pytest
import spa_manifest as M
import spa_report as R
from spa_fixtures import funded, make_workspace, synthetic_returns

AUDITOR_TESTS = (
    Path(__file__).resolve().parents[3] / "trading-strategy-auditor" / "scripts" / "tests"
)
AUDITOR_SCRIPTS = AUDITOR_TESTS.parent


@pytest.fixture()
def fb(monkeypatch):
    assert AUDITOR_SCRIPTS.is_dir(), "the auditor skill must be present in the repository"
    before = set(sys.modules)
    monkeypatch.syspath_prepend(str(AUDITOR_SCRIPTS))
    monkeypatch.syspath_prepend(str(AUDITOR_TESTS))
    import fixture_builder

    yield fixture_builder
    for name in set(sys.modules) - before:
        if name.startswith("auditor_") or name in ("audit", "fixture_builder"):
            del sys.modules[name]


def analyzer_workspace(tmp_path, fb):
    dates = fb.weekdays()
    count = len(dates) - 1  # the anchor is 2024-01-02, the first return date 2024-01-03
    returns = {
        "equity": synthetic_returns(31, count, 0.0006, 0.010),
        "div": synthetic_returns(32, count, 0.0002, 0.004),
        "cand": synthetic_returns(33, count, 0.0003, 0.006),
    }
    ws = make_workspace(
        tmp_path / "spa",
        returns,
        {"equity": 0.6, "div": 0.3, "cand": 0.0, "cash": 0.1},
        cash={"mode": "declared_zero", "note": "declared zero yield"},
        rebalance={"policy": "calendar", "frequency": "month_end"},
        costs={
            "incremental_turnover_bps": {"default": 5.0, "by_strategy": {"cand": 10.0}},
            "turnover_convention": "sum_abs_traded_notional",
            "initial_funding": "from_parent",
            "internal_strategy_costs": "included_in_net_returns",
        },
        scenarios=[funded("funded", "cand", [{"from": "equity", "to": "cand", "weight": 0.1}])],
        first=date(2024, 1, 3),
    )
    ws.manifest["stress_windows"] = [
        {
            "id": "drawdown",
            "label": "Synthetic drawdown",
            "start": ws.dates[100].isoformat(),
            "end": ws.dates[140].isoformat(),
        }
    ]
    ws.strategy("cand")["version"] = "1.0.0"  # the audited claim's strategy version
    ws.save()
    assert ws.dates[0] == date(2024, 1, 3) and ws.dates[-1] == dates[-1]
    return ws


def export(ws, tmp_path):
    out = tmp_path / "export"
    code = CLI.main(
        ["export-auditor", "--manifest", str(ws.path), "--scenario", "funded"]
        + ["--output-dir", str(out), "--audit-run-id", "run-unit-001"]
    )
    assert code == 0
    return next(out.glob("strategy_portfolio_auditor_export_*"))


def audit_case(tmp_path, fb, folder, goal="diversifier"):
    """Merge the fragment into a real auditor manifest, as a user would."""
    frag = json.loads((folder / "manifest_fragment.json").read_text(encoding="utf-8"))
    case = fb.standard_case(
        tmp_path / "audit", claim_over={"claim_scope": "portfolio", "goal": goal}
    )
    for art in frag["artifacts"]:
        shutil.copy(folder / art["path"], case.root / art["path"])
        case.manifest["artifacts"].append(art)
    case.manifest["series"].extend(frag["series"])
    case.manifest["calendar"] = frag["calendar"]
    case.manifest["stress_windows"] = frag["stress_windows"]
    case.manifest["claim"]["period"] = frag["spa_export"]["claim_period"]
    case.manifest["as_of"] = frag["spa_export"]["as_of"]
    return case


def run_audit(case, fb, tmp_path):
    code, report, _ = fb.run_cli(case.write(), tmp_path / "audit_out")
    assert code == 0, "the real auditor must run"
    return report


def test_real_auditor_accepts_pair(tmp_path, fb):
    ws = analyzer_workspace(tmp_path, fb)
    case = audit_case(tmp_path, fb, export(ws, tmp_path))
    report = run_audit(case, fb, tmp_path)
    assert report["manifest_errors"] == []
    statuses = {a["id"]: a["status"] for a in report["artifacts"]}
    assert statuses["spa-base-nav"] == statuses["spa-with-candidate-nav"] == "verified"
    assert fb.probe_of(report, "A10", "funded_identity")["status"] == "PASS"
    assert fb.probe_of(report, "A10", "incremental")["status"] in ("PASS", "WARN")


def test_auditor_metrics_equal_ours(tmp_path, fb):
    ws = analyzer_workspace(tmp_path, fb)
    case = audit_case(tmp_path, fb, export(ws, tmp_path))
    report = run_audit(case, fb, tmp_path)
    model, _ = M.load(str(ws.path))
    ours = {
        r["id"]: r["metrics"] for r in R.build_analysis(model, "never", None).report["scenarios"]
    }
    observed = fb.probe_of(report, "A10", "incremental")["observed"]
    base_dd, with_dd = ours["base"]["max_drawdown"], ours["funded"]["max_drawdown"]
    # Both sides report the drawdown as a decimal fraction of NAV.
    assert observed["max_drawdown_change"] == pytest.approx(with_dd - base_dd, abs=1e-9)


def test_hedge_split_runs(tmp_path, fb):
    ws = analyzer_workspace(tmp_path, fb)
    case = audit_case(tmp_path, fb, export(ws, tmp_path), goal="hedge")
    report = run_audit(case, fb, tmp_path)
    assert fb.probe_of(report, "A10", "hedge_split")["status"] == "PASS"


def test_tampered_capital_fails_funded_identity(tmp_path, fb):
    ws = analyzer_workspace(tmp_path, fb)
    case = audit_case(tmp_path, fb, export(ws, tmp_path))
    next(s for s in case.manifest["series"] if s["role"] == "portfolio_with_candidate")[
        "initial_capital"
    ] = 250.0
    report = run_audit(case, fb, tmp_path)
    assert fb.probe_of(report, "A10", "funded_identity")["status"] == "FAIL"
    assert "funded_identity_mismatch" in fb.blocker_codes(report)


def test_edited_csv_is_quarantined(tmp_path, fb):
    ws = analyzer_workspace(tmp_path, fb)
    folder = export(ws, tmp_path)
    case = audit_case(tmp_path, fb, folder)
    target = case.root / "portfolio_with_candidate.csv"
    target.write_bytes(target.read_bytes().replace(b"2024-06-03", b"2024-06-04"))
    report = run_audit(case, fb, tmp_path)
    statuses = {a["id"]: a["status"] for a in report["artifacts"]}
    assert statuses["spa-with-candidate-nav"] == "quarantined"


def test_sessions_calendar_round_trips(tmp_path, fb):
    ws = analyzer_workspace(tmp_path, fb)
    sessions = tmp_path / "spa" / "sessions.csv"
    sessions.write_text("date\n" + "".join(d.isoformat() + "\n" for d in fb.weekdays()))
    ws.manifest["calendar"] = {
        "kind": "sessions_artifact",
        "path": "sessions.csv",
        "sha256": hashlib.sha256(sessions.read_bytes()).hexdigest(),
    }
    ws.save()
    case = audit_case(tmp_path, fb, export(ws, tmp_path))
    report = run_audit(case, fb, tmp_path)
    assert report["manifest_errors"] == []
    statuses = {a["id"]: a["status"] for a in report["artifacts"]}
    assert statuses["spa-calendar"] == "verified"
    assert fb.probe_of(report, "A10", "funded_identity")["status"] == "PASS"


def test_candidate_version_mismatch_is_quarantined(tmp_path, fb):
    ws = analyzer_workspace(tmp_path, fb)
    ws.strategy("cand")["version"] = "v1"
    ws.save()
    case = audit_case(tmp_path, fb, export(ws, tmp_path))
    report = run_audit(case, fb, tmp_path)
    statuses = {a["id"]: a["status"] for a in report["artifacts"]}
    assert statuses["spa-with-candidate-nav"] == "quarantined"


def test_candidate_input_hash_matches_the_audited_series(tmp_path, fb):
    ws = analyzer_workspace(tmp_path, fb)
    folder = export(ws, tmp_path)
    frag = json.loads((folder / "manifest_fragment.json").read_text(encoding="utf-8"))
    path = tmp_path / "spa" / ws.strategy("cand")["path"]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert frag["spa_export"]["candidate"]["input_sha256"] == digest
