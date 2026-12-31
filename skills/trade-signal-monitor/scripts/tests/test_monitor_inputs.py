"""Boundary between point-in-time Trade Radar inputs and the monitor."""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from monitor_inputs import STRATEGIES, digest, instant, normalize, stamp

SKILLS = Path(__file__).resolve().parents[3]
BUILDER = SKILLS / "intraday-market-state-builder"
RANKER = SKILLS / "ai-trade-opportunity-ranker"


def _offline(skill, name, *args):
    process = subprocess.run(
        [sys.executable, "-S", skill / "scripts" / name, *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return json.loads(process.stdout)


@pytest.fixture(scope="module")
def trial():
    market = _offline(
        BUILDER, "build_intraday_snapshot.py", "--input", BUILDER / "assets/replay.json"
    )
    ranks = _offline(RANKER, "rank_opportunities.py", "--demo")
    return market, ranks


@pytest.fixture
def rules():
    cutoff = "2025-01-10T14:35:10Z"
    snapshot = {
        "schema_version": "rules-1.0",
        "mode": "simulation",
        "run_id": "scan",
        "source": "example",
        "session_id": "2025-01-10",
        "session_close": "2025-01-10T21:00:00Z",
        "watchlist_revision": "demo",
        "snapshot_id": "demo-1",
        "as_of": cutoff,
        "rows": [
            {
                "symbol": s,
                "status": "ok",
                "received_at": cutoff,
                "expires_at": "2025-01-10T14:35:40Z",
            }
            for s in ["SECOND", "FIRST"]
        ],
    }
    results = {
        "schema_version": "1.0",
        "adapter": "rules",
        "snapshot_id": "demo-1",
        "scope": "watchlist",
        "published_at": "2025-01-10T14:35:12Z",
        "rubric_version": "demo",
        "matrix": [
            {"symbol": s, "strategy": st, "status": "missing"}
            for s in ["FIRST", "SECOND"]
            for st in STRATEGIES
        ],
    }
    results["matrix"][0].update(status="ok", selected=True, rank=1, fit=77, timing="now")
    return snapshot, results


def test_two_real_skills_feed_the_monitor(trial):
    before = deepcopy(trial)
    cycle = normalize(*trial)
    assert trial == before
    assert cycle["symbols"] == ["BREAK", "BOUNCE", "STALE", "EMPTY"]
    assert len(cycle["matrix"]) == 16
    assert cycle["adapter"] == "recorded" and cycle["mode"] == "simulation"
    selections = [(c["symbol"], c["strategy"]) for c in cycle["matrix"] if c["selected"]]
    assert selections == [("BREAK", "vcp"), ("BREAK", "momentum"), ("BOUNCE", "rebound")]
    assert cycle["matrix"][0]["expires_at"] == "2025-01-10T14:35:18Z"
    assert cycle["matrix"][0]["received_at"] == "2025-01-10T14:35:10Z"


@pytest.mark.parametrize("n", [30, 100, 200, 500])
def test_real_rank_matrix_size_and_faults(tmp_path, n):
    folder = tmp_path / "rank"
    _offline(RANKER, "benchmark_ranker.py", "--size", str(n), "--save-dir", folder)
    snap, ranked = [
        json.loads((folder / (name + ".json")).read_text()) for name in ("snapshot", "ranking")
    ]
    cycle = normalize(snap, ranked)
    assert len(cycle["symbols"]) == n
    assert len(cycle["matrix"]) == n * 4
    assert cycle["scope"] == ("shortlist" if n == 30 else "watchlist")
    assert sum(c["status"] == "ok" for c in cycle["matrix"]) == (90 if n == 30 else n * 4 - 18)


@pytest.mark.parametrize(
    "field",
    [
        "snapshot_id",
        "mode",
        "source_mode",
        "run_id",
        "session_id",
        "watchlist_revision",
        "as_of",
        "basis",
        "source",
        "session_close",
        "schema_version",
        "adapter",
        "snapshot_version",
    ],
)
def test_rank_identity_is_bound_to_snapshot(trial, field):
    market, ranks = deepcopy(trial)
    ranks[field] = "other"
    with pytest.raises(ValueError):
        normalize(market, ranks)


def test_snapshot_digest_and_observation_replay(trial):
    market, ranks = deepcopy(trial)
    market["mode"] = ranks["source_mode"] = "observation"
    ranks["mode"] = "replay"
    with pytest.raises(ValueError):
        normalize(market, ranks)
    market.pop("snapshot_id")
    ranks["snapshot_id"] = market["snapshot_id"] = digest(market)
    assert normalize(market, ranks)["mode"] == "replay"
    ranks["mode"] = "observation"
    with pytest.raises(ValueError):
        normalize(market, ranks)


@pytest.mark.parametrize(
    "mutation",
    [
        {"fit": 100.01},
        {"fit": False},
        {"fit": float("nan")},
        {"timing": "wait"},
        {"rank": 2},
        {"rank": True},
        {"eligible": False},
        {"confidence": 1.1},
        {"data_status": "invalid"},
        {"selected": False},
        {"source_rank": 0},
        {"received_at": "2025-01-10T14:35:13Z"},
        {"strategy": "novel"},
        {"missing_inputs": ["pivot"]},
        {"status": "failed"},
    ],
)
def test_inconsistent_ranked_candidates_rejected(trial, mutation):
    market, ranks = deepcopy(trial)
    ranks["matrix"][0].update(mutation)
    with pytest.raises(ValueError):
        normalize(market, ranks)


def test_shortlist_preserves_broad_order_and_explicit_absence(rules):
    market, results = rules
    results["scope"] = "shortlist"
    results["matrix"] = results["matrix"][:4]
    cycle = normalize(market, results)
    assert cycle["symbols"] == ["SECOND", "FIRST"]
    assert [c["symbol"] for c in cycle["matrix"]] == ["FIRST"] * 4
    assert not cycle["matrix"][1]["selected"]
    assert cycle["matrix"][0]["decision_at"] == results["published_at"]
    results["matrix"].pop()
    with pytest.raises(ValueError):
        normalize(market, results)


def test_rule_clock_is_capped_by_snapshot_and_decision(rules):
    market, results = rules
    selected = results["matrix"][0]
    selected["expires_at"] = "2025-01-10T18:00:00Z"
    assert normalize(*rules)["matrix"][4]["expires_at"] == market["rows"][1]["expires_at"]
    selected["expires_at"] = results["published_at"]
    cell = normalize(*rules)["matrix"][4]
    assert cell["status"] == "expired" and not cell["selected"]
    assert cell["fit"] is None and cell["rank"] is None


def test_rules_can_read_real_snapshot(trial, rules):
    market, _ = trial
    results = rules[1]
    results.update(
        scope="shortlist", snapshot_id=market["snapshot_id"], published_at="2025-01-10T14:35:17Z"
    )
    results["matrix"] = results["matrix"][:4]
    for cell in results["matrix"]:
        cell["symbol"] = "BREAK"
    assert normalize(market, results)["matrix"][0]["expires_at"] == "2025-01-10T14:35:18Z"


@pytest.mark.parametrize("status", ["missing", "invalid", "stale"])
def test_failed_market_data_cannot_pass_rules(rules, status):
    market, results = rules
    market["rows"][1].update(status=status, received_at=None)
    cell = normalize(market, results)["matrix"][4]
    assert cell["status"] != "ok" and not cell["selected"] and not cell["eligible"]
    assert cell["data_status"] == status


@pytest.mark.parametrize(
    "mutation",
    [
        {"selected": 1},
        {"rank": None},
        {"rank": 0},
        {"fit": None},
        {"timing": "wait"},
        {"decision_at": "2025-01-10T14:35:13Z"},
        {"decision_at": "2025-01-10T14:35:09Z"},
        {"decision_at": "2025-01-10T14:35:10+00:00"},
        {"eligible": 0},
        {"missing_inputs": "unknown"},
        {"status": "missing"},
        {"symbol": "FOREIGN"},
        {"strategy": "pullback"},
    ],
)
def test_rules_reject_ambiguous_or_late_inputs(rules, mutation):
    market, results = rules
    results["matrix"][0].update(mutation)
    with pytest.raises(ValueError):
        normalize(market, results)


@pytest.mark.parametrize("stamp_text", ["2025-01-10T14:35:13Z", "2025-01-10T14:35:13.001230Z"])
def test_utc_instants(stamp_text):
    assert stamp(instant(stamp_text)) == stamp_text


def test_later_cutoff_never_reuses_recording(tmp_path):
    destination = tmp_path / "new_snapshot.json"
    market = _offline(
        BUILDER,
        "build_intraday_snapshot.py",
        "--input",
        BUILDER / "assets/replay.json",
        "--as-of",
        "2025-01-10T14:35:35Z",
    )
    destination.write_text(json.dumps(market), encoding="utf-8")
    ranks = _offline(
        RANKER,
        "rank_opportunities.py",
        "--snapshot",
        destination,
        "--recorded",
        RANKER / "assets/recorded.json",
    )
    cycle = normalize(market, ranks)
    assert not any(c["selected"] for c in cycle["matrix"])
    assert cycle["matrix"][0]["status"] == "malformed"


@pytest.mark.parametrize("field", ["source_rank", "candidate_id"])
def test_watchlist_rank_identity_must_match_the_builder(trial, field):
    market, ranks = deepcopy(trial)
    for item in ranks["matrix"][:4]:
        item[field] = "OTHER" if field == "candidate_id" else 10
    with pytest.raises(ValueError):
        normalize(market, ranks)


@pytest.mark.parametrize(
    "mutator",
    [
        lambda r: r.update(scope="shortlist"),
        lambda r: r["usage"].update(simulated=False),
        lambda r: r["coverage"].update(assessed=0),
        lambda r: r["rankings"]["rebound"].update(top_k=[]),
        lambda r: r["matrix"].pop(),
        lambda r: r["matrix"][0].update(confidence=None),
    ],
)
def test_missing_or_conflicting_rank_metadata(trial, mutator):
    market, ranks = deepcopy(trial)
    mutator(ranks)
    with pytest.raises(ValueError):
        normalize(market, ranks)


@pytest.mark.parametrize("seen", ["2025-01-09T14:35:10Z", "2025-01-10T14:35:11Z", None])
def test_fresh_rules_require_a_current_session_receipt(rules, seen):
    market, results = rules
    market["rows"][1]["received_at"] = seen
    with pytest.raises(ValueError):
        normalize(market, results)


def test_market_closes_before_rules_expire(rules):
    market, results = rules
    market["session_close"] = "2025-01-10T14:35:11Z"
    item = normalize(market, results)["matrix"][4]
    assert item["status"] == "expired" and not item["selected"]
    assert item["expires_at"] == market["session_close"]


@pytest.mark.parametrize(
    "value", ["2025-01-10", "2025-01-10T14:35:10.1Z", "2025-01-10T14:35:10+00:00", True, []]
)
def test_non_builder_timestamps(value):
    with pytest.raises(ValueError):
        instant(value)


@pytest.mark.parametrize(
    ("flow", "received", "expires"),
    [
        (dict(quote_status="stale", trade_at="2025-01-10T14:34:15Z"), "01", "14:36:15"),
        (
            dict(spread_bps=None, signed_volume=None, unknown_volume=None, trades_per_min=None),
            "01",
            "14:36:15",
        ),
        (dict(spread_bps=0, signed_volume=0), "10", "14:35:18"),
        (dict(quote_at="2025-01-10T14:35:04Z"), "10", "14:36:10"),
        (dict(quote_at="2025-01-10T14:35:05Z"), "10", "14:35:15"),
    ],
)
def test_optional_flow_uses_the_ranker_receipt_and_expiry(trial, tmp_path, flow, received, expires):
    market = deepcopy(trial[0])
    market["rows"][0]["flow"].update(flow)
    market.pop("snapshot_id")
    market["snapshot_id"] = digest(market)
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(market), encoding="utf-8")
    ranks = _offline(
        RANKER,
        "rank_opportunities.py",
        "--snapshot",
        path,
        "--recorded",
        RANKER / "assets/recorded.json",
    )
    cycle = normalize(market, ranks)
    assert (
        cycle["matrix"][0]["received_at"]
        == ranks["matrix"][0]["received_at"]
        == f"2025-01-10T14:35:{received}Z"
    )
    assert (
        cycle["matrix"][0]["expires_at"]
        == ranks["matrix"][0]["expires_at"]
        == f"2025-01-10T{expires}Z"
    )


def test_partial_only_and_missing_rows(tmp_path):
    path = tmp_path / "snapshot.json"
    source = tmp_path / "partial.json"
    tape = json.loads((BUILDER / "assets/replay.json").read_text(encoding="utf-8"))
    partial = next(row for row in tape["events"] if row["type"] == "bar" and not row["complete"])
    partial["timestamp"] = partial["received_at"] = "2025-01-10T14:30:10Z"
    source.write_text(json.dumps(tape), encoding="utf-8")
    market = _offline(
        BUILDER, "build_intraday_snapshot.py", "--input", source, "--as-of", "2025-01-10T14:30:15Z"
    )
    assert market["rows"][0]["bars"]["partial_1m"] is not None
    path.write_text(json.dumps(market), encoding="utf-8")
    ranks = _offline(
        RANKER,
        "rank_opportunities.py",
        "--snapshot",
        path,
        "--recorded",
        RANKER / "assets/recorded.json",
    )
    cycle = normalize(market, ranks)
    assert {c["data_status"] for c in cycle["matrix"]} == {"missing"}
    assert not any(c["selected"] for c in cycle["matrix"])


def test_basis_and_feed_are_part_of_identity(trial, rules):
    replay = normalize(*trial)
    assert (replay["basis"], replay["feed_coverage"]) == ("raw", "synthetic")
    compact = normalize(*rules)
    assert compact["basis"] is compact["feed_coverage"] is None
    rules[0]["basis"] = False
    with pytest.raises(ValueError):
        normalize(*rules)


def test_shortlist_retains_market_clocks_of_unreviewed_symbols(rules):
    market, results = rules
    results["scope"] = "shortlist"
    results["matrix"] = results["matrix"][:4]
    market["rows"][0]["expires_at"] = market["as_of"]
    cycle = normalize(market, results)
    assert list(cycle["market"]) == ["SECOND", "FIRST"]
    assert cycle["market"]["SECOND"] == {
        "status": "ok",
        "received_at": market["as_of"],
        "expires_at": market["as_of"],
    }
    assert all(item["symbol"] == "FIRST" for item in cycle["matrix"])


def test_builder_market_preserves_receipts_and_deadlines(trial):
    clocks = normalize(*trial)["market"]
    assert clocks["BREAK"] == {
        "status": "ok",
        "received_at": "2025-01-10T14:35:10Z",
        "expires_at": "2025-01-10T14:35:18Z",
    }
    assert clocks["BOUNCE"]["expires_at"] == "2025-01-10T14:36:30Z"
    assert clocks["STALE"]["expires_at"] == "2025-01-10T14:32:30Z"
    assert clocks["EMPTY"]["received_at"] is None
