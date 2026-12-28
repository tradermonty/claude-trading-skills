"""Readable Markdown for a plan or a review. Every figure comes from the JSON."""

from __future__ import annotations

NAMES = {
    "EFFECT_SUPPORTED": "supported",
    "EFFECT_AGAINST": "against",
    "NO_WORTHWHILE_EFFECT": "ruled out",
    "UNDECIDED": "undecided",
}


def _plain(value):
    """User text in a table or list cannot start a new row, tag or link."""
    text = " ".join(str(value).split())
    for mark in "\\|<>[]`*_#":
        text = text.replace(mark, "\\" + mark)
    return text


def _table(head, rows):
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return [*lines, ""]


def _bullets(items):
    return [*(f"- {item}" for item in items), ""]


def _percent(value):
    return "n/a" if value is None else f"{value:.1%}"


def _rate(item):
    if item is None:
        return "0.0%"
    return f"{item['rate']:.1%} ({item['low']:.1%} to {item['high']:.1%})"


def _count_section(plan):
    need, now, unit = (
        plan["requirement"],
        plan["planned"],
        _plain(plan["design"]["outcome"]["unit"]),
    )
    low, high = need["events_for_spread_interval"]
    weeks = need["weeks_for_spread_interval"]
    spread = need["spread_95_percent_interval"]
    rows = [["Needed for the worthwhile effect", need]]
    if now:
        rows.append(["Planned", now])
    out = ["## Observations and time", ""]
    out += _table(
        ["", "Independent events", "Complete trades", "Eligible signals", "Weeks (80% range)"],
        [
            [
                name,
                part["independent_events"],
                part["complete_trades"],
                part["eligible_signals"],
                f"{part['weeks']:.1f} ({part['weeks_80_percent_range'][0]:.1f} to "
                f"{part['weeks_80_percent_range'][1]:.1f})",
            ]
            for name, part in rows
        ],
    )
    out += [
        f"The spread is an estimate. Its 95% interval is {spread[0]:.3g} to {spread[1]:.3g} "
        f"{unit}, which means {low} to {high} events, or {weeks[0]:.1f} to {weeks[1]:.1f} weeks.",
        "",
        f"Hand check without the t correction: {need['normal_formula_events']:.1f} events.",
        "",
    ]
    if now:
        out += [
            f"The planned sample detects an effect of {now['detectable_effect']:.3g} {unit} with "
            f"{plan['design']['test']['power']:.0%} power at the last look. Its power for the "
            f"worthwhile effect is {now['power_for_worthwhile_effect']:.1%}.",
            "",
        ]
    return out


def _error_section(plan):
    simulation, test = plan["simulation"], plan["design"]["test"]
    out = ["## Error rates", ""]
    out += [
        f"{simulation['runs']} simulated tests with seed {simulation['seed']}, 95% interval for the "
        f"simulation noise in brackets. Each look uses alpha {plan['alpha_per_test']:.4g} "
        f"({test['alpha']:g} divided by looks, {len(test['looks'])}, and strategies tested, "
        f"{test['strategies_tested']}).",
        "",
    ]
    rows = []
    for item in simulation["scenarios"]:
        found = item["outcomes"]
        rows.append(
            [item["name"], f"{item['effect']:g}"]
            + [_rate(found.get(k)) for k in ("EFFECT_SUPPORTED", "NO_WORTHWHILE_EFFECT")]
            + [_rate(found.get("UNDECIDED"))]
        )
    head = ["True effect", "Size", "Effect supported", "Worthwhile effect ruled out", "Undecided"]
    out += _table(head, rows)
    out += _bullets(
        [
            "Effect supported in the first row is the false alarm rate. In the worthwhile row it "
            "is the power, and ruled out is the chance to stop wrongly.",
            "False alarms if every look used the undivided alpha: "
            + _rate(simulation["false_alarms_without_look_control"]),
            "False alarms if the trades in one event were counted as independent: "
            + _rate(simulation["false_alarms_if_clusters_ignored"]),
        ]
    )
    return out


def _sensitivity_section(plan):
    head = ["Case", "Events needed", "Weeks needed", "Events by planned end", "Power then"]
    rows = [
        [
            row["case"],
            row["events_needed"],
            f"{row['weeks_needed']:.1f}",
            row["events_by_planned_end"],
            f"{row['power_at_planned_end']:.1%}",
        ]
        for row in plan["sensitivity"]
    ]
    return ["## If an assumption is wrong", "", *_table(head, rows)]


def _look_section(plan):
    head = ["Look", "Independent events", "Expected date", "Critical t"]
    rows = [
        [k["look"], k["independent_events"], k["expected_date"], f"{k['critical_t']:.3f}"]
        for k in plan["looks"]
    ]
    return [
        "## Looks",
        "",
        "The event count triggers a look. The date is only an estimate.",
        "",
        *_table(head, rows),
    ]


def _design_section(design):
    outcome, comparator = design["outcome"], design["comparator"]
    periods = [
        f"{p['start']} to {p['end']}"
        for p in design["history"]["periods"]
        if p["used_for_selection"]
    ]
    return _bullets(
        [
            f"Strategy {design['strategy_version']}, data {design['data_version']}, "
            f"journal revision {design['revision_id']}",
            f"Prepared {design['prepared_on']}, observation from {design['observation_start']}",
            f"Hypothesis: {_plain(design['hypothesis'])}",
            f"Comparator: {_plain(comparator['description'])} ({comparator['design'].replace('_', ' ')})",
            f"Outcome: {_plain(outcome['name'])}, {_plain(outcome['unit'])}, {_plain(outcome['basis'])}",
            f"One event: {_plain(design['sampling']['cluster_rule'])}",
            f"History used to select the strategy: {', '.join(periods) or 'none declared'}",
        ]
    )


def _criteria(design):
    coverage = design["coverage"]
    limits = [f"{x['metric']} at most {x['at_most']:g}" for x in design["risk_limits"]]
    goals = [
        f"{x['metric']} {x['direction'].replace('_', ' ')} {x['target']:g}"
        for x in design["operating_objectives"]
    ]
    return _bullets(
        [
            f"Minimum complete rate: {coverage['minimum_complete_rate']:.1%}, overall and in every "
            f"finished window of {coverage['window_weeks']} weeks",
            "Risk limits: " + _plain(", ".join(limits)),
            "Operating objectives, judged separately from the research question: "
            + _plain(", ".join(goals)),
            "Reopen the research when: " + _plain(" / ".join(design["reopen_when"])),
        ]
    )


def plan_text(plan):
    design = plan["design"]
    out = [
        f"# Forward test plan {design['plan_id']}, version {plan['version']}",
        "",
        f"**{plan['status']}**, **{plan['timing']['label']}**. Research only: this plan starts "
        "nothing, places no orders and promotes no strategy.",
        "",
    ]
    out += _bullets(plan["timing"]["reasons"] + plan["reasons"] + plan["warnings"])
    if plan["amends"]:
        changed = ", ".join(plan["amends"]["changed"])
        out += [
            f"Amends plan `{plan['amends']['plan_sha256']}`. Changed: {_plain(changed)}. "
            f"Reason: {_plain(design['amendment_reason'])}",
            "",
        ]
    out += ["## Frozen design", "", *_design_section(design)]
    if plan["requirement"]:
        out += _count_section(plan)
    if plan["planned"]:
        out += _error_section(plan) + _sensitivity_section(plan) + _look_section(plan)
    out += ["## Decision rules, in this order", ""]
    out += _table(["State", "When", "Action"], [list(rule.values()) for rule in plan["rules"]])
    out += _criteria(design)
    out += ["## Denominators", ""]
    out += _bullets(f"`{key}`: {value}" for key, value in plan["denominators"].items())
    out += ["## Assumptions", "", *_bullets(plan["assumptions"])]
    out += [f"Plan SHA-256 `{plan['plan_sha256']}`"]
    return "\n".join(out) + "\n"


def review_text(result):
    out = [
        f"# Forward test review, {result['as_of']}",
        "",
        f"Research: **{result['research_state']}**. {result['action']}",
        "",
        f"Operating objectives: **{result['operating_state']}**. They do not change the research "
        "state.",
        "",
        *_bullets(_plain(reason) for reason in result["reasons"]),
        f"Plan timing: {result['timing']}. Independent events: {result['independent_events']}, "
        f"about {result['expected_events_by_now']:.1f} expected after "
        f"{result['elapsed_weeks']:.1f} weeks.",
        "",
    ]
    if result["test"]:
        test = result["test"]
        out += [
            f"Look {test['look']}: mean {test['mean']:.4g}, limits {test['limits'][0]:.4g} to "
            f"{test['limits'][1]:.4g}, {NAMES[test['decision']]}.",
            "",
        ]
    rows = [
        [x["metric"], f"{x['direction'].replace('_', ' ')} {x['target']:g}", x["value"], x["state"]]
        for x in result["operating_objectives"]
    ]
    out += ["## Operating objectives", "", *_table(["Metric", "Target", "Value", "State"], rows)]
    parts = [("Overall", result["coverage"])]
    parts += [
        (f"{w['start']} to {w['end']}" + ("" if w["finished"] else " (running)"), w)
        for w in result["windows"]
    ]
    keys = ("eligible_signals", "closed", "open", "unfilled", "missed")
    rows = [
        [name, *(part[k] for k in keys)]
        + [_percent(part[k]) for k in ("decision_rate", "fill_rate", "complete_rate")]
        for name, part in parts
    ]
    head = ["Window", "Eligible", "Closed", "Open", "Unfilled", "Missed"]
    out += ["## Records", "", *_table([*head, "Decided", "Filled", "Complete"], rows)]
    out += [f"Plan SHA-256 `{result['plan_sha256']}`"]
    return "\n".join(out) + "\n"
