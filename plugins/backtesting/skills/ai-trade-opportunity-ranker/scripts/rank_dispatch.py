"""Dispatch independent per-symbol requests with per-cycle resource limits."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from threading import Lock, Thread

_RETRY = {"rate_limited", "timeout", "unavailable"}
_STATUSES = _RETRY | {"ok", "failed", "malformed", "missing_record", "late"}


def _duration(value):
    return type(value) in (int, float) and 0 <= value <= 2**53 - 1


@dataclass(frozen=True)
class Limits:
    """Max calls and estimated input tokens include retries."""

    max_calls: int = 500
    max_tokens: int = 2_000_000
    workers: int = 8
    retries: int = 0
    timeout_s: float = 3
    deadline_s: float = 30

    def __post_init__(self):
        for name, low, high in (
            ("max_calls", 1, 100_000),
            ("max_tokens", 1, 1_000_000_000),
            ("workers", 1, 64),
            ("retries", 0, 5),
        ):
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"invalid {name}")
        for name in ("timeout_s", "deadline_s"):
            value = getattr(self, name)
            if not _duration(value) or not 0 < value <= 3600:
                raise ValueError(f"invalid {name}")


def _send(send, job, timeout):
    """Never copy network errors, raw error payloads or headers to the result."""
    try:
        reply = send(job, timeout)
    except TimeoutError:
        return {"status": "timeout"}
    except Exception:
        return {"status": "failed"}
    if not isinstance(reply, dict):
        return {"status": "malformed"}
    status = reply.get("status")
    if not isinstance(status, str) or status not in _STATUSES:
        return {"status": "malformed"}
    if status == "ok" and not isinstance(reply.get("response"), dict):
        return {**reply, "status": "malformed"}
    return reply


def _usage(row, reply):
    response = reply.get("response")
    usage = response.get("usage") if isinstance(response, dict) else None
    for key in ("input_tokens", "output_tokens"):
        count = usage.get(key, reply.get(key)) if isinstance(usage, dict) else reply.get(key)
        if type(count) is int and count >= 0:
            row[key] = (row[key] or 0) + count


def _pending(deadline_ms):
    return {
        "status": "late",
        "response": None,
        "attempts": 0,
        "estimated_tokens": 0,
        "input_tokens": None,
        "output_tokens": None,
        "latency_ms": math.ceil(deadline_ms),
    }


class _Cycle:
    def __init__(self, jobs, send, limits, offline):
        self.send = send
        self.limits = limits
        self.offline = offline
        self.deadline_ms = limits.deadline_s * 1000
        self.rows = [_pending(self.deadline_ms) for _ in jobs]
        self.queue = iter(zip(jobs, self.rows))
        self.calls = self.tokens = 0
        self.lock = Lock()
        self.closed = False
        self.start = 0 if offline else time.monotonic()

    def elapsed(self):
        return (time.monotonic() - self.start) * 1000

    def _reserve(self, row, estimate, now, previous):
        """Reserve before each send under the shared lock, including on retries."""
        reason = None
        if self.calls >= self.limits.max_calls:
            reason = "request_budget"
        elif self.tokens + estimate > self.limits.max_tokens:
            reason = "token_budget"
        if reason:
            row.update(status=previous or reason, latency_ms=math.ceil(now))
            return False
        self.calls += 1
        self.tokens += estimate
        row["attempts"] += 1
        row["estimated_tokens"] += estimate
        return True

    def _one(self, job, row):
        estimate = job["estimated_tokens"]
        previous = None
        now = 0
        for i in range(self.limits.retries + 1):
            with self.lock:
                start = now if self.offline else self.elapsed()
                if self.closed or start >= self.deadline_ms:
                    return
                if not self._reserve(row, estimate, start, previous):
                    return
            timeout = min(self.limits.timeout_s, (self.deadline_ms - start) / 1000)
            reply = _send(self.send, job, timeout)
            status = reply["status"]
            if self.offline:
                delay = reply.get("latency_ms", 0)
                if not _duration(delay):
                    delay, status = 0, "malformed"
                now = start + delay
            else:
                now = self.elapsed()
            if self.offline and status == "missing_record":
                # Offline dispatch is serial. Absent recordings represent no model call.
                self.calls -= 1
                self.tokens -= estimate
                row["attempts"] -= 1
                row["estimated_tokens"] -= estimate
            else:
                _usage(row, reply)
            if now >= self.deadline_ms:
                return
            wait = reply.get("retry_after_s", 0.1 * 2**i)
            retry = (
                status in _RETRY
                and i < self.limits.retries
                and _duration(wait)
                and now + wait * 1000 < self.deadline_ms
            )
            if not retry:
                # A completed reply outside its time limit cannot be used.
                # Only transport failures are retried, never answered questions.
                if status == "ok" and now - start > timeout * 1000:
                    status = "timeout"
                row.update(
                    status=status,
                    response=reply["response"] if status == "ok" else None,
                    latency_ms=math.ceil(now),
                )
                return
            previous = status
            if self.offline:
                now += wait * 1000
            else:
                time.sleep(wait)

    def worker(self):
        while True:
            with self.lock:
                item = None if self.closed else next(self.queue, None)
            if item is None:
                return
            self._one(*item)

    def run(self):
        if self.offline:
            self.worker()
            return self.rows
        # A blocking transport cannot be killed safely. Late workers are daemons,
        # cannot spend more budget, and cannot mutate the returned copies.
        threads = [
            Thread(target=self.worker, daemon=True)
            for _ in range(min(self.limits.workers, len(self.rows)))
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(max(0, (self.deadline_ms - self.elapsed()) / 1000))
        with self.lock:
            self.closed = True
            return [row.copy() for row in self.rows]


def dispatch(jobs, send, limits, *, offline=False):
    """Return one result per job in source order.

    Online latency starts at cycle launch. The transport must honor its timeout
    and send at most once per invocation. Offline latency uses per-symbol recorded
    delays and retry waits, with no queue simulation or wall-clock dependence.
    The caller validates application-level answers, including incomplete replies.
    """
    if not isinstance(limits, Limits) or type(offline) is not bool:
        raise ValueError("invalid dispatch settings")
    jobs = list(jobs)
    for job in jobs:
        if (
            not isinstance(job, dict)
            or type(job.get("estimated_tokens")) is not int
            or job["estimated_tokens"] < 1
        ):
            raise ValueError("invalid estimated_tokens")
    return _Cycle(jobs, send, limits, offline).run()
