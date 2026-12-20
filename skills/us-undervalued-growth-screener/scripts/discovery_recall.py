#!/usr/bin/env python3
"""Measure discovery recall from a recorded run. Never fetch data or rerank."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from build_provider_prefilter_pool import ALLOWED_LANES
from coverage_semantics import derive_ranking_scope_from_audit, validate_coverage_block
from estimate_snapshot import CLASSIFICATIONS

try:
    from skill_version import SELECTION_LOGIC_VERSION
except ModuleNotFoundError:  # Supports importlib-based unit loading.
    import importlib.util as _importlib_util

    _version_path = Path(__file__).with_name("skill_version.py")
    _version_spec = _importlib_util.spec_from_file_location("skill_version", _version_path)
    if _version_spec is None or _version_spec.loader is None:
        raise
    _version_module = _importlib_util.module_from_spec(_version_spec)
    _version_spec.loader.exec_module(_version_module)
    SELECTION_LOGIC_VERSION = _version_module.SELECTION_LOGIC_VERSION

try:
    import yaml
except ImportError:
    print("Error: install PyYAML with pip install -r requirements.txt", file=sys.stderr)
    sys.exit(2)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        _require(isinstance(key, str) and key not in obj, "invalid or duplicate field")
        obj[key] = value
    return obj


class _GoldLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        return _unique(self.construct_pairs(node, deep=deep))


def _symbol(row):
    symbol = row["symbol"]
    _require(
        isinstance(symbol, str) and re.fullmatch(r"[A-Z0-9][A-Z0-9./-]*", symbol),
        "expected an uppercase symbol",
    )
    return symbol


def _gold(path):
    loader = _GoldLoader(path.read_text(encoding="utf-8"))
    try:
        data = loader.get_single_data()
    finally:
        loader.dispose()
    _require(isinstance(data["version"], str) and data["version"].strip(), "missing gold version")
    _require(data["kind"] in ("synthetic", "historical"), "invalid gold kind")
    _require(isinstance(data["symbols"], list) and data["symbols"], "empty gold set")
    dates = {}
    for row in data["symbols"]:
        symbol = _symbol(row)
        _require(symbol not in dates, f"duplicate gold symbol {symbol}")
        day = str(row["as_of"])
        _require(re.fullmatch(r"\d{4}-\d{2}-\d{2}", day), "expected YYYY-MM-DD")
        dates[symbol] = date.fromisoformat(day)
        if data["kind"] == "historical":
            _require(
                isinstance(row.get("source"), str) and row["source"].strip(),
                f"missing historical source for {symbol}",
            )
    return data["version"], data["kind"], dates


def _instant(value):
    _require(
        isinstance(value, str)
        and re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})", value
        ),
        "expected a timezone-aware ISO timestamp",
    )
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return stamp.astimezone(timezone.utc)


def _json(raw):
    obj = json.loads(raw, object_pairs_hook=_unique)
    _require(isinstance(obj, dict), "expected a JSON object")
    return obj


def _rows(folder, name, sha):
    raw = (folder / name).read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == sha, f"hash mismatch for {name}")
    result = {}
    for line in raw.splitlines():
        row = _json(line)
        symbol = _symbol(row)
        _require(symbol not in result, f"duplicate {symbol} in {name}")
        result[symbol] = row
    return result


def _digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _snapshot_estimates(folder, summary, audit, provider, universe):
    """The enriched subset omits non-evaluable listings. Use every audited attempt."""
    verdict = _json((folder / "snapshot-verification.json").read_bytes())
    digest = _digest(verdict["verification_binding"])
    snapshot_id = verdict["snapshot_id"]
    _require(
        verdict["ready_for_screening"] is True
        and verdict["contents_verified"] is True
        and verdict["classification_matches_universe"] is True
        and verdict["classified_total"] == len(universe)
        and verdict["snapshot_verification_digest"] == digest
        and _instant(verdict["screening_as_of"]) == _instant(summary["analysis_as_of"]),
        "unverified snapshot",
    )
    for record in (summary, audit, provider):
        _require(
            record["snapshot_verification"] == verdict
            and record["snapshot_verification_digest"] == digest,
            "mixed snapshot verification",
        )
    _require(
        summary["snapshot_id"] == provider["snapshot_id"] == snapshot_id and snapshot_id,
        "mixed snapshot ids",
    )
    attempts = {}
    retrieved = []
    for symbol, row in universe.items():
        attempt = row["estimate_attempt"]
        _require(
            attempt["snapshot_id"] == snapshot_id
            and attempt["snapshot_verification_digest"] == digest
            and attempt["classification"] in CLASSIFICATIONS,
            f"invalid attempt for {symbol}",
        )
        attempts[symbol] = attempt["classification"]
        retrieved.append(_instant(attempt["retrieved_at"]))
    counts = Counter(attempts.values())
    totals = {key: counts[key] for key in CLASSIFICATIONS}
    _require(
        totals
        == verdict["classified_totals"]
        == summary["snapshot_classification_totals"]
        == provider["snapshot_classification_totals"]
        == audit["universe"]["snapshot_classification_totals"],
        "snapshot classification mismatch",
    )
    _require(
        max(retrieved) == _instant(verdict["verified_newest_retrieved_at"])
        and min(retrieved) == _instant(verdict["verified_oldest_retrieved_at"]),
        "snapshot retrieval mismatch",
    )
    return attempts, max(
        max(retrieved),
        _instant(verdict["verified_newest_normalization_as_of"]),
        _instant(verdict["screening_started_at"]),
    )


def _selections(audit, summary, decisions):
    plan = audit["deep_dive_plan"]
    payload = {
        "analysis_as_of": summary["analysis_as_of"],
        "max_deep_dive_candidates": plan["max_deep_dive_candidates"],
        "selected_symbols": summary["selected_symbols"],
        "selection_logic_version": SELECTION_LOGIC_VERSION,
    }
    statuses = {s: row["decision"]["status"] for s, row in decisions.items()}
    _require(
        set(statuses.values())
        <= {
            "selected",
            "excluded",
            "unavailable_after_enrichment",
            "needs_enrichment",
            "screened_out",
            "deferred_by_budget",
        },
        "invalid broad-screen status",
    )
    selected = sorted(s for s, status in statuses.items() if status == "selected")
    _require(
        plan["selected_set_is_committed"] is True
        and plan["commitment_payload"] == payload
        and _digest(payload) == plan["selected_set_sha256"]
        and selected
        == summary["selected_symbols"]
        == audit["selected_symbols"]
        == plan["selected_symbols"]
        and len(selected) == plan["selected_count"] == audit["candidate_pool"]["selected_count"],
        "inconsistent deep-dive selection",
    )
    return selected


def _validate_pool(pool, provider, valid):
    counts = Counter()
    order = []
    _require(
        sorted(pool) == provider["selected_symbols"] and set(pool) <= valid,
        "pool symbols disagree with the estimates or audit",
    )
    for symbol, row in pool.items():
        lanes = row["provider_prefilter_lanes"]
        _require(
            isinstance(lanes, list)
            and lanes
            and set(lanes) <= ALLOWED_LANES
            and len(set(lanes)) == len(lanes),
            f"invalid lanes for {symbol}",
        )
        counts.update(lanes)
        score = row["provider_prefilter_best_score"]
        _require(type(score) in (float, int) and math.isfinite(score), "invalid pool score")
        # Match build_pool's final ordering (including its zero-score fallback).
        order.append((-(score or -1e9), symbol))
    _require(order == sorted(order), "inconsistent provider pool ordering")
    _require(
        provider["lane_selected_counts"] == {lane: counts[lane] for lane in ALLOWED_LANES}
        and provider["lane_coverage_count"] == len(counts),
        "lane counts disagree",
    )


def _validate_timing(pool, decisions, universe, summary):
    """Check the dates on the ranked and reviewed copies against the estimate source."""
    sharded = summary["estimate_acquisition_mode"] == "sharded_snapshot"
    expected = _instant(summary["analysis_as_of"])
    if sharded:
        snapshot = summary["snapshot_verification"]
        oldest = _instant(snapshot["verified_oldest_normalization_as_of"])
        newest = _instant(snapshot["verified_newest_normalization_as_of"])
    for symbol, row in pool.items():
        _require(row["estimate_normalization_status"] == "valid", "invalid pool estimate")
        if sharded:
            expected = _instant(row["snapshot_normalization_as_of"])
            _require(
                row["snapshot_classification"] == "evaluable"
                and row["quality_probe_attempted"] is True
                and oldest <= expected <= newest
                and _instant(row["snapshot_retrieved_at"])
                == _instant(universe[symbol]["estimate_attempt"]["retrieved_at"]),
                "unverified snapshot pool member",
            )
        _require(
            _instant(row["forward_estimate_as_of"]) == expected,
            f"pool estimate date mismatch for {symbol}",
        )
        metrics = decisions[symbol].get("metrics", {})
        _require(
            isinstance(metrics, dict)
            and (
                "forward_estimate_as_of" not in metrics
                or _instant(metrics["forward_estimate_as_of"]) == expected
            ),
            f"decision estimate date mismatch for {symbol}",
        )


def _validate_status(summary, selected, sharded):
    pool_status = summary["candidate_pool_status"]
    allowed = (
        ("sufficient", "sufficient_pending_enrichment")
        if selected
        else (
            "no_qualifying_candidates",
            "no_qualifying_candidates_in_bounded_pool",
            "insufficient_data",
        )
    )
    _require(pool_status in allowed, "pool status contradicts selection")
    status = "needs_enrichment"
    if not sharded or summary["ranking_scope"] == "final_marketwide":
        if pool_status == "sufficient":
            status = "ready_for_underwriting"
        elif pool_status == "no_qualifying_candidates":
            status = (
                "no_candidates_in_marketwide_snapshot"
                if sharded
                else "no_candidates_in_scoped_pool"
            )
    _require(summary["status"] == status, "run status contradicts selection or ranking scope")


def _run(run_dir):
    folder = run_dir / "audit"
    summary = _json((run_dir / "run-summary.json").read_bytes())
    audit = _json((folder / "broad-screen-audit.json").read_bytes())
    provider = _json((folder / "provider-prefilter-audit.json").read_bytes())
    candidates = audit["candidate_pool"]
    generation = candidates["generation_audit"]
    mode = summary["estimate_acquisition_mode"]
    sharded = mode == "sharded_snapshot"
    _require(
        mode in ("sharded_snapshot", "bounded_per_symbol_fallback", "analyst_estimates_bulk")
        and mode == provider["estimate_acquisition_mode"]
        and audit["candidate_generation_mode"]
        == ("sharded_snapshot" if sharded else "provider_prefilter"),
        "unsupported or inconsistent discovery mode",
    )
    _require(
        not (folder / "partial-run-diagnostic.json").exists()
        and "partial_run" not in audit
        and summary["candidate_pool_status"] == audit["candidate_pool_status"]
        and provider["valid"] is True
        and all(generation[k] == v for k, v in provider.items()),
        "incomplete or inconsistent discovery audits",
    )
    _require(
        summary["analysis_as_of"] == audit["analysis_as_of"] == provider["analysis_as_of"],
        "inconsistent analysis_as_of",
    )
    latest = max(_instant(summary["analysis_as_of"]), _instant(audit["generated_at"]))
    universe = _rows(folder, "universe-audit-results.jsonl", audit["universe"]["artifact_sha256"])
    pool = _rows(folder, "provider-prefilter-pool.jsonl", provider["artifact_sha256"])
    decisions = _rows(folder, "broad-screen-results.jsonl", candidates["artifact_sha256"])
    _require(
        universe and pool.keys() == decisions.keys(),
        "missing universe or inconsistent screening rows",
    )
    if sharded:
        attempts, stamp = _snapshot_estimates(folder, summary, audit, provider, universe)
        latest = max(latest, stamp)
    else:
        enriched = _rows(folder, "enriched-estimates.jsonl", provider["enriched_estimates_sha256"])
        attempts = {}
        # normalize_estimate_frame stamps every direct row with this run's as-of.
        analysis = _instant(summary["analysis_as_of"])
        for symbol, row in enriched.items():
            status = row["estimate_normalization_status"]
            _require(status in ("valid", "unavailable"), "invalid estimate status")
            _require(
                _instant(row["forward_estimate_as_of"]) == analysis, "direct estimate date mismatch"
            )
            attempts[symbol] = status
    valid = {s for s, state in attempts.items() if state in ("valid", "evaluable")}
    _require(attempts.keys() <= universe.keys(), "estimate outside listing universe")
    _validate_timing(pool, decisions, universe, summary)
    _validate_pool(pool, provider, valid)
    selected = _selections(audit, summary, decisions)
    _validate_status(summary, selected, sharded)
    expected = derive_ranking_scope_from_audit(audit, deep_dive_count=len(selected))
    _require(
        not validate_coverage_block(summary)
        and summary["ranking_scope"] == expected["ranking_scope"],
        "inconsistent ranking scope",
    )

    def check_count(actual, *counts):
        _require(
            type(actual) is int
            and actual >= 0
            and all(type(v) is int and v == actual for v in counts),
            "inconsistent discovery counts",
        )

    check_count(
        len(universe),
        summary["listing_universe_count"],
        audit["universe"]["row_count"],
        provider["input_row_count"],
    )
    check_count(
        len(attempts),
        summary["estimate_seed_count"],
        summary["economic_attempt_count"],
        provider["economic_attempt_count"],
        expected["economic_attempt_count"],
    )
    check_count(
        len(valid),
        summary["valid_estimate_count"],
        summary["economically_evaluable_count"],
        provider["economically_evaluable_count"],
    )
    check_count(
        len(pool),
        summary["provider_prefilter_pool_count"],
        provider["selected_count"],
        candidates["row_count"],
    )
    check_count(len(selected), summary["deep_dive_count"])
    probes = provider["quality_probe"]["attempted"]
    check_count(len(probes) if isinstance(probes, list) else probes, summary["quality_probe_count"])
    queue_count = audit["enrichment"]["unresolved_count"]
    check_count(
        queue_count,
        summary["enrichment_queue_count"],
        audit["enrichment"].get("queue_count", queue_count),
    )
    return summary, latest, universe, attempts, valid, pool, decisions, selected


def measure_recall(gold_set: Path, run_dir: Path) -> dict:
    version, kind, dates = _gold(gold_set)
    summary, latest, universe, attempts, valid, pool, decisions, selected = _run(run_dir)
    ranks = {s: i for i, s in enumerate(pool, 1)}
    rows = []
    lanes = Counter()
    for symbol, cutoff in dates.items():
        row = {"symbol": symbol, "as_of": cutoff.isoformat()}
        rows.append(row)
        if latest.date() > cutoff:
            row["status"] = "after_gold_as_of"
            continue
        memberships = pool[symbol]["provider_prefilter_lanes"] if symbol in pool else []
        lanes.update(memberships)
        row.update(
            status="eligible",
            listed=symbol in universe,
            seeded=symbol in attempts,
            valid_estimate=(symbol in valid if symbol in attempts else None),
            estimate_status=attempts.get(symbol),
            provider_pool=symbol in pool,
            pool_rank=ranks.get(symbol),
            top_30=symbol in ranks and ranks[symbol] <= 30,
            top_50=symbol in ranks and ranks[symbol] <= 50,
            lanes=memberships,
            screen_status=decisions[symbol]["decision"]["status"] if symbol in decisions else None,
            deep_dive=symbol in selected,
            false_exclusion=symbol in valid and symbol not in pool,
        )
    eligible = [r for r in rows if r["status"] == "eligible"]
    totals = {
        field: sum(r[field] is True for r in eligible)
        for field in (
            "listed",
            "seeded",
            "valid_estimate",
            "provider_pool",
            "top_30",
            "top_50",
            "deep_dive",
            "false_exclusion",
        )
    }
    return {
        "gold_version": version,
        "gold_kind": kind,
        "gold_count": len(rows),
        "eligible_count": len(eligible),
        "estimate_acquisition_mode": summary["estimate_acquisition_mode"],
        "run_status": summary["status"],
        "ranking_scope": summary["ranking_scope"],
        "analysis_as_of": summary["analysis_as_of"],
        "latest_evidence_at": latest.isoformat(),
        "stage_counts": totals,
        "recall_at_30": totals["top_30"] / len(eligible) if eligible else None,
        "recall_at_50": totals["top_50"] / len(eligible) if eligible else None,
        "false_exclusion_rate": totals["false_exclusion"] / totals["valid_estimate"]
        if totals["valid_estimate"]
        else None,
        "lane_coverage": {lane: lanes[lane] for lane in sorted(ALLOWED_LANES)},
        "symbols": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold-set", required=True, type=Path)
    parser.add_argument("--run-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        report = measure_recall(args.gold_set, args.run_dir)
    except (ValueError, TypeError, KeyError, OSError, OverflowError, yaml.YAMLError) as error:
        print(f"Error: invalid discovery evidence: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["eligible_count"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
