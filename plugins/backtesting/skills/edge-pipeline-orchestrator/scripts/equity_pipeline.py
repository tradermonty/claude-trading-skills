"""Opt-in, offline equity review and gated backtest handoff for a full checkout."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DISPATCH = {
    "pivot_breakout": "vcp_detection",
    "gap_up_continuation": "gap_up_detection",
    "panic_reversal": "panic_reversal",
}


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def encode(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def run_tool(skill, script, *args):
    cmd = [sys.executable, str(ROOT / skill / "scripts" / script), *map(str, args)]
    return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=90)


def validate(draft, discovery):
    research = draft["research"]
    if draft.get("strategy_overrides") or not re.fullmatch("[a-f0-9]{64}", discovery["check_hash"]):
        raise ValueError("Unexpected overrides or missing check hash")
    if "parent" not in research or research["parent"] == draft["id"]:
        raise ValueError("Missing or cyclic parent")
    panel = discovery.get("input_hash", discovery.get("panel_hash"))
    if not re.fullmatch("[a-f0-9]{64}", panel) or research["panel_hash"] != panel:
        raise ValueError("Panel mismatch")
    if research["discovery_sha256"] != digest(encode(discovery)):
        raise ValueError("Discovery mismatch")
    for key in ("hypothesis", "family"):
        if not isinstance(research[key], str) or not research[key].strip():
            raise ValueError("Missing " + key)
    for key in ("controls", "seen_periods"):
        items = research[key]
        if (
            not isinstance(items, list)
            or not items
            or not all(isinstance(x, str) and x.strip() for x in items)
        ):
            raise ValueError("Missing " + key)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", draft["id"]):
        raise ValueError("Invalid trial id")
    if (
        discovery.get("panel_status") not in ("PASS", "WARN")
        or discovery.get("status") != "RESEARCH_ONLY"
    ):
        raise ValueError("Incomplete discovery or panel")
    return research


def decide(draft, review, proof):
    empirical = review["empirical_review"]
    if empirical["decision"] != "ready_for_backtest":
        return "blocked" if empirical["decision"] == "insufficient_data" else "rejected"
    family = draft["entry_family"]
    if (
        draft["research"]["kind"] != "rule"
        or family not in DISPATCH
        or draft.get("export_ready_v1") is not True
        or review["export_eligible"] is not True
    ):
        return "research_only"
    if not proof or proof.get("passed") is not True:
        return "blocked"
    expected = {
        "draft_sha256": empirical["draft_sha256"],
        "entry_family": family,
        "dispatch": DISPATCH[family],
        "interface": "edge-finder-candidate/v1",
    }
    if any(proof.get(k) != v for k, v in expected.items()) or not re.fullmatch(
        "[0-9a-f]{40}", proof.get("revision", "")
    ):
        return "blocked"
    return "eligible"


def write_followup(bundle, stage, result):
    research = result["research"]
    prior = bundle.get("ledger", {"version": 1, "entries": []})
    decision = result["review"]["empirical_review"]["decision"]
    status = "tested" if decision == "ready_for_backtest" else "rejected"
    if decision == "insufficient_data":
        status = "blocked"
    entry = dict(
        family=research["family"],
        variant=result["trial"],
        parent=research["parent"],
        seen_periods=research["seen_periods"],
        status=status,
        evidence=result["draft_sha256"],
        blockers=[] if status == "tested" else [decision],
    )
    if not isinstance(prior, dict) or not isinstance(prior.get("entries"), list):
        raise ValueError("Expected ledger with an entries list")
    # Preserve every field for strict schema validation by empirical_pivot.
    ledger = {**prior, "entries": [*prior["entries"], entry]}
    (stage / "ledger.json").write_bytes(encode(ledger))
    pivot = run_tool(
        "strategy-pivot-designer",
        "empirical_pivot.py",
        "--review",
        stage / "review.json",
        "--ledger",
        stage / "ledger.json",
        "--context",
        research.get("context", "selection"),
    )
    result["followup"] = json.loads(pivot.stdout)


def process(bundle, stage, result):
    draft = bundle["draft"]
    discovery = bundle["discovery"]
    research = validate(draft, discovery)
    result["research"] = research
    result["draft_sha256"] = digest(encode(draft))
    blueprint = (
        research["kind"] != "rule"
        or discovery.get("research_only")
        or "events_hash" in discovery
        or "dates" in discovery
    )
    if blueprint and "evidence" not in bundle:
        result["status"] = "research_only"
        return
    if encode(yaml.safe_load(encode(draft))) != encode(draft):
        raise ValueError("Draft changes type when parsed by the YAML reviewer")
    (stage / "draft.json").write_bytes(encode(draft))
    (stage / "evidence.json").write_bytes(encode(bundle["evidence"]))
    run_tool(
        "edge-strategy-reviewer",
        "review_strategy_drafts.py",
        "--draft",
        stage / "draft.json",
        "--evidence",
        stage / "evidence.json",
        "--output-dir",
        stage,
        "--format",
        "json",
    )
    review = json.loads((stage / "review.json").read_text(encoding="utf-8"))["reviews"][0]
    if (
        review["draft_id"] != draft["id"]
        or review["empirical_review"]["draft_sha256"] != result["draft_sha256"]
    ):
        raise ValueError("Reviewer identity mismatch")
    result["review"] = review
    write_followup(bundle, stage, result)
    if blueprint:
        result["status"] = "research_only"
        return
    result["status"] = decide(draft, review, bundle.get("downstream"))
    if result["status"] == "blocked":
        result["reason"] = "Incomplete observations or no matching downstream dispatch proof"
    if result["status"] == "eligible":
        # Preserve the reviewed rule, universe, exits and costs instead of inventing a proxy.
        (stage / "ticket.yaml").write_text(yaml.safe_dump(draft), encoding="utf-8")
        run_tool(
            "edge-candidate-agent",
            "export_candidate.py",
            "--ticket",
            stage / "ticket.yaml",
            "--strategies-dir",
            stage / "candidates",
        )

        meta = stage / "candidates" / draft["id"] / "metadata.json"
        payload = json.loads(meta.read_bytes())
        payload["generator"]["source_ticket_path"] = "../../ticket.yaml"
        payload["research_context"].update(
            research=research,
            draft_sha256=result["draft_sha256"],
            empirical_review=review["empirical_review"],
            downstream=bundle["downstream"],
        )
        meta.write_bytes(encode(payload))


def _check_resume(previous, bundle):
    """Only missing evidence may be supplied for an existing trial."""
    from collections import defaultdict

    old = previous.get("evidence") or {}
    new = bundle.get("evidence") or {}
    if "expected_events" in old and old["expected_events"] != new.get("expected_events"):
        raise ValueError("Changed event population requires a new trial")

    # The reviewer deduplicates by security and date. Require consistent
    # duplicates so one copy cannot mask a rewrite of another.
    def events(evidence):
        grouped = defaultdict(list)
        for row in evidence.get("observations", []):
            grouped[(row["security_id"], row["date"])].append(row)
        return grouped

    updated = events(new)
    measurements = {"gross_excess_bps", "factor_adjusted_bps", "cost_bps"}
    for key, prior in events(old).items():
        rows = updated.get(key, [])
        if len(rows) < len(prior) or any(encode(row) != encode(rows[0]) for row in rows):
            raise ValueError("Changed prior observations require a new trial")
        for row in prior:
            for field, value in row.items():
                if field in measurements and value is None:
                    continue
                if field not in rows[0] or encode(rows[0][field]) != encode(value):
                    raise ValueError("Changed prior observations require a new trial")
    if "ledger" in previous and previous["ledger"] != bundle.get("ledger"):
        raise ValueError("Changed prior ledger requires a new trial")


def record(bundle, root, resume=False):
    """Publish one self-contained attempt atomically. Never replace prior outcomes."""
    root.mkdir(parents=True, exist_ok=True)
    draft = bundle["draft"]
    if not isinstance(draft["id"], str):
        raise ValueError("Missing trial identity")
    key = digest(encode(re.sub("[_-]+", "-", draft["id"].casefold())))
    trial = root / key
    trial.mkdir(exist_ok=True)
    prior = sorted(trial.glob("[0-9]*"))
    result = {
        "draft_sha256": digest(encode(draft)),
        "trial": draft["id"],
        "attempt": len(prior) + 1,
        "status": "blocked",
    }
    with tempfile.TemporaryDirectory(dir=root) as temp:
        stage = Path(temp) / "attempt"
        stage.mkdir()
        (stage / "bundle.json").write_bytes(encode(bundle))
        try:
            if prior:
                previous = [
                    json.loads((p / "result.json").read_text(encoding="utf-8")) for p in prior
                ]
                index = next(
                    i
                    for i in reversed(range(len(previous)))
                    if previous[i]["status"] != "duplicate"
                    and not previous[i].get("resume_conflict")
                )
                last = previous[index]
                if (
                    not resume
                    or last["status"] != "blocked"
                    or last.get("draft_sha256") != digest(encode(draft))
                ):
                    result["status"] = "duplicate"
                else:
                    # A failed resume must never become the next baseline.
                    result["resume_conflict"] = True
                    _check_resume(json.loads((prior[index] / "bundle.json").read_bytes()), bundle)
                    del result["resume_conflict"]
            elif resume:
                raise ValueError("No previous attempt to resume")
            if result["status"] != "duplicate":
                process(bundle, stage, result)
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            OSError,
            subprocess.SubprocessError,
        ) as exc:
            result.update(status="blocked", error=str(getattr(exc, "stderr", None) or exc))
        if result["status"] != "eligible" and (stage / "candidates").exists():
            (stage / "candidates").rename(Path(temp) / "discard")
        (stage / "result.json").write_bytes(encode(result))
        stage.rename(trial / f"{len(prior) + 1:08d}")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--resume", action="store_true")
    args = p.parse_args()
    try:
        result = record(
            json.loads(args.bundle.read_bytes(), object_pairs_hook=unique),
            args.output_dir,
            args.resume,
        )
        print(encode(result).decode())
        return int(result["status"] == "blocked")
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(f"Invalid equity run: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
