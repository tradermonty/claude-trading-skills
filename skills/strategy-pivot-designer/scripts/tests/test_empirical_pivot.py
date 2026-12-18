import json
import sys

import pytest
from empirical_pivot import main, propose


def inputs(code):
    review = {"draft_id": "new", "empirical_review": {"decision": code, "draft_sha256": "a" * 64}}
    ledger = {
        "version": 1,
        "entries": [
            dict(
                family="growth", variant="old", parent=None, status="tested", seen_periods=["2010"]
            ),
            dict(
                family="growth",
                variant="new",
                parent="old",
                status="rejected",
                seen_periods=["2011"],
            ),
        ],
    }
    for entry in ledger["entries"]:
        entry.update(evidence=None, blockers=[])
    return review, ledger


@pytest.mark.parametrize(
    "code,context,expected",
    [
        ("insufficient_data", "event", "repair_universe"),
        ("insufficient_events", "selection", "extend_sample"),
        ("factor_exposure", "selection", "factor_ablation"),
        ("cost_erosion", "selection", "execution_audit"),
        ("no_predictive_edge", "event", "delayed_reaction"),
        ("no_predictive_edge", "price_proxy", "replace_proxy"),
        ("no_predictive_edge", "selection", "stop"),
        ("concentration", "selection", "leave_cluster_out"),
    ],
)
def test_one_experiment(code, context, expected):
    result = propose(*inputs(code), context)
    assert result["action"] == expected
    assert result["seen_periods"] == ["2010", "2011"] and result["parent"] == "new"
    assert not result["allow_parameter_search"]


def test_repeated_rejection_and_block():
    review, ledger = inputs("no_predictive_edge")
    ledger["entries"][0]["status"] = "rejected"
    assert propose(review, ledger, "event")["action"] == "stop"
    ledger["entries"][1]["status"] = "blocked"
    assert propose(review, ledger, "event")["action"] == "repair_universe"
    ledger["entries"][0]["seen_periods"] = []
    assert propose(review, ledger, "event")["seen_periods"] == ["2011"]
    ledger["entries"][0]["status"] = "tested"
    with pytest.raises(ValueError):
        propose(review, ledger, "event")


def test_duplicate_ledger_key(tmp_path, monkeypatch, capsys):
    review, ledger = inputs("cost_erosion")
    review_path = tmp_path / "review.json"
    ledger_path = tmp_path / "ledger.json"
    review_path.write_text(json.dumps({"reviews": [review]}))
    ledger_path.write_text(json.dumps(ledger).replace('"version": 1', '"version": 2, "version": 1'))
    monkeypatch.setattr(
        sys, "argv", ["pivot", "--review", str(review_path), "--ledger", str(ledger_path)]
    )
    assert main() == 1
    assert "Duplicate JSON key" in capsys.readouterr().err
