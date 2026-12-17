"""Blocker assembly and first-matching-rule disposition (plan section 7.3)."""

from __future__ import annotations

from auditor_probe import FLOOR_RANK, GATING

DISPOSITIONS = (
    "INVALID_BACKTEST",
    "INSUFFICIENT_EVIDENCE",
    "ARCHIVE",
    "HOLD",
    "SHADOW_REVIEW_CANDIDATE",
)


def _global(code, floor, message, affected=()):
    return {
        "code": code,
        "check_id": None,
        "probe_id": None,
        "floor": floor,
        "message": message,
        "artifact_id": None,
        "affected": list(affected),
    }


def global_blockers(ctx):
    """Blockers that are not tied to one probe.

    ctx keys: achieved_mode, rule_frozen, criteria_retrospective (list of field names),
    stop_rules (list of {kind, met, predeclared}).
    """
    out = []
    if ctx["achieved_mode"] == "quick_review":
        out.append(
            _global(
                "quick_review_only",
                "INSUFFICIENT_EVIDENCE",
                "Quick Review alone cannot advance a strategy; supply the listed evidence files.",
            )
        )
    if not ctx["rule_frozen"]:
        out.append(_global("rule_not_frozen", "HOLD", "The strategy rule is not declared frozen."))
    for field in ctx["criteria_retrospective"]:
        out.append(
            _global(
                "criteria_retrospective",
                "HOLD",
                f"{field} was not fixed before testing.",
                [field],
            )
        )
    for rule in ctx["stop_rules"]:
        if rule["met"] and not rule["predeclared"]:
            out.append(
                _global(
                    "stop_rule_met_retrospective",
                    "HOLD",
                    f"Stop rule {rule['kind']} is met but it or its inputs were not predeclared.",
                    [rule["kind"]],
                )
            )
    return out


def _predeclared_stop_met(ctx):
    return any(r["met"] and r["predeclared"] for r in ctx["stop_rules"])


def _probe_gaps(checks):
    """Applicable checks with a FAIL or NOT_TESTED testability or advancement probe."""
    for check in checks:
        if check["applicability"] != "applicable":
            continue
        for probe in check["probes"]:
            if probe["class"] in GATING and probe["status"] in ("FAIL", "NOT_TESTED"):
                return True
    return False


def decide(blockers, checks, ctx):
    """Return (disposition, blockers_with_fallback). Exactly one disposition."""
    floors = {b["floor"] for b in blockers}
    if "INVALID_BACKTEST" in floors:
        return "INVALID_BACKTEST", blockers
    if "INSUFFICIENT_EVIDENCE" in floors:
        return "INSUFFICIENT_EVIDENCE", blockers
    if _predeclared_stop_met(ctx):
        return "ARCHIVE", blockers
    if "HOLD" in floors:
        return "HOLD", blockers
    if not blockers and not _probe_gaps(checks):
        return "SHADOW_REVIEW_CANDIDATE", blockers
    fallback = _global(
        "disposition_fallback",
        "HOLD",
        "Internal consistency note: no blocker matched but evidence is incomplete.",
    )
    return "HOLD", blockers + [fallback]


def sort_blockers(blockers):
    return sorted(
        blockers,
        key=lambda b: (
            -FLOOR_RANK[b["floor"]],
            b["check_id"] or "~",
            b["probe_id"] or "~",
            b["code"],
            b["artifact_id"] or "",
            b["message"],
        ),
    )


def build_next_actions(disposition, blockers, missing, ctx):
    """Deterministic next actions including the smallest test that could change the outcome."""
    actions = []
    if disposition == "INVALID_BACKTEST":
        for b in blockers:
            if b["floor"] == "INVALID_BACKTEST":
                actions.append(
                    {
                        "action": "correct_and_rerun",
                        "check_id": b["check_id"],
                        "detail": "Affected results: "
                        + (", ".join(b["affected"]) or "see blocker")
                        + ". Produce a corrected run before any further review.",
                    }
                )
    elif disposition == "INSUFFICIENT_EVIDENCE":
        for item in missing:
            if item["class"] == "testability":
                actions.append(
                    {
                        "action": "supply_evidence",
                        "check_id": item["check_id"],
                        "detail": _missing_text(item),
                    }
                )
        for b in blockers:
            if b["floor"] == "INSUFFICIENT_EVIDENCE" and b["check_id"] is None:
                actions.append(
                    {"action": "resolve_blocker", "check_id": None, "detail": b["message"]}
                )
    elif disposition == "ARCHIVE":
        actions.append(
            {
                "action": "archive_and_preserve",
                "check_id": None,
                "detail": "A predeclared stop rule is met. Preserve the findings and stop tuning "
                "this rule. Consider strategy-pivot-designer if a redesign is warranted.",
            }
        )
    elif disposition == "HOLD":
        actions.extend(_hold_actions(blockers, missing))
    else:
        actions.append(
            {
                "action": "human_review",
                "check_id": None,
                "detail": "Recommend human review for prospective paper observation only. "
                "This is not approval to trade.",
            }
        )
    if ctx.get("stopping_guidance"):
        actions.append(
            {"action": "freeze_or_stop", "check_id": None, "detail": ctx["stopping_guidance"]}
        )
    return actions


def _missing_text(item):
    role = item["artifact_role"] or "evidence"
    return f"{item['probe_id']}: supply {role}. {item['description']}"


def _hold_actions(blockers, missing):
    actions = []
    for item in missing:
        if item["class"] == "advancement":
            actions.append(
                {
                    "action": "supply_evidence",
                    "check_id": item["check_id"],
                    "detail": _missing_text(item),
                }
            )
    for b in blockers:
        if b["floor"] == "HOLD" and b["check_id"] is None:
            actions.append({"action": "resolve_blocker", "check_id": None, "detail": b["message"]})
    if not actions:
        actions.append(
            {
                "action": "review_blockers",
                "check_id": None,
                "detail": "Resolve the listed blockers, then re-run the audit.",
            }
        )
    return actions
