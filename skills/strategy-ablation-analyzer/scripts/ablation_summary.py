"""A short research summary with units and explicit comparison directions."""


def _points(effect):
    if not effect or effect["status"] != "scored":
        return "n/a"
    return f"{100 * effect['estimate']:+.3f}"


def summary(report):
    plan = report["plan"]
    comparisons = {c["comparison"]: c for c in report["comparisons"]}
    roles = {role: t for t in report["trials"] for role in t["roles"]}
    objective = (
        "net total return" if plan["primary_metric"] == "total_return" else "drawdown reduction"
    )
    design = "Declared in advance by the operator" if plan["predeclared_grid"] else "Exploratory"
    lines = [
        "# Rule contributions",
        "",
        f"**{report['status']}** · {design} · {len(plan['dates'])} sessions · "
        f"{report['exports']['scored_trials']} scored · {len(report['missing_trials'])} missing · "
        f"{len(report['invalid_trials'])} invalid",
        "",
        f"Effects on {objective} in **percentage points**. Positive values favor including the rule.",
        "Add compares with the empty model. Step follows the declared order. Full compares the complete model with the same model minus that rule.",
        "",
        "| Rule | Add | Step | Full | Full 95% interval |",
        "|---|---:|---:|---:|---:|",
    ]
    for name in plan["components"]:
        add, step, full = [comparisons[f"{kind}:{name}"] for kind in ("add", "step", "remove")]
        ci = (
            f"[{100 * full['lower']:+.3f}, {100 * full['upper']:+.3f}]"
            if full["status"] == "scored"
            else "n/a"
        )
        lines.append(f"| `{name}` | {_points(add)} | {_points(step)} | {_points(full)} | {ci} |")
    lines += [
        "",
        "## Controls",
        "",
        "Each row shows the same primary effect in percentage points against three controls. The matched allocation uses realized mean exposure and is retrospective.",
        "",
        "| Model | Mean exposure | vs comparator | vs cash | vs matched |",
        "|---|---:|---:|---:|---:|",
    ]
    for role in ["base", *["add:" + n for n in plan["components"]], "full"]:
        t = roles[role]
        cells = [
            _points(comparisons.get(f"vs_{kind}:" + t["trial_id"]))
            for kind in ("comparator", "cash", "matched")
        ]
        exp = f"{t['metrics']['mean_exposure']:.1%}" if t["metrics"] else "n/a"
        lines.append(f"| `{role}` | {exp} | " + " | ".join(cells) + " |")
    interactions = [c for k, c in comparisons.items() if k.startswith("interaction:")]
    if interactions:
        lines += ["", "## Interaction beyond the sum of standalone effects", ""]
        for row in interactions:
            lines.append(f"- `{row['comparison']}` ({row['classification']})  {_points(row)} pp")
    lines += [
        "",
        "## Interpretation",
        "",
        "Unavailable comparisons stay unscored. See `report.json` for missing inputs and dependencies.",
        "Paired circular block intervals have no multiple-testing correction. Block joins can distort drawdown. Use the sample length and dependence structure when interpreting uncertainty.",
        "",
        f"A7 sensitivity export — `{report['exports']['a7']}`. Research only. No trading authorization.",
    ]
    return "\n".join(lines) + "\n"
