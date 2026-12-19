"""Portfolio drawdown and stress boundaries after NAV and return conversions."""

from __future__ import annotations

import json
import math
from datetime import date

import portfolio_analyzer as CLI
import pytest
import spa_fixtures as F
import spa_metrics as MT
import spa_redundancy as RD


def _analyze(ws):
    ws.save()
    out = ws.root / "reports"
    assert CLI.main(["analyze", "--manifest", str(ws.path), "--output-dir", str(out)]) == 0
    folder = next(out.iterdir())
    return json.loads((folder / "analysis.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("last, recovered", [(100.0, True), (99.999999, False)])
def test_nav_round_trip_preserves_recovery_and_joint_days(tmp_path, last, recovered):
    ws = F.make_workspace(tmp_path, {"a": [0.0] * 80, "b": [0.0] * 80}, {"a": 1, "b": 0})
    for sid in ("a", "b"):
        ws.strategy(sid)["value_column"] = "nav"
        ws.rewrite_series(sid, [date(2024, 1, 1)] + ws.dates, [100, 89.78] + [last] * 79, "nav")
    report = _analyze(ws)
    metrics = report["scenarios"][0]["metrics"]
    joint = report["redundancy"]["returns"]["pairs"][0]["joint_drawdown"]
    days = 1 if recovered else 80
    assert metrics["max_drawdown"] == 0.1022
    assert metrics["underwater_sessions"] == metrics["longest_underwater"]["sessions"] == days
    assert joint["joint_drawdown_days"] == days
    assert metrics["recovery_date"] == ("2024-01-03" if recovered else None)
    assert metrics["episodes"][0]["recovery_date"] == ("2024-01-03" if recovered else "unrecovered")
    assert (metrics["unrecovered_at_end"] is None) == recovered


@pytest.mark.parametrize("last, first_wins", [(89.78, True), (89.77, False), (89.79, True)])
def test_nav_round_trip_ranks_equal_drawdowns_first(tmp_path, last, first_wins):
    ws = F.make_workspace(tmp_path, {"a": [0.0] * 3, "b": [0.0] * 3}, {"a": 1, "b": 0})
    for sid, navs in (("a", [100, 89.78, 100, last]), ("b", [100, 95, 100, 100])):
        ws.strategy(sid)["value_column"] = "nav"
        ws.rewrite_series(sid, [date(2024, 1, 1)] + ws.dates, navs, "nav")
    report = _analyze(ws)
    metrics = report["scenarios"][0]["metrics"]
    joint = report["redundancy"]["returns"]["pairs"][0]["joint_drawdown"]
    deepest = metrics["episodes"][0]
    peak, trough = ("2024-01-01", "2024-01-02") if first_wins else ("2024-01-03", "2024-01-04")
    assert metrics["peak_date"] == deepest["peak_date"] == peak
    assert metrics["trough_date"] == deepest["trough_date"] == trough
    assert metrics["max_drawdown"] == deepest["depth"] == pytest.approx(1 - min(89.78, last) / 100)
    assert metrics["recovery_date"] == ("2024-01-03" if first_wins else None)
    assert deepest["recovery_date"] == ("2024-01-03" if first_wins else "unrecovered")
    assert metrics["unrecovered_at_end"]["peak_date"] == "2024-01-03"
    assert joint["max_drawdown_interval_overlap_days"] == (1 if first_wins else 0)


@pytest.mark.parametrize("low", [0.01, 0.45])
def test_deep_nav_decline_preserves_the_recovery_in_both_paths(tmp_path, low):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.0] * 3, "b": [-0.05, 0.0, 0.1]},
        {"a": 1, "b": 0},
        extra={"tolerances": {"reconciliation_rel": 1e-14}},
    )
    ws.strategy("a")["value_column"] = "nav"
    ws.rewrite_series("a", [date(2024, 1, 1)] + ws.dates, [100, low, 100, low], "nav")
    report = _analyze(ws)
    metrics = report["scenarios"][0]["metrics"]
    assert metrics["recovery_date"] == "2024-01-03"
    assert metrics["unrecovered_at_end"]["peak_date"] == "2024-01-03"
    assert metrics["underwater_sessions"] == 2
    # B is still underwater on the day A recovers.
    joint = report["redundancy"]["returns"]["pairs"][0]["joint_drawdown"]
    assert joint["joint_drawdown_days"] == 1


def test_recovered_nav_stays_flat_over_a_month_and_stress_window(tmp_path):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.0] * 10, "b": [0.0] * 10},
        {"a": 0, "b": 1, "cash": 0},
        cash={"mode": "declared_zero", "note": "flat"},
        scenarios=[F.funded("f", "a", [{"from": "b", "to": "a", "weight": 1}])],
    )
    ws.strategy("a")["value_column"] = "nav"
    navs = [100] + [1e-11, 100, 100, 100, 100] * 2
    ws.rewrite_series("a", [date(2024, 1, 1)] + ws.dates, navs, "nav")
    ws.manifest["stress_windows"] = [
        {
            "id": "w",
            "label": "stress",
            "start": ws.dates[0].isoformat(),
            "end": ws.dates[4].isoformat(),
        }
    ]
    row = _analyze(ws)["scenarios"][1]
    metrics = row["metrics"]
    assert metrics["total_return"] == metrics["annualized_return"] == 0
    assert metrics["worst_month"]["value"] == 0
    stress = row["comparisons"]["cash_alternative"]["stress"]
    assert stress["windows"][0]["scenario_return"] == stress["normal_period_drag"] == 0


@pytest.mark.parametrize("policy", ["buy_and_hold", "daily"])
def test_repeated_prices_do_not_shift_a_later_recovery(tmp_path, policy):
    navs = [100, 90, 100] + [90.26, 90.51, 90.76, 90.01] * 50 + [100, 90]
    ws = F.make_workspace(
        tmp_path, {"a": [0.0] * (len(navs) - 1)}, {"a": 1}, rebalance={"policy": policy}
    )
    ws.strategy("a")["value_column"] = "nav"
    ws.rewrite_series("a", [date(2024, 1, 1)] + ws.dates, navs, "nav")
    m = _analyze(ws)["scenarios"][0]["metrics"]
    assert m["recovery_date"] == "2024-01-03"
    assert m["unrecovered_at_end"]["peak_date"] == ws.dates[-2].isoformat()
    assert m["underwater_sessions"] == 202


def test_near_ties_compare_with_the_deepest_loss_without_chaining():
    # Only the middle trough ties both neighbors. It is the first tied with the maximum.
    navs = [1, 0.9, 1, 0.9 - 7e-15, 1, 0.9 - 14e-15]
    dates = F.weekday_dates(date(2024, 1, 1), len(navs))
    metrics = MT.scenario_metrics(dates, navs, 252)
    assert RD._dd_interval(navs) == (2, 3)
    assert [e["peak_date"] for e in metrics["episodes"]] == [
        dates[i].isoformat() for i in (2, 4, 0)
    ]


def test_same_trough_counts_once_and_keeps_small_open_loss_outside_top_five():
    navs = [1] + [0.9, math.nextafter(0.9, 0), 1] * 5 + [1 - 2e-14]
    dates = F.weekday_dates(date(2024, 1, 1), len(navs))
    metrics = MT.scenario_metrics(dates, navs, 252)
    assert RD._dd_interval(navs) == (0, 1)
    assert [e["trough_date"] for e in metrics["episodes"]] == [d.isoformat() for d in dates[1:-1:3]]
    assert metrics["unrecovered_at_end"] == {
        "drawdown": 1 - navs[-1],
        "peak_date": dates[-2].isoformat(),
    }


@pytest.mark.parametrize("level", [1e-8, 1e8])
def test_recovered_peak_is_the_next_anchor_at_any_nav_scale(level):
    navs = [level, 0.95 * level, math.nextafter(level, 0), 0.8 * level]
    dates = F.weekday_dates(date(2024, 1, 1), len(navs))
    metrics = MT.scenario_metrics(dates, navs, 252)
    assert RD._dd_interval(navs) == (2, 3)
    assert metrics["peak_date"] == metrics["unrecovered_at_end"]["peak_date"] == "2024-01-03"
    assert metrics["episodes"][1]["recovery_date"] == "2024-01-03"
    assert metrics["underwater_sessions"] == 2


def test_round_off_does_not_create_a_flat_portfolio_drawdown(tmp_path):
    ws = F.make_workspace(
        tmp_path, {s: [0.0] * 50 for s in "abc"}, {"a": 0.13, "b": 0.29, "c": 0.58}
    )
    metrics = _analyze(ws)["scenarios"][0]["metrics"]
    assert metrics["underwater_sessions"] == 0
    assert metrics["episodes"] == []
    assert metrics["peak_date"] is metrics["trough_date"] is metrics["unrecovered_at_end"] is None


def test_round_off_allowance_does_not_reset_the_high_downward():
    navs = [1.0 - i * 1e-15 for i in range(101)]
    metrics = MT.scenario_metrics(F.weekday_dates(date(2024, 1, 1), len(navs)), navs, 252)
    assert metrics["underwater_sessions"] > 0
    assert metrics["unrecovered_at_end"]["drawdown"] == 1.0 - navs[-1]


@pytest.mark.parametrize(
    "first, second, concentrated",
    [
        (0.006, 0.006, False),
        (0.006, 0.006001, True),
        (1e-5, 1e-5, False),
        (1e-5, 1e-5 + 1e-13, True),
    ],
)
def test_crisis_concentration_requires_a_real_excess(tmp_path, first, second, concentrated):
    ws = F.make_workspace(
        tmp_path,
        {"a": [0.0] * 30, "b": [first] * 5 + [0.0] * 10 + [second] * 5 + [0.0] * 10},
        {"a": 1.0, "b": 0.0, "cash": 0.0},
        cash={"mode": "declared_zero", "note": "flat"},
        scenarios=[F.funded("f", "b", [{"from": "a", "to": "b", "weight": 0.2}])],
        rebalance={"policy": "daily"},
    )
    ws.manifest["stress_windows"] = [
        {
            "id": f"w{i}",
            "label": "stress",
            "start": ws.dates[i].isoformat(),
            "end": ws.dates[i + 4].isoformat(),
        }
        for i in (0, 15)
    ]
    report = _analyze(ws)
    stress = report["scenarios"][1]["comparisons"]["cash_alternative"]["stress"]
    assert stress["status"] == "verified"
    assert (stress["largest_window_share"] > 0.5) == concentrated
    assert stress["single_episode_concentration"]["status"] == "defined"
    assert stress["single_episode_concentration"]["flag"] is concentrated
    text = report["summary"]["crisis_and_drag"][0]["text"]
    assert ("concentrated in one episode" in text) == concentrated
