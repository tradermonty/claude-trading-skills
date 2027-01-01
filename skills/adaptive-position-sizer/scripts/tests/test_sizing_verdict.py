"""Adversarial holdouts for the incremental-value checks in PR #1424."""

import csv
import json
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from adaptive import evaluate, report
from aps_evidence import CONTROLS, constant_multiplier, decide
from aps_inputs import load_study
from aps_replay import replay

EXAMPLE = Path(__file__).resolve().parents[2] / "assets" / "example"


def _study(tmp_path, *, capped=False, small_rule=False):
    """Keep the example's training history. Price the fixed holdout independently."""
    folder = shutil.copytree(EXAMPLE, tmp_path / "study")
    path = folder / "study.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    config["strategy"].update(version="pair.v2", entry="Quoted entries", stop="Recorded stops")
    config.update(rule_low=91 if small_rule else 0, rule_high=99 if small_rule else 100)
    if capped:
        config["max_position_pct"] = 11
    path.write_text(json.dumps(config), encoding="utf-8")

    def read(name):
        with (folder / name).open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    signals, outcomes, reference = map(read, ("signals.csv", "outcomes.csv", "reference.csv"))
    exits = {row["signal_id"]: row for row in outcomes}
    start = config["folds"][-1]
    nav = Decimal(config["capital"])
    for i, day in enumerate(row for row in reference if row["date"] >= start):
        a, b = sorted(
            (s for s in signals if s["decision_at"][:10] == day["date"]),
            key=lambda s: int(s["priority"]),
        )
        a["strength"] = "90"
        exits[a["signal_id"]]["exit_price"] = "101.50"
        if capped:
            b.update(entry="1000", stop="848", strength="50")
            exits[b["signal_id"]]["exit_price"] = str(935 + 10 * (i % 4))
        else:
            b["strength"] = "10"
            exits[b["signal_id"]]["exit_price"] = str(97 + i % 4)

        # The 1x account never binds. Charge A's entry before sizing B.
        first = nav // 1000
        distance = Decimal(b["entry"]) - Decimal(b["stop"])
        second = (nav - first * Decimal(".015")) * Decimal(".005") // distance
        for signal, shares in ((a, first), (b, second)):
            entry = Decimal(signal["entry"])
            price = Decimal(exits[signal["signal_id"]]["exit_price"])
            fees = Decimal(".01") + Decimal(".0001") * (entry + price)
            nav += shares * (price - entry - fees)
        day["nav"] = str(nav)

    for name, rows in (("signals", signals), ("outcomes", outcomes), ("reference", reference)):
        with (folder / f"{name}.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    plan, orders, marks, ref = load_study(folder)
    result, runs = evaluate(plan, orders, marks, ref)
    assert result["reference_max_error"] == 0
    assert result["interval"]["lower"] > 0
    return config, [s for s in orders if s["decision_at"][:10] >= start], marks, result, runs


def test_intermediate_constant_reproduces_all_fills_and_daily_accounts(tmp_path):
    c, held, marks, result, runs = _study(tmp_path, capped=True)
    assert len(held) == 40

    def fills(rows):
        return [(r["signal_id"], r["shares"], r["costs"]) for r in rows]

    for size in (1.10, 1.19):
        orders, days = replay(
            held, c["sessions"][-20:], marks, c, {s["signal_id"]: size for s in held}
        )
        assert fills(orders) == fills(runs["ridge"][0][-40:])
        assert days == runs["ridge"][1][-20:]
    assert result["decision"] == "KEEP_FIXED"
    assert "constant_multiplier" in result["reasons"]
    assert "single fixed multiplier" in report(result)
    bounds = result["constant_multiplier"]
    assert bounds["feasible"] is True
    assert bounds["lower_inclusive"] == pytest.approx(1.10)
    assert bounds["upper_exclusive"] == pytest.approx(1.2139237479158578)


def test_comparison_requires_rule_risk_parity(tmp_path):
    c, _, _, result, _ = _study(tmp_path, small_rule=True)
    metrics = result["folds"][c["folds"][-1]]
    model, rule = metrics["ridge"]["risk_pct"], metrics["rule"]["risk_pct"]
    assert abs(model / rule - 1) > c["risk_tolerance"]
    assert result["decision"] == "INCONCLUSIVE"
    assert "risk_mismatch_rule" in result["reasons"]
    assert result["risk_gap_pct_points"]["rule"] == pytest.approx(model - rule)


def test_same_opportunities_can_advance_against_risk_matched_rule(tmp_path):
    # Only the rule boundaries change relative to the mismatched control above.
    _, _, _, result, _ = _study(tmp_path)
    assert result["decision"] == "FORWARD_TEST_CANDIDATE"
    assert result["constant_multiplier"]["feasible"] is False


def test_cap_tie_and_blocked_rows_do_not_impose_upper_bounds():
    row = dict(shares=3, capacity_shares=3, base_risk_dollars="10", risk_per_share="5")
    blocked = dict(row, shares=0, capacity_shares=0)
    assert constant_multiplier([row, blocked]) == {
        "feasible": True,
        "lower_inclusive": 1.5,
        "upper_exclusive": None,
    }


@pytest.mark.parametrize(("distance", "feasible"), [("0.3", False), ("0.30000000000000001", True)])
def test_zero_fill_upper_bound_is_strict_even_at_sub_float_precision(distance, feasible):
    # Three shares require m >= 1. A fallback that could have funded one
    # share requires m < distance / 0.3 to remain at zero.
    filled = dict(shares=3, capacity_shares=4, base_risk_dollars="0.3", risk_per_share="0.1")
    missed = dict(filled, shares=0, risk_per_share=distance, ridge_fallback="missing")
    assert constant_multiplier([filled, missed])["feasible"] is feasible
    assert constant_multiplier([missed, filled])["feasible"] is feasible


@pytest.mark.parametrize("control", CONTROLS)
def test_risk_tolerance_is_inclusive_but_zero_control_is_inconclusive(control):
    config = json.loads((EXAMPLE / "study.json").read_text(encoding="utf-8"))
    base = dict(risk_pct=0.55, signals=100, missed=0, sessions=100, sharpe=0.7, max_drawdown=0.15)
    metrics = {k: base.copy() for k in CONTROLS}
    metrics["ridge"] = dict(base, sharpe=1.5)
    for risk in (0.5, 0.499999, 0):
        metrics[control]["risk_pct"] = risk
        verdict = decide(metrics, {"lower": 0.1}, config, 1, True)
        if risk == 0.5:
            assert verdict == ("FORWARD_TEST_CANDIDATE", [])
        else:
            assert verdict == ("INCONCLUSIVE", [f"risk_mismatch_{control}"])
