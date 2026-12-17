"""Follow-up review of PR 1087 fixes (P2-1, P2-2, P2-3 and the nits).

| Item | Design choice | Tests |
|---|---|---|
| P2-1 explained gap outside the window | only dates inside the window can be "observed" | test_p21_* |
| P2-2 reconciliation_rel lower bound | at least 1e-14, else exit 2 | test_p22_* |
| P2-3 tie_abs in the stress split | |total excess| <= tie_abs is undefined | test_p23_* |
| nits | reserved hold- prefix, LOO inheritance, one aggregated missing-evidence line | test_nit_* |
"""

from __future__ import annotations

from datetime import date

import portfolio_analyzer as CLI
import pytest
import spa_fixtures as F
import spa_manifest as M
import spa_redundancy as X
import spa_report as R


def load(ws):
    ws.save()
    return M.load(str(ws.path))


def analysis(ws):
    model, errors = load(ws)
    assert not errors, errors
    return R.build_analysis(model)


def row(an, sid):
    return next(r for r in an.report["scenarios"] if r["id"] == sid)


# ---------------------------------------------------------------------------
# P2-1
# ---------------------------------------------------------------------------


def gap_before_window(tmp_path, gap="2024-01-03"):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.01] * 6, "b": [0.0] * 6},
        {"a": 0.5, "b": 0.5},
    )
    a_dates = ws.dates  # 2024-01-02 .. 2024-01-09
    b_dates = [d for d in a_dates if d != date(2024, 1, 3)]
    ws.rewrite_series("b", b_dates, [0.0] * len(b_dates))
    ws.manifest["window"]["start"] = "2024-01-05"
    ws.manifest["calendar"]["explained_gaps"] = [{"date": gap, "reason": "b outage"}]
    return ws


def test_p21_a_gap_before_the_window_start_is_accepted(tmp_path):
    an = analysis(gap_before_window(tmp_path))
    assert an.sims["base"]["nav"][0] == 100.0
    assert len(an.sims["base"]["nav"]) == 3


def test_p21_a_gap_after_the_window_end_is_accepted(tmp_path):
    ws = F.make_workspace(tmp_path, {"a": [0.01] * 6, "b": [0.0] * 6}, {"a": 0.5, "b": 0.5})
    ws.manifest["window"]["end"] = ws.manifest["as_of"] = "2024-01-08"
    ws.manifest["calendar"]["explained_gaps"] = [{"date": "2024-01-09", "reason": "after"}]
    an = analysis(ws)  # both series have a row on 2024-01-09, which is never evaluated
    assert len(an.sims["base"]["nav"]) == 6


def test_p21_a_gap_inside_the_window_that_has_a_row_is_still_rejected(tmp_path):
    ws = gap_before_window(tmp_path, gap="2024-01-08")
    model, errors = load(ws)
    assert model is None
    assert [(e["code"], e["path"]) for e in errors if e["code"] == "explained_gap_observed"] == [
        ("explained_gap_observed", "calendar.explained_gaps[0]")
    ]


# ---------------------------------------------------------------------------
# P2-2
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", [0, 0.0, 1e-17, 1e-16, 9e-15])
def test_p22_a_reconciliation_tolerance_below_round_off_is_rejected(tmp_path, value):
    ws = F.issue_workspace(tmp_path, count=10, extra={"tolerances": {"reconciliation_rel": value}})
    model, errors = load(ws)
    assert model is None
    assert errors[0]["code"] == "field_invalid:tolerances.reconciliation_rel"
    assert "1e-14" in errors[0]["detail"]


def test_p22_the_lower_bound_itself_is_accepted_and_analyze_exits_zero(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10, extra={"tolerances": {"reconciliation_rel": 1e-14}})
    ws.save()
    assert (
        CLI.main(["analyze", "--manifest", str(ws.path), "--output-dir", str(tmp_path / "o")]) == 0
    )


def test_p22_cli_exit_code_is_two_for_a_tiny_tolerance(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10, extra={"tolerances": {"reconciliation_rel": 1e-16}})
    ws.save()
    assert (
        CLI.main(["analyze", "--manifest", str(ws.path), "--output-dir", str(tmp_path / "o")]) == 2
    )


# ---------------------------------------------------------------------------
# P2-3
# ---------------------------------------------------------------------------


def stress_inputs():
    from datetime import timedelta

    dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(10)]
    rs = [0.02] * 5 + [-0.02] * 4 + [-0.02 + 2e-9]
    ro = [0.0] * 10
    windows = [
        {"id": "up", "start": dates[0], "end": dates[4]},
        {"id": "down", "start": dates[5], "end": dates[9]},
    ]
    return rs, ro, dates, windows


def test_p23_a_total_excess_within_tie_abs_is_undefined():
    rs, ro, dates, windows = stress_inputs()
    out = X.stress_split(rs, ro, dates, windows, 252, 0.5, tie_abs=1e-6)
    conc = out["single_episode_concentration"]
    assert conc["flag"] is False and conc["status"] == "undefined"
    assert conc["reason"] == "total_excess_not_positive"
    assert all(w["share_of_total_excess"] is None for w in out["windows"])
    assert out["largest_window_share"] is None


def test_p23_the_same_total_is_defined_with_a_tight_tie_abs():
    rs, ro, dates, windows = stress_inputs()
    out = X.stress_split(rs, ro, dates, windows, 252, 0.5, tie_abs=1e-12)
    assert out["single_episode_concentration"]["status"] == "defined"
    assert out["single_episode_concentration"]["flag"] is True


def test_p23_tie_abs_is_required():
    rs, ro, dates, windows = stress_inputs()
    with pytest.raises(TypeError):
        X.stress_split(rs, ro, dates, windows, 252)


# ---------------------------------------------------------------------------
# Nits
# ---------------------------------------------------------------------------


def test_nit_hold_prefix_is_reserved_for_user_scenarios(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10)
    ws.manifest["scenarios"][1]["id"] = "hold-mine"
    model, errors = load(ws)
    assert model is None
    assert errors[0]["code"] == "reserved_id_prefix"
    assert errors[0]["path"] == "scenarios[1].id"
    assert "hold-" in errors[0]["detail"]


def test_nit_a_grid_id_cannot_collide_with_hold(tmp_path):
    # Grid cells are named g-<id>-<k>, so they cannot start with the reserved prefix.
    ws = F.issue_workspace(tmp_path, count=10)
    ws.manifest["grids"] = [
        {
            "id": "hold",
            "parent": "base",
            "to": "cand",
            "from": ["equity"],
            "split": "equal",
            "amounts": [0.05],
            "selection": "predeclared",
        }
    ]
    assert load(ws)[1] == []


def test_nit_leave_one_out_on_a_hindsight_base_records_the_inheritance(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10)
    del ws.manifest["scenarios"][0]["selection"]
    ws.manifest["leave_one_out"] = {"funding_rule": "to_cash", "selection": "predeclared"}
    an = analysis(ws)
    loo = row(an, "loo-equity")
    assert loo["diagnostic"] is True
    assert loo["selection_inherited_from"] == "base"
    assert loo["declared_selection"] == "predeclared"
    assert any(n["code"] == "selection_inherited_hindsight" for n in an.report["notes"])


def test_nit_missing_evidence_has_one_aggregated_limit_line(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.0] * 5, "b": [0.0] * 5},
        {"a": 0.5, "b": 0.5, "cash": 0.0},
        cash={"mode": "declared_zero", "note": "zero"},
        scenarios=[F.funded("f", "b", [{"from": "a", "to": "b", "weight": 0.1}])],
        extra={"risk_limits": {"max_risk_share": 0.8, "max_drawdown": 0.5}},
    )
    lines = [m for m in analysis(ws).report["summary"]["missing_evidence"] if "risk limit" in m]
    assert len(lines) == 1
    assert lines[0].startswith("risk limit not evaluated: ")
    assert "max_risk_share" in lines[0] and "scenarios;" in lines[0]
