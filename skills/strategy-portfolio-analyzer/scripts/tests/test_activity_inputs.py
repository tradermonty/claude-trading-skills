"""Activity evidence must describe the same intervals as the aligned returns."""

from __future__ import annotations

import pytest
import spa_io
import spa_manifest as M
from spa_fixtures import ACTIVITY_HEADER as HEADER
from spa_fixtures import issue_workspace, make_workspace, with_activity


def checked(ws):
    model, errors = M.load(str(ws.path))
    assert not errors
    return model


def rejected(ws, code="field_invalid:activity"):
    model, errors = M.load(str(ws.path))
    assert model is None
    assert any(e["code"].startswith(code) for e in errors), errors


def test_alignment_preserves_unknowns_and_zero_allocation(tmp_path):
    ws = issue_workspace(tmp_path, count=3)
    assert checked(ws).activity is None
    with_activity(
        ws,
        HEADER
        + "2024-01-03,2024-01-04,cand,1\n"
        + "2024-01-02,2024-01-03,div,unknown\n"
        + "2024-01-01,2024-01-02,div,0\n",
    )
    model = checked(ws)
    assert model.activity["flags"] == {
        "equity": [None, None, None],
        "div": [False, None, None],
        "cand": [None, None, True],
    }
    assert model.activity["minimum_observations"] == 2
    assert model.activity["rows_ignored"] == 0
    assert model.activity["rows_in_file"] == 3
    assert model.activity["sha256"] == ws.manifest["activity"]["sha256"]
    assert "path" not in model.activity
    assert not any("activity" in n["code"] for n in model.notes)


def test_header_only_and_retrospective_definition(tmp_path):
    ws = with_activity(
        issue_workspace(tmp_path, count=2), fixed_before_outcomes=False, minimum_observations=8
    )
    model = checked(ws)
    assert model.activity["rows_in_file"] == 0
    assert all(v == [None, None] for v in model.activity["flags"].values())
    assert not model.activity["fixed_before_outcomes"]
    assert model.activity["minimum_observations"] == 8
    assert any(n["code"] == "activity_defined_retrospectively" for n in model.notes)


@pytest.mark.parametrize(
    "options",
    [
        {"definition": "closing_snapshot"},
        {"interval": "close"},
        {"extra": True},
        {"fixed_before_outcomes": 0},
        {"fixed_before_outcomes": "false"},
        {"minimum_observations": 1},
        {"minimum_observations": True},
        {"minimum_observations": 3.0},
        {"minimum_observations": 200001},
    ],
)
def test_invalid_options(tmp_path, options):
    rejected(with_activity(issue_workspace(tmp_path, count=2), **options))


@pytest.mark.parametrize(
    "key", [None, "definition", "interval", "fixed_before_outcomes", "path", "sha256"]
)
def test_explicit_activity_requires_a_complete_declaration(tmp_path, key):
    ws = with_activity(issue_workspace(tmp_path, count=2))
    if key is None:
        ws.manifest["activity"] = None
    else:
        del ws.manifest["activity"][key]
    ws.save()
    rejected(ws)


@pytest.mark.parametrize(
    "body",
    [
        "2024-01-01,2024-01-02,equity,yes",
        "2024-01-01,2024-01-02,equity,",
        "2024-01-01,2024-01-02,cash,0",
        "2024-01-01,2024-01-02,absent,0",
        "20240101,2024-01-02,equity,1",
        "2024-01-01,2024-02-30,equity,1",
        "2024-01-02,2024-01-02,equity,0",
        "2024-01-03,2024-01-02,equity,1",
        "2024-01-01,2024-01-03,equity,1",
        "2024-01-05,2024-01-06,equity,1",
        "2024-01-05,2024-01-08,equity,1,unexpected",
        "2024-01-05,2024-01-08,equity",
        "2024-01-01,2024-01-02,equity,0\n2024-01-01,2024-01-02,equity,1",
        "2024-01-08,2024-01-09,equity,1\n2024-01-08,2024-01-09,equity,1",
        "2024-01-08,2024-01-09,equity,bad",
    ],
)
def test_malformed_rows_rejected_even_outside_window(tmp_path, body):
    rejected(with_activity(issue_workspace(tmp_path, count=5), HEADER + body + "\n"))


@pytest.mark.parametrize(
    "text", ["", "date,strategy_id,active\n", "date,start_date,strategy_id,active\n"]
)
def test_csv_header(tmp_path, text):
    rejected(with_activity(issue_workspace(tmp_path, count=2), text))


def test_common_window_uses_aligned_intervals_and_ignores_excluded_rows(tmp_path):
    ws = make_workspace(
        tmp_path,
        {"a": [0.0] * 5, "b": [0.0] * 5},
        {"a": 1.0, "b": 0.0},
        roles={"b": "passive_control"},
        passive={"strategy_id": "b"},
    )
    ws.manifest["alignment"] = {
        "mode": "common_window",
        "requested_by_user": True,
        "reason": "short b series",
    }
    ws.strategy("b")["start_date"] = ws.dates[0].isoformat()
    ws.rewrite_series("b", ws.dates[1:-1], [0.0] * 3)
    with_activity(
        ws,
        HEADER
        + "2024-01-01,2024-01-02,a,1\n"
        + "2024-01-02,2024-01-03,b,1\n"
        + "2024-01-05,2024-01-08,b,0\n"
        + "2024-01-08,2024-01-09,b,1\n",
    )
    model = checked(ws)
    assert model.activity["rows_ignored"] == 3
    assert model.activity["flags"] == {"a": [None] * 3, "b": [True, None, None]}


def test_explained_gap_requires_evidence_for_full_interval(tmp_path):
    ws = make_workspace(tmp_path, {"a": [0.0] * 4}, {"a": 1.0})
    ws.manifest["calendar"]["explained_gaps"] = [{"date": "2024-01-03", "reason": "gap"}]
    ws.rewrite_series("a", [ws.dates[0], *ws.dates[2:]], [0.0] * 3)
    with_activity(ws, HEADER + "2024-01-02,2024-01-04,a,1\n")
    assert checked(ws).activity["flags"]["a"] == [None, True, None]
    rejected(with_activity(ws, HEADER + "2024-01-03,2024-01-04,a,1\n"))


def test_reuses_bound_file_checks(tmp_path, monkeypatch):
    ws = with_activity(issue_workspace(tmp_path, count=2))
    (tmp_path / "activity.csv").write_bytes(b"changed")
    rejected(ws, "sha256_mismatch")
    with_activity(ws, path="../activity.csv")
    rejected(ws, "path_invalid")
    with_activity(ws)
    sizes = [len((tmp_path / s["path"]).read_bytes()) for s in ws.manifest["strategies"]]
    budget = spa_io.ReadBudget(total=sum(sizes))
    monkeypatch.setattr(spa_io, "ReadBudget", lambda: budget)
    rejected(ws, "too_large")
