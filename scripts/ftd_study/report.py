"""Compact tables for the local FTD study."""

GROUPS = {
    "events": "New FTDs",
    "matched_events": "Paired FTDs",
    "controls": "Matched rallies",
    "unconditional": "All eligible closes",
    "day_five": "From day five",
}


def _metric(summary, key):
    value = summary["metrics"].get(key)
    if not value:
        return "—"
    text = f"{value['mean']:.2f}"
    if bounds := value["ci95"]:
        text += f" [{bounds[0]:.2f}, {bounds[1]:.2f}]"
    return text


def _line(days, label, summary):
    status = summary["metrics"].get("return_pct", {}).get("status", "insufficient_sample")
    cells = [
        days,
        label,
        f"{summary['n']}/{summary['eligible']}",
        summary["right_censored"],
        summary["missing"],
        *(
            _metric(summary, k)
            for k in ("return_pct", "positive_pct", "drawdown_pct", "breach_pct", "warning_pct")
        ),
        status,
    ]
    return "| " + " | ".join(map(str, cells)) + " |"


def _counts(counts):
    return (
        ", ".join(f"{n} {reason.replace('_', ' ')}" for reason, n in sorted(counts.items()))
        or "none"
    )


def render(report):
    manifest = report["manifest"]
    lines = [
        "# Follow-through day event study",
        "",
        f"The study uses **{manifest['source']}** inputs and {manifest['price_basis']} prices.",
        "Fictional inputs test the procedure only. Revised histories can contain later corrections.",
        "All figures are descriptive. No portfolio rule, probability estimate or threshold fit is implied.",
        "",
        "Returns start at the decision close. Drawdown uses closing prices. Breach means a later low "
        "strictly below the frozen rally low. Warning means a later close below the FTD low through the first breach. "
        "Day five is a separate sample of still-active, attributable scores, measured from that close.",
        "",
        "Cells show percentages and, where supported, approximate 95% intervals allowing for "
        "overlapping horizons. Status refers to the mean return. Missing intervals indicate insufficient "
        "support or no variation. See results.json for all denominators, exclusions and scores.",
    ]
    for symbol, samples in report["results"].items():
        for label, sample in samples.items():
            lines.extend(
                [
                    "",
                    f"## {symbol} · {label} · {sample['first']} to {sample['last']}",
                    "",
                    f"{sample['available']}/{sample['sessions']} sessions usable. "
                    f"Excluded {_counts(sample['excluded'])}.",
                    "",
                    f"{len(sample['events'])} new FTDs, {sample['eligible_control_days']} "
                    f"eligible rally days, {sample['matched']} prior matches. "
                    f"Day five — {_counts(sample['day_five'])}.",
                    "",
                    "| Sessions | Sample | Used/total | Censored | Missing | Return | Positive | Drawdown | Breach | Warning | Support |",
                    "|---|---|---|---|---|---|---|---|---|---|---|",
                ]
            )
            for h, groups in sample["horizons"].items():
                for key, name in GROUPS.items():
                    lines.append(_line(h, name, groups[key]))
    return "\n".join(lines) + "\n"
