"""Independent review round 1: input hardening and reconciliation robustness.

| Finding | Test |
|---|---|
| P1-1 weights within tolerance reconcile | test_weights_within_tolerance_reconcile |
| P1-2 cost bounds | test_cost_bounds |
| P1-3 type checks and backstop | test_wrong_types_are_rejected, test_fuzz_never_raises |
| P1-4 free-text validator | test_free_text_rules, test_cli_string_args_with_surrogates |
| P1-5 --generated-at | test_generated_at_validation |
| P2-2 markdown links | test_markdown_links_are_neutralized |
| P2-3 tolerances | test_tolerance_ranges |
| P2-4 sector exposures | test_sector_exposure_ranges |
| P2-5 identity 3 | test_identity_three |
| P2-6 column order | test_column_order_is_documented |
| P2-7 pair class | test_pair_class_is_set |
| nit: zero-count exclusions | test_zero_count_exclusions_are_dropped |
"""

from __future__ import annotations

import copy
import json
import re
from datetime import date

import portfolio_analyzer as CLI
import pytest
import spa_engine as E
import spa_manifest as M
import spa_report as R
from spa_fixtures import (
    issue_workspace,
    make_workspace,
    prev_weekday,
    synthetic_returns,
    weekday_dates,
)


def codes(ws):
    return [e["code"] for e in M.load(str(ws.path))[1]]


def test_weights_within_tolerance_reconcile(tmp_path):
    ws = issue_workspace(tmp_path, rebalance={"policy": "daily"})
    ws.manifest["scenarios"][0]["weights"]["cash"] = 0.1 + 5e-10
    ws.save()
    model, errors = M.load(str(ws.path))
    assert errors == []
    report = R.build_analysis(model).report  # no ReconciliationError
    assert len(report["scenarios"]) > 1
    out = tmp_path / "out"
    assert CLI.main(["analyze", "--manifest", str(ws.path), "--output-dir", str(out)]) == 0


@pytest.mark.parametrize(
    ("where", "value"),
    [
        ("default", 1000.5),
        ("default", -1),
        ("by_strategy", {"equity": 5000}),
        ("by_strategy", {"equity": -0.5}),
    ],
)
def test_cost_bounds(tmp_path, where, value):
    ws = issue_workspace(tmp_path)
    ws.manifest["costs"]["incremental_turnover_bps"][where] = value
    ws.save()
    assert "field_invalid:costs.incremental_turnover_bps" in codes(ws)


def test_cost_upper_bound_is_inclusive(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["costs"]["incremental_turnover_bps"]["default"] = 1000
    ws.save()
    assert codes(ws) == []


WRONG_TYPES = [
    ("calendar", "explained_gaps", 5),
    ("calendar", "holidays", "2024-01-01"),
    ("calendar", "holidays", 7),
    ("scenarios.1", "parent", ["base"]),
    ("scenarios.1", "moves", 4),
    ("scenarios.1", "candidate", ["cand"]),
    ("strategies.0", "exposure", ["none"]),
    ("strategies.0", "provenance", "x"),
    ("cash", "strategy_id", ["a"]),
    ("alignment", "mode", ["strict"]),
    ("selection", "selected_scenario_id", ["funded"]),
]


@pytest.mark.parametrize(("where", "key", "value"), WRONG_TYPES)
def test_wrong_types_are_rejected(tmp_path, where, key, value):
    ws = issue_workspace(tmp_path)
    if where == "selection":
        ws.manifest["selection"] = {"selected_scenario_id": "funded", "selection_rule": "r"}
    node = ws.manifest
    for part in where.split("."):
        node = node[int(part)] if part.isdigit() else node[part]
    node[key] = value
    ws.save()
    model, errors = M.load(str(ws.path))
    assert model is None or errors == []
    assert CLI.main(["validate", "--manifest", str(ws.path)]) in (0, 2)
    assert CLI.main(["validate", "--manifest", str(ws.path)]) != 1


JUNK = [None, 5, -1.5, "x", True, [], {}, [1, 2], {"a": 1}, ["x"]]


def _paths(node, prefix=()):
    yield prefix
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _paths(v, prefix + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _paths(v, prefix + (i,))


def _set(root, path, value):
    node = root
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = value


SKIP_KEYS = {"sha256"}


def test_fuzz_never_raises(tmp_path):
    ws = issue_workspace(tmp_path, count=30)
    ws.manifest["sector_exposures"] = [
        {"strategy_id": "equity", "as_of": ws.manifest["window"]["start"], "exposures": {"T": 1.0}}
    ]
    ws.manifest["stress_windows"] = [
        {"id": "w", "label": "w", "start": ws.dates[3].isoformat(), "end": ws.dates[6].isoformat()}
    ]
    ws.manifest["leave_one_out"] = {"funding_rule": "to_cash", "selection": "predeclared"}
    ws.manifest["tolerances"] = {"rolling_window": 5}
    ws.manifest["risk_limits"] = {"max_drawdown": 0.5}
    ws.manifest["provenance"] = {"scenarios": {"fixed_before_outcomes": True, "note": "n"}}
    original = copy.deepcopy(ws.manifest)
    backstop = []
    for path in list(_paths(original))[1:]:
        if path[-1] in SKIP_KEYS:
            continue
        for junk in JUNK:
            mutated = copy.deepcopy(original)
            _set(mutated, path, copy.deepcopy(junk))
            ws.manifest = mutated
            ws.save()
            model, errors = M.load(str(ws.path))  # must not raise
            assert (model is None) == bool(errors)
            for e in errors:
                assert set(e) == {"code", "path", "detail"}
                if "unexpected structure" in e["detail"]:
                    backstop.append((path, junk))
            if model is not None:
                R.build_analysis(model)  # accepted input must also analyze
    assert backstop == [], backstop[:5]


def test_backstop_turns_type_errors_into_manifest_unusable(tmp_path, monkeypatch):
    ws = issue_workspace(tmp_path)

    def boom(*_a, **_k):
        raise TypeError("unhashable")

    monkeypatch.setattr(M, "_rebalance", boom)
    model, errors = M.load(str(ws.path))
    assert model is None and errors[0]["code"] == "manifest_unusable"
    assert CLI.main(["validate", "--manifest", str(ws.path)]) == 2


TEXT_FIELDS = [
    ("scenarios.1.label", 500),
    ("scenarios.1.rationale", 2000),
    ("cash.note", 500),
    ("strategies.0.name", 120),
    ("alignment.reason", 500),
    ("calendar.explained_gaps.0.reason", 500),
    ("stress_windows.0.label", 200),
    ("selection.selection_rule", 500),
    ("selection.rationale", 2000),
    ("provenance.scenarios.note", 500),
]


def _text_workspace(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["calendar"]["explained_gaps"] = [{"date": "2023-01-02", "reason": "holiday"}]
    ws.manifest["stress_windows"] = [
        {"id": "w", "label": "w", "start": ws.dates[3].isoformat(), "end": ws.dates[6].isoformat()}
    ]
    ws.manifest["selection"] = {"selected_scenario_id": "funded", "selection_rule": "r"}
    ws.manifest["provenance"] = {"scenarios": {"fixed_before_outcomes": True, "note": "n"}}
    ws.manifest["alignment"] = {"mode": "strict", "reason": "r"}
    return ws


def _put(ws, dotted, value):
    node = ws.manifest
    parts = dotted.split(".")
    for part in parts[:-1]:
        node = node[int(part)] if part.isdigit() else node[part]
    node[parts[-1]] = value
    ws.save()


@pytest.mark.parametrize(("field", "cap"), TEXT_FIELDS)
def test_free_text_rules(tmp_path, field, cap):
    ws = _text_workspace(tmp_path)
    for bad in (123, ["a"], "bad\ud800text", "x" * (cap + 1)):
        _put(ws, field, bad)
        found = codes(ws)
        assert any(c.startswith("field_invalid") for c in found), (field, bad, found)
    _put(ws, field, "x" * cap)
    assert codes(ws) == []


def test_cli_string_args_with_surrogates(tmp_path):
    ws = issue_workspace(tmp_path)
    assert CLI.main(["validate", "--manifest", str(ws.path) + "\udc80"]) == 2
    assert (
        CLI.main(["analyze", "--manifest", str(ws.path), "--output-dir", str(tmp_path / "o\udc80")])
        == 2
    )


@pytest.mark.parametrize(
    "value", ["yesterday", "2024-13-01", "x" * 100, "2024-01-02T25:00:00", "\ud800", ""]
)
def test_generated_at_validation(tmp_path, value):
    ws = issue_workspace(tmp_path)
    out = tmp_path / "out"
    argv = [
        "analyze",
        "--manifest",
        str(ws.path),
        "--output-dir",
        str(out),
        "--generated-at",
        value,
    ]
    assert CLI.main(argv) == 2
    assert not out.exists()


@pytest.mark.parametrize(
    "value", ["2024-01-02T03:04:05Z", "2024-01-02", "2024-01-02T03:04:05+09:00"]
)
def test_generated_at_accepts_iso(tmp_path, value):
    ws = issue_workspace(tmp_path)
    out = tmp_path / "out"
    argv = [
        "analyze",
        "--manifest",
        str(ws.path),
        "--output-dir",
        str(out),
        "--generated-at",
        value,
    ]
    assert CLI.main(argv) == 0
    folder = next(out.iterdir())
    assert json.loads((folder / "analysis.json").read_text())["generated_at"] == value


def test_markdown_links_are_neutralized(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][1]["label"] = "[click](http://evil.example/x) now"
    ws.manifest["scenarios"][1]["rationale"] = "![img](http://evil.example/y)"
    ws.save()
    model, errors = M.load(str(ws.path))
    assert errors == []
    md = R.build_analysis(model).files["analysis.md"].decode()
    assert re.search(r"(?<!\\)\]\(", md) is None
    assert re.search(r"(?<!\\)\[", md) is None
    assert "click" in md


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("rolling_window", "5"),
        ("rolling_window", 5.5),
        ("rolling_window", True),
        ("rolling_window", 1),
        ("rolling_window", 100000),
        ("near_identical_corr", 2),
        ("near_identical_corr", 0.1),
        ("near_identical_te", 5),
        ("weight_sum_tolerance", 0.5),
        ("reconciliation_rel", 0.5),
        ("identical_abs", 0.5),
        ("tie_abs", 0.5),
        ("risk_capital_gap", 5),
        ("single_window_share_max", 2),
        ("max_snapshot_age_days", 1e9),
        ("max_snapshot_age_days", 2.5),
        ("coverage_min", 5),
    ],
)
def test_tolerance_ranges(tmp_path, key, value):
    ws = issue_workspace(tmp_path)
    ws.manifest["tolerances"] = {key: value}
    ws.save()
    assert "field_invalid:tolerances." + key in codes(ws)


def test_valid_tolerances_are_accepted(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["tolerances"] = {
        "rolling_window": 10,
        "coverage_min": 0.9,
        "max_snapshot_age_days": 60,
    }
    ws.save()
    assert codes(ws) == []


@pytest.mark.parametrize("exposures", [{"T": 1.5}, {"T": 0.7, "F": 0.7}, {"T": -0.1}])
def test_sector_exposure_ranges(tmp_path, exposures):
    ws = issue_workspace(tmp_path)
    ws.manifest["sector_exposures"] = [
        {"strategy_id": "equity", "as_of": ws.manifest["window"]["start"], "exposures": exposures}
    ]
    ws.save()
    assert "field_invalid:sector_exposures[0]" in codes(ws)


def test_sector_exposure_sum_at_most_one_is_accepted(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["sector_exposures"] = [
        {
            "strategy_id": "equity",
            "as_of": ws.manifest["window"]["start"],
            "exposures": {"T": 0.7, "F": 0.3},
        }
    ]
    ws.save()
    assert codes(ws) == []


def test_identity_three():
    # N-_t = N_{t-1} * (1 + sum v+ r): consistent values pass, a mismatch raises
    E.assert_identity_three(104.0, 100.0, [0.5, 0.5], [0.06, 0.02], 1, 1e-9)
    with pytest.raises(E.ReconciliationError):
        E.assert_identity_three(105.0, 100.0, [0.5, 0.5], [0.06, 0.02], 1, 1e-9)


def test_column_order_is_documented(tmp_path):
    from pathlib import Path

    doc = (Path(__file__).resolve().parents[2] / "references" / "report-schema.md").read_text()
    assert "strategy order" in doc
    ws = issue_workspace(tmp_path)
    model, errors = M.load(str(ws.path))
    assert errors == []
    csv = R.build_analysis(model).files["returns_correlation.csv"].decode().splitlines()[0]
    assert csv.split(",")[1:] == model.sleeve_ids


def test_pair_class_is_set(tmp_path):
    n = 40
    base = synthetic_returns(1, n, 0.0005, 0.01)
    ws = make_workspace(
        tmp_path,
        {"equity": base, "clone": list(base), "other": synthetic_returns(2, n, 0.0002, 0.01)},
        {"equity": 0.5, "clone": 0.0, "other": 0.5},
    )
    model, errors = M.load(str(ws.path))
    assert errors == []
    pairs = {
        (p["a"], p["b"]): p
        for p in R.build_analysis(model).report["redundancy"]["returns"]["pairs"]
    }
    assert pairs[("equity", "clone")]["class"] == "identical"
    assert pairs[("equity", "other")]["class"] == "none"


def test_zero_count_exclusions_are_dropped(tmp_path):
    n = 30
    dates = weekday_dates(date(2024, 1, 2), n)
    ws = make_workspace(
        tmp_path,
        {"a": synthetic_returns(1, n, 0.0005, 0.01), "b": synthetic_returns(2, n, 0.0002, 0.01)},
        {"a": 0.5, "b": 0.5},
    )
    ws.manifest["alignment"] = {
        "mode": "common_window",
        "requested_by_user": True,
        "reason": "test",
    }
    ws.rewrite_series("b", dates[3:], synthetic_returns(2, n - 3, 0.0002, 0.01))
    ws.strategy("b")["start_date"] = dates[2].isoformat()
    ws.save()
    model, errors = M.load(str(ws.path))
    assert errors == [], errors
    ids = [e["strategy_id"] for e in model.exclusions]
    assert ids == ["a"] and all(e["count"] > 0 for e in model.exclusions)
    assert prev_weekday(dates[0]) < dates[0]
