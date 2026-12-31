"""Check time boundaries with irregular observations, returns and full scenario CSVs."""

from __future__ import annotations

import hashlib
import json
from datetime import date

import pytest
from start_date_risk import analyze
from start_date_risk_engine import anniversary


def run(path, data, rows, column="nav", header="date,nav"):
    csv = path.parent / "series.csv"
    csv.write_text(header + "\n" + "\n".join(rows) + "\n")
    spec = data["scenarios"][0]["series"]
    spec.update(
        value_column=column, path=csv.name, sha256=hashlib.sha256(csv.read_bytes()).hexdigest()
    )
    path.write_text(json.dumps(data))
    return analyze(path)["scenarios"][0]


@pytest.mark.parametrize(
    ("anchor", "months", "end"),
    [
        ("2019-01-31", 1, "2019-02-28"),
        ("2019-02-28", 12, "2020-02-29"),
        ("2020-02-29", 12, "2021-02-28"),
        ("2019-01-30", 1, "2019-02-28"),
        ("2019-03-15", 3, "2019-06-15"),
    ],
)
def test_calendar_anniversaries(anchor, months, end):
    assert anniversary(date.fromisoformat(anchor), months).isoformat() == end


def test_frozen_windows_and_distinct_recovery_at_cutoff(sample):
    path, data = sample(fee=0)
    dates = data["calendar"]
    data["starts"] = dates[:1]
    rows = [f"{d},{v}" for d, v in zip(dates, [100, 120, 90, 95, 100, 75] + [80] * 9)]
    data["as_of"] = dates[3]
    early = run(path, data, rows)
    first = early["windows"][0]
    assert first["net_return"] == -0.05 and first["max_drawdown"] == 0.25
    assert first["recovered"] is None and first["recovery_days"] is None
    assert early["cutoff_counts"]["unrecovered"] == 1
    data["as_of"] = dates[-1]
    later = run(path, data, rows)
    assert later["windows"][0] == first
    assert later["windows"][1]["recovered"] == dates[4]
    assert later["cutoff_counts"]["unrecovered"] == 0
    assert later["cutoff_counts"]["below_opening"] == 1
    assert later["through_cutoff"][0]["status"] == "recovered"
    rows[4] = dates[4] + ",500"
    assert run(path, data, rows)["windows"][0] == first


def test_gap_preserves_prior_horizon_and_does_not_hide_later_valid_start(sample):
    path, data = sample()
    dates = data["calendar"]
    data["starts"] = [dates[0], dates[6]]
    rows = [f"{d},100" for i, d in enumerate(dates) if i != 4]
    result = run(path, data, rows)
    assert [r["status"] for r in result["windows"]] == [
        "complete",
        "missing_data",
        "missing_data",
        "complete",
        "complete",
        "incomplete",
    ]
    assert result["windows"][1]["missing_on"] == dates[4]
    assert result["windows"][1]["max_drawdown"] is None
    assert result["cutoff_counts"]["missing_data"] == 1
    assert result["summary"][2]["loss_frequency"] is None
    assert result["summary"][2]["worst_net_return"] is None
    assert result["summary"][2]["missing_data"] == result["summary"][2]["incomplete_starts"] == 1
    assert not result["summary"][0]["overlapping_windows"]


def test_scenario_nav_or_return_explicit_selection(sample):
    path, data = sample(fee=0)
    dates = data["calendar"]
    header = "date,nav,net_return,nav_before_incremental_costs,incremental_cost,turnover_one_way"
    rows = [f"{dates[0]},1000,,1000,0,0", f"{dates[1]},1100,0.04,1100,0,0"]
    rows.extend(f"{d},1100,0,1100,0,0" for d in dates[2:])
    nav = run(path, data, rows, header=header)
    net = run(path, data, rows, "net_return", header)
    assert nav["windows"][0]["net_return"] == 0.1
    assert net["windows"][0]["net_return"] == 0.04
    assert net["windows"][3]["net_return"] == 0
    assert net["windows"][3]["max_drawdown"] == 0
    assert net["summary"][0]["flat_starts"] == 1


def test_fee_conventions_wipeout_and_fee_timing(sample):
    path, data = sample(fee=10)
    dates = data["calendar"]
    data["fixed_fee"]["dates"] = dates[:2]
    rows = [f"{d},{0.1 if d == dates[2] else 0}" for d in dates[1:]]

    def first():
        return run(path, data, rows, "net_return", "date,net_return")["windows"][0]

    assert first()["ending_capital"] == 1089
    assert first()["fees_deducted"] == 10
    data["fixed_fee"]["included"] = True
    assert first()["ending_capital"] == 1100 and first()["fees_deducted"] == 0
    rows[0] = f"{dates[1]},-1"
    assert first()["net_return"] == -1 and first()["max_drawdown"] == 1


def test_missing_replays_no_paired_denominator(sample):
    path, data = sample()
    data["scenarios"].append({"id": "cash", "mode": "new_account", "replays": []})
    path.write_text(json.dumps(data))
    report = analyze(path)
    assert report["scenarios"][1]["summary"][0]["missing_replays"] == 3
    for pair in report["comparisons"]:
        assert pair["eligible_starts"] == []
        assert pair["median_b_minus_a"] is None
        assert pair["a_summary"]["loss_frequency"] is None
        assert pair["b_summary"]["median_net_return"] is None


def test_last_close_before_anniversary_and_no_early_win(sample):
    path, data = sample()
    dates = data["calendar"]
    data["calendar"][3] = "2019-04-29"
    rows = [f"{d},1000" for d in dates]
    data["as_of"] = "2019-04-29"
    data["starts"] = dates[:1]
    assert run(path, data, rows)["windows"][0]["status"] == "incomplete"
    data["as_of"] = "2019-04-30"
    assert run(path, data, rows)["windows"][0]["end"] == "2019-04-29"


def test_loss_of_opening_base_is_consistent_across_columns(sample):
    path, data = sample(fee=0)
    dates = data["calendar"]
    nav_rows = [f"{d},{100 if i == 0 else 0}" for i, d in enumerate(dates)]
    nav = run(path, data, nav_rows)
    net_rows = [f"{d},{-1 if i == 1 else 0}" for i, d in enumerate(dates) if i]
    net = run(path, data, net_rows, "net_return", "date,net_return")
    assert nav["windows"] == net["windows"]
    assert nav["windows"][0]["net_return"] == -1
    assert nav["windows"][3]["status"] == "missing_data"
    data["starts"] = dates[2:3]
    nav_rows[2] = dates[2] + ",1"
    with pytest.raises(ValueError, match="depleted"):
        run(path, data, nav_rows)


def test_small_losses_are_not_rounded_to_flat(sample):
    path, _ = sample(capital=1e24, fee=1e-6)
    row = analyze(path)["scenarios"][0]["windows"][0]
    assert row["fees_deducted"] == 3e-6 and row["net_return"] == -3e-30
    path, data = sample(fee=0)
    dates = data["calendar"]
    rows = [f"{d},{'-1e-30' if d == dates[1] else '0'}" for d in dates[1:]]
    stats = run(path, data, rows, "net_return", "date,net_return")
    assert stats["windows"][0]["net_return"] == -1e-30
    assert stats["summary"][0]["losing_starts"] == 1


@pytest.mark.parametrize("reverse", [True, False])
def test_history_file_cannot_double_as_a_new_account(sample, reverse):
    path, data = sample()
    replay = {
        "start": data["starts"][0],
        "opening_capital": 1000,
        "positions": "cash",
        "funding": "no borrowing",
        "execution": "no fills",
        "series": data["scenarios"][0]["series"],
    }
    data["scenarios"].append({"id": "fresh", "mode": "new_account", "replays": [replay]})
    if reverse:
        data["scenarios"].reverse()
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="reuse"):
        analyze(path)
