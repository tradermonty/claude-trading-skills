"""Compare decision snapshots and derive conservative daily A2 evidence."""

from __future__ import annotations

from lookahead_inputs import digest, identifier, number, require, timestamp


def validate_reply(answer, job):
    """Partial returns or a different experiment cannot prove a historical change."""
    require(
        isinstance(answer, dict) and set(answer) == {"input_sha256", "seed", "records"},
        "missing or invalid response",
    )
    require(answer["input_sha256"] == job["input_sha256"], "input digest mismatch")
    seed = answer["seed"]
    require(type(seed) is int and seed == job["data"]["seed"], "seed mismatch")
    records = answer["records"]
    expected = [
        t for t in job["data"]["decision_times"] if timestamp(t) <= timestamp(job["end_at"])
    ]
    require(
        isinstance(records, list) and len(records) == len(expected),
        "incomplete or extra decision rows",
    )
    for when, row in zip(expected, records):
        require(
            isinstance(row, dict)
            and set(row) == {"at", "selection", "decision", "weights", "orders", "nav"},
            "invalid decision record",
        )
        require(when == row["at"], "misaligned decision times")
        selection = row["selection"]
        require(
            isinstance(selection, list)
            and all(identifier(s) for s in selection)
            and len(set(selection)) == len(selection),
            "invalid selection",
        )
        require(identifier(row["decision"]), "invalid decision")
        for field in ("weights", "orders"):
            values = row[field]
            require(
                isinstance(values, dict)
                and all(identifier(k) and number(v) for k, v in values.items()),
                "invalid " + field,
            )
        require(number(row["nav"]) and row["nav"] >= 1e-100, "NAV must be finite and positive")
    return records


def compare(baseline, test, tolerance):
    """Both lists have been validated against the frozen decision clock."""
    fields = ("selection", "decision", "orders", "weights", "nav")
    counts = dict.fromkeys(fields, 0)
    maxima = {"orders": 0.0, "weights": 0.0, "nav": 0.0, "nav_rel": 0.0}
    first = None
    changed_decisions = 0
    for index, new in enumerate(test):
        old = baseline[index]
        diffs = {key: old[key] != new[key] for key in fields[:3]}
        changed_decisions += int(any(diffs.values()))
        for field in ("weights", "orders"):
            left, right = old[field], new[field]
            diff = max(
                (abs(left.get(k, 0) - right.get(k, 0)) for k in left.keys() | right.keys()),
                default=0,
            )
            maxima[field] = max(maxima[field], diff)
            if field == "weights":
                diffs[field] = diff > tolerance["weight_abs"]
        nav_diff = abs(old["nav"] - new["nav"])
        maxima["nav"] = max(maxima["nav"], nav_diff)
        relative = nav_diff / old["nav"]
        maxima["nav_rel"] = max(maxima["nav_rel"], relative)
        diffs["nav"] = relative > tolerance["nav_rel"]
        for field, changed in diffs.items():
            if changed:
                counts[field] += 1
                if first is None:
                    first = {
                        "at": old["at"],
                        "field": field,
                        "baseline": old[field],
                        "test": new[field],
                    }
    return {
        "observations": len(test),
        "counts": counts,
        "first_change": first,
        "max_abs_diff": maxima,
        "decisions_changed": changed_decisions,
    }


def evidence(plan, case, baseline, test):
    """A2 1.0 requires the end to precede the cutoff by at least lag+1 sessions."""
    cutoff = timestamp(case["cutoff"]).date()
    i = next(i for i, t in enumerate(plan["decision_times"]) if timestamp(t).date() == cutoff)
    stop = i - plan["execution_lag_sessions"]
    if stop <= 0:
        return None
    result = compare(baseline, test[:stop], plan["tolerance"])
    first = result["first_change"]
    if case["first_change"] and not first:
        # Do not turn a near-boundary failure into clean daily evidence.
        return None
    return {
        "schema": "strategy_perturbation_evidence",
        "schema_version": "1.0",
        "run_id": plan["run_id"],
        "strategy_version": plan["strategy_version"],
        "execution": {
            "kind": "same_code_replay",
            **{k: plan[k] for k in ("runner", "runner_version", "seed")},
        },
        "cutoff_date": cutoff.isoformat(),
        "comparison_window": {"start": test[0]["at"][:10], "end": test[stop - 1]["at"][:10]},
        "execution_lag_sessions": plan["execution_lag_sessions"],
        "perturbation_method": case["method"],
        "perturbed_inputs": [case["input"]],
        "untested_inputs": sorted(set(plan["decision_inputs"]) - {case["input"]}),
        "tolerance": plan["tolerance"],
        "result": {
            "decisions_changed": result["decisions_changed"],
            "weights_changed": result["counts"]["weights"],
            "nav_changed": result["counts"]["nav"],
            "first_changed_date": first["at"][:10] if first else None,
            "max_abs_weight_diff": result["max_abs_diff"]["weights"],
            "max_abs_nav_rel_diff": result["max_abs_diff"]["nav_rel"],
        },
    }


def artifact(plan, key, doc):
    return {
        "id": key,
        "role": "perturbation_evidence",
        "path": key + ".json",
        "sha256": digest(doc),
        "producer": "lookahead-bias-tester",
        "producer_version": "1.0",
        "scope": {"run_id": plan["run_id"], "strategy_version": plan["strategy_version"]},
    }
