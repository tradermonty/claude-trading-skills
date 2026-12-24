"""strategy_trial_ledger 1.0 export for trading-strategy-auditor check A6 (issue #1077).

A pure function of a verified prefix of the log. It maps what the journal recorded and
refuses, rather than guesses, whatever the auditor contract needs and the journal lacks:
the Sharpe unit, the single selected trial and the holdout to report. Nothing here
estimates effective trials or judges significance.
"""

from __future__ import annotations

from journal_counts import (
    SCORING,
    effective_completeness,
    latest_estimate,
    rejection_index,
)
from journal_holdout import family_holdouts
from journal_io import Rejected
from journal_model import RUN_ID_RE
from journal_redact import redact, redact_values
from journal_state import params_digest
from journal_views import View

LEDGER_SCHEMA = "strategy_trial_ledger"
LEDGER_VERSION = "1.0"
MAX_TEXT = 200  # the auditor's text cap for strategy_version


def _check_labels(run_id, strategy_version):
    if not isinstance(run_id, str) or not RUN_ID_RE.fullmatch(run_id):
        raise Rejected("input_invalid", "--run-id must match [A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
    if not isinstance(strategy_version, str) or not 0 < len(strategy_version) <= MAX_TEXT:
        raise Rejected("input_invalid", "--strategy-version must be 1-200 characters")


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
    return chosen[-1]


def _holdout(state, fam_id, holdout_id, warnings):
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
    reused = rep["freshness"] != "fresh"
    if not rep["access_known"]:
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


def _sharpe_run(state, trial, selected_run_id):
    runs = [r for r in state.runs_of_trial(trial["id"]) if r["payload"]["status"] in SCORING]
    if not runs:
        return None
    if selected_run_id is not None:
        for run in runs:
            if run["id"] == selected_run_id:
                return run
    for run in runs:
        if not run["payload"].get("replay_of_run_id"):
            return run
    return runs[0]


def _discarded(index, trial_id, selected):
    if selected:
        return None
    rejections = index.get(trial_id, [])
    if not rejections:
        return None
    p = rejections[0]["payload"]
    reason = p.get("reason")
    text = p["category"] + (": " + reason if reason else "")
    return redact(text)[0]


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
    ppys = {s["periods_per_year"] for s in sharpes}
    if len(ppys) == 1:
        return unit, ppys.pop()
    if unit == "annualized":
        raise Rejected("sharpe_unit_mixed", "trials record more than one periods_per_year")
    return unit, None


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
    _check_labels(run_id, strategy_version)
    view = View(journal, as_of)
    state = view.state
    fam_id = _family_id(state, family)
    selection = _selection(state, fam_id, selection_id)
    sel_trial = selection["payload"]["selected_trial_id"]
    warnings = []
    holdout = _holdout(state, fam_id, holdout_id, warnings)

    index = rejection_index(state)
    rows, sharpes, unscored = [], [], 0
    for trial in state.trials_of_family(fam_id):
        run = _sharpe_run(
            state,
            trial,
            selection["payload"]["selected_run_id"] if trial["id"] == sel_trial else None,
        )
        if run is None:
            unscored += 1
            continue
        sharpe = run["payload"].get("sharpe")
        if sharpe is not None:
            sharpes.append(sharpe)
        params = trial["payload"]["params"]
        rows.append(
            {
                "trial_id": trial["id"],
                "date": (trial["occurred_at"] or trial["recorded_at"])[:10],
                "params": redact_values(params)
                if include_params
                else {"params_sha256": params_digest(params), "params_key_count": len(params)},
                "sharpe": None if sharpe is None else sharpe["value"],
                "selected": trial["id"] == sel_trial,
                "discarded_reason": _discarded(index, trial["id"], trial["id"] == sel_trial),
            }
        )
    if not any(r["selected"] for r in rows):
        raise Rejected("selection_unscored", "the selected trial has no scored run")
    unit, ppy = _units(sharpes)
    estimate = latest_estimate(state, fam_id)
    ledger = {
        "schema": LEDGER_SCHEMA,
        "schema_version": LEDGER_VERSION,
        "run_id": run_id,
        "strategy_version": strategy_version,
        "history_completeness": effective_completeness(state, fam_id),
        "selection_rule": selection["payload"]["selection_rule"],
        "sharpe_unit": unit,
        "periods_per_year": ppy,
        "effective_trials": None if estimate is None else estimate["value"],
        "effective_trials_method": None if estimate is None else estimate["method"],
        "trials": rows,
        "holdout": holdout,
    }
    info = {
        "journal_id": (state.journal or {}).get("journal_id"),
        "family_id": fam_id,
        "as_of": view.as_of,
        "log_prefix_sha256": view.prefix_hash,
        "trials": len(rows),
        "excluded_unscored_trials": unscored,
        "history_completeness": ledger["history_completeness"],
        "warnings": warnings,
    }
    return ledger, info
