"""Exercise durable receipts and holdout protection through the installed journal."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import rs_journal as journal
from rs_common import digest, sibling


@pytest.fixture
def cfg():
    return {
        "family_id": "example-family",
        "hypothesis_id": "example-hypothesis",
        "revision_id": "example-revision",
        "holdout_id": "example-holdout",
        "run_id": "final-001",
        "execution_id": "example-one",
        "strategy_version": "demo-v1",
        "data_version": "market-v1",
        "objective": "total_return",
        "comparator": "cash",
        "costs": {"fee_bps": 1, "slippage_bps": 3},
        "runner": "external-v1",
        "seed": 17,
        "budget": {"runs": 20},
        "periods": {
            "development": {"start": "2024-01-01", "end": "2024-01-31"},
            "validation": {"start": "2024-02-01", "end": "2024-02-29"},
            "final": {"start": "2024-03-01", "end": "2024-03-31"},
        },
        "final_checks": ["A1", "A2", "A4", "A6", "A7"],
        "plan_sha256": digest("fictional plan"),
        "final_data_sha256": digest("fictional final data"),
    }


@pytest.fixture
def store():
    return sibling(journal.JOURNAL, "journal_store")


@pytest.fixture
def log(cfg, tmp_path):
    path = tmp_path / "journal"
    journal.demo(cfg, path)
    return path


def edge(kind, **payload):
    return {"type": kind, "payload": payload}


def validation(cfg):
    src = {"kind": "backtester_output", "tool": "strategy-robustness-tester", "tool_version": "1.0"}
    period = cfg["periods"]["validation"]
    metrics = {"total_return": 0.05, "max_drawdown": 0.02, "improvement": 0.05}
    events = []
    winners = []
    for i in range(2):
        params = {"kind": "baseline"}
        shared = {"data_period": period, "trial_id": f"tr-{i}"}
        run_id = f"measured-{i}"
        events.extend(
            [
                dict(
                    edge(
                        "trial_registered",
                        **shared,
                        revision_id=cfg["revision_id"],
                        origin="grid_cell",
                        params=params,
                        rule_fingerprint={"kind": "sha256", "value": digest(i)},
                    ),
                    source=src,
                ),
                dict(
                    edge(
                        "run_recorded",
                        **shared,
                        run_id=run_id,
                        status="scored",
                        metrics=metrics,
                        strategy_version=cfg["strategy_version"],
                        sharpe={"value": 0.7, "unit": "annualized", "periods_per_year": 252},
                    ),
                    source=src,
                ),
            ]
        )
        winners.append(
            {"candidate_id": f"winner-{i}", "run_id": run_id, "params": params, "metrics": metrics}
        )
    return {"candidates": winners, "events": events, "runs": 2}


def validated(cfg, log):
    journal.register(cfg, log)
    journal.record(cfg, log, "explore", {"events": [], "candidates": [], "runs": 0})
    result = validation(cfg)
    journal.record(cfg, log, "validate", result)
    return result["candidates"][0]


def outcome(cfg, winner):
    return {
        "candidate_id": winner["candidate_id"],
        "run_id": cfg["run_id"],
        "strategy_version": cfg["strategy_version"],
        "status": "completed",
        "metrics": {"total_return": 0.02, "max_drawdown": 0.01, "improvement": 0.02},
        "sharpe": 0.6,
    }


@pytest.mark.parametrize("timing", ["before_freeze", "before_release"])
def test_corrected_winner_cannot_spend_the_holdout(cfg, log, store, timing):
    winner = validated(cfg, log)
    if timing == "before_release":
        journal.freeze(cfg, log, winner)
    original = next(
        e for e in store.read_journal(log).events if e["payload"].get("run_id") == winner["run_id"]
    )
    payload = original["payload"]
    correction = {
        **edge(
            "run_recorded", **{**payload, "metrics": {**payload["metrics"], "total_return": -0.2}}
        ),
        "supersedes": original["event_id"],
        "correction_reason": "Fictional revision of validation returns",
    }
    store.write_events(log, [correction], capture="contemporaneous")
    with pytest.raises(ValueError, match="corrected run"):
        if timing == "before_freeze":
            journal.freeze(cfg, log, winner)
        else:
            journal.release(cfg, log)
    assert not journal.has_view(cfg, log)


def test_real_ledger_frozen_trial_and_lost_ack(cfg, log, store, monkeypatch):
    winner = validated(cfg, log)
    receipt = journal.record(cfg, log, "validate", validation(cfg))
    assert receipt["runs"] == 2
    frozen = journal.freeze(cfg, log, winner)
    assert journal.freeze(cfg, log, winner) == frozen
    assert not journal.has_view(cfg, log)
    released = journal.release(cfg, log)
    assert journal.has_view(cfg, log)
    with pytest.raises(ValueError, match="used"):
        journal.release(cfg, log)
    result = outcome(cfg, winner)
    real_write = store.write_events

    def lost_ack(*args, **kwargs):
        real_write(*args, **kwargs)
        raise OSError("lost journal acknowledgement")

    with monkeypatch.context() as mp:
        mp.setattr(store, "write_events", lost_ack)
        with pytest.raises(OSError, match="lost journal"):
            journal.finish(cfg, log, winner, result)
    before = (log / "events.jsonl").read_bytes()
    journal.finish(cfg, log, winner, result)
    assert (log / "events.jsonl").read_bytes() == before
    with pytest.raises(ValueError, match="conflicting_event_id"):
        journal.finish(cfg, log, winner, dict(result, sharpe=0.81))
    assert not store.validate_journal(log)["rule_violations"]
    events = store.read_journal(log).events
    trial = next(e for e in events if e["payload"].get("trial_id") == frozen["trial_id"])
    assert trial["type"] == "trial_registered" and trial["capture"] == "contemporaneous"
    assert trial["seq"] < next(e["seq"] for e in events if e["type"] == "frozen")
    assert [e["event_id"] for e in events if e["type"] == "holdout_viewed"] == [
        released["event_id"]
    ]
    assert [e["capture"] for e in events if e["type"] == "run_recorded"] == [
        "retrospective_import",
        "retrospective_import",
        "contemporaneous",
    ]
    ledger = journal.ledger(cfg, log)
    assert ledger["schema"] == "strategy_trial_ledger" and ledger["run_id"] == cfg["run_id"]
    assert len(ledger["trials"]) == 3 and ledger["holdout"]["access_count"] == 1
    assert [t["trial_id"] for t in ledger["trials"] if t["selected"]] == ["tr-0"]
    assert ledger["history_completeness"] == "partial"


def test_lineage_access_survives_renaming_retraction(cfg, log, store):
    old = "parent-branch"
    ops = [
        edge(
            "hypothesis_declared",
            hypothesis_id=old,
            family_id=cfg["family_id"],
            name="Original approach",
        ),
        edge("alias_added", target_id=old, alias="Renamed approach"),
        edge(
            "pivoted",
            decision_id="pivot-test",
            from_hypothesis_id=old,
            to_hypothesis_id=cfg["hypothesis_id"],
            reason="Reformulated claim",
        ),
        edge(
            "holdout_viewed",
            view_id="old-view",
            hypothesis_id=old,
            period=cfg["periods"]["final"],
            purpose="diagnostic",
        ),
    ]
    batch = store.write_events(log, ops, capture="contemporaneous")
    retract = dict(
        edge("event_retracted"),
        supersedes=batch["appended"][-1]["event_id"],
        correction_reason="Previously entered in error",
    )
    store.write_events(log, [retract], capture="contemporaneous")
    with pytest.raises(ValueError, match="used"):
        journal.register(cfg, log)


def test_another_writer_between_freshness_check_and_append(cfg, log, store, monkeypatch):
    winner = validated(cfg, log)
    journal.freeze(cfg, log, winner)
    original = store.write_events

    def race(*args, **kwargs):
        view = edge(
            "holdout_viewed",
            view_id="another-view",
            purpose="diagnostic",
            hypothesis_id=cfg["hypothesis_id"],
            period=cfg["periods"]["final"],
        )
        original(log, [view], capture="contemporaneous")
        return original(*args, **kwargs)

    with monkeypatch.context() as mp:
        mp.setattr(store, "write_events", race)
        with pytest.raises(ValueError, match="Journal changed"):
            journal.release(cfg, log)
    assert not journal.has_view(cfg, log)
    with pytest.raises(ValueError, match="used"):
        journal.release(cfg, log)


def test_unknown_history_blocks_release(cfg, log, store):
    journal.freeze(cfg, log, validated(cfg, log))
    declared = edge(
        "history_scope_declared",
        family_id=cfg["family_id"],
        trials_completeness="partial",
        holdout_access_completeness="unknown",
        covers_since="2024-01-01",
    )
    store.write_events(log, [declared], capture="contemporaneous")
    with pytest.raises(ValueError, match="unknown"):
        journal.release(cfg, log)
    assert not journal.has_view(cfg, log)


def test_stale_plan_and_unsafe_paths(cfg, log, tmp_path):
    assert journal.register(cfg, log) == journal.register(cfg, log)
    with pytest.raises(ValueError, match="changed"):
        journal.register(dict(cfg, plan_sha256=digest("new")), log)
    with pytest.raises(ValueError, match="objective"):
        journal.register(dict(cfg, comparator="other"), log)
    with pytest.raises(ValueError, match="Missing journal"):
        journal.register(dict(cfg, revision_id="other"), log)
    with pytest.raises(ValueError, match="Wrong journal"):
        journal.register(
            dict(cfg, periods={**cfg["periods"], "final": cfg["periods"]["development"]}), log
        )
    with pytest.raises(ValueError, match="new journal"):
        journal.demo(cfg, log)
    alt = tmp_path / "symlink"
    try:
        alt.symlink_to(log, target_is_directory=True)
    except OSError:
        pytest.skip("Cannot create directory symlink")
    with pytest.raises(ValueError, match="Unsafe"):
        journal.register(cfg, alt)


@pytest.mark.parametrize(
    "invalid", ["period", "revision", "run_id", "supersedes", "missing", "stage"]
)
def test_tainted_imports_do_not_pollute_history(cfg, log, invalid):
    journal.register(cfg, log)
    result = validation(cfg)
    if invalid == "period":
        result["events"][0]["payload"]["data_period"] = cfg["periods"]["final"]
    elif invalid == "revision":
        result["events"][0]["payload"]["revision_id"] = "unrelated"
    elif invalid == "run_id":
        result["events"][1]["payload"]["run_id"] = cfg["run_id"]
    elif invalid == "supersedes":
        result["events"][1]["supersedes"] = "made-up"
    elif invalid == "missing":
        result["events"].pop()
    before = (log / "events.jsonl").read_bytes()
    with pytest.raises(ValueError):
        journal.record(cfg, log, "other" if invalid == "stage" else "validate", result)
    assert (log / "events.jsonl").read_bytes() == before


@pytest.mark.parametrize(
    "status,expected", [("failed", "failed_pre_score"), ("completed", "invalid_after_score")]
)
def test_final_failure_never_releases_another_winner(cfg, log, status, expected):
    winner = validated(cfg, log)
    with pytest.raises(ValueError, match="Different validation winner"):
        journal.freeze(cfg, log, validation(cfg)["candidates"][1])
    journal.freeze(cfg, log, winner)
    result = outcome(cfg, winner)
    result.pop("metrics")
    result["status"] = status
    with pytest.raises(ValueError, match="Missing journal"):
        journal.finish(cfg, log, winner, result)
    journal.release(cfg, log)
    assert journal.finish(cfg, log, winner, result)["status"] == expected
    with pytest.raises(ValueError, match="used"):
        journal.release(cfg, log)


def test_diagnostic_import_and_missing_sharpe(cfg, log):
    journal.register(cfg, log)
    diagnostic = dict(
        edge(
            "holdout_viewed",
            view_id="validation-v",
            purpose="diagnostic",
            hypothesis_id=cfg["hypothesis_id"],
            period=cfg["periods"]["validation"],
        ),
        source={
            "kind": "backtester_output",
            "tool": "genetic-strategy-search",
            "tool_version": "1.0",
        },
    )
    journal.record(cfg, log, "explore", {"events": [diagnostic]})
    result = validation(cfg)
    for event in result["events"]:
        event["payload"].pop("sharpe", None)
    journal.record(cfg, log, "validate", result)
    winner = result["candidates"][0]
    journal.freeze(cfg, log, winner)
    journal.release(cfg, log)
    reply = outcome(cfg, winner)
    reply.pop("sharpe")
    journal.finish(cfg, log, winner, reply)
    assert journal.ledger(cfg, log) is None


@pytest.mark.parametrize("timing", ["before_result", "after_result", "never"])
def test_selection_prefix_retains_extra_access(cfg, log, store, timing):
    winner = validated(cfg, log)
    journal.freeze(cfg, log, winner)
    journal.release(cfg, log)
    original = journal.ledger(cfg, log)
    assert not original["holdout"]["reused"]
    assert original["holdout"]["access_count"] == 1

    def extra_view():
        event = edge(
            "holdout_viewed",
            view_id="extra-view",
            hypothesis_id=cfg["hypothesis_id"],
            purpose="diagnostic",
            holdout_id=cfg["holdout_id"],
        )
        store.write_events(log, [event], capture="contemporaneous")

    if timing == "before_result":
        extra_view()
    journal.finish(cfg, log, winner, outcome(cfg, winner))
    if timing == "after_result":
        extra_view()
    after = journal.ledger(cfg, log)
    if timing == "never":
        assert original == after
        assert store.read_journal(log).events[-1]["payload"]["run_id"] == cfg["run_id"]
    else:
        assert after["holdout"]["access_count"] == 2
        assert after["holdout"]["reused"]


def test_retracted_release_still_requires_reconciliation(cfg, log, store):
    winner = validated(cfg, log)
    journal.freeze(cfg, log, winner)
    receipt = journal.release(cfg, log)
    retract = dict(
        edge("event_retracted"),
        supersedes=receipt["event_id"],
        correction_reason="Fictional correction",
    )
    store.write_events(log, [retract], capture="contemporaneous")
    assert journal.has_view(cfg, log)
    with pytest.raises(ValueError, match="used"):
        journal.release(cfg, log)


def test_exhausted_budget_sha_and_pause(cfg, log, store):
    with pytest.raises(ValueError, match="budget"):
        journal.register(dict(cfg, budget={"runs": 21}), log)
    with pytest.raises(ValueError, match="holdout"):
        journal.register(dict(cfg, final_data_sha256=digest("other")), log)
    pause = edge(
        "paused", decision_id="stop", target_id=cfg["hypothesis_id"], reason="New investigation"
    )
    store.write_events(log, [pause], capture="contemporaneous")
    with pytest.raises(ValueError, match="not active"):
        journal.register(cfg, log)


def test_receipts_cannot_mask_other_attempts(cfg, log):
    winner = validated(cfg, log)
    altered = dict(validation(cfg), runs=1)
    with pytest.raises(ValueError, match="result changed"):
        journal.record(cfg, log, "validate", altered)
    again = dict(
        cfg, budget={"runs": 18}, execution_id="new-budget", plan_sha256=digest("separate plan")
    )
    journal.register(again, log)
    with pytest.raises(ValueError, match="Previously recorded"):
        journal.record(again, log, "validate", validation(again))
    journal.freeze(cfg, log, winner)
    with pytest.raises(ValueError, match="already frozen"):
        journal.register(again, log)
