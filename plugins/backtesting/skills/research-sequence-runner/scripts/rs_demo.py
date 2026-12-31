"""Prepare and answer one fictional moving-average study on separate dates."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import rs_journal
from rs_common import SKILLS, digest, read, require, sha, sibling, write
from rs_final import IDENTITY, dates
from rs_plan import STEPS


def config():
    return {
        "schema": "research_sequence",
        "schema_version": "1.0",
        "execution_id": "fictional-sequence",
        "family_id": "demo-family",
        "hypothesis_id": "demo-hypothesis",
        "revision_id": "demo-revision",
        "holdout_id": "demo-final",
        "run_id": "demo-run",
        "strategy_version": "v1",
        "data_version": "fictional-daily-v1",
        "route": "frozen",
        "seed": 17,
        "periods": {
            "development": {"start": "2023-01-02", "end": "2023-12-29"},
            "validation": {"start": "2024-01-02", "end": "2024-09-10"},
            "final": {"start": "2025-05-01", "end": "2025-12-31"},
        },
        "budget": {"candidates": 1, "runs": 4},
        "checks": {
            "min_return": 0.0,
            "max_drawdown": 0.2,
            "min_improvement": 0.0,
            "tolerance": 1e-8,
        },
        "costs": {"fee_bps": 2, "slippage_bps": 3},
        "comparator": "benchmark",
        "objective": "total_return",
        "currency": "USD",
        "runner": "external-v1",
        "scope": "standalone",
        "clock": "close_to_next_open",
        "explore": {"study": "study.json"},
        "stages": STEPS,
        "final_checks": ["A1", "A2", "A4", "A6", "A7"],
        "decision_inputs": ["close_price"],
        "capital": 100000,
        "calendar": {"kind": "weekdays", "holidays": []},
        "final_data_sha256": "2e6d50164c35aadacc0c948242dd710094a1e3bbbfb8a833579e5911eda66f8f",
    }


def prepare(directory):
    require(not directory.exists(), "Use a new example directory")
    cfg = config()
    study = read(SKILLS / "strategy-robustness-tester/assets/example/study.json")
    study.update(
        revision_id=cfg["revision_id"],
        strategy_version=cfg["strategy_version"],
        fold="validation",
        experiments={"parameters": study["experiments"]["parameters"]},
    )
    path = directory / "inputs" / "study.json"
    write(path, study)
    cfg["inputs"] = {"study.json": sha(path)}
    cfg["quality"] = {
        "status": "PASS",
        "clock": cfg["clock"],
        "data_version": cfg["data_version"],
        "cutoff": cfg["periods"]["validation"]["end"],
        "inputs_sha256": digest(cfg["inputs"]),
        "checked_rows": len(study["bars"]),
    }
    write(directory / "sequence.json", cfg)
    rs_journal.demo(cfg, directory / "journal")
    return cfg


def respond(directory):
    """Generate prices only after the fictional request has been released."""
    request = read(directory / "work" / "request.json")
    claim = request["claim"]
    require(
        claim["candidate_id"] == "demo-ma"
        and claim["execution_id"] == "fictional-sequence"
        and claim["final_data_sha256"] == config()["final_data_sha256"]
        and claim["period"] == config()["periods"]["final"],
        "Only the fictional moving-average study can be answered here",
    )
    output = directory / "response.json"
    require(not output.exists(), "Keep the original example response")
    bars = []
    for i, day in enumerate([claim["period"]["start"], *dates(claim)]):
        price = 100 + i * 0.04 + (i % 31 if i % 62 < 31 else 31 - i % 31) * 0.25
        bars.append([day, price, price + 1, price - 1, price + 0.05])
    require(digest(bars) == claim["final_data_sha256"], "Fictional final data changed")
    study = {
        "bars": bars,
        "rule": claim["parameters"]["rule"],
        "runner_version": "demo-ma-v1",
        "decision_clock": "close",
        "fill_clock": "next_open",
        "costs": claim["costs"],
    }
    demo = sibling("strategy-robustness-tester", "srt_demo")
    rows = demo.simulate(study, {"variant": {"kind": "baseline"}})["rows"]
    result = {
        **{key: claim[key] for key in IDENTITY.split()},
        "schema": "research_final_result",
        "schema_version": "1.0",
        "request_sha256": request["request_sha256"],
        "status": "completed",
        "net": [row[:2] for row in rows],
        "comparator": [[row[0], 0.0] for row in rows],
        "metrics": {},
        "evidence": {},
    }
    write(output, {**result, "result_sha256": digest(result)})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "respond"))
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "prepare":
            prepare(args.directory)
        else:
            respond(args.directory)
        return 0
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f"Check the fictional example inputs: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
