"""Freeze review opportunities first, then replay each policy from its own initial cash."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from judgment_plan import UNAVAILABLE, fingerprint, instant, stamp, validate
from judgment_portfolio import simulate


def _policies(plan):
    names = ["rules", "features", "selection_only", "fixed_features", "timing_only", "ai"]
    if plan["strategy"] == "vcp":
        names.append("vcp_5m")
    if plan.get("flow_pair"):
        names.append("ai_flow")
    if plan.get("sample_seconds", plan["cadence_seconds"]) < plan["cadence_seconds"]:
        names.extend(("features_fast", "ai_fast"))
    return names


def _opportunity(cycle, candidate, index, release, primary):
    eligible = candidate["eligible"]
    missing = candidate.get("data_status", "ok") != "ok"
    reason = None
    if not eligible:
        reason = "excluded"
    elif missing:
        reason = "unavailable_market"
    return dict(
        id=f"{cycle['snapshot_id']}:{index}",
        snapshot_id=cycle["snapshot_id"],
        session_id=cycle["session_id"],
        episode_id=cycle.get("episode_id"),
        as_of=cycle["as_of"],
        symbol=candidate["symbol"],
        source_rank=candidate["source_rank"],
        primary=primary,
        eligible=eligible,
        selected=False,
        decision_at=stamp(release),
        expires_at=candidate["expires_at"],
        max_entry=candidate.get("max_entry"),
        feature_score=candidate["feature_score"],
        score=None,
        rank=None,
        missing=missing,
        reason=reason,
        exclusions=candidate["reasons"],
        latency_ms=None,
        abstained=False,
        answer_missing=False,
    )


def _vcp_signal(row, signal, release, opening):
    if not signal or signal["status"] == "missing":
        row.update(missing=True, reason="missing_vcp")
        return
    if not signal.get("available_at") or instant(signal["available_at"]) > release:
        row.update(missing=True, reason="late_vcp")
        return
    step = timedelta(minutes=5)
    cut = instant(row["as_of"])
    slot = opening + ((cut - opening) // step) * step
    available = instant(signal["available_at"])
    observed = instant(signal["signal_as_of"]) if "signal_as_of" in signal else min(available, cut)
    if not slot <= observed <= min(available, cut):
        row.update(missing=True, reason="invalid_vcp_clock")
    elif signal["status"] != "confirmed":
        row["reason"] = "vcp_wait"
    elif (
        slot == opening
        or not signal.get("signal_close_at")
        or instant(signal["signal_close_at"]) != slot
    ):
        row.update(missing=True, reason="unmatched_vcp_close")
    else:
        end = min(instant(row["expires_at"]), slot + step)
        if signal.get("expires_at"):
            end = min(end, instant(signal["expires_at"]))
        row["expires_at"] = stamp(end)
        if release >= end:
            row["reason"] = "vcp_expired"


def _observe(row, answer, release):
    """Capture response diagnostics independently of any right to try an order."""
    available = instant(answer["available_at"])
    status = "late" if available > release else answer["status"]
    row["latency_ms"] = (available - instant(row["as_of"])).total_seconds() * 1000
    row["answer_missing"] = status in UNAVAILABLE
    row["abstained"] = status == "abstained"
    return status


def _gate(row, policy, answer, status, threshold):
    if row["answer_missing"]:
        row.update(reason=status, missing=True)
    elif row["abstained"]:
        row["reason"] = "abstained"
    elif policy != "selection_only" and answer["timing"] != "now":
        row["reason"] = answer["timing"]
    elif policy != "selection_only" and answer["fit"] < threshold:
        row["reason"] = "below_minimum_fit"
    else:
        if policy != "timing_only":
            row["score"] = (row["feature_score"] + answer["fit"]) / 2


def _rank_cycle(plan, cycle, primary, policy, claimed, cohort, opening):
    release = instant(cycle["as_of"]) + timedelta(milliseconds=plan["review_ms"])
    uses_ai = policy not in ("rules", "features", "fixed_features", "features_fast", "vcp_5m")
    rows = []
    for index, source in enumerate(cycle["candidates"]):
        row = _opportunity(cycle, source, index, release, primary)
        row["score"] = row["feature_score"] if policy not in ("rules", "vcp_5m") else None
        rows.append(row)
        if uses_ai and row["eligible"]:
            answer = source["judgment_flow" if policy == "ai_flow" else "judgment"]
            status = _observe(row, answer, release)
        if row["reason"]:
            continue
        if cohort is not None and row["symbol"] not in cohort:
            row["reason"] = "outside_fixed_cohort"
            continue
        key = (row["session_id"], row["episode_id"], row["symbol"])
        if row["episode_id"] and key in claimed:
            row["reason"] = "episode_already_attempted"
            continue
        if policy == "vcp_5m":
            _vcp_signal(row, source.get("vcp"), release, opening)
        elif uses_ai:
            _gate(row, policy, answer, status, plan["min_fit"])
        if not row["reason"] and release >= instant(row["expires_at"]):
            row["reason"] = "expired_before_review"
    # Sort only on evidence available by the common release. Stable sort breaks
    # exact rank ties in frozen watchlist order. No execution tape is visible.
    ready = [r for r in rows if not r["reason"]]
    if cohort is not None:
        ready.sort(key=lambda r: cohort[r["symbol"]])
    else:
        ready.sort(key=lambda r: (-(r["score"] or 0), r["source_rank"]))
    for i, row in enumerate(ready, 1):
        row["rank"] = i
        if i > plan["slots"]:
            row["reason"] = "outside_slots"
            continue
        row.update(selected=True, reason="selected")
        if row["episode_id"]:
            claimed.add((row["session_id"], row["episode_id"], row["symbol"]))
    return rows


def prepare(experiment):
    """No outcome-dependent selections. A fast experiment contains a nested common clock."""
    schedule = validate(experiment)
    plan = experiment["plan"]
    arms = {}
    cohorts = {}
    openings = {s["session_id"]: instant(s["open"]) for s in plan["sessions"]}
    for name in _policies(plan):
        rows = []
        claimed = set()
        for cycle, (_, _, primary) in zip(experiment["cycles"], schedule):
            if primary or name.endswith("_fast"):
                # Freeze the first feature shortlist in each episode. A wait cannot
                # substitute a different symbol in the timing-only control.
                key = (
                    cycle["session_id"],
                    cycle.get("episode_id"),
                    None if "episode_id" in cycle else cycle["snapshot_id"],
                )
                cohort = cohorts[key] if name in ("timing_only", "fixed_features") else None
                batch = _rank_cycle(
                    plan, cycle, primary, name, claimed, cohort, openings[cycle["session_id"]]
                )
                if name == "features":
                    cohorts.setdefault(
                        key, {row["symbol"]: row["rank"] for row in batch if row["selected"]}
                    )
                rows.extend(batch)
        arms[name] = rows
    return arms


def _fund(plan, rows, tape):
    portfolio = simulate(plan, [r for r in rows if r["selected"]], tape)
    attempts = {a["id"]: a for a in portfolio.pop("attempts")}
    grouped = defaultdict(list)
    for row in rows:
        attempt = attempts.get(row["id"])
        row["execution"] = attempt
        row["net"] = attempt["net"] if attempt else None if row["missing"] else 0.0
        if attempt and attempt["status"] == "missing":
            row["missing"] = True
        grouped[row["session_id"]].append(row)
    for day in portfolio["daily"]:
        cohort = grouped[day["session_id"]]
        day["eligible"] = sum(r["eligible"] for r in cohort)
        day["missing"] = sum(r["missing"] for r in cohort)
        day["selected"] = sum(r["selected"] for r in cohort)
        day["evidence_complete"] = day["complete"] and day["missing"] == 0
    return {**portfolio, "rows": rows}


def evaluate(experiment):
    from judgment_metrics import compare, metrics, monitor_audit

    plan = experiment["plan"]
    selections = prepare(experiment)
    arms = {}
    for name, rows in selections.items():
        arm = _fund(plan, rows, experiment["observations"])
        arm["metrics"] = metrics(arm)
        arms[name] = arm
    return {
        "schema_version": "1.0",
        "mode": plan["mode"],
        "plan": plan,
        "plan_digest": fingerprint(plan),
        "input_digest": fingerprint(experiment),
        "arms": arms,
        "comparisons": compare(experiment, arms),
        "monitor": monitor_audit(experiment["cycles"]),
    }
