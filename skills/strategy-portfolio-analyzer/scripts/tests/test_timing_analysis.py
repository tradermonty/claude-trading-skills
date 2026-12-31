"""Portfolio timing invariants beyond the hand-calculated CLI example."""

from __future__ import annotations

import csv
import math

import portfolio_analyzer as CLI
import pytest
import spa_engine as E
import spa_export_auditor as XA
import spa_manifest as M
import spa_report as R
import spa_timing as T
from spa_fixtures import issue_workspace, make_workspace, prev_weekday

DAILY = {"policy": "daily"}


def analyze(ws, changes=None, fixed="base", trail="never"):
    ws.manifest["provenance"] = {"scenarios": {"fixed_before_outcomes": True}}
    if changes is not None:
        days = [ws.manifest["window"]["start"]] + [d.isoformat() for d in ws.dates]
        rows = []
        for t, weights in changes.items():
            at = days[t] + "T21:00:00Z"
            rows.append(
                {
                    "information_cutoff": at,
                    "decision_at": at,
                    "effective_at": at,
                    "weights": weights,
                }
            )
        ws.manifest["allocation_timing"] = {
            "fixed_scenario_id": fixed,
            "close_utc": "21:00:00Z",
            "between_changes": "rebalance_to_last_target",
            "changes": rows,
        }
    ws.save()
    model, errors = M.load(str(ws.path))
    assert not errors
    return R.build_analysis(model, trail)


def rows(an, table, name="recorded"):
    key = "comparison" if table == "attribution" else "policy"
    data = csv.DictReader(an.files[f"timing/{table}.csv"].decode().splitlines())
    return [r for r in data if r[key] == name]


def mix(a):
    return {"a": a, "b": 1 - a}


def pair(tmp_path, rebalance=DAILY):
    ws = make_workspace(
        tmp_path,
        {"a": [1.0, 0.0, 0.0, 0.0, 0.1, -0.5], "b": [0.0] * 6},
        mix(0.5),
        rebalance=rebalance,
    )
    ws.manifest["costs"]["incremental_turnover_bps"]["default"] = 50
    return ws


@pytest.mark.parametrize("funding", ["none", "from_parent"])
@pytest.mark.parametrize("trail", ["always", "never"])
def test_identical_child_costs_and_audit_handoff(tmp_path, funding, trail):
    ws = issue_workspace(tmp_path, count=15, rebalance=DAILY)
    costs = ws.manifest["costs"]
    costs["initial_funding"] = funding
    costs["incremental_turnover_bps"]["default"] = 100
    before = analyze(ws, trail=trail)
    assert "allocation_timing" not in before.report
    assert not any(path.startswith("timing/") for path in before.files)
    target = {"equity": 0.5, "div": 0.3, "cand": 0.1, "cash": 0.1}
    after = analyze(ws, {0: target, 4: target}, "funded", trail)
    timing = after.report["allocation_timing"]
    assert timing["policies"]["recorded"] == timing["policies"]["fixed"]
    assert timing["policies"]["recorded"]["incremental_cost"] > 0
    fee = float(rows(after, "turnover")[0]["incremental_cost"])
    assert fee == pytest.approx(0.2 if funding == "from_parent" else 0)
    for field, value in timing["comparisons"]["recorded_minus_fixed"].items():
        if field != "retrospective":
            assert value == 0
    assert all(
        float(row["wealth_difference"]) == 0
        for row in rows(after, "attribution", "recorded_minus_fixed")
    )
    assert after.sims.keys() == before.sims.keys()
    assert before.report["summary"] == after.report["summary"]
    for path in before.files:
        if not path.startswith("analysis."):
            assert before.files[path] == after.files[path]

    # The handoff must still refer to the original pair. Its input digest
    # necessarily changes because the manifest now includes timing settings.
    def export(an):
        files, _ = XA.build_export(an.model, an.sims, "funded")
        return {
            p: data.replace(an.model.manifest_sha256.encode(), b"<digest>")
            for p, data in files.items()
        }

    assert export(before) == export(after)
    with pytest.raises(XA.ExportError):
        XA.build_export(after.model, after.sims, "hindsight")


@pytest.mark.parametrize("rate", [-0.1, 0.0, 0.1])
def test_identical_returns_leave_only_fees_and_their_carry(tmp_path, rate):
    ws = make_workspace(
        tmp_path,
        {"a": [rate] * 3, "reserve": [rate] * 3},
        {"a": 1, "reserve": 0},
        roles={"reserve": "cash"},
        cash={"mode": "series", "strategy_id": "reserve"},
        rebalance=DAILY,
    )
    ws.manifest["costs"]["incremental_turnover_bps"] = {
        "default": 100,
        "by_strategy": {"reserve": 50},
    }
    an = analyze(ws, {0: {"a": 1, "reserve": 0}, 1: {"a": 0, "reserve": 1}})
    result = an.report["allocation_timing"]["comparisons"]["recorded_minus_fixed"]
    fee = 100 * (1 + rate) * 0.015
    assert result["gross_invested"] + result["gross_cash"] == pytest.approx(0)
    assert result["incremental_cost_difference"] == pytest.approx(fee)
    assert result["cost_carry_difference"] == pytest.approx(fee * ((1 + rate) ** 2 - 1))
    assert result["terminal_wealth_difference"] == pytest.approx(-fee * (1 + rate) ** 2)
    assert result["residual"] == pytest.approx(0)


def test_sparse_changes_reset_to_latest_target_until_replaced(tmp_path):
    an = analyze(pair(tmp_path), {0: mix(0.5), 2: mix(0.75)})
    weights = rows(an, "weights")
    assert [float(row["start_weight_a"]) for row in weights[1:]] == [0.5] * 2 + [0.75] * 4
    assert float(rows(an, "turnover")[5]["turnover_one_way"]) > 0
    assert float(rows(an, "turnover")[-1]["turnover_one_way"]) == 0
    assert an.report["allocation_timing"]["average_weights"]["a"] == pytest.approx(4 / 6)


def test_calendar_drift_enters_average_only_if_it_earns_a_return(tmp_path):
    ws = pair(tmp_path, {"policy": "calendar", "frequency": "week_end"})
    assert ws.dates[3].weekday() == 4
    an = analyze(ws, {0: mix(0.5), 4: mix(1.0)})
    weights = rows(an, "weights")
    # Tuesday's doubling lifts the weight from 1/2 to 2/3. The Friday
    # decision earns Monday and Tuesday, never Friday.
    assert [float(r["start_weight_a"]) for r in weights[1:]] == pytest.approx(
        [0.5, 2 / 3, 2 / 3, 2 / 3, 1, 1]
    )
    assert an.report["allocation_timing"]["average_weights"]["a"] == pytest.approx(0.75)
    assert float(rows(an, "turnover", "fixed")[4]["turnover_one_way"]) > 0
    assert "Retrospective only" in an.files["analysis.md"].decode()


def test_future_decisions_cannot_rewrite_earlier_rows(tmp_path):
    ws = pair(tmp_path)
    left = analyze(ws, {0: mix(0), 1: mix(0.25), 4: mix(1)})
    right = analyze(ws, {0: mix(0), 1: mix(0.25), 4: mix(0)})
    for table in ("nav", "weights", "turnover"):
        assert rows(left, table)[:4] == rows(right, table)[:4]
        assert rows(left, table, "fixed") == rows(right, table, "fixed")
    assert (
        rows(left, "attribution", "recorded_minus_fixed")[:4]
        == rows(right, "attribution", "recorded_minus_fixed")[:4]
    )
    assert rows(left, "weights", "hindsight")[0] != rows(right, "weights", "hindsight")[0]
    assert rows(left, "weights", "hindsight")[0]["retrospective"] == "true"
    assert (
        rows(left, "nav")[4]["nav_before_incremental_costs"]
        == rows(right, "nav")[4]["nav_before_incremental_costs"]
    )


def test_nav_input_and_daily_gaps_reconcile_with_totals(tmp_path):
    ws = pair(tmp_path)
    days = [prev_weekday(ws.dates[0])] + ws.dates
    ws.rewrite_series("a", days, [100, 110, 115, 120, 128, 99, 97], column="nav")
    ws.strategy("a")["value_column"] = "nav"
    an = analyze(ws, {0: mix(1), 2: mix(0), 4: mix(0.5)})
    block = an.report["allocation_timing"]
    for key, result in block["comparisons"].items():
        daily = rows(an, "attribution", key)
        for field in (
            "gross_invested",
            "gross_cash",
            "incremental_cost_difference",
            "cost_carry_difference",
            "residual",
        ):
            assert math.fsum(float(r[field]) for r in daily) == pytest.approx(result[field])
        first, second = key.split("_minus_")
        nav_gap = (
            block["policies"][first]["terminal_nav"] - block["policies"][second]["terminal_nav"]
        )
        assert math.fsum(float(r["wealth_change_difference"]) for r in daily) == pytest.approx(
            nav_gap
        )
        assert result["terminal_wealth_difference"] == nav_gap


def test_unexplained_gap_fails_closed(tmp_path, monkeypatch):
    original = T._pnl

    def faulty(sim, closes, t, returns):
        values, carry = original(sim, closes, t, returns)
        if t == 1:
            values[0] += closes[0]["weights"][0]
        return values, carry

    monkeypatch.setattr(T, "_pnl", faulty)
    with pytest.raises(E.ReconciliationError, match="bridge failed"):
        analyze(pair(tmp_path), {0: mix(0)})


def test_export_cli_does_not_run_timing_checks(tmp_path, monkeypatch):
    ws = issue_workspace(tmp_path, count=10)
    analyze(ws, {0: ws.manifest["scenarios"][0]["weights"]})

    def unexpected(*args):
        pytest.fail("auditor export ran an unrelated timing comparison")

    monkeypatch.setattr(T, "analyze", unexpected)
    out = tmp_path / "export"
    assert (
        CLI.main(
            [
                "export-auditor",
                "--manifest",
                str(ws.path),
                "--scenario",
                "funded",
                "--output-dir",
                str(out),
            ]
        )
        == 0
    )
    assert list(out.glob("*/manifest_fragment.json"))
    assert not list(out.glob("*/timing"))
