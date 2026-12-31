"""Check the fictional 40-session example against hand-computed results."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import portfolio_analyzer as CLI
from spa_fixtures import weekday_dates

EXAMPLE = Path(__file__).resolve().parents[2] / "assets" / "examples" / "joint-activity"


def test_example_inputs_follow_the_three_blocks():
    dates = weekday_dates(date(2001, 2, 2), 41)
    flags = ["start_date,date,strategy_id,active"]
    series = {"a": ["date,net_return"], "b": ["date,net_return"]}
    for i, (start, end) in enumerate(zip(dates, dates[1:])):
        sign = "0.01" if i % 2 == 0 else "-0.01"
        for sid, active in (("a", i < 16 or i >= 32), ("b", i >= 16)):
            flags.append(f"{start},{end},{sid},{int(active)}")
            series[sid].append(f"{end},{sign if active else '0.0'}")
    assert (EXAMPLE / "activity.csv").read_text(encoding="utf-8").splitlines() == flags
    for sid, rows in series.items():
        assert (EXAMPLE / "series" / f"{sid}.csv").read_text(encoding="utf-8").splitlines() == rows


def test_joint_activity_example_cli(tmp_path):
    # In percentage points both means are zero. The cross-product is 8 and
    # both sums of squares are 24, so r = 8/24 overall and 8/8 when both trade.
    args = ["--manifest", str(EXAMPLE / "manifest.json"), "--output-dir", str(tmp_path)]
    assert CLI.main(["analyze", *args]) == 0
    report = json.loads(next(tmp_path.glob("*/analysis.json")).read_text(encoding="utf-8"))
    expected = json.loads((EXAMPLE / "expected.json").read_text(encoding="utf-8"))
    evidence = report["redundancy"]
    assert evidence["activity"]["pairs"] == [expected]
    (full,) = evidence["returns"]["pairs"]
    assert full["correlation"] == {"n": 40, **expected["all"]["correlation"]}
    assert full["joint_losses"]["both_negative_days"] == 4
