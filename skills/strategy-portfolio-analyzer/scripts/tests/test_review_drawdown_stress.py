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
