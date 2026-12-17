"""Validation-history protection: seen periods, reuse findings, access count and freshness.

Missing history never yields ``fresh``. A scored run or a view without a period is an
``unknown_period`` record that overlaps every holdout in the family.
"""

from __future__ import annotations

from datetime import date, timedelta

from journal_counts import SCORING, family_scope, run_effective
from journal_io import int_total


def _d(text: str) -> date:
    return date(int(text[0:4]), int(text[5:7]), int(text[8:10]))


def intersect(a, b):
    start, end = max(a["start"], b["start"]), min(a["end"], b["end"])
    if end < start:
        return None
    return {"start": start, "end": end}


def merge_periods(periods):
    """Merge closed date intervals (adjacent days join)."""
    items = sorted((p["start"], p["end"]) for p in periods)
    out = []
    for start, end in items:
        if out and _d(start) <= _d(out[-1][1]) + timedelta(days=1):
            if end > out[-1][1]:
                out[-1] = (out[-1][0], end)
        else:
            out.append((start, end))
    return [{"start": s, "end": e} for s, e in out]


def day_count(period) -> int:
    return (_d(period["end"]) - _d(period["start"])).days + 1


def contains(outer, inner) -> bool:
    return outer["start"] <= inner["start"] and inner["end"] <= outer["end"]


def view_period(state, view):
    """Period of a view: its own, else its holdout's, else None (unknown)."""
    p = view["payload"]
    if p.get("period"):
        return p["period"]
    if p.get("holdout_id"):
        ho = state.get(p["holdout_id"], "holdout")
        if ho:
            return ho["payload"]["period"]
    return None


def family_views(state, fam_id):
    return [
        v
        for v in state.of_kind("view")
        if state.family_of_hypothesis(v["payload"]["hypothesis_id"]) == fam_id
    ]


def scored_run_periods(state, fam_id):
    """(runs with a period, runs without) for scored runs of the family."""
    known, unknown = [], []
    for trial in state.trials_of_family(fam_id):
        for run in state.runs_of_trial(trial["id"]):
            if run["payload"]["status"] not in SCORING:
                continue
            period, _ = run_effective(state, run)
            (known if period else unknown).append((run["id"], period))
    return known, unknown


def hypothesis_seen(state, hyp_id):
    """Seen periods of one hypothesis, with inheritance through parents and pivots."""
    fam = state.family_of_hypothesis(hyp_id)
    own, inherited = [], []
    unknown = False
    chain = [hyp_id] + state.ancestors(hyp_id)
    for hid in chain:
        bucket = own if hid == hyp_id else inherited
        for trial in state.trials_of_family(fam):
            if state.hypothesis_of_trial(trial["id"]) != hid:
                continue
            for run in state.runs_of_trial(trial["id"]):
                if run["payload"]["status"] in SCORING:
                    period, _ = run_effective(state, run)
                    if period:
                        bucket.append(period)
                    else:
                        unknown = True
        for view in family_views(state, fam):
            if view["payload"]["hypothesis_id"] == hid:
                period = view_period(state, view)
                if period:
                    bucket.append(period)
                else:
                    unknown = True
    return {
        "own": merge_periods(own),
        "inherited": merge_periods(inherited),
        "all": merge_periods(own + inherited),
        "unknown_period": unknown,
    }


def _redesign_hit(state, fam_id, overlapping_views):
    """A view with purpose redesign, or a revision or pivot that followed an overlapping view."""
    hits = [v["id"] for v in overlapping_views if v["payload"]["purpose"] == "redesign"]
    view_events = {v["event_id"] for v in overlapping_views}
    for rev in state.of_kind("revision"):
        change = rev["payload"].get("change")
        if not change or state.family_of_hypothesis(rev["payload"]["hypothesis_id"]) != fam_id:
            continue
        if view_events & set(change["triggering_event_ids"]):
            hits.append(rev["id"])
            continue
        lineage = {rev["payload"]["hypothesis_id"]} | set(
            state.ancestors(rev["payload"]["hypothesis_id"])
        )
        if any(
            v["payload"]["hypothesis_id"] in lineage and v["seq"] < rev["seq"]
            for v in overlapping_views
        ):
            hits.append(rev["id"])
    for dec in state.of_kind("decision"):
        if view_events & set(dec["payload"].get("triggering_event_ids") or ()):
            hits.append(dec["id"])
    return sorted(set(hits))


def _overlap_findings(state, ho, fam_id):
    """Findings that compare the holdout period with the family's seen periods."""
    period = ho["payload"]["period"]
    seen = [p for _, p in scored_run_periods(state, fam_id)[0]]
    for view in family_views(state, fam_id):
        if view["payload"].get("holdout_id") == ho["id"]:
            continue
        vp = view_period(state, view)
        if vp:
            seen.append(vp)
    pieces = [x for x in (intersect(period, s) for s in merge_periods(seen)) if x]
    if not pieces:
        return []
    union = merge_periods(pieces)
    days = int_total(day_count(x) for x in union)
    code = (
        "holdout_contained_in_seen_period"
        if len(union) == 1 and contains(union[0], period)
        else "holdout_overlaps_seen_period"
    )
    return [
        {
            "code": code,
            "severity": "warning",
            "entity_id": ho["id"],
            "overlap": union,
            "overlap_days": days,
        }
    ]


def holdout_report(state, ho):
    """Access count, freshness and findings for one declared holdout."""
    fam_id = ho["payload"]["family_id"]
    period = ho["payload"]["period"]
    findings = _overlap_findings(state, ho, fam_id)
    views = family_views(state, fam_id)
    unknown_runs = scored_run_periods(state, fam_id)[1]
    unknown_views = [v for v in views if view_period(state, v) is None]
    overlapping, counted = [], []
    for view in views:
        vp = view_period(state, view)
        if vp is not None and intersect(period, vp) is None:
            continue
        overlapping.append(view)
        role = None
        if view["payload"].get("holdout_id"):
            role = state.ents[view["payload"]["holdout_id"]]["payload"]["role"]
        if role in (None, "holdout"):
            counted.append(view)
    if unknown_runs or unknown_views:
        findings.append(
            {
                "code": "holdout_overlap_unknown",
                "severity": "warning",
                "entity_id": ho["id"],
                "unknown_runs": [r for r, _ in unknown_runs],
                "unknown_views": [v["id"] for v in unknown_views],
            }
        )
    if len({v["payload"]["hypothesis_id"] for v in overlapping}) >= 2:
        findings.append(
            {"code": "holdout_reused_across_branches", "severity": "warning", "entity_id": ho["id"]}
        )
    redesign = _redesign_hit(state, fam_id, overlapping)
    if redesign:
        findings.append(
            {
                "code": "holdout_used_for_redesign",
                "severity": "warning",
                "entity_id": ho["id"],
                "evidence_ids": redesign,
            }
        )
    if len(overlapping) > 1:
        findings.append(
            {"code": "holdout_viewed_repeatedly", "severity": "info", "entity_id": ho["id"]}
        )
    scope = family_scope(state, fam_id)
    known = (
        scope["holdout_access_completeness"] == "complete"
        and not unknown_views
        and not unknown_runs
    )
    reuse_codes = {
        "holdout_overlaps_seen_period",
        "holdout_contained_in_seen_period",
        "holdout_reused_across_branches",
        "holdout_used_for_redesign",
    }
    reused = len(counted) >= 1 or any(f["code"] in reuse_codes for f in findings)
    if known and not reused and not any(f["code"] == "holdout_overlap_unknown" for f in findings):
        freshness = "fresh"
    elif reused:
        freshness = "used"
    else:
        freshness = "unknown"
    return {
        "holdout_id": ho["id"],
        "hypothesis_id": ho["payload"].get("hypothesis_id"),
        "role": ho["payload"]["role"],
        "period": period,
        "access_count_journal": len(counted),
        "access_known": known,
        "access_known_reason": None
        if known
        else _unknown_reason(scope, unknown_views, unknown_runs),
        "freshness": freshness,
        "findings": findings,
    }


def _unknown_reason(scope, unknown_views, unknown_runs):
    reasons = []
    if scope["holdout_access_completeness"] != "complete":
        reasons.append("holdout_access_not_declared_complete")
    if unknown_views:
        reasons.append("view_without_period")
    if unknown_runs:
        reasons.append("scored_run_without_period")
    return reasons


def family_holdouts(state, fam_id):
    return [
        holdout_report(state, h)
        for h in state.of_kind("holdout")
        if h["payload"]["family_id"] == fam_id
    ]
