"""Evaluate comparisons on session-aligned measurements. Never impute a truth value."""

from __future__ import annotations

import hashlib
import operator
from collections import Counter
from datetime import datetime

from sig_catalog import compile_catalog
from sig_common import canonical, parse_json, read_file, require
from sig_indicators import evaluate_feature
from sig_panel import load_panel

_COMPARISONS = {
    "gt": operator.gt,
    "gte": operator.ge,
    "lt": operator.lt,
    "lte": operator.le,
    "eq": operator.eq,
    "ne": operator.ne,
}
_CROSSING = ("cross_above", "cross_below")


def load_study(path):
    study = parse_json(read_file(path, "study", 2 * 1024 * 1024), "study")
    catalog = compile_catalog(study)
    panel = load_panel(path.parent, study["panel"], catalog["decision_clock"])
    cells = len(panel.sessions) * len(panel.instruments)
    require(
        cells * len(catalog["conditions"]) <= 1_000_000,
        "conditions: exceeds one million instrument-session comparisons",
    )
    features = catalog["features"]
    require(
        len(panel.sessions) * len(features) <= 500_000,
        "blueprint.features: exceeds 500000 measurements per instrument",
    )
    work = sum(1 if f["card_id"] == "I-RSI" else f["lookback_bars"] for f in features.values())
    require(work * cells <= 100_000_000, "blueprint.features: reduce grid or windows")
    return catalog, panel


def _timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _compare(op, current, previous=None):
    for pair in (current, previous):
        if pair is not None:
            for sample in pair:
                if sample["reason"] != "OK":
                    return "UNKNOWN", sample["reason"]
    x, y = [s["value"] for s in current]
    if op in _CROSSING:
        if previous is None:
            return "UNKNOWN", "NO_PREVIOUS"
        a, b = [s["value"] for s in previous]
        result = (a <= b and x > y) if op == "cross_above" else (a >= b and x < y)
    else:
        result = _COMPARISONS[op](x, y)
    return ("TRUE" if result else "FALSE"), "OK"


def _pair(series, condition, i):
    right = condition["right"]
    if isinstance(right, str):
        rhs = series[right][i]
    else:
        rhs = {
            "value": right["value"],
            "reason": "OK",
            "start": None,
            "end": None,
            "latest_input_available_at": None,
        }
    return series[condition["left"]][i], rhs


def _window(samples, sessions):
    windows = [s for s in samples if s["start"] is not None]
    if not windows:
        return None
    return {
        "first_session": sessions[min(s["start"] for s in windows)]["session"],
        "last_session": sessions[max(s["end"] for s in windows)]["session"],
    }


def _latest(samples):
    times = [s["latest_input_available_at"] for s in samples if s["latest_input_available_at"]]
    return max(times, key=_timestamp, default=None)


def _trace(panel, sid, index, feature, sample):
    """Expose only observations available by this exact decision, including for crossings."""
    sources = []
    decision = _timestamp(panel.sessions[index]["decision_at"])
    if sample["start"] is not None:
        for j in range(sample["start"], sample["end"] + 1):
            bar = panel.bars[sid][j]
            item = {"session": panel.sessions[j]["session"]}
            if bar is None:
                item["reason"] = "MISSING_SESSION"
            elif bar["available_dt"] > decision:
                item["reason"] = "LATE_INPUT"
            else:
                item.update({k: bar[k] for k in feature["inputs"]})
                item.update(observed_at=bar["observed_at"], available_at=bar["available_at"])
            sources.append(item)
    return {
        "feature_id": feature["id"],
        "output": feature["output"],
        "value": sample["value"],
        "reason": sample["reason"],
        "sources": sources,
    }


def _explanation(panel, sid, features, condition, index, pair):
    lhs = _trace(panel, sid, index, features[condition["left"]], pair[0])
    right = condition["right"]
    rhs = _trace(panel, sid, index, features[right], pair[1]) if isinstance(right, str) else right
    return {"decision_at": panel.sessions[index]["decision_at"], "left": lhs, "right": rhs}


def _row(panel, sid, index, catalog, series, condition, explain=False):
    current = _pair(series, condition, index)
    op = condition["operator"]
    previous = None
    if op in _CROSSING and index > 0 and panel.members[sid][index - 1]:
        # The prior comparison is frozen at its OWN decision. A delayed input
        # arriving today cannot repair it retrospectively.
        previous = _pair(series, condition, index - 1)
    state, reason = _compare(op, current, previous)
    samples = current + (previous or ())
    session = panel.sessions[index]
    feature = catalog["features"][condition["left"]]
    row = {
        "instrument_id": sid,
        "session": session["session"],
        "decision_at": session["decision_at"],
        "signal_id": condition["id"],
        "rule_id": condition["rule_id"],
        "operator": op,
        "value": current[0]["value"],
        "threshold": current[1]["value"],
        "unit": feature["output_unit"],
        "numeric_scale": feature["numeric_scale"],
        "source_window": _window(samples, panel.sessions),
        "latest_input_available_at": _latest(samples),
        "state": state,
        "reason": reason,
    }
    if previous is not None:
        row["previous"] = {
            "decision_at": panel.sessions[index - 1]["decision_at"],
            "value": previous[0]["value"],
            "threshold": previous[1]["value"],
        }
    if explain:

        def describe(t, pair):
            return _explanation(panel, sid, catalog["features"], condition, t, pair)

        row["current_inputs"] = describe(index, current)
        if previous is not None:
            row["previous_inputs"] = describe(index - 1, previous)
    return row


def _series(catalog, panel, sid):
    return {
        key: evaluate_feature(f, panel.bars[sid], panel.sessions)
        for key, f in catalog["features"].items()
    }


def explain(catalog, panel, instrument, session, signal):
    require(instrument in panel.bars, "instrument: no such instrument")
    require(signal in catalog["conditions"], "signal: no such condition")
    dates = [s["session"] for s in panel.sessions]
    require(session in dates, "session: outside the declared calendar")
    t = dates.index(session)
    require(panel.members[instrument][t], "session: instrument outside dated membership")
    rule = catalog["conditions"][signal]
    row = _row(panel, instrument, t, catalog, _series(catalog, panel, instrument), rule, True)
    return {
        "schema_version": "signal-explanation/v1",
        "decision": row,
        "decision_clock": catalog["decision_clock"],
        "data_sha256": panel.digest,
    }


def rows(catalog, panel):
    for sid in panel.instruments:
        series = _series(catalog, panel, sid)
        for i, is_member in enumerate(panel.members[sid]):
            if is_member:
                for name in sorted(catalog["conditions"]):
                    yield _row(panel, sid, i, catalog, series, catalog["conditions"][name])


def evaluate(catalog, panel, out):
    """Stream the panel, then bind its exact bytes and rule catalog in the coverage file."""
    catalog_bytes = canonical(catalog) + b"\n"
    (out / "signal-catalog.json").write_bytes(catalog_bytes)
    states = {name: Counter(TRUE=0, FALSE=0, UNKNOWN=0) for name in sorted(catalog["conditions"])}
    reasons = Counter()
    digest = hashlib.sha256()
    count = 0
    with (out / "signals.jsonl").open("xb") as stream:
        for row in rows(catalog, panel):
            states[row["signal_id"]][row["state"]] += 1
            if row["state"] == "UNKNOWN":
                reasons[row["reason"]] += 1
            encoded = canonical(row) + b"\n"
            stream.write(encoded)
            digest.update(encoded)
            count += 1
    coverage = {
        "schema_version": "signal-coverage/v1",
        "panel_schema": catalog["panel_schema"],
        "research_only": True,
        "data_sha256": panel.digest,
        "catalog_sha256": hashlib.sha256(catalog_bytes).hexdigest(),
        "panel_sha256": digest.hexdigest(),
        "source_revision": panel.source_revision,
        "calendar": panel.calendar,
        "price_basis": panel.price_basis,
        "instruments": len(panel.instruments),
        "sessions": len(panel.sessions),
        "eligible_instrument_sessions": sum(flags.count(True) for flags in panel.members.values()),
        "row_count": count,
        "by_signal": states,
        "unknown_reasons": reasons,
        **panel.coverage,
    }
    (out / "coverage.json").write_bytes(canonical(coverage) + b"\n")
    return coverage
