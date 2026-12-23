"""Optional point-in-time evidence for every symbol of a single CANSLIM screen."""

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from _report_provenance import documented

COMPONENTS = ("C", "A", "N", "S", "L", "I", "M")


def _row(symbol, reason, stock, rank, session):
    """One evaluated, partly evaluated or unavailable symbol; no invented score."""
    unavailable = stock["evaluation_unavailable"] if stock else {}
    evaluated = stock is not None and reason is None
    scores, reasons = {}, dict(unavailable)
    for component in COMPONENTS:
        result = stock[f"{component.lower()}_component"] if stock else {}
        if result.get("skipped"):
            reasons[component] = "disabled"
        scores[component] = None if component in reasons else result.get("score")
    check = stock["threshold_check"] if evaluated else {}
    if evaluated:
        status = "ranked"
        reason = "thresholds_met" if check["passes_all"] else "below_thresholds"
    else:
        status = "ranked_with_fallback" if stock else "unavailable"
    return {
        "symbol": symbol,
        "session": session,
        "status": status,
        "reason": reason,
        "evaluated": evaluated,
        "rank": rank,
        "composite_score": stock["composite_score"] if evaluated else None,
        "ranking_score": stock["composite_score"] if stock else None,
        "component_scores": scores,
        "component_reasons": reasons,
        "passes_all_thresholds": check.get("passes_all"),
        "failed_components": check.get("failed_components"),
    }


def build_rows(requested, outcomes, results, sessions):
    """Rows for the distinct requested symbols, independent of the display limit.

    `outcomes` is what evaluation_coverage counts: a reason, or None when every
    component was measured. A requested symbol without an outcome was past
    --max-candidates. `results` is the ranking before --top.
    """
    ranked = {}
    for rank, stock in enumerate(results, 1):
        ranked.setdefault(stock["symbol"], (stock, rank))
    rows = []
    for symbol in sorted(set(requested)):
        stock, rank = ranked.get(symbol, (None, None))
        row = _row(symbol, outcomes.get(symbol), stock, rank, sessions.get(symbol))
        if symbol not in outcomes:
            row.update(status="not_screened", reason="max_candidates")
        rows.append(row)
    return rows


def export_observations(directory, requested, outcomes, results, sessions, coverage, args):
    """Write the sidecar. Do not infer availability from the last price bar."""
    rows = build_rows(requested, outcomes, results, sessions)
    config = {
        "universe": "custom" if args.universe else "default",
        "max_candidates": args.max_candidates,
        "rs_benchmark": args.rs_benchmark,
        "rs_disabled": args.disable_rs,
    }
    run_id = uuid4().hex
    payload = documented(
        {
            "schema_version": "canslim-observations/v1",
            "source": "canslim-screener",
            "run_id": run_id,
            "config": config,
            # Outside config, so the digest does not depend on it.
            "display_limit": args.top,
            "provider_published_at": None,
            "evaluation_coverage": coverage,
            "not_screened": sum(row["status"] == "not_screened" for row in rows),
            "rows": rows,
        }
    )
    payload["retrieved_at"] = payload.get("data_provenance", {}).get("retrieved_at")
    payload["observed_at"] = datetime.now(timezone.utc).isoformat()
    payload["content_sha256"] = hashlib.sha256(
        json.dumps([config, rows], sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
    dest = Path(directory)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"canslim_observations_{run_id}.json"
    stream = tempfile.NamedTemporaryFile(dir=dest, delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            payload["available_at"] = datetime.now(timezone.utc).isoformat()
            stream.write(json.dumps(payload, allow_nan=False).encode())
            stream.flush()
            os.fsync(stream.fileno())
        # Close the temporary file before renaming it on Windows.
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return target
