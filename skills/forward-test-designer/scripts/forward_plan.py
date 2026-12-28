"""Turn a checked design into a frozen plan with counts, calendar, error rates and rules."""

from __future__ import annotations

import math
from datetime import timedelta

from forward_inputs import check_design, check_plan, day, digest, require, tidy
from forward_stats import (
    MIN_EVENTS,
    critical_t,
    detectable_effect,
    event_spread,
    normal_events,
    one_tail,
    power,
    required_events,
    simulate,
    spread_interval,
)

NORMAL_90 = 1.2815515655446004  # Standard normal quantile at 90%, for Poisson arrivals.
MAX_DRAWS = 20_000_000

ASSUMPTIONS = [
    "Outcomes inside one event are equally correlated. Different events are independent. Trades "
    "that overlap in time or share one market move belong to one event.",
    "Events have the declared size. Unequal sizes change the count.",
    "The effect and the spread stay the same during the whole test. The spread interval covers "
    "sampling error in the history, not a change of market.",
    "Event means are close to normal. With rare large losses the false alarm rate can be several "
    "times higher than shown.",
    "Missed records remove whole events at random. If bad outcomes go missing more often, no "
    "sample size repairs the result.",
    "The alpha is divided equally by looks times strategies (Bonferroni). This is cautious.",
    "Calendar time runs to the last needed signal. Add the holding period.",
]
RULES = [
    ["STOP_RISK_LIMIT", "a declared risk limit is exceeded", "Stop and review the strategy."],
    [
        "REPAIR_DATA",
        "a risk metric is not reported, or complete records are below the minimum overall or in "
        "a finished time window",
        "Recover the records. If that is impossible, close the test as unanswered or amend the "
        "plan before seeing outcomes. No test is made.",
    ],
    [
        "KEEP_COLLECTING",
        "no look is due, or the due look does not decide",
        "Continue recording under the same rules. No estimate is shown between looks.",
    ],
    [
        "NO_WORTHWHILE_EFFECT",
        "the confidence limit at a look excludes the worthwhile effect",
        "Stop this test. Reopen only under the declared conditions.",
    ],
    [
        "EFFECT_SUPPORTED",
        "the confidence limit at a look excludes zero",
        "Close the test and start a separate review. This never promotes a strategy.",
    ],
    [
        "EFFECT_AGAINST",
        "a two-sided test finds a negative effect",
        "Stop this test. Reopen only under the declared conditions.",
    ],
    [
        "TOO_FEW_OBSERVATIONS",
        "the maximum time has passed before the next look",
        "Close as unanswered, or amend the plan before seeing outcomes.",
    ],
    [
        "INCONCLUSIVE",
        "the last look does not decide",
        "Close as unanswered. This does not show that there is no effect.",
    ],
]
DENOMINATORS = {
    "eligible_signals": "Every signal the frozen rules produce, including missed ones.",
    "decision_rate": "(closed + open + unfilled) / eligible signals",
    "fill_rate": "(closed + open) / (closed + open + unfilled)",
    "complete_rate": "closed / (eligible signals - open)",
    "independent_events": "Distinct events with a closed signal and no open one.",
}


def _timing(design, parent):
    start = day(design["observation_start"], "observation_start")
    late = start <= day(design["prepared_on"], "prepared_on")
    reasons = []
    if design["outcomes_seen"]:
        reasons.append("outcomes were seen before this plan was written")
    for period in design["history"]["periods"]:
        if period["used_for_selection"] and day(period["end"], "period") >= start:
            reasons.append(f"observation overlaps selection data ending {period['end']}")
    if parent and parent["timing"]["label"] == "RETROSPECTIVE":
        reasons.append("the amended plan was retrospective")
    if late and not parent:
        reasons.append("observation starts on or before the day the plan was prepared")
    if reasons:
        return {"label": "RETROSPECTIVE", "reasons": reasons}
    if late:
        reasons.append("amended after the start, before outcomes were seen")
        return {"label": "AMENDED_DURING_OBSERVATION", "reasons": reasons}
    return {"label": "PROSPECTIVE", "reasons": []}


def _amends(design, parent):
    if parent is None:
        require(design["amendment_reason"] is None, "amendment_reason needs --amends")
        return 1, None
    check_plan(parent)
    old = parent["design"]
    require(design["amendment_reason"], "an amendment needs amendment_reason")
    for key in ("plan_id", "observation_start"):
        require(old[key] == design[key], f"an amendment keeps the same {key}")
    require(old["prepared_on"] <= design["prepared_on"], "amendment is dated before the plan")
    skip = ("prepared_on", "amendment_reason")
    changed = {
        key: {"before": old[key], "after": design[key]}
        for key in design
        if key not in skip and old[key] != design[key]
    }
    require(changed, "the amendment changes nothing")
    return parent["version"] + 1, {"plan_sha256": parent["plan_sha256"], "changed": changed}


class _Sample:
    """Counts and calendar for one set of assumptions."""

    def __init__(self, design, **changes):
        sampling, test = design["sampling"], design["test"]
        self.size = sampling["cluster_size"]
        self.correlation = changes.get("correlation", sampling["correlation"]) or 0
        self.signals = changes.get("signals", sampling["signals_per_week"])
        self.complete = changes.get("complete", sampling["complete_rate"])
        self.effect = changes.get("effect", design["effects"]["worthwhile"])
        self.sd = event_spread(
            changes.get("spread", design["history"]["spread"]), self.size, self.correlation
        )
        self.alpha = test["alpha"] / (test["strategies_tested"] * len(test["looks"]))
        self.target, self.alternative = test["power"], test["alternative"]

    def required(self):
        return required_events(self.effect, self.sd, self.alpha, self.target, self.alternative)

    def weeks(self, events):
        return events * self.size / (self.signals * self.complete)

    def available(self, weeks):
        # The small term keeps an exact division from losing one event to rounding.
        return math.floor(weeks * self.signals * self.complete / self.size + 1e-9)

    def power(self, events):
        return power(events, self.effect, self.sd, self.alpha, self.alternative)


def _counts(sample, events):
    wobble = NORMAL_90 * math.sqrt(events)
    return {
        "independent_events": events,
        "complete_trades": events * sample.size,
        "eligible_signals": math.ceil(events * sample.size / sample.complete - 1e-9),
        "weeks": sample.weeks(events),
        "weeks_80_percent_range": [
            sample.weeks(max(0, events - wobble)),
            sample.weeks(events + wobble),
        ],
    }


def _requirement(design, sample):
    spread = design["history"]["spread"]
    interval = spread_interval(spread, design["history"]["independent_events"])
    ends = [_Sample(design, spread=x) for x in interval]
    needed = [s.required() for s in ends]
    raw = normal_events(sample.effect, sample.sd, sample.alpha, sample.target, sample.alternative)
    return {
        **_counts(sample, sample.required()),
        "normal_formula_events": raw,
        "spread_95_percent_interval": interval,
        "events_for_spread_interval": needed,
        "weeks_for_spread_interval": [s.weeks(n) for s, n in zip(ends, needed)],
    }


def _sensitivity(design, planned):
    sampling, history = design["sampling"], design["history"]
    cases = [
        ("as planned", {}),
        ("20% fewer complete records", {"complete": sampling["complete_rate"] * 0.8}),
        ("half the signals", {"signals": sampling["signals_per_week"] / 2}),
        ("spread 25% higher", {"spread": history["spread"] * 1.25}),
        ("weaker effect", {"effect": design["effects"]["weaker"]}),
    ]
    if sampling["cluster_size"] > 1:
        higher = min(1, sampling["correlation"] + 0.2)
        cases.append((f"correlation {higher:g}", {"correlation": higher}))
    rows = []
    for name, change in cases:
        sample = _Sample(design, **change)
        needed = sample.required()
        events = min(planned["independent_events"], sample.available(planned["weeks"]))
        rows.append(
            {
                "case": name,
                "events_needed": needed,
                "weeks_needed": sample.weeks(needed),
                "events_by_planned_end": events,
                "power_at_planned_end": sample.power(events),
            }
        )
    return rows


def _gaps(design):
    """Reasons why the inputs cannot support any count."""
    history, sampling = design["history"], design["sampling"]
    out = []
    if history["spread"] is None:
        out.append("The spread of outcomes is unknown. No count can be calculated without it.")
    if history["independent_events"] < MIN_EVENTS:
        out.append(
            f"The history has {history['independent_events']} independent events. Below "
            f"{MIN_EVENTS} the spread is too uncertain: even at {MIN_EVENTS} the count can be "
            "wrong by a factor of two."
        )
    if sampling["cluster_size"] > 1 and sampling["correlation"] is None:
        out.append("The correlation inside an event is unknown. Use 1 for the cautious limit.")
    return out


def _warnings(design, body):
    out = []
    sampling, effects = design["sampling"], design["effects"]
    if sampling["cluster_size"] > 1 and sampling["correlation"] == 0:
        out.append("Trades inside an event are treated as independent (correlation 0).")
    if sampling["complete_rate"] < design["coverage"]["minimum_complete_rate"]:
        out.append("The expected complete rate is below the minimum this plan demands.")
    if effects["historical"] is None:
        out.append("No historical estimate was supplied. That scenario is not simulated.")
    elif any(p["used_for_selection"] for p in design["history"]["periods"]):
        out.append(
            "The historical estimate comes from data used for selection and is probably too high."
        )
    required = body["requirement"]
    if required["normal_formula_events"] < MIN_EVENTS - 2:
        out.append(f"The count was raised to the minimum of {MIN_EVENTS} independent events.")
    if required["weeks_for_spread_interval"][1] > sampling["max_weeks"]:
        out.append(
            "At the upper end of the spread interval the test does not fit the maximum time."
        )
    return out


def _looks(design, sample, events):
    start = day(design["observation_start"], "observation_start")
    looks = []
    for number, share in enumerate(design["test"]["looks"], 1):
        count = math.ceil(share * events - 1e-9)
        require(
            count >= MIN_EVENTS,
            f"look {number} has {count} independent events, below {MIN_EVENTS}. "
            f"Use a share of at least {MIN_EVENTS / events:.3f}",
        )
        weeks = sample.weeks(count)
        looks.append(
            {
                "look": number,
                "independent_events": count,
                "weeks": weeks,
                "expected_date": (start + timedelta(days=math.ceil(weeks * 7))).isoformat(),
                "critical_t": critical_t(one_tail(sample.alpha, sample.alternative), count - 1),
            }
        )
    require(len({look["independent_events"] for look in looks}) == len(looks), "two looks coincide")
    return looks


def _simulation(design, sample, looks):
    counts = [look["independent_events"] for look in looks]
    draws = counts[-1] * sample.size * design["simulations"]
    require(
        draws <= MAX_DRAWS,
        f"{draws} simulated trades exceed {MAX_DRAWS}. Lower simulations or max_weeks",
    )
    setup = {
        "size": sample.size,
        "correlation": sample.correlation,
        "alternative": sample.alternative,
        "spread": design["history"]["spread"],
        "alpha_per_test": sample.alpha,
        "worthwhile": design["effects"]["worthwhile"],
    }
    names = ("weaker", "worthwhile", "historical")
    effects = {"no effect": 0}
    effects.update({k: design["effects"][k] for k in names if design["effects"][k] is not None})
    result = simulate(counts, setup, effects, runs=design["simulations"], seed=design["seed"])
    return {"runs": design["simulations"], "seed": design["seed"], **result}


def _size(design):
    gaps = _gaps(design)
    empty = {"requirement": None, "planned": None, "looks": [], "simulation": None}
    if gaps:
        return {**empty, "status": "NO_ESTIMATE", "reasons": gaps, "sensitivity": []}
    sample = _Sample(design)
    required = _requirement(design, sample)
    available = sample.available(design["sampling"]["max_weeks"])
    needed = required["independent_events"]
    body = {**empty, "requirement": required, "sensitivity": [], "status": "READY", "reasons": []}
    if available < needed:
        body["status"] = "UNDERPOWERED"
        body["reasons"].append(
            f"{design['sampling']['max_weeks']} weeks give {available} independent events. "
            f"The worthwhile effect needs {needed}."
        )
    if available < MIN_EVENTS:
        body["status"] = "TOO_FEW_EVENTS"
        body["reasons"].append(f"Below {MIN_EVENTS} independent events this plan makes no test.")
        return body
    events = min(needed, available)
    planned = _counts(sample, events)
    planned["power_for_worthwhile_effect"] = sample.power(events)
    planned["detectable_effect"] = detectable_effect(
        events, sample.sd, sample.alpha, sample.target, sample.alternative
    )
    body["planned"] = planned
    body["looks"] = _looks(design, sample, events)
    body["simulation"] = _simulation(design, sample, body["looks"])
    body["sensitivity"] = _sensitivity(design, planned)
    return body


def make_plan(design, parent=None):
    check_design(design)
    version, amends = _amends(design, parent)
    body = _size(design)
    test = design["test"]
    tests = test["strategies_tested"] * len(test["looks"])
    plan = {
        "schema": "forward_test_plan/1.0",
        "version": version,
        "amends": amends,
        "design": design,
        "design_sha256": digest(design),
        "timing": _timing(design, parent),
        **tidy(body),
        "alpha_per_test": tidy(test["alpha"] / tests),
        "warnings": _warnings(design, body) if body["requirement"] else [],
        "assumptions": ASSUMPTIONS,
        "denominators": DENOMINATORS,
        "rules": [dict(zip(("state", "when", "action"), rule)) for rule in RULES],
        "authorization": "RESEARCH_ONLY",
    }
    plan["plan_sha256"] = digest(plan)
    return plan


def journal_event(plan):
    """A note for the journal. It registers no trial and no run, because none exists yet."""
    design = plan["design"]
    pin = {"plan_sha256": plan["plan_sha256"], "design_sha256": plan["design_sha256"]}
    if plan["amends"]:
        pin["amends_plan_sha256"] = plan["amends"]["plan_sha256"]
    name = f"Forward test plan {design['plan_id']} version {plan['version']}"
    return {
        "type": "note",
        "source": {
            "kind": "manual_entry",
            "tool": "forward-test-designer",
            "tool_version": "1.0",
        },
        "payload": {
            "note_id": f"ftd-{plan['plan_sha256'][:24]}",
            "target_id": design["revision_id"],
            "text": f"{name}: {plan['timing']['label']}, {plan['status']}. Design only.",
            "extra": pin,
        },
    }
