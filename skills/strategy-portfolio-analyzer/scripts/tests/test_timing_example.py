"""Check the fictional two-return example against hand-computed USD amounts."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import portfolio_analyzer as CLI
import pytest

EXAMPLE = Path(__file__).resolve().parents[2] / "assets" / "examples" / "allocation-timing"


@pytest.fixture
def report(tmp_path):
    args = ["--manifest", str(EXAMPLE / "manifest.json")]
    assert CLI.main(["validate", *args]) == 0
    output = ["--output-dir", str(tmp_path), "--audit-trail", "never"]
    assert CLI.main(["analyze", *args, *output]) == 0
    (path,) = tmp_path.glob("*/analysis.json")
    return path


def test_allocation_timing_example_cli(report):
    actual = json.loads(report.read_text(encoding="utf-8"))["allocation_timing"]
    expected = json.loads((EXAMPLE / "expected.json").read_text(encoding="utf-8"))
    assert actual["fixed_scenario_id"] == expected["fixed_scenario_id"]
    assert actual["average_weights"] == expected["average_weights"]

    # 1% on trades in a. Only the second return earns the cash yield after the switch.
    # Fixed:     (1150 - 0.375) * (0.75 * 0.8 + 0.25 * 1.02)
    # Hindsight: ((1000 - 2.5) * 1.1 - 0.49875) * (0.5 * 0.8 + 0.5 * 1.02)
    # Recorded:  ((1000 - 2.5) * 1.2 - 11.97) * 1.02
    for section in ("policies", "comparisons"):
        assert actual[section].keys() == expected[section].keys()
        for name, fields in expected[section].items():
            row = actual[section][name]
            assert row["retrospective"] is fields["retrospective"]
            for field, value in fields.items():
                if field != "retrospective":
                    assert row[field] == pytest.approx(value, abs=1e-9, rel=0), (name, field)


def timing_rows(report, filename, name="recorded"):
    key = "comparison" if filename == "attribution.csv" else "policy"
    with (report.parent / "timing" / filename).open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len({(row["date"], row[key]) for row in rows}) == 9
    for row in rows:
        assert row["retrospective"] == ("true" if "hindsight" in row[key] else "false")
    return {row["date"]: row for row in rows if row[key] == name}


def test_switch_at_close_only_affects_next_interval(report):
    anchor, switch, end = "2001-02-05", "2001-02-06", "2001-02-07"
    nav = timing_rows(report, "nav.csv")
    weights = timing_rows(report, "weights.csv")
    trades = timing_rows(report, "turnover.csv")
    gap = timing_rows(report, "attribution.csv", "recorded_minus_fixed")

    assert float(nav[anchor]["nav"]) == 1000
    assert float(nav[anchor]["nav_post"]) == 997.5
    assert float(trades[anchor]["incremental_cost"]) == 2.5
    assert float(weights[switch]["start_weight_a"]) == 1
    assert float(weights[switch]["end_weight_a"]) == 0
    assert float(weights[end]["start_weight_cash"]) == 1
    assert float(trades[switch]["trade_a"]) == pytest.approx(-1197)
    assert float(trades[switch]["cost_a"]) == pytest.approx(11.97)
    assert float(trades[switch]["cost_cash"]) == 0
    assert float(nav[switch]["nav_post"]) == pytest.approx(1185.03)
    assert float(nav[end]["net_return"]) == pytest.approx(0.02)

    # The second gross difference is the avoided loss on 862.5 in a, plus
    # cash yield on 1200 instead of 287.5. Fees and their carry reduce the gap.
    assert float(gap[anchor]["wealth_difference"]) == -2.5
    assert float(gap[switch]["wealth_difference"]) == pytest.approx(35.405)
    assert float(gap[end]["gross_pnl_a"]) == pytest.approx(172.5)
    assert float(gap[end]["gross_pnl_cash"]) == pytest.approx(18.25)
    assert float(gap[end]["cost_carry_difference"]) == pytest.approx(0.353775)
    assert float(gap[end]["wealth_difference"]) == pytest.approx(225.801225)
