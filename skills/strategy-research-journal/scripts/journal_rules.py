"""State-dependent rules applied before an event is committed.

Every violation raises ``Rejected`` (exit code 2). A budget overrun is never a violation.
"""

from __future__ import annotations

from journal_counts import SCORING, first_scored_value, unclassified_variations, variation_payload
from journal_holdout import intersect
from journal_io import Rejected
from journal_model import ID_FIELD, norm_id
from journal_state import parent_links, pivot_edges


class Ctx:
    """What a check needs: the state, the candidate event and the entity being replaced."""

    def __init__(self, state, ev, replacing=None, allow_init=False):
        self.state = state
        self.ev = ev
        self.p = ev["payload"]
        self.capture = ev["capture"]
        self.replacing = replacing
        self.allow_init = allow_init

    def new_id(self, ident):
        """A declared ID must be unused, retracted IDs included."""
        owner = self.state.norm.get(norm_id(ident))
        if owner is not None and owner != self.replacing:
            raise Rejected("id_conflict", "ID already used or collides after normalization")

    def unique_name(self, name):
        hit = self.state.names.get(norm_id(name))
        if hit is not None and hit[1] != self.replacing:
            raise Rejected("name_conflict", "name or alias already in use")

    def need(self, ident, kinds, path):
        ent = self.state.get(ident, *kinds)
        if ent is None:
            raise Rejected(
                "reference_unresolved", "{} does not resolve to a {}".format(path, "/".join(kinds))
            )
        return ent

    def known_events(self, ids, path):
        for ident in ids or ():
            if ident not in self.state.events:
                raise Rejected("reference_unresolved", path + " names an unknown event")


# ---------------------------------------------------------------------------
# Per-type checks
# ---------------------------------------------------------------------------


def _check_journal(c):
    if not c.allow_init or c.state.journal is not None:
        raise Rejected("journal_initialized_only_at_init", "seq 1 only")


def _check_family(c):
    c.new_id(c.p["family_id"])
    c.unique_name(c.p["name"])


def _check_alias(c):
    c.need(c.p["target_id"], ("family", "hypothesis"), "target_id")
    c.unique_name(c.p["alias"])


def _check_hypothesis(c):
    c.new_id(c.p["hypothesis_id"])
    c.need(c.p["family_id"], ("family",), "family_id")
    parent = c.p.get("parent_hypothesis_id")
    if parent:
        par = c.need(parent, ("hypothesis",), "parent_hypothesis_id")
        if par["payload"]["family_id"] != c.p["family_id"]:
            raise Rejected("parent_other_family", "parent hypothesis is in another family")
    c.unique_name(c.p["name"])


def _check_revision(c):
    p = c.p
    c.new_id(p["revision_id"])
    c.need(p["hypothesis_id"], ("hypothesis",), "hypothesis_id")
    # "First revision" is judged at the position of the event being corrected: a correction
    # of r1 after r2 exists is still a correction of the first revision.
    origin = c.state.ents[c.replacing]["seq"] if c.replacing else None
    own = [
        r
        for r in c.state.of_kind("revision")
        if r["payload"]["hypothesis_id"] == p["hypothesis_id"]
        and r["id"] != c.replacing
        and (origin is None or r["seq"] < origin)
    ]
    parent = p.get("parent_revision_id")
    if parent:
        par = c.need(parent, ("revision",), "parent_revision_id")
        if par["payload"]["hypothesis_id"] != p["hypothesis_id"]:
            raise Rejected(
                "parent_other_hypothesis", "parent revision belongs to another hypothesis"
            )
    elif own:
        raise Rejected("missing_parent", "only the first revision of a hypothesis has no parent")
    holdout = p["content"].get("evaluation_protocol", {}).get("holdout_id")
    if holdout:
        c.need(holdout, ("holdout",), "content.evaluation_protocol.holdout_id")
    change = p.get("change")
    if change:
        for tid in change["affected_trial_ids"]:
            c.need(tid, ("trial",), "change.affected_trial_ids")
        c.known_events(change["triggering_event_ids"], "change.triggering_event_ids")


def _check_scope(c):
    c.need(c.p["family_id"], ("family",), "family_id")


def _check_holdout(c):
    p = c.p
    c.new_id(p["holdout_id"])
    c.need(p["family_id"], ("family",), "family_id")
    if p.get("hypothesis_id"):
        hyp = c.need(p["hypothesis_id"], ("hypothesis",), "hypothesis_id")
        if hyp["payload"]["family_id"] != p["family_id"]:
            raise Rejected("reference_other_family", "hypothesis is in another family")


VARIATION_KEYS = ("seed", "data_fingerprint", "rule_fingerprint", "data_period")
CONTEXT_KEYS = ("data_period", "data_fingerprint")


def _check_trial(c):
    p = c.p
    c.new_id(p["trial_id"])
    c.need(p["revision_id"], ("revision",), "revision_id")
    src_id = p.get("derived_from_trial_id")
    if src_id:
        src_ent = c.need(src_id, ("trial",), "derived_from_trial_id")
        src, src_eff = src_ent["payload"], variation_payload(c.state, src_ent)
        differs = False
        for k in VARIATION_KEYS:
            if src.get(k) is None and k in CONTEXT_KEYS:
                # The source left it open and its first scored run fixed it. A new trial that
                # also leaves it open is compared at selection time, not here.
                if p.get(k) is not None and p.get(k) != src_eff.get(k):
                    differs = True
            elif p.get(k) != src.get(k):
                differs = True
        if differs and not p.get("variation_kind"):
            raise Rejected(
                "unclassified_variation",
                "a seed, data, rule or period change needs a variation_kind",
            )


def _check_run(c):
    p = c.p
    c.new_id(p["run_id"])
    trial = c.need(p["trial_id"], ("trial",), "trial_id")["payload"]
    if c.replacing and c.state.ents[c.replacing]["payload"]["trial_id"] != p["trial_id"]:
        raise Rejected("conflicting_correction", "a correction keeps the run's trial")
    origin = c.state.ents[c.replacing]["seq"] if c.replacing else None
    if c.capture == "contemporaneous":
        for key in CONTEXT_KEYS:
            declared, given = trial.get(key), p.get(key)
            if declared is None:
                declared = first_scored_value(c.state, p["trial_id"], key, origin)
            if declared is not None and given is not None and declared != given:
                raise Rejected(
                    "run_differs_from_trial", key + " differs from the trial; register a new trial"
                )
    replay = p.get("replay_of_run_id")
    if replay:
        base = c.need(replay, ("run",), "replay_of_run_id")
        if base["payload"]["trial_id"] != p["trial_id"]:
            raise Rejected("replay_of_other_trial", "a replay stays on the same trial")
    if p["status"] in SCORING and not replay:
        # Only scored runs recorded before this one (its original position when corrected)
        # make it a second score: a later replay does not demote the first run.
        prior = [
            r
            for r in c.state.runs_of_trial(p["trial_id"])
            if r["payload"]["status"] in SCORING
            and r["id"] != c.replacing
            and (origin is None or r["seq"] < origin)
        ]
        if prior:
            raise Rejected(
                "second_score_without_replay",
                "a second scored run of a trial must name replay_of_run_id",
            )


def _check_view(c):
    p = c.p
    c.new_id(p["view_id"])
    hyp = c.need(p["hypothesis_id"], ("hypothesis",), "hypothesis_id")
    if p.get("holdout_id"):
        ho = c.need(p["holdout_id"], ("holdout",), "holdout_id")
        if ho["payload"]["family_id"] != hyp["payload"]["family_id"]:
            raise Rejected("reference_other_family", "holdout is in another family")
        # A view names the holdout it looked at and the period it covered. A period that
        # does not touch the holdout contradicts the holdout_id. A partial overlap is allowed:
        # the stated period is what counts as seen (see references/holdout-protection.md).
        if p.get("period") and intersect(p["period"], ho["payload"]["period"]) is None:
            raise Rejected(
                "view_period_outside_holdout", "period does not overlap the named holdout"
            )
    if p.get("run_id"):
        c.need(p["run_id"], ("run",), "run_id")


def _check_selection(c):
    p = c.p
    c.new_id(p["selection_id"])
    fam = c.need(p["family_id"], ("family",), "family_id")["id"]
    hyp = c.need(p["hypothesis_id"], ("hypothesis",), "hypothesis_id")
    if hyp["payload"]["family_id"] != fam:
        raise Rejected("reference_other_family", "hypothesis is in another family")
    for tid in p["candidate_trial_ids"] + [p["selected_trial_id"]]:
        c.need(tid, ("trial",), "candidate_trial_ids")
        if c.state.family_of_trial(tid) != fam:
            raise Rejected("reference_other_family", "trial is in another family")
    if p["selected_trial_id"] not in p["candidate_trial_ids"]:
        raise Rejected("selected_not_candidate", "selected_trial_id must be a candidate")
    run = c.need(p["selected_run_id"], ("run",), "selected_run_id")["payload"]
    if run["trial_id"] != p["selected_trial_id"] or run["status"] != "scored":
        raise Rejected(
            "selected_run_invalid", "selected_run_id must be a scored run of the selected trial"
        )
    if c.capture == "contemporaneous" and unclassified_variations(c.state, fam):
        raise Rejected(
            "unclassified_variation_in_selection",
            "trials share params but differ in seed, data, rule or period without a variation_kind",
        )


def _check_rejection(c):
    p = c.p
    c.new_id(p["rejection_id"])
    kinds = {"variant": ("trial",), "hypothesis": ("hypothesis",), "family": ("family",)}[
        p["scope"]
    ]
    for target in p["target_ids"]:
        c.need(target, kinds, "target_ids")
    c.known_events(p.get("evidence_event_ids"), "evidence_event_ids")


def _check_reopen(c):
    p = c.p
    c.new_id(p["reopen_id"])
    c.need(p["rejection_id"], ("rejection",), "rejection_id")
    for ent in c.state.of_kind("reopen"):
        if ent["payload"]["rejection_id"] == p["rejection_id"] and ent["id"] != c.replacing:
            raise Rejected("already_reopened", "the rejection is already reopened")
    c.known_events(p.get("evidence_event_ids"), "evidence_event_ids")


def _check_decision(c):
    p = c.p
    c.new_id(p["decision_id"])
    if c.ev["type"] == "pivoted":
        c.need(p["from_hypothesis_id"], ("hypothesis",), "from_hypothesis_id")
        c.need(p["to_hypothesis_id"], ("hypothesis",), "to_hypothesis_id")
        c.known_events(p.get("triggering_event_ids"), "triggering_event_ids")
    elif c.ev["type"] == "frozen":
        c.need(p["revision_id"], ("revision",), "revision_id")
    else:
        c.need(p["target_id"], ("family", "hypothesis", "revision", "trial"), "target_id")


def _check_block(c):
    p = c.p
    c.new_id(p["block_id"])
    c.need(p["family_id"], ("family",), "family_id")
    if p.get("anchor_trial_id"):
        c.need(p["anchor_trial_id"], ("trial",), "anchor_trial_id")
        if c.state.family_of_trial(p["anchor_trial_id"]) != p["family_id"]:
            raise Rejected("reference_other_family", "anchor trial is in another family")


def _check_unblock(c):
    c.need(c.p["block_id"], ("block",), "block_id")
    for ent in c.state.of_kind("unblock"):
        if ent["payload"]["block_id"] == c.p["block_id"] and ent["id"] != c.replacing:
            raise Rejected("already_unblocked", "the block is already lifted")


def _check_estimate(c):
    c.new_id(c.p["estimate_id"])
    c.need(c.p["family_id"], ("family",), "family_id")


def _check_question(c):
    c.new_id(c.p["question_id"])
    if c.p.get("target_id"):
        _need_any(c, c.p["target_id"])


def _check_resolution(c):
    c.need(c.p["question_id"], ("question",), "question_id")
    for ent in c.state.of_kind("resolution"):
        if ent["payload"]["question_id"] == c.p["question_id"] and ent["id"] != c.replacing:
            raise Rejected("already_resolved", "the question is already resolved")


def _check_note(c):
    c.new_id(c.p["note_id"])
    if c.p.get("target_id"):
        _need_any(c, c.p["target_id"])


def _need_any(c, ident):
    if c.state.get(ident) is None:
        raise Rejected("reference_unresolved", "target_id does not resolve")


CHECKS = {
    "journal_initialized": _check_journal,
    "family_declared": _check_family,
    "alias_added": _check_alias,
    "hypothesis_declared": _check_hypothesis,
    "revision_declared": _check_revision,
    "history_scope_declared": _check_scope,
    "holdout_declared": _check_holdout,
    "trial_registered": _check_trial,
    "run_recorded": _check_run,
    "holdout_viewed": _check_view,
    "selection_made": _check_selection,
    "variant_rejected": _check_rejection,
    "reopened": _check_reopen,
    "paused": _check_decision,
    "resumed": _check_decision,
    "archived": _check_decision,
    "pivoted": _check_decision,
    "frozen": _check_decision,
    "family_blocked": _check_block,
    "family_unblocked": _check_unblock,
    "effective_trials_estimated": _check_estimate,
    "question_opened": _check_question,
    "question_resolved": _check_resolution,
    "note": _check_note,
}


# ---------------------------------------------------------------------------
# Corrections, retractions and cycles
# ---------------------------------------------------------------------------


def _check_retraction_edges(state, ent):
    """A hypothesis that any version of a pivot or parent link still names stays in the log.

    Retraction must never cut a lineage: seen periods flow through kept edges.
    """
    if ent["kind"] != "hypothesis":
        return
    refs = []
    for dec in state.kind_index.get("decision", {}).values():
        if any(ent["id"] in edge for edge in pivot_edges(dec)):
            refs.append(dec["id"])
    for hyp in state.kind_index.get("hypothesis", {}).values():
        if hyp["id"] != ent["id"] and ent["id"] in parent_links(hyp):
            refs.append(hyp["id"])
    if refs:
        raise Rejected(
            "retraction_has_dependents",
            "a kept pivot or parent edge still names it: " + ", ".join(sorted(set(refs))[:10]),
        )


def _check_supersede(state, ev):
    """Validate the correction link; returns the entity being replaced."""
    target = state.events.get(ev["supersedes"])
    if target is None:
        raise Rejected("supersedes_unknown", "supersedes names no event in the journal")
    if target["superseded_by"] is not None:
        raise Rejected(
            "conflicting_correction", "the event was already corrected; correct its latest version"
        )
    if target["type"] == "journal_initialized":
        raise Rejected("conflicting_correction", "journal_initialized cannot be corrected")
    if ev["type"] != "event_retracted" and ev["type"] != target["type"]:
        raise Rejected("conflicting_correction", "a correction keeps the event type")
    ent = state.ents[target["entity"]]
    if ent["retracted"]:
        raise Rejected("conflicting_correction", "the entity is retracted")
    field = ID_FIELD[ent["type"]]
    if field and ev["type"] != "event_retracted" and ev["payload"][field] != ent["id"]:
        raise Rejected("conflicting_correction", "a correction keeps the entity ID")
    if ev["type"] == "event_retracted":
        _check_retraction_edges(state, ent)
        deps = state.dependents(ent["id"])
        if deps:
            raise Rejected(
                "retraction_has_dependents",
                "retract or correct dependents first: " + ", ".join(deps[:10]),
            )
    return ent


def _check_no_cycle(state, ev, ent):
    p = ev["payload"]
    for kind, field in (
        ("hypothesis", "parent_hypothesis_id"),
        ("revision", "parent_revision_id"),
        ("trial", "derived_from_trial_id"),
        ("run", "replay_of_run_id"),
    ):
        if ent["kind"] != kind:
            continue
        node = kind + ":" + ent["id"]
        parent = p.get(field)
        edges = state.lineage_edges({node: {kind + ":" + parent} if parent else set()})
        cycle = state.find_cycle(edges, node)
        if cycle:
            raise Rejected("cycle_detected", " -> ".join(cycle))


def _run_order_violations(state, out):
    """Every scored run after a trial's first scored run must name a replay."""
    for trial in state.of_kind("trial"):
        scored = sorted(
            (r for r in state.runs_of_trial(trial["id"]) if r["payload"]["status"] in SCORING),
            key=lambda r: r["seq"],
        )
        for run in scored[1:]:
            if not run["payload"].get("replay_of_run_id"):
                out.add(("second_score_without_replay", run["id"]))


def _run_context_violations(state, out):
    """A contemporaneous run must agree with its trial's declared or first-fixed context."""
    for trial in state.of_kind("trial"):
        for run in state.runs_of_trial(trial["id"]):
            if run["capture"] != "contemporaneous":
                continue
            for key in CONTEXT_KEYS:
                declared = trial["payload"].get(key)
                if declared is None:
                    declared = first_scored_value(state, trial["id"], key, run["seq"])
                given = run["payload"].get(key)
                if declared is not None and given is not None and declared != given:
                    out.add(("run_differs_from_trial", run["id"]))


def _root_violations(state, out):
    """Only the first revision of a hypothesis has no parent: one root per hypothesis."""
    roots = {}
    for rev in state.of_kind("revision"):
        if not rev["payload"].get("parent_revision_id"):
            roots.setdefault(rev["payload"]["hypothesis_id"], []).append(rev["id"])
    for hid, ids in roots.items():
        if len(ids) > 1:
            out.add(("missing_parent", hid))


def dependent_violations(state):
    """Final-state invariants that selections, runs, revisions and views rely on."""
    return _dependent_violations(state)


def _dependent_violations(state):
    """Membership and reference invariants that selections, blocks, views and holdouts rely on."""
    out = set()
    for sel in state.of_kind("selection"):
        p = sel["payload"]
        hyp = state.get(p["hypothesis_id"], "hypothesis")
        if hyp is None or hyp["payload"]["family_id"] != p["family_id"]:
            out.add(("reference_other_family", sel["id"]))
        for tid in p["candidate_trial_ids"] + [p["selected_trial_id"]]:
            if state.get(tid, "trial") is None or state.family_of_trial(tid) != p["family_id"]:
                out.add(("reference_other_family", sel["id"]))
        run = state.get(p["selected_run_id"], "run")
        if (
            run is None
            or run["payload"]["trial_id"] != p["selected_trial_id"]
            or run["payload"]["status"] != "scored"
        ):
            out.add(("selected_run_invalid", sel["id"]))
    for blk in state.of_kind("block"):
        anchor = blk["payload"].get("anchor_trial_id")
        if anchor and state.family_of_trial(anchor) != blk["payload"]["family_id"]:
            out.add(("reference_other_family", blk["id"]))
    for view in state.of_kind("view"):
        ho = state.get(view["payload"].get("holdout_id") or "", "holdout")
        if ho and ho["payload"]["family_id"] != state.family_of_hypothesis(
            view["payload"]["hypothesis_id"]
        ):
            out.add(("reference_other_family", view["id"]))
        if (
            ho
            and view["payload"].get("period")
            and intersect(view["payload"]["period"], ho["payload"]["period"]) is None
        ):
            out.add(("view_period_outside_holdout", view["id"]))
    _run_order_violations(state, out)
    _run_context_violations(state, out)
    _root_violations(state, out)
    for sel in state.of_kind("selection"):
        if sel["capture"] == "contemporaneous" and unclassified_variations(
            state, sel["payload"]["family_id"], before_seq=sel["seq"]
        ):
            out.add(("unclassified_variation_in_selection", sel["id"]))
    for ho in state.of_kind("holdout"):
        hid = ho["payload"].get("hypothesis_id")
        if hid and state.family_of_hypothesis(hid) != ho["payload"]["family_id"]:
            out.add(("reference_other_family", ho["id"]))
    for rev in state.of_kind("revision"):
        parent = state.get(rev["payload"].get("parent_revision_id") or "", "revision")
        if parent and parent["payload"]["hypothesis_id"] != rev["payload"]["hypothesis_id"]:
            out.add(("parent_other_hypothesis", rev["id"]))
    for hyp in state.of_kind("hypothesis"):
        parent = state.get(hyp["payload"].get("parent_hypothesis_id") or "", "hypothesis")
        if parent and parent["payload"]["family_id"] != hyp["payload"]["family_id"]:
            out.add(("parent_other_family", hyp["id"]))
    return out


def _check_dependents(state, ev, ent):
    """A correction must not leave an existing selection, block, view or holdout invalid.

    The corrected payload is applied temporarily; only violations the correction itself
    introduces are reported, so an older inconsistency never blocks an unrelated fix.
    """
    before = _dependent_violations(state)
    original = ent["payload"]
    ent["payload"] = ev["payload"]
    try:
        after = _dependent_violations(state)
    finally:
        ent["payload"] = original
    added = sorted(after - before)
    if added:
        code, ident = added[0]
        raise Rejected(
            "correction_breaks_dependent",
            f"the correction would invalidate {ident} ({code})",
        )


def check_event(state, ev, allow_init=False):
    """Raise ``Rejected`` when ``ev`` (normalized, with writer fields) breaks a rule."""
    if state.last_seq == 0 and ev["type"] != "journal_initialized":
        raise Rejected("journal_not_initialized", "line 1 must be journal_initialized")
    replacing = None
    if ev["supersedes"] is not None:
        ent = _check_supersede(state, ev)
        replacing = ent["id"]
        if ev["type"] == "event_retracted":
            return
    ctx = Ctx(state, ev, replacing=replacing, allow_init=allow_init)
    CHECKS[ev["type"]](ctx)
    if replacing is None and ID_FIELD[ev["type"]] is None:
        # Types without an ID field of their own (alias, scope, unblock, resolution) are
        # keyed by their event_id: it must not collide with any existing entity.
        ctx.new_id(ev["event_id"])
    if replacing is not None:
        _check_no_cycle(state, ev, state.ents[replacing])
        _check_dependents(state, ev, state.ents[replacing])
