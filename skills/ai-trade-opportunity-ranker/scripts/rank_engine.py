"""One Trade Radar cycle. Hard gates precede inference and ranking never crosses strategies."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from rank_dispatch import Limits, dispatch
from rank_inputs import (
    REQUIRED,
    STRATEGIES,
    candidates,
    digest,
    evidence,
    instant,
    numeric,
    plan_checks,
    positive,
    project,
    stamp,
    verify,
    verify_rubric,
)
from rank_jev import MODEL, TEMPLATE_VERSION, decode, make_job

VERSION = "1.0"
FEATURE_VERSION = "completed-numeric-1"


class Recorded:
    """Match a stored response only to its exact market state and rubric."""

    def __init__(self, recording):
        self.recording = recording
        if not isinstance(recording, dict) or not isinstance(recording.get("records"), dict):
            raise ValueError("expected recorded responses")

    def __call__(self, job, timeout_s):
        record = self.recording["records"].get(job["symbol"])
        if record is None:
            return {"status": "missing_record"}
        expected = {
            "schema_version": VERSION,
            "model": MODEL,
            "template_version": TEMPLATE_VERSION,
            "snapshot_id": job["snapshot_id"],
            "rubric_id": job["rubric_id"],
        }
        if (
            not isinstance(record, dict)
            or record.get("binding") != job["binding"]
            or any(self.recording.get(k) != v for k, v in expected.items())
        ):
            return {"status": "malformed"}
        return record


def _context(snapshot, row, candidate, cutoff, ttl):
    expires = min(cutoff + timedelta(seconds=ttl), instant(snapshot["session_close"]))
    issues = list(candidate.get("exclusions", []))
    if "plan_expires_at" in candidate:
        plan_expiry = instant(candidate["plan_expires_at"])
        expires = min(expires, plan_expiry)
        if plan_expiry <= cutoff:
            issues.append("expired_plan")
    state = received = None
    if row.get("status") not in ("ok", "stale"):
        quality = row.get("status")
        issues.append(quality if quality in ("stale", "invalid", "missing") else "invalid")
    else:
        try:
            state, received, bar_expiry = project(snapshot, row, cutoff)
            expires = min(expires, bar_expiry)
            if row.get("status") == "stale" or bar_expiry <= cutoff:
                issues.append("stale")
        except (ValueError, TypeError, KeyError, OverflowError):
            issues.append("invalid_observation")
    return state, received, expires, issues


def _cell(strategy, row, candidate, context, start, decision):
    state, received, expires, issues = context
    reasons = issues + candidate.get("strategy_exclusions", {}).get(strategy, [])
    missing = []
    if state is not None:
        missing = [k for k in REQUIRED[strategy] if state[k] is None]
        if len(state["path"]) < 3:
            missing.append("path_3m")
        if strategy == "vcp":
            reasons.extend(plan_checks(row, start, state))
    if missing:
        reasons.append("missing_inputs")
    if decision >= expires and not reasons:
        reasons.append("expired")
    return {
        "symbol": candidate["symbol"],
        "candidate_id": candidate["candidate_id"],
        "source_rank": candidate["source_rank"],
        "strategy": strategy,
        "eligible": not reasons,
        "data_status": row.get("status"),
        "status": "excluded" if reasons else "pending",
        "reasons": reasons,
        "missing_inputs": missing if state else ["completed_market_state"],
        "evidence": evidence(state) if state else {},
        "received_at": stamp(received) if received else None,
        "decision_at": stamp(decision),
        "expires_at": stamp(expires),
        "timing": None,
        "fit": None,
        "confidence": None,
        "rank": None,
        "selected": False,
    }


def prepare(snapshot, shortlist, rubric, cutoff, decision, ttl):
    """Build a fixed-order matrix and an independent set of eligible questions per row."""
    rubric_id = verify_rubric(rubric)
    specs = rubric["strategies"]
    source = candidates(snapshot, shortlist)
    start = instant(snapshot["session_open"])
    matrix, jobs = [], []
    for row in snapshot["rows"]:
        symbol = row["symbol"]
        if symbol not in source:
            continue
        candidate = source[symbol]
        context = _context(snapshot, row, candidate, cutoff, ttl)
        questions = {}
        for strategy in STRATEGIES:
            cell = _cell(strategy, row, candidate, context, start, decision)
            matrix.append(cell)
            if cell["eligible"]:
                questions[strategy] = specs[strategy]["instructions"]
        if questions:
            jobs.append(make_job(symbol, snapshot["snapshot_id"], context[0], questions, rubric_id))
    return matrix, jobs, rubric_id


def _fill(matrix, jobs, results, base, publish):
    cells = {(x["symbol"], x["strategy"]): x for x in matrix}
    for job, reply in zip(jobs, results):
        done = base + timedelta(milliseconds=reply["latency_ms"])
        decoded = decode(job, reply["response"]) if reply["status"] == "ok" else {}
        for sid in job["strategies"]:
            cell = cells[job["symbol"], sid]
            cell.update(decision_at=stamp(done), status=reply["status"])
            if sid in decoded:
                cell.update(decoded[sid])
            if cell["status"] != "ok":
                cell["reasons"].append(cell["status"])
            if publish >= instant(cell["expires_at"]):
                cell["eligible"] = False
                cell["reasons"].append("expired_at_publication")
                if cell["status"] == "ok":
                    cell.update(status="expired", timing=None, fit=None, confidence=None)


def _ranking(cells, top_k, minimum):
    # Source rank breaks fit ties. A tied source rank retains watchlist order.
    source = sorted((c for c in cells if c["eligible"]), key=lambda c: c["source_rank"])
    qualified = []
    for cell in source:
        if cell["status"] != "ok":
            continue
        if cell["timing"] != "now":
            cell["reasons"].append(cell["timing"])
        elif cell["fit"] < minimum:
            cell["reasons"].append("below_minimum_fit")
        else:
            qualified.append(cell)
    qualified.sort(key=lambda c: -c["fit"])
    for i, cell in enumerate(qualified, 1):
        cell.update(rank=i, selected=i <= top_k)
        if not cell["selected"]:
            cell["reasons"].append("outside_top_k")
    before = [c["symbol"] for c in source[:top_k]]
    after = [c["symbol"] for c in qualified[:top_k]]
    return {
        "source_top_k": before,
        "top_k": after,
        "promoted": [s for s in after if s not in before],
        "displaced": [s for s in before if s not in after],
        "minimum_fit": minimum,
        "qualified": len(qualified),
    }


def _usage(jobs, results, rate, offline):
    estimates = sum(r["estimated_tokens"] for r in results)
    known = [r["input_tokens"] for r in results if r["input_tokens"] is not None]
    return {
        "calls": sum(r["attempts"] for r in results),
        "estimated_input_tokens": estimates,
        "reported_input_tokens": sum(known) if known and not offline else None,
        "reported_output_tokens": sum(r["output_tokens"] or 0 for r in results)
        if known and not offline
        else None,
        "estimate_basis": "ceil(compact UTF-8 request bytes / 4) per attempt, output free",
        "usd_per_million_input_tokens": rate,
        "estimated_cost_usd": round(estimates * rate / 1_000_000, 9),
        "simulated": offline,
        "requests": [
            {
                "symbol": job["symbol"],
                "binding": job["binding"],
                **{k: v for k, v in result.items() if k != "response"},
            }
            for job, result in zip(jobs, results)
        ],
    }


def rank(snapshot, rubric, adapter, *, shortlist=None, top_k=5, ttl=60, limits=None, rate=0.042):
    """Rank chart-review candidates. Use recorded latency on a deterministic replay clock."""
    if (
        not positive(top_k)
        or not positive(ttl)
        or ttl > 86400
        or not numeric(rate)
        or not 0 <= rate <= 1_000_000
    ):
        raise ValueError("invalid review size, TTL or price")
    limits = Limits() if limits is None else limits
    cutoff = verify(snapshot)
    offline = isinstance(adapter, Recorded)
    current = not offline and snapshot["mode"] == "observation"
    started = datetime.now(timezone.utc) if current else cutoff
    if started < cutoff:
        raise ValueError("future observation cutoff")
    matrix, jobs, rubric_id = prepare(snapshot, shortlist, rubric, cutoff, started, ttl)
    base = datetime.now(timezone.utc) if current else started
    results = dispatch(jobs, adapter, limits, offline=offline)
    duration = max((r["latency_ms"] for r in results), default=0)
    publish = base + timedelta(milliseconds=duration)
    if current:
        publish = max(publish, datetime.now(timezone.utc))
    _fill(matrix, jobs, results, base, publish)
    rankings = {
        s: _ranking(
            [c for c in matrix if c["strategy"] == s], top_k, rubric["strategies"][s]["minimum_fit"]
        )
        for s in STRATEGIES
    }
    counts = dict(Counter(c["status"] for c in matrix))
    return {
        "schema_version": VERSION,
        "snapshot_version": snapshot["schema_version"],
        **{
            k: snapshot[k]
            for k in (
                "snapshot_id",
                "session_id",
                "run_id",
                "watchlist_revision",
                "as_of",
                "source",
                "feed_coverage",
                "basis",
                "session_close",
                "max_bar_age_s",
                "max_quote_age_s",
            )
        },
        "mode": "replay" if offline and snapshot["mode"] == "observation" else snapshot["mode"],
        "source_mode": snapshot["mode"],
        "adapter": "recorded" if offline else "jev",
        "model": MODEL,
        "template_version": TEMPLATE_VERSION,
        "feature_version": FEATURE_VERSION,
        "rubric_version": rubric["version"],
        "rubric_id": rubric_id,
        "shortlist_id": digest(shortlist) if shortlist is not None else None,
        "scope": "shortlist" if shortlist is not None else "watchlist",
        "published_at": stamp(publish),
        "dispatch_ms": duration,
        "limits": asdict(limits),
        "top_k": top_k,
        "ttl_s": ttl,
        "matrix": matrix,
        "rankings": rankings,
        "coverage": {
            "cells": len(matrix),
            "submitted": sum(len(j["strategies"]) for j, r in zip(jobs, results) if r["attempts"]),
            "assessed": counts.get("ok", 0),
            "status_counts": counts,
        },
        "usage": _usage(jobs, results, rate, offline),
    }
