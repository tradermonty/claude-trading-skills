"""Transparent counts and predeclaration states (never statistically independent trials).

The journal never estimates effective trials and never picks a winner. A count carries
its own completeness: when history is not complete, every count is reported as an
observed lower bound with an unknown total.
"""

from __future__ import annotations

from journal_io import when_key
from journal_state import params_digest

SCORING = ("scored", "invalid_after_score")
VARIATION_KEYS = ("seed", "data_fingerprint", "rule_fingerprint", "data_period")
INDEPENDENCE_NOTE = "Raw counts are not statistically independent trials."


# ---------------------------------------------------------------------------
# Rejections
# ---------------------------------------------------------------------------


def effective_rejections(state):
    """Effective rejection entities: not retracted and not reopened."""
    reopened = {e["payload"]["rejection_id"] for e in state.of_kind("reopen")}
    return [r for r in state.of_kind("rejection") if r["id"] not in reopened]


def hypothesis_chain(state, hyp_id):
    """The hypothesis and its parent links upward (lineage only, visited set)."""
    out, seen, cur = [], set(), hyp_id
    while cur and cur not in seen:
        seen.add(cur)
        hyp = state.get(cur, "hypothesis")
        if hyp is None:
            break
        out.append(cur)
        cur = hyp["payload"].get("parent_hypothesis_id")
    return out


def rejection_index(state):
    """trial_id -> list of effective rejection entities that cover it (any scope)."""
    index = {}
    rejections = effective_rejections(state)
    if not rejections:
        return index
    for trial in state.of_kind("trial"):
        tid = trial["id"]
        chain = set(hypothesis_chain(state, state.hypothesis_of_trial(tid)))
        fam = state.family_of_trial(tid)
        for rej in rejections:
            p = rej["payload"]
            targets = set(p["target_ids"])
            hit = (
                (p["scope"] == "variant" and tid in targets)
                or (p["scope"] == "hypothesis" and chain & targets)
                or (p["scope"] == "family" and fam in targets)
            )
            if hit:
                index.setdefault(tid, []).append(rej)
    return index


# ---------------------------------------------------------------------------
# Runs and replays
# ---------------------------------------------------------------------------


def run_effective(state, run):
    """Effective data_period and data_fingerprint of a run (retrospective nulls inherit)."""
    p = run["payload"]
    trial = state.ents[p["trial_id"]]["payload"]
    period = p.get("data_period") if p.get("data_period") is not None else trial.get("data_period")
    fingerprint = (
        p.get("data_fingerprint")
        if p.get("data_fingerprint") is not None
        else trial.get("data_fingerprint")
    )
    return period, fingerprint


def replay_check(state, run):
    """Return ('identical' | 'not_verified', mismatched fields) for a replay run."""
    base = state.get(run["payload"]["replay_of_run_id"], "run")
    if base is None:
        return "not_verified", ["base_run_missing"]
    a, b = base["payload"], run["payload"]
    pa, fa = run_effective(state, base)
    pb, fb = run_effective(state, run)
    mismatches = []
    if pa != pb:
        mismatches.append("data_period")
    if fa != fb:
        mismatches.append("data_fingerprint")
    if a.get("code_fingerprint") != b.get("code_fingerprint"):
        mismatches.append("code_fingerprint")
    if a.get("metrics") != b.get("metrics"):
        mismatches.append("metrics")
    if a.get("sharpe") != b.get("sharpe"):
        mismatches.append("sharpe")
    if a["status"] != b["status"]:
        mismatches.append("status")
    verifiable = all(x is not None for x in (pa, pb, fa, fb)) and all(
        x.get("code_fingerprint") is not None for x in (a, b)
    )
    if mismatches or not verifiable:
        return "not_verified", mismatches
    return "identical", []


# ---------------------------------------------------------------------------
# Completeness and budget
# ---------------------------------------------------------------------------


def scope_deciding(payload):
    """Fields that decide which scope wins and where a complete scope's coverage starts."""
    return (
        payload["family_id"],
        payload["trials_completeness"],
        payload["holdout_access_completeness"],
        payload["covers_since"],
    )


def estimate_deciding(payload):
    """Fields that decide the reported estimate (every field but the estimate's own ID)."""
    return (
        payload["family_id"],
        payload["value"],
        payload["method"],
        payload.get("base_trial_count"),
    )


def family_scope(state, fam_id):
    """Latest effective history_scope_declared for a family, or an unknown default.

    ``event_id``, ``recorded_at``, ``seq`` and ``batch`` are those of the version that last
    set the scope's deciding value, so a note-only correction does not move the boundary
    the completeness check uses.
    """
    best = state.latest_effective(
        "scope", scope_deciding, lambda ent: ent["payload"]["family_id"] == fam_id
    )
    if best is None:
        return {
            "trials_completeness": "unknown",
            "holdout_access_completeness": "unknown",
            "covers_since": None,
            "declared": False,
            "event_id": None,
        }
    p = best["payload"]
    version = state.ranking_version(best, scope_deciding)
    return {
        "trials_completeness": p["trials_completeness"],
        "holdout_access_completeness": p["holdout_access_completeness"],
        "covers_since": p["covers_since"],
        "declared": True,
        "event_id": version["event_id"],
        "recorded_at": version["recorded_at"],
        "seq": version["seq"],
        "batch": version.get("batch"),
    }


def completeness_findings(state, fam_id):
    """A retrospective run inside a 'complete' declaration downgrades it to partial."""
    scope = family_scope(state, fam_id)
    if scope["trials_completeness"] != "complete":
        return []
    out = []
    for trial in state.trials_of_family(fam_id):
        for run in state.runs_of_trial(trial["id"]):
            if run["capture"] != "retrospective_import":
                continue
            # A declaration covers prior records and its entire atomic import, in either order.
            if run["seq"] <= scope["seq"]:
                continue
            if run["batch"] is not None and run["batch"] == scope["batch"]:
                continue
            occ = run["occurred_at"]
            if occ is None or occ[:10] >= scope["covers_since"]:
                out.append(
                    {
                        "code": "completeness_contradicted",
                        "severity": "warning",
                        "entity_id": run["id"],
                        "detail": "retrospective run inside a history declared complete",
                    }
                )
    return out


def effective_completeness(state, fam_id):
    scope = family_scope(state, fam_id)
    value = scope["trials_completeness"]
    if value == "complete" and completeness_findings(state, fam_id):
        return "partial"
    return value


def budget_view(state, fam_id, scored_count, complete):
    def declares_budget(rev):
        if state.family_of_hypothesis(rev["payload"]["hypothesis_id"]) != fam_id:
            return False
        return rev["payload"]["content"].get("search", {}).get("trial_budget") is not None

    def deciding(payload):
        # The budget and the family it applies to; other revision content does not rank.
        return (
            payload["content"].get("search", {}).get("trial_budget"),
            state.family_of_hypothesis(payload["hypothesis_id"]),
        )

    best = state.latest_effective("revision", deciding, declares_budget)
    declared = source = None
    if best is not None:
        declared = best["payload"]["content"]["search"]["trial_budget"]
        source = best["id"]
    if declared is None:
        return {
            "declared": None,
            "used": wrap(scored_count, complete),
            "remaining": None,
            "over_budget_by": None,
            "exhausted": None,
            "source": None,
        }
    over = max(0, scored_count - declared)
    remaining = max(0, declared - scored_count)
    return {
        "declared": declared,
        "used": wrap(scored_count, complete),
        "remaining": remaining if complete else None,
        "remaining_reason": None if complete else "history_incomplete",
        "over_budget_by": over,
        "exhausted": scored_count >= declared,
        "source": source,
    }


def wrap(value, complete):
    """A bare number only when history is complete; otherwise a lower bound."""
    if complete:
        return value
    return {"observed_lower_bound": value, "total": "unknown"}


# ---------------------------------------------------------------------------
# Counts
# ---------------------------------------------------------------------------


def _classify_trials(state, trials, index):
    scored, valid = [], []
    for trial in trials:
        runs = [r for r in state.runs_of_trial(trial["id"]) if r["payload"]["status"] in SCORING]
        if not runs:
            continue
        scored.append(trial)
        only_invalid = all(r["payload"]["status"] == "invalid_after_score" for r in runs)
        data_bad = any(
            r["payload"]["category"] == "invalid_data" for r in index.get(trial["id"], ())
        )
        if not only_invalid and not data_bad:
            valid.append(trial)
    return scored, valid


def _run_counts(state, trials):
    attempted = failed = exact = unverified = 0
    for trial in trials:
        for run in state.runs_of_trial(trial["id"]):
            attempted += 1
            status = run["payload"]["status"]
            if status == "failed_pre_score":
                failed += 1
            if run["payload"].get("replay_of_run_id"):
                if replay_check(state, run)[0] == "identical":
                    exact += 1
                else:
                    unverified += 1
    return attempted, failed, exact, unverified


def selected_trials(state, fam_id=None):
    out = []
    for sel in state.of_kind("selection"):
        if fam_id is None or sel["payload"]["family_id"] == fam_id:
            out.append(sel["payload"]["selected_trial_id"])
    return out


def counts_view(state, trials, fam_id, with_budget=True):
    """Counts for a set of trials (a family or one hypothesis), as-of the state."""
    complete = effective_completeness(state, fam_id) == "complete"
    index = rejection_index(state)
    scored, valid = _classify_trials(state, trials, index)
    attempted, failed, exact, unverified = _run_counts(state, trials)
    chosen = set(selected_trials(state, fam_id))
    discarded = [
        t for t in trials if any(r["payload"]["scope"] == "variant" for r in index.get(t["id"], ()))
    ]
    undecided = [t for t in scored if t["id"] not in chosen and t["id"] not in index]
    by_origin = {}
    for trial in scored:
        origin = trial["payload"]["origin"]
        by_origin[origin] = by_origin.get(origin, 0) + 1
    out = {
        "history_completeness": effective_completeness(state, fam_id),
        "attempted_runs": wrap(attempted, complete),
        "failed_attempts": wrap(failed, complete),
        "scored_trials": wrap(len(scored), complete),
        "valid_scored_trials": wrap(len(valid), complete),
        "exact_replays": wrap(exact, complete),
        "unverified_reruns": wrap(unverified, complete),
        "discarded_variants": wrap(len(discarded), complete),
        "undecided_scored_trials": wrap(len(undecided), complete),
        "selected": sorted(t for t in chosen if any(t == x["id"] for x in trials)),
        "by_origin": {k: wrap(by_origin[k], complete) for k in sorted(by_origin)},
        "independence_note": INDEPENDENCE_NOTE,
        "effective_trials_estimate": latest_estimate(state, fam_id),
    }
    if with_budget:
        out["budget"] = budget_view(state, fam_id, len(scored), complete)
    return out


def latest_estimate(state, fam_id):
    best = state.latest_effective(
        "estimate", estimate_deciding, lambda ent: ent["payload"]["family_id"] == fam_id
    )
    if best is None:
        return None
    p = best["payload"]
    return {
        "value": p["value"],
        "method": p["method"],
        "base_trial_count": p.get("base_trial_count"),
    }


# ---------------------------------------------------------------------------
# Variation classification backstop (selection)
# ---------------------------------------------------------------------------


def first_scored_value(state, trial_id, key, before_seq=None):
    """The ``key`` (a period or fingerprint) of the trial's first scored run that names one.

    ``before_seq`` limits the search to runs recorded earlier, for judging a correction at
    the position of the event it replaces.
    """
    for run in state.runs_of_trial(trial_id):
        if before_seq is not None and run["seq"] >= before_seq:
            continue
        value = run["payload"].get(key)
        if run["payload"]["status"] in SCORING and value is not None:
            return value
    return None


def effective_trial_value(state, trial, key, before_seq=None):
    """One shared rule: a value unset at registration is fixed by the first scored run."""
    value = trial["payload"].get(key)
    if value is None:
        value = first_scored_value(state, trial["id"], key, before_seq)
    return value


UNKNOWN = object()  # an open period or fingerprint of a trial that has no scored run yet


def variation_payload(state, trial, unscored_open=None, before_seq=None):
    """The trial payload with its effective data period and fingerprint filled in.

    A value that is still open on a trial without a scored run becomes ``unscored_open``.
    With ``before_seq`` only runs recorded earlier count, so a later run cannot rewrite what
    a selection saw.
    """
    p = dict(trial["payload"])
    scored = any(
        r["payload"]["status"] in SCORING and (before_seq is None or r["seq"] < before_seq)
        for r in state.runs_of_trial(trial["id"])
    )
    for key in ("data_period", "data_fingerprint"):
        p[key] = effective_trial_value(state, trial, key, before_seq)
        if p[key] is None and not scored:
            p[key] = unscored_open
    return p


def _varies(a, b):
    """Do two effective payloads differ in a variation key? An unknown value never differs."""
    for key in VARIATION_KEYS:
        x, y = a.get(key), b.get(key)
        if x is UNKNOWN or y is UNKNOWN:
            continue
        if x != y:
            return True
    return False


def unclassified_variations(state, fam_id, before_seq=None):
    """Trials sharing params with an earlier trial but differing in seed, data, rule or period.

    ``before_seq`` limits the check to trials registered before that record, for judging a
    selection against the trials it could see. An open period on an unscored trial is
    unknown, not a difference.
    """
    groups = {}
    flagged = []
    for trial in state.trials_of_family(fam_id):
        if before_seq is not None and trial["seq"] >= before_seq:
            continue
        p = variation_payload(state, trial, UNKNOWN, before_seq)
        digest = params_digest(p["params"])
        earlier = groups.setdefault(digest, [])  # effective payloads, in registration order
        if not p.get("variation_kind") and any(_varies(p, e) for e in earlier):
            flagged.append(trial["id"])
        earlier.append(p)
    return flagged


# ---------------------------------------------------------------------------
# Predeclaration (tri-state)
# ---------------------------------------------------------------------------


def seen_state(rec, results):
    """Were ``results`` (list of (seq, occurred_at)) known before ``rec``?

    Returns ``yes``, ``no`` or ``unknown``. A contemporaneous record is compared on
    ``seq``. A retrospective record uses ``occurred_at`` and is never proven.
    """
    if not results:
        return "no"
    if rec["capture"] == "contemporaneous":
        return "yes" if any(r[0] < rec["seq"] for r in results) else "no"
    occ = rec["occurred_at"]
    if occ is None:
        return "unknown"
    unsure = False
    for _, when in results:
        if when is None:
            unsure = True
        elif when_key(when) < when_key(occ):
            return "yes"
        elif when_key(when) == when_key(occ):
            unsure = True
    return "unknown" if unsure else "no"


def family_results(state, fam_id):
    """Historical (seq, occurred_at) of scored versions, independent of effective counts.

    Keep exposure after retraction, status correction or a move out of the family.
    A first score supplied by a correction starts at that correction's own sequence.
    """
    out = []
    for trial_id, run_ids in state.trial_runs.items():
        if not any(
            fam_id in state.families_ever_of_hypothesis(hid)
            for hid in state.hypotheses_ever_of_trial(trial_id)
        ):
            continue
        for run_id in run_ids:
            for version in state.ents[run_id]["versions"]:
                if not version["retraction"] and version["payload"]["status"] in SCORING:
                    out.append((version["seq"], version["occurred_at"]))
    return out


def predeclaration(rec, seen):
    """Label a declaration. ``seen`` is the ``seen_state`` result against family results."""
    if rec["capture"] == "contemporaneous":
        return "after_results" if seen == "yes" else "before_results"
    if rec["occurred_at"] is None or seen == "unknown":
        return "unknown"
    return "claimed_after_results" if seen == "yes" else "claimed_before_results"
