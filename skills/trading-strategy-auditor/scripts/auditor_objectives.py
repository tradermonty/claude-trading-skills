"""Optional comparison of declared objectives across frozen scenarios.

A row is met only when every declared objective clears its threshold on the
same scenario. A known miss is unmet. Anything required but absent, or a goal
declared after the results were seen, is indeterminate and can never pass.
The signed margin is headroom in the objective's own unit: positive means the
threshold is cleared. Drawdown keeps the auditor's positive-loss convention,
so a smaller drawdown is more headroom.

The comparison never reads or writes the audit disposition. Meeting every
objective does not authorize trading.
"""

from __future__ import annotations

import math
from collections import Counter

from auditor_series import parse_date

DIRECTIONS = ("at_least", "at_most", "above", "below")
VERDICTS = ("met", "unmet", "indeterminate")
MAX_ROWS = 50
MAX_OBJECTIVES = 20
MAX_STRESS = 20
MAX_ID = 64


def compare_objectives(declaration, scenarios, *, audit_as_of=None):
    """Return the machine-readable table. Never raises on a bad declaration."""
    objectives, declaration_notes = _objectives(declaration)
    declared_before = _declared_before(declaration)
    levels = declaration.get("stress_levels", []) if isinstance(declaration, dict) else []
    if (
        not isinstance(levels, list)
        or len(levels) > MAX_STRESS
        or not all(_name(x) for x in levels)
        or len(set(levels)) != len(levels)
    ):
        declaration_notes.append("stress_levels_invalid")
        levels = []
    if isinstance(scenarios, list) and len(scenarios) > MAX_ROWS:
        declaration_notes.append("scenarios_truncated")
    cases = _scenarios(scenarios)
    counts = {
        field: Counter(
            case[field] for case in cases if isinstance(case, dict) and _name(case.get(field))
        )
        for field in ("id", "run")
    }
    rows = []
    meeting = 0
    for scenario in cases:
        # An invalid or truncated requirement must block a pass, even when
        # every objective that remains can be scored.
        gaps = list(declaration_notes)
        if isinstance(scenario, dict):
            for field, tally in counts.items():
                key = scenario.get(field)
                if not _name(key) or tally[key] != 1:
                    gaps.append(field)
            gaps.extend(_binding_gaps(scenario, declaration, audit_as_of))
        row = _row(objectives, scenario, declared_before, gaps)
        rows.append(row)
        if row["verdict"] == "met":
            meeting += 1
    return {
        "schema": "trading_strategy_objective_comparison",
        "schema_version": "1.0",
        "declared_before_results": declared_before,
        "exploratory": declared_before is not True,
        "objectives": [item["id"] for item in objectives],
        "rows": rows,
        "meeting_all": meeting,
        "first_failure": _first_failure(levels, rows),
        "notes": declaration_notes,
        "affects_disposition": False,
        "trade_authorization": "NOT_AUTHORIZED",
    }


def _declared_before(declaration):
    if not isinstance(declaration, dict):
        return None
    value = declaration.get("declared_before_results")
    return value if isinstance(value, bool) else None


def _scenarios(scenarios):
    if not isinstance(scenarios, list):
        return []
    return list(scenarios[:MAX_ROWS])


def _name(value):
    return isinstance(value, str) and 0 < len(value) <= MAX_ID and value == value.strip()


def _number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _objectives(declaration):
    raw = declaration.get("objectives") if isinstance(declaration, dict) else None
    notes = []
    if not isinstance(raw, list) or not raw:
        return [], ["objectives_missing"]
    objectives = []
    seen = set()
    for index, item in enumerate(raw[:MAX_OBJECTIVES]):
        parsed, reason = _objective_spec(item)
        if parsed is None:
            notes.append(f"objective[{index}]:{reason}")
        elif parsed["id"] in seen:
            notes.append(f"objective[{index}]:duplicate_id")
        else:
            seen.add(parsed["id"])
            objectives.append(parsed)
    if len(raw) > MAX_OBJECTIVES:
        notes.append("objectives_truncated")
    return objectives, notes


def _objective_spec(item):
    if not isinstance(item, dict):
        return None, "not_an_object"
    ident = item.get("id")
    if not _name(ident):
        return None, "id"
    if item.get("direction") not in DIRECTIONS:
        return None, "direction"
    loss = item.get("positive_loss", False)
    if not isinstance(loss, bool):
        return None, "positive_loss"
    threshold = item.get("threshold")
    if not _number(threshold) or (loss and threshold < 0):
        return None, "threshold"
    unit = item.get("unit")
    if not _name(unit):
        return None, "unit"
    return {
        "id": ident,
        "direction": item["direction"],
        "threshold": threshold,
        "unit": unit,
        "positive_loss": loss,
    }, None


def _row(objectives, scenario, declared_before, unknown):
    if not isinstance(scenario, dict):
        return {
            "scenario": None,
            "run": None,
            "period": None,
            "capital": None,
            "calendar": None,
            "cost_model": None,
            "verdict": "indeterminate",
            "objectives": [],
            "unknown": ["scenario", *unknown],
            "survives_required_stress": None,
            "rejected": False,
            "incomplete": True,
        }
    results = []
    for objective in objectives:
        outcome = _objective(objective, scenario)
        results.append(outcome)
        unknown.extend(outcome["unknown"])
    stress, stress_unknown, stress_miss = _stress(scenario)
    unknown.extend(stress_unknown)
    rejected = scenario.get("rejected") is True
    incomplete = scenario.get("incomplete") is True
    for flag in ("rejected", "incomplete"):
        if scenario.get(flag, False) is not False:
            unknown.append(flag)
    if declared_before is not True:
        for item in results:
            item["met"] = None
    elif unknown:
        for item in results:
            if item["met"] is True:
                item["met"] = None
    return {
        "scenario": _label(scenario.get("id")),
        "run": _label(scenario.get("run")),
        "period": _label(scenario.get("period")),
        "capital": _label(scenario.get("capital")),
        "calendar": _label(scenario.get("calendar")),
        "cost_model": _label(scenario.get("cost_model")),
        "verdict": _verdict(results, unknown, declared_before, stress_miss),
        "objectives": results,
        "unknown": unknown,
        "survives_required_stress": stress,
        "rejected": rejected,
        "incomplete": incomplete,
    }


def _label(value):
    if value is None:
        return None
    if isinstance(value, dict):
        start, end = value.get("start"), value.get("end")
        if isinstance(start, str) and isinstance(end, str):
            return f"{start}..{end}"
        return None
    if isinstance(value, list):
        return None
    text = str(value)
    return text if len(text) <= 200 else text[:200]


def _objective(objective, scenario):
    value, present = _value(scenario, objective["id"])
    unknown = []
    if not present:
        unknown.append(objective["id"])
    elif not _number(value) or (objective["positive_loss"] and value < 0):
        unknown.append(objective["id"] + ":value")
        value = None
    unit_note = _unit_gap(objective, scenario)
    if unit_note:
        unknown.append(unit_note)
    # The number is still scored when it is present. A unit clash stays in
    # ``unknown`` and blocks a pass, but it does not hide a known miss.
    margin = _margin(objective, value) if value is not None else None
    if margin is not None and not _number(margin):
        unknown.append(objective["id"] + ":margin")
        margin = None
    met = _clears(objective, margin) if margin is not None else None
    return {
        "id": objective["id"],
        "value": value,
        "threshold": objective["threshold"],
        "direction": objective["direction"],
        "unit": objective["unit"],
        "margin": margin,
        "met": met,
        "unknown": list(unknown),
    }


def _value(scenario, objective_id):
    metrics = scenario.get("metrics")
    if not isinstance(metrics, dict) or objective_id not in metrics:
        return None, False
    return metrics[objective_id], True


def _unit_gap(objective, scenario):
    """A unit is comparable only when both sides state the same one.

    A metric that is absent is reported on its own. Adding a unit gap there
    would name evidence the row does not contain.
    """
    expected = objective["unit"]
    metrics = scenario.get("metrics")
    if not isinstance(metrics, dict) or objective["id"] not in metrics:
        return None
    stated = scenario.get("units")
    if not isinstance(stated, dict):
        return objective["id"] + ":unit"
    if stated.get(objective["id"]) != expected:
        return objective["id"] + ":unit"
    return None


def _binding_gaps(scenario, declaration, audit_as_of):
    """Validate both the shared conditions and this row's dated evidence."""
    required = declaration.get("conditions") if isinstance(declaration, dict) else None
    if not isinstance(required, dict):
        required = {}
    gaps = []
    period = scenario.get("period")
    start = parse_date(period.get("start")) if isinstance(period, dict) else None
    end = parse_date(period.get("end")) if isinstance(period, dict) else None
    if not start or not end or start >= end or period != required.get("period"):
        gaps.append("period")
    as_of = parse_date(scenario.get("as_of"))
    if not as_of or (audit_as_of is not None and as_of > audit_as_of):
        gaps.append("as_of")
    elif end and end > as_of:
        gaps.append("period:as_of")
    capital, bound = scenario.get("capital"), required.get("capital")
    if not _number(capital) or capital <= 0 or not _number(bound) or capital != bound:
        gaps.append("capital")
    for field in ("calendar", "cost_model"):
        if not _name(scenario.get(field)) or scenario[field] != required.get(field):
            gaps.append(field)
    return gaps


def _margin(objective, value):
    """Headroom in the objective's unit. Positive means the threshold is cleared.

    Drawdown keeps the auditor's positive-loss convention: the stored value is
    the loss, and ``at_most`` asks for a smaller loss. ``positive_loss`` records
    that convention. The direction alone decides the sign, so the loss is not
    flipped a second time.
    """
    if objective["direction"] in ("at_most", "below"):
        return objective["threshold"] - value
    return value - objective["threshold"]


def _clears(objective, margin):
    if objective["direction"] in ("above", "below"):
        return margin > 0
    return margin >= 0


def _verdict(results, unknown, declared_before, stress_miss):
    if declared_before is not True:
        return "indeterminate"
    if not results:
        return "indeterminate"
    # A recorded objective miss is decisive. A required stress case that is
    # known to fail is a miss too. Other gaps block a pass without hiding it.
    if any(item["met"] is False for item in results):
        return "unmet"
    if stress_miss:
        return "unmet"
    if unknown or any(item["met"] is None for item in results):
        return "indeterminate"
    return "met"


def _stress(scenario):
    """Return (survives, unknown fields, known miss).

    A case with ``met: false`` is a known miss. A case that does not say is a gap.
    """
    if "stress" not in scenario:
        return None, [], False
    cases = scenario["stress"]
    if not isinstance(cases, list) or not cases:
        return False, ["stress"], False
    unknown = []
    known_miss = False
    ids, runs = set(), set()
    for index, case in enumerate(cases[:MAX_STRESS]):
        # A reported failure is decisive even when the run reference is missing.
        if isinstance(case, dict) and case.get("met") is False:
            known_miss = True
        if (
            not isinstance(case, dict)
            or not _name(case.get("id"))
            or not _name(case.get("run"))
            or case["id"] in ids
            or case["run"] in runs
            or case["run"] == scenario.get("run")
            or not isinstance(case.get("met"), bool)
        ):
            unknown.append(f"stress[{index}]")
            continue
        ids.add(case["id"])
        runs.add(case["run"])
    if len(cases) > MAX_STRESS:
        unknown.append("stress_truncated")
    survives = not known_miss and not unknown
    return survives, unknown, known_miss


def _first_failure(levels, rows):
    """First predeclared stress level that is missing or does not pass.

    Levels before it stay listed so a later reversal is not read as a trend.
    A missing level is a gap, not a failure that later levels can skip.
    """
    preceding = []
    for name in levels:
        seen = [row for row in rows if row["scenario"] == name]
        if not seen:
            return {"level": name, "reason": "missing", "preceding": preceding}
        row = seen[0]
        if row["verdict"] != "met" or row["survives_required_stress"] is False:
            reason = "stress" if row["verdict"] == "met" else row["verdict"]
            return {"level": name, "reason": reason, "preceding": preceding}
        preceding.append(name)
    return None
