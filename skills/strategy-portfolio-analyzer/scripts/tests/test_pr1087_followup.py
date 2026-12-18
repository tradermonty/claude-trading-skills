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


# ---------------------------------------------------------------------------
# Security review of the pushed commit: account numbers and the hash suffix
# ---------------------------------------------------------------------------


def test_sec_account_number_shaped_identifiers_are_masked():
    import spa_redact as RD

    ph = RD.Placeholders()
    assert RD.clean_identifier("ACCT-12345678", ph) == "[REDACTED]~1"
    assert RD.clean_identifier("run-AB1234567", ph) == "run-[REDACTED]~2"


def test_sec_date_like_and_short_identifiers_are_not_masked():
    import spa_redact as RD

    ph = RD.Placeholders()
    for ok in ("crisis-2020-03", "build-20240115123456", "v1.2.3", "2024-01-15", "run-42"):
        assert RD.clean_identifier(ok, ph) == ok
    assert ph.count == 0


def test_sec_different_secrets_get_different_placeholders():
    import spa_redact as RD

    ph = RD.Placeholders()
    a = RD.clean_identifier("a@example.org", ph)
    b = RD.clean_identifier("b@example.org", ph)
    assert a != b and {a, b} == {"[REDACTED]~1", "[REDACTED]~2"}


def test_sec_the_same_secret_gets_the_same_placeholder_everywhere():
    import spa_redact as RD

    ph = RD.Placeholders()
    first = RD.clean_identifier("a@example.org", ph)
    assert RD.clean_key("a@example.org", ph) == first
    assert RD.clean_identifier("a@example.org", ph) == first
    assert ph.count == 1


def test_sec_placeholders_are_numbered_in_first_seen_order_per_registry():
    import spa_redact as RD

    one, two = RD.Placeholders(), RD.Placeholders()
    RD.clean_identifier("x@example.org", one)
    assert RD.clean_identifier("y@example.org", one) == "[REDACTED]~2"
    assert RD.clean_identifier("y@example.org", two) == "[REDACTED]~1"


def test_sec_no_output_text_derives_from_the_secret():
    import inspect
    import re

    import spa_redact as RD

    ph = RD.Placeholders()
    for secret in ("alice@example.org", "bob@example.org", "token=abcdef123456"):
        out = RD.clean_identifier(secret, ph)
        assert not re.search(r"[0-9a-f]{6,}", out)
        assert re.fullmatch(r"\[REDACTED\]~[0-9]+", out)
    assert "hashlib" not in inspect.getsource(RD)


def test_sec_a_report_uses_one_registry_and_references_still_resolve(tmp_path):
    ws = F.issue_workspace(tmp_path, count=12)
    marker = "leak@example.org"
    ws.manifest["strategies"][0]["version"] = marker
    ws.manifest["strategies"][1]["version"] = marker
    ws.manifest["strategies"][2]["version"] = "other@example.org"
    an = analysis(ws)
    versions = [s["version"] for s in an.report["strategies"][:3]]
    assert versions == ["[REDACTED]~1", "[REDACTED]~1", "[REDACTED]~2"]
    ids = {r["id"] for r in an.report["scenarios"]}
    assert all(r["parent"] is None or r["parent"] in ids for r in an.report["scenarios"])
    for r in an.report["scenarios"]:
        assert all(c["scenario_id"] in ids for c in r["comparisons"].values())
    for data in an.files.values():
        assert b"example.org" not in data


def test_sec_the_report_bytes_are_deterministic(tmp_path):
    def build(path):
        ws = F.issue_workspace(path, count=12)
        ws.manifest["strategies"][0]["version"] = "leak@example.org"
        return analysis(ws).files

    assert build(tmp_path / "x") == build(tmp_path / "y")


def test_equal_high_before_separate_decline():
    assert X.joint_drawdown([-0.5, 1.0, 0], [0, 0, -0.1]) == {
        "joint_drawdown_days": 0,
        "max_drawdown_interval_overlap_days": 0,
    }
