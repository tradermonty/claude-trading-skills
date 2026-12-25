"""Optional point-in-time evidence for a single live VCP screen."""

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from _report_provenance import documented
from evaluation_coverage import build_evaluation_coverage


def classify(reason, rejection, result):
    if reason is not None:
        return "unavailable", reason
    if result is None:
        if rejection is None:
            raise ValueError("missing filter decision")
        return "rejected", rejection
    if (result.get("breakout_today") or {}).get("triggered_today"):
        return "breakout", "pivot_cross_today"
    if (result.get("early_entry") or {}).get("triggered_today"):
        return "breakout", "early_entry_today"
    if (result.get("setup_candidate") or {}).get("candidate"):
        return "setup", "setup_candidate"
    if result.get("valid_vcp") and result.get("execution_state") in ("Pre-breakout", "Breakout"):
        return "setup", "valid_vcp_in_range"
    return "non_setup", "no_active_setup"


def export_observations(
    directory, outcomes, rejected, analyses, eligible, sessions, metadata, args
):
    """Do not infer observation availability from the last price bar."""
    lookup = {r["symbol"]: r for r in analyses}
    included = {r["symbol"] for r in eligible}
    rows = []
    for symbol, reason in sorted(outcomes.items()):
        result = lookup.get(symbol)
        status, code = classify(reason, rejected.get(symbol), result)
        r = result or {}
        early = r.get("early_entry") or {}
        rows.append(
            {
                "symbol": symbol,
                "session": sessions.get(symbol),
                "status": status,
                "reason": code,
                "evaluated": reason is None,
                "eligible_before_top": symbol in included,
                "execution_state": r.get("execution_state"),
                "valid_vcp": r.get("valid_vcp"),
                "score": r.get("composite_score"),
                "pivot": (r.get("vcp_pattern") or {}).get("pivot_price"),
                "setup_pivot": (r.get("setup_candidate") or {}).get("pivot_price"),
                "breakout_pivot": (r.get("breakout_today") or {}).get("pivot_price"),
                "early_entry_today": early.get("triggered_today")
                if early.get("data_available")
                else None,
                "early_entry_level": early.get("pause_high"),
                "volume_dry_up_ratio": (r.get("volume_pattern") or {}).get("dry_up_ratio"),
                "distance_from_pivot_pct": r.get("distance_from_pivot_pct"),
            }
        )
    config = {
        k: metadata[k]
        for k in ("universe_description", "max_candidates", "ext_threshold", "tuning_params")
    }
    config.update(
        mode=args.mode,
        min_atr_pct=args.min_atr_pct,
        max_above_pivot=args.max_above_pivot,
        max_risk=args.max_risk,
        no_require_valid_vcp=args.no_require_valid_vcp,
    )
    run_id = uuid4().hex
    payload = documented(
        {
            "schema_version": "vcp-observations/v1",
            "source": "vcp-screener",
            "run_id": run_id,
            "config": config,
            "provider_published_at": None,
            "evaluation_coverage": build_evaluation_coverage(outcomes),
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
    target = dest / f"vcp_observations_{run_id}.json"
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
