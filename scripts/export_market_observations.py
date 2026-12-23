"""Export local market-regime report pairs as JSONL. See workflows/README.md."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path

from scripts.evaluation_coverage import validate_evaluation_coverage

# Reuse the same vendored handoff policy as the workflow, without changing sys.path.
contract = import_module("skills.market-breadth-analyzer.scripts.provenance_contract")
SOURCES = {
    "breadth": (
        "breadth_level_trend",
        "current_8ma",
        "breadth_8ma",
        "8-session moving average of the breadth index",
    ),
    "uptrend": (
        "market_breadth",
        "ratio",
        "uptrend_ratio",
        "Share in uptrend across the all worksheet",
    ),
}


def utc(value):
    if not isinstance(value, str):
        raise ValueError("timestamp required")
    instant = datetime.fromisoformat(
        value.removesuffix("Z") + ("+00:00" if value.endswith("Z") else "")
    )
    if instant.tzinfo is None:
        raise ValueError("include timezone in timestamp")
    try:
        return instant.astimezone(timezone.utc)
    except OverflowError:
        # argparse turns ValueError, not OverflowError, into a usage error.
        raise ValueError("timestamp out of range") from None


def mapping(obj):
    return obj if isinstance(obj, dict) else {}


def unique_fields(pairs):
    """Never let the last occurrence silently replace an earlier timestamp or value."""
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON field: {key!r}")
        obj[key] = value
    return obj


def read_report(path):
    raw = Path(path).read_bytes()
    report = json.loads(raw, object_pairs_hook=unique_fields)
    if not isinstance(report, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return hashlib.sha256(raw).hexdigest(), report


def check_pair(reports, observed, cutoff, max_age):
    flags = set()
    provenance = [mapping(d.get("data_provenance")) for d in reports]
    runs = [p.get("run_id") for p in provenance]
    if not all(isinstance(run, str) and run.strip() for run in runs):
        flags.add("unverified_input")
    elif runs[0] != runs[1]:
        flags.add("mixed_run")
    if observed is None:
        flags.add("unknown_availability")
    sessions = []
    for source, report, p in zip(SOURCES, reports, provenance):
        components = mapping(report.get("components"))
        expected = SOURCES[source][0]
        primary = components.get(expected)
        if not isinstance(primary, dict) or any(
            name != expected and name in components for name, *_ in SOURCES.values()
        ):
            flags.add("unverified_input")
        # Each writer repeats the session in the primary metric and its metadata.
        # An older report may omit these fields, but they must never disagree.
        metadata = mapping(report.get("metadata"))
        dates = [(mapping(primary), "date")]
        if source == "breadth":
            dates.append((mapping(metadata.get("data_freshness")), "latest_date"))
        else:
            dates.append((metadata, "latest_data_date"))
        if any(key in block and block[key] != p.get("as_of") for block, key in dates):
            flags.add("session_mismatch")
        coverage = report.get("evaluation_coverage")
        if validate_evaluation_coverage(coverage):
            flags.add("invalid_coverage")
        elif coverage["verdict"] != "complete":
            flags.add("incomplete_coverage")
        try:
            retrieved = utc(p.get("retrieved_at"))
            if observed and retrieved > observed:
                flags.add("retrieval_after_observation")
            # Current writers use local wall time. Only offset-aware metadata
            # can independently disprove the caller's receipt timestamp.
            generated = metadata.get("generated_at")
            if generated is not None:
                stamp = (
                    datetime.fromisoformat(generated.replace("Z", "+00:00"))
                    if isinstance(generated, str)
                    else None
                )
                if stamp is None:
                    flags.add("unverified_input")
                elif stamp.tzinfo and observed and stamp > observed:
                    flags.add("generated_after_observation")
            contract.validate_handoff(
                p,
                run_id=p.get("run_id"),
                evaluation=(cutoff or observed or retrieved).isoformat(),
                max_age_days=max_age,
            )
            sessions.append(p["as_of"])
        except (ValueError, OverflowError) as exc:
            flags.add(
                "stale_session" if str(exc) == "primary data is stale" else "unverified_input"
            )
    if len(set(sessions)) > 1:
        flags.add("session_mismatch")
    return sorted(flags)


def metrics(source, report):
    component, key, metric, definition = SOURCES[source]
    fields = mapping(mapping(report.get("components")).get(component))
    ratio = fields.get(key) if fields.get("data_available", True) is True else None
    yield metric, definition, "fraction", ratio
    yield (
        source + "_composite",
        f"Reported {source} composite score",
        "points",
        mapping(report.get("composite")).get("composite_score"),
    )


def composite_quality(report):
    """Return (flags, missing_reason) for a report's composite score.

    uptrend-analyzer scores an unavailable component as a neutral 50 and
    market-breadth-analyzer reweights the rest (50 when none is left), even when
    worksheet coverage is complete. A composite from fewer than all components,
    or with no usable component counts, is audit-only; one from no component is
    missing.
    """
    quality = mapping(mapping(report.get("composite")).get("data_quality"))
    available, total = quality.get("available_count"), quality.get("total_components")
    if type(available) is not int or type(total) is not int or not 0 <= available <= total:
        return ["composite_quality_unknown"], None
    if total == 0 or available == 0:
        return [], "no_components_available"
    return (["partial_composite"] if available < total else []), None


def observations(pair, cutoff, max_age):
    time, breadth, uptrend = pair
    observed = None if time == "unknown" else utc(time)
    if cutoff and (not observed or observed > cutoff):
        return
    inputs = [read_report(path) for path in (breadth, uptrend)]
    flags = check_pair([report for _, report in inputs], observed, cutoff, max_age)
    if cutoff and flags:
        return
    revision = hashlib.sha256("".join(digest for digest, _ in inputs).encode()).hexdigest()
    for source, (digest, report) in zip(SOURCES, inputs):
        p = mapping(report.get("data_provenance"))
        try:
            retrieved = utc(p.get("retrieved_at")).isoformat()
        except (ValueError, OverflowError):
            retrieved = None
        coverage = report.get("evaluation_coverage")
        for metric, definition, unit, value in metrics(source, report):
            extra, reason = composite_quality(report) if unit == "points" else ([], None)
            row_flags = sorted(set(flags) | set(extra))
            if cutoff and row_flags:
                continue
            valid = type(value) in (float, int) and 0 <= value <= (1 if unit == "fraction" else 100)
            valid = valid and reason is None
            yield {
                "schema_version": "1.0",
                "metric": metric,
                "definition": definition,
                "unit": unit,
                "value": value if valid else None,
                "missing_reason": None if valid else (reason or "missing_or_invalid"),
                "source_session": p.get("as_of") if isinstance(p.get("as_of"), str) else None,
                "run_id": p.get("run_id") if isinstance(p.get("run_id"), str) else None,
                "retrieved_at": retrieved,
                "provider_published_at": None,
                "observed_at": observed.isoformat() if observed else None,
                "available_at": observed.isoformat() if observed and not row_flags else None,
                "report_sha256": digest,
                "revision_id": revision,
                "coverage": None if validate_evaluation_coverage(coverage) else coverage,
                "flags": row_flags,
            }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pair",
        nargs=3,
        action="append",
        required=True,
        metavar=("OBSERVED_AT", "BREADTH", "UPTREND"),
    )
    parser.add_argument("--as-of", type=utc, help="Only eligible pairs available by this timestamp")
    parser.add_argument("--max-age-days", type=int, default=3)
    args = parser.parse_args(argv)
    if args.max_age_days < 0:
        parser.error("max age must be nonnegative")
    rows = {}
    try:
        for pair in args.pair:
            for row in observations(pair, args.as_of, args.max_age_days):
                key = (row["revision_id"], row["metric"])
                # Prefer the first verified receipt, independent of argument order.
                rank = (row["available_at"] is None, row["observed_at"] or "~")
                if key not in rows or rank < rows[key][0]:
                    rows[key] = (rank, row)
        for _, row in sorted(
            rows.values(), key=lambda item: (item[0], item[1]["revision_id"], item[1]["metric"])
        ):
            print(json.dumps(row, sort_keys=True, allow_nan=False))
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
