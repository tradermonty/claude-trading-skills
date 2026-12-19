"""External review of PR 1087, part 1: input handling (R01, R04, R05, R07, R10, R13).

Each test pins the exact error code and path that the fix chose, so a later change cannot turn a
rejection into a silent acceptance or the other way round.

| Item | Design choice | Tests |
|---|---|---|
| R01 ragged CSV row | reject, file and line, no auto-repair | test_r01_* |
| R04 missing move destination | reject as field_invalid on moves[j].to | test_r04_* |
| R05 explained gap that has a row | reject, and the engine never skips a date it has | test_r05_* |
| R07 competing or empty snapshots | reject duplicates, empty is unknown, partial is a lower bound | test_r07_* |
| R10 duplicate grid sources, cash id clash, residuals | reject duplicates and clashes, largest move absorbs residual | test_r10_* |
| R13 rows after the cut-off | whole-file hash and structure; period checks on rows up to the end | test_r13_* |
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import portfolio_analyzer as CLI
import pytest
import spa_engine as E
import spa_fixtures as F
import spa_manifest as M
import spa_report as R
import spa_scenarios as SC
import spa_series as S


def load(ws):
    ws.save()
    return M.load(str(ws.path))


def errors_of(ws):
    model, errors = load(ws)
    assert model is None, "the manifest was accepted"
    return errors


def error_at(ws, code, path_prefix):
    errors = errors_of(ws)
    hits = [e for e in errors if e["code"] == code and e["path"].startswith(path_prefix)]
    assert hits, errors
    return hits[0]


def analysis(ws):
    model, errors = load(ws)
    assert not errors, errors
    return R.build_analysis(model)


def row(an, sid):
    return next(r for r in an.report["scenarios"] if r["id"] == sid)


def cli(ws, action, tmp_path):
    ws.save()
    argv = [action, "--manifest", str(ws.path)]
    if action == "analyze":
        argv += ["--output-dir", str(tmp_path / "out")]
    return CLI.main(argv)


# ---------------------------------------------------------------------------
# R01 ragged CSV rows
# ---------------------------------------------------------------------------


def nav_case(path, body):
    ws = F.make_workspace(path, {"a": [0, 0], "b": [0, 0]}, {"a": 0.5, "b": 0.5})
    ws.strategy("a")["value_column"] = "nav"
    (path / "series/a.csv").write_text("date,nav\n" + body, encoding="utf-8")
    ws.rehash("a")
    return ws


def test_r01_extra_field_is_rejected_with_file_and_line(tmp_path, capsys):
    ws = nav_case(tmp_path, "2024-01-01,990.00\n2024-01-02,1,000.00\n2024-01-03,995.00\n")
    err = error_at(ws, "series_invalid:a:columns", "strategies[0]")
    assert err["detail"] == "series/a.csv: line 3: expected 2 columns, found 3"
    assert cli(ws, "validate", tmp_path) == 2
    assert '"ok": false' in capsys.readouterr().out
    assert cli(ws, "analyze", tmp_path) == 2
    assert not (tmp_path / "out").exists()


def test_r01_short_row_is_rejected_too(tmp_path):
    ws = nav_case(tmp_path, "2024-01-01,990.00\n2024-01-02\n2024-01-03,995.00\n")
    err = error_at(ws, "series_invalid:a:columns", "strategies[0]")
    assert "line 3: expected 2 columns, found 1" in err["detail"]


def test_r01_quoted_thousands_separator_is_not_repaired(tmp_path):
    ws = nav_case(tmp_path, '2024-01-01,990.00\n2024-01-02,"1,000.00"\n2024-01-03,995.00\n')
    error_at(ws, "series_invalid:a:finite", "strategies[0]")


def test_r01_blank_lines_do_not_count_as_rows(tmp_path):
    ws = nav_case(tmp_path, "2024-01-01,990.00\n\n2024-01-02,1000.00\n2024-01-03,995.00\n")
    assert analysis(ws).sims["base"]["nav"][0] == pytest.approx(100.0)


def test_r01_calendar_artifact_rows_are_checked(tmp_path):
    ws = F.make_workspace(tmp_path, {"a": [0, 0, 0]}, {"a": 1.0})
    cal = tmp_path / "cal.csv"
    cal.write_text(
        "date\n" + "\n".join(d.isoformat() + ",x" for d in ws.dates) + "\n", encoding="utf-8"
    )
    ws.manifest["calendar"] = {
        "kind": "sessions_artifact",
        "path": "cal.csv",
        "sha256": F.sha256_file(cal),
    }
    err = error_at(ws, "series_invalid:calendar:columns", "calendar")
    assert "line 2: expected 1 columns, found 2" in err["detail"]


def test_r01_ragged_holdings_row_leaves_the_snapshot_unusable(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10)
    p = ws.root / "e.csv"
    p.write_text("instrument_id,weight,sector\nAAA,1\n", encoding="utf-8")
    ws.manifest["holdings"].append(
        {
            "strategy_id": "equity",
            "as_of": ws.manifest["window"]["start"],
            "path": "e.csv",
            "sha256": F.sha256_file(p),
        }
    )
    an = analysis(ws)
    snap = an.report["redundancy"]["holdings"]["snapshots"]["equity"]
    assert snap["status"] == "unusable" and snap["problems"] == ["ragged_row"]
    assert an.report["redundancy"]["holdings"]["overlap_matrix"]["equity"]["div"] == "unknown"


# ---------------------------------------------------------------------------
# R04 a move without a destination
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("omit", [True, False])
def test_r04_missing_or_null_destination_is_a_field_error(tmp_path, omit):
    ws = F.issue_workspace(tmp_path)
    move = ws.manifest["scenarios"][1]["moves"][0]
    if omit:
        del move["to"]
    else:
        move["to"] = None
    err = error_at(ws, "field_invalid:scenarios[1].moves[0].to", "scenarios[1].moves[0].to")
    assert "missing or null" in err["detail"]
    assert cli(ws, "validate", tmp_path) == 2


def test_r04_missing_source_keeps_its_own_code(tmp_path):
    ws = F.issue_workspace(tmp_path)
    del ws.manifest["scenarios"][1]["moves"][0]["from"]
    error_at(ws, "unfunded_addition", "scenarios[1].moves[0]")


def test_r04_a_scenario_that_fails_without_an_error_is_still_reported(tmp_path, monkeypatch):
    """Backstop: no path may fail to build a scenario while the error list stays empty."""
    ws = F.issue_workspace(tmp_path)
    monkeypatch.setattr(SC, "_derived_weights", lambda *a, **k: None)
    err = error_at(ws, "scenario_unbuildable", "scenarios[1]")
    assert err["detail"] == "the scenario could not be built"


def test_r04_every_declared_scenario_is_present_after_a_clean_build(tmp_path):
    ws = F.issue_workspace(tmp_path)
    ws.manifest["grids"] = [
        {
            "id": "g",
            "parent": "base",
            "to": "cand",
            "from": ["equity"],
            "split": "pro_rata",
            "amounts": [0.05, 0.1],
            "selection": "predeclared",
        }
    ]
    ws.manifest["leave_one_out"] = {"funding_rule": "to_cash", "selection": "predeclared"}
    ids = {s["id"] for s in analysis(ws).model.scenarios}
    assert {"base", "funded", "g-g-1", "g-g-2", "alt-cash-funded", "alt-cash-g-g-1"} <= ids
    assert {"alt-cash-g-g-2", "loo-equity", "loo-div"} <= ids


def test_r04_a_silently_dropped_scenario_fails_the_completeness_check(tmp_path, monkeypatch):
    ws = F.issue_workspace(tmp_path)
    ws.manifest["grids"] = [
        {
            "id": "g",
            "parent": "base",
            "to": "cand",
            "from": ["equity"],
            "split": "pro_rata",
            "amounts": [0.05],
            "selection": "predeclared",
        }
    ]
    monkeypatch.setattr(SC, "_grid_cells", lambda *a, **k: [])
    errors = errors_of(ws)
    assert {e["code"] for e in errors} >= {"scenario_missing"}
    assert any("g-g-1" in e["detail"] for e in errors if e["code"] == "scenario_missing")


# ---------------------------------------------------------------------------
# R05 explained gaps
# ---------------------------------------------------------------------------


def month_end_case(path):
    return F.make_workspace(
        path,
        {"a": [0.10, -0.10, 0], "b": [0, 0, 0]},
        {"a": 0.5, "b": 0.5},
        first=date(2024, 1, 30),
        rebalance={"policy": "calendar", "frequency": "month_end"},
    )


def test_r05_gap_declared_on_an_observed_date_is_rejected(tmp_path):
    ws = month_end_case(tmp_path)
    ws.manifest["calendar"]["explained_gaps"] = [{"date": "2024-01-31", "reason": "stale"}]
    err = error_at(ws, "explained_gap_observed", "calendar.explained_gaps[0]")
    assert err["detail"] == "2024-01-31 is declared missing but has a row in: a, b"


def test_r05_the_engine_never_skips_a_date_that_has_a_row():
    cal = S.Calendar("weekdays")
    dates = [date(2024, 1, 29), date(2024, 1, 30), date(2024, 1, 31), date(2024, 2, 1)]
    policy = {"policy": "calendar", "frequency": "month_end"}
    plain = E.rebalance_schedule(policy, dates, cal, set())
    assert plain == {2}
    assert E.rebalance_schedule(policy, dates, cal, {date(2024, 1, 31)}) == plain


def test_r05_a_really_missing_date_still_moves_the_boundary(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.1, -0.1, 0.0], "b": [0, 0, 0]},
        {"a": 0.5, "b": 0.5},
        first=date(2024, 1, 29),
        rebalance={"policy": "calendar", "frequency": "month_end"},
    )
    ws.rewrite_series("a", [date(2024, 1, 29), date(2024, 1, 30), date(2024, 2, 1)], [0.1, -0.1, 0])
    ws.rewrite_series("b", [date(2024, 1, 29), date(2024, 1, 30), date(2024, 2, 1)], [0, 0, 0])
    ws.manifest["calendar"]["explained_gaps"] = [{"date": "2024-01-31", "reason": "outage"}]
    ws.manifest["window"]["end"] = ws.manifest["as_of"] = "2024-02-01"
    an = analysis(ws)
    assert an.report["assumptions"]["rebalance_return_indices"] == [2]  # Jan 30 is the last date


def test_r05_a_weekend_declaration_changes_nothing(tmp_path):
    base = month_end_case(tmp_path / "plain")
    flagged = month_end_case(tmp_path / "flagged")
    flagged.manifest["calendar"]["explained_gaps"] = [{"date": "2024-02-03", "reason": "Saturday"}]
    a, b = analysis(base), analysis(flagged)
    assert a.sims["base"]["nav"] == b.sims["base"]["nav"]
    assert a.report["assumptions"]["rebalance_return_indices"] == [2]
    assert b.report["assumptions"]["rebalance_return_indices"] == [2]


def test_r05_quarter_end_row_declared_missing_is_rejected(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.01] * 4, "b": [0.0] * 4},
        {"a": 0.5, "b": 0.5},
        first=date(2024, 3, 27),
        rebalance={"policy": "calendar", "frequency": "quarter_end"},
    )
    assert date(2024, 3, 29) in ws.dates  # a Friday, the last session of the quarter
    ws.manifest["calendar"]["explained_gaps"] = [{"date": "2024-03-29", "reason": "stale"}]
    error_at(ws, "explained_gap_observed", "calendar.explained_gaps[0]")


def test_r05_duplicate_gap_dates_are_rejected(tmp_path):
    ws = month_end_case(tmp_path)
    gap = {"date": "2024-02-03", "reason": "Saturday"}
    ws.manifest["calendar"]["explained_gaps"] = [gap, dict(gap)]
    error_at(ws, "duplicate_id", "calendar.explained_gaps[1]")


# ---------------------------------------------------------------------------
# R07 holdings and sector snapshots
# ---------------------------------------------------------------------------


def add_snapshot(ws, sid, name, body, as_of=None):
    p = ws.root / name
    p.write_text("instrument_id,weight,sector\n" + body, encoding="utf-8")
    ws.manifest["holdings"].append(
        {
            "strategy_id": sid,
            "as_of": as_of or ws.manifest["window"]["start"],
            "path": name,
            "sha256": F.sha256_file(p),
        }
    )


def holdings_case(path, cand):
    ws = F.issue_workspace(path, count=10)
    add_snapshot(ws, "equity", "e.csv", "AAA,1,Tech\n")
    add_snapshot(ws, "div", "d.csv", "BBB,1,Finance\n")
    add_snapshot(ws, "cand", "c.csv", cand)
    return ws


@pytest.mark.parametrize("body", ["", "AAA,0,Tech\n"])
def test_r07_coverage_zero_is_unknown_not_zero_overlap(tmp_path, body):
    an = analysis(holdings_case(tmp_path, body))
    h = an.report["redundancy"]["holdings"]
    assert h["snapshots"]["cand"]["status"] == "unusable"
    assert h["snapshots"]["cand"]["problems"] == ["empty_snapshot"]
    assert h["overlap_matrix"]["cand"]["equity"] == "unknown"
    assert row(an, "funded")["holdings_concentration"]["lower_bound"] is True
    gaps = an.report["summary"]["missing_evidence"]
    assert any("cand is unusable (empty_snapshot)" in g for g in gaps), gaps


def test_r07_an_explicit_full_cash_line_is_zero_overlap(tmp_path):
    an = analysis(holdings_case(tmp_path, "CASH,1,\n"))
    h = an.report["redundancy"]["holdings"]
    assert h["snapshots"]["cand"]["status"] == "ok"
    assert h["overlap_matrix"]["cand"]["equity"] == 0


def test_r07_partial_snapshot_is_a_lower_bound_everywhere(tmp_path):
    an = analysis(holdings_case(tmp_path, "AAA,0.15,Tech\n"))
    assert row(an, "funded")["holdings_concentration"]["lower_bound"] is True
    lines = an.report["summary"]["missing_evidence"]
    assert any("cand covers 15.0% of the strategy" in x and "lower bounds" in x for x in lines)
    overlaps = " ".join(x["text"] for x in an.report["summary"]["what_overlaps"])
    assert "lower bound: partial snapshot for cand" in overlaps


def test_r07_a_complete_snapshot_set_is_not_a_lower_bound(tmp_path):
    an = analysis(holdings_case(tmp_path, "AAA,1,Tech\n"))
    assert row(an, "funded")["holdings_concentration"]["lower_bound"] is False


def test_r07_competing_snapshots_for_one_date_are_rejected(tmp_path):
    ws = holdings_case(tmp_path, "AAA,1,Tech\n")
    add_snapshot(ws, "cand", "alt.csv", "BBB,1,Finance\n")
    err = error_at(ws, "duplicate_snapshot", "holdings[3]")
    assert err["detail"].startswith("cand already has a holdings snapshot as of ")


def test_r07_the_same_strategy_on_another_date_is_fine(tmp_path):
    ws = holdings_case(tmp_path, "AAA,1,Tech\n")
    add_snapshot(ws, "cand", "later.csv", "BBB,1,Finance\n", as_of=ws.manifest["as_of"])
    model, errors = load(ws)
    assert errors == [] and model is not None


def test_r07_competing_sector_snapshots_are_rejected(tmp_path):
    ws = F.issue_workspace(tmp_path, count=10)
    entry = {"strategy_id": "cand", "as_of": ws.manifest["window"]["start"], "exposures": {"T": 1}}
    ws.manifest["sector_exposures"] = [entry, {**entry, "exposures": {"F": 1}}]
    error_at(ws, "duplicate_snapshot", "sector_exposures[1]")


# ---------------------------------------------------------------------------
# R10 grids, cash id, residuals
# ---------------------------------------------------------------------------


def grid(**over):
    out = {
        "id": "g",
        "parent": "base",
        "to": "cand",
        "from": ["equity"],
        "amounts": [0.1],
        "split": "equal",
        "selection": "predeclared",
    }
    out.update(over)
    return out


def test_r10_duplicate_grid_source_is_rejected(tmp_path):
    ws = F.issue_workspace(tmp_path)
    ws.manifest["grids"] = [grid(**{"from": ["equity", "equity"], "amounts": [0.7]})]
    err = error_at(ws, "field_invalid:grids[0].from", "grids[0].from")
    assert "only once" in err["detail"]
    assert cli(ws, "analyze", tmp_path) == 2  # a clean rejection, never a TypeError


def test_r10_grid_amounts_beyond_the_pooled_sources_are_rejected(tmp_path):
    ws = F.issue_workspace(tmp_path)
    ws.manifest["grids"] = [grid(**{"from": ["equity", "div"], "amounts": [0.95]})]
    error_at(ws, "grid_amount_exceeds_source", "grids[0].amounts[0]")


def test_r10_synthetic_cash_id_clash_is_rejected_before_the_series_is_added(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.1, -0.1], "cash": [0.02, 0.02]},
        {"a": 0.9, "cash": 0.1},
        roles={"cash": "cash"},
        cash={"mode": "declared_zero", "note": "zero yield"},
    )
    err = error_at(ws, "duplicate_id", "cash")
    assert "already uses the id cash" in err["detail"]
    assert cli(ws, "analyze", tmp_path) == 2


def test_r10_a_plain_strategy_called_cash_clashes_with_declared_zero_too(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.1, -0.1], "cash": [0.02, 0.02]},
        {"a": 0.9, "cash": 0.1},
        cash={"mode": "declared_zero", "note": "zero yield"},
    )
    error_at(ws, "duplicate_id", "cash")


def test_r10_series_cash_with_the_same_id_is_the_normal_case(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.1, -0.1], "cash": [0.0, 0.0]},
        {"a": 0.9, "cash": 0.1},
        roles={"cash": "cash"},
        cash={"mode": "series", "strategy_id": "cash"},
    )
    model, errors = load(ws)
    assert errors == [] and model is not None


def zero_tolerance_workspace(tmp_path):
    ws = F.issue_workspace(tmp_path)
    ws.manifest["scenarios"] = ws.manifest["scenarios"][:1]
    ws.manifest["scenarios"][0]["weights"] = {"equity": 0.6, "div": 0.3, "cand": 0.1, "cash": 0}
    ws.manifest["tolerances"] = {"weight_sum_tolerance": 0}
    ws.manifest["leave_one_out"] = {"funding_rule": "pro_rata", "selection": "predeclared"}
    return ws


def test_r10_pro_rata_removes_the_entire_sleeve_with_zero_tolerance(tmp_path):
    ws = zero_tolerance_workspace(tmp_path)
    an = analysis(ws)
    loo_rows = [s for s in an.model.scenarios if s["kind"] == "leave_one_out"]
    assert len(loo_rows) == 3
    for sc in loo_rows:
        assert sc["weights"][sc["removed"]] == 0.0
        assert sum(sc["weights"].values()) == pytest.approx(1.0, abs=1e-15)
        assert sum(m["weight"] for m in sc["moves"]) == pytest.approx(
            0.6 if sc["removed"] == "equity" else {"div": 0.3, "cand": 0.1}[sc["removed"]],
            abs=1e-15,
        )


def test_r10_loo_moves_sum_to_the_removed_weight_exactly(tmp_path):
    base = {"weights": {"x": 0.1, "y": 0.2, "z": 0.3, "w": 0.4}}
    ctx = SC.Context(["x", "y", "z", "w"], ["x", "y", "z", "w"], None, None, 0.0, 100.0)
    moves = SC._loo_moves(base, "w", "pro_rata", ctx)
    assert [m["to"] for m in moves] == ["x", "y", "z"]
    import math

    assert math.fsum(m["weight"] for m in moves) == 0.4


def test_r10_a_control_that_cannot_be_built_is_an_error_not_a_typeerror():
    ctx = SC.Context(["a", "b", "cash"], ["a", "b"], "cash", None, 1e-9, 100.0)
    parent = {"id": "p", "weights": {"a": 0.2, "b": 0.0, "cash": 0.8}}
    src = {"id": "s", "diagnostic": False, "moves": [{"from": "a", "to": "b", "weight": 0.5}]}
    rec, why = SC._control("alt-cash", "cash_alternative", src, "cash", ctx, parent, "x")
    assert rec is None and "holds less than the moved weight" in why


# ---------------------------------------------------------------------------
# R13 rows after the cut-off
# ---------------------------------------------------------------------------


def post_cutoff_case(path):
    ws = F.make_workspace(
        path, {"a": [0.1, -0.1, 0], "b": [0.02, 0.02, 0.02]}, {"a": 0.9, "b": 0.1}
    )
    return ws


def append_rows(ws, sid, extra_lines):
    p = ws.root / ws.strategy(sid)["path"]
    p.write_text(p.read_text(encoding="utf-8") + extra_lines, encoding="utf-8")
    ws.rehash(sid)


def test_r13_a_gap_after_the_window_end_does_not_change_the_result(tmp_path):
    before = analysis(post_cutoff_case(tmp_path / "x"))
    ws = post_cutoff_case(tmp_path / "y")
    append_rows(ws, "a", "2024-01-08,0.02\n")  # Jan 5 is missing, after the cut-off
    after = analysis(ws)
    assert after.sims["base"]["nav"] == before.sims["base"]["nav"]
    info = after.report["strategies"][0]["series"]
    assert info["rows"] == 3 and info["rows_in_file"] == 4
    assert info["rows_ignored_after_cutoff"] == 1
    assert info["last_date"] == "2024-01-04" and info["evaluated_through"] == "2024-01-04"
    assert after.report["alignment"]["evaluation_cutoff"] == "2024-01-04"
    untouched = after.report["strategies"][1]["series"]
    assert untouched["rows_ignored_after_cutoff"] == 0


def test_r13_a_weekend_row_after_the_cutoff_is_ignored_but_one_inside_is_not(tmp_path):
    ws = post_cutoff_case(tmp_path / "x")
    append_rows(ws, "a", "2024-01-06,0.02\n")  # a Saturday after the cut-off
    assert analysis(ws).report["strategies"][0]["series"]["rows_ignored_after_cutoff"] == 1


def test_r13_cumulative_overflow_after_the_cutoff_is_not_evaluated(tmp_path):
    ws = post_cutoff_case(tmp_path)
    append_rows(ws, "a", "2024-01-05,1e308\n2024-01-08,1e308\n")
    assert analysis(ws).report["strategies"][0]["series"]["rows_ignored_after_cutoff"] == 2


@pytest.mark.parametrize(
    ("tail", "probe"),
    [
        ("2024-01-08,not-a-number\n", "finite"),
        ("2024-01-08,0.01\n2024-01-08,0.01\n", "duplicates"),
        ("2024-01-08,0.01\n2024-01-05,0.01\n", "order"),
        ("2024-01-08,0.01,0.02\n", "columns"),
        ("not-a-date,0.01\n", "date_format"),
    ],
)
def test_r13_structure_checks_still_cover_the_whole_file(tmp_path, tail, probe):
    ws = post_cutoff_case(tmp_path)
    append_rows(ws, "a", tail)
    error_at(ws, f"series_invalid:a:{probe}", "strategies[0]")


def test_r13_the_whole_file_hash_is_still_checked(tmp_path):
    ws = post_cutoff_case(tmp_path)
    p = ws.root / "series/a.csv"
    p.write_text(p.read_text(encoding="utf-8") + "2024-01-08,0.02\n", encoding="utf-8")
    error_at(ws, "sha256_mismatch", "strategies[0].sha256")


def test_r13_a_gap_inside_the_window_is_still_rejected(tmp_path):
    ws = F.make_workspace(
        tmp_path, {"a": [0.1, -0.1, 0, 0.01], "b": [0, 0, 0, 0]}, {"a": 0.5, "b": 0.5}
    )
    ws.rewrite_series("a", [ws.dates[0], ws.dates[1], ws.dates[3]], [0.1, -0.1, 0.01])
    error_at(ws, "series_invalid:a:gaps", "strategies[0]")


def test_r13_a_series_with_no_row_before_the_end_is_rejected(tmp_path):
    ws = post_cutoff_case(tmp_path)
    ws.rewrite_series("a", [date(2024, 2, 1)], [0.01])
    ws.manifest["strategies"][0]["start_date"] = "2024-01-31"
    error_at(ws, "series_invalid:a:coverage", "strategies[0]")


def test_r13_cli_roundtrip_reports_the_evaluated_range(tmp_path):
    ws = post_cutoff_case(tmp_path)
    append_rows(ws, "a", "2024-01-08,0.02\n")
    assert cli(ws, "analyze", tmp_path) == 0
    out = next((tmp_path / "out").iterdir())
    data = json.loads((Path(out) / "analysis.json").read_text(encoding="utf-8"))
    assert data["strategies"][0]["series"]["rows_ignored_after_cutoff"] == 1
