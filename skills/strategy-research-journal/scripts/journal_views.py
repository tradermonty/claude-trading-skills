"""Versioned JSON views: snapshot, revision diff and queries.

Every view is a pure function of a verified prefix of the log. Views never read the wall
clock, so the same prefix gives byte-identical output after a restart. Parameters appear
as a digest and a key count; values are shown only with an explicit flag, in JSON only.
"""

from __future__ import annotations

from datetime import datetime

from journal_counts import (
    SCORING,
    completeness_findings,
    counts_view,
    effective_completeness,
    effective_rejections,
    family_results,
    family_scope,
    predeclaration,
    rejection_index,
    replay_check,
    run_effective,
    seen_state,
    unclassified_variations,
    variation_payload,
)
from journal_holdout import family_holdouts, family_views, hypothesis_seen, merge_periods
from journal_io import ZERO_HASH, Rejected, parse_as_of, pretty_bytes
from journal_redact import redact_report, redact_values
from journal_render import render_diff_md, render_query_md, render_snapshot_md
from journal_state import fold, params_digest, prefix_for_as_of

SNAPSHOT_SCHEMA = "strategy_research_journal_snapshot"
DIFF_SCHEMA = "strategy_research_journal_diff"
QUERY_SCHEMA = "strategy_research_journal_query"
VIEW_VERSION = "1.0"

CLASS_OF = {
    "hypothesis": "economic_hypothesis",
    "mechanism": "economic_hypothesis",
    "falsifier": "economic_hypothesis",
    "objective": "objective",
    "comparator": "evaluation_protocol",
    "evaluation_protocol": "evaluation_protocol",
    "stop_criteria": "evaluation_protocol",
    "data": "data",
    "search": "search",
}
NUISANCE = ("seed_selection", "period_change")
__all__ = ["render_diff_md", "render_query_md", "render_snapshot_md"]


# ---------------------------------------------------------------------------
# Prefix selection
# ---------------------------------------------------------------------------


class View:
    """A verified prefix of the log folded into state."""

    def __init__(self, journal, as_of=None):
        events = journal.events
        self.journal = journal
        self.events = events
        if as_of is None:
            self.as_of = events[-1]["recorded_at"] if events else None
        else:
            self.as_of = parse_as_of(as_of)
        self.last_seq = prefix_for_as_of(events, self.as_of) if self.as_of else 0
        self.state = fold(events, self.last_seq)
        self.excluded_later = len(events) - self.last_seq
        self.prefix_hash = events[self.last_seq - 1]["line_sha256"] if self.last_seq else ZERO_HASH

    def header(self, schema):
        journal = self.state.journal or {}
        return {
            "schema": schema,
            "schema_version": VIEW_VERSION,
            "journal_id": journal.get("journal_id"),
            "as_of": self.as_of,
            "last_seq_included": self.last_seq,
            "log_prefix_sha256": self.prefix_hash,
        }


def asof8(as_of) -> str:
    return (as_of or "00000000")[:10].replace("-", "")


# ---------------------------------------------------------------------------
# Revision diff
# ---------------------------------------------------------------------------


def _flat(prefix, value):
    """Flatten one level of objects: path -> value."""
    if isinstance(value, dict):
        return {prefix + "." + k: v for k, v in value.items()}
    return {prefix: value}


def diff_contents(before: dict, after: dict):
    """Changed paths between two revision contents, each mapped to a change class."""
    changes = []
    for key in sorted(set(before) | set(after)):
        a, b = before.get(key), after.get(key)
        if a == b:
            continue
        fa, fb = _flat(key, a), _flat(key, b)
        if isinstance(a, dict) and isinstance(b, dict):
            paths = sorted(set(fa) | set(fb))
        else:
            paths, fa, fb = [key], {key: a}, {key: b}
        for path in paths:
            if fa.get(path) != fb.get(path):
                changes.append(
                    {
                        "path": path,
                        "class": CLASS_OF[key],
                        "before": fa.get(path),
                        "after": fb.get(path),
                    }
                )
    return changes


def revision_path(state, a_id, b_id):
    """Parent-link path from one revision to the other, or None when not on one chain."""
    for start, goal, flip in ((b_id, a_id, False), (a_id, b_id, True)):
        chain, cur, seen = [], start, set()
        while cur and cur not in seen:
            seen.add(cur)
            chain.append(cur)
            if cur == goal:
                return list(reversed(chain)) if not flip else chain
            ent = state.get(cur, "revision")
            cur = ent["payload"].get("parent_revision_id") if ent else None
    return None


def _decl_record(state, ent):
    rec = state.events[ent["event_id"]]
    return {
        "capture": rec["capture"],
        "seq": rec["seq"],
        "recorded_at": rec["recorded_at"],
        "occurred_at": rec["occurred_at"],
    }


def _view_results(state, fam_id):
    return [(v["seq"], v["occurred_at"]) for v in family_views(state, fam_id)]


def revision_state(state, rev):
    """Tri-state facts about one revision against the family's results and holdout views."""
    p = rev["payload"]
    fam = state.family_of_hypothesis(p["hypothesis_id"])
    rec = _decl_record(state, rev)
    results = seen_state(rec, family_results(state, fam))
    views_seen = seen_state(rec, _view_results(state, fam))
    change = p.get("change") or {}
    for eid in change.get("triggering_event_ids", ()):
        if state.events.get(eid, {}).get("type") == "holdout_viewed":
            views_seen = "yes"
    return {
        "capture": rec["capture"],
        "recorded_at": rec["recorded_at"],
        "occurred_at": rec["occurred_at"],
        "predeclaration": predeclaration(rec, results),
        "after_results_seen": results,
        "after_holdout_seen": views_seen,
    }


def revision_diff(state, parent, child):
    """Diff summary of ``child`` against ``parent`` (any two revisions)."""
    changes = diff_contents(parent["payload"]["content"], child["payload"]["content"])
    classes = sorted({c["class"] for c in changes})
    change = child["payload"].get("change") or {}
    declared = [k for k in change.get("declared_kinds", []) if k != "parameter"]
    adjacent = child["payload"].get("parent_revision_id") == parent["id"]
    facts = revision_state(state, child)
    return {
        "changes": changes,
        "classes": classes,
        "reason": change.get("reason") if adjacent else None,
        "triggering_event_ids": change.get("triggering_event_ids", []) if adjacent else [],
        "trigger_note": change.get("trigger_note") if adjacent else None,
        "affected_trial_ids": change.get("affected_trial_ids", []) if adjacent else [],
        "declared_kinds": change.get("declared_kinds", []) if adjacent else [],
        "declared_kinds_mismatch": bool(adjacent and sorted(declared) != classes),
        "after_results_seen": facts["after_results_seen"],
        "after_holdout_seen": facts["after_holdout_seen"],
    }


def build_diff(journal, from_rev, to_rev, as_of=None):
    view = View(journal, as_of)
    state = view.state
    a = state.get(state.resolve(from_rev, "revision") or "", "revision")
    b = state.get(state.resolve(to_rev, "revision") or "", "revision")
    if a is None or b is None:
        raise Rejected("reference_unresolved", "revision does not resolve")
    out = view.header(DIFF_SCHEMA)
    out["from"] = _revision_head(state, a)
    out["to"] = _revision_head(state, b)
    out["revision_path"] = revision_path(state, a["id"], b["id"])
    out.update(revision_diff(state, a, b))
    clean, _ = redact_report(out)
    return clean


def _revision_head(state, rev):
    facts = revision_state(state, rev)
    return {
        "revision_id": rev["id"],
        "hypothesis_id": rev["payload"]["hypothesis_id"],
        "capture": facts["capture"],
        "recorded_at": facts["recorded_at"],
        "predeclaration": facts["predeclaration"],
    }


# ---------------------------------------------------------------------------
# Snapshot sections
# ---------------------------------------------------------------------------


def _aliases(state, target_id):
    return sorted(
        e["payload"]["alias"]
        for e in state.of_kind("alias")
        if e["payload"]["target_id"] == target_id
    )


def _status_of(state, target_id):
    # A decision ranks where its target was last set: rewording its reason keeps its place.
    ent = state.latest_effective(
        "decision",
        lambda payload: payload.get("target_id"),
        lambda d: d["payload"].get("target_id") == target_id,
    )
    if ent is None:
        return "active"
    return {"paused": "paused", "resumed": "active", "archived": "archived"}[ent["type"]]


def _run_view(state, run):
    p = run["payload"]
    period, _ = run_effective(state, run)
    verified = None
    if p.get("replay_of_run_id"):
        verified = replay_check(state, run)[0]
    return {
        "run_id": run["id"],
        "status": p["status"],
        "replay_of_run_id": p.get("replay_of_run_id"),
        "replay_verified": verified,
        "data_period": period,
        "strategy_version": p.get("strategy_version"),
        "ticket_id": p.get("ticket_id"),
        "sharpe": p.get("sharpe"),
        "metrics": p.get("metrics"),
        "capture": run["capture"],
        "recorded_at": run["recorded_at"],
        "occurred_at": run["occurred_at"],
    }


def _rejection_view(state, rej):
    p = rej["payload"]
    legacy = p["category"] == "legacy_unrecorded"
    return {
        "rejection_id": rej["id"],
        "scope": p["scope"],
        "target_ids": p["target_ids"],
        "category": p["category"],
        "reason": p.get("reason") or ("reason not recorded" if legacy else None),
        "reopen_criteria": p.get("reopen_criteria"),
        "evidence_event_ids": p.get("evidence_event_ids", []),
        "capture": rej["capture"],
        "recorded_at": rej["recorded_at"],
    }


def trial_view(state, trial, chosen, index, include_params=False):
    p = trial["payload"]
    runs = [_run_view(state, r) for r in state.runs_of_trial(trial["id"])]
    scored = [r for r in runs if r["status"] in SCORING]
    rejections = index.get(trial["id"], [])
    if trial["id"] in chosen:
        status = "selected"
    elif rejections:
        status = "rejected"
    elif any(r["status"] == "scored" for r in runs):
        status = "scored"
    elif scored:
        status = "invalid_after_score"
    else:
        status = "unscored"
    out = {
        "trial_id": trial["id"],
        "revision_id": p["revision_id"],
        "origin": p["origin"],
        "params_sha256": params_digest(p["params"]),
        "params_key_count": len(p["params"]),
        "derived_from_trial_id": p.get("derived_from_trial_id"),
        "variation_kind": p.get("variation_kind"),
        "status": status,
        "runs": runs,
        "rejection": _rejection_view(state, rejections[0]) if rejections else None,
        "reopen_criteria": rejections[0]["payload"].get("reopen_criteria") if rejections else None,
        "capture": trial["capture"],
        "recorded_at": trial["recorded_at"],
    }
    if include_params:
        out["params"] = p["params"]
    return out


def _revision_view(state, rev):
    p = rev["payload"]
    facts = revision_state(state, rev)
    parent = state.get(p.get("parent_revision_id") or "", "revision")
    frozen = any(d["payload"].get("revision_id") == rev["id"] for d in state.of_kind("decision"))
    out = {
        "revision_id": rev["id"],
        "parent_revision_id": p.get("parent_revision_id"),
        "objective": p["content"]["objective"],
        "trial_budget": p["content"].get("search", {}).get("trial_budget"),
        "holdout_id": p["content"].get("evaluation_protocol", {}).get("holdout_id"),
        "capture": facts["capture"],
        "recorded_at": facts["recorded_at"],
        "occurred_at": facts["occurred_at"],
        "predeclaration": facts["predeclaration"],
        "corrected": len(rev["versions"]) > 1,
        "frozen": frozen,
        "diff_from_parent": None,
    }
    if parent is not None:
        diff = revision_diff(state, parent, rev)
        diff["changes"] = [{"path": c["path"], "class": c["class"]} for c in diff["changes"]]
        out["diff_from_parent"] = diff
    return out


def _hypothesis_view(state, hyp, chosen, index):
    hid = hyp["id"]
    fam = hyp["payload"]["family_id"]
    trials = [t for t in state.trials_of_family(fam) if state.hypothesis_of_trial(t["id"]) == hid]
    seen = hypothesis_seen(state, hid)
    return {
        "hypothesis_id": hid,
        "family_id": fam,
        "name": hyp["payload"]["name"],
        "aliases": _aliases(state, hid),
        "parent_hypothesis_id": hyp["payload"].get("parent_hypothesis_id"),
        "status": _status_of(state, hid),
        "seen_periods": seen,
        "counts": counts_view(state, trials, fam, with_budget=False),
        "revisions": [
            _revision_view(state, r)
            for r in state.of_kind("revision")
            if r["payload"]["hypothesis_id"] == hid
        ],
        "trials": [trial_view(state, t, chosen, index) for t in trials],
    }


def _family_view(state, fam):
    fid = fam["id"]
    trials = state.trials_of_family(fid)
    scope = family_scope(state, fid)
    seen, unknown = [], False
    for hyp in state.hypotheses_of_family(fid):
        s = hypothesis_seen(state, hyp["id"])
        seen.extend(s["all"])
        unknown = unknown or s["unknown_period"]
    return {
        "family_id": fid,
        "name": fam["payload"]["name"],
        "mechanism": fam["payload"]["mechanism"],
        "aliases": _aliases(state, fid),
        "status": _status_of(state, fid),
        "completeness": {
            "trials": scope["trials_completeness"],
            "holdout_access": scope["holdout_access_completeness"],
            "covers_since": scope["covers_since"],
            "declared": scope["declared"],
            "effective": effective_completeness(state, fid),
        },
        "counts": counts_view(state, trials, fid),
        "holdouts": family_holdouts(state, fid),
        "seen_periods": {"periods": merge_periods(seen), "unknown_period": unknown},
        "hypothesis_ids": [h["id"] for h in state.hypotheses_of_family(fid)],
    }


def _rejection_summary(state, scope_family):
    items = []
    for rej in effective_rejections(state):
        if scope_family and scope_family not in state.families_of(rej["id"]):
            continue
        items.append(_rejection_view(state, rej))
    by_category, legacy = {}, 0
    for item in items:
        if item["category"] == "legacy_unrecorded":
            legacy += len(item["target_ids"])
        else:
            by_category[item["category"]] = by_category.get(item["category"], 0) + len(
                item["target_ids"]
            )
    ordered = {k: by_category[k] for k in sorted(by_category, key=lambda c: (-by_category[c], c))}
    return {"items": items, "by_category": ordered, "legacy_unrecorded": legacy}


def _blockers(state, families):
    out = []
    scope = {fam["family_id"] for fam in families}
    for fam in families:
        fid = fam["family_id"]
        if fam["counts"]["budget"]["exhausted"]:
            b = fam["counts"]["budget"]
            out.append(
                _blocker(
                    "budget_exhausted",
                    "family",
                    fid,
                    "over budget by {}".format(b["over_budget_by"]),
                )
            )
        if fam["completeness"]["effective"] != "complete":
            out.append(
                _blocker(
                    "history_incomplete",
                    "family",
                    fid,
                    "history is {}".format(fam["completeness"]["effective"]),
                )
            )
        for ho in fam["holdouts"]:
            if not ho["access_known"]:
                out.append(
                    _blocker(
                        "holdout_access_unknown",
                        "holdout",
                        ho["holdout_id"],
                        ",".join(ho["access_known_reason"]),
                    )
                )
    for ent in state.of_kind("block"):
        if ent["payload"]["family_id"] not in scope:
            continue
        if not any(u["payload"]["block_id"] == ent["id"] for u in state.of_kind("unblock")):
            out.append(
                _blocker(
                    "family_blocked",
                    "family",
                    ent["id"],
                    ent["payload"]["blocker"],
                    ent["payload"]["family_id"],
                )
            )
    for rej in effective_rejections(state):
        p = rej["payload"]
        if p["scope"] in ("hypothesis", "family") and scope & state.families_of(rej["id"]):
            out.append(_blocker(p["scope"] + "_rejected", p["scope"], rej["id"], p["category"]))
    return out


def _blocker(code, scope, entity_id, detail, family_id=None):
    return {
        "code": code,
        "scope": scope,
        "entity_id": entity_id,
        "detail": detail,
        "family_id": family_id,
    }


# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------


def _finding(code, severity, family_id, entity_id, detail=None, event_ids=None):
    return {
        "code": code,
        "severity": severity,
        "family_id": family_id,
        "entity_id": entity_id,
        "detail": detail,
        "supporting_event_ids": event_ids or [],
    }


def _freeze_findings(state, fam_id):
    out = []
    for dec in state.of_kind("decision"):
        rev_id = dec["payload"].get("revision_id")
        if not rev_id or state.family_of(rev_id) != fam_id:
            continue
        for trial in state.of_kind("trial"):
            if trial["payload"]["revision_id"] == rev_id and trial["seq"] > dec["seq"]:
                out.append(
                    _finding("trial_after_freeze", "warning", fam_id, trial["id"], dec["id"])
                )
    return out


def _correction_findings(state, fam_id):
    """A correction or retraction recorded after a selection that touches its family."""
    sels = [s for s in state.of_kind("selection") if s["payload"]["family_id"] == fam_id]
    if not sels:
        return []
    first_seq = sels[0]["seq"]
    out = []
    for ent in state.ents.values():
        if (
            ent["kind"] not in ("trial", "run", "revision", "holdout")
            or state.family_of(ent["id"]) != fam_id
        ):
            continue
        for ver in ent["versions"]:
            if ver["correction_reason"] is not None and ver["seq"] > first_seq:
                out.append(
                    _finding(
                        "corrected_after_selection",
                        "warning",
                        fam_id,
                        ent["id"],
                        None,
                        [ver["event_id"]],
                    )
                )
    return out


def _selection_findings(state, fam_id):
    out = []
    for sel in state.of_kind("selection"):
        if sel["payload"]["family_id"] != fam_id:
            continue
        trial = state.recorded_reference(sel["versions"][-1], "selected_trial_id", "trial")[
            "payload"
        ]
        if trial.get("variation_kind") in NUISANCE:
            out.append(
                _finding(
                    "selection_on_nuisance_dimension",
                    "warning",
                    fam_id,
                    sel["id"],
                    trial["variation_kind"],
                )
            )
        flagged = unclassified_variations(state, fam_id)
        if flagged and sel["capture"] == "retrospective_import":
            out.append(
                _finding(
                    "unclassified_variation_in_selection",
                    "warning",
                    fam_id,
                    sel["id"],
                    ",".join(flagged[:10]),
                )
            )
    return out


def _run_findings(state, fam_id):
    out = []
    for trial in state.trials_of_family(fam_id):
        for run in state.runs_of_trial(trial["id"]):
            if run["payload"].get("replay_of_run_id"):
                verdict, mismatches = replay_check(state, run)
                if verdict != "identical" and mismatches:
                    out.append(
                        _finding(
                            "replay_mismatch", "warning", fam_id, run["id"], ",".join(mismatches)
                        )
                    )
    return out


def _revision_findings(state, fam_id):
    out = []
    for rev in state.of_kind("revision"):
        if state.family_of(rev["id"]) != fam_id:
            continue
        parent = state.get(rev["payload"].get("parent_revision_id") or "", "revision")
        if parent and revision_diff(state, parent, rev)["declared_kinds_mismatch"]:
            out.append(_finding("declared_kinds_mismatch", "info", fam_id, rev["id"]))
    return out


def _findings(state, families):
    out = []
    for fam in families:
        fid = fam["family_id"]
        for ho in fam["holdouts"]:
            for f in ho["findings"]:
                out.append(_finding(f["code"], f["severity"], fid, f.get("entity_id"), _brief(f)))
        for f in completeness_findings(state, fid):
            out.append(_finding(f["code"], f["severity"], fid, f["entity_id"], f["detail"]))
        out.extend(_run_findings(state, fid))
        out.extend(_freeze_findings(state, fid))
        out.extend(_correction_findings(state, fid))
        out.extend(_selection_findings(state, fid))
        out.extend(_revision_findings(state, fid))
    return out


def _brief(finding):
    if "overlap" in finding:
        spans = ",".join("{}..{}".format(x["start"], x["end"]) for x in finding["overlap"])
        return "{} ({} days)".format(spans, finding["overlap_days"])
    ids = finding.get("evidence_ids") or finding.get("unknown_runs", []) + finding.get(
        "unknown_views", []
    )
    return ",".join(ids) if ids else None


# ---------------------------------------------------------------------------
# Next question
# ---------------------------------------------------------------------------

QUESTIONS = (
    ("integrity", "Repair the torn tail of the log before recording anything else."),
    ("open_question", "Resolve the oldest open question: {detail}"),
    (
        "holdout_access_unknown",
        "Which holdout views are missing or lack a period? Holdout {detail} has unknown access.",
    ),
    (
        "holdout_contamination",
        "Was the holdout {detail} used for redesign or reused across branches? Decide whether it still counts as validation.",
    ),
    (
        "budget_exhausted",
        "The declared trial budget of family {detail} is exhausted. Stop, or record a justified new budget.",
    ),
    (
        "undecided_scored_trials",
        "Which scored variants of family {detail} are selected, and which are rejected with a reason?",
    ),
    ("legacy_unrecorded", "Recover or accept the missing reasons for legacy rejections: {detail}"),
    (
        "history_incomplete",
        "Which trials or holdout views before {detail} are missing from the history?",
    ),
    ("none", "No unresolved question is recorded."),
)


def _first(items):
    return items[0] if items else None


def _in_scope(state, ident, scope):
    """Questions without a family, including their answers, belong in every scope."""
    if scope is None:
        return True
    related = state.families_of(ident)
    if related:
        return not related.isdisjoint(scope)
    return state.ents[ident]["kind"] in ("question", "resolution")


def _open_questions(state, scope):
    done = {r["payload"]["question_id"] for r in state.of_kind("resolution")}
    return [
        q
        for q in state.of_kind("question")
        if q["id"] not in done and _in_scope(state, q["id"], scope)
    ]


def next_question(view, families, findings, blockers):
    state = view.state
    scope = {f["family_id"] for f in families}
    open_q = _open_questions(state, scope)
    contaminated = [
        f
        for f in findings
        if f["code"] in ("holdout_used_for_redesign", "holdout_reused_across_branches")
    ]
    undecided = [f for f in families if _undecided(f["counts"]["undecided_scored_trials"])]
    legacy = [
        r
        for r in effective_rejections(state)
        if r["payload"]["category"] == "legacy_unrecorded" and _in_scope(state, r["id"], scope)
    ]
    candidates = {
        "integrity": "torn_tail" if view.journal.torn else None,
        "open_question": _first([q["id"] for q in open_q]),
        "holdout_access_unknown": _first(
            [b["entity_id"] for b in blockers if b["code"] == "holdout_access_unknown"]
        ),
        "holdout_contamination": _first([f["entity_id"] for f in contaminated]),
        "budget_exhausted": _first(
            [b["entity_id"] for b in blockers if b["code"] == "budget_exhausted"]
        ),
        "undecided_scored_trials": _first([f["family_id"] for f in undecided]),
        "legacy_unrecorded": _first([r["id"] for r in legacy]),
        "history_incomplete": _first(
            [
                f["completeness"]["covers_since"] or "the declared start"
                for f in families
                if f["completeness"]["effective"] != "complete"
            ]
        ),
        "none": "none",
    }
    for code, template in QUESTIONS:
        if candidates[code] is not None:
            return {
                "code": code,
                "text": template.format(detail=candidates[code]),
                "detail": candidates[code],
            }
    return {"code": "none", "text": QUESTIONS[-1][1], "detail": None}


def _undecided(value):
    n = value["observed_lower_bound"] if isinstance(value, dict) else value
    return n > 0


# ---------------------------------------------------------------------------
# Timeline and snapshot
# ---------------------------------------------------------------------------


def _snippet(payload):
    for key in ("name", "category", "status", "purpose", "reason", "blocker", "text", "alias"):
        value = payload.get(key)
        if isinstance(value, str):
            return value[:100]
    return ""


def _backdated(rec) -> bool:
    if rec["occurred_at"] is None:
        return False
    occurred = (
        rec["occurred_at"] if len(rec["occurred_at"]) > 10 else rec["occurred_at"] + "T00:00:00Z"
    )
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    delta = datetime.strptime(rec["recorded_at"], fmt) - datetime.strptime(occurred, fmt)
    return delta.total_seconds() > 24 * 3600


def _event_in_scope(state, ev, rec, family_id):
    if family_id is None:
        return True
    if not _in_scope(state, rec["entity"], {family_id}):
        return False
    # A correction may broaden a question's scope. Keep the earlier targeted
    # text and correction reasons within the scope of their original target.
    if rec["superseded_by"] and ev["type"] in ("question_opened", "question_resolved"):
        target = ev["payload"].get("target_id") or ev["payload"].get("question_id")
        related = state.families_of(target)
        return not related or family_id in related
    return True


def _timeline(view, family_id):
    state = view.state
    out = []
    for ev in view.events[: view.last_seq]:
        rec = state.events[ev["event_id"]]
        entity = rec["entity"]
        if not _event_in_scope(state, ev, rec, family_id):
            continue
        out.append(
            {
                "seq": ev["seq"],
                "event_id": ev["event_id"],
                "recorded_at": ev["recorded_at"],
                "occurred_at": ev["occurred_at"],
                "capture": ev["capture"],
                "type": ev["type"],
                "entity_id": entity,
                "summary": _snippet(ev["payload"]),
                "flags": {
                    "retrospective": ev["capture"] == "retrospective_import",
                    "backdated": _backdated(ev),
                    "corrected": ev["supersedes"] is not None,
                    "superseded": rec["superseded_by"] is not None,
                },
            }
        )
    return out


def _corrections(view, family_id):
    state = view.state
    out = []
    for ev in view.events[: view.last_seq]:
        if ev["supersedes"] is None:
            continue
        rec = state.events[ev["event_id"]]
        if not _event_in_scope(state, ev, rec, family_id):
            continue
        out.append(
            {
                "event_id": ev["event_id"],
                "seq": ev["seq"],
                "type": ev["type"],
                "supersedes": ev["supersedes"],
                "entity_id": rec["entity"],
                "reason": ev["correction_reason"],
                "recorded_at": ev["recorded_at"],
            }
        )
    return out


def build_snapshot(journal, as_of=None, family=None):
    """The ``strategy_research_journal_snapshot`` 1.0 view, redacted."""
    view = View(journal, as_of)
    state = view.state
    fam_id = None
    if family is not None:
        fam_id = state.resolve(family, "family")
        if fam_id is None:
            raise Rejected("reference_unresolved", "family does not resolve")
    fams = [f for f in state.of_kind("family") if fam_id in (None, f["id"])]
    families = [_family_view(state, f) for f in fams]
    chosen = {s["payload"]["selected_trial_id"] for s in state.of_kind("selection")}
    index = rejection_index(state)
    hypotheses = [
        _hypothesis_view(state, h, chosen, index)
        for h in state.of_kind("hypothesis")
        if fam_id in (None, h["payload"]["family_id"])
    ]
    blockers = _blockers(state, families)
    findings = _findings(state, families)
    out = view.header(SNAPSHOT_SCHEMA)
    out["title"] = (state.journal or {}).get("title")
    out["excluded_later_records"] = view.excluded_later
    out["integrity"] = {
        "status": "torn_tail" if view.journal.torn else "ok",
        "torn_lines_excluded": (view.journal.torn or {}).get("incomplete_batch_lines", 0),
        "torn_fragment_bytes": (view.journal.torn or {}).get("fragment_bytes", 0),
    }
    out["families"] = families
    out["hypotheses"] = hypotheses
    out["timeline"] = _timeline(view, fam_id)
    out["corrections"] = _corrections(view, fam_id)
    out["rejection_summary"] = _rejection_summary(state, fam_id)
    out["plan_contradictions"] = []
    out["plan_differences"] = []
    out["blockers"] = blockers
    out["findings"] = findings
    out["next_question"] = next_question(view, families, findings, blockers)
    clean, _ = redact_report(out)
    return clean


def snapshot_json_bytes(snapshot) -> bytes:
    return pretty_bytes(snapshot)


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------


def _context_matches(state, trial, data_period, data_fingerprint):
    p = variation_payload(state, trial)  # a period fixed by the first scored run counts
    if data_period is not None and p.get("data_period") != data_period:
        return False
    return not (
        data_fingerprint is not None
        and (p.get("data_fingerprint") or {}).get("value") != data_fingerprint
    )


def _tried(view, params, family, data_period, data_fingerprint):
    state = view.state
    digest = params_digest(params)
    chosen = {s["payload"]["selected_trial_id"] for s in state.of_kind("selection")}
    index = rejection_index(state)
    exact, other = [], []
    for trial in state.of_kind("trial"):
        if params_digest(trial["payload"]["params"]) != digest:
            continue
        if family and state.family_of_trial(trial["id"]) != family:
            continue
        tv = trial_view(state, trial, chosen, index)
        row = {
            "trial_id": tv["trial_id"],
            "family_id": state.family_of_trial(trial["id"]),
            "hypothesis_id": state.hypothesis_of_trial(trial["id"]),
            "status": tv["status"],
            "rejection_category": (tv["rejection"] or {}).get("category"),
            "seed": trial["payload"].get("seed"),
        }
        matched = _context_matches(state, trial, data_period, data_fingerprint)
        (exact if matched else other).append(row)
    return {
        "params_sha256": digest,
        "matches": {"exact": exact, "same_params_other_context": other},
    }


def run_query(
    journal,
    *,
    family=None,
    hypothesis=None,
    trial=None,
    tried_params=None,
    data_period=None,
    data_fingerprint=None,
    rejected=False,
    category=None,
    open_questions=False,
    as_of=None,
    include_params=False,
):
    """Answer one query. Exactly one of the query modes must be requested."""
    view = View(journal, as_of)
    state = view.state
    out = view.header(QUERY_SCHEMA)
    fam_scope = state.resolve(family, "family") if family else None
    if family and fam_scope is None:
        raise Rejected("reference_unresolved", "family does not resolve")
    raw_params = None
    if tried_params is not None:
        out["query"] = "tried_params"
        out.update(_tried(view, tried_params, fam_scope, data_period, data_fingerprint))
    elif rejected:
        out["query"] = "rejected"
        items = _rejection_summary(state, fam_scope)["items"]
        out["rejected"] = [
            r
            for r in items
            if r["category"] != "legacy_unrecorded" and category in (None, r["category"])
        ]
        out["legacy_unrecorded"] = [r for r in items if r["category"] == "legacy_unrecorded"]
    elif open_questions:
        out["query"] = "open_questions"
        scope = {fam_scope} if fam_scope is not None else None
        out["open_questions"] = [
            {
                "question_id": q["id"],
                "text": q["payload"]["text"],
                "target_id": q["payload"].get("target_id"),
                "recorded_at": q["recorded_at"],
            }
            for q in _open_questions(state, scope)
        ]
    elif trial:
        out["query"] = "trial"
        if fam_scope and state.get(trial, "trial") and state.family_of_trial(trial) != fam_scope:
            raise Rejected("family_mismatch", "trial belongs to another family")
        out.update(_trial_query(view, trial, include_params))
        # Look the trial up by the ID the caller gave, before display redaction rewrites it.
        raw_params = state.ents[trial]["payload"]["params"]
    elif hypothesis:
        out["query"] = "hypothesis"
        hid = state.resolve(hypothesis, "hypothesis")
        if fam_scope and hid and state.family_of_hypothesis(hid) != fam_scope:
            raise Rejected("family_mismatch", "hypothesis belongs to another family")
        out.update(_hypothesis_query(view, hypothesis))
    elif family:
        out["query"] = "family"
        out.update(_family_query(view, fam_scope))
    else:
        raise Rejected("query_missing", "choose one query mode")
    clean, _ = redact_report(out)
    if include_params and "trial" in clean and trial:
        clean["trial"]["params"] = redact_values(raw_params)
    return clean


def _family_query(view, fam_id):
    state = view.state
    fam = _family_view(state, state.ents[fam_id])
    blockers = _blockers(state, [fam])
    return {"family": fam, "blockers": blockers, "findings": _findings(state, [fam])}


def _hypothesis_query(view, name):
    state = view.state
    hid = state.resolve(name, "hypothesis")
    if hid is None:
        raise Rejected("reference_unresolved", "hypothesis does not resolve")
    chosen = {s["payload"]["selected_trial_id"] for s in state.of_kind("selection")}
    return {"hypothesis": _hypothesis_view(state, state.ents[hid], chosen, rejection_index(state))}


def _trial_query(view, tid, include_params):
    state = view.state
    ent = state.get(tid, "trial")
    if ent is None:
        raise Rejected("reference_unresolved", "trial does not resolve")
    chosen = {s["payload"]["selected_trial_id"] for s in state.of_kind("selection")}
    tv = trial_view(state, ent, chosen, rejection_index(state))
    tv["inherited_seen_periods"] = hypothesis_seen(state, state.hypothesis_of_trial(tid))
    return {"trial": tv}
