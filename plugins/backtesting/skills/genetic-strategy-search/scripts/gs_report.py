"""Publish the frozen comparison, dated evidence and retrospective journal input."""

from __future__ import annotations

import hashlib

from gs_common import write_bytes, write_json, write_lines
from gs_evaluate import handoff
from gs_evolve import rank

SOURCE = {"kind": "backtester_output", "tool": "genetic-strategy-search", "tool_version": "1.0"}


def _events(plan, trial):
    folds = plan["development"] if trial["phase"] == "development" else [plan["validation"]]
    common = {
        "trial_id": trial["trial_id"],
        "data_period": {"start": folds[0]["start"], "end": folds[-1]["end"]},
        "data_fingerprint": {"kind": "sha256", "value": plan["data_sha256"]},
    }
    registration = {
        **common,
        "revision_id": plan["revision_id"],
        "params": {"arm": trial["arm"], "phase": trial["phase"], **trial["rule"]},
        "origin": "optimizer",
        "seed": trial["seed"],
        "rule_fingerprint": {"kind": "sha256", "value": trial["rule"]["rule_id"]},
        "variation_kind": "seed_selection",
        "extra": {
            "execution_id": plan["execution_id"],
            "generation": trial["generation"],
            "plan_sha256": plan["plan_sha256"],
        },
    }
    if trial["phase"] == "validation":
        registration.update(
            derived_from_trial_id=trial["development_trial_id"], variation_kind="period_change"
        )
    yield {"type": "trial_registered", "source": SOURCE, "payload": registration}
    # One journal run per *aggregate* evaluation. Folds are not reruns of each other.
    run = {
        **common,
        "run_id": "gs-aggregate-" + trial["trial_id"],
        "strategy_version": trial["rule"]["rule_id"],
        "extra": {
            "folds": [
                {
                    k: f[k]
                    for k in ("fold", "run_id", "result_sha256", "status", "reason", "series_ref")
                }
                for f in trial["folds"]
            ]
        },
    }
    if trial["score"] is not None:
        run.update(status="scored", metrics=trial["score"])
        if trial["pooled_sharpe"] is not None:
            run["sharpe"] = {
                "value": trial["pooled_sharpe"],
                "unit": "annualized",
                "periods_per_year": plan["annualization"],
            }
    else:
        reasons = [f["reason"] for f in trial["folds"] if f["reason"]]
        failed = any(f["status"] == "failed" for f in trial["folds"])
        run.update(
            status="failed_pre_score" if failed else "invalid_after_score",
            failure_note=", ".join(reasons),
        )
    yield {"type": "run_recorded", "source": SOURCE, "payload": run}


def _journal(plan, development, validation):
    for t in development:
        yield from _events(plan, t)
    if validation:
        v = plan["validation"]
        payload = {
            "view_id": "gsv-" + plan["plan_sha256"][:24],
            "hypothesis_id": plan["hypothesis_id"],
            "purpose": "diagnostic",
            "period": {"start": v["start"], "end": v["end"]},
        }
        yield {"type": "holdout_viewed", "source": SOURCE, "payload": payload}
    for t in validation:
        yield from _events(plan, t)


def _export(search, trial, result):
    if result["status"] != "completed":
        return None
    transfer = handoff(search.plan, trial["rule"], search.plan["validation"], result)
    key = trial["trial_id"]
    csv = transfer["series_csv"].encode()
    write_bytes(search.root / f"{key}.csv", csv)
    write_json(search.root / f"{key}.json", transfer["study"])
    return {
        "robustness_study": key + ".json",
        "net_series": key + ".csv",
        "series_sha256": hashlib.sha256(csv).hexdigest(),
    }


def _comparison(trials):
    matched = min(len(items) for items in trials.values())
    best = {}
    for arm, items in trials.items():
        ranked = rank(items[:matched])
        best[arm] = ranked[0]["score"]["median_sharpe"] if ranked else None
    g, r = best["genetic"], best["random"]
    winner = None
    if g is not None and r is not None:
        winner = "tie" if g == r else ("genetic" if g > r else "random")
    sets = [{t["rule"]["rule_id"] for t in items} for items in trials.values()]
    return {
        "slots_per_arm": matched,
        "best_median_sharpe": best,
        "higher_median_sharpe": winner,
        "shared_rules": len(sets[0] & sets[1]),
        "reused_runs": 0,
    }


def _arm(history, arm, trials):
    proposals = [p for p in history if p["arm"] == arm]
    runs = [f for t in trials for f in t["folds"]]
    return {
        "suggestions": len(proposals),
        "duplicate": sum(p["status"] == "duplicate" for p in proposals),
        "rejected": sum(p["status"] == "rejected" for p in proposals),
        "slots": len(trials),
        "parent_derived_slots": sum(bool(t["parents"]) for t in trials),
        "fallback_slots": sum(t["operation"] == "fallback" for t in trials),
        "eligible": len(rank(trials)),
        "fold_runs": len(runs),
        "failed_runs": sum(f["status"] == "failed" for f in runs),
        "finalists": [],
    }


def _finalist(search, development, trial, result):
    old = development["score"]["median_sharpe"]
    current = trial["folds"][0]["sharpe"]
    return {
        "rule": trial["rule"],
        "development_trial_id": development["trial_id"],
        "development_score": development["score"],
        "development_folds": development["folds"],
        "validation_trial_id": trial["trial_id"],
        "validation": trial["folds"][0],
        "validation_eligible": trial["score"] is not None,
        "sharpe_deterioration": None if current is None else old - current,
        "handoff": _export(search, trial, result),
    }


def publish(search):
    plan, history = search.plan, search.history
    development = [p for p in history if p["status"] == "accepted"]
    by_id = {p["trial_id"]: p for p in development}
    grouped = {arm: [p for p in development if p["arm"] == arm] for arm in ("genetic", "random")}
    arms = {k: _arm(history, k, items) for k, items in grouped.items()}
    validation = []
    for trial, result in search.validation or []:
        validation.append(trial)
        parent = by_id[trial["development_trial_id"]]
        arms[trial["arm"]]["finalists"].append(_finalist(search, parent, trial, result))
    report = {
        "schema": "genetic_search_shortlist",
        "schema_version": "1.0",
        "research_only": True,
        "execution_id": plan["execution_id"],
        "plan_sha256": plan["plan_sha256"],
        "rule_count": plan["rule_count"],
        "limits": plan["limits"],
        "fold_runs": search.runs,
        "arms": arms,
        "matched": _comparison(grouped),
        "validation_seen": bool(validation),
        "validation_runs": len(validation),
        "validation_failures": sum(t["folds"][0]["status"] == "failed" for t in validation),
        "unequal_eligible_counts": arms["genetic"]["eligible"] != arms["random"]["eligible"],
        "trade_authorization": "NOT_AUTHORIZED",
    }
    write_lines(
        search.root / "proposals.jsonl",
        (
            {k: v for k, v in p.items() if k not in ("score", "folds", "pooled_sharpe")}
            for p in history
        ),
    )
    write_lines(search.root / "trials.jsonl", development + validation)
    write_lines(search.root / "journal-events.jsonl", _journal(plan, development, validation))
    write_json(search.root / "shortlist.json", report)
    return {
        **{
            k: report[k]
            for k in ("rule_count", "matched", "fold_runs", "validation_seen", "validation_runs")
        },
        "eligible": {arm: a["eligible"] for arm, a in arms.items()},
    }
