"""Paired replay regressions on a fictional, fixed ledger, with no live prices."""

from __future__ import annotations

import json
import sys
from hashlib import sha256
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
from replay_execution import main


def scenario(*, delay=0, cash=1000, skip=False, fee=0, payer="external", dates=("2025-01-07",)):
    return {
        "delay_seconds": delay,
        "settled_cash": cash,
        "skip_order_ids": ["entry"] if skip else [],
        "fixed_fee": {
            "included": False,
            "amount": fee,
            "dates": list(dates) if fee else [],
            "charge_ids": [f"fee-{i}" for i in range(len(dates))] if fee else [],
            "paid_by": payer,
        },
    }


@pytest.fixture
def plan():
    return json.loads((SKILL / "assets/demo.json").read_text())


def study(tmp_path, plan, *pairs, invalid=False, name="out"):
    tape, cases, out = tmp_path / "tape.json", tmp_path / "cases.json", tmp_path / name
    tape.write_text(json.dumps(plan))
    cases.write_text(
        json.dumps(
            {
                "schema": "execution_comparison/1.0",
                "conditions": [
                    {"id": f"case-{i}", "a": a, "b": b} for i, (a, b) in enumerate(pairs)
                ],
            }
        )
    )
    status = main(["--manifest", str(tape), "--comparison", str(cases), "--output-dir", str(out)])
    if invalid:
        assert status == 2 and not out.exists()
        return None
    assert status == 0
    result = json.loads((out / "report.json").read_text())
    assert result["input_sha256"] == sha256(tape.read_bytes()).hexdigest()
    assert result["comparison_sha256"] == sha256(cases.read_bytes()).hexdigest()
    assert result["trade_authorization"] == "NOT_AUTHORIZED"
    assert len(result["conditions"]) == len(pairs)
    return result


def test_equal_prices_and_identical_runs(plan, tmp_path):
    plan["quotes"].append(dict(plan["quotes"][0], at="2025-01-07T14:31:00Z"))
    pairs = [(scenario(), scenario()), (scenario(), scenario(delay=90))]
    report = study(tmp_path, plan, *pairs)
    assert report == study(tmp_path, plan, *pairs, name="repeat")
    same, later = report["conditions"]
    assert same["a"] == same["b"]
    assert same["ordering"] == later["ordering"] == "tie"
    assert later["orders"][0]["matched_price_cost"] == 0
    assert later["orders"][0]["b"]["at"].endswith("14:31:00Z")
    assert later["effects"]["delay_only"] == later["effects"]["total"] == 0
    assert set(later["b"]["paths"]) == {"base", "feasible", "ideal_base", "ideal"}


def test_external_fee_by_hand(plan, tmp_path):
    plan["orders"] = []
    fee = scenario(fee=2.25, dates=["2025-01-07", "2025-01-10"])
    row = study(tmp_path, plan, (scenario(), fee))["conditions"][0]
    for path in row["b"]["paths"].values():
        assert path["account_nav"] == 1000
        assert path["net_wealth"] == 995.5
        assert path["external_fees"] == 4.5 and path["internal_fees"] == 0
        assert path["net_return"] == -0.0045 and path["max_drawdown"] == 0.0045
    assert row["orders"] == []
    assert row["effects"]["fees_only"] == row["effects"]["total"] == -0.0045


def test_internal_fee_changes_next_reservation_only(plan, tmp_path):
    plan["orders"][0]["submitted_at"] = "2025-01-08T14:29:00Z"
    plan["quotes"][0]["at"] = "2025-01-08T14:30:00Z"
    external = scenario(cash=201, fee=2)
    internal = scenario(cash=201, fee=2, payer="internal")
    same_day = scenario(cash=201, fee=2, payer="internal", dates=["2025-01-08"])
    row, other = study(tmp_path, plan, (external, internal), (external, same_day))["conditions"]
    assert row["a"]["paths"]["feasible"]["net_wealth"] == 207
    assert row["b"]["paths"]["feasible"]["net_wealth"] == 199
    assert row["b"]["paths"]["feasible"]["sum_shortfalls"] == 1
    assert row["orders"][0]["b"]["reason"] == "cash_at_submission"
    assert row["orders"][0]["matched_price_cost"] is None
    assert other["orders"][0]["b"]["status"] == "filled"
    assert other["b"]["paths"]["feasible"]["unresolved"] == ["fixed_fee_over_limit"]


@pytest.mark.parametrize("failure", ["missing_quote", "missing_capacity", "noncausal_sizing"])
def test_unknown_is_not_an_observed_miss(plan, tmp_path, failure):
    if failure == "missing_quote":
        plan["quotes"].clear()
    if failure == "missing_capacity":
        plan["quotes"][0]["ask_size"] = None
    if failure == "noncausal_sizing":
        plan["orders"][0]["sizing_price_at"] = plan["quotes"][0]["at"]
    row = study(tmp_path, plan, (scenario(), scenario(skip=True)))["conditions"][0]
    assert row["ordering"] == "unavailable" and row["effects"]["total"] is None
    assert row["orders"][0]["a"]["reason"] == failure
    assert row["orders"][0]["a"]["status"] == "unavailable"
    assert row["orders"][0]["a"]["price"] is None
    assert row["orders"][0]["a"]["filled"] == 0


def test_keeps_every_order_and_partial_denominator(plan, tmp_path):
    plan["quotes"][0]["ask_size"] = 1
    plan["orders"].append(dict(plan["orders"][0], id="other"))
    partial, expired = study(
        tmp_path, plan, (scenario(), scenario(skip=True)), (scenario(), scenario(delay=86400))
    )["conditions"]
    first, second = partial["orders"]
    assert first["order_id"] == "entry" and first["requested"] == 2
    assert first["a"]["status"] == "partial" and first["b"]["status"] == "unsubmitted"
    assert first["filled_delta"] == -1 and second["filled_delta"] == 1
    assert second["a"]["status"] == "unfilled"
    assert second["a"]["reason"] == "no_remaining_size"
    assert expired["orders"][0]["b"]["status"] == "expired"
    assert expired["ordering"] == "a"
    for side in ("a", "b"):
        metrics = partial[side]["paths"]["feasible"]
        assert metrics["order_count"] == 2 and metrics["requested_quantity"] == 4
        assert metrics["filled_quantity"] == 1
        assert metrics["turnover"] == 0.1


@pytest.mark.parametrize(
    "case",
    [
        "id",
        "date",
        "outside",
        "included",
        "unknown_order",
        "unknown_field",
        "non_integer",
        "duplicate_skip",
        "negative_fee",
        "wrong_count",
        "payer",
    ],
)
def test_refuse_ambiguous_overrides(plan, tmp_path, case):
    b = scenario(fee=1, dates=["2025-01-07", "2025-01-08"])
    f = b["fixed_fee"]
    if case == "id":
        f["charge_ids"][1] = f["charge_ids"][0]
    if case == "date":
        f["dates"][1] = f["dates"][0]
    if case == "outside":
        f["dates"][0] = "2025-01-06"
    if case == "included":
        f["included"] = True
    if case == "unknown_order":
        b["skip_order_ids"] = ["other"]
    if case == "unknown_field":
        b["quotes"] = []
    if case == "non_integer":
        b["delay_seconds"] = True
    if case == "duplicate_skip":
        b["skip_order_ids"] = ["entry", "entry"]
    if case == "negative_fee":
        f["amount"] = -1
    if case == "wrong_count":
        f["charge_ids"] = []
    if case == "payer":
        f["paid_by"] = "unknown"
    study(tmp_path, plan, (scenario(), b), invalid=True)


def test_reversals_ties_and_gaps(plan, tmp_path):
    a, b = scenario(), scenario(fee=3)
    gap = scenario(delay=100)
    result = study(tmp_path, plan, (a, b), (a, a), (b, a), (a, b), (gap, a), (b, a))
    assert [c["ordering"] for c in result["conditions"]] == [
        "a",
        "tie",
        "b",
        "a",
        "unavailable",
        "b",
    ]
    assert result["reversals"] == [["case-0", "case-2"], ["case-2", "case-3"]]
    assert study(tmp_path, plan, (a, b), (a, b), name="stable")["reversals"] == []


def test_signed_cost_and_interaction(plan, tmp_path):
    # Delay costs $2 across two shares. Prior internal fee prevents *only* the late fill.
    plan["orders"][0]["submitted_at"] = "2025-01-08T14:29:00Z"
    plan["quotes"][0]["at"] = "2025-01-08T14:30:00Z"
    plan["quotes"].append(dict(plan["quotes"][0], at="2025-01-08T14:31:00Z", ask=101))
    a = scenario(cash=202)
    b = scenario(cash=202, delay=90, fee=1, payer="internal")
    row = study(tmp_path, plan, (a, b))["conditions"][0]
    effects = row["effects"]
    assert effects["delay_only"] == pytest.approx(-2 / 202)
    assert effects["fees_only"] == pytest.approx(-1 / 202)
    assert effects["delay_fee_interaction"] == pytest.approx(-6 / 202)
    assert effects["total"] == pytest.approx(-9 / 202)
    assert row["orders"][0]["b"]["reason"] == "cash_at_fill"
    assert row["orders"][0]["b"]["price"] is None
    assert row["orders"][0]["matched_price_cost"] is None


def test_sell_matches_common_shares_only(plan, tmp_path):
    plan["account"]["positions"] = {"DEMO": 2}
    plan["orders"][0].update(side="sell", reserve_price=None)
    plan["quotes"].append(dict(plan["quotes"][0], at="2025-01-07T14:31:00Z", bid=97, bid_size=1))
    plan["costs"] = {"commission_bps": 100, "slippage_bps": 100}
    row = study(tmp_path, plan, (scenario(), scenario(delay=90)))["conditions"][0]
    assert row["orders"][0]["matched_price_cost"] == 1.98
    m = row["b"]["paths"]["feasible"]
    assert m["slippage_cost"] == 0.97 and m["fees"] == 0.9603
    assert m["net_wealth"] == pytest.approx(1000 + 96.03 - 0.9603 + 104)


def test_packaged_example_matches_documented_results(tmp_path):
    a = SKILL / "assets"
    out = tmp_path / "out"
    assert (
        main(
            [
                "--manifest",
                str(a / "demo.json"),
                "--comparison",
                str(a / "comparison.json"),
                "--output-dir",
                str(out),
            ]
        )
        == 0
    )
    result = json.loads((out / "report.json").read_text())
    assert [r["ordering"] for r in result["conditions"]] == ["tie", "a", "b", "unavailable"]
    assert result["reversals"] == [["external", "missed"]]


def test_insolvent_ideal_does_not_erase_valid_cash_rejection_or_neighbors(plan, tmp_path):
    plan["orders"][0]["ideal_price"] = 102
    row, same, empty = study(
        tmp_path,
        plan,
        (scenario(), scenario(cash=1)),
        (scenario(), scenario()),
        (scenario(), scenario(cash=0)),
    )["conditions"]
    assert row["b"]["paths"]["ideal"]["unresolved"] == ["nonpositive_nav"]
    assert row["b"]["paths"]["ideal"]["net_return"] is None
    assert row["b"]["paths"]["feasible"]["net_wealth"] == 1
    assert row["orders"][0]["b"]["reason"] == "cash_at_submission"
    assert row["ordering"] == "a" and same["ordering"] == "tie"
    assert empty["ordering"] == "unavailable"
    assert empty["orders"][0]["b"]["status"] == "unavailable"
    # Standard replay remains strict about the hypothetical path's negative NAV.
    plan["account"]["settled_cash"] = 1
    frozen = tmp_path / "single.json"
    frozen.write_text(json.dumps(plan))
    assert main(["--manifest", str(frozen), "--output-dir", str(tmp_path / "single")]) == 2
    assert not (tmp_path / "single").exists()


def test_missing_price_difference_is_not_measured_zero(plan, tmp_path):
    row = study(tmp_path, plan, (scenario(), scenario(delay=90)))["conditions"][0]
    pair = row["orders"][0]
    assert pair["a"]["filled"] == 2
    assert pair["b"]["reason"] == "missing_quote"
    for field in ("matched_quantity", "matched_price_cost", "commission_delta", "filled_delta"):
        assert pair[field] is None
    assert row["b"]["paths"]["feasible"]["outcome_counts"] == {"unavailable": 1}
    assert row["b"]["paths"]["feasible"]["net_return"] is None
    assert row["b"]["paths"]["feasible"]["net_wealth"] is None


@pytest.mark.parametrize("payer", ["internal", "external"])
def test_fee_caps_at_balance_and_keeps_denominator(plan, tmp_path, payer):
    plan["orders"][0]["submitted_at"] = "2025-01-08T14:29:00Z"
    plan["quotes"][0]["at"] = "2025-01-08T14:30:00Z"
    b = scenario(fee=1200, payer=payer)
    row = study(tmp_path, plan, (scenario(), b))["conditions"][0]
    path = row["b"]["paths"]["feasible"]
    assert path["net_wealth"] == 0 and path["max_drawdown"] == 1
    assert path["total_fees"] == 1000 and path["order_count"] == 1
    assert path["charges"] == [{"date": "2025-01-07", "charge_id": "fee-0", "amount": 1000}]
    assert row["orders"][0]["b"]["status"] == ("unsubmitted" if payer == "internal" else "filled")


@pytest.mark.parametrize("mode", ["single", "comparison"])
def test_bundled_demo_is_cwd_independent_and_explicit(mode, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "demo"
    assert main(["--demo", mode, "--output-dir", str(out)]) == 0
    args = ["--manifest", str(SKILL / "assets/demo.json")]
    if mode == "comparison":
        args += ["--comparison", str(SKILL / "assets/comparison.json")]
    assert main([*args, "--output-dir", "local"]) == 0
    assert {p.name: p.read_bytes() for p in out.iterdir()} == {
        p.name: p.read_bytes() for p in (tmp_path / "local").iterdir()
    }
    with pytest.raises(SystemExit) as exc:
        main(["--demo", mode, "--comparison", "file.json", "--output-dir", "refused"])
    assert exc.value.code == 2 and not (tmp_path / "refused").exists()
