"""Read producer exports across the public CLI boundary, without provider calls."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from judgment_import import load_radar

SKILLS = Path(__file__).resolve().parents[3]
RANKER = SKILLS / "ai-trade-opportunity-ranker"
BUILDER = SKILLS / "intraday-market-state-builder"


def digest(data):
    wire = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(wire.encode()).hexdigest()


def run(script, *args):
    result = subprocess.run(
        [sys.executable, "-S", script, *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return json.loads(result.stdout)


@pytest.fixture(scope="module")
def originals():
    snap = run(
        BUILDER / "scripts/build_intraday_snapshot.py",
        "--input",
        BUILDER / "assets/replay.json",
    )
    ranks = run(RANKER / "scripts/rank_opportunities.py", "--demo")
    return snap, ranks


def manifest(snapshot, ranking, strategy="rebound"):
    versions = {
        k: ranking[k] for k in ("model", "rubric_id", "feature_version", "template_version")
    }
    versions.update(features="range-position-v1", rules="rank-gates-1")
    plan = {
        "schema_version": "1.0",
        "mode": "simulation",
        "strategy": strategy,
        "cadence_seconds": 300 if strategy == "vcp" else 60,
        "resolution": "quote",
        "hold_seconds": 60,
        "slots": 5,
        "initial_capital": 10000,
        "allocation_usd": 1000,
        "fee_bps": 1,
        "slippage_bps": 1,
        "delay_ms": 100,
        "review_ms": 100,
        "watchlist": [r["symbol"] for r in snapshot["rows"]],
        "sessions": [
            {
                "session_id": snapshot["session_id"],
                "open": snapshot["session_open"],
                "close": snapshot["session_close"],
                "cutoffs": [snapshot["as_of"]],
            }
        ],
        "versions": versions,
        "min_fit": ranking["rankings"][strategy]["minimum_fit"],
    }
    return {
        "plan": plan,
        "observations": [],
        "cycles": [{"snapshot": "state.json", "ranking": "rank.json"}],
    }


@pytest.fixture
def trial(tmp_path, originals):
    snap, rank = originals
    for name, item in (("state.json", snap), ("rank.json", rank)):
        (tmp_path / name).write_text(json.dumps(item))
    return manifest(snap, rank)


def read(folder, data):
    path = folder / "input.json"
    path.write_text(json.dumps(data))
    return load_radar(path)


def amend(path, **fields):
    item = json.loads(path.read_text())
    item.update(fields)
    path.write_text(json.dumps(item))


def test_import_real_demo_and_abstention(tmp_path, trial):
    cycle = read(tmp_path, trial)["cycles"][0]
    assert [c["symbol"] for c in cycle["candidates"]] == ["BREAK", "BOUNCE", "STALE", "EMPTY"]
    rejected, picked, stale, empty = cycle["candidates"]
    assert rejected["eligible"] and rejected["judgment"]["timing"] == "reject"
    assert not stale["eligible"] and not empty["eligible"]
    assert "stale" in stale["reasons"] and "missing" in empty["reasons"]
    assert picked["judgment"]["decision_at"] == "2025-01-10T14:35:15.060000Z"
    assert picked["judgment"]["available_at"] == "2025-01-10T14:35:15.075000Z"
    assert picked["feature_score"] == pytest.approx(80)
    trial["plan"]["strategy"] = "pullback"
    abstained = read(tmp_path, trial)["cycles"][0]["candidates"][1]
    assert abstained["eligible"] and abstained["judgment"]["status"] == "abstained"


@pytest.mark.parametrize("size", [30, 100, 500])
def test_pre_screen_and_faults_keep_the_denominator(tmp_path, size):
    path = tmp_path / "stress"
    run(RANKER / "scripts/benchmark_ranker.py", "--size", str(size), "--save-dir", path)
    snap, rank = [json.loads((path / (p + ".json")).read_text()) for p in ("snapshot", "ranking")]
    data = manifest(snap, rank)
    data["cycles"][0].update(snapshot="stress/snapshot.json", ranking="stress/ranking.json")
    if size == 30:
        data["cycles"][0]["shortlist"] = "stress/shortlist.json"
    candidates = read(tmp_path, data)["cycles"][0]["candidates"]
    assert len(candidates) == size and all(c["eligible"] for c in candidates)
    if size >= 100:
        assert candidates[1]["judgment"]["status"] == "timeout"
        assert candidates[1]["judgment"]["fit"] is None
    else:
        assert candidates[1]["candidate_id"] == "screen-2"
        amend(path / "shortlist.json", candidates=[])
        with pytest.raises(ValueError):
            read(tmp_path, data)


@pytest.mark.parametrize(
    "key,value",
    [
        ("mode", "observation"),
        ("dispatch_ms", 1000),
        ("session_id", "2026-01-01"),
        ("model", "other"),
        ("rubric_id", "wrong"),
        ("source", "unknown"),
        ("published_at", "2025-01-10T14:34:59Z"),
        ("watchlist_revision", "new"),
        ("matrix", []),
        ("feature_version", "future"),
        ("snapshot_id", "wrong"),
        ("adapter", "jev"),
        ("source_mode", "observation"),
    ],
)
def test_reject_mismatched_ranking(tmp_path, trial, key, value):
    amend(tmp_path / "rank.json", **{key: value})
    with pytest.raises(ValueError):
        read(tmp_path, trial)


@pytest.mark.parametrize(
    "field,value",
    [
        ("decision_at", "2025-01-10T14:35:50Z"),
        ("received_at", "2025-01-10T14:35:59Z"),
        ("expires_at", "2025-01-10T14:36:00Z"),
        ("data_status", "missing"),
        ("selected", True),
        ("source_rank", 20),
        ("fit", False),
        ("timing", "later"),
    ],
)
def test_reject_conflicting_matrix_payload(tmp_path, trial, field, value):
    path = tmp_path / "rank.json"
    r = json.loads(path.read_text())
    r["matrix"][1][field] = value
    path.write_text(json.dumps(r))
    with pytest.raises(ValueError):
        read(tmp_path, trial)


def test_freeze_plan_and_snapshot(tmp_path, trial):
    for field, value in [("mode", "recorded"), ("min_fit", 99), ("watchlist", ["BREAK"])]:
        with pytest.raises(ValueError):
            read(tmp_path, {**trial, "plan": {**trial["plan"], field: value}})
    amend(tmp_path / "state.json", source="wrong")
    with pytest.raises(ValueError):
        read(tmp_path, trial)


def test_only_local_unique_finite_json(tmp_path, trial):
    data = {**trial, "observations": "obs.json"}
    path = tmp_path / "obs.json"
    path.write_text("[]")
    assert read(tmp_path, data)["observations"] == []
    for payload in ['[{"x":1,"x":2}]', "[NaN]", "[1e999]"]:
        path.write_text(payload)
        with pytest.raises(ValueError):
            read(tmp_path, data)
    for name in ["../obs.json", str(path), "https://example.invalid/"]:
        with pytest.raises(ValueError):
            read(tmp_path, {**trial, "observations": name})


def test_omitted_symbols_and_strategy_exclusions(tmp_path, trial, originals):
    screen = {
        "snapshot_id": originals[0]["snapshot_id"],
        "candidates": [
            {
                "symbol": "BREAK",
                "candidate_id": "a",
                "source_rank": 1,
                "strategy_exclusions": {"rebound": ["blocked"]},
            }
        ],
    }
    path = tmp_path / "screen.json"
    path.write_text(json.dumps(screen))
    r = run(RANKER / "scripts/rank_opportunities.py", "--demo", "--shortlist", path)
    (tmp_path / "rank.json").write_text(json.dumps(r))
    trial["cycles"][0]["shortlist"] = "screen.json"
    cycle = read(tmp_path, trial)["cycles"][0]
    assert cycle["shortlist_verified"]
    rows = cycle["candidates"]
    assert len(rows) == 4 and not any(c["eligible"] for c in rows)
    assert rows[0]["reasons"] == ["blocked"]
    assert rows[1]["reasons"] == ["outside_shortlist"]


def test_market_replay_cannot_become_forward_recording(tmp_path, trial, originals):
    snap = {**originals[0], "mode": "observation"}
    snap.pop("snapshot_id")
    snap["snapshot_id"] = digest(snap)
    state = tmp_path / "state.json"
    state.write_text(json.dumps(snap))
    r = run(
        RANKER / "scripts/rank_opportunities.py",
        "--recorded",
        RANKER / "assets/recorded.json",
        "--snapshot",
        state,
    )
    (tmp_path / "rank.json").write_text(json.dumps(r))
    trial["plan"]["mode"] = "retrospective"
    cycle = read(tmp_path, trial)["cycles"][0]
    assert cycle["mode"] == "replay" and cycle["source_mode"] == "observation"
    trial["plan"]["mode"] = "recorded"
    with pytest.raises(ValueError):
        read(tmp_path, trial)


def monitor_event(rank):
    keys = (
        "schema_version",
        "mode",
        "source_mode",
        "source",
        "basis",
        "feed_coverage",
        "run_id",
        "watchlist_revision",
        "scope",
        "adapter",
        "model",
        "template_version",
        "feature_version",
        "rubric_version",
        "rubric_id",
        "snapshot_id",
        "session_id",
        "session_close",
        "as_of",
        "published_at",
    )
    event = {k: rank[k] for k in keys}
    cell = next(c for c in rank["matrix"] if c["strategy"] == "rebound" and c["selected"])
    event.update(
        {
            k: v
            for k, v in cell.items()
            if k not in ("eligible", "confidence", "selected", "evidence", "source_rank")
        }
    )
    now = "2025-01-10T14:35:16Z"
    return dict(
        event,
        watchlist_id="local",
        old_state=None,
        new_state="CANDIDATE",
        health="FRESH",
        kind="candidate_entered",
        alert_eligible=False,
        trigger=None,
        at=now,
        first_seen_at=now,
        entered_at=now,
        old_fit=None,
        old_rank=None,
        rank_change=None,
        fit_change=None,
    )


def test_monitor_audit_is_linked_without_changing_availability(tmp_path, trial, originals):
    event = monitor_event(originals[1])
    trial["events"] = "events.jsonl"
    path = tmp_path / trial["events"]

    def write(item):
        path.write_text(json.dumps(dict(item, event_id="sha256:" + digest(item))) + "\n")

    write(event)
    row = read(tmp_path, trial)["cycles"][0]["candidates"][1]
    assert row["monitor_events"][0]["kind"] == "candidate_entered"
    assert row["judgment"]["available_at"] == "2025-01-10T14:35:15.075000Z"
    path.write_text(path.read_text() * 2)
    with pytest.raises(ValueError):
        read(tmp_path, trial)
    for key, val in (
        ("run_id", "wrong"),
        ("snapshot_id", "unrelated"),
        ("candidate_id", "other"),
        ("at", "2025-01-10T14:35:15Z"),
        ("fit", 12),
    ):
        write({**event, key: val})
        with pytest.raises(ValueError):
            read(tmp_path, trial)


@pytest.fixture
def vcp_case(tmp_path, trial, originals):
    data = manifest(*originals, "vcp")
    data["cycles"][0]["vcp"] = {"BREAK": "signal.json"}
    signal = {
        "schema_version": "1.0",
        "mode": "signal",
        "symbol": "BREAK",
        "session": "2025-01-10",
        "as_of": "2025-01-10T14:35:01+00:00",
        "source": "fictional",
        "pivot": 100.0,
        "stop": 97.0,
        "max_entry": 102.0,
        "risk_per_share_at_cap": 5.0,
        "order_submitted": False,
        "status": "CONFIRMED",
        "reason": "CHECK_CURRENT_EXECUTABLE_PRICE_MANUALLY",
        "signal_start": "2025-01-10T14:30:00+00:00",
        "signal_close_at": "2025-01-10T14:35:00+00:00",
        "rvol": 1.5,
        "reference_sessions": 20,
    }
    (tmp_path / "signal.json").write_text(json.dumps(signal))
    return data


def test_vcp_signal_only_missing_and_invalidated(tmp_path, vcp_case):
    from judgment_study import prepare

    study = read(tmp_path, vcp_case)
    rows = study["cycles"][0]["candidates"]
    assert rows[0]["vcp"]["status"] == "confirmed" and rows[0]["max_entry"] == 102
    assert rows[0]["vcp"]["expires_at"] == "2025-01-10T14:40:00Z"
    assert rows[1]["vcp"]["status"] == "missing"
    assert prepare(study)["vcp_5m"][0]["selected"]
    amend(tmp_path / "signal.json", status="INVALIDATED")
    assert not prepare(read(tmp_path, vcp_case))["vcp_5m"][0]["selected"]
    vcp_case["cycles"][0].pop("vcp")
    assert prepare(read(tmp_path, vcp_case))["vcp_5m"][0]["missing"]


@pytest.mark.parametrize(
    "key,value",
    [
        ("session", "2024-01-10"),
        ("symbol", "OTHER"),
        ("mode", "replay"),
        ("source", "wrong"),
        ("max_entry", 103),
        ("signal_start", "2025-01-10T14:31:00Z"),
        ("as_of", "2025-01-10T14:35:16Z"),
        ("rvol", 1.4),
        ("reference_sessions", 19),
    ],
)
def test_reject_unbound_or_future_signal(tmp_path, vcp_case, key, value):
    amend(tmp_path / "signal.json", **{key: value})
    with pytest.raises(ValueError):
        read(tmp_path, vcp_case)


def test_packaged_import_selects_only_ready_candidate(tmp_path, trial):
    from judgment_study import evaluate

    example = SKILLS / "ai-judgment-backtester/assets/radar-manifest.json"
    result = evaluate(read(tmp_path, json.loads(example.read_text())))
    rows = result["arms"]["ai"]["rows"]
    assert [row["symbol"] for row in rows if row["selected"]] == ["BOUNCE"]
    assert rows[1]["execution"]["entry_at"] == "2025-01-10T14:35:16Z"
    assert rows[1]["execution"]["net"] < 0
    assert rows[0]["reason"] == "reject"
    assert result["arms"]["features"]["rows"][0]["execution"]["net"] > 0


def test_expiration_at_publication_preserves_common_opportunities(tmp_path, trial):
    from judgment_study import prepare

    records = json.loads((RANKER / "assets/recorded.json").read_text())
    records["records"]["BREAK"]["latency_ms"] = 1500
    replies = tmp_path / "replies.json"
    replies.write_text(json.dumps(records))
    ranks = run(
        RANKER / "scripts/rank_opportunities.py",
        "--recorded",
        replies,
        "--snapshot",
        tmp_path / "state.json",
        "--ttl",
        "1",
    )
    (tmp_path / "rank.json").write_text(json.dumps(ranks))
    study = read(tmp_path, trial)
    arms = prepare(study)
    for i in (0, 1):
        assert study["cycles"][0]["candidates"][i]["judgment"]["status"] == "expired"
        assert arms["features"][i]["selected"]
        assert arms["ai"][i]["reason"] == "late" and not arms["ai"][i]["selected"]


@pytest.mark.parametrize("include_shortlist", [True, False])
@pytest.mark.parametrize("block", [None, "expired", "stale"])
def test_late_ranker_start_preserves_only_real_opportunities(
    tmp_path, originals, monkeypatch, block, include_shortlist
):
    from judgment_plan import instant
    from judgment_study import evaluate

    monkeypatch.syspath_prepend(str(RANKER / "scripts"))
    import rank_engine

    # Recreate the producer's observation clock locally, without any model calls.
    snap = dict(originals[0], mode="observation", rows=originals[0]["rows"][:1])
    snap.pop("snapshot_id")
    snap["snapshot_id"] = digest(snap)
    candidate = dict(symbol="BREAK", candidate_id="a", source_rank=1)
    if block:
        candidate["strategy_exclusions"] = {"rebound": [block]}
    screen = dict(snapshot_id=snap["snapshot_id"], candidates=[candidate])
    rubric = json.loads((RANKER / "assets/criteria.json").read_text())
    clock = Mock()
    clock.now.return_value = instant("2025-01-10T14:35:17Z")
    monkeypatch.setattr(rank_engine, "datetime", clock)
    adapter = Mock()
    rank = rank_engine.rank(snap, rubric, adapter, ttl=1, shortlist=screen)
    adapter.assert_not_called()
    for name, item in (("state.json", snap), ("rank.json", rank), ("screen.json", screen)):
        (tmp_path / name).write_text(json.dumps(item))
    data = manifest(snap, rank)
    data["plan"]["mode"] = "recorded"
    if include_shortlist:
        data["cycles"][0]["shortlist"] = "screen.json"
    elif block != "stale":
        # The same matrix entry can mean a screening rule or a late start.
        with pytest.raises(ValueError, match="original shortlist"):
            read(tmp_path, data)
        return
    data["observations"] = [
        dict(symbol="BREAK", at="2025-01-10T14:35:15.500000Z", bid=100, ask=101),
        dict(symbol="BREAK", at="2025-01-10T14:36:16Z", bid=102, ask=103),
    ]
    study = read(tmp_path, data)
    row = study["cycles"][0]["candidates"][0]
    result = evaluate(study)
    if block:
        assert not row["eligible"] and row["reasons"] == [block]
        assert all(arm["daily"][0]["evidence_complete"] for arm in result["arms"].values())
        return
    assert row["eligible"] and row["judgment"]["status"] == "expired"
    for name in ("features", "rules"):
        assert result["arms"][name]["metrics"]["filled"] == 1
    assert result["arms"]["ai"]["rows"][0]["missing"]
    assert result["comparisons"]["ai_vs_features"]["paired_days"] == 0


@pytest.mark.parametrize("age", [{"max_bar_age_s": 15}, {"max_quote_age_s": 7}])
def test_market_window_at_cutoff_is_stale_even_if_builder_says_ok(tmp_path, age):
    from judgment_study import evaluate

    replay = json.loads((BUILDER / "assets/replay.json").read_text())
    replay.update(watchlist=["BREAK"], **age)
    replay["events"] = [e for e in replay["events"] if e["symbol"] in ("BREAK", "INDEX")]
    path = tmp_path / "replay.json"
    path.write_text(json.dumps(replay))
    snap = run(BUILDER / "scripts/build_intraday_snapshot.py", "--input", path)
    assert snap["rows"][0]["status"] == "ok"
    state = tmp_path / "state.json"
    state.write_text(json.dumps(snap))
    ranks = run(
        RANKER / "scripts/rank_opportunities.py",
        "--snapshot",
        state,
        "--recorded",
        RANKER / "assets/recorded.json",
    )
    assert "stale" in ranks["matrix"][0]["reasons"]
    (tmp_path / "rank.json").write_text(json.dumps(ranks))
    study = read(tmp_path, manifest(snap, ranks))
    row = study["cycles"][0]["candidates"][0]
    assert not row["eligible"] and row["data_status"] == "stale"
    result = evaluate(study)
    assert all(arm["metrics"]["missing"] == 1 for arm in result["arms"].values())
    assert result["comparisons"]["ai_vs_features"]["paired_days"] == 0


def test_vcp_publication_delay_never_moves_the_review_clock(tmp_path, vcp_case):
    from judgment_study import prepare

    vcp_case["cycles"][0]["vcp_available_at"] = {"BREAK": "2025-01-10T14:35:16Z"}
    arms = prepare(read(tmp_path, vcp_case))
    assert arms["vcp_5m"][0]["reason"] == "late_vcp" and not arms["vcp_5m"][0]["selected"]
    assert arms["features"][0]["selected"]
    vcp_case["cycles"][0]["vcp_available_at"] = {"BREAK": "2025-01-10T14:34:59Z"}
    with pytest.raises(ValueError):
        read(tmp_path, vcp_case)
