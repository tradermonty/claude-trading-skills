"""External review of PR 1087, part 2: results and reporting (R02, R03, R06, R08, R09, R11, R12).

| Item | Design choice | Tests |
|---|---|---|
| R02 offsetting risk | undefined below a round-off floor; tolerance at the 50% boundary | test_r02_* |
| R03 duplicate stress ids | reject; the summary names the counterpart | test_r03_* |
| R06 no-trade control | cash alternative degenerates to a no-trade; hold control for non-base parents | test_r06_* |
| R08 limits | unknown keys rejected; breach, within and not evaluated stay apart | test_r08_* |
| R09 selection | base uses the shared validator; a child of hindsight weights is diagnostic | test_r09_* |
| R11 redaction | every user text slot masked at output; stress ids use the strict ID grammar | test_r11_* |
| R12 tolerances | configured tolerances reach every decision and stay exact in the report | test_r12_* |
| nits | weight renormalization is disclosed; pair class versus scenario class is documented | test_nit_* |
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import spa_engine as E
import spa_fixtures as F
import spa_manifest as M
import spa_metrics as MT
import spa_report as R
import spa_risk as K

SKILL = Path(__file__).resolve().parents[2]


def load(ws):
    ws.save()
    return M.load(str(ws.path))


def analysis(ws):
    model, errors = load(ws)
    assert not errors, errors
    return R.build_analysis(model)


def errors_of(ws):
    model, errors = load(ws)
    assert model is None
    return errors


def row(an, sid):
    return next(r for r in an.report["scenarios"] if r["id"] == sid)


# ---------------------------------------------------------------------------
# R02 risk contributions
# ---------------------------------------------------------------------------


def offsetting(extra=None):
    return {
        "returns": {"a": [0.007, -0.007, 0.014, -0.014, 0], "b": [-0.003, 0.003, -0.006, 0.006, 0]},
        "weights": {"a": 0.3, "b": 0.7},
        "extra": extra,
    }


def test_r02_exact_cancellation_leaves_the_risk_share_undefined(tmp_path):
    spec = offsetting({"risk_limits": {"max_risk_share": 0.8}})
    ws = F.make_workspace(
        tmp_path,
        spec["returns"],
        spec["weights"],
        rebalance={"policy": "daily"},
        extra=spec["extra"],
    )
    an = analysis(ws)
    base = row(an, "base")
    assert base["risk"]["target"]["rc_pct"] is None
    assert base["risk"]["target"]["undefined_reason"] == "zero_portfolio_volatility"
    assert base["risk"]["flag"] == {"flag": False, "sleeve_index": None, "reason": "risk_undefined"}
    check = base["limit_checks"][0]
    assert (check["status"], check["breach"], check["reason"]) == (
        "not_evaluated",
        None,
        "zero_portfolio_volatility",
    )
    assert all(f["code"] != "capital_balanced_risk_concentrated" for f in an.report["findings"])
    assert all(f["code"] != "risk_limit_breach" for f in an.report["findings"])


def test_r02_the_roundoff_floor_scales_with_the_covariance_terms():
    cov = [[1e-4, 0.0], [0.0, 1e-4]]
    floor = K.roundoff_floor([0.5, 0.5], cov)
    assert floor == pytest.approx(K.ROUNDOFF_FACTOR * K.EPS * 0.5e-4)
    assert K.roundoff_floor([0.5, 0.5], [[1e-8, 0.0], [0.0, 1e-8]]) < floor / 1e3


def test_r02_genuinely_small_risk_is_not_zeroed():
    # Two sleeves that cancel to within 0.1%: the residual is tiny but far above round-off.
    a = [0.01, -0.01, 0.02, -0.02, 0.005, -0.005]
    b = [-x * 0.999 for x in a]
    cov = K.covariance([a, b])
    out = K.risk_contributions([0.5, 0.5], cov, [0.0, 0.0], [a, b])
    assert out["rc_pct"] is not None and out["undefined_reason"] is None
    assert sum(out["rc_pct"]) == pytest.approx(1.0)
    # The same shape at a hundred-millionth of the size is just as defined: nothing is absolute.
    s = 1e-8
    a2, b2 = [x * s for x in a], [x * s for x in b]
    out2 = K.risk_contributions([0.5, 0.5], K.covariance([a2, b2]), [0.0, 0.0], [a2, b2])
    assert out2["rc_pct"] == pytest.approx(out["rc_pct"])


def test_r02_the_combined_return_variance_is_a_second_opinion():
    a = [0.007, -0.007, 0.014, -0.014, 0]
    b = [-0.003, 0.003, -0.006, 0.006, 0]
    cov = K.covariance([a, b])
    out = K.risk_contributions([0.3, 0.7], cov, [0.0, 0.0], [a, b])
    assert out["rc_pct"] is None
    assert K._combined_variance([0.3, 0.7], [a, b]) < 1e-30


def test_r02_the_fifty_percent_boundary_has_a_roundoff_tolerance():
    assert (
        K.concentration_flag([0.5, 0.5], [0.5000000000000001, 0.4999999999999999], 0.2)["flag"]
        is False
    )
    assert K.concentration_flag([0.5, 0.5], [0.5001, 0.4999], 0.2)["flag"] is True
    # The weight gap boundary is inclusive: 0.5 against 0.3 is a gap of 0.2 up to round-off.
    assert K.concentration_flag([0.3, 0.7], [0.5, 0.5], 0.2)["flag"] is True


def test_r02_a_half_and_half_book_is_not_a_concentration(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.01, -0.01, 0.01, -0.01, 0], "b": [0.015, -0.005, 0.015, 0.005, -0.005]},
        {"a": 0.5, "b": 0.5},
        rebalance={"policy": "daily"},
    )
    risk = row(analysis(ws), "base")["risk"]
    assert risk["flag"]["flag"] is False and risk["flag"]["reason"] is None


# ---------------------------------------------------------------------------
# R03 stress windows
# ---------------------------------------------------------------------------


def stress_ws(path, ids):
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


def test_r03_duplicate_stress_id_is_rejected_with_the_field_path(tmp_path):
    errors = errors_of(stress_ws(tmp_path, ["crisis", "crisis"]))
    assert [(e["code"], e["path"], e["detail"]) for e in errors] == [
        ("duplicate_id", "stress_windows[1].id", "crisis")
    ]


def test_r03_the_summary_names_the_comparison_counterpart(tmp_path):
    an = analysis(stress_ws(tmp_path, ["first", "second"]))
    line = an.report["summary"]["crisis_and_drag"][0]["text"]
    assert line.startswith("funded vs cash alternative (alt-cash-funded): crisis difference")
    assert "first -4.9 pp, second +5.1 pp" in line


def test_r03_a_candidate_without_a_cash_comparison_names_the_base(tmp_path):
    # A user alternative is not a funded candidate, so it has no cash alternative.
    ws = stress_ws(tmp_path, ["first", "second"])
    ws.manifest["scenarios"].append(
        {
            "id": "alt",
            "label": "x",
            "kind": "user_alternative",
            "parent": "base",
            "selection": "predeclared",
            "moves": [{"from": "equity", "to": "cand", "weight": 0.2}],
            "candidate": "cand",
        }
    )
    an = analysis(ws)
    texts = {x["scenario_id"]: x["text"] for x in an.report["summary"]["crisis_and_drag"]}
    assert texts["alt"].startswith("alt vs base (base): ")


@pytest.mark.parametrize("bad", ["Crisis", "crisis_1", "x@example.org", "", "a" * 41])
def test_r03_stress_ids_use_the_strict_id_grammar(tmp_path, bad):
    errors = errors_of(stress_ws(tmp_path, [bad]))
    assert errors[0]["path"] == "stress_windows[0].id"
    assert errors[0]["code"] == "field_invalid:stress_windows[0].id"


# ---------------------------------------------------------------------------
# R06 no-trade control
# ---------------------------------------------------------------------------


def child_workspace(tmp_path, moves, parent="funded"):
    ws = F.issue_workspace(tmp_path, count=10)
    for sid in ("equity", "div", "cand"):
        ws.rewrite_series(sid, ws.dates, [0.0] * 10)
    ws.manifest["costs"]["incremental_turnover_bps"]["default"] = 100
    ws.manifest["scenarios"].append(F.funded("child", "cand", moves, parent=parent))
    return ws


def test_r06_cash_funded_child_gets_a_zero_cost_no_trade_control(tmp_path):
    an = analysis(child_workspace(tmp_path, [{"from": "cash", "to": "cand", "weight": 0.1}]))
    child, parent = row(an, "child"), row(an, "funded")
    ctl = row(an, "alt-cash-child")
    assert ctl["no_trade"] is True and ctl["kind"] == "cash_alternative" and ctl["moves"] == []
    assert ctl["weights"] == parent["weights"] and ctl["parent"] == "funded"
    assert ctl["metrics"]["total_costs"] == 0
    cash = child["comparisons"]["cash_alternative"]
    assert cash["scenario_id"] == "alt-cash-child"
    assert cash["differences"]["total_return"]["change"] == pytest.approx(-0.1)
    # The difference to the parent is a separate comparison that includes the parent's own cost.
    assert child["comparisons"]["parent"]["scenario_id"] == "funded"
    assert child["comparisons"]["parent"]["differences"]["total_return"]["change"] == pytest.approx(
        0.1
    )
    assert any(n["code"] == "control_is_no_trade" for n in an.report["notes"])


def test_r06_a_child_of_a_non_base_parent_also_gets_a_hold_control(tmp_path):
    an = analysis(child_workspace(tmp_path, [{"from": "equity", "to": "cand", "weight": 0.1}]))
    child = row(an, "child")
    hold = row(an, "hold-funded")
    assert hold["kind"] == "no_trade_control" and hold["no_trade"] is True
    assert hold["weights"] == row(an, "funded")["weights"] and hold["moves"] == []
    assert hold["metrics"]["total_costs"] == 0
    assert child["comparisons"]["no_trade"]["scenario_id"] == "hold-funded"
    # The cash alternative sells equity into cash, so it pays for that trade; the hold does not.
    assert row(an, "alt-cash-child")["metrics"]["total_costs"] > 0
    assert row(an, "alt-cash-child")["no_trade"] is False


def test_r06_the_base_is_the_no_trade_control_for_its_children(tmp_path):
    an = analysis(F.issue_workspace(tmp_path, count=10))
    assert row(an, "funded")["comparisons"]["base"]["scenario_id"] == "base"
    assert "no_trade" not in row(an, "funded")["comparisons"]
    assert all(r["kind"] != "no_trade_control" for r in an.report["scenarios"])
    assert row(an, "base")["metrics"]["total_costs"] == 0


def test_r06_one_hold_control_serves_every_child_of_the_same_parent(tmp_path):
    ws = child_workspace(tmp_path, [{"from": "equity", "to": "cand", "weight": 0.1}])
    ws.manifest["scenarios"].append(
        F.funded("child2", "cand", [{"from": "div", "to": "cand", "weight": 0.05}], parent="funded")
    )
    an = analysis(ws)
    holds = [r for r in an.report["scenarios"] if r["kind"] == "no_trade_control"]
    assert [h["id"] for h in holds] == ["hold-funded"]
    assert row(an, "child2")["comparisons"]["no_trade"]["scenario_id"] == "hold-funded"


def test_r06_a_passive_source_degenerates_the_passive_alternative(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.01] * 6, "c": [0.0] * 6, "spy": [0.005] * 6},
        {"a": 0.5, "c": 0.0, "spy": 0.4, "cash": 0.1},
        roles={"spy": "passive_control"},
        passive={"strategy_id": "spy"},
        cash={"mode": "declared_zero", "note": "zero"},
        scenarios=[F.funded("f", "c", [{"from": "spy", "to": "c", "weight": 0.1}])],
    )
    an = analysis(ws)
    ctl = row(an, "alt-passive-f")
    assert ctl["no_trade"] is True and ctl["weights"] == row(an, "base")["weights"]
    assert row(an, "f")["comparisons"]["passive_alternative"]["scenario_id"] == "alt-passive-f"


def test_r06_a_funded_user_scenario_that_is_hindsight_keeps_its_controls_diagnostic(tmp_path):
    ws = child_workspace(tmp_path, [{"from": "cash", "to": "cand", "weight": 0.1}])
    ws.manifest["scenarios"][-1]["selection"] = "chosen_after_outcomes"
    an = analysis(ws)
    assert row(an, "alt-cash-child")["diagnostic"] is True


# ---------------------------------------------------------------------------
# R08 risk limits
# ---------------------------------------------------------------------------


def limits_ws(tmp_path, returns, weights, limits):
    return F.make_workspace(
        tmp_path, returns, weights, rebalance={"policy": "daily"}, extra={"risk_limits": limits}
    )


def test_r08_unknown_limit_names_are_rejected_with_the_field_path(tmp_path):
    ws = limits_ws(
        tmp_path, {"a": [-0.1] * 5}, {"a": 1}, {"max_draw_down": 0.05, "max_single_weight": 0.8}
    )
    errors = errors_of(ws)
    assert [(e["code"], e["path"]) for e in errors] == [
        ("field_invalid:risk_limits.max_draw_down", "risk_limits.max_draw_down")
    ]
    assert "unknown limit" in errors[0]["detail"]


def test_r08_the_summary_never_says_no_breach_while_a_limit_is_open(tmp_path):
    ws = limits_ws(
        tmp_path,
        {"a": [0.0] * 5, "b": [0.0] * 5},
        {"a": 0.5, "b": 0.5},
        {"max_risk_share": 0.8, "max_single_weight": 0.6, "max_drawdown": 0.1},
    )
    an = analysis(ws)
    text = an.report["summary"]["limit_breaches"][0]["text"]
    assert text == (
        "base: within limit: max_drawdown, max_single_weight / "
        "not evaluated: max_risk_share (zero_portfolio_volatility)"
    )
    assert "no breach" not in text
    codes = [f["code"] for f in an.report["findings"]]
    assert "risk_limit_not_evaluated" in codes and "risk_limit_breach" not in codes
    assert any(
        m
        == "risk limit not evaluated: max_risk_share (1 scenario; reason: zero_portfolio_volatility)"
        for m in an.report["summary"]["missing_evidence"]
    )


def test_r08_breach_within_and_open_limits_are_listed_separately(tmp_path):
    ws = limits_ws(
        tmp_path,
        {"a": [-0.1] * 5, "b": [0.0] * 5},
        {"a": 0.7, "b": 0.3},
        {"max_drawdown": 0.05, "max_single_weight": 0.8, "max_risk_share": 0.9},
    )
    text = analysis(ws).report["summary"]["limit_breaches"][0]["text"]
    assert text.startswith("base: breach: max_drawdown ")
    assert "/ within limit: max_single_weight" in text
    assert "not evaluated" not in text or "max_risk_share" in text


def test_r08_all_limits_within_say_so_plainly(tmp_path):
    ws = limits_ws(
        tmp_path,
        {"a": [0.01, -0.01, 0.02, -0.02, 0.0], "b": [0.0, 0.01, -0.01, 0.0, 0.01]},
        {"a": 0.5, "b": 0.5},
        {"max_drawdown": 0.5, "max_single_weight": 0.6},
    )
    text = analysis(ws).report["summary"]["limit_breaches"][0]["text"]
    assert text == "base: no breach / within limit: max_drawdown, max_single_weight"


def test_r08_no_declared_limit_is_still_stated(tmp_path):
    an = analysis(F.issue_workspace(tmp_path, count=10))
    assert an.report["summary"]["limit_breaches"][0]["text"] == "base: no limits declared"


# ---------------------------------------------------------------------------
# R09 selection
# ---------------------------------------------------------------------------


def test_r09_a_missing_base_selection_is_hindsight_and_diagnostic(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10)
    del ws.manifest["scenarios"][0]["selection"]
    an = analysis(ws)
    base = row(an, "base")
    assert (base["selection_status"], base["diagnostic"]) == ("chosen_after_outcomes", True)
    notes = [n for n in an.report["notes"] if n["code"] == "selection_status_defaulted"]
    assert notes and notes[0]["detail"].startswith("scenarios[0] has no selection")


def test_r09_an_invalid_base_selection_is_rejected(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10)
    ws.manifest["scenarios"][0]["selection"] = "posthoc"
    errors = errors_of(ws)
    assert errors[0]["code"] == "field_invalid:scenarios[0].selection"


def test_r09_everything_built_on_hindsight_weights_is_diagnostic(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10)
    ws.manifest["scenarios"][1]["selection"] = "chosen_after_outcomes"
    ws.manifest["scenarios"].append(
        F.funded("child", "cand", [{"from": "div", "to": "cand", "weight": 0.1}], parent="funded")
    )
    ws.manifest["grids"] = [
        {
            "id": "g",
            "parent": "funded",
            "to": "cand",
            "from": ["div"],
            "split": "equal",
            "amounts": [0.05],
            "selection": "predeclared",
        }
    ]
    an = analysis(ws)
    child = row(an, "child")
    assert child["declared_selection"] == "predeclared"
    assert (child["selection_status"], child["diagnostic"]) == ("chosen_after_outcomes", True)
    assert child["selection_inherited_from"] == "funded"
    assert row(an, "g-g-1")["selection_inherited_from"] == "funded"
    assert row(an, "g-g-1")["diagnostic"] is True
    assert row(an, "alt-cash-child")["diagnostic"] is True
    ids = an.report["summary"]["scenario_ids"]
    assert "child" not in ids and "g-g-1" not in ids and "funded" not in ids
    assert any(n["code"] == "selection_inherited_hindsight" for n in an.report["notes"])
    assert "child" in an.report["findings"][0]["scenario_ids"]


def test_r09_predeclared_descendants_of_predeclared_parents_stay_primary(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10)
    ws.manifest["scenarios"].append(
        F.funded("child", "cand", [{"from": "div", "to": "cand", "weight": 0.1}], parent="funded")
    )
    an = analysis(ws)
    assert row(an, "child")["selection_inherited_from"] is None
    assert "child" in an.report["summary"]["scenario_ids"]


def test_r09_a_hindsight_base_makes_the_leave_one_out_controls_diagnostic(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10)
    del ws.manifest["scenarios"][0]["selection"]
    ws.manifest["leave_one_out"] = {"funding_rule": "to_cash", "selection": "predeclared"}
    an = analysis(ws)
    assert row(an, "loo-equity")["diagnostic"] is True


# ---------------------------------------------------------------------------
# R11 redaction
# ---------------------------------------------------------------------------

MARK = "leak-me@example.org"
TOKEN = "token=FictionalMarkerXYZ"


def leaky_workspace(tmp_path):
    ws = F.issue_workspace(tmp_path, count=20)
    ws.manifest["analysis_id"] = "secret:zzz999"
    ws.manifest["alignment"] = {
        "mode": "common_window",
        "requested_by_user": True,
        "reason": "reason " + TOKEN,
    }
    ws.manifest["unknown_" + MARK] = 1
    ws.manifest["cash"]["note"] = "cash note " + MARK
    ws.manifest["calendar"]["explained_gaps"] = [{"date": "2023-01-02", "reason": "gap " + MARK}]
    ws.manifest["stress_windows"] = [
        {
            "id": "shock",
            "label": "label " + MARK,
            "start": str(ws.dates[3]),
            "end": str(ws.dates[9]),
        }
    ]
    ws.manifest["selection"] = {
        "selected_scenario_id": "funded",
        "selection_rule": "rule " + MARK,
        "rationale": "why " + TOKEN,
    }
    ws.manifest["provenance"] = {"scenarios": {"fixed_before_outcomes": True, "note": MARK}}
    ws.manifest["scenarios"][1]["label"] = "scenario " + MARK
    ws.manifest["scenarios"][1]["rationale"] = "because " + TOKEN
    for s in ws.manifest["strategies"]:
        s["name"] = "name " + MARK
        s["version"] = MARK
        s["run_id"] = "run." + MARK.split("@")[0]
        s["provenance"]["producer"] = "producer " + MARK
    ws.manifest["strategies"][0]["run_id"] = "token:abcdef"
    for sid, name in (("equity", "e.csv"), ("div", "d.csv"), ("cand", "c.csv")):
        p = ws.root / name
        p.write_text(f"instrument_id,weight,sector\nAAA,1,Sector {MARK} {sid}\n", encoding="utf-8")
        ws.manifest["holdings"].append(
            {
                "strategy_id": sid,
                "as_of": ws.manifest["window"]["start"],
                "path": name,
                "sha256": F.sha256_file(p),
            }
        )
    ws.manifest["sector_exposures"] = [
        {"strategy_id": "cand", "as_of": "2023-01-01", "exposures": {MARK + "-s": 0.5}}
    ]
    return ws


def test_r11_every_free_text_slot_is_masked_in_every_output_file(tmp_path):
    ws = leaky_workspace(tmp_path)
    model, errors = load(ws)
    assert not errors, errors
    an = R.build_analysis(model)
    for name, data in an.files.items():
        text = data.decode("utf-8")
        assert "example.org" not in text, name
        assert "FictionalMarkerXYZ" not in text, name
        assert "abcdef" not in text, name
        assert "zzz999" not in text, name


def test_r11_masked_identifiers_stay_distinct_and_traceable(tmp_path):
    an = analysis(leaky_workspace(tmp_path))
    rep = an.report
    assert rep["analysis_id"].startswith("[REDACTED]~")
    assert rep["strategies"][0]["version"].startswith("[REDACTED]~")
    assert rep["strategies"][0]["run_id"].startswith("[REDACTED]~")
    sectors = row(an, "funded")["holdings_concentration"]["sectors"]
    assert len(sectors) == 3 and all(
        k.startswith("Sector [REDACTED]") and k[-2] == "~" for k in sectors
    )
    assert any(
        n["code"] == "unknown_top_level_key" and "example.org" not in n["detail"]
        for n in rep["notes"]
    )


def test_r11_masking_never_touches_numbers_ids_or_hashes(tmp_path):
    clean = analysis(F.issue_workspace(tmp_path / "clean", count=20))
    dirty_ws = F.issue_workspace(tmp_path / "dirty", count=20)
    dirty_ws.manifest["strategies"][0]["version"] = MARK
    dirty_ws.manifest["scenarios"][1]["label"] = "scenario " + MARK
    dirty = analysis(dirty_ws)
    for sid in ("base", "funded", "alt-cash-funded"):
        assert row(dirty, sid)["metrics"] == row(clean, sid)["metrics"]
        assert row(dirty, sid)["weights"] == row(clean, sid)["weights"]
    assert [r["id"] for r in dirty.report["scenarios"]] == [
        r["id"] for r in clean.report["scenarios"]
    ]
    assert dirty.report["manifest_sha256"] == dirty.model.manifest_sha256
    assert dirty.files["scenarios/funded_nav.csv"] == clean.files["scenarios/funded_nav.csv"]


def test_r11_identifiers_keep_their_digits_but_lose_credentials():
    import spa_redact as RD

    ph = RD.Placeholders()
    assert RD.clean_identifier("build-20240115123456", ph) == "build-20240115123456"
    assert RD.clean_identifier("v1.2.3", ph) == "v1.2.3"
    masked = RD.clean_identifier("me@example.org", ph)
    assert masked == "[REDACTED]~1"
    assert RD.clean_identifier("me@example.org", ph) == masked  # same value, same placeholder
    assert RD.clean_identifier("you@example.org", ph) == "[REDACTED]~2"
    assert RD.clean_identifier(None, ph) is None
    assert RD.clean_key("Tech", ph) == "Tech"
    assert RD.clean_key("a@b.org", ph) == "[REDACTED]~3"


# ---------------------------------------------------------------------------
# R12 tolerances
# ---------------------------------------------------------------------------


def test_r12_tie_abs_is_a_required_argument_of_every_decision():
    assert MT.signed_difference("total_return", 0.0, 5e-7, 1e-6)["tie"] is True
    assert MT.signed_difference("total_return", 0.0, 5e-7, 1e-12)["tie"] is False
    with pytest.raises(TypeError):
        MT.signed_difference("total_return", 0.0, 5e-7)
    sets = MT.difference_set({"total_return": 0.0}, {"total_return": 5e-7}, 1e-6)
    assert sets["total_return"]["tie"] is True and sets["total_return"]["label"].endswith(
        "no change"
    )


def test_r12_identical_abs_decides_the_pair_class(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.01, -0.01, 0.02, -0.02], "b": [0.01, -0.01 + 1e-7, 0.02, -0.02]},
        {"a": 0.5, "b": 0.5},
        extra={"tolerances": {"identical_abs": 1e-6}},
    )
    assert analysis(ws).report["redundancy"]["returns"]["pairs"][0]["class"] == "identical"
    ws2 = F.make_workspace(
        tmp_path / "strict",
        {"a": [0.01, -0.01, 0.02, -0.02], "b": [0.01, -0.01 + 1e-7, 0.02, -0.02]},
        {"a": 0.5, "b": 0.5},
    )
    assert analysis(ws2).report["redundancy"]["returns"]["pairs"][0]["class"] != "identical"


def test_r12_configured_tolerances_and_limits_are_not_rounded_in_the_report(tmp_path):
    tol = {"tie_abs": 3e-7, "identical_abs": 1.5e-9, "reconciliation_rel": 2.5e-11}
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.01, -0.01, 0.02, -0.02], "b": [0.0, 0.01, -0.01, 0.0]},
        {"a": 0.5, "b": 0.5},
        extra={"tolerances": tol, "risk_limits": {"max_drawdown": 0.123456789012345}},
        costs={
            "incremental_turnover_bps": {"default": 1e-11, "by_strategy": {}},
            "turnover_convention": "sum_abs_traded_notional",
            "initial_funding": "from_parent",
            "internal_strategy_costs": "included_in_net_returns",
        },
    )
    assumptions = analysis(ws).report["assumptions"]
    for key, value in tol.items():
        assert assumptions["tolerances"][key] == value
    assert assumptions["risk_limits"]["max_drawdown"] == 0.123456789012345
    assert assumptions["costs"]["incremental_turnover_bps"]["default"] == 1e-11
    assert assumptions["reconciliation"]["relative_tolerance"] == 2.5e-11
    assert assumptions["reconciliation"]["weight_total_tolerance"] == E.WEIGHT_TOL


def test_r12_the_reconciliation_tolerance_reaches_every_engine_check(tmp_path, monkeypatch):
    seen = []
    real_rec, real_id3 = E.assert_reconciled, E.assert_identity_three

    def rec(sleeves, nav, weights, rel_tol, t):
        seen.append(rel_tol)
        return real_rec(sleeves, nav, weights, rel_tol, t)

    def id3(nav_pre, prev_nav, prev_weights, rets, t, rel_tol, **kwargs):
        seen.append(rel_tol)
        return real_id3(nav_pre, prev_nav, prev_weights, rets, t, rel_tol, **kwargs)

    monkeypatch.setattr(E, "assert_reconciled", rec)
    monkeypatch.setattr(E, "assert_identity_three", id3)
    ws = F.issue_workspace(
        tmp_path,
        count=12,
        rebalance={"policy": "daily"},
        extra={"tolerances": {"reconciliation_rel": 3e-10}},
    )
    analysis(ws)
    assert seen and set(seen) == {3e-10}


def test_r12_a_tight_reconciliation_tolerance_makes_the_check_fire():
    with pytest.raises(E.ReconciliationError):
        E.assert_identity_three(100.0 + 1e-6, 100.0, [1.0], [0.0], 1, 1e-12)
    E.assert_identity_three(100.0 + 1e-6, 100.0, [1.0], [0.0], 1, 1e-6)


def test_r12_the_default_tolerances_survive_with_full_precision(tmp_path):
    tol = analysis(F.issue_workspace(tmp_path, count=10)).report["assumptions"]["tolerances"]
    assert tol["tie_abs"] == 1e-12 and tol["identical_abs"] == 1e-12
    assert tol["reconciliation_rel"] == 1e-9 and tol["weight_sum_tolerance"] == 1e-9


def test_r12_a_wider_tie_changes_the_decision_in_the_report(tmp_path):
    def build(path, tie):
        ws = F.issue_workspace(path, count=5, extra={"tolerances": {"tie_abs": tie}})
        for sid in ("equity", "div", "cand"):
            ws.rewrite_series(sid, ws.dates, [0] * 4 + [1e-6 if sid == "cand" else 0])
        diff = row(analysis(ws), "funded")["comparisons"]["cash_alternative"]["differences"]
        return diff["total_return"]

    assert build(tmp_path / "wide", 1e-6)["tie"] is True
    assert build(tmp_path / "tight", 1e-12)["tie"] is False


# ---------------------------------------------------------------------------
# Nits
# ---------------------------------------------------------------------------


def test_nit_weight_renormalization_is_disclosed(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10)
    ws.manifest["scenarios"][0]["weights"]["cash"] = 0.1 + 5e-10
    an = analysis(ws)
    block = an.report["assumptions"]["weight_renormalization"]
    assert block["tolerance"] == 1e-9
    assert [r["scenario_id"] for r in block["rescaled"]] == ["base"]
    assert block["rescaled"][0]["declared_total"] == pytest.approx(1.0 + 5e-10, abs=1e-15)
    assert sum(row(an, "base")["weights"].values()) == pytest.approx(1.0, abs=1e-15)


def test_nit_exact_weights_report_no_renormalization(tmp_path):
    an = analysis(F.issue_workspace(tmp_path, count=10))
    assert an.report["assumptions"]["weight_renormalization"]["rescaled"] == []


def test_nit_pair_class_and_scenario_class_are_documented_apart():
    doc = (SKILL / "references" / "report-schema.md").read_text(encoding="utf-8")
    assert "`class` of a returns pair" in doc
    assert "`none`" in doc.split("`class` of a returns pair", 1)[1][:600]
    assert "`class` of a scenario" in doc


def test_cli_end_to_end_reports_open_limits(tmp_path):
    import portfolio_analyzer as CLI

    ws = limits_ws(tmp_path, {"a": [0.0] * 5}, {"a": 1}, {"max_risk_share": 0.8})
    assert (
        CLI.main(["analyze", "--manifest", str(ws.path), "--output-dir", str(tmp_path / "out")])
        == 0
    )
    folder = next((tmp_path / "out").iterdir())
    md = (folder / "analysis.md").read_text(encoding="utf-8")
    assert "not evaluated: max_risk_share" in md and "no breach" not in md
    data = json.loads((folder / "analysis.json").read_text(encoding="utf-8"))
    assert data["scenarios"][0]["limit_checks"][0]["reason"] == "zero_portfolio_volatility"
    assert M is not None
