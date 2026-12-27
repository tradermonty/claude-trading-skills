#!/usr/bin/env python3
"""Offline decision invariance checks. No runner is ever loaded from a file."""

from __future__ import annotations

import argparse
import sys
from copy import deepcopy
from pathlib import Path

from lookahead_compare import artifact, compare, evidence, validate_reply
from lookahead_inputs import cases, digest, encode, history, prepare, read, require, timestamp


def demo(data, end_at):
    """Fictional single purchase. Fill the previous order at the next fixed open."""
    require(
        set(data["decision_inputs"]) == {"close_price"} and data["execution_lag_sessions"] == 1,
        "demo requires only close_price and one session lag",
    )
    spec = data["decision_inputs"]["close_price"]
    require(
        spec["kind"] == "price" and all(row["key"] == "DEMO" for row in spec["rows"]),
        "invalid demo inputs",
    )
    records = []
    cash, shares, pending = 1000, 0, 0
    for at in data["decision_times"]:
        clock = timestamp(at)
        if clock > timestamp(end_at):
            break
        quotes = [r for r in history(data, "close_price", at) if timestamp(r["event_at"]) == clock]
        require(len(quotes) == 1, "demo requires one observed close per decision")
        close = quotes[0]["value"]
        cash -= 100 * pending
        shares += pending
        nav = cash + shares * close
        pending = 2 if shares == 0 and close > 99 else 0
        records.append(
            {
                "at": at,
                "decision": "enter" if pending else "hold",
                "selection": ["DEMO"] if pending or shares else [],
                "orders": {"DEMO": pending} if pending else {},
                "weights": {"DEMO": shares * close / nav},
                "nav": nav,
            }
        )
    return records


def respond(job, adapter):
    """Invoke an explicitly supplied Python callable on an isolated copy."""
    return {
        "input_sha256": job["input_sha256"],
        "seed": job["data"]["seed"],
        "records": deepcopy(adapter(deepcopy(job["data"]), job["end_at"])),
    }


def run(plan, *, responses=None, adapter=None):
    """Run a trusted adapter or compare externally produced snapshots."""
    require((responses is None) != (adapter is None), "choose one source of reruns")
    require(responses is None or isinstance(responses, dict), "invalid responses")
    stream = cases(plan)
    _, _, full = next(stream)
    baseline = validate_reply(plan.get("baseline"), full)

    report = {
        "run_id": plan["run_id"],
        "strategy_version": plan["strategy_version"],
        "plan_sha256": digest(plan),
        "baseline_sha256": digest(plan["baseline"]),
        "tested_inputs": [],
        "untested_inputs": sorted(plan["decision_inputs"]),
        "tolerance": plan["tolerance"],
        "timestamp_trace": "NOT_TESTED",
        "first_change": None,
        "comparisons": [],
        "trade_authorization": "NOT_AUTHORIZED",
    }

    def snapshot(name, job):
        reply = responses.get(name) if responses is not None else respond(job, adapter)
        return validate_reply(reply, job)

    try:
        replay = snapshot("repeat", full)
    except ValueError as exc:
        report.update(status="INCOMPLETE", reason=str(exc))
        return report, {}
    check = compare(baseline, replay, plan["tolerance"])
    report["baseline_repeat"] = check
    if check["first_change"]:
        report.update(status="NONDETERMINISTIC", first_change=check["first_change"])
        return report, {}

    expected = {"repeat"}
    docs = {}
    incomplete = set()
    withheld = set()
    for name, case, job in stream:
        report["comparisons"].append(case)
        case.update(id=name, status="INCOMPLETE")
        if job is None:
            case["reason"] = "no future observations for this input"
            incomplete.add(case["input"])
            continue
        expected.add(name)
        case["input_sha256"] = job["input_sha256"]
        try:
            records = snapshot(name, job)
        except ValueError as exc:
            case["reason"] = str(exc)
            incomplete.add(case["input"])
            continue
        case.update(compare(baseline, records, plan["tolerance"]))
        case["records_sha256"] = digest(records)
        first = case["first_change"]
        case["status"] = "FAIL" if first else "PASS"
        if first and (
            not report["first_change"]
            or timestamp(first["at"]) < timestamp(report["first_change"]["at"])
        ):
            report["first_change"] = {**first, "comparison": name}
        doc = evidence(plan, case, baseline, records)
        if doc is None:
            case["a2_omitted"] = "no compatible window or change outside the lag-safe window"
            if first:
                withheld.add(case["input"])
        else:
            docs[name] = doc

    if responses is not None:
        require(not set(responses) - expected, "unexpected comparison ID")

    # A2 takes the union of tested inputs. A lone positive result for an input with
    # missing runs or a boundary-only failure would falsely imply complete coverage.
    for case in report["comparisons"]:
        name = case["id"]
        if name in docs and case["input"] in (incomplete | withheld) and case["status"] == "PASS":
            case["a2_omitted"] = "withheld due to incomplete coverage or unrepresentable change"
            del docs[name]
    report["status"] = (
        "FAIL" if report["first_change"] else ("INCOMPLETE" if incomplete else "PASS")
    )
    report["tested_inputs"] = sorted(set(plan["decision_inputs"]) - incomplete)
    report["untested_inputs"] = sorted(incomplete)
    return report, docs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--responses", type=Path)
    group.add_argument("--prepare", action="store_true")
    args = parser.parse_args(None if argv is None else [str(arg) for arg in argv])
    try:
        plan = read(args.manifest)
        if args.prepare:
            outputs = {"requests.json": prepare(plan)}
        else:
            if args.responses:
                report, docs = run(plan, responses=read(args.responses))
            else:
                require(
                    isinstance(plan, dict) and plan.get("runner") == "demo",
                    "provide --responses for external runs",
                )
                report, docs = run(plan, adapter=demo)
            outputs = {name + ".json": doc for name, doc in docs.items()}
            outputs["artifacts.json"] = [artifact(plan, k, v) for k, v in docs.items()]
            outputs["report.json"] = report
        args.output_dir.mkdir(parents=True, exist_ok=True)
        require(not any(args.output_dir.iterdir()), "output directory must be empty")
        for name, obj in outputs.items():
            with (args.output_dir / name).open("xb") as file:
                file.write(encode(obj))
        print("PREPARED" if args.prepare else report["status"])
        return 0
    except (OSError, ValueError, TypeError, OverflowError, RecursionError) as err:
        print(f"lookahead: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
