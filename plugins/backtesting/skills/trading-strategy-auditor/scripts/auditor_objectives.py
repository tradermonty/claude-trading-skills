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
from datetime import date

DIRECTIONS = ("at_least", "at_most", "above", "below")
VERDICTS = ("met", "unmet", "indeterminate")
BINDING_FIELDS = ("period", "capital", "calendar", "cost_model")
MAX_ROWS = 50
MAX_OBJECTIVES = 20
MAX_STRESS = 20
MAX_ID = 64


def compare_objectives(declaration, scenarios):
    """Return the machine-readable table. Never raises on a bad declaration."""
    objectives, declaration_notes = _objectives(declaration)
    declared_before = _declared_before(declaration)
    rows = []
    for scenario in _scenarios(scenarios):
        rows.append(_row(objectives, scenario, declaration, declared_before, declaration_notes))
    meeting = 0
    for row in rows:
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
        "first_failure": _first_failure(declaration, rows),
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


def _objectives(declaration):
    raw = declaration.get("objectives") if isinstance(declaration, dict) else None
    notes = []
    if not isinstance(raw, list):
        return [], ["objectives_missing"]
    objectives = []
    for index, item in enumerate(raw[:MAX_OBJECTIVES]):
        parsed, reason = _objective_spec(item)
        if parsed is None:
            notes.append(f"objective[{index}]:{reason}")
            continue
        objectives.append(parsed)
    if len(raw) > MAX_OBJECTIVES:
        notes.append("objectives_truncated")
    return objectives, notes


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _objective_spec(item):
    if not isinstance(item, dict):
        return None, "not_an_object"
    ident = item.get("id")
    if not isinstance(ident, str) or not ident.strip() or len(ident) > MAX_ID:
        return None, "id"
    if item.get("direction") not in DIRECTIONS:
        return None, "direction"
    threshold = item.get("threshold")
    if not _finite(threshold):
        return None, "threshold"
    if not isinstance(item.get("positive_loss", False), bool):
        return None, "positive_loss"
    if item.get("positive_loss") and threshold < 0:
        return None, "threshold"
    unit = item.get("unit")
    if unit is not None and (not isinstance(unit, str) or not unit.strip() or len(unit) > MAX_ID):
        return None, "unit"
    return {
        "id": ident,
        "direction": item["direction"],
        "threshold": threshold,
        "unit": unit,
        "positive_loss": item.get("positive_loss") is True,
    }, None


def _row(objectives, scenario, declaration, declared_before, declaration_notes):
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
            "unknown": ["scenario"],
            "survives_required_stress": None,
            "rejected": False,
            "incomplete": True,
        }
    # A rejected or truncated objective is still part of the declared goal set.
    results, unknown = [], list(declaration_notes)
    for field in ("id", "run"):
        if not isinstance(scenario.get(field), str) or not scenario[field].strip():
            unknown.append(field)
    for objective in objectives:
        outcome = _objective(objective, scenario)
        results.append(outcome)
        unknown.extend(outcome["unknown"])
    date_note = _date_gap(scenario)
    if date_note:
        unknown.append(date_note)
    binding = _binding_gaps(scenario, declaration)
    unknown.extend(binding)
    stress, stress_unknown, stress_miss = _stress(scenario)
    unknown.extend(stress_unknown)
    rejected = scenario.get("rejected") is True
    incomplete = scenario.get("incomplete") is True
    if rejected:
        unknown.append("rejected")
    if incomplete:
        unknown.append("incomplete")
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
    elif not _finite(value) or (objective["positive_loss"] and value < 0):
        unknown.append(objective["id"] + ":value")
        value = None
    unit_note = _unit_gap(objective, scenario)
    if unit_note:
        unknown.append(unit_note)
    # The number is still scored when it is present. A unit clash stays in
    # ``unknown`` and blocks a pass, but it does not hide a known miss.
    margin = _margin(objective, value) if value is not None else None
    if margin is not None and not _finite(margin):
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
    if expected is None:
        return None
    metrics = scenario.get("metrics")
    if not isinstance(metrics, dict) or objective["id"] not in metrics:
        return None
    stated = scenario.get("units")
    if not isinstance(stated, dict):
        return objective["id"] + ":unit"
    if stated.get(objective["id"]) != expected:
        return objective["id"] + ":unit"
    return None


def _canonical_day(value):
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _date_gap(scenario):
    period = scenario.get("period")
    as_of = scenario.get("as_of")
    if not isinstance(period, dict):
        return "period"
    start, end = period.get("start"), period.get("end")
    if not _canonical_day(start) or not _canonical_day(end) or start > end:
        return "period"
    if not _canonical_day(as_of) or end > as_of:
        return "period:as_of"
    return None


def _binding_gaps(scenario, declaration):
    """A row may be compared only under the conditions the declaration fixed."""
    required = declaration.get("conditions") if isinstance(declaration, dict) else None
    if not isinstance(required, dict):
        return ["conditions"]
    gaps = []
    for field in BINDING_FIELDS:
        if (
            field not in required
            or required[field] is None
            or scenario.get(field) != required[field]
        ):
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
    if stress_miss and not unknown:
        return "unmet"
    if unknown or any(item["met"] is None for item in results):
        return "indeterminate"
    return "met"


def _stress(scenario):
    """Return (survives, unknown fields, known miss).

    A case with ``met: false`` is a known miss. A case that does not say is a gap.
    """
    cases = scenario.get("stress")
    if cases is None:
        return None, [], False
    if not isinstance(cases, list):
        return None, ["stress"], False
    unknown = []
    known_miss = False
    for index, case in enumerate(cases[:MAX_STRESS]):
        if not isinstance(case, dict) or not isinstance(case.get("met"), bool):
            unknown.append(f"stress[{index}]")
            continue
        if case.get("met") is not True:
            known_miss = True
    if len(cases) > MAX_STRESS:
        unknown.append("stress_truncated")
    survives = not known_miss and not unknown
    return survives, unknown, known_miss


def _first_failure(declaration, rows):
    """First predeclared stress level that is missing or does not pass.

    Levels before it stay listed so a later reversal is not read as a trend.
    A missing level is a gap, not a failure that later levels can skip.
    """
    levels = declaration.get("stress_levels") if isinstance(declaration, dict) else None
    if not isinstance(levels, list):
        return None
    preceding = []
    for level in levels[:MAX_STRESS]:
        name = level if isinstance(level, str) else None
        seen = [row for row in rows if row["scenario"] == name]
        if not seen:
            return {"level": name, "reason": "missing", "preceding": preceding}
        row = seen[0]
        if row["verdict"] != "met" or row["survives_required_stress"] is False:
            reason = "stress" if row["verdict"] == "met" else row["verdict"]
            return {"level": name, "reason": reason, "preceding": preceding}
        preceding.append(name)
    return None
