"""Markdown rendered from the JSON views only. Parameter values are never shown."""

from __future__ import annotations

COUNT_ORDER = (
    ("attempted_runs", "Attempted runs"),
    ("failed_attempts", "Failed attempts (never scored)"),
    ("scored_trials", "Scored trials"),
    ("valid_scored_trials", "Valid scored trials"),
    ("exact_replays", "Exact replays (verified identical)"),
    ("unverified_reruns", "Reruns not verified identical"),
    ("discarded_variants", "Discarded variants"),
    ("undecided_scored_trials", "Scored, not selected, not rejected"),
)


def cell(value) -> str:
    """One Markdown table cell: ASCII-safe, no pipes, no line breaks."""
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, dict) and "observed_lower_bound" in value:
        return ">= {} (total unknown)".format(value["observed_lower_bound"])
    if isinstance(value, (list, tuple)):
        return ", ".join(cell(v) for v in value) or "-"
    if isinstance(value, dict):
        return ", ".join(f"{k}={cell(v)}" for k, v in value.items()) or "-"
    return str(value).replace("|", "\\|").replace("\n", " ")


def table(headers, rows):
    if not rows:
        return ["_none_", ""]
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out.extend("| " + " | ".join(cell(c) for c in row) + " |" for row in rows)
    out.append("")
    return out


def _summary(snap):
    lines = ["# Strategy Research Journal", "", "## Summary", ""]
    lines.append("- Journal: {} ({})".format(cell(snap.get("journal_id")), cell(snap.get("title"))))
    lines.append(
        "- As of: {}, last event included: {}".format(
            cell(snap["as_of"]), snap["last_seq_included"]
        )
    )
    lines.append("- Log prefix hash: {}".format(cell(snap["log_prefix_sha256"])))
    lines.append("- Later records excluded: {}".format(snap["excluded_later_records"]))
    lines.append("- Integrity: {}".format(snap["integrity"]["status"]))
    lines.append("- Raw counts are not statistically independent trials.")
    lines.append("")
    return lines


def _counts(snap):
    lines = ["## Counts", ""]
    for fam in snap["families"]:
        counts = fam["counts"]
        lines.append("### {} ({})".format(cell(fam["name"]), cell(fam["family_id"])))
        lines.append("")
        lines.append("History completeness: {}".format(fam["completeness"]["effective"]))
        lines.append("")
        lines.extend(
            table(["Count", "Value"], [(label, counts[key]) for key, label in COUNT_ORDER])
        )
        budget = counts["budget"]
        lines.append(
            "Budget: declared {}, used {}, remaining {}, over by {}.".format(
                cell(budget["declared"]),
                cell(budget["used"]),
                cell(budget["remaining"]),
                cell(budget["over_budget_by"]),
            )
        )
        lines.append("")
        lines.append(
            "By origin: {}. Selected: {}.".format(
                cell(counts["by_origin"]), cell(counts["selected"])
            )
        )
        lines.append("")
    if not snap["families"]:
        lines.extend(["_no families_", ""])
    return lines


def _holdouts(snap):
    lines = ["## Holdout protection", ""]
    rows = []
    for fam in snap["families"]:
        for ho in fam["holdouts"]:
            codes = [f["code"] for f in ho["findings"]]
            rows.append(
                (
                    ho["holdout_id"],
                    ho["period"]["start"] + ".." + ho["period"]["end"],
                    ho["access_count_journal"],
                    ho["access_known"],
                    ho["freshness"],
                    codes,
                )
            )
    lines.extend(
        table(["Holdout", "Period", "Views", "Access known", "Freshness", "Findings"], rows)
    )
    for f in snap["findings"]:
        if f["code"].startswith("holdout_") and f["detail"]:
            lines.append(
                "- {} on {}: {}".format(f["code"], cell(f["entity_id"]), cell(f["detail"]))
            )
    lines.append("")
    return lines


def _revisions(snap):
    lines = ["## Revision diffs", ""]
    rows = []
    for hyp in snap["hypotheses"]:
        for rev in hyp["revisions"]:
            diff = rev["diff_from_parent"]
            rows.append(
                (
                    rev["revision_id"],
                    rev["parent_revision_id"],
                    rev["predeclaration"],
                    diff["classes"] if diff else None,
                    diff["reason"] if diff else None,
                    diff["after_results_seen"] if diff else None,
                    diff["after_holdout_seen"] if diff else None,
                )
            )
    lines.extend(
        table(
            [
                "Revision",
                "Parent",
                "Predeclaration",
                "Changed",
                "Reason",
                "After results",
                "After holdout",
            ],
            rows,
        )
    )
    return lines


def _rejections(snap):
    summary = snap["rejection_summary"]
    lines = ["## Rejections", ""]
    lines.extend(table(["Category", "Count"], list(summary["by_category"].items())))
    lines.append(
        "Legacy rejections without a recorded reason: {}".format(summary["legacy_unrecorded"])
    )
    lines.append("")
    rows = [
        (
            r["rejection_id"],
            r["scope"],
            r["target_ids"],
            r["category"],
            r["reason"],
            r["reopen_criteria"],
        )
        for r in summary["items"]
    ]
    lines.extend(
        table(
            ["Rejection", "Scope", "Targets", "Category", "Reason", "Would justify reopening"], rows
        )
    )
    return lines


def _blockers(snap):
    lines = ["## Blockers and findings", ""]
    lines.extend(
        table(
            ["Blocker", "Scope", "Entity", "Detail"],
            [(b["code"], b["scope"], b["entity_id"], b["detail"]) for b in snap["blockers"]],
        )
    )
    lines.extend(
        table(
            ["Finding", "Severity", "Entity", "Detail"],
            [(f["code"], f["severity"], f["entity_id"], f["detail"]) for f in snap["findings"]],
        )
    )
    return lines


def _next(snap):
    q = snap["next_question"]
    return ["## Next unresolved question", "", "{} ({})".format(cell(q["text"]), q["code"]), ""]


def _timeline(snap):
    rows = []
    for t in snap["timeline"]:
        flags = [k for k, v in t["flags"].items() if v]
        rows.append(
            (
                t["seq"],
                t["recorded_at"],
                t["occurred_at"],
                t["capture"],
                t["type"],
                t["entity_id"],
                t["summary"],
                flags,
            )
        )
    return ["## Timeline", ""] + table(
        ["Seq", "Recorded", "Occurred", "Capture", "Type", "Entity", "Summary", "Flags"], rows
    )


def render_snapshot_md(snap) -> str:
    lines = []
    for part in (
        _summary,
        _counts,
        _holdouts,
        _revisions,
        _rejections,
        _blockers,
        _next,
        _timeline,
    ):
        lines.extend(part(snap))
    return "\n".join(lines).rstrip("\n") + "\n"


def render_diff_md(diff) -> str:
    a, b = diff["from"], diff["to"]
    lines = ["# Revision diff: {} to {}".format(cell(a["revision_id"]), cell(b["revision_id"])), ""]
    lines.append(
        "- As of: {} (last event included: {})".format(
            cell(diff["as_of"]), diff["last_seq_included"]
        )
    )
    lines.append(
        "- Predeclaration: from {}, to {}".format(a["predeclaration"], b["predeclaration"])
    )
    lines.append(
        "- After results were seen: {}. After a holdout view: {}.".format(
            diff["after_results_seen"], diff["after_holdout_seen"]
        )
    )
    lines.append("- Changed classes: {}".format(cell(diff["classes"])))
    lines.append("- Reason: {}".format(cell(diff["reason"])))
    lines.append("- Triggering events: {}".format(cell(diff["triggering_event_ids"])))
    lines.append("- Affected trials: {}".format(cell(diff["affected_trial_ids"])))
    lines.append("- Declared kinds mismatch: {}".format(cell(diff["declared_kinds_mismatch"])))
    lines.append("")
    lines.extend(
        table(
            ["Path", "Class", "Before", "After"],
            [(c["path"], c["class"], c["before"], c["after"]) for c in diff["changes"]],
        )
    )
    return "\n".join(lines).rstrip("\n") + "\n"


def render_query_md(result) -> str:
    """Generic Markdown for a query result. Parameter values never appear."""
    lines = ["# Query: {}".format(result.get("query")), ""]
    skip = {
        "schema",
        "schema_version",
        "journal_id",
        "as_of",
        "last_seq_included",
        "log_prefix_sha256",
        "query",
    }
    for key in sorted(result):
        if key in skip:
            continue
        lines.append(f"## {key}")
        lines.append("")
        lines.extend(_node(result[key], 0))
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def _node(value, depth):
    pad = "  " * depth
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            if k == "params":
                continue
            if isinstance(v, (dict, list)) and v:
                out.append(f"{pad}- {k}:")
                out.extend(_node(v, depth + 1))
            else:
                out.append(f"{pad}- {k}: {cell(v)}")
        return out
    if isinstance(value, list):
        out = []
        for item in value:
            if isinstance(item, (dict, list)):
                out.append(f"{pad}-")
                out.extend(_node(item, depth + 1))
            else:
                out.append(f"{pad}- {cell(item)}")
        return out or [pad + "- none"]
    return [pad + "- " + cell(value)]
