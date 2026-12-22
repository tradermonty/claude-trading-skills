"""Validation-history protection: seen periods, reuse findings, access count and freshness.

Missing history never yields ``fresh``. A scored run or a view without a period is an
``unknown_period`` record that overlaps every holdout in the family.
"""

from __future__ import annotations

from datetime import date

from journal_counts import SCORING, family_scope
from journal_io import int_total
from journal_state import parent_links, pivot_edges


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
        if out and (_d(start) - _d(out[-1][1])).days <= 1:
            if end > out[-1][1]:
                out[-1] = (out[-1][0], end)
        else:
            out.append((start, end))
    return [{"start": s, "end": e} for s, e in out]


def day_count(period) -> int:
    return (_d(period["end"]) - _d(period["start"])).days + 1


def contains(outer, inner) -> bool:
    return outer["start"] <= inner["start"] and inner["end"] <= outer["end"]


def _holdout_at(ho, seq):
    """Resolve the period and role as recorded when this view was made."""
    best = None
    for ver in ho["versions"]:
        if ver["retraction"]:
            continue
        if best is None or ver["seq"] <= seq:
            best = ver
    return best["payload"]


def view_records(state):
    """One record per version of every view, retracted views included.

    Holdout protection is monotonic in the log: a period that was seen stays seen after the
    view is corrected or retracted. A view named only by ``holdout_id`` is resolved at view
    time, from the holdout version in effect when each view version was recorded. ``current`` is
    true only for the effective latest version.
    """
    out = []
    for ent in state.kind_index.get("view", {}).values():
        last = ent["versions"][-1]
        for ver in ent["versions"]:
            if ver["retraction"]:
                continue
            p = ver["payload"]
            period = p.get("period")
            role = None
            if p.get("holdout_id"):
                holdout = state.recorded_reference(ver, "holdout_id", "holdout")
                ho = _holdout_at(holdout, ver["seq"])
                period = period or ho["period"]
                role = ho["role"]
            out.append(
                {
                    "id": ent["id"],
                    "event_id": ver["event_id"],
                    "seq": ver["seq"],
                    "occurred_at": ver["occurred_at"],
                    "payload": p,
                    "period": period or None,
                    "role": role,
                    "current": ver is last and not ent["retracted"],
                }
            )
    return out


def _lineage_edges(state):
    """Undirected hypothesis links: parent links and pivot decisions, every version of each."""
    edges = {}

    def link(a, b):
        edges.setdefault(a, set()).add(b)
        edges.setdefault(b, set()).add(a)

    for hyp in state.kind_index.get("hypothesis", {}).values():
        for parent in parent_links(hyp):
            link(hyp["id"], parent)
    for dec in state.kind_index.get("decision", {}).values():
        for frm, to in pivot_edges(dec):
            link(frm, to)
    return edges


def lineage_hypotheses(state, fam_id):
    """Hypotheses whose results and views count against this family's holdouts.

    The connected lineage of the family's hypotheses: parent links and pivot decisions join
    hypotheses into one pool whatever family each lives in and in either direction. A view
    made in a descendant family therefore counts for a sibling back in the source family.
    A retracted pivot and a superseded version of a corrected pivot keep their links,
    because data that was seen stays seen. Each member is resolved to its own family.
    """
    edges = _lineage_edges(state)
    todo = [h["id"] for h in state.hypotheses_ever_of_family(fam_id)]
    out = set(todo)
    while todo:
        for nxt in edges.get(todo.pop(), ()):
            # Retracted hypotheses are walked too: retraction never cuts a lineage.
            if nxt not in out and nxt in state.kind_index.get("hypothesis", {}):
                out.add(nxt)
                todo.append(nxt)
    return out


def _kept_pivots(state, fam_id, retracted):
    lineage = lineage_hypotheses(state, fam_id)
    out = []
    for dec in state.kind_index.get("decision", {}).values():
        edges = pivot_edges(dec)
        if not edges or dec["retracted"] != retracted:
            continue
        if not retracted and len(edges) < 2:
            continue
        if {h for edge in edges for h in edge} & lineage:
            out.append(dec["id"])
    return sorted(out)


def retracted_pivots(state, fam_id):
    """Retracted pivot decisions that link into the family's lineage."""
    return _kept_pivots(state, fam_id, True)


def corrected_pivots(state, fam_id):
    """Corrected pivot decisions whose earlier edges link into the family's lineage."""
    return _kept_pivots(state, fam_id, False)


def membership_kept(state, fam_id):
    """Hypotheses, revisions and trials that left the lineage by a correction.

    They still contribute their seen periods, because membership for seen periods is built
    from every version of ``hypothesis_declared``, ``revision_declared`` and
    ``trial_registered``.
    """
    lineage = lineage_hypotheses(state, fam_id)
    out = set()
    for hyp in state.kind_index.get("hypothesis", {}).values():
        if fam_id in state.families_ever_of_hypothesis(hyp["id"]):
            if hyp["payload"].get("family_id") != fam_id:
                out.add(hyp["id"])
    for rev in state.kind_index.get("revision", {}).values():
        if state.hypotheses_ever_of_revision(rev["id"]) & lineage:
            if rev["payload"].get("hypothesis_id") not in lineage:
                out.add(rev["id"])
    for trial in state.kind_index.get("trial", {}).values():
        if state.hypotheses_ever_of_trial(trial["id"]) & lineage:
            if state.hypothesis_of_trial(trial["id"]) not in lineage:
                out.add(trial["id"])
    return sorted(out)


def trial_periods_kept(state, fam_id):
    """Trials of the lineage with a counted period that a correction replaced."""
    out = set()
    for hid in sorted(lineage_hypotheses(state, fam_id)):
        for trial in trials_of_hypothesis(state, hid):
            periods = {}
            for rid, period, _ in run_period_records(state, trial):
                if period:
                    periods.setdefault(rid, set()).add((period["start"], period["end"]))
            if any(len(p) > 1 for p in periods.values()):
                out.add(trial["id"])
    return sorted(out)


def lineage_families(state, fam_id):
    """The family itself and the families of every hypothesis in its connected lineage."""
    out = {fam_id}
    for hyp_id in lineage_hypotheses(state, fam_id):
        out |= state.families_ever_of_hypothesis(hyp_id)
    return out


def family_views(state, fam_id):
    """View records that count for the family: its connected lineage, every version."""
    lineage = lineage_hypotheses(state, fam_id)
    return [v for v in view_records(state) if v["payload"]["hypothesis_id"] in lineage]


def trials_of_hypothesis(state, hyp_id):
    """Trials of a hypothesis, retracted ones included (their runs stay seen)."""
    return [
        t
        for t in state.kind_index.get("trial", {}).values()
        if hyp_id in state.hypotheses_ever_of_trial(t["id"])
    ]


def _trial_periods(trial):
    """Every data period the trial ever declared."""
    return [
        ver["payload"]["data_period"]
        for ver in trial["versions"]
        if not ver["retraction"] and ver["payload"].get("data_period")
    ]


def run_period_records(state, trial):
    """(run id, period or None, current) for every scored version of every run of a trial.

    A run without a period of its own takes the trial's declared period. Periods of
    superseded versions and of retracted runs stay seen; only a current version without a
    period is an unknown record.
    """
    out = []
    for rid in state.trial_runs.get(trial["id"], ()):
        ent = state.ents[rid]
        last = ent["versions"][-1]
        for ver in ent["versions"]:
            p = ver["payload"]
            if ver["retraction"] or p["status"] not in SCORING:
                continue
            current = ver is last and not ent["retracted"]
            periods = [p["data_period"]] if p.get("data_period") else _trial_periods(trial)
            if periods:
                out.extend((rid, period, current) for period in periods)
            else:
                out.append((rid, None, current))
    return out


def scored_run_periods(state, fam_id):
    """(runs with a period, runs without) for scored runs of the family's connected lineage."""
    known, unknown = [], []
    for hid in sorted(lineage_hypotheses(state, fam_id)):
        for trial in trials_of_hypothesis(state, hid):
            for rid, period, current in run_period_records(state, trial):
                if period:
                    known.append((rid, period))
                elif current:
                    unknown.append((rid, None))
    return known, unknown


def hypothesis_seen(state, hyp_id):
    """Seen periods of one hypothesis, with inheritance through parents and pivots.

    Ancestors are resolved to their own family, so inheritance crosses families.
    """
    own, inherited = [], []
    unknown = False
    chain = [hyp_id] + state.ancestors(hyp_id)
    views = view_records(state)
    for hid in chain:
        bucket = own if hid == hyp_id else inherited
        for trial in trials_of_hypothesis(state, hid):
            for _, period, current in run_period_records(state, trial):
                if period:
                    bucket.append(period)
                elif current:
                    unknown = True
        for view in views:
            if view["payload"]["hypothesis_id"] != hid:
                continue
            if view["period"]:
                bucket.append(view["period"])
            elif view["current"]:
                unknown = True
    return {
        "own": merge_periods(own),
        "inherited": merge_periods(inherited),
        "all": merge_periods(own + inherited),
        "unknown_period": unknown,
    }


def _revision_families_ever(state, rev_id):
    out = set()
    for hyp_id in state.hypotheses_ever_of_revision(rev_id):
        out |= state.families_ever_of_hypothesis(hyp_id)
    return out


def _revision_content_seq(rev):
    """Record order of the latest design change, ignoring metadata-only corrections."""
    seq = rev["seq"]
    for version in reversed(rev["versions"]):
        if version["payload"]["content"] != rev["payload"]["content"]:
            break
        seq = version["seq"]
    return seq


def _redesign_hit(state, fam_id, overlapping_views):
    """A view with purpose redesign, or a revision or pivot that followed an overlapping view."""
    hits = [v["id"] for v in overlapping_views if v["payload"]["purpose"] == "redesign"]
    view_events = {v["event_id"] for v in overlapping_views}
    for rev in state.of_kind("revision"):
        change = rev["payload"].get("change")
        content_seq = _revision_content_seq(rev)
        # A root has no change record, but a correction can still alter its design.
        if not change and content_seq == rev["seq"]:
            continue
        if fam_id not in _revision_families_ever(state, rev["id"]):
            continue
        if change and view_events & set(change["triggering_event_ids"]):
            hits.append(rev["id"])
            continue
        lineage = {rev["payload"]["hypothesis_id"]} | set(
            state.ancestors(rev["payload"]["hypothesis_id"])
        )
        if any(
            v["payload"]["hypothesis_id"] in lineage and v["seq"] < content_seq
            for v in overlapping_views
        ):
            hits.append(rev["id"])
    for dec in state.of_kind("decision"):
        p = dec["payload"]
        if view_events & set(p.get("triggering_event_ids") or ()):
            hits.append(dec["id"])
        elif "to_hypothesis_id" in p:
            # A pivot that follows a view of its own lineage counts as a redesign even when
            # it does not cite the view. The lineage of the destination includes the source.
            lineage = {p["to_hypothesis_id"]} | set(state.ancestors(p["to_hypothesis_id"]))
            if any(
                v["payload"]["hypothesis_id"] in lineage and v["seq"] < dec["seq"]
                for v in overlapping_views
            ):
                hits.append(dec["id"])
    return sorted(set(hits))


def _overlap_findings(state, ho, fam_id):
    """Findings that compare the holdout period with the family's seen periods."""
    period = ho["payload"]["period"]
    seen = [p for _, p in scored_run_periods(state, fam_id)[0]]
    for view in family_views(state, fam_id):
        if view["payload"].get("holdout_id") == ho["id"]:
            continue
        if view["period"]:
            seen.append(view["period"])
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


def _view_not_plain(state, view):
    """True when the view was retracted or has more than one version."""
    ent = state.ents[view["id"]]
    return ent["retracted"] or len(ent["versions"]) > 1


def holdout_report(state, ho):
    """Access count, freshness and findings for one declared holdout."""
    fam_id = ho["payload"]["family_id"]
    period = ho["payload"]["period"]
    findings = _overlap_findings(state, ho, fam_id)
    views = family_views(state, fam_id)
    unknown_runs = scored_run_periods(state, fam_id)[1]
    unknown_views = [v for v in views if v["period"] is None and v["current"]]
    overlapping, counted = [], set()
    for view in views:
        vp = view["period"]
        if vp is not None and intersect(period, vp) is None:
            continue
        overlapping.append(view)
        if view["role"] in (None, "holdout"):
            counted.add(view["id"])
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
    kept = retracted_pivots(state, fam_id)
    if kept:
        findings.append(
            {
                "code": "pivot_retracted_seen_periods_kept",
                "severity": "info",
                "entity_id": ho["id"],
                "evidence_ids": kept,
            }
        )
    kept_views = sorted({v["id"] for v in overlapping if _view_not_plain(state, v)})
    if kept_views:
        findings.append(
            {
                "code": "view_corrected_or_retracted_seen_periods_kept",
                "severity": "info",
                "entity_id": ho["id"],
                "evidence_ids": kept_views,
            }
        )
    corrected = corrected_pivots(state, fam_id)
    if corrected:
        findings.append(
            {
                "code": "pivot_corrected_seen_periods_kept",
                "severity": "info",
                "entity_id": ho["id"],
                "evidence_ids": corrected,
            }
        )
    for code, ids in (
        ("membership_corrected_seen_periods_kept", membership_kept(state, fam_id)),
        ("trial_period_corrected_seen_periods_kept", trial_periods_kept(state, fam_id)),
    ):
        if ids:
            findings.append(
                {"code": code, "severity": "info", "entity_id": ho["id"], "evidence_ids": ids}
            )
    if len({v["id"] for v in overlapping}) > 1:
        findings.append(
            {"code": "holdout_viewed_repeatedly", "severity": "info", "entity_id": ho["id"]}
        )
    scope = family_scope(state, fam_id)
    # Inherited views come from the ancestors' families: their access record must be complete too.
    incomplete_ancestor = any(
        family_scope(state, f)["holdout_access_completeness"] != "complete"
        for f in lineage_families(state, fam_id)
    )
    known = (
        scope["holdout_access_completeness"] == "complete"
        and not incomplete_ancestor
        and not unknown_views
        and not unknown_runs
    )
    reuse_codes = {
        "holdout_overlaps_seen_period",
        "holdout_contained_in_seen_period",
        "holdout_reused_across_branches",
        "holdout_used_for_redesign",
    }
    # A validation view still exposes its period even though it is not a holdout access.
    reused = bool(overlapping) or any(f["code"] in reuse_codes for f in findings)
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
        else _unknown_reason(scope, unknown_views, unknown_runs, incomplete_ancestor),
        "freshness": freshness,
        "findings": findings,
    }


def _unknown_reason(scope, unknown_views, unknown_runs, incomplete_ancestor=False):
    reasons = []
    if scope["holdout_access_completeness"] != "complete":
        reasons.append("holdout_access_not_declared_complete")
    elif incomplete_ancestor:
        reasons.append("lineage_holdout_access_not_declared_complete")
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
