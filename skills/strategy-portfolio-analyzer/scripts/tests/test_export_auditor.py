"""A10 pair export (issue 1078, deferred follow-up of PR 1087).

| Requirement | Test |
|---|---|
| two ``date,nav`` series with an anchor row at the declared capital | test_series_files_match_engine_nav |
| manifest fragment binds each CSV by SHA-256 and declares capital, rebalance and costs | test_fragment_declares_identity_fields |
| identical reruns give identical bytes | test_export_is_byte_identical |
| mismatched assumptions are refused | test_mismatched_assumptions_refused, test_scenario_capital_mismatch_is_rejected_by_the_analyzer |
| missing or non-exportable scenarios are refused | test_unknown_scenario_exits_2, test_controls_and_base_are_not_exportable |
| short series are flagged, never padded | test_below_minimum_is_flagged_not_padded |
| hindsight scenarios are flagged | test_hindsight_scenario_is_flagged |
"""

from __future__ import annotations

import copy
import csv
import hashlib
import json
import re
from datetime import date

import portfolio_analyzer as CLI
import pytest
import spa_export_auditor as XA
import spa_manifest as M
import spa_report as R
from spa_fixtures import funded, make_workspace, synthetic_returns

DAYS = 140


def workspace(tmp_path, count=DAYS, **extra):
    returns = {
        "equity": synthetic_returns(21, count, 0.0006, 0.010),
        "div": synthetic_returns(22, count, 0.0002, 0.004),
        "cand": synthetic_returns(23, count, 0.0003, 0.006),
    }
    scenarios = [
        funded("funded", "cand", [{"from": "equity", "to": "cand", "weight": 0.1}]),
        funded(
            "late",
            "cand",
            [{"from": "div", "to": "cand", "weight": 0.05}],
            selection="chosen_after_outcomes",
        ),
    ]
    return make_workspace(
        tmp_path / "ws",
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
        scenarios=scenarios,
        first=date(2024, 1, 3),
        **extra,
    )


def run_export(ws, tmp_path, scenario="funded", *extra):
    out = tmp_path / "out"
    code = CLI.main(
        ["export-auditor", "--manifest", str(ws.path), "--scenario", scenario]
        + ["--output-dir", str(out)]
        + list(extra)
    )
    folders = sorted(out.glob("strategy_portfolio_auditor_export_*")) if out.exists() else []
    return code, (folders[0] if folders else None)


def model_and_sims(ws):
    model, errors = M.load(str(ws.path))
    assert not errors
    return model, R.build_analysis(model, "never", None).sims


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_series_files_match_engine_nav(tmp_path):
    ws = workspace(tmp_path)
    code, folder = run_export(ws, tmp_path)
    assert code == 0
    model, sims = model_and_sims(ws)
    for name, sid in (("base_portfolio.csv", "base"), ("portfolio_with_candidate.csv", "funded")):
        rows = read_rows(folder / name)
        assert list(rows[0]) == ["date", "nav"]
        assert len(rows) == len(model.dates) == DAYS + 1
        assert rows[0]["date"] == model.dates[0].isoformat()
        assert float(rows[0]["nav"]) == model.capital
        assert [float(r["nav"]) for r in rows] == sims[sid]["nav"]


def test_fragment_declares_identity_fields(tmp_path):
    ws = workspace(tmp_path)
    code, folder = run_export(ws, tmp_path, "funded", "--audit-run-id", "run-x-1")
    assert code == 0
    frag = json.loads((folder / "manifest_fragment.json").read_text(encoding="utf-8"))
    base_s, with_s = frag["series"]
    assert (base_s["role"], with_s["role"]) == ("base_portfolio", "portfolio_with_candidate")
    for s in frag["series"]:
        assert s["value_column"] == "nav" and s["basis"] == "net"
        assert s["flow_treatment"] == "none" and s["currency"] == "USD"
        assert s["initial_capital"] == 100.0 and s["rebalance"] == "calendar:month_end"
        assert len(s["cost_model"]) <= 200
    assert base_s["cost_model"] == with_s["cost_model"]
    assert not re.search(r"\d{8}", base_s["cost_model"])
    for art in frag["artifacts"]:
        raw = (folder / art["path"]).read_bytes()
        assert art["sha256"] == hashlib.sha256(raw).hexdigest()
        assert art["scope"]["run_id"] == "run-x-1" and art["scope"]["units"] == "decimal/USD"
    meta = frag["spa_export"]
    assert meta["scenario_ids"] == {"base_portfolio": "base", "portfolio_with_candidate": "funded"}
    assert meta["aligned_return_days"] == DAYS and meta["meets_minimum"] is True
    assert "Not audited" in meta["notice"]
    assert frag["calendar"] == {"kind": "weekdays", "holidays": []}


def test_export_is_byte_identical(tmp_path):
    ws = workspace(tmp_path)
    code, first = run_export(ws, tmp_path)
    assert code == 0
    snap = {p.name: p.read_bytes() for p in first.iterdir()}
    code, second = run_export(ws, tmp_path)
    assert code == 0 and second == first
    assert {p.name: p.read_bytes() for p in second.iterdir()} == snap


def test_run_id_absent_unless_requested(tmp_path):
    code, folder = run_export(workspace(tmp_path), tmp_path)
    assert code == 0
    frag = json.loads((folder / "manifest_fragment.json").read_text(encoding="utf-8"))
    assert all("run_id" not in a["scope"] for a in frag["artifacts"])


def test_mismatched_assumptions_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(XA, "check_nav", lambda *a: None)  # reach the defensive pair check
    ws = workspace(tmp_path)
    model, sims = model_and_sims(ws)
    tampered = copy.deepcopy(sims)
    tampered["funded"]["nav"][0] = 101.0
    with pytest.raises(XA.ExportError) as err:
        XA.build_export(model, tampered, "funded")
    assert err.value.code == "assumptions_mismatch" and "initial_capital" in err.value.detail
    base_a = XA.scenario_assumptions(model, sims["base"])
    for key, value in (
        ("rebalance", "daily"),
        ("cost_model", "other"),
        ("currency", "EUR"),
        ("dates", ()),
    ):
        other = dict(base_a, **{key: value})
        assert XA.compare_assumptions(base_a, other) == [key]
    assert XA.compare_assumptions(base_a, dict(base_a)) == []


def test_scenario_capital_mismatch_is_rejected_by_the_analyzer(tmp_path, capsys):
    ws = workspace(tmp_path)
    ws.manifest["scenarios"][1]["initial_capital"] = 250.0
    ws.save()
    code, folder = run_export(ws, tmp_path)
    assert code == 2 and folder is None
    assert "capital_mismatch" in capsys.readouterr().err


def test_unknown_scenario_exits_2(tmp_path, capsys):
    code, folder = run_export(workspace(tmp_path), tmp_path, "nope")
    assert code == 2 and folder is None
    assert "scenario_missing" in capsys.readouterr().err


@pytest.mark.parametrize("sid", ["base", "alt-cash-funded", "loo-equity"])
def test_controls_and_base_are_not_exportable(tmp_path, capsys, sid):
    ws = workspace(tmp_path)
    ws.manifest["leave_one_out"] = {"funding_rule": "pro_rata", "selection": "predeclared"}
    ws.save()
    code, folder = run_export(ws, tmp_path, sid)
    assert code == 2 and folder is None
    assert "scenario_not_exportable" in capsys.readouterr().err


def test_alt_cash_control_is_not_exportable(tmp_path, capsys):
    code, folder = run_export(workspace(tmp_path), tmp_path, "alt-cash-funded")
    assert code == 2 and folder is None
    assert "scenario_not_exportable" in capsys.readouterr().err


def test_below_minimum_is_flagged_not_padded(tmp_path, capsys):
    ws = workspace(tmp_path, count=60)
    code, folder = run_export(ws, tmp_path)
    assert code == 0
    frag = json.loads((folder / "manifest_fragment.json").read_text(encoding="utf-8"))
    meta = frag["spa_export"]
    assert meta["aligned_return_days"] == 60 and meta["meets_minimum"] is False
    assert "below_a5_minimum" in meta["caveats"]
    assert len(read_rows(folder / "base_portfolio.csv")) == 61
    assert "below_a5_minimum" in capsys.readouterr().err


def test_hindsight_scenario_is_flagged(tmp_path):
    code, folder = run_export(workspace(tmp_path), tmp_path, "late")
    assert code == 0
    meta = json.loads((folder / "manifest_fragment.json").read_text(encoding="utf-8"))["spa_export"]
    assert meta["selection_status"] == "chosen_after_outcomes"
    assert "scenario_chosen_after_outcomes" in meta["caveats"]


def test_sessions_calendar_becomes_a_bound_artifact(tmp_path):
    ws = workspace(tmp_path)
    model, sims = model_and_sims(ws)
    sessions = [d.isoformat() for d in model.dates]
    cal = tmp_path / "ws" / "sessions.csv"
    cal.write_text("date\n" + "\n".join(sessions) + "\n", encoding="utf-8")
    ws.manifest["calendar"] = {
        "kind": "sessions_artifact",
        "path": "sessions.csv",
        "sha256": hashlib.sha256(cal.read_bytes()).hexdigest(),
    }
    ws.save()
    code, folder = run_export(ws, tmp_path)
    assert code == 0
    frag = json.loads((folder / "manifest_fragment.json").read_text(encoding="utf-8"))
    assert frag["calendar"] == {"kind": "sessions_artifact", "artifact_id": "spa-calendar"}
    art = next(a for a in frag["artifacts"] if a["id"] == "spa-calendar")
    assert art["role"] == "calendar_csv"
    assert (
        art["sha256"] == hashlib.sha256((folder / "calendar_sessions.csv").read_bytes()).hexdigest()
    )


def test_output_never_leaves_the_output_dir(tmp_path):
    ws = workspace(tmp_path)
    code, folder = run_export(ws, tmp_path)
    assert code == 0
    assert folder.parent == tmp_path / "out"
    assert sorted(p.name for p in folder.iterdir()) == [
        "base_portfolio.csv",
        "manifest_fragment.json",
        "portfolio_with_candidate.csv",
    ]


def test_grid_cell_exports_with_trial_history_caveat(tmp_path):
    ws = workspace(tmp_path)
    ws.manifest["grids"] = [
        {
            "id": "cg",
            "parent": "base",
            "to": "cand",
            "from": ["equity"],
            "split": "pro_rata",
            "amounts": [0.05, 0.10],
            "selection": "predeclared",
        }
    ]
    ws.save()
    code, folder = run_export(ws, tmp_path, "g-cg-2")
    assert code == 0
    meta = json.loads((folder / "manifest_fragment.json").read_text(encoding="utf-8"))["spa_export"]
    assert meta["scenario_ids"]["portfolio_with_candidate"] == "g-cg-2"
    assert "grid_cell_trial_history_needed" in meta["caveats"]


def test_funded_parent_is_refused(tmp_path, capsys):
    ws = workspace(tmp_path)
    ws.manifest["scenarios"].append(
        funded("second", "cand", [{"from": "div", "to": "cand", "weight": 0.05}], parent="funded")
    )
    ws.save()
    code, folder = run_export(ws, tmp_path, "second")
    assert code == 2 and folder is None
    assert "scenario_not_exportable" in capsys.readouterr().err


def test_user_alternative_not_funding_its_candidate_is_refused(tmp_path, capsys):
    ws = workspace(tmp_path)
    ws.manifest["scenarios"].append(
        {
            "id": "other",
            "label": "Other",
            "kind": "user_alternative",
            "parent": "base",
            "candidate": "cand",
            "moves": [{"from": "equity", "to": "div", "weight": 0.05}],
            "selection": "predeclared",
        }
    )
    ws.save()
    code, folder = run_export(ws, tmp_path, "other")
    assert code == 2 and folder is None
    assert "scenario_not_exportable" in capsys.readouterr().err


def test_base_already_holding_the_candidate_is_refused(tmp_path, capsys):
    ws = workspace(tmp_path)
    ws.manifest["scenarios"][0]["weights"] = {
        "equity": 0.5,
        "div": 0.2,
        "cand": 0.2,
        "cash": 0.1,
    }
    ws.save()
    code, folder = run_export(ws, tmp_path, "funded")
    assert code == 2 and folder is None
    assert "already holds the candidate" in capsys.readouterr().err


@pytest.mark.parametrize("bad", ["", "-x", "a b", "x" * 129])
def test_invalid_audit_run_id_is_refused(tmp_path, capsys, bad):
    code, folder = run_export(workspace(tmp_path), tmp_path, "funded", "--audit-run-id=" + bad)
    assert code == 2 and folder is None
    assert "run_id_invalid" in capsys.readouterr().err


def stress_ws(tmp_path, fixed=None):
    ws = workspace(tmp_path)
    ws.manifest["stress_windows"] = [
        {
            "id": "w1",
            "label": "Drawdown, contact someone@example.com",
            "start": ws.dates[40].isoformat(),
            "end": ws.dates[60].isoformat(),
        }
    ]
    if fixed is not None:
        ws.manifest["provenance"] = {
            "stress_windows": {"fixed_before_outcomes": fixed, "note": "n"}
        }
    ws.save()
    return ws


def fragment_of(folder):
    return json.loads((folder / "manifest_fragment.json").read_text(encoding="utf-8"))


def test_candidate_identity_is_bound(tmp_path):
    ws = workspace(tmp_path)
    code, folder = run_export(ws, tmp_path)
    assert code == 0
    frag = fragment_of(folder)
    cand = frag["spa_export"]["candidate"]
    entry = ws.strategy("cand")
    assert cand == {
        "id": "cand",
        "name": entry["name"],
        "version": entry["version"],
        "input_sha256": entry["sha256"],
    }
    by_id = {a["id"]: a for a in frag["artifacts"]}
    assert by_id["spa-with-candidate-nav"]["scope"]["strategy_version"] == entry["version"]
    assert "strategy_version" not in by_id["spa-base-nav"]["scope"]


def test_byte_identical_candidate_is_refused(tmp_path, capsys):
    ws = workspace(tmp_path)
    ws.rewrite_series("cand", ws.dates, synthetic_returns(22, DAYS, 0.0002, 0.004))
    code, folder = run_export(ws, tmp_path)
    assert code == 2 and folder is None
    assert "byte-identical" in capsys.readouterr().err


def test_identical_returns_candidate_is_refused(tmp_path, capsys):
    ws = workspace(tmp_path)
    vals = [v + 1e-14 for v in synthetic_returns(22, DAYS, 0.0002, 0.004)]
    ws.rewrite_series("cand", ws.dates, vals)
    code, folder = run_export(ws, tmp_path)
    assert code == 2 and folder is None
    assert "identical to a held strategy" in capsys.readouterr().err


def test_near_duplicate_candidate_is_a_caveat(tmp_path):
    ws = workspace(tmp_path)
    base = synthetic_returns(22, DAYS, 0.0002, 0.004)
    vals = [v + 1e-4 * ((i % 3) - 1) for i, v in enumerate(base)]
    ws.rewrite_series("cand", ws.dates, vals)
    code, folder = run_export(ws, tmp_path)
    assert code == 0
    assert "candidate_near_identical_to:div" in fragment_of(folder)["spa_export"]["caveats"]


@pytest.mark.parametrize("fixed,expect", [(None, False), (False, False), (True, True)])
def test_stress_window_provenance_is_carried(tmp_path, fixed, expect):
    code, folder = run_export(stress_ws(tmp_path, fixed), tmp_path)
    assert code == 0
    meta = fragment_of(folder)["spa_export"]
    hint = meta["claim_provenance_hint"]["stress_windows"]
    assert hint["fixed_before_testing"] is expect
    assert ("stress_windows_not_predeclared" in meta["caveats"]) is (not expect)


def test_stress_labels_are_redacted(tmp_path):
    code, folder = run_export(stress_ws(tmp_path, True), tmp_path)
    assert code == 0
    text = (folder / "manifest_fragment.json").read_text(encoding="utf-8")
    assert "someone@example.com" not in text


def test_audit_run_ids_do_not_overwrite_each_other(tmp_path):
    ws = workspace(tmp_path)
    _, one = run_export(ws, tmp_path, "funded", "--audit-run-id", "run-a")
    _, two = run_export(ws, tmp_path, "funded", "--audit-run-id", "run-b")
    assert one != two
    assert one.is_dir() and two.is_dir()


def test_nav_checks(tmp_path):
    ws = workspace(tmp_path)
    model, sims = model_and_sims(ws)
    cases = (
        (lambda n: n.pop(), "length"),
        (lambda n: n.__setitem__(0, 90.0), "declared capital"),
        (lambda n: n.__setitem__(5, float("nan")), "not finite"),
    )
    for mutate, text in cases:
        bad = copy.deepcopy(sims)
        mutate(bad["funded"]["nav"])
        with pytest.raises(XA.ExportError) as err:
            XA.build_export(model, bad, "funded")
        assert text in err.value.detail


def test_candidate_version_that_redaction_would_change_is_refused(tmp_path, capsys):
    ws = workspace(tmp_path)
    ws.strategy("cand")["version"] = "dev@example.com"
    ws.save()
    code, folder = run_export(ws, tmp_path)
    err = capsys.readouterr()
    assert code == 2 and folder is None
    assert "candidate_version_masked" in err.err
    assert "example.com" not in err.err + err.out


def test_ordinary_candidate_version_is_unchanged(tmp_path):
    ws = workspace(tmp_path)
    ws.strategy("cand")["version"] = "1.0.0"
    ws.save()
    code, folder = run_export(ws, tmp_path)
    assert code == 0
    assert fragment_of(folder)["spa_export"]["candidate"]["version"] == "1.0.0"
