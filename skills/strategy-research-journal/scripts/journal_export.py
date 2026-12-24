"""strategy_trial_ledger 1.0 export for trading-strategy-auditor check A6 (issue #1077).

A pure function of a verified prefix of the log. It maps what the journal recorded and
refuses, rather than guesses, whatever the auditor contract needs and the journal lacks:
the Sharpe unit, the single selected trial and the holdout to report. Nothing here
estimates effective trials or judges significance.
"""

from __future__ import annotations

import hashlib
import json
import re

from journal_counts import (
    SCORING,
    effective_completeness,
    estimate_deciding,
    family_scope,
    hypothesis_chain,
    latest_estimate,
    rejection_index,
    replay_check,
)
from journal_holdout import family_holdouts, lineage_families
from journal_io import Rejected, StoreError
from journal_model import RUN_ID_RE
from journal_redact import MARKER, is_sensitive_key, redact, redact_report
from journal_state import fold, params_digest
from journal_views import View

LEDGER_SCHEMA = "strategy_trial_ledger"
LEDGER_VERSION = "1.0"
MAX_ITEMS = 5000  # the auditor's trial list cap
MAX_TEXT = 200  # the auditor's text cap for strategy_version
MAX_BYTES = 16 * 1024 * 1024  # the auditor's artifact size cap
NO_SCORED_RUN = "no scored run recorded"
WITHHELD = "Sharpe withheld: the scored result is invalid or an unverified replay"
NO_SHARPE = "no Sharpe recorded"
REUSE_CODES = frozenset(
    {
        "holdout_overlaps_seen_period",
        "holdout_contained_in_seen_period",
        "holdout_reused_across_branches",
        "holdout_used_for_redesign",
        "holdout_viewed_repeatedly",
    }
)

# Patterns the journal redactor misses: short broker-style account IDs and credential
# assignments whose name only contains the keyword (client_secret=...).
_SHORT_ACCOUNT = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{1,2}-?\d{7,}(?![0-9])")
_NAMED_SECRET = re.compile(
    r"(?i)\w*(?:secret|token|password|passwd|api[_-]?key|access[_-]?key)\w*\s*[:=]\s*\S+"
)
_ID_KEY = re.compile(r"(?i)account|acct|iban|(?:^|[^a-z])ids?$|[a-z]ids?$|number")


def _scrub(text):
    out = redact(text)[0]
    out = _NAMED_SECRET.sub(MARKER, out)
    return _SHORT_ACCOUNT.sub(MARKER, out)


def _clean(text, cap=None):
    """Redact free text that leaves the journal, within the auditor's text cap."""
    out = _scrub(text)
    return out[:cap] if cap else out


def _clean_params(obj, masked=False):
    """Values under credential or ID-like keys are masked whole; other strings are scrubbed."""
    if isinstance(obj, dict):
        return {
            _scrub(str(k)): _clean_params(
                v, masked or is_sensitive_key(k) or bool(_ID_KEY.search(str(k)))
            )
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_clean_params(v, masked) for v in obj]
    if masked and obj is not None and not isinstance(obj, bool):
        return MARKER
    return _scrub(obj) if isinstance(obj, str) else obj


def _check_labels(run_id, strategy_version):
    if not isinstance(run_id, str) or not RUN_ID_RE.fullmatch(run_id):
        raise Rejected("input_invalid", "--run-id must match [A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
    if not isinstance(strategy_version, str) or not 0 < len(strategy_version) <= MAX_TEXT:
        raise Rejected("input_invalid", "--strategy-version must be 1-200 characters")
    for name, value in (("--run-id", run_id), ("--strategy-version", strategy_version)):
        if _scrub(value) != value:
            raise Rejected("input_invalid", f"{name} looks like an account ID or a credential")


def _family_id(state, family):
    if family is not None:
        fam_id = state.resolve(family, "family")
        if fam_id is None:
            raise Rejected("reference_unresolved", "family does not resolve")
        return fam_id
    families = state.of_kind("family")
    if len(families) != 1:
        raise Rejected(
            "family_required",
            f"the journal has {len(families)} families; name one with --family",
        )
    return families[0]["id"]


def _latest_seq(ent):
    return ent["versions"][-1]["seq"]


def _selection(state, fam_id, selection_id):
    chosen = [
        s
        for s in state.of_kind("selection")
        if s["payload"]["family_id"] == fam_id and selection_id in (None, s["id"])
    ]
    trials = {s["payload"]["selected_trial_id"] for s in chosen}
    if not chosen:
        raise Rejected("selection_required", "no effective selection_made for the family")
    if len(trials) != 1:
        raise Rejected(
            "selection_ambiguous",
            f"the family has {len(trials)} selected trials; the ledger needs exactly one, "
            "pick a selection with --selection-id",
        )
    return max(chosen, key=_latest_seq)


def _protocol_holdout(state, trial):
    rev = state.ents.get(trial["payload"]["revision_id"])
    content = (rev or {}).get("payload", {}).get("content") or {}
    return (content.get("evaluation_protocol") or {}).get("holdout_id")


def _holdout(state, fam_id, holdout_id, protocol_id, hypothesis_id, warnings):
    """The holdout of the selected trial's own protocol and hypothesis, never another one."""
    if protocol_id is not None:
        if holdout_id is not None and holdout_id != protocol_id:
            raise Rejected(
                "holdout_mismatch",
                "--holdout-id differs from the holdout in the selected trial's evaluation protocol",
            )
        holdout_id = protocol_id
    reports = [h for h in family_holdouts(state, fam_id) if h["role"] == "holdout"]
    if holdout_id is not None:
        reports = [h for h in reports if h["holdout_id"] == holdout_id]
        if not reports:
            raise Rejected("reference_unresolved", "holdout does not resolve in the family")
    elif len(reports) != 1:
        raise Rejected(
            "holdout_required",
            f"the family has {len(reports)} holdouts with role holdout; name one with --holdout-id",
        )
    rep = reports[0]
    owner = rep["hypothesis_id"]
    if owner is not None and owner not in hypothesis_chain(state, hypothesis_id):
        raise Rejected("holdout_mismatch", "the holdout belongs to another hypothesis")
    # A single plain view is the intended use; only more views or a reuse finding is reuse.
    reused = rep["access_count_journal"] > 1 or any(
        f["code"] in REUSE_CODES for f in rep["findings"]
    )
    if not rep["access_known"]:
        reused = True
        warnings.append(
            "holdout access is not fully known ({}); exported as reused because the auditor "
            "contract has no unknown and freshness cannot be shown".format(
                ",".join(rep["access_known_reason"])
            )
        )
    return {
        "period": rep["period"],
        "access_count": rep["access_count_journal"],
        "reused": reused,
    }


def _sharpe_value(run):
    sharpe = run["payload"].get("sharpe")
    return None if sharpe is None else sharpe["value"]


def _selected_run(state, trial, run_id, withheld_data):
    runs = [r for r in state.runs_of_trial(trial["id"]) if r["payload"]["status"] in SCORING]
    for run in runs:
        if run["id"] != run_id:
            continue
        if run["payload"]["status"] != "scored" or withheld_data:
            raise Rejected("selection_unscored", "the selected run is invalid or its data is")
        if run["payload"].get("replay_of_run_id") and replay_check(state, run)[0] != "identical":
            raise Rejected(
                "selection_unverified_replay", "the selected run is an unverified replay"
            )
        return run
    raise Rejected("selection_unscored", "the selected run is not an effective scored run")


def _other_run(state, trial, withheld_data, warnings):
    """The run that supplies a non-selected trial's Sharpe, or None to withhold it."""
    runs = [r for r in state.runs_of_trial(trial["id"]) if r["payload"]["status"] == "scored"]
    if withheld_data:
        return None
    originals = [r for r in runs if not r["payload"].get("replay_of_run_id")]
    # A replay only stands in when it is verified identical.
    pool = originals or [r for r in runs if replay_check(state, r)[0] == "identical"]
    if not pool:
        return None
    if len({_sharpe_value(r) for r in pool}) > 1:
        warnings.append(
            "trial {} has scored runs with different Sharpe values; the latest is used".format(
                trial["id"]
            )
        )
    return max(pool, key=_latest_seq)


def _discarded(index, trial_id, selected):
    if selected:
        return None
    rejections = index.get(trial_id, [])
    if not rejections:
        return None
    p = max(rejections, key=_latest_seq)["payload"]
    reason = p.get("reason")
    return _clean(p["category"] + (": " + reason if reason else ""))


def _units(sharpes):
    """(unit, periods_per_year) shared by every trial that has a Sharpe, else a refusal."""
    if not sharpes:
        raise Rejected(
            "sharpe_unit_unknown", "no scored trial carries a sharpe, so the unit is unknown"
        )
    units = {s["unit"] for s in sharpes}
    if len(units) != 1:
        raise Rejected("sharpe_unit_mixed", "trials record more than one sharpe unit")
    unit = units.pop()
    known = {s["periods_per_year"] for s in sharpes} - {None}
    if len(known) > 1:
        raise Rejected("sharpe_unit_mixed", "trials record more than one periods_per_year")
    return unit, (known.pop() if known else None)


def _fingerprint(state, fam_id):
    """Digest of the family's trials and their original scored results."""
    items = []
    for trial in state.trials_of_family(fam_id):
        runs = sorted(
            (r["id"], r["payload"]["status"], _sharpe_value(r))
            for r in state.runs_of_trial(trial["id"])
            if r["payload"]["status"] in SCORING and not r["payload"].get("replay_of_run_id")
        )
        if runs:
            items.append((trial["id"], runs))
    blob = json.dumps(sorted(items, key=str), sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _estimate(journal, state, fam_id, scored_count, row_count, warnings):
    """The family's estimate when it still describes this trial set, else None."""
    estimate = latest_estimate(state, fam_id)
    if estimate is None:
        return None
    ent = state.latest_effective(
        "estimate", estimate_deciding, lambda e: e["payload"]["family_id"] == fam_id
    )
    seq = state.ranking_version(ent, estimate_deciding)["seq"]
    stale = estimate["base_trial_count"] not in (None, scored_count) or (
        _fingerprint(fold(journal.events, seq), fam_id) != _fingerprint(state, fam_id)
    )
    if stale:
        warnings.append(
            "the effective_trials estimate was made over another set of trials or scores than "
            f"the {row_count} exported; it is left out because it no longer describes this ledger"
        )
        return None
    if not 2 <= estimate["value"] <= row_count:
        warnings.append(
            "effective_trials estimate {} is outside 2..{} (the exported trial count); the "
            "auditor will not test the Deflated Sharpe".format(estimate["value"], row_count)
        )
    return estimate


def _completeness(journal, view, state, fam_id, trials, warnings):
    completeness = effective_completeness(state, fam_id)
    if completeness != "complete":
        return completeness
    reasons = []
    others = sorted(lineage_families(state, fam_id) - {fam_id})
    if others:
        reasons.append("the hypothesis lineage spans other families ({})".format(", ".join(others)))
    since = family_scope(state, fam_id)["covers_since"]
    if since and any((t["occurred_at"] or "9999")[:10] < since for t in trials):
        reasons.append("trials predate the declared covers_since " + since)
    later = [
        e
        for e in journal.events[view.last_seq :]
        if e["type"] in ("trial_registered", "run_recorded")
        and e["capture"] == "retrospective_import"
        and (e["occurred_at"] is None or e["occurred_at"][:10] <= view.as_of[:10])
    ]
    if later:
        reasons.append(f"{len(later)} trial or run record(s) were back-filled after --as-of")
    if not reasons:
        return completeness
    warnings.append("exported as partial: " + "; ".join(reasons))
    return "partial"


def build_trial_ledger(
    journal,
    *,
    run_id,
    strategy_version,
    family=None,
    holdout_id=None,
    selection_id=None,
    as_of=None,
    include_params=False,
):
    """Return ``(ledger, info)``; raise ``Rejected`` when the contract cannot be met."""
    if journal.torn:
        raise StoreError("torn_tail", "log has a torn tail; run repair --truncate-torn-tail")
    _check_labels(run_id, strategy_version)
    view = View(journal, as_of)
    state = view.state
    fam_id = _family_id(state, family)
    selection = _selection(state, fam_id, selection_id)
    sel_trial = selection["payload"]["selected_trial_id"]
    sel_ent = state.get(sel_trial, "trial")
    if sel_ent is None or state.family_of_trial(sel_trial) != fam_id:
        raise Rejected("selection_unscored", "the selected trial is not a trial of the family")
    warnings = []
    holdout = _holdout(
        state,
        fam_id,
        holdout_id,
        _protocol_holdout(state, sel_ent),
        selection["payload"]["hypothesis_id"],
        warnings,
    )

    index = rejection_index(state)
    rows, kept, sharpes, withheld_n, scored_count, never_run = [], [], [], 0, 0, 0
    for trial in state.trials_of_family(fam_id):
        tid = trial["id"]
        all_runs = state.runs_of_trial(tid)
        if not all_runs:
            never_run += 1
            continue
        has_scored = any(r["payload"]["status"] in SCORING for r in all_runs)
        bad_data = any(r["payload"]["category"] == "invalid_data" for r in index.get(tid, ()))
        selected = tid == sel_trial
        if selected:
            run = _selected_run(state, trial, selection["payload"]["selected_run_id"], bad_data)
            recorded = run["payload"].get("strategy_version")
            if recorded is not None and recorded != strategy_version:
                raise Rejected(
                    "strategy_version_mismatch",
                    "--strategy-version differs from the selected run's recorded strategy_version",
                )
        else:
            run = _other_run(state, trial, bad_data, warnings)
        sharpe = None if run is None else run["payload"].get("sharpe")
        scored_count += has_scored
        if sharpe is None:
            withheld_n += 1
        else:
            sharpes.append(sharpe)
        if selected:
            label = None
        elif not has_scored:
            label = NO_SCORED_RUN
        elif run is None:
            label = WITHHELD
        else:
            label = NO_SHARPE if sharpe is None else None
        params = trial["payload"]["params"]
        kept.append(trial)
        rows.append(
            {
                "trial_id": tid,
                "date": (trial["occurred_at"] or trial["recorded_at"])[:10],
                "params": redact_report(_clean_params(params))[0]
                if include_params
                else {"params_sha256": params_digest(params), "params_key_count": len(params)},
                "sharpe": None if sharpe is None else sharpe["value"],
                "selected": selected,
                "discarded_reason": _discarded(index, tid, selected) or label,
            }
        )
    if not any(r["selected"] for r in rows):
        raise Rejected("selection_unscored", "the selected trial has no run")
    if len(rows) > MAX_ITEMS:
        raise Rejected(
            "ledger_too_large", f"{len(rows)} trials exceed the auditor limit of {MAX_ITEMS}"
        )
    if never_run:
        warnings.append(
            f"{never_run} registered trial(s) have no run and are left out: a trial that was "
            "never run was not tried"
        )
    if withheld_n:
        warnings.append(
            f"{withheld_n} trial(s) are listed with sharpe null (no scored run, no recorded "
            "Sharpe, or a withheld result), so the auditor reports the Deflated Sharpe as not "
            "tested"
        )
    unit, ppy = _units(sharpes)
    completeness = _completeness(journal, view, state, fam_id, kept, warnings)
    estimate = _estimate(journal, state, fam_id, scored_count, len(rows), warnings)
    ledger = {
        "schema": LEDGER_SCHEMA,
        "schema_version": LEDGER_VERSION,
        "run_id": run_id,
        "strategy_version": strategy_version,
        "history_completeness": completeness,
        "selection_rule": _clean(selection["payload"]["selection_rule"]),
        "sharpe_unit": unit,
        "periods_per_year": ppy,
        "effective_trials": None if estimate is None else estimate["value"],
        "effective_trials_method": None
        if estimate is None
        else _clean(estimate["method"], MAX_TEXT),
        "trials": rows,
        "holdout": holdout,
    }
    info = {
        "journal_id": (state.journal or {}).get("journal_id"),
        "family_id": fam_id,
        "as_of": view.as_of,
        "log_prefix_sha256": view.prefix_hash,
        "trials": len(rows),
        "unscored_trials_listed": withheld_n,
        "never_run_trials_left_out": never_run,
        "history_completeness": completeness,
        "warnings": warnings,
    }
    return ledger, info
