#!/usr/bin/env python3
"""Freeze first submissions and compare independent backtests offline."""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from decimal import DecimalException
from pathlib import Path

from blind_files import (
    check_directory,
    decode,
    digest,
    encode,
    fields,
    leaf,
    put,
    read,
    read_items,
    require,
    reviewer_packet,
    verify_packet,
    verify_plan,
    words,
)
from blind_trace import differences, export_replay, parse_trace

DEMO = Path(__file__).resolve().parents[1] / "assets" / "demo"
CAUSES = ("rule_ambiguity", "source_difference", "implementation_error", "unresolved")


def now():
    return datetime.now(timezone.utc).isoformat()


def prepare(plan, workspace):
    source = plan.parent
    plan = decode(read(plan))
    verify_plan(plan)
    inputs = read_items(source, plan["reviewer_files"])
    packet = reviewer_packet(plan, inputs)
    author = read_items(source, plan["author_files"])
    workspace.mkdir(parents=True, mode=0o700)
    for section, files in (("reviewer", packet), ("author", author)):
        destination = workspace / section
        destination.mkdir()
        for name, data in files.items():
            put(destination / name, data)
    for section in ("first", "revisions"):
        (workspace / section).mkdir()
    record = encode(
        {"prepared_at": now(), "plan": plan, "packet_sha256": digest(packet["packet.json"])}
    )
    put(workspace / "record.json", record)
    put(workspace / "record.sha256", digest(record).encode())
    return {
        "status": "awaiting_submissions",
        "record_sha256": digest(record),
        "packet_sha256": digest(packet["packet.json"]),
    }


def open_record(workspace):
    require(workspace.is_dir() and not workspace.is_symlink(), "invalid workspace")
    raw = read(workspace / "record.json")
    require(digest(raw).encode() == read(workspace / "record.sha256"), "changed record")
    record = decode(raw)
    fields(record, {"prepared_at", "plan", "packet_sha256"}, "frozen record")
    words(record["prepared_at"], "prepared_at")
    plan = record["plan"]
    verify_plan(plan)
    packet = workspace / "reviewer"
    actual = verify_packet(packet)
    require(actual == record["packet_sha256"], "reviewer packet has changed")
    for section in ("first", "revisions"):
        path = workspace / section
        require(path.is_dir() and not path.is_symlink(), f"unsafe {section} directory")
    return plan, actual, digest(raw)


def validate_submission(sub, plan, packet_hash):
    fields(
        sub,
        {
            "reviewer",
            "replay_kind",
            "packet_sha256",
            "prior_access",
            "code_ref",
            "environment",
            "interpretation",
            "conclusions",
            "output",
            "output_sha256",
        },
        "submission",
    )
    require(sub["reviewer"] in plan["reviewers"], "unexpected reviewer")
    require(
        sub["replay_kind"] in ("same_code_replay", "independent_implementation"),
        "unknown replay kind",
    )
    require(sub["packet_sha256"] == packet_hash, "different reviewer packet")
    require(type(sub["prior_access"]) is bool, "declare prior access")
    fields(sub["code_ref"], {"repo", "commit"}, "code_ref")
    words(sub["code_ref"]["repo"], "repo", 200)
    words(sub["code_ref"]["commit"], "commit", 64)
    for key in ("environment", "interpretation", "conclusions"):
        words(sub[key], key)
    leaf(sub["output"])


def freeze(workspace, submission, revision=False):
    plan, packet_hash, record_hash = open_record(workspace)
    require(
        not submission.resolve().is_relative_to(workspace.resolve()),
        "keep incoming submissions outside the coordinator workspace",
    )
    sub = decode(read(submission))
    validate_submission(sub, plan, packet_hash)
    reviewer = sub["reviewer"]
    trace = read(submission.parent / sub["output"])
    require(digest(trace) == sub["output_sha256"], "submission trace hash mismatch")
    parse_trace(trace, plan["spec"])
    receipt = encode(
        {"frozen_at": now(), "record_sha256": record_hash, "submission": sub, "revision": revision}
    )
    first = workspace / "first" / reviewer
    dest = first
    if revision:
        read_first(first, plan, packet_hash, record_hash)
        dest = workspace / "revisions" / f"{reviewer}-{digest(receipt)}"
    # Exclusive directory creation also prevents concurrent replacement of a first attempt.
    dest.mkdir()
    put(dest / "trace.csv", trace)
    put(dest / "receipt.json", receipt)
    put(dest / "receipt.sha256", digest(receipt).encode())
    return {
        "status": "revision_saved" if revision else "first_frozen",
        "reviewer": reviewer,
        "receipt_sha256": digest(receipt),
    }


def read_first(first, plan, packet_hash, record_hash):
    check_directory(first, {"receipt.json", "trace.csv", "receipt.sha256"})
    raw = read(first / "receipt.json")
    require(digest(raw).encode() == read(first / "receipt.sha256"), "changed receipt")
    receipt = decode(raw)
    fields(receipt, {"frozen_at", "record_sha256", "submission", "revision"}, "receipt")
    words(receipt["frozen_at"], "frozen_at")
    require(
        receipt["revision"] is False and receipt["record_sha256"] == record_hash,
        "receipt is not a first submission for this record",
    )
    sub = receipt["submission"]
    validate_submission(sub, plan, packet_hash)
    require(sub["reviewer"] == first.name, "wrong reviewer")
    data = read(first / "trace.csv")
    require(digest(data) == sub["output_sha256"], "changed submission")
    return sub, parse_trace(data, plan["spec"]), digest(raw)


def _limits(plan, sub):
    limitations = []
    if sub["prior_access"]:
        limitations.append("prior_access")
    if sub["reviewer"] == plan["comparator"]:
        limitations.append("role_overlap")
    if sub["replay_kind"] == "same_code_replay":
        limitations.append("same_code_replay")
    return limitations


def _diagnosis(explanation, result):
    if not result["first_difference"]:
        require(explanation is None, "cannot diagnose a matching pair")
        return None
    if explanation is None:
        return {"cause": "unresolved"}
    fields(explanation, {"cause", "note"}, "diagnosis")
    require(explanation["cause"] in CAUSES, "unsupported cause")
    words(explanation["note"], "explanation")
    return explanation


def compare(workspace, output_dir, explanations=None):
    plan, packet_hash, record_hash = open_record(workspace)
    spec = plan["spec"]
    require(
        not output_dir.resolve().is_relative_to(workspace.resolve()),
        "keep reports outside workspace",
    )
    reviewers = plan["reviewers"]
    pending = [r for r in reviewers if not (workspace / "first" / r).is_dir()]
    require(not pending, f"missing first submissions: {', '.join(pending)}")
    first = {
        r: read_first(workspace / "first" / r, plan, packet_hash, record_hash) for r in reviewers
    }
    # No author file is read by this command until all first attempts verify.
    notes = {} if explanations is None else decode(read(explanations))
    require(set(notes).issubset(reviewers), "unknown reviewer in explanations")
    check_directory(workspace / "author", [f["name"] for f in plan["author_files"]])
    author = read_items(workspace / "author", plan["author_files"])
    trace_name = next(f["name"] for f in plan["author_files"] if f["role"] == "trace")
    original, baseline = parse_trace(author[trace_name], spec)
    require(set(baseline) == set(spec["calendar"]), "author NAV does not cover calendar")
    summaries = {}
    for reviewer, (sub, (rows, nav), receipt_hash) in first.items():
        limits = _limits(plan, sub)
        report = differences(original, rows, spec)
        report.update(
            {
                "diagnosis": _diagnosis(notes.get(reviewer), report),
                "receipt_sha256": receipt_hash,
                "limitations": limits,
                "replay_kind": sub["replay_kind"],
                "trace_status": "different" if report["first_difference"] else "match",
            }
        )
        if set(baseline) != set(nav):
            report["a1"] = "withheld_incomplete_nav"
        elif limits and sub["replay_kind"] == "independent_implementation":
            report["a1"] = "withheld_independence_unverified"
        else:
            report["a1"] = "exported"
        summaries[reviewer] = report
    result = {
        "run_id": spec["run_id"],
        "strategy_version": spec["strategy_version"],
        "record_sha256": record_hash,
        "compared_at": now(),
        "comparator": plan["comparator"],
        "blind_status": "limited"
        if any(r["limitations"] for r in summaries.values())
        else "declared_blind",
        "reviewers": summaries,
        "trade_authorization": "NOT_AUTHORIZED",
        "scope": "Trace comparison only. Economic benefit and holdout freshness remain untested.",
    }
    output_dir.mkdir(parents=True, mode=0o700)
    for reviewer, report in summaries.items():
        if report["a1"] == "exported":
            sub, (_, nav), _ = first[reviewer]
            export_replay(output_dir / reviewer, spec, sub, baseline, nav)
    put(output_dir / "report.json", encode(result))
    return result


def demo(output_dir):
    workspace = output_dir / "workspace"
    output_dir.mkdir(parents=True, mode=0o700)
    prepare(DEMO / "plan.json", workspace)
    for person in ("ada", "ben"):
        freeze(workspace, DEMO / f"{person}.json")
    result = compare(workspace, output_dir / "comparison")
    for person in ("ada", "ben"):
        root = output_dir / "comparison" / person
        audit = decode(read(DEMO / "audit-base.json"))
        for name in ("strategy.csv", "benchmark.csv"):
            put(root / name, read(DEMO / name))
        fragment = decode(read(root / "manifest-fragment.json"))
        for key in ("artifacts", "series"):
            audit[key].extend(fragment[key])
        put(root / "manifest.json", encode(audit))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("prepare", "verify", "freeze", "compare", "demo"):
        command = commands.add_parser(action)
        if action in ("prepare", "freeze", "compare"):
            command.add_argument("--workspace", type=Path, required=True)
        if action in ("compare", "demo"):
            command.add_argument("--output-dir", type=Path, required=True)
        if action == "prepare":
            command.add_argument("--plan", type=Path, required=True)
        if action == "freeze":
            command.add_argument("--submission", type=Path, required=True)
            command.add_argument("--revision", action="store_true")
        if action == "verify":
            command.add_argument("--packet", type=Path, required=True)
            command.add_argument("--sha256", required=True)
        if action == "compare":
            command.add_argument("--explanations", type=Path)
    args = vars(parser.parse_args(argv))
    action = args.pop("command")
    try:
        if action == "verify":
            require(verify_packet(args["packet"]) == args["sha256"], "unexpected packet digest")
            result = {"status": "packet_verified"}
        else:
            result = {"prepare": prepare, "freeze": freeze, "compare": compare, "demo": demo}[
                action
            ](**args)
    except (ValueError, OSError, csv.Error, DecimalException, OverflowError, RecursionError) as exc:
        print(f"blocked: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
