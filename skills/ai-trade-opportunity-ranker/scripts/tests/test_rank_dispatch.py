"""Offline dispatch tests with local, non-network transports."""

from copy import deepcopy
from threading import Event, Thread

import pytest
import rank_dispatch
from rank_dispatch import Limits, dispatch


def jobs(*sizes):
    return [{"symbol": str(i), "estimated_tokens": n, "payload": {}} for i, n in enumerate(sizes)]


def success(job, _timeout):
    return {"status": "ok", "response": {"symbol": job["symbol"]}}


@pytest.mark.parametrize(
    "invalid",
    [
        {"max_calls": 0},
        {"max_calls": True},
        {"max_tokens": 1.2},
        {"workers": 65},
        {"workers": False},
        {"retries": -1},
        {"retries": 6},
        {"deadline_s": float("inf")},
        {"deadline_s": 0},
        {"timeout_s": True},
        {"timeout_s": float("nan")},
        {"timeout_s": "30"},
        {"timeout_s": -1},
    ],
)
def test_limits(invalid):
    with pytest.raises(ValueError):
        Limits(**invalid)


def test_preflight_validates_entire_list_before_spending():
    def unexpected(*_):
        pytest.fail("must not send")

    assert dispatch([], unexpected, Limits()) == []
    with pytest.raises(ValueError):
        dispatch([], unexpected, {})
    for invalid in (True, -1, 0, None, 1.5):
        with pytest.raises(ValueError):
            dispatch(jobs(10, invalid), unexpected, Limits())


def test_estimates_reserve_atomically_across_workers():
    results = dispatch(jobs(*([7] * 500)), success, Limits(workers=4, max_tokens=100))
    assert len(results) == 500
    assert sum(r["attempts"] for r in results) == 14
    assert sum(r["estimated_tokens"] for r in results) == 98
    for i, row in enumerate(results):
        if row["status"] == "ok":
            assert row["response"]["symbol"] == str(i)
        else:
            assert row["status"] == "token_budget"
            assert row["attempts"] == 0 and row["response"] is None


def test_offline_retries_no_clock_or_sleep(monkeypatch):
    def fail(*_):
        pytest.fail("unexpected real time operation")

    monkeypatch.setattr(
        rank_dispatch, "time", type("NoClock", (), dict(monotonic=fail, sleep=fail))
    )

    def replay():
        replies = iter(
            [
                {"status": "missing_record"},
                {"status": "rate_limited", "latency_ms": 10, "retry_after_s": 0.125},
                {"status": "unavailable", "latency_ms": 8, "input_tokens": 3},
                {
                    "status": "ok",
                    "latency_ms": 2,
                    "response": {"usage": {"input_tokens": 8, "output_tokens": 0}},
                },
            ]
        )
        return dispatch(
            jobs(8, 8, 8), lambda *_: next(replies), Limits(max_calls=3, retries=2), offline=True
        )

    results = replay()
    assert results == replay()
    absent, accepted, skipped = results
    assert absent["status"] == "missing_record"
    assert absent["attempts"] == absent["estimated_tokens"] == 0
    assert accepted == {
        "status": "ok",
        "attempts": 3,
        "estimated_tokens": 24,
        "input_tokens": 11,
        "output_tokens": 0,
        "latency_ms": 345,
        "response": {"usage": {"input_tokens": 8, "output_tokens": 0}},
    }
    assert skipped["status"] == "request_budget" and skipped["attempts"] == 0


@pytest.mark.parametrize(
    "limits", [Limits(max_calls=1, retries=3), Limits(max_tokens=10, retries=3)]
)
def test_retry_respects_both_budgets(limits):
    def send(*_):
        return {"status": "rate_limited", "retry_after_s": 0}

    (record,) = dispatch(jobs(10), send, limits, offline=True)
    assert record["status"] == "rate_limited"
    assert record["attempts"] == 1
    assert record["estimated_tokens"] == 10


def test_offline_timeout_and_observation_deadline():
    replies = iter(
        [
            {"status": "ok", "response": {"expired_value": "discard"}, "latency_ms": 501},
            {"status": "ok", "response": {"expired_value": "discard"}, "latency_ms": 2000},
            {"status": "ok", "response": {"symbol": "2"}, "latency_ms": 2},
        ]
    )
    timeout, late, fresh = dispatch(
        jobs(1, 1, 1), lambda *_: next(replies), Limits(timeout_s=0.5, deadline_s=2), offline=True
    )
    assert timeout["status"] == "timeout" and timeout["latency_ms"] == 501
    assert late["status"] == "late" and late["latency_ms"] == 2000
    assert timeout["response"] is late["response"] is None
    assert fresh["status"] == "ok" and fresh["latency_ms"] == 2


def test_retry_after_cannot_exceed_remaining_deadline():
    def send(*_):
        return {"status": "rate_limited", "retry_after_s": 1, "latency_ms": 2}

    (out,) = dispatch(jobs(3), send, Limits(retries=2, deadline_s=1), offline=True)
    assert out["status"] == "rate_limited"
    assert out["attempts"] == 1 and out["latency_ms"] == 2


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        {"status": []},
        {"status": "ok"},
        {"status": "ok", "response": []},
        {"status": "failed", "latency_ms": float("nan")},
    ],
)
def test_bad_envelopes_are_not_retried(bad):
    (result,) = dispatch(jobs(3), lambda *_: bad, Limits(retries=3), offline=True)
    assert result["status"] == "malformed" and result["response"] is None
    assert result["attempts"] == 1


def test_usage_excludes_boolean_and_negative_counts():
    def send(*_):
        return {
            "status": "failed",
            "response": {"usage": {"input_tokens": True, "output_tokens": -2}},
        }

    (row,) = dispatch(jobs(3), send, Limits())
    assert row["input_tokens"] is row["output_tokens"] is None
    assert row["response"] is None


def test_timeout_retry_partial_answer_and_sanitized_failure():
    def transport(job, timeout):
        if job["symbol"] == "1":
            raise RuntimeError("private provider error")
        if not job.get("once"):
            job["once"] = True
            raise TimeoutError("sensitive")
        return {"status": "ok", "response": {"answers": {}}}

    partial, failed = dispatch(jobs(7, 8), transport, Limits(retries=3))
    assert partial["attempts"] == 2 and partial["response"] == {"answers": {}}
    assert partial["estimated_tokens"] == 14
    assert failed["status"] == "failed" and failed["attempts"] == 1
    assert "private" not in str(failed) and "sensitive" not in str(partial)


def test_out_of_order_completion_preserves_source_order_and_bounds_concurrency():
    third_started = Event()
    completed = []

    def transport(job, timeout):
        if job["symbol"] == "0":
            third_started.wait(timeout)
        if job["symbol"] == "2":
            third_started.set()
        completed.append(job["symbol"])
        return success(job, timeout)

    results = dispatch(jobs(2, 2, 2), transport, Limits(workers=2, timeout_s=5))
    assert completed[0] == "1"
    assert [r["response"]["symbol"] for r in results] == ["0", "1", "2"]


def test_deadline_does_not_wait_for_straggler_or_reuse_it():
    release, started, done = Event(), Event(), Event()
    result = []
    calls = []

    def blocked(job, timeout):
        calls.append((job["symbol"], timeout))
        started.set()
        release.wait(10)
        done.set()
        return success(job, timeout)

    def run():
        result.extend(dispatch(jobs(2, 2), blocked, Limits(deadline_s=0.5, workers=1)))

    runner = Thread(target=run)
    runner.start()
    try:
        assert started.wait(5)
        runner.join(3)
        assert not runner.is_alive()
        assert [r["status"] for r in result] == ["late", "late"]
        assert [r["attempts"] for r in result] == [1, 0]
        assert len(calls) == 1 and 0 < calls[0][1] <= 0.5
        old = deepcopy(result)
    finally:
        release.set()
    assert done.wait(5)
    assert dispatch(jobs(2), success, Limits())[0]["status"] == "ok"
    assert result == old


@pytest.mark.parametrize("status, expected", [("ok", "timeout"), ("malformed", "malformed")])
def test_completed_or_malformed_slow_replies_are_never_retried(status, expected):
    def reply(*_):
        return {"status": status, "latency_ms": 1500, "response": {"answers": {}}}

    (result,) = dispatch(jobs(3), reply, Limits(retries=2, timeout_s=1), offline=True)
    assert result["status"] == expected
    assert result["attempts"] == 1
    assert result["response"] is None


def test_expired_cycle_spends_nothing(monkeypatch):
    monkeypatch.setattr(rank_dispatch._Cycle, "elapsed", lambda self: self.deadline_ms)
    (result,) = dispatch(jobs(2), success, Limits())
    assert result["status"] == "late" and result["attempts"] == 0
