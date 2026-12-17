"""Manifest validation tests.

Acceptance mapping (issue checkbox 4, rejections, PR 1):

| Checkbox item | Test |
|---|---|
| unfunded addition | test_unfunded_addition_rejected |
| undeclared funding | test_undeclared_funding_rejected |
| mismatched actual capital | test_capital_mismatch_rejected |
| missing assumptions | test_cash_assumption_missing, test_funded_candidate_without_cash_rejected, test_rebalance_or_costs_missing |
| mixed gross/net inputs | test_gross_return_column_rejected, test_basis_or_internal_costs_not_net_rejected |
| duplicate dates | test_duplicate_dates_rejected |
| unapproved gaps | test_unexplained_gap_rejected_explained_gap_ok |
| mismatched windows blocked, common window lists exclusions | test_window_mismatch_blocks_by_default, test_common_window_lists_exclusions_and_applies_everywhere |
| invalid sums, leverage, duplicate IDs | test_weights_sum_negative_leverage_duplicate_ids |
"""

from __future__ import annotations

import copy
from datetime import date

import pytest
import spa_manifest as M
from spa_fixtures import (
    funded,
    issue_workspace,
    make_workspace,
    prev_weekday,
    synthetic_returns,
    weekday_dates,
    write_series,
)


def load(ws):
    return M.load(str(ws.path))


def codes(errors):
    return [e["code"] for e in errors]


def two(ws_dir, **kw):
    returns = {
        "a": synthetic_returns(1, 30, 0.0005, 0.01),
        "b": synthetic_returns(2, 30, 0.0002, 0.005),
    }
    return make_workspace(ws_dir, returns, {"a": 0.5, "b": 0.5}, **kw)


def test_valid_issue_example_loads(tmp_path):
    model, errors = load(issue_workspace(tmp_path))
    assert errors == []
    assert model.sleeve_ids == ["equity", "div", "cand", "cash"]
    assert len(model.dates) == 81
    ids = [s["id"] for s in model.scenarios]
    assert ids[:2] == ["base", "funded"]
    assert "alt-cash-funded" in ids


def test_unfunded_addition_rejected(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"].append(
        {
            "id": "plain",
            "label": "weights only",
            "kind": "user_alternative",
            "parent": "base",
            "weights": {"equity": 0.5, "div": 0.3, "cand": 0.1, "cash": 0.1},
            "selection": "predeclared",
        }
    )
    ws.save()
    assert "unfunded_addition" in codes(load(ws)[1])


def test_move_without_source_is_unfunded(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][1]["moves"] = [{"to": "cand", "weight": 0.1}]
    ws.save()
    assert "unfunded_addition" in codes(load(ws)[1])


def test_undeclared_funding_rejected(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][1]["weights"] = {
        "equity": 0.5,
        "div": 0.25,
        "cand": 0.1,
        "cash": 0.15,
    }
    ws.save()
    errs = load(ws)[1]
    assert "undeclared_funding" in codes(errs)
    assert "div" in [e for e in errs if e["code"] == "undeclared_funding"][0]["detail"]


def test_matching_weights_with_moves_accepted(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][1]["weights"] = {
        "equity": 0.5,
        "div": 0.3,
        "cand": 0.1,
        "cash": 0.1,
    }
    ws.save()
    assert load(ws)[1] == []


def test_capital_mismatch_rejected(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][1]["initial_capital"] = 90.0
    ws.save()
    assert "capital_mismatch" in codes(load(ws)[1])
    ws.manifest["scenarios"][1]["initial_capital"] = 100.0
    ws.save()
    assert load(ws)[1] == []


def test_cash_assumption_missing(tmp_path):
    ws = two(tmp_path)
    ws.manifest["scenarios"][0]["weights"] = {"a": 0.5, "b": 0.3, "cash": 0.2}
    ws.save()
    assert "cash_assumption_missing" in codes(load(ws)[1])


def test_funded_candidate_without_cash_rejected(tmp_path):
    ws = two(tmp_path)
    ws.manifest["scenarios"].append(funded("f", "b", [{"from": "a", "to": "b", "weight": 0.1}]))
    ws.save()
    assert "cash_assumption_missing" in codes(load(ws)[1])


def test_rebalance_or_costs_missing(tmp_path):
    ws = two(tmp_path)
    del ws.manifest["rebalance"]
    del ws.manifest["costs"]
    ws.save()
    got = codes(load(ws)[1])
    assert "assumption_missing:rebalance" in got
    assert "assumption_missing:costs" in got


def test_calendar_missing(tmp_path):
    ws = two(tmp_path)
    ws.manifest["calendar"] = None
    ws.save()
    assert "calendar_missing" in codes(load(ws)[1])


def test_gross_return_column_rejected(tmp_path):
    ws = two(tmp_path)
    s = ws.strategy("a")
    write_series(
        tmp_path / s["path"], ws.dates, synthetic_returns(1, 30, 0.0, 0.01), "gross_return"
    )
    ws.rehash("a")
    assert "series_invalid:a:columns" in codes(load(ws)[1])


def test_basis_or_internal_costs_not_net_rejected(tmp_path):
    ws = two(tmp_path)
    ws.strategy("a")["basis"] = "gross"
    ws.strategy("b")["internal_costs"] = "excluded"
    ws.save()
    errs = load(ws)[1]
    assert codes(errs).count("mixed_gross_net") == 2


def test_dividend_treatment_and_currency_mismatch(tmp_path):
    ws = two(tmp_path)
    ws.strategy("a")["total_return"] = False
    ws.strategy("b")["currency"] = "EUR"
    ws.save()
    got = codes(load(ws)[1])
    assert "dividend_treatment_mismatch" in got
    assert "currency_mismatch" in got


def test_duplicate_dates_rejected(tmp_path):
    ws = two(tmp_path)
    dates = list(ws.dates)
    dates[5] = dates[4]
    ws.rewrite_series("a", dates, synthetic_returns(1, 30, 0.0, 0.01))
    assert "series_invalid:a:duplicates" in codes(load(ws)[1])


def _drop(ws, index):
    for sid in ("a", "b"):
        dates = [d for i, d in enumerate(ws.dates) if i != index]
        vals = [v for i, v in enumerate(synthetic_returns(3, 30, 0.0, 0.01)) if i != index]
        ws.rewrite_series(sid, dates, vals)


def test_unexplained_gap_rejected_explained_gap_ok(tmp_path):
    ws = two(tmp_path)
    _drop(ws, 10)
    assert "series_invalid:a:gaps" in codes(load(ws)[1])
    ws.manifest["calendar"]["explained_gaps"] = [
        {"date": ws.dates[10].isoformat(), "reason": "exchange holiday not in calendar"}
    ]
    ws.save()
    model, errors = load(ws)
    assert errors == []
    assert ws.dates[10] not in model.dates


def test_weights_sum_negative_leverage_duplicate_ids(tmp_path):
    ws = two(tmp_path)
    base = ws.manifest["scenarios"][0]
    base["weights"] = {"a": 0.5, "b": 0.4}
    ws.save()
    assert "weights_sum_invalid" in codes(load(ws)[1])
    base["weights"] = {"a": 1.2, "b": -0.2}
    ws.save()
    assert "negative_weight" in codes(load(ws)[1])
    base["weights"] = {"a": 0.8, "b": 0.8}
    ws.save()
    assert "leverage_not_supported" in codes(load(ws)[1])
    base["weights"] = {"a": 0.5, "b": 0.5}
    ws.manifest["strategies"].append(copy.deepcopy(ws.manifest["strategies"][0]))
    ws.save()
    assert "duplicate_id" in codes(load(ws)[1])


def test_weights_must_name_every_sleeve(tmp_path):
    ws = two(tmp_path)
    ws.manifest["scenarios"][0]["weights"] = {"a": 1.0}
    ws.save()
    assert "field_invalid:scenarios[0].weights" in codes(load(ws)[1])


def test_unknown_strategy_and_sha_mismatch(tmp_path):
    ws = two(tmp_path)
    ws.manifest["scenarios"][0]["weights"] = {"a": 0.5, "b": 0.4, "zzz": 0.1}
    ws.strategy("b")["sha256"] = "0" * 64
    ws.save()
    got = codes(load(ws)[1])
    assert "unknown_strategy" in got
    assert "sha256_mismatch" in got


def test_as_of_before_window_end(tmp_path):
    ws = two(tmp_path)
    ws.manifest["as_of"] = ws.dates[10].isoformat()
    ws.save()
    assert "as_of_before_window_end" in codes(load(ws)[1])


def test_window_mismatch_blocks_by_default(tmp_path):
    ws = two(tmp_path)
    gap = ws.dates[10]
    ws.manifest["calendar"]["explained_gaps"] = [{"date": gap.isoformat(), "reason": "outage"}]
    ws.save()
    dates = [d for d in ws.dates if d != gap]
    ws.rewrite_series("b", dates, synthetic_returns(2, 29, 0.0, 0.01))
    errs = load(ws)[1]
    assert "window_mismatch" in codes(errs)
    detail = [e for e in errs if e["code"] == "window_mismatch"][0]["detail"]
    assert gap.isoformat() in detail


def _staggered(tmp_path):
    n = 40
    dates = weekday_dates(date(2024, 1, 2), n)
    from spa_fixtures import strategy_entry

    returns = {
        "a": synthetic_returns(1, n, 0.0005, 0.01),
        "b": synthetic_returns(2, n - 10, 0.0002, 0.005),
        "c": synthetic_returns(3, n - 5, 0.0003, 0.007),
    }
    ws = make_workspace(
        tmp_path,
        {k: v for k, v in returns.items() if k == "a"},
        {"a": 1.0, "b": 0.0, "c": 0.0},
    )
    # b starts 10 sessions late, c ends 5 sessions early.
    ws.manifest["strategies"].append(strategy_entry(tmp_path, "b", dates[10:], returns["b"]))
    ws.manifest["strategies"].append(strategy_entry(tmp_path, "c", dates[:-5], returns["c"]))
    ws.manifest["window"] = {
        "start": prev_weekday(dates[0]).isoformat(),
        "end": dates[-1].isoformat(),
    }
    ws.save()
    return ws, dates


def test_staggered_series_blocked_in_strict_mode(tmp_path):
    ws, _dates = _staggered(tmp_path)
    got = codes(load(ws)[1])
    assert "window_mismatch" in got


def test_common_window_lists_exclusions_and_applies_everywhere(tmp_path):
    ws, dates = _staggered(tmp_path)
    ws.manifest["alignment"] = {
        "mode": "common_window",
        "requested_by_user": True,
        "reason": "series cover different periods",
    }
    ws.save()
    model, errors = load(ws)
    assert errors == []
    # Effective window: latest anchor (b's start_date) .. earliest last date (c's last return).
    assert model.dates[0] == prev_weekday(dates[10])
    assert model.dates[-1] == dates[-6]
    assert all(len(model.returns[s]) == len(model.dates) - 1 for s in model.sleeve_ids)
    ex = {e["strategy_id"]: e for e in model.exclusions}
    assert ex["a"]["count"] > 0 and ex["a"]["reason"] == "outside common window"
    assert ex["b"]["count"] == 0 or ex["b"]["count"] > 0  # present for every strategy
    assert set(ex) == {"a", "b", "c"}
    assert ex["c"]["first_date"] is not None


def test_common_window_needs_user_request(tmp_path):
    ws, _dates = _staggered(tmp_path)
    ws.manifest["alignment"] = {"mode": "common_window"}
    ws.save()
    assert "field_invalid:alignment" in codes(load(ws)[1])


def test_grid_amount_exceeds_source_and_too_many_scenarios(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["grids"] = [
        {
            "id": "g",
            "parent": "base",
            "to": "cand",
            "from": ["equity"],
            "split": "pro_rata",
            "amounts": [0.1, 0.7],
            "selection": "predeclared",
        }
    ]
    ws.save()
    assert "grid_amount_exceeds_source" in codes(load(ws)[1])
    ws.manifest["grids"][0]["amounts"] = [0.0001 * (i + 1) for i in range(1100)]
    ws.save()
    assert "too_many_scenarios" in codes(load(ws)[1])


def test_tolerance_loosening_is_flagged(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["tolerances"] = {"near_identical_corr": 0.9}
    ws.save()
    model, errors = load(ws)
    assert errors == []
    assert "tolerance_loosened_retrospectively" in [n["code"] for n in model.notes]


def test_unknown_top_level_key_is_a_note(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["surprise"] = 1
    ws.save()
    model, errors = load(ws)
    assert errors == []
    assert "unknown_top_level_key" in [n["code"] for n in model.notes]


def test_error_cap_and_field_codes(tmp_path):
    ws = two(tmp_path)
    ws.manifest["currency"] = "usd"
    ws.manifest["initial_capital"] = -5
    ws.save()
    got = codes(load(ws)[1])
    assert "field_invalid:currency" in got
    assert "field_invalid:initial_capital" in got


@pytest.mark.parametrize("key", ["strategies", "window", "schema"])
def test_missing_required_key(tmp_path, key):
    ws = two(tmp_path)
    del ws.manifest[key]
    ws.save()
    assert load(ws)[1] != []
