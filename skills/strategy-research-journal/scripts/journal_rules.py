"""State-dependent rules applied before an event is committed.

Every violation raises ``Rejected`` (exit code 2). A budget overrun is never a violation.
"""

from __future__ import annotations

from journal_io import Rejected
from journal_model import ID_FIELD, norm_id

SCORING = ("scored", "invalid_after_score")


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
    own = [
        r
        for r in c.state.of_kind("revision")
        if r["payload"]["hypothesis_id"] == p["hypothesis_id"] and r["id"] != c.replacing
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


def _check_trial(c):
    p = c.p
    c.new_id(p["trial_id"])
    c.need(p["revision_id"], ("revision",), "revision_id")
    src_id = p.get("derived_from_trial_id")
    if src_id:
        src = c.need(src_id, ("trial",), "derived_from_trial_id")["payload"]
        differs = any(p.get(k) != src.get(k) for k in VARIATION_KEYS)
        if differs and not p.get("variation_kind"):
            raise Rejected(
                "unclassified_variation",
                "a seed, data, rule or period change needs a variation_kind",
            )


def _first_scored_value(c, trial_id, key):
    """The period or fingerprint of the trial's first scored run that names one."""
    for run in c.state.runs_of_trial(trial_id):
        if c.replacing and run["id"] == c.replacing:
            continue
        value = run["payload"].get(key)
        if run["payload"]["status"] in SCORING and value is not None:
            return value
    return None


def _check_run(c):
    p = c.p
    c.new_id(p["run_id"])
    trial = c.need(p["trial_id"], ("trial",), "trial_id")["payload"]
    if c.replacing and c.state.ents[c.replacing]["payload"]["trial_id"] != p["trial_id"]:
        raise Rejected("conflicting_correction", "a correction keeps the run's trial")
    if c.capture == "contemporaneous":
        for key in ("data_period", "data_fingerprint"):
            declared, given = trial.get(key), p.get(key)
            if declared is None:
                declared = _first_scored_value(c, p["trial_id"], key)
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
        prior = [
            r
            for r in c.state.runs_of_trial(p["trial_id"])
            if r["payload"]["status"] in SCORING and r["id"] != c.replacing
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
    if p.get("run_id"):
        c.need(p["run_id"], ("run",), "run_id")


def _check_selection(c):
    from journal_counts import unclassified_variations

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
    if replacing is not None:
        _check_no_cycle(state, ev, state.ents[replacing])
