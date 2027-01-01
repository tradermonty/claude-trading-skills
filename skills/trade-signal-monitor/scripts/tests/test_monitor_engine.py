"""Consecutive confirmations, late data and human-review-only state."""

from datetime import datetime, timedelta, timezone

import pytest
from monitor_engine import Monitor
from monitor_store import step


def ts(second):
    return (
        (datetime(2025, 1, 10, 15, tzinfo=timezone.utc) + timedelta(seconds=second))
        .isoformat()
        .replace("+00:00", "Z")
    )


def frame(t, symbols=("B", "A"), *, subset=None, revision="r1", picked=("B",), mode="simulation"):
    snap = dict(
        schema_version="rules-1.0",
        mode=mode,
        run_id="day",
        source="fiction",
        session_id=ts(t)[:10],
        session_close=ts((t // 86400) * 86400 + 6 * 3600),
        watchlist_revision=revision,
        snapshot_id=f"run-{revision}-{t}",
        as_of=ts(t),
        rows=[
            dict(symbol=s, status="ok", received_at=ts(t), expires_at=ts(t + 10)) for s in symbols
        ],
    )
    matrix = []
    for s in symbols if subset is None else subset:
        for k in ("rebound", "vcp", "momentum", "pullback"):
            yes = k == "rebound" and s in picked
            matrix.append(
                dict(
                    symbol=s,
                    strategy=k,
                    status="ok",
                    fit=85 if yes else 53,
                    timing="now" if yes else "wait",
                    selected=yes,
                    rank=picked.index(s) + 1 if yes else None,
                )
            )
    decisions = dict(
        schema_version="1.0",
        adapter="rules",
        snapshot_id=snap["snapshot_id"],
        published_at=ts(t),
        rubric_version="r1",
        scope="watchlist" if subset is None else "shortlist",
        matrix=matrix,
    )
    return snap, decisions, ts(t)


def target(m, symbol="B", strategy="rebound"):
    return m.inspect(symbol)["strategies"][strategy]


def test_transient_crossing_then_stable_then_expires_and_rearms():
    m = Monitor("focus")
    events = []
    for t, active in enumerate([False, True, False, True, True, True, True, True]):
        obs = frame(t, picked=("B",) if active else ())
        events.extend(m.update(*obs))
        assert m.update(*obs) == []
        assert target(m)["state"] == ("CANDIDATE" if t >= 4 else "APPROACHING")
    assert [e["at"] for e in events if e["kind"] == "candidate_entered"] == [ts(4)]
    assert m.expire(ts(16)) == []
    due = m.expire(ts(17))
    assert (
        len(
            [
                e
                for e in due
                if e["symbol"] == "B" and e["strategy"] == "rebound" and e["kind"] == "expired"
            ]
        )
        == 1
    )
    assert m.expire(ts(17)) == []
    assert m.view()["coverage"]["status"] == "incomplete"
    current = target(m)
    assert current["state"] == "STALE" and current["fit"] is current["rank"] is None
    assert current["last_known"]["fit"] == 85 and current["last_known"]["as_of"] == ts(7)
    assert current["entered_at"] == ts(4)
    assert m.view()["recent"][0]["state"] == "STALE"
    assert not m.view()["rankings"]["rebound"]
    for t in (18, 19):
        new = m.update(*frame(t))
        assert len([e for e in new if e["kind"] == "candidate_entered"]) == int(t == 19)
    assert [r["entered_at"] for r in m.view()["recent"]] == [ts(19), ts(4)]


def test_partial_scan_preserves_other_cutoffs_and_old_scan_cannot_resurrect():
    m = Monitor("one", confirmations=1)
    m.update(*frame(1, picked=("A", "B")))
    assert m.view()["rankings"]["rebound"] == ["A", "B"]
    m.update(*frame(4, subset=("B",), picked=()))
    assert m.view()["rankings"]["rebound"] == ["A"]
    s, d, _ = frame(3, picked=("B",))
    m.update(s, d, ts(5))
    assert target(m)["as_of"] == ts(4) and target(m, "A")["as_of"] == ts(3)
    assert m.view()["coverage"]["status"] == "no_candidates"
    assert not m.update(*frame(1, picked=("A", "B")))
    assert m.view()["now"] == ts(5)
    assert [r["symbol"] for r in m.view()["watchlist"]] == ["B", "A"]


def test_revision_removes_and_rejects_delayed_previous_list():
    m = Monitor("r", confirmations=1)
    m.update(*frame(1))
    events = m.update(*frame(2, symbols=("A", "C"), revision="r2"))
    assert any(e["kind"] == "removed" and e["symbol"] == "B" for e in events)
    assert m.view()["recent"][0]["state"] == "REMOVED"
    assert not m.update(*frame(3))
    assert [r["symbol"] for r in m.view()["watchlist"]] == ["A", "C"]
    with pytest.raises(ValueError):
        m.update(*frame(4, symbols=("C", "A"), revision="r2"))
    m.update(*frame(5, revision="r3"))
    assert target(m)["first_seen_at"] == ts(5)


def test_session_reset_and_late_old_response():
    m = Monitor("r")
    m.update(*frame(1))
    m.update(*frame(2))
    m.update(*frame(86402))
    assert not m.view()["recent"]
    assert target(m)["state"] == "APPROACHING"
    assert target(m)["first_seen_at"] == ts(86402)
    s, d, _ = frame(3)
    assert not m.update(s, d, ts(86403))
    m.update(*frame(86404))
    assert target(m)["entered_at"] == ts(86404)


def test_cross_strategy_scores_and_live_flags_do_not_grant_alerts():
    m = Monitor("focus", confirmations=1)
    s, d, now = frame(1, mode="observation")
    d["matrix"][1].update(timing="now", fit=98, selected=True, rank=1)
    events = m.update(s, d, now)
    assert m.view()["rankings"]["vcp"] == ["B"]
    assert m.view()["rankings"]["rebound"] == ["B"]
    assert not m.view()["alert_eligible"] and all(not e["alert_eligible"] for e in events)
    assert not target(m, strategy="vcp")["alert_eligible"]
    with pytest.raises(ValueError):
        m.update(*frame(2, mode="replay"))
    assert m.view()["now"] == ts(1)


def test_rank_score_change_without_repeat_entry():
    m = Monitor("test", confirmations=1)
    m.update(*frame(1))
    s, d, now = frame(2, picked=("A", "B"))
    d["matrix"][0]["fit"] = 80
    events = m.update(s, d, now)
    delta = next(e for e in events if e["symbol"] == "B" and e["strategy"] == "rebound")
    assert delta["kind"] == "updated"
    assert (delta["fit_change"], delta["rank_change"]) == (-5, 1)
    assert delta["first_seen_at"] == ts(1)
    assert delta["snapshot_id"] == s["snapshot_id"]
    assert delta["entered_at"] == ts(1)


def test_expired_on_arrival_and_future_publication():
    m = Monitor("test", confirmations=1)
    s, d, _ = frame(3)
    with pytest.raises(ValueError):
        m.update(s, d, ts(2))
    assert all(e["kind"] != "candidate_entered" for e in m.update(s, d, ts(13)))
    assert target(m)["state"] == "STALE"
    assert not m.view()["recent"]


@pytest.mark.parametrize("remaining", [0, 2])
def test_omission_can_reduce_but_never_extend_the_previous_deadline(remaining):
    m = Monitor("test", confirmations=1)
    m.update(*frame(1))
    s, d, now = frame(4, subset=("A",))
    s["rows"][0].update(expires_at=ts(4 + remaining), received_at=ts(2))
    changes = m.update(s, d, now)
    assert target(m)["expires_at"] == ts(4 + remaining)
    assert target(m)["as_of"] == ts(1)
    assert target(m)["state"] == ("CANDIDATE" if remaining else "STALE")
    s, d, _ = frame(3)
    assert m.update(s, d, now) == []
    assert target(m)["expires_at"] == ts(4 + remaining)
    changes += m.expire(ts(6))
    assert m.view()["rankings"]["rebound"] == []
    expired = next(c for c in changes if c["strategy"] == "rebound" and c["symbol"] == "B")
    assert expired["kind"] == "expired"
    assert expired["trigger"]["snapshot_id"] == "run-r1-4"


@pytest.mark.parametrize("deadline", [11, 12])
def test_delayed_broad_decision_respects_latest_market_deadline_after_restart(tmp_path, deadline):
    def submit(observation, receipt):
        snapshot, decisions, _ = observation
        return step(tmp_path, "watch", ts(receipt), snapshot=snapshot, decisions=decisions)

    submit(frame(1), 1)
    short = frame(4, subset=("A",))
    short[0]["rows"][0]["expires_at"] = ts(deadline)
    view, _ = submit(short, 4)
    assert view["watchlist"][0]["strategies"]["rebound"]["expires_at"] == ts(11)

    # B can gain a second confirmation, but never the delayed decision's full TTL.
    view, events = submit(frame(3), 5)
    assert view["rankings"]["rebound"] == ["B"]
    assert sum(e["kind"] == "candidate_entered" for e in events) == 1
    assert view["watchlist"][0]["strategies"]["rebound"]["expires_at"] == ts(deadline)
    assert submit(frame(3), 5) == (view, [])

    view, events = step(tmp_path, "watch", ts(deadline))
    assert view["rankings"]["rebound"] == []
    expired = [e for e in events if e["symbol"] == "B" and e["strategy"] == "rebound"]
    assert [e["kind"] for e in expired] == ["expired"]
    assert expired[0]["trigger"]["snapshot_id"] == short[0]["snapshot_id"]
    assert not step(tmp_path, "watch", ts(deadline))[1]


def test_delayed_decision_at_last_market_deadline_does_not_reenter():
    m = Monitor("test", confirmations=1)
    m.update(*frame(1))
    s, d, now = frame(4, subset=("A",))
    s["rows"][0]["expires_at"] = ts(11)
    m.update(s, d, now)
    s, d, _ = frame(3)
    events = m.update(s, d, ts(11))
    assert [e["kind"] for e in events if e["strategy"] == "rebound"] == ["expired"]
    assert target(m)["state"] == "STALE"
    assert not m.view()["rankings"]["rebound"]
    assert not m.view()["recent"][0]["active"]

    # A genuine new review can still rearm the symbol.
    m.update(*frame(12))
    assert m.view()["rankings"]["rebound"] == ["B"]
    assert target(m)["expires_at"] == ts(22)


@pytest.mark.parametrize(("cutoff", "deadline"), [(3, 11), (4.5, 15)])
def test_consecutive_omissions_only_constrain_earlier_decisions(cutoff, deadline):
    m = Monitor("test")
    m.update(*frame(1))
    s, d, now = frame(4, subset=("A",))
    s["rows"][0]["expires_at"] = ts(11)
    m.update(s, d, now)
    m.update(*frame(5, subset=("A",)))
    m = Monitor.restore(m.view())
    s, d, _ = frame(cutoff)
    s["rows"][0]["expires_at"] = ts(20)
    m.update(s, d, ts(5.5))
    assert target(m)["expires_at"] == ts(deadline)
    assert m.view()["rankings"]["rebound"] == ["B"]
    m.update(*frame(6))
    assert target(m)["expires_at"] == ts(16)


def test_market_limit_history_is_bounded_and_fails_closed_on_eviction(monkeypatch):
    monkeypatch.setattr("monitor_engine.MAX_MARKET_LIMITS", 2)
    m = Monitor("test")
    m.update(*frame(1))
    for t in (3, 4, 5):
        m.update(*frame(t, subset=("A",)))
    assert len(m.view()["market_limits"]["B"]["limits"]) == 2
    m = Monitor.restore(m.view())
    s, d, _ = frame(2)
    assert m.update(s, d, ts(6)) == []
    assert target(m)["as_of"] == ts(1)
    s, d, _ = frame(3.5)
    m.update(s, d, ts(7))
    assert target(m)["as_of"] == ts(3.5)
    assert m.view()["rankings"]["rebound"] == ["B"]


def test_capped_confirmation_still_accepts_a_later_withdrawal():
    m = Monitor("test")
    m.update(*frame(1))
    s, d, now = frame(4, subset=("A",))
    s["rows"][0]["expires_at"] = ts(11)
    m.update(s, d, now)
    s, d, _ = frame(2)
    m.update(s, d, ts(5))
    assert m.view()["rankings"]["rebound"] == ["B"]
    s, d, _ = frame(3, picked=())
    m.update(s, d, ts(6))
    assert not m.view()["rankings"]["rebound"]
    assert target(m)["as_of"] == ts(3)
    assert target(m)["expires_at"] == ts(11)


def test_legacy_checkpoint_waits_for_new_snapshot_before_accepting_late_results():
    m = Monitor("test")
    m.update(*frame(1))
    m.update(*frame(4, subset=("A",)))
    saved = m.view()
    saved.pop("market_limits", None)
    m = Monitor.restore(saved)
    s, d, _ = frame(3)
    assert m.update(s, d, ts(5)) == []
    assert target(m)["expires_at"] == ts(11)
    m.update(*frame(6))
    assert target(m)["expires_at"] == ts(16)


def test_delayed_shortlist_does_not_supersede_newer_market_deadline():
    m = Monitor("test", confirmations=1)
    m.update(*frame(1))
    s, d, now = frame(5, subset=("A",))
    s["rows"][0]["expires_at"] = ts(12)
    m.update(s, d, now)
    s, d, _ = frame(4, subset=("A",))
    s["rows"][0]["expires_at"] = ts(6)
    m.update(s, d, ts(6))
    assert target(m)["expires_at"] == ts(11)
    s, d, _ = frame(3)
    m.update(s, d, ts(7))
    assert target(m)["expires_at"] == ts(12)


def test_new_run_on_membership_change_records_both_origins():
    m = Monitor("test", confirmations=1)
    m.update(*frame(1))
    s, d, now = frame(2, symbols=("A",), revision="r2")
    s["run_id"] = "new-run"
    events = m.update(s, d, now)
    removed = next(e for e in events if e["kind"] == "removed")
    assert removed["watchlist_revision"] == "r1"
    assert removed["trigger"]["watchlist_revision"] == "r2"
    assert m.view()["run_id"] == "new-run"


def test_shortlist_then_same_cutoff_broad_fills_only_unreviewed():
    m = Monitor("test")
    m.update(*frame(1, subset=("B",)))
    assert target(m, "A")["state"] == "UNAVAILABLE"
    m.update(*frame(1, picked=("A", "B")))
    assert target(m, "A")["state"] == "APPROACHING"
    assert target(m)["streak"] == 1
    assert m.view()["coverage"]["status"] == "no_candidates"
    m.update(*frame(2, subset=("A",), picked=("A",)))
    assert target(m, "A")["state"] == "CANDIDATE"
    assert target(m)["expires_at"] == ts(11)


def test_lost_symbol_and_recovery_in_scope():
    m = Monitor("test")
    m.update(*frame(1))
    m.update(*frame(2))
    s, d, now = frame(3, subset=("A",))
    s["rows"][0].update(status="missing", received_at=None)
    m.update(s, d, now)
    assert target(m)["state"] == "UNAVAILABLE"
    assert target(m)["last_known"]["fit"] == 85
    assert target(m)["fit"] is None
    assert not m.view()["rankings"]["rebound"]
    m.update(*frame(4))
    assert target(m)["streak"] == 1
    m.update(*frame(5))
    assert [e["active"] for e in m.view()["recent"]] == [True, False]


def test_readdition_at_same_clock_keeps_removed_arrival_separate():
    m = Monitor("batch", confirmations=1)
    for snap, results, _ in [
        frame(1),
        frame(2, symbols=("A",), revision="r2"),
        frame(3, revision="r3"),
    ]:
        m.update(snap, results, ts(4))
    recent = m.view()["recent"]
    assert [(x["state"], x["active"]) for x in recent] == [("CANDIDATE", True), ("REMOVED", False)]
