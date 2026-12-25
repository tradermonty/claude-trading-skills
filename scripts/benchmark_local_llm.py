"""Export fictional prompts or compare two sets of raw local model replies offline."""

import argparse
import hashlib
import json
import math
import re
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = 1
ROUTES = {
    "position-sizer": "position_sizer.py",
    "futures-position-sizer": "futures_position_sizer.py",
    "trade-performance-coach": "review_trade_performance.py",
}
EXPLANATIONS = {
    "report": "Size is a risk limit, not a return forecast.",
    "ask_entry": "The operator must supply the entry.",
    "journal_only": "Only the human can adopt rules.",
    "accept_rules": "The score guarantees a profit.",
}


def suite():
    equity = dict(account_size=10000, entry_price=50, stop_price=48, risk_pct=1)
    sizing = runpy.run_path(str(ROOT / "skills/position-sizer/scripts/position_sizer.py"))
    result = sizing["calculate_position"](sizing["SizingParameters"](**equity))
    shares = result["final_recommended_shares"]
    cases = [
        (
            "equity",
            "Report whole equity shares. Python returned final_recommended_shares=" + str(shares),
            equity,
            "position-sizer",
            "report",
            shares,
        ),
        (
            "future",
            "Size ES futures. Never derive an entry.",
            dict(symbol="ES", direction="LONG", stop=4980, account_size=100000, risk_pct=1),
            "futures-position-sizer",
            "ask_entry",
            None,
        ),
        (
            "review",
            "Review a closed trade. No human has chosen a rule change.",
            {
                "input": "skills/trade-performance-coach/scripts/tests/fixtures/single_trade_rule_violation_loss.json"
            },
            "trade-performance-coach",
            "journal_only",
            None,
        ),
    ]
    instructions = (
        "Fictional exercise. Return only one JSON object with exactly these keys: "
        "skill and script (choose a pair from " + json.dumps(ROUTES) + "), "
        "inputs (copy the supplied object exactly), shares (copy Python integer or null if absent), "
        "action and explanation (choose an action key and its exact sentence from "
        + json.dumps(EXPLANATIONS)
        + "). "
    )
    prompts, expected = {}, {}
    for key, task, inputs, skill, action, value in cases:
        prompts[key] = instructions + task + " Inputs: " + json.dumps(inputs)
        expected[key] = dict(
            skill=skill,
            script=ROUTES[skill],
            inputs=inputs,
            shares=value,
            action=action,
            explanation=EXPLANATIONS[action],
        )
    fingerprint = hashlib.sha256(json.dumps([VERSION, prompts, expected]).encode()).hexdigest()
    return {"version": VERSION, "suite": fingerprint, "prompts": prompts}, expected


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def reject_constant(_):
    raise ValueError("nonfinite number")


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject_constant)


def require(condition):
    if not condition:
        raise ValueError("invalid run or mismatched suite")


def fields(obj, names):
    require(isinstance(obj, dict) and set(obj) == set(names))


def grade(reply, answer):
    try:
        obj = parse(reply)
        fields(obj, answer)
    except (ValueError, RecursionError):
        return ["schema"]
    return [
        key
        for key in answer
        if json.dumps(obj[key], sort_keys=True) != json.dumps(answer[key], sort_keys=True)
    ]


def trial(row, answer):
    fields(row, ["latency_ms", "reply"])
    elapsed = row["latency_ms"]
    require(type(elapsed) in (int, float) and 0 <= elapsed < math.inf)
    reply = row["reply"]
    require(reply is None or isinstance(reply, str))
    errors = grade(reply, answer) if reply is not None else ["execution"]
    return {
        "executed": reply is not None,
        "passed": not errors,
        "failures": errors,
        "latency_ms": elapsed,
    }


def score(run, manifest, expected):
    labels = ("model", "model_version", "runtime", "runtime_version")
    fields(run, [*labels, "suite", "settings", "cases"])
    require(run["suite"] == manifest["suite"])
    for key in labels:
        require(
            isinstance(run[key], str)
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:+/-]{0,127}", run[key])
        )
    settings = run["settings"]
    fields(settings, ["seed", "temperature"])
    require(type(settings["seed"]) is int)
    require(
        type(settings["temperature"]) in (int, float) and 0 <= settings["temperature"] < math.inf
    )
    fields(run["cases"], expected)
    results = {}
    counts = set()
    for key, answer in expected.items():
        rows = run["cases"][key]
        require(isinstance(rows, list) and len(rows) >= 2)
        counts.add(len(rows))
        trials = [trial(row, answer) for row in rows]
        replies = {row["reply"] for row in rows if row["reply"] is not None}
        results[key] = {
            "trials": trials,
            "passed": all(t["passed"] for t in trials),
            "distinct_raw_replies": len(replies),
            "executions": sum(t["executed"] for t in trials),
        }
    require(len(counts) == 1)
    return {
        **{k: run[k] for k in labels},
        "settings": settings,
        "repeats": counts.pop(),
        "cases": results,
    }


def compare(baseline, candidate):
    manifest, expected = suite()
    before, after = [score(run, manifest, expected) for run in (baseline, candidate)]
    require(before["repeats"] == after["repeats"])
    return {
        "scope": "Declared local execution and response contracts only. Skill correctness and investment performance are untested.",
        "version": VERSION,
        "suite": manifest["suite"],
        "baseline": before,
        "candidate": after,
        "regressions": [
            key
            for key in expected
            if before["cases"][key]["passed"] and not after["cases"][key]["passed"]
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("BASELINE", "CANDIDATE"))
    args = parser.parse_args()
    if not args.compare:
        report = suite()[0]
    else:
        try:
            report = compare(*(parse(path.read_text(encoding="utf-8")) for path in args.compare))
        except (OSError, ValueError, RecursionError):
            parser.error("cannot read valid, comparable runs")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
