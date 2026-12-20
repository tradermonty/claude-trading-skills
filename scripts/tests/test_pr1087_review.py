"""Regression proposals for tradermonty/claude-trading-skills PR #1087, head 990c5ef7.

From a checkout root: python -m pytest -c /dev/null -q test_pr1087_review.py
Only temporary synthetic fixtures are created. No account or market data is needed.
"""

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

for root in (Path.cwd(), *Path(__file__).resolve().parents):
    scripts = root / "skills" / "strategy-portfolio-analyzer" / "scripts"
    if (scripts / "tests" / "spa_fixtures.py").is_file():
        sys.path[:0] = [str(scripts / "tests"), str(scripts)]
        break
else:
    raise RuntimeError("Run from the repository root.")

import spa_fixtures as F
import spa_manifest as M
import spa_report as R


def load(ws):
    ws.save()
    return M.load(str(ws.path))


def analysis(ws):
    model, errors = load(ws)
    assert not errors, errors
    return R.build_analysis(model)


def scenario(an, name="base"):
    return next(row for row in an.report["scenarios"] if row["id"] == name)


def reject(ws, field):
    model, errors = load(ws)
    assert model is None and errors, "Invalid input was accepted"
    assert any(field in error["path"] for error in errors), errors


def cli(ws, action):
    ws.save()
    cmd = [
        sys.executable,
        str(scripts / "portfolio_analyzer.py"),
        action,
        "--manifest",
        str(ws.path),
    ]
    if action == "analyze":
        cmd += ["--output-dir", str(ws.root / "out")]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=15)


def nav_csv_case(path, middle):
    ws = F.make_workspace(
        path, {"a": [0, 0], "b": [0, 0]}, {"a": 0.5, "b": 0.5}, rebalance={"policy": "daily"}
    )
    ws.strategy("a")["value_column"] = "nav"
    (path / "series/a.csv").write_text(
        "date,nav\n2024-01-01,990.00\n2024-01-02," + middle + "\n2024-01-03,995.00\n",
        encoding="utf-8",
    )
    ws.rehash("a")
    return ws


def test_r01_unquoted_thousands_grouping_is_an_extra_field(tmp_path):
    ws = nav_csv_case(tmp_path, "1,000.00")
    val, run = cli(ws, "validate"), cli(ws, "analyze")
    assert (val.returncode, run.returncode) == (2, 2), (val.stdout, run.stdout)
    assert not (tmp_path / "out").exists() or not list((tmp_path / "out").rglob("analysis.json"))


def test_r02_exactly_offsetting_returns_cannot_breach_a_risk_share_limit(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.007, -0.007, 0.014, -0.014, 0], "b": [-0.003, 0.003, -0.006, 0.006, 0]},
        {"a": 0.3, "b": 0.7},
        rebalance={"policy": "daily"},
        extra={"risk_limits": {"max_risk_share": 0.8}},
    )
    an = analysis(ws)
    assert an.sims["base"]["nav"] == pytest.approx([100] * 6)
    row = scenario(an)
    assert row["metrics"]["volatility"] == pytest.approx(0)
    assert row["risk"]["target"]["rc_pct"] is None, row["risk"]
    assert row["limit_checks"][0]["status"] == "not_evaluated"
    assert not row["risk"]["flag"]["flag"]


def test_r02_roundoff_at_half_does_not_mean_risk_concentration(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.01, -0.01, 0.01, -0.01, 0], "b": [0.015, -0.005, 0.015, 0.005, -0.005]},
        {"a": 0.5, "b": 0.5},
        rebalance={"policy": "daily"},
    )
    risk = scenario(analysis(ws))["risk"]
    assert risk["target"]["rc_pct"] == pytest.approx({"a": 0.5, "b": 0.5})
    assert not risk["flag"]["flag"], risk["flag"]


def stress_case(path, ids):
    ws = F.make_workspace(
        path,
        {"equity": [0] * 15, "cand": [-0.02] * 5 + [0.02] * 5 + [0] * 5},
        {"equity": 1, "cand": 0, "cash": 0},
        cash={"mode": "declared_zero", "note": "zero yield"},
        scenarios=[F.funded("funded", "cand", [{"from": "equity", "to": "cand", "weight": 0.5}])],
        rebalance={"policy": "daily"},
    )
    ws.manifest["stress_windows"] = [
        {
            "id": wid,
            "label": f"Episode {i}",
            "start": str(ws.dates[5 * i]),
            "end": str(ws.dates[5 * i + 4]),
        }
        for i, wid in enumerate(ids)
    ]
    return ws


def test_r03_duplicate_stress_id_must_not_erase_a_loss(tmp_path):
    ws = stress_case(tmp_path, ["crisis", "crisis"])
    model, errors = load(ws)
    if errors:
        assert any("stress_windows" in err["path"] for err in errors)
        return
    an = R.build_analysis(model)
    stress = scenario(an, "funded")["comparisons"]["cash_alternative"]["stress"]
    assert len(stress["crisis_benefit"]) == 2, stress["crisis_benefit"]


@pytest.mark.parametrize("omit", [True, False])
def test_r04_missing_destination_must_not_silently_drop_the_candidate(tmp_path, omit):
    ws = F.issue_workspace(tmp_path)
    move = ws.manifest["scenarios"][1]["moves"][0]
    if omit:
        del move["to"]
    else:
        move["to"] = None
    reject(ws, "scenarios[1].moves")


def calendar_case(path):
    return F.make_workspace(
        path,
        {"a": [0.10, -0.10, 0], "b": [0, 0, 0]},
        {"a": 0.5, "b": 0.5},
        first=date(2024, 1, 30),
        rebalance={"policy": "calendar", "frequency": "month_end"},
    )


def test_r05_existing_month_end_row_cannot_trigger_two_rebalances(tmp_path):
    ws = calendar_case(tmp_path)
    ws.manifest["calendar"]["explained_gaps"] = [
        {"date": "2024-01-31", "reason": "Stale declaration"}
    ]
    model, errors = load(ws)
    if errors:
        assert any("calendar" in e["path"] or "strategies" in e["path"] for e in errors)
        return
    an = R.build_analysis(model)
    assert an.report["assumptions"]["rebalance_return_indices"] == [2]
    assert an.sims["base"]["nav"][-1] == pytest.approx(99.50)


def test_r06_cash_funded_child_needs_a_matched_no_trade_control(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10)
    for sid in ("equity", "div", "cand"):
        ws.rewrite_series(sid, ws.dates, [0.0] * 10)
    ws.manifest["costs"]["incremental_turnover_bps"]["default"] = 100
    ws.manifest["scenarios"].append(
        F.funded("child", "cand", [{"from": "cash", "to": "cand", "weight": 0.1}], parent="funded")
    )
    an = analysis(ws)
    row = scenario(an, "child")
    assert row["metrics"]["total_return"] == pytest.approx(-0.001)
    assert "cash_alternative" in row["comparisons"], list(row["comparisons"])
    comp = row["comparisons"]["cash_alternative"]
    assert scenario(an, comp["scenario_id"])["metrics"]["total_costs"] == pytest.approx(0)
    assert comp["differences"]["total_return"]["change"] == pytest.approx(-0.1)


def add_holdings(ws, sid, filename, body):
    p = ws.root / filename
    p.write_text("instrument_id,weight,sector\n" + body, encoding="utf-8")
    ws.manifest["holdings"].append(
        {
            "strategy_id": sid,
            "as_of": ws.manifest["window"]["start"],
            "path": p.name,
            "sha256": F.sha256_file(p),
        }
    )


def holding_case(path, candidate):
    ws = F.issue_workspace(path, count=10)
    add_holdings(ws, "equity", "e.csv", "AAA,1,Tech\n")
    add_holdings(ws, "div", "d.csv", "BBB,1,Finance\n")
    add_holdings(ws, "cand", "c.csv", candidate)
    return ws


def test_r07_empty_snapshot_is_not_evidence_of_zero_overlap(tmp_path):
    ws = holding_case(tmp_path, "")
    model, errors = load(ws)
    if errors:
        assert any("holdings" in e["path"] for e in errors)
        return
    an = R.build_analysis(model)
    holdings = an.report["redundancy"]["holdings"]
    assert holdings["overlap_matrix"]["cand"]["equity"] == "unknown"
    assert scenario(an, "funded")["holdings_concentration"]["lower_bound"]


def test_r07_partial_snapshot_must_qualify_concentration(tmp_path):
    ws = holding_case(tmp_path, "AAA,0.15,Tech\n")
    an = analysis(ws)
    assert an.report["redundancy"]["holdings"]["snapshots"]["cand"]["partial"]
    assert scenario(an, "funded")["holdings_concentration"]["lower_bound"]


def test_r07_ambiguous_snapshot_order_must_not_change_overlap(tmp_path):
    ws = holding_case(tmp_path, "AAA,1,Tech\n")
    add_holdings(ws, "cand", "alternate.csv", "BBB,1,Finance\n")
    vals = []
    for _ in range(2):
        model, errors = load(ws)
        if errors:
            assert any("holdings" in e["path"] for e in errors)
            return
        h = R.build_analysis(model).report["redundancy"]["holdings"]
        vals.append(h["overlap_matrix"]["cand"]["equity"])
        ws.manifest["holdings"].reverse()
    assert vals[0] == vals[1], vals


def test_r08_not_evaluated_limit_is_not_a_pass(tmp_path):
    ws = F.make_workspace(
        tmp_path, {"a": [0] * 5}, {"a": 1}, extra={"risk_limits": {"max_risk_share": 0.8}}
    )
    an = analysis(ws)
    assert scenario(an)["limit_checks"][0]["status"] == "not_evaluated"
    text = an.report["summary"]["limit_breaches"][0]["text"].lower()
    assert "no breach" not in text, text


def test_r08_misspelled_limit_cannot_be_ignored(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [-0.1] * 5, "b": [-0.1] * 5},
        {"a": 0.3, "b": 0.7},
        extra={"risk_limits": {"max_draw_down": 0.05, "max_single_weight": 0.8}},
    )
    reject(ws, "risk_limits")


def test_r09_missing_selection_is_never_promoted_to_predeclared(tmp_path):
    ws = F.issue_workspace(tmp_path)
    del ws.manifest["scenarios"][0]["selection"]
    row = scenario(analysis(ws))
    assert row["diagnostic"] and row["selection_status"] == "chosen_after_outcomes"


def test_r09_invalid_base_selection_is_rejected(tmp_path):
    ws = F.issue_workspace(tmp_path)
    ws.manifest["scenarios"][0]["selection"] = "posthoc"
    reject(ws, "scenarios[0]")


def test_r09_descendant_of_hindsight_weights_is_not_primary_evidence(tmp_path):
    ws = F.issue_workspace(tmp_path)
    ws.manifest["scenarios"][1]["selection"] = "chosen_after_outcomes"
    ws.manifest["scenarios"].append(
        F.funded("child", "cand", [{"from": "div", "to": "cand", "weight": 0.1}], parent="funded")
    )
    model, errors = load(ws)
    if errors:
        assert any("scenarios" in e["path"] for e in errors)
        return
    an = R.build_analysis(model)
    assert "child" not in an.report["summary"]["scenario_ids"]


def test_r10_grid_source_must_not_be_spent_twice(tmp_path):
    ws = F.issue_workspace(tmp_path)
    ws.manifest["grids"] = [
        {
            "id": "twice",
            "parent": "base",
            "to": "cand",
            "from": ["equity", "equity"],
            "amounts": [0.7],
            "split": "equal",
            "selection": "predeclared",
        }
    ]
    reject(ws, "grids")


def test_r10_synthetic_cash_must_not_overwrite_an_existing_series(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.1, -0.1], "cash": [0.02, 0.02]},
        {"a": 0.9, "cash": 0.1},
        roles={"cash": "cash"},
        cash={"mode": "declared_zero", "note": "zero yield"},
    )
    model, errors = load(ws)
    assert model is None and errors


def test_r10_pro_rata_residual_at_zero_tolerance(tmp_path):
    ws = F.issue_workspace(tmp_path)
    ws.manifest["scenarios"] = ws.manifest["scenarios"][:1]
    ws.manifest["scenarios"][0]["weights"] = {"equity": 0.6, "div": 0.3, "cand": 0.1, "cash": 0}
    ws.manifest["tolerances"] = {"weight_sum_tolerance": 0}
    ws.manifest["leave_one_out"] = {"funding_rule": "pro_rata", "selection": "predeclared"}
    p = cli(ws, "analyze")
    assert p.returncode == 0, p.stderr
    data = json.loads((Path(p.stdout.strip()) / "analysis.json").read_text(encoding="utf-8"))
    rows = [r for r in data["scenarios"] if r["kind"] == "leave_one_out"]
    assert len(rows) == 3
    assert all(r["weights"][r["removed"]] == pytest.approx(0) for r in rows)


@pytest.mark.parametrize("field", ["alignment", "stress", "sector", "version"])
def test_r11_synthetic_private_text_absent_from_reports(tmp_path, field):
    marker = "review-only@example.org"
    ws = stress_case(tmp_path, ["shock", "recovery"])
    if field == "alignment":
        marker = "FictionalMarkerXYZ"
        ws.manifest["alignment"] = {
            "mode": "common_window",
            "requested_by_user": True,
            "reason": "test token=" + marker,
        }
    elif field == "stress":
        ws.manifest["stress_windows"][0]["id"] = marker
    elif field == "sector":
        add_holdings(ws, "equity", "holdings.csv", f"AAA,1,{marker}\n")
    else:
        ws.strategy("equity")["version"] = marker
    model, errors = load(ws)
    if errors:
        assert any(e.get("path") for e in errors)
        return
    an = R.build_analysis(model)
    leaked = [f for f in ("analysis.json", "analysis.md") if marker.encode() in an.files[f]]
    assert not leaked, leaked


def test_r12_tie_threshold_affects_the_decision(tmp_path):
    ws = F.issue_workspace(tmp_path, count=5, extra={"tolerances": {"tie_abs": 1e-6}})
    for sid in ("equity", "div", "cand"):
        ws.rewrite_series(sid, ws.dates, [0] * 4 + [1e-6 if sid == "cand" else 0])
    diff = scenario(analysis(ws), "funded")["comparisons"]["cash_alternative"]["differences"][
        "total_return"
    ]
    assert abs(diff["to"] - diff["from"]) < 1e-6
    assert diff["tie"], diff["label"]


def test_r12_default_tolerances_keep_their_precision(tmp_path):
    tol = analysis(F.issue_workspace(tmp_path)).report["assumptions"]["tolerances"]
    assert tol["tie_abs"] == 1e-12 and tol["identical_abs"] == 1e-12, tol


def test_r13_post_cutoff_gap_cannot_break_an_earlier_window(tmp_path):
    ws = F.make_workspace(
        tmp_path, {"a": [0.1, -0.1, 0], "b": [0.02, 0.02, 0.02]}, {"a": 0.9, "b": 0.1}
    )
    before = analysis(ws)
    ws.rewrite_series("a", [*ws.dates, date(2024, 1, 8)], [0.1, -0.1, 0, 0.02])
    after = analysis(ws)
    assert after.model.dates[-1] == date(2024, 1, 4)
    assert after.sims["base"]["nav"] == before.sims["base"]["nav"]


def test_control_plain_decimal(tmp_path):
    assert analysis(nav_csv_case(tmp_path, "1000.00")).sims["base"]["nav"][-1] == pytest.approx(
        100.25378787878788
    )


def test_control_real_month_end(tmp_path):
    an = analysis(calendar_case(tmp_path))
    assert an.report["assumptions"]["rebalance_return_indices"] == [2]
    assert an.sims["base"]["nav"][-1] == pytest.approx(99.5)


def test_control_unique_stress_ids_preserve_both_signs(tmp_path):
    an = analysis(stress_case(tmp_path, ["first", "second"]))
    stress = scenario(an, "funded")["comparisons"]["cash_alternative"]["stress"]
    assert stress["status"] == "verified"
    assert stress["crisis_benefit"] == pytest.approx({"first": 0.99**5 - 1, "second": 1.01**5 - 1})


def test_control_explicit_full_cash_holding_has_zero_overlap(tmp_path):
    an = analysis(holding_case(tmp_path, "CASH,1,\n"))
    assert an.report["redundancy"]["holdings"]["overlap_matrix"]["cand"]["equity"] == 0
    assert not scenario(an, "funded")["holdings_concentration"]["lower_bound"]
