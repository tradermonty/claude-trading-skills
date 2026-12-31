"""Executable examples of the offline, shortlist, data-quality and publication contracts."""

import json
from pathlib import Path

import pytest
from benchmark_ranker import main as benchmark
from benchmark_ranker import workload
from rank_dispatch import Limits
from rank_engine import Recorded, rank
from rank_inputs import digest
from rank_jev import mock_response
from rank_opportunities import ASSETS, load, main


def seal(snapshot):
    snapshot.pop("snapshot_id", None)
    snapshot["snapshot_id"] = digest(snapshot)
    return snapshot


@pytest.fixture
def case():
    return [load(ASSETS / name) for name in ("snapshot.json", "criteria.json", "recorded.json")]


def evaluate(case, **kwargs):
    snapshot, rubric, recorded = case
    return rank(snapshot, rubric, Recorded(recorded), **kwargs)


def top(out):
    return {s: v["top_k"] for s, v in out["rankings"].items()}


def all_yes(job, timeout_s):
    return {
        "status": "ok",
        "response": mock_response(job, {s: (100, 1, "now") for s in job["strategies"]}),
    }


def test_demo_has_two_setups_and_can_leave_slots_empty(case):
    output = evaluate(case)
    assert output == evaluate(case)
    assert top(output) == {
        "vcp": ["BREAK"],
        "momentum": ["BREAK"],
        "rebound": ["BOUNCE"],
        "pullback": [],
    }
    assert output["coverage"] == {
        "cells": 16,
        "submitted": 7,
        "assessed": 6,
        "status_counts": {"ok": 6, "abstained": 1, "excluded": 9},
    }
    assert output["usage"]["calls"] == 2
    assert output["usage"]["estimated_cost_usd"] == pytest.approx(
        output["usage"]["estimated_input_tokens"] * 0.042 / 1e6
    )
    assert output["usage"]["reported_input_tokens"] is None
    vcp = output["matrix"][0]
    assert vcp["fit"] == 92 and vcp["confidence"] == 0.85
    assert vcp["received_at"] == "2025-01-10T14:35:10Z"
    assert vcp["expires_at"] == "2025-01-10T14:35:18Z"
    assert vcp["evidence"]["two_rising_closes"] == ["path"]
    assert output["matrix"][7]["timing"] == "abstain"
    assert all(c["rank"] is None for c in output["matrix"][8:])


def test_source_binding_and_registration_order(case):
    snap, _, _ = case
    selection = {
        "snapshot_id": snap["snapshot_id"],
        "candidates": [
            {"symbol": "BOUNCE", "candidate_id": "b", "source_rank": 2},
            {
                "symbol": "BREAK",
                "candidate_id": "a",
                "source_rank": 6,
                "strategy_exclusions": {"momentum": ["risk"]},
            },
        ],
    }
    output = rank(*case[:2], all_yes, shortlist=selection)
    first, _, momentum, _, second = output["matrix"][:5]
    assert first["candidate_id"] == "a" and second["candidate_id"] == "b"
    assert first["source_rank"] == 6 and momentum["reasons"] == ["risk"]
    assert "BREAK" not in top(output)["momentum"]
    assert top(output)["rebound"] == ["BOUNCE", "BREAK"]
    assert output["usage"]["reported_input_tokens"] > 0


def test_exclusions_are_absolute_even_with_perfect_scores(case):
    snap, rubric, _ = case
    selection = {
        "snapshot_id": snap["snapshot_id"],
        "candidates": [
            {
                "symbol": "BREAK",
                "candidate_id": "private-id",
                "source_rank": 1,
                "exclusions": ["risk_cap"],
            },
            {
                "symbol": "BOUNCE",
                "candidate_id": "x",
                "source_rank": 2,
                "plan_expires_at": snap["as_of"],
            },
            {"symbol": "STALE", "candidate_id": "y", "source_rank": 3},
            {"symbol": "EMPTY", "candidate_id": "z", "source_rank": 4},
        ],
    }
    result = rank(snap, rubric, all_yes, shortlist=selection)
    assert not any(top(result).values()) and result["usage"]["calls"] == 0
    assert all(not c["eligible"] and c["status"] == "excluded" for c in result["matrix"])
    assert "expired_plan" in result["matrix"][4]["reasons"]


def test_expiry_checked_at_publication_not_only_own_completion(case):
    snap, _, rec = case
    rec["records"]["BREAK"]["latency_ms"] = 1
    rec["records"]["BOUNCE"]["latency_ms"] = 140
    sl = {
        "snapshot_id": snap["snapshot_id"],
        "candidates": [
            {
                "symbol": "BREAK",
                "source_rank": 1,
                "candidate_id": "a",
                "plan_expires_at": "2025-01-10T14:35:15.050000Z",
            },
            {"symbol": "BOUNCE", "source_rank": 2, "candidate_id": "b"},
        ],
    }
    out = evaluate(case, shortlist=sl)
    assert top(out)["vcp"] == [] and top(out)["rebound"] == ["BOUNCE"]
    x = out["matrix"][0]
    assert x["status"] == "expired" and x["fit"] is None
    assert x["decision_at"] < x["expires_at"] < out["published_at"]


def test_fresh_quote_and_bar_required(case):
    case[2]["records"]["BREAK"]["latency_ms"] = 3000
    result = evaluate(case)
    assert result["matrix"][0]["status"] == "expired"
    snap, rubric, _ = case
    snap["max_bar_age_s"] = 10
    assert not any(top(rank(seal(snap), rubric, all_yes)).values())


def test_ended_observation_must_not_disguise_replay_as_current(case):
    snap, rubric, _ = case
    snap["mode"] = "observation"
    seal(snap)
    assert rank(snap, rubric, all_yes)["usage"]["calls"] == 0
    assert evaluate(case)["mode"] == "replay"


@pytest.mark.parametrize(
    "field,value",
    [
        ("stop", 98),
        ("max_entry", 100),
        ("frozen_at", "2025-01-10T14:31:00Z"),
        ("pivot", 101),
        ("pivot", False),
    ],
)
def test_vcp_gate_is_independent(case, field, value):
    snap, rubric, _ = case
    snap["rows"][0]["plan"][field] = value
    out = rank(seal(snap), rubric, all_yes)
    assert top(out)["vcp"] == [] and "BREAK" in top(out)["momentum"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("received_at", "2025-01-10T14:35:22Z"),
        ("complete", False),
        ("close", True),
        ("timestamp", "2025-01-10T14:35:10Z"),
        ("volume", -1),
    ],
)
def test_inconsistent_or_late_bar_does_not_escape(case, field, value):
    snap, rubric, _ = case
    snap["rows"][0]["bars"]["last_1m"][field] = value
    out = rank(seal(snap), rubric, all_yes)
    assert out["matrix"][0]["reasons"] == ["invalid_observation"]
    assert top(out)["rebound"] == ["BOUNCE"]


def test_missing_fields_are_local_and_no_partial_bar_used(case):
    snap, rubric, _ = case
    row = snap["rows"][0]
    row["features"]["rvol"] = None
    row["bars"]["last_5m"] = None
    row["plan"]["flags"] = ["PRIVATE"]
    sent = []

    def capture(job, timeout):
        sent.append(job["payload"])
        return all_yes(job, timeout)

    out = rank(seal(snap), rubric, capture)
    assert out["matrix"][0]["missing_inputs"] == ["close_5m", "rvol"]
    assert out["matrix"][2]["status"] == "excluded"
    assert out["matrix"][1]["eligible"]
    assert len(sent) == 2
    wire = json.dumps(sent)
    for item in (
        "PRIVATE",
        "BREAK",
        "BOUNCE",
        "101.5",
        "max_entry",
        "candidate_id",
        "snapshot_id",
        "watchlist_revision",
    ):
        assert item not in wire


def test_reject_old_judgments_from_changed_criteria_or_market(case):
    snap, rubric, rec = case
    rubric["strategies"]["vcp"]["instructions"] += " New criterion."
    assert not any(top(evaluate(case)).values())
    snap["run_id"] = "different"
    with pytest.raises(ValueError, match="snapshot_id"):
        evaluate(case)
    seal(snap)
    assert evaluate(case)["coverage"]["status_counts"]["malformed"] == 7
    rec["records"].clear()
    out = evaluate(case)
    assert out["usage"]["calls"] == 0 and out["coverage"]["submitted"] == 0


def test_ledger_ties_and_reordering(case):
    rubric = case[1]
    snap, sl, rec = workload(30, rubric)
    out = rank(snap, rubric, Recorded(rec), shortlist=sl)
    info = out["rankings"]["rebound"]
    assert info["top_k"] == ["SIM002", "SIM007", "SIM011", "SIM019", "SIM027"]
    assert info["source_top_k"] == [f"SIM{i:03}" for i in range(1, 6)]
    assert info["promoted"] == info["top_k"][1:]
    assert info["displaced"] == ["SIM001", "SIM003", "SIM004", "SIM005"]
    assert [
        c["rank"] for c in out["matrix"] if c["strategy"] == "rebound" and c["symbol"] == "SIM029"
    ] == [6]
    sl["candidates"].reverse()
    rec["records"] = dict(reversed(list(rec["records"].items())))
    assert rank(snap, rubric, Recorded(rec), shortlist=sl)["matrix"] == out["matrix"]


def test_500_by_four_with_mixed_faults(case):
    rubric = case[1]
    snap, _, rec = workload(500, rubric)
    out = rank(snap, rubric, Recorded(rec), limits=Limits(deadline_s=1))
    assert len({(c["symbol"], c["strategy"]) for c in out["matrix"]}) == 2000
    assert out["coverage"]["status_counts"] == {
        "rate_limited": 4,
        "timeout": 4,
        "partial": 1,
        "malformed": 1,
        "late": 4,
        "failed": 4,
        "ok": 1982,
    }
    assert out["usage"]["calls"] == 500
    assert all(c["status"] == "ok" for c in out["matrix"] if c["selected"])
    assert out["coverage"]["assessed"] == 1982


@pytest.mark.parametrize(
    "option", [{"ttl": False}, {"ttl": -1}, {"rate": float("nan")}, {"top_k": 0}]
)
def test_bad_review_parameters(case, option):
    with pytest.raises(ValueError):
        evaluate(case, **option)


@pytest.mark.parametrize(
    "update",
    [
        {"source_rank": True},
        {"symbol": "UNKNOWN"},
        {"extra": 2},
        {"strategy_exclusions": {"other": ["x"]}},
        {"exclusions": "no"},
    ],
)
def test_bad_shortlist(case, update):
    c = {"symbol": "BREAK", "candidate_id": "one", "source_rank": 1, **update}
    with pytest.raises(ValueError):
        evaluate(case, shortlist={"snapshot_id": case[0]["snapshot_id"], "candidates": [c]})


def test_command_line_files_and_replay(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    out = tmp_path / "ranking.json"
    log = tmp_path / "audit.jsonl"
    args = ["--demo", "--history", str(log)]
    assert main(args + ["--output", str(out)]) == 0
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out) == load(out)
    assert [json.loads(line) for line in log.read_text().splitlines()] == [load(out)] * 2
    assert main(args + ["--output", str(out)]) == 2
    assert main(["--snapshot", str(ASSETS / "snapshot.json"), "--jev"]) == 2
    assert "TYPESAFE_API_KEY" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["--jev", "--demo"])


def test_benchmark_generates_replayable_files(tmp_path, capsys):
    path = tmp_path / "input"
    assert benchmark(["--size", "30", "--save-dir", str(path)]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "--snapshot",
                str(path / "snapshot.json"),
                "--recorded",
                str(path / "recorded.json"),
                "--shortlist",
                str(path / "shortlist.json"),
                "--deadline-s",
                "1",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out) == load(path / "ranking.json")
    assert benchmark(["--size", "30", "--save-dir", str(path)]) == 2


def test_original_fixture_from_builder_is_still_compatible():
    source = (
        Path(__file__).resolve().parents[3]
        / "intraday-market-state-builder"
        / "assets"
        / "snapshot.json"
    )
    assert load(ASSETS / "snapshot.json") == load(source)
