"""The optional allocation path shares the comparator's sleeves, calendar and clock."""

from __future__ import annotations

import copy
import math

import pytest
import spa_check as C
import spa_manifest as M
import spa_timing_load as TL
from spa_fixtures import issue_workspace, make_workspace


def change(day, clock="21:00:00Z", weights=None):
    return {
        "information_cutoff": day + "T18:00:00Z",
        "decision_at": day + "T18:00:00Z",
        "effective_at": day + "T" + clock,
        "weights": weights or {"equity": 0.5, "div": 0.3, "cand": 0.1, "cash": 0.1},
    }


def attach(ws, *rows):
    ws.manifest["provenance"] = {"scenarios": {"fixed_before_outcomes": True}}
    ws.manifest["allocation_timing"] = {
        "fixed_scenario_id": "base",
        "close_utc": "21:00:00Z",
        "between_changes": "rebalance_to_last_target",
        "changes": list(rows),
    }
    return ws


@pytest.fixture
def ws(tmp_path):
    workspace = issue_workspace(tmp_path, count=5, rebalance={"policy": "daily"})
    return attach(workspace, change("2024-01-01"), change("2024-01-05"))


def checked(ws):
    ws.save()
    model, errors = M.load(str(ws.path))
    assert not errors
    return model


def rejected(ws, code="field_invalid:allocation_timing"):
    ws.save()
    model, errors = M.load(str(ws.path))
    assert model is None
    assert any(e["code"].startswith(code) for e in errors), errors
    assert "private-text" not in str(errors)


def test_recorded_path_is_detached_normalized_and_aligned(ws):
    raw = ws.manifest["allocation_timing"]
    raw["fixed_scenario_id"] = "funded"
    raw["close_overrides"] = {"2024-01-05": "18:00:00Z"}
    raw["changes"][1] = change("2024-01-05", "18:00:00Z")
    raw["changes"][0]["weights"]["equity"] += 1e-7
    ws.manifest["tolerances"] = {"weight_sum_tolerance": 1e-6}
    model = checked(ws)
    loaded = model.allocation_timing
    assert loaded["fixed_scenario_id"] == "funded"
    assert [r["t"] for r in loaded["changes"]] == [0, 4]
    first = loaded["changes"][0]
    total = math.fsum(raw["changes"][0]["weights"].values())
    assert first["declared_weight_total"] == total
    assert first["weights"]["cash"] == 0.1 / total
    assert list(first["weights"]) == model.sleeve_ids
    original = copy.deepcopy(raw)
    chk = C.Checker()
    result = TL.read_timing(chk, raw, model)
    assert not chk.errors and result == loaded
    result["close_overrides"].clear()
    result["changes"][0]["weights"].clear()
    assert raw == original


def test_opt_in_and_cell_limit_include_anchor_and_cash(ws, monkeypatch):
    monkeypatch.setattr(TL, "MAX_TIMING_CELLS", 24)
    assert checked(ws).allocation_timing["close_overrides"] == {}
    monkeypatch.setattr(TL, "MAX_TIMING_CELLS", 23)
    rejected(ws, "analysis_too_large")
    del ws.manifest["allocation_timing"]
    assert checked(ws).allocation_timing is None


@pytest.mark.parametrize("scenario", ["private-text", "alt-cash-funded", "g-g1-1", None, []])
def test_comparator_must_be_user_authored(ws, scenario):
    ws.manifest["grids"] = [
        {
            "id": "g1",
            "parent": "base",
            "from": ["equity"],
            "to": "cand",
            "split": "equal",
            "amounts": [0.1],
            "selection": "predeclared",
        }
    ]
    ws.manifest["allocation_timing"]["fixed_scenario_id"] = scenario
    rejected(ws, "field_invalid:allocation_timing.fixed_scenario_id")


@pytest.mark.parametrize("index", [0, 1])
def test_comparator_cannot_inherit_hindsight(ws, index):
    ws.manifest["allocation_timing"]["fixed_scenario_id"] = "funded"
    ws.manifest["scenarios"][index]["selection"] = "chosen_after_outcomes"
    rejected(ws, "field_invalid:allocation_timing.fixed_scenario_id")


@pytest.mark.parametrize("provenance", [{}, {"scenarios": {"fixed_before_outcomes": False}}])
def test_requires_scenario_provenance(ws, provenance):
    ws.manifest["provenance"] = provenance
    rejected(ws, "field_invalid:provenance.scenarios.fixed_before_outcomes")


@pytest.mark.parametrize(
    "patch",
    [
        {"private-text": True},
        {"changes": []},
        {"changes": [None]},
        {"changes": [{}]},
        {"changes": [{**change("2024-01-01"), "private-text": True}]},
        {"changes": {}},
        {"between_changes": "hold"},
        {"close_utc": "24:00:00Z"},
        {"close_utc": None},
        {"close_overrides": {"private-text": "21:00:00Z"}},
        {"close_overrides": {"2024-01-06": "21:00:00Z"}},
        {"close_overrides": {"2024-01-04": "21:00Z"}},
        {"close_overrides": {"2024-01-05": "20:00:00Z"}},
        {"close_overrides": None},
    ],
)
def test_strict_schema_and_close_declarations(ws, patch):
    ws.manifest["allocation_timing"].update(patch)
    rejected(ws)


def test_explicit_null_or_missing_field_rejected(ws):
    del ws.manifest["allocation_timing"]["changes"]
    rejected(ws)
    ws.manifest["allocation_timing"] = None
    rejected(ws)


@pytest.mark.parametrize(
    "patch",
    [
        {"information_cutoff": "2023-02-29T18:00:00Z"},
        {"information_cutoff": "2024-01-01T18:00:01Z"},
        {"decision_at": "2024-01-01T21:00:01Z"},
        {"decision_at": "2024-01-01 18:00:00Z"},
        {"decision_at": "2024-01-01T18:00:00.0Z"},
        {"decision_at": "2024-01-01T18:00:00+00:00"},
        {"decision_at": "2024-01-01T18:00:60Z"},
        {"decision_at": None},
        {"effective_at": "2024-01-01T20:59:59Z"},
        {"effective_at": "2024-01-02T21:00:00Z"},
    ],
)
def test_timestamp_format_order_and_anchor(ws, patch):
    ws.manifest["allocation_timing"]["changes"][0].update(patch)
    rejected(ws)


@pytest.mark.parametrize("time", ["18:00:00Z", "17:59:59Z"])
def test_decisions_must_increase_even_when_effective_times_do(ws, time):
    row = ws.manifest["allocation_timing"]["changes"][1]
    row["information_cutoff"] = row["decision_at"] = "2024-01-01T" + time
    rejected(ws)


@pytest.mark.parametrize(
    "day", ["2024-01-05", "2024-01-04", "2024-01-06", "2024-01-08", "2024-01-09"]
)
def test_reject_duplicate_reversed_unaligned_terminal_and_future_closes(ws, day):
    row = change(day)
    row["information_cutoff"] = row["decision_at"] = "2024-01-03T20:00:00Z"
    rows = ws.manifest["allocation_timing"]["changes"]
    rows[1]["information_cutoff"] = rows[1]["decision_at"] = "2024-01-02T20:00:00Z"
    rows.append(row)
    rejected(ws)


def test_calendar_and_buy_and_hold_use_engine_schedule(ws):
    ws.manifest["rebalance"] = {"policy": "calendar", "frequency": "week_end"}
    assert checked(ws).allocation_timing["changes"][1]["t"] == 4
    rows = ws.manifest["allocation_timing"]["changes"]
    rows[1] = change("2024-01-04")
    rejected(ws)
    ws.manifest["rebalance"] = {"policy": "buy_and_hold"}
    rejected(ws)
    rows.pop()
    assert checked(ws).allocation_timing["changes"][0]["t"] == 0


def test_anchor_uses_aligned_window_and_no_implicit_cash(tmp_path):
    weights = {"a": 1.0, "b": 0.0}
    ws = make_workspace(tmp_path, {"a": [0.0] * 5, "b": [0.0] * 5}, weights.copy())
    ws.manifest["alignment"] = {
        "mode": "common_window",
        "requested_by_user": True,
        "reason": "short b series",
    }
    ws.strategy("b")["start_date"] = ws.dates[0].isoformat()
    ws.rewrite_series("b", ws.dates[1:], [0.0] * 4)
    attach(ws, change("2024-01-01", weights=weights))
    rejected(ws)
    attach(ws, change("2024-01-02", weights=weights))
    assert checked(ws).allocation_timing["changes"][0]["t"] == 0
    weights["cash"] = 0.0
    rejected(ws)


@pytest.mark.parametrize(
    "patch, code",
    [
        ({"private-text": 0}, "field_invalid"),
        ({"cash": None}, "field_invalid"),
        ({"cash": False}, "field_invalid"),
        ({"cash": "0.1"}, "field_invalid"),
        ({"cash": -0.1}, "negative_weight"),
        ({"cash": 0.09}, "weights_sum_invalid"),
        ({"cash": 0.11}, "leverage_not_supported"),
        ({"equity": 1e308, "cash": 1e308}, "leverage_not_supported"),
    ],
)
def test_weights_follow_scenario_rules_without_echoing_unknown_keys(ws, patch, code):
    ws.manifest["allocation_timing"]["changes"][0]["weights"].update(patch)
    rejected(ws, code)


def test_declared_cash_cannot_be_omitted_even_when_zero(ws):
    weights = ws.manifest["allocation_timing"]["changes"][0]["weights"]
    weights["equity"] += weights.pop("cash")
    rejected(ws)


def test_cash_series_uses_its_declared_id(tmp_path):
    weights = {"a": 0.9, "reserve": 0.1}
    ws = make_workspace(
        tmp_path,
        {"a": [0.0] * 5, "reserve": [0.0] * 5},
        weights.copy(),
        roles={"reserve": "cash"},
        cash={"mode": "series", "strategy_id": "reserve"},
    )
    attach(ws, change("2024-01-01", weights=weights))
    assert checked(ws).allocation_timing["changes"][0]["weights"] == weights
    weights["cash"] = weights.pop("reserve")
    rejected(ws)
