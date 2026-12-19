"""PR 1087 regression cases for calendar boundaries, cash fees and echoed keys."""

from __future__ import annotations

import json
from datetime import date, timedelta

import portfolio_analyzer as CLI
import pytest
import spa_fixtures as F
import spa_manifest as M
import spa_report as R


def analysis(ws):
    ws.save()
    model, errors = M.load(str(ws.path))
    assert errors == []
    return R.build_analysis(model)


@pytest.mark.parametrize("absence", ["explained_gaps", "holidays"])
def test_month_end_across_more_than_sixty_days_without_returns(tmp_path, absence):
    first, last = date(2024, 1, 31), date(2024, 4, 1)
    returns = {"a": [0.1, -0.1], "b": [0.0, 0.0]}
    ws = F.make_workspace(
        tmp_path,
        returns,
        {"a": 0.5, "b": 0.5},
        first=first,
        rebalance={"policy": "calendar", "frequency": "month_end"},
    )
    for sid, values in returns.items():
        ws.rewrite_series(sid, [first, last], values)
    ws.manifest["window"]["end"] = ws.manifest["as_of"] = last.isoformat()
    missing = [
        day.isoformat()
        for day in (first + timedelta(days=i) for i in range(1, (last - first).days))
        if day.weekday() < 5
    ]
    ws.manifest["calendar"][absence] = (
        missing if absence == "holidays" else [{"date": d, "reason": "outage"} for d in missing]
    )
    an = analysis(ws)
    assert an.report["assumptions"]["rebalance_return_indices"] == [1]
    assert an.sims["base"]["nav"][-1] == pytest.approx(99.75)


@pytest.mark.parametrize("closed_days", [59, 60, 90])
def test_coverage_through_long_weekday_closure(tmp_path, closed_days):
    ws = F.make_workspace(
        tmp_path, {"equity": [0.01, 0.02]}, {"equity": 1.0}, first=date(2024, 1, 30)
    )
    last = date(2024, 1, 31)
    end = last + timedelta(days=closed_days)
    ws.manifest["window"]["end"] = ws.manifest["as_of"] = end.isoformat()
    holidays = [
        day.isoformat()
        for day in (last + timedelta(days=i) for i in range(1, closed_days + 1))
        if day.weekday() < 5
    ]
    ws.manifest["calendar"]["holidays"] = holidays
    assert analysis(ws).model.dates[-1] == last

    # If Feb 1 was a session, the same series really is missing its final return.
    holidays.remove("2024-02-01")
    ws.save()
    _, errors = M.load(str(ws.path))
    assert [e["code"] for e in errors] == ["series_invalid:equity:coverage"]


@pytest.mark.parametrize(("overrides", "cost"), [({}, 0.01), ({"cash": 5}, 0.015)])
def test_declared_zero_cash_has_its_own_turnover_rate(tmp_path, overrides, cost):
    ws = F.issue_workspace(tmp_path)
    ws.manifest["costs"]["incremental_turnover_bps"] = {"default": 10, "by_strategy": overrides}
    an = analysis(ws)
    assert an.sims["alt-cash-funded"]["costs"][0] == pytest.approx(cost)
    assert an.sims["funded"]["costs"][0] == pytest.approx(0.02)


@pytest.mark.parametrize("unknown", ["cash", "missing"])
def test_fee_override_needs_an_actual_sleeve(tmp_path, unknown):
    ws = F.make_workspace(tmp_path, {"a": [0.0] * 3}, {"a": 1.0})
    ws.manifest["costs"]["incremental_turnover_bps"]["by_strategy"] = {unknown: 5}
    ws.save()
    _, errors = M.load(str(ws.path))
    assert [e["code"] for e in errors] == ["field_invalid:costs.incremental_turnover_bps"]


@pytest.mark.parametrize("path", ["manifest.keys", "sector_exposures[0].exposures"])
def test_echoed_keys_must_encode_as_utf8(tmp_path, capsys, path):
    ws = F.issue_workspace(tmp_path)
    key = "tech\ud800"
    if path == "manifest.keys":
        ws.manifest[key] = 1
    else:
        ws.manifest["sector_exposures"] = [
            {"strategy_id": "equity", "as_of": "2024-01-01", "exposures": {key: 1}}
        ]
    ws.save()
    args = ["--manifest", str(ws.path)]
    assert CLI.main(["validate", *args]) == 2
    errors = json.loads(capsys.readouterr().out)["errors"]
    assert [e["path"] for e in errors] == [path]
    out = tmp_path / "output"
    assert CLI.main(["analyze", *args, "--output-dir", str(out)]) == 2
    assert path in capsys.readouterr().err
    assert not out.exists()


def test_blank_sector_exposure_cannot_count_as_a_classification(tmp_path):
    ws = F.issue_workspace(tmp_path)
    ws.manifest["sector_exposures"] = [
        {"strategy_id": "equity", "as_of": "2024-01-01", "exposures": {"  ": 1.0}}
    ]
    ws.save()
    _, errors = M.load(str(ws.path))
    assert [e["path"] for e in errors] == ["sector_exposures[0].exposures"]


@pytest.mark.parametrize("common", [False, True])
def test_truncation_cannot_hide_a_non_session_return_anchor(tmp_path, common):
    ws = F.make_workspace(tmp_path, {"a": [0.0] * 4}, {"a": 1.0}, first=date(2024, 1, 8))
    ws.manifest["window"]["start"] = "2024-01-09"
    if common:
        ws.manifest["alignment"] = {
            "mode": "common_window",
            "requested_by_user": True,
            "reason": "later comparison start",
        }
    assert ws.strategy("a")["start_date"] == "2024-01-05"
    assert analysis(ws).model.dates[0] == date(2024, 1, 9)
    ws.strategy("a")["start_date"] = "2024-01-07"
    ws.save()
    _, errors = M.load(str(ws.path))
    assert [(e["code"], e["path"]) for e in errors] == [
        ("anchor_not_session", "strategies[0].start_date")
    ]
