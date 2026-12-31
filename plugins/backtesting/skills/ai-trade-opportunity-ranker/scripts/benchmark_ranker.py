"""Time synthetic Trade Radar cycles locally. No API, scheduler or credentials."""

from __future__ import annotations

import argparse
import json
import sys
from copy import deepcopy
from pathlib import Path
from time import perf_counter

from rank_dispatch import Limits
from rank_engine import VERSION, Recorded, prepare, rank
from rank_inputs import digest, verify
from rank_jev import MODEL, TEMPLATE_VERSION, mock_response
from rank_opportunities import ASSETS, load

SIZES = (30, 100, 200, 500)


def _universe(size):
    snapshot = load(ASSETS / "snapshot.json")
    prototype = snapshot["rows"][1 if size == 30 else 0]
    rows = []
    for i in range(1, size + 1):
        row = deepcopy(prototype)
        row["symbol"] = f"SIM{i:03}"
        scale = i % 13 + 1
        for bar in row["bars"].values():
            if bar:
                bar["volume"] *= scale
        rows.append(row)
    snapshot.update(
        run_id=f"fictional-{size}",
        watchlist_revision=f"demo-{size}",
        rows=rows,
        coverage={"ok": size, "stale": 0, "missing": 0, "invalid": 0},
    )
    snapshot.pop("snapshot_id")
    snapshot["snapshot_id"] = digest(snapshot)
    return snapshot


def _reply(job, i, faults):
    # Delays and answers are scripted independently of the market features.
    base = {"binding": job["binding"], "status": "ok", "latency_ms": 110 - i % 100}
    if not faults:
        scores = {2: 97, 7: 91, 11: 91, 19: 87, 27: 83, 29: 83}
        answers = {
            s: (scores.get(i, 70 + i % 10), 0.75, "now" if s == "rebound" else "wait")
            for s in job["strategies"]
        }
        return dict(base, response=mock_response(job, answers))
    if i in (1, 2, 6):
        return dict(base, status={1: "rate_limited", 2: "timeout", 6: "failed"}[i])
    answers = {s: (70 + (i + j) % 26, 0.8, "now") for j, s in enumerate(job["strategies"])}
    body = mock_response(job, answers)
    if i == 3:
        body["answers"].pop(job["questions"]["momentum"][0])
    elif i == 4:
        body["answers"][job["questions"]["pullback"][0]]["score"] = 8
    elif i == 5:
        base["latency_ms"] = 1200
    return dict(base, response=body)


def workload(size, rubric):
    """The 30-row case tests shortlisting. Larger matrices include damaged replies."""
    snapshot = _universe(size)
    shortlist = None
    if size == 30:
        shortlist = {
            "snapshot_id": snapshot["snapshot_id"],
            "candidates": [
                {"symbol": r["symbol"], "source_rank": i, "candidate_id": f"screen-{i}"}
                for i, r in enumerate(snapshot["rows"], 1)
            ],
        }
    cutoff = verify(snapshot)
    _, jobs, rid = prepare(snapshot, shortlist, rubric, cutoff, cutoff, 60)
    recording = {
        "schema_version": VERSION,
        "template_version": TEMPLATE_VERSION,
        "model": MODEL,
        "snapshot_id": snapshot["snapshot_id"],
        "rubric_id": rid,
        "records": {j["symbol"]: _reply(j, i, size != 30) for i, j in enumerate(jobs, 1)},
    }
    return snapshot, shortlist, recording


def cycle(size, rate=0.042, directory=None):
    rubric = load(ASSETS / "criteria.json")
    snapshot, shortlist, recording = workload(size, rubric)
    start = perf_counter()
    output = rank(
        snapshot,
        rubric,
        Recorded(recording),
        shortlist=shortlist,
        limits=Limits(deadline_s=1),
        rate=rate,
    )
    elapsed = (perf_counter() - start) * 1000
    if directory:
        directory.mkdir()
        for key, obj in (
            ("snapshot", snapshot),
            ("shortlist", shortlist),
            ("recorded", recording),
            ("ranking", output),
        ):
            if obj is not None:
                (directory / (key + ".json")).write_text(
                    json.dumps(obj, allow_nan=False) + "\n", encoding="utf-8"
                )
    return {
        "symbols": size,
        "local_compute_ms": round(elapsed, 3),
        "simulated_dispatch_ms": output["dispatch_ms"],
        "coverage": output["coverage"],
        "rebound": output["rankings"]["rebound"],
        "usage": {k: v for k, v in output["usage"].items() if k != "requests"},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, choices=SIZES, help="Default runs both 30 and 500")
    parser.add_argument(
        "--rate", type=float, default=0.042, help="USD per million estimated input tokens"
    )
    parser.add_argument(
        "--save-dir", type=Path, help="Create a new directory of fixtures and output for --size"
    )
    args = parser.parse_args(argv)
    if args.save_dir and not args.size:
        parser.error("--save-dir needs --size")
    try:
        sizes = [args.size] if args.size else [30, 500]
        print(
            json.dumps(
                {
                    "mode": "simulation",
                    "cycles": [cycle(n, args.rate, args.save_dir) for n in sizes],
                },
                indent=2,
            )
        )
    except (ValueError, OSError) as exc:
        print(f"Cannot run offline benchmark ({type(exc).__name__})", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
