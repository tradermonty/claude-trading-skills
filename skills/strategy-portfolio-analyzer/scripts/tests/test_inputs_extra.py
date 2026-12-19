"""Optional inputs: sessions calendar, cash series, passive control, sectors, selection record.

Acceptance mapping (PR 1):

| Requirement | Test |
|---|---|
| explicit cash return assumption: a declared zero yield is distinct from missing data | test_cash_series_is_validated_like_a_strategy, test_declared_zero_cash_is_labeled |
| optional sector exposures and stress windows | test_sector_exposures_used_without_holdings, test_stress_window_counts_in_report |
| a sessions calendar artifact is bound by hash | test_sessions_calendar_artifact |
| the analyzer records but never makes a selection | test_selection_is_recorded_not_computed |
| rows after the window end are not used | test_rows_after_window_end_are_ignored |
"""

from __future__ import annotations

import json
from datetime import date

import portfolio_analyzer as CLI
import spa_manifest as M
import spa_report as R
from spa_fixtures import (
    funded,
    issue_workspace,
    make_workspace,
    prev_weekday,
    sha256_file,
    strategy_entry,
    synthetic_returns,
    weekday_dates,
)


def load_ok(ws):
    model, errors = M.load(str(ws.path))
    assert errors == [], errors
    return model


def test_declared_zero_cash_is_labeled(tmp_path):
    report = R.build_analysis(load_ok(issue_workspace(tmp_path))).report
    assert report["assumptions"]["cash"]["label"] == "declared zero yield"
    cash = [s for s in report["strategies"] if s["id"] == "cash"][0]
    assert cash["declared_zero_yield"] is True


def test_cash_series_is_validated_like_a_strategy(tmp_path):
    n = 40
    ws = make_workspace(
        tmp_path,
        {"eq": synthetic_returns(1, n, 0.0005, 0.01), "tbill": [0.0001] * n},
        {"eq": 0.9, "tbill": 0.1},
        roles={"tbill": "cash"},
        cash={"mode": "series", "strategy_id": "tbill"},
    )
    model = load_ok(ws)
    assert model.cash_id == "tbill" and model.sleeve_ids == ["eq", "tbill"]
    base = R.build_analysis(model).report["scenarios"][0]
    assert base["metrics"]["excess_vs_cash"] is not None
    ws.rewrite_series("tbill", ws.dates[1:], [0.0001] * (n - 1))
    errors = M.load(str(ws.path))[1]
    assert errors and all(
        e["code"].startswith("series_invalid:tbill") or e["code"] == "window_mismatch"
        for e in errors
    )


def test_cash_series_role_mismatch_rejected(tmp_path):
    ws = make_workspace(
        tmp_path,
        {"eq": synthetic_returns(1, 30, 0.0005, 0.01), "tbill": [0.0001] * 30},
        {"eq": 0.9, "tbill": 0.1},
        cash={"mode": "series", "strategy_id": "tbill"},
    )
    assert "field_invalid:cash" in [e["code"] for e in M.load(str(ws.path))[1]]


def test_sector_exposures_used_without_holdings(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["sector_exposures"] = [
        {
            "strategy_id": "equity",
            "as_of": ws.manifest["window"]["start"],
            "exposures": {"Tech": 0.7, "Fin": 0.3},
        }
    ]
    ws.save()
    report = R.build_analysis(load_ok(ws)).report
    base = [s for s in report["scenarios"] if s["id"] == "base"][0]
    conc = base["holdings_concentration"]
    assert conc["sectors"]["Tech"] == 0.6 * 0.7
    assert conc["lower_bound"] is True  # the diversifier sleeve has no look-through data


def test_stress_window_counts_in_report(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["stress_windows"] = [
        {
            "id": "w1",
            "label": "dip",
            "start": ws.dates[10].isoformat(),
            "end": ws.dates[19].isoformat(),
        }
    ]
    ws.save()
    report = R.build_analysis(load_ok(ws)).report
    funded_row = [s for s in report["scenarios"] if s["id"] == "funded"][0]
    stress = funded_row["comparisons"]["cash_alternative"]["stress"]
    assert stress["windows"][0]["days"] == 10 and stress["normal_days"] == 70
    assert "w1" in json.dumps(report["summary"]["crisis_and_drag"])


def test_sessions_calendar_artifact(tmp_path):
    ws = issue_workspace(tmp_path)
    sessions = [prev_weekday(ws.dates[0])] + list(ws.dates) + weekday_dates(date(2024, 6, 1), 3)
    path = tmp_path / "sessions.csv"
    path.write_text("date\n" + "\n".join(d.isoformat() for d in sessions) + "\n", encoding="utf-8")
    ws.manifest["calendar"] = {
        "kind": "sessions_artifact",
        "path": "sessions.csv",
        "sha256": sha256_file(path),
    }
    ws.save()
    model = load_ok(ws)
    assert model.calendar.kind == "sessions_artifact"
    ws.manifest["calendar"]["sha256"] = "0" * 64
    ws.save()
    assert "sha256_mismatch" in [e["code"] for e in M.load(str(ws.path))[1]]


def test_selection_is_recorded_not_computed(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["selection"] = {
        "selected_scenario_id": "funded",
        "selection_rule": "lowest drawdown",
        "rationale": None,
    }
    ws.save()
    report = R.build_analysis(load_ok(ws)).report
    assert report["selection"]["selected_scenario_id"] == "funded"
    assert "never selects" in report["selection"]["note"]
    ws.manifest["selection"]["selected_scenario_id"] = "nope"
    ws.save()
    assert "field_invalid:selection" in [e["code"] for e in M.load(str(ws.path))[1]]


def test_rows_after_window_end_are_ignored(tmp_path):
    n = 40
    ws = make_workspace(
        tmp_path,
        {"a": synthetic_returns(1, n, 0.0005, 0.01), "b": synthetic_returns(2, n, 0.0002, 0.005)},
        {"a": 0.5, "b": 0.5},
    )
    cut = ws.dates[29]
    ws.manifest["window"]["end"] = cut.isoformat()
    ws.manifest["as_of"] = cut.isoformat()
    ws.save()
    model = load_ok(ws)
    assert model.dates[-1] == cut and len(model.dates) == 31


def test_holdings_detail_flag_writes_private_file(tmp_path, capsys):
    ws = issue_workspace(tmp_path / "in")
    p = tmp_path / "in" / "h.csv"
    p.write_text("instrument_id,weight\nAAA,0.6\nBBB,0.4\n", encoding="utf-8")
    ws.manifest["holdings"] = [
        {
            "strategy_id": "equity",
            "as_of": ws.manifest["window"]["start"],
            "path": "h.csv",
            "sha256": sha256_file(p),
        }
    ]
    ws.save()
    out = tmp_path / "out"
    assert CLI.main(["analyze", "--manifest", str(ws.path), "--output-dir", str(out)]) == 0
    folder = capsys.readouterr().out.strip()
    assert not (out / folder.split("/")[-1] / "holdings_detail.json").exists()
    assert (
        CLI.main(
            ["analyze", "--manifest", str(ws.path), "--output-dir", str(out), "--holdings-detail"]
        )
        == 0
    )
    detail = json.loads((out / folder.split("/")[-1] / "holdings_detail.json").read_text())
    assert detail["snapshots"]["equity"]["weights"]["AAA"] == 0.6 and "private" in detail["note"]


def test_extra_strategy_helper_signature():
    assert callable(strategy_entry) and callable(funded)
