"""Choose one follow-up to a measured review, without retuning the strategy."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

EXPERIMENTS = {
    "insufficient_data": (
        "repair_universe",
        "Reconcile point-in-time membership and missing outcomes, then replay the frozen rule.",
    ),
    "insufficient_events": (
        "extend_sample",
        "Collect more eligible dates prospectively under the frozen rule.",
    ),
    "factor_exposure": (
        "factor_ablation",
        "Compare with a same-date sector, size and beta matched control on untouched dates.",
    ),
    "cost_erosion": (
        "execution_audit",
        "Compare the identical orders at executable spreads and delayed fills against gross returns.",
    ),
    "concentration": (
        "leave_cluster_out",
        "Hold out the dominant issuer or date cluster and repeat with fixed weights.",
    ),
    "outlier_driven": (
        "tail_ablation",
        "Measure net excess without the largest contributor on each date.",
    ),
    "no_predictive_edge": ("stop", "Retire this selection rule."),
    "design_blocked": ("stop", "Resolve the design rejection before any new trial."),
    "ready_for_backtest": ("stop", "Freeze for independent backtesting. No pivot warranted."),
}


def label(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Missing identity or period")
    return re.sub(r"[\s_-]+", "-", text.strip().casefold())


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def lineage(ledger, variant):
    # Match equity_search.history's v1 schema without requiring another skill install.
    if not isinstance(ledger, dict) or set(ledger) != {"version", "entries"}:
        raise ValueError("Invalid ledger fields")
    if type(ledger["version"]) is not int:
        raise ValueError("Expected integer ledger version")
    if ledger["version"] != 1 or not isinstance(ledger["entries"], list):
        raise ValueError("Expected equity ledger v1")
    fields = {"variant", "family", "parent", "status", "seen_periods", "evidence", "blockers"}
    known = {}
    for item in ledger["entries"]:
        if not isinstance(item, dict) or set(item) != fields:
            raise ValueError("Invalid ledger entry fields")
        if item["evidence"] is not None:
            label(item["evidence"])
        if not isinstance(item["blockers"], list):
            raise ValueError("Expected blockers list")
        for blocker in item["blockers"]:
            label(blocker)
        key = label(item["variant"])
        family = label(item["family"])
        parent = item["parent"]
        if key in known or (parent is not None and label(known[label(parent)]["family"]) != family):
            raise ValueError("Duplicate variant or invalid lineage")
        periods = item["seen_periods"]
        if not isinstance(periods, list) or item["status"] not in ("tested", "blocked", "rejected"):
            raise ValueError("Invalid history")
        if not periods and item["status"] == "tested":
            raise ValueError("Missing seen periods")
        for period in periods:
            label(period)
        known[key] = item
    chain = []
    current = known[label(variant)]
    while current is not None:
        chain.append(current)
        current = known[label(current["parent"])] if current["parent"] is not None else None
    return chain


def propose(review, ledger, context):
    chain = lineage(ledger, review["draft_id"])
    item = chain[0]
    evidence = review["empirical_review"]
    if not re.fullmatch("[a-f0-9]{64}", evidence["draft_sha256"]):
        raise ValueError("Invalid draft digest")
    ref = item.get("evidence")
    if (
        isinstance(ref, str)
        and re.fullmatch("[a-f0-9]{64}", ref)
        and ref != evidence["draft_sha256"]
    ):
        raise ValueError("Ledger evidence does not match the reviewed draft")
    code = evidence["decision"]
    action, experiment = EXPERIMENTS[code]
    if item["status"] == "blocked" or code == "insufficient_data":
        action, experiment = EXPERIMENTS["insufficient_data"]
    elif code != "ready_for_backtest" and any(x["status"] == "rejected" for x in chain[1:]):
        action, experiment = "stop", "Repeated rejection in this lineage. Archive the mechanism."
    elif code == "no_predictive_edge" and context == "price_proxy":
        action, experiment = (
            "replace_proxy",
            "Replace the price proxy with timestamped releases under the same matched control.",
        )
    elif code == "no_predictive_edge" and context == "event":
        action, experiment = (
            "delayed_reaction",
            "Compare the initial move with the predeclared delayed window using the same events.",
        )
    return {
        "family": item["family"],
        "parent": item["variant"],
        "decision": code,
        "draft_sha256": evidence["draft_sha256"],
        "action": action,
        "experiment": experiment,
        "seen_periods": list(dict.fromkeys(p for x in reversed(chain) for p in x["seen_periods"])),
        "allow_parameter_search": False,
        "research_only": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument(
        "--context", choices=["selection", "event", "price_proxy"], default="selection"
    )
    args = parser.parse_args()
    try:
        (review,) = json.loads(args.review.read_text(encoding="utf-8"))["reviews"]
        ledger = json.loads(args.ledger.read_text(encoding="utf-8"), object_pairs_hook=unique)
        print(json.dumps(propose(review, ledger, args.context), allow_nan=False))
    except (KeyError, TypeError, ValueError, OSError) as exc:
        print(f"Invalid empirical review or lineage: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
