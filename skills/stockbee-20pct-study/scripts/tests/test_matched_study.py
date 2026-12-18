import copy
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import winner_loser_pattern_miner as miner


def panel():
    days = [str(date(2020, 1, 1) + timedelta(days=n)) for n in range(31)]
    ids = ["A", "B", "C", "D", "E", "F"]
    roster = [
        dict(
            security_id=s,
            start_date=days[0],
            end_date="",
            member_since=days[0],
            industry="solo" if s == "D" else "industry",
        )
        for s in ids
    ]
    master = {s: dict(listing_date=days[0], delisting_date="") for s in ids}
    bars = {s: {day: (100, 100, 100, 100) for day in days} for s in ids}
    for s, price in zip(ids, [120, 90, 95, 130, 110, 70]):
        bars[s][days[25]] = (100, price, 100, 100)
    bars["F"][days[20]] = (100, 100, 300, 100)
    return (
        days,
        roster,
        master,
        bars,
        [],
        {"inputs": {"input_hash": "panel"}, "check_hash": "pin", "status": "PASS"},
    )


def test_pre_move_and_selection_history():
    data = panel()
    result = miner.study(data)
    assert result["memberships"] == 12 and len(result["windows"]) == 2
    first = result["windows"][0]
    assert first["pairs"] == [
        dict(winner="A", control="B", distance=0, eligible_controls=2),
        dict(winner="D", control=None, distance=None, eligible_controls=0),
    ]
    assert first["members"]["C"]["label"] == "loss"
    assert first["members"]["E"]["label"] == "nonwinner"
    assert result["research_only"]
    changed = copy.deepcopy(data)
    changed[3]["A"][data[0][25]] = (100, 200, 50000, 90000)
    updated = miner.study(changed)["windows"][0]
    assert first["members"]["A"]["features"] == updated["members"]["A"]["features"]
    assert first["pairs"] == updated["pairs"]


def test_ambiguous_and_missing_are_not_controls():
    data = panel()
    days, _, master, bars, *_ = data
    bars["A"][days[15]] = (100, 80, 100, 100)
    master["B"]["delisting_date"] = days[25]
    del bars["C"][days[22]]
    rows = miner.cohort(data, 20)
    assert rows["A"]["label"] == "ambiguous_onset"
    assert rows["B"]["label"] == "terminal_unresolved"
    assert rows["C"]["label"] == "missing_outcome"
    assert miner.match(rows)[0]["control"] is None


def test_duplicate_window_or_membership():
    data = panel()
    data[1].append(data[1][0])
    with pytest.raises(ValueError, match="Overlapping"):
        miner.study(data)
    data[0].append(data[0][-1])
    with pytest.raises(ValueError, match="unique"):
        miner.study(data)


@pytest.mark.parametrize(
    "key,value", [("market_cap", 201), ("volatility", 0.021), ("momentum", 0.11)]
)
def test_calipers(key, value):
    a = dict(market_cap=100, volatility=0, momentum=0)
    assert miner.distance(a, {**a, key: value}) is None


def test_study_retains_pin_and_empty_contrast():
    data = panel()
    data[3]["A"][data[0][25]] = (100, 105, 100, 100)
    result = miner.study(data)
    assert result["check_hash"] == "pin" and result["panel_hash"] == "panel"
    assert result["matched"] == 0
    assert result["mean_paired_differences"]["volume_ratio"] is None


@pytest.mark.parametrize("extra, count", [(0, 2), (1e-10, 0)])
def test_inclusive_momentum_limit(extra, count):
    data = panel()
    days, _, _, bars, *_ = data
    for j in range(21):
        bars["A"][days[j]] = (100, 100 + 0.5 * j + (extra if j == 20 else 0), 100, 100)
    bars["A"][days[25]] = (100, 132 if not extra else 133, 100, 100)
    pair = miner.study(data)["windows"][0]["pairs"][0]
    assert pair["winner"] == "A"
    assert pair["eligible_controls"] == count
