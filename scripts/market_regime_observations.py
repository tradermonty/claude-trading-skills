#!/usr/bin/env python3
"""Export time-stamped market regime observations from saved reports (#1255).

Reads saved ``market-breadth-analyzer`` and ``uptrend-analyzer`` JSON reports
from explicit local paths and appends one JSONL record per metric to a local
store. Nothing is fetched, published or traded.

Each record states when its value was available to the observer. The provider's
publication time is unknown and stays ``null``; it is never inferred from the
session date, a filename or the time a historical row was downloaded. A query
returns, for each source, session and metric, the latest revision whose
``available_at`` is not after the cutoff, so a query made before a revision
recovers the earlier value.

Usage:
    python3 scripts/market_regime_observations.py export --store obs.jsonl \
        --breadth reports/market_breadth_2026-12-19_063000.json \
        --uptrend reports/uptrend_analysis_2026-12-19_063100.json
    python3 scripts/market_regime_observations.py query --store obs.jsonl \
        --as-of 2026-12-19T14:00:00Z

Exit code 0 on success, 1 on an invalid input or option value, 2 on an
unreadable or malformed store. argparse usage errors also exit 2.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evaluation_coverage import validate_evaluation_coverage  # noqa: E402
from validate_provenance import validate_provenance  # noqa: E402

SCHEMA_VERSION = "market-regime-observations/v1"
DEFAULT_MAX_AGE_DAYS = 3
MIN_YEAR, MAX_YEAR = 1900, 2200
SKILL_MARKERS = {
    "market-breadth-analyzer": ("breadth_level_trend", "ma_crossover"),
    "uptrend-analyzer": ("market_breadth", "sector_participation"),
}
STORE_KEYS = (
    "source_skill",
    "source_session",
    "source_report_sha256",
    "revision_id",
    "metric_id",
    "value",
)

FRACTION = "fraction_0_1"
SCORE = "score_0_100"

# metric_id -> (key path in the report, kind, unit, definition)
METRICS: dict[str, dict[str, tuple[tuple[str, ...], str, str, str]]] = {
    "market-breadth-analyzer": {
        "breadth.index_8ma": (
            ("components", "breadth_level_trend", "current_8ma"),
            "raw_ratio",
            FRACTION,
            "8-day moving average of the S&P 500 breadth index",
        ),
        "breadth.index_200ma": (
            ("components", "breadth_level_trend", "current_200ma"),
            "raw_ratio",
            FRACTION,
            "200-day moving average of the S&P 500 breadth index",
        ),
        "breadth.ma_gap": (
            ("components", "ma_crossover", "gap"),
            "raw_ratio",
            "fraction_difference",
            "8-day minus 200-day moving average of the breadth index",
        ),
        "breadth.composite_score": (
            ("composite", "composite_score"),
            "composite_score",
            SCORE,
            "market-breadth-analyzer composite health score",
        ),
    },
    "uptrend-analyzer": {
        "uptrend.ratio": (
            ("components", "market_breadth", "ratio"),
            "raw_ratio",
            FRACTION,
            "share of the all-stock universe in an uptrend",
        ),
        "uptrend.ratio_ma10": (
            ("components", "market_breadth", "ma_10"),
            "raw_ratio",
            FRACTION,
            "10-day moving average of the uptrend ratio",
        ),
        "uptrend.sector_spread": (
            ("components", "sector_participation", "spread"),
            "raw_ratio",
            FRACTION,
            "highest minus lowest sector uptrend ratio",
        ),
        "uptrend.sectors_in_uptrend": (
            ("components", "sector_participation", "uptrend_count"),
            "count",
            "sectors",
            "number of sectors whose uptrend ratio is in an uptrend",
        ),
        "uptrend.composite_score": (
            ("composite", "composite_score"),
            "composite_score",
            SCORE,
            "uptrend-analyzer composite score after warning penalties",
        ),
    },
}


class InputError(ValueError):
    """An argument or report that cannot be exported."""


class StoreError(ValueError):
    """A store that cannot be read or does not match this format."""


def utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_utc(text: Any) -> datetime | None:
    """Parse a timezone-aware ISO timestamp; date-only or naive values are None."""
    if not isinstance(text, str) or "T" not in text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if moment.tzinfo is None:
            return None
        moment = moment.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None
    # Keep far-off years out so later timezone conversions cannot overflow.
    return moment if MIN_YEAR <= moment.year <= MAX_YEAR else None


def _lookup(report: dict, path: tuple[str, ...]) -> tuple[Any, str | None]:
    node: Any = report
    for depth, key in enumerate(path):
        if not isinstance(node, dict) or key not in node:
            return None, "absent_in_report"
        if depth == len(path) - 2 and isinstance(node[key], dict):
            if node[key].get("data_available") is False:
                return None, "component_unavailable"
        node = node[key]
    if isinstance(node, bool) or not isinstance(node, (int, float)):
        return None, "not_numeric"
    try:
        finite = math.isfinite(node)
    except OverflowError:
        finite = False
    return (node, None) if finite else (None, "not_numeric")


def check_report_skill(skill: str, report: dict) -> None:
    """Refuse a report passed under the other skill's flag."""
    components = report.get("components")
    markers = SKILL_MARKERS[skill]
    if not isinstance(components, dict) or not any(key in components for key in markers):
        flag = "--breadth" if skill == "market-breadth-analyzer" else "--uptrend"
        raise InputError(f"{flag} file is not a {skill} report (no {' or '.join(markers)})")


def _timezone(provenance: Any) -> ZoneInfo:
    name = provenance.get("timezone") if isinstance(provenance, dict) else None
    try:
        return ZoneInfo(name) if isinstance(name, str) and name else ZoneInfo("UTC")
    except (KeyError, ValueError):
        return ZoneInfo("UTC")


def _session_date(provenance: Any) -> str | None:
    """Session date from ``as_of``; a timestamp is read in the declared timezone."""
    as_of = provenance.get("as_of") if isinstance(provenance, dict) else None
    if not isinstance(as_of, str):
        return None
    moment = parse_utc(as_of)
    if moment is not None:
        return moment.astimezone(_timezone(provenance)).date().isoformat()
    try:
        return date.fromisoformat(as_of).isoformat()
    except ValueError:
        return None


def _retrieved_at(provenance: Any) -> datetime | None:
    """Parse ``retrieved_at`` on its own, so other provenance errors never drop it."""
    return parse_utc(provenance.get("retrieved_at")) if isinstance(provenance, dict) else None


def _provenance_flags(
    provenance: Any,
    *,
    retrieved: datetime | None,
    session: str | None,
    available: datetime,
    now: datetime,
    max_age_days: int,
) -> list[str]:
    flags = []
    unverified = bool(validate_provenance(provenance)) or retrieved is None or session is None
    tz = _timezone(provenance)
    if retrieved is not None and retrieved > now:
        unverified = True
    if retrieved is not None and session is not None:
        if retrieved.astimezone(tz).date() < date.fromisoformat(session):
            unverified = True
    if unverified:
        flags.append("unverified_input")
    if session is not None:
        age = (available.astimezone(tz).date() - date.fromisoformat(session)).days
        if age > max_age_days:
            flags.append("stale_session")
    return flags


def _coverage(report: dict) -> tuple[dict, list[str]]:
    block = report.get("evaluation_coverage")
    if block is None:
        return {"verdict": "missing"}, ["incomplete_coverage"]
    if validate_evaluation_coverage(block):
        return {"verdict": "invalid"}, ["incomplete_coverage"]
    summary = {k: block[k] for k in ("verdict", "universe_size", "evaluated", "not_evaluated")}
    return summary, ([] if block["verdict"] == "complete" else ["incomplete_coverage"])


def _composite_quality(report: dict) -> str | None:
    """Return None when every component fed the composite, else a quality label.

    uptrend-analyzer scores an unavailable component as a neutral 50, and
    market-breadth-analyzer reweights the remaining components (50 when none is
    left). Either way the composite rests on fewer inputs, so it is flagged, and
    one built from no component is treated as missing.
    """
    composite = report.get("composite")
    quality = composite.get("data_quality") if isinstance(composite, dict) else None
    available = quality.get("available_count") if isinstance(quality, dict) else None
    total = quality.get("total_components") if isinstance(quality, dict) else None
    if type(available) is not int or type(total) is not int or total <= 0:
        return "unknown"
    if available <= 0:
        return "none"
    return None if available >= total else "partial"


def _metric_record(
    report: dict, metric: tuple, quality: str | None
) -> tuple[Any, str | None, list[str]]:
    path, kind, _unit, _definition = metric
    value, missing_reason = _lookup(report, path)
    if kind != "composite_score" or quality is None:
        return value, missing_reason, []
    if quality == "none" and missing_reason is None:
        return None, "no_components_available", []
    return value, missing_reason, ["composite_partial"]


def _availability(
    skill: str,
    retrieved: datetime | None,
    asserted: datetime | None,
    recorded_at: datetime,
) -> tuple[datetime, datetime, str]:
    """Return (report_available, available, basis); availability is never before retrieval."""
    if asserted is not None:
        if retrieved is None:
            raise InputError(
                f"--report-available-at needs a readable retrieved_at in the {skill} report"
            )
        if asserted < retrieved:
            raise InputError(f"--report-available-at is before the {skill} report's retrieved_at")
    report_available = asserted or recorded_at
    available = max(report_available, retrieved) if retrieved else report_available
    return report_available, available, ("operator_asserted" if asserted else "recorded_at")


def _validate_report_timing(
    skill: str,
    report: dict,
    *,
    session: str | None,
    available: datetime,
) -> None:
    """Reject reports that could not have existed at their asserted availability."""
    metadata = report.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    generated_at = parse_utc(metadata.get("generated_at"))
    if generated_at is not None and generated_at > available:
        raise InputError(f"{skill} report was generated after its available_at")

    if session is None:
        return
    components = report.get("components")
    components = components if isinstance(components, dict) else {}
    if skill == "market-breadth-analyzer":
        explicit_sessions = (
            ("breadth_level_trend.date", components.get("breadth_level_trend"), "date"),
            (
                "metadata.data_freshness.latest_date",
                metadata.get("data_freshness"),
                "latest_date",
            ),
        )
    else:
        explicit_sessions = (
            ("market_breadth.date", components.get("market_breadth"), "date"),
            ("metadata.latest_data_date", metadata, "latest_data_date"),
        )
    for label, block, key in explicit_sessions:
        if isinstance(block, dict) and key in block and block[key] != session:
            raise InputError(
                f"{skill} report {label} does not match data_provenance.as_of"
            )


def _run_id(provenance: Any) -> str | None:
    run_id = provenance.get("run_id") if isinstance(provenance, dict) else None
    return run_id if isinstance(run_id, str) and run_id else None


def build_records(
    skill: str,
    raw: bytes,
    *,
    recorded_at: datetime,
    report_available_at: datetime | None,
    max_age_days: int,
    batch_run_ids: set[str | None],
) -> list[dict]:
    """Build one record per metric of a single report."""
    try:
        report = json.loads(raw)
    except (UnicodeDecodeError, ValueError) as exc:
        raise InputError(f"{skill} report is not valid JSON: {exc}") from exc
    if not isinstance(report, dict):
        raise InputError(f"{skill} report must be a JSON object")
    check_report_skill(skill, report)
    provenance = report.get("data_provenance")
    retrieved = _retrieved_at(provenance)
    session = _session_date(provenance)
    report_available, available, basis = _availability(
        skill, retrieved, report_available_at, recorded_at
    )
    _validate_report_timing(skill, report, session=session, available=available)
    flags = _provenance_flags(
        provenance,
        retrieved=retrieved,
        session=session,
        available=available,
        now=recorded_at,
        max_age_days=max_age_days,
    )
    coverage, coverage_flags = _coverage(report)
    run_id = _run_id(provenance)
    if run_id is None or len(batch_run_ids) > 1:
        flags.append("mixed_run")
    digest = hashlib.sha256(raw).hexdigest()
    shared = {
        "schema_version": SCHEMA_VERSION,
        "source_skill": skill,
        "source_session": session,
        "source_timezone": _timezone(provenance).key,
        "provider_published_at": None,
        "retrieved_at": utc_text(retrieved) if retrieved else None,
        "report_available_at": utc_text(report_available),
        "report_available_basis": basis,
        "available_at": utc_text(available),
        "recorded_at": utc_text(recorded_at),
        "run_id": run_id,
        "source_report_sha256": digest,
        "revision_id": f"sha256:{digest}",
        "coverage": coverage,
    }
    quality = _composite_quality(report)
    records = []
    for metric_id, metric in METRICS[skill].items():
        value, missing_reason, extra = _metric_record(report, metric, quality)
        _path, kind, unit, definition = metric
        records.append(
            {
                **shared,
                "metric_id": metric_id,
                "metric_kind": kind,
                "unit": unit,
                "definition": definition,
                "value": value,
                "missing_reason": missing_reason,
                "flags": sorted(set(flags + coverage_flags + extra)),
            }
        )
    return records


def _reject_constant(name: str) -> None:
    raise ValueError(f"non-finite number {name}")


def _optional_time(record: dict, key: str) -> bool:
    return record.get(key) is None or parse_utc(record.get(key)) is not None


def _store_record_errors(record: Any) -> list[str]:
    if not isinstance(record, dict) or record.get("schema_version") != SCHEMA_VERSION:
        return [f"not a {SCHEMA_VERSION} record"]
    missing = [key for key in STORE_KEYS if key not in record]
    if missing:
        return [f"lacks {', '.join(missing)}"]
    errors = []
    skill, metric = record["source_skill"], record["metric_id"]
    if not isinstance(skill, str) or skill not in METRICS or not isinstance(metric, str):
        errors.append("has an unknown source_skill or metric_id")
    elif metric not in METRICS[skill]:
        errors.append("has an unknown source_skill or metric_id")
    for key in ("available_at", "recorded_at"):
        if parse_utc(record.get(key)) is None:
            errors.append(f"has no valid {key}")
    if not _optional_time(record, "retrieved_at"):
        errors.append("has an invalid retrieved_at")
    if not isinstance(record["revision_id"], str) or not record["revision_id"]:
        errors.append("has no revision_id")
    return errors + _store_value_errors(record)


def _valid_session(session: Any) -> bool:
    if session is None:
        return True
    try:
        return isinstance(session, str) and date.fromisoformat(session).isoformat() == session
    except ValueError:
        return False


def _store_value_errors(record: dict) -> list[str]:
    errors = []
    if not _valid_session(record["source_session"]):
        errors.append("has an invalid source_session")
    value = record["value"]
    if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
        errors.append("has a non-numeric value")
    elif isinstance(value, float) and not math.isfinite(value):
        errors.append("has a non-finite value")
    flags = record.get("flags")
    if not isinstance(flags, list) or not all(isinstance(flag, str) for flag in flags):
        errors.append("has no list of string flags")
    run_id = record.get("run_id")
    if run_id is not None and not isinstance(run_id, str):
        errors.append("has a non-string run_id")
    tz = record.get("source_timezone")
    if tz is not None and not isinstance(tz, str):
        errors.append("has a non-string source_timezone")
    return errors


def load_store(path: Path, *, must_exist: bool = False) -> list[dict]:
    """Read the store; only ``export`` may start from a store that does not exist yet."""
    if not path.exists():
        if must_exist:
            raise StoreError(f"store {path} does not exist")
        return []
    records = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise StoreError(f"cannot read store {path}: {exc}") from exc
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line, parse_constant=_reject_constant)
        except ValueError as exc:
            raise StoreError(f"store line {number} is not valid JSON: {exc}") from exc
        errors = _store_record_errors(record)
        if errors:
            raise StoreError(f"store line {number} {errors[0]}")
        records.append(record)
    return records


def write_store(path: Path, records: list[dict]) -> None:
    """Rewrite the store atomically so a crash never leaves a partial line."""
    text = "".join(json.dumps(record, sort_keys=True, allow_nan=False) + "\n" for record in records)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        mode = path.stat().st_mode & 0o777
    else:
        umask = os.umask(0)
        os.umask(umask)
        mode = 0o666 & ~umask
    handle, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@contextlib.contextmanager
def store_lock(path: Path):
    """Hold an exclusive lock on ``<store>.lock`` so concurrent exports never drop records."""
    if fcntl is None:  # pragma: no cover - platforms without fcntl run unlocked
        yield
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _read_reports(args: argparse.Namespace) -> dict[str, bytes]:
    reports = {}
    for skill, path in (
        ("market-breadth-analyzer", args.breadth),
        ("uptrend-analyzer", args.uptrend),
    ):
        if path is None:
            continue
        try:
            reports[skill] = Path(path).read_bytes()
        except OSError as exc:
            raise InputError(f"cannot read {skill} report {path}: {exc}") from exc
    if not reports:
        raise InputError("pass --breadth, --uptrend or both")
    return reports


def _batch_run_ids(reports: dict[str, bytes]) -> set[str | None]:
    run_ids: set[str | None] = set()
    for raw in reports.values():
        try:
            provenance = json.loads(raw).get("data_provenance")
        except (UnicodeDecodeError, ValueError, AttributeError):
            provenance = None
        run_ids.add(_run_id(provenance))
    return run_ids


def export(args: argparse.Namespace, now: datetime) -> dict:
    asserted = None
    if args.report_available_at is not None:
        asserted = parse_utc(args.report_available_at)
        if asserted is None:
            raise InputError("--report-available-at must be an ISO timestamp with a timezone")
        if asserted > now:
            raise InputError("--report-available-at cannot be in the future")
    reports = _read_reports(args)
    run_ids = _batch_run_ids(reports)
    built = {
        skill: build_records(
            skill,
            raw,
            recorded_at=now,
            report_available_at=asserted,
            max_age_days=args.max_age_days,
            batch_run_ids=run_ids,
        )
        for skill, raw in reports.items()
    }
    store = Path(args.store)
    with store_lock(store):
        existing = load_store(store)
        known = {(r["source_skill"], r["source_report_sha256"]) for r in existing}
        added, skipped = [], []
        for skill, records in built.items():
            if (skill, records[0]["source_report_sha256"]) in known:
                skipped.append(skill)
            else:
                added.extend(records)
        if added:
            write_store(store, existing + added)
    return {"added_records": len(added), "duplicate_reports_skipped": skipped}


def _revision_order(record: dict) -> tuple:
    """Verified revisions outrank unverified ones; then the newest retrieval wins.

    Arrival time breaks a tie, then store order.
    """
    available = parse_utc(record["available_at"])
    retrieved = parse_utc(record.get("retrieved_at"))
    verified = retrieved is not None and "unverified_input" not in record["flags"]
    return (verified, retrieved or available, available)


def _visible(records: list[dict], cutoff: datetime, session: str | None, known_at) -> dict:
    visible: dict[tuple, list[dict]] = {}
    for record in records:
        if parse_utc(record["available_at"]) > cutoff:
            continue
        if known_at is not None and parse_utc(record["recorded_at"]) > known_at:
            continue
        if session is not None and record["source_session"] != session:
            continue
        # A record without a readable session never merges with another report.
        group = record["source_session"] or record["revision_id"]
        key = (record["source_skill"], group, record["metric_id"])
        visible.setdefault(key, []).append(record)
    return visible


def query(
    records: list[dict],
    cutoff: datetime,
    session: str | None,
    known_at: datetime | None = None,
    max_age_days: int = DEFAULT_MAX_AGE_DAYS,
) -> list[dict]:
    """Latest revision per (source, session, metric) available by the cutoff."""
    visible = _visible(records, cutoff, session, known_at)
    results = []
    for key in sorted(visible):
        ordered = sorted(visible[key], key=_revision_order)
        latest = ordered[-1]
        values = {json.dumps(r["value"]) for r in ordered}
        results.append(
            {
                **latest,
                "flags": list(latest["flags"]),
                "revisions_visible": len(ordered),
                "superseded_revision_ids": [r["revision_id"] for r in ordered[:-1]],
                "conflicting_values": len(values) > 1,
            }
        )
    _flag_mixed_sessions(results)
    _flag_stale_at_cutoff(results, cutoff, max_age_days)
    return results


def _flag_stale_at_cutoff(results: list[dict], cutoff: datetime, max_age_days: int) -> None:
    """Flag a session that is old at the query cutoff, counted in the source timezone."""
    for result in results:
        if result["source_session"] is None:
            continue
        tz = _timezone({"timezone": result.get("source_timezone")})
        age = (cutoff.astimezone(tz).date() - date.fromisoformat(result["source_session"])).days
        if age > max_age_days and "stale_at_cutoff" not in result["flags"]:
            result["flags"] = sorted(result["flags"] + ["stale_at_cutoff"])


def _flag_mixed_sessions(results: list[dict]) -> None:
    """Flag a session whose selected breadth and uptrend values come from different runs."""
    runs: dict[str, set] = {}
    for result in results:
        if result["source_session"] is not None:
            runs.setdefault(result["source_session"], set()).add(result.get("run_id"))
    for result in results:
        session_runs = runs.get(result["source_session"], set())
        if len(session_runs) > 1 and "mixed_run" not in result["flags"]:
            result["flags"] = sorted(result["flags"] + ["mixed_run"])


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("export", help="append observations from saved reports")
    exp.add_argument("--store", required=True, help="JSONL observation store path")
    exp.add_argument("--breadth", help="saved market-breadth-analyzer JSON report")
    exp.add_argument("--uptrend", help="saved uptrend-analyzer JSON report")
    exp.add_argument(
        "--report-available-at",
        help="UTC time the report was first available to you; defaults to the export time",
    )
    exp.add_argument("--max-age-days", type=int, default=DEFAULT_MAX_AGE_DAYS)
    qry = sub.add_parser("query", help="observations available by a cutoff")
    qry.add_argument("--store", required=True)
    qry.add_argument("--as-of", required=True, help="cutoff, ISO timestamp with a timezone")
    qry.add_argument("--session", help="restrict to one source session (YYYY-MM-DD)")
    qry.add_argument(
        "--known-at",
        help="ignore records exported after this time, to repeat an earlier query",
    )
    qry.add_argument("--max-age-days", type=int, default=DEFAULT_MAX_AGE_DAYS)
    return parser


def _cutoff(text: str | None, flag: str) -> datetime | None:
    if text is None:
        return None
    moment = parse_utc(text)
    if moment is None:
        raise InputError(f"{flag} must be an ISO timestamp with a timezone")
    return moment


def _run_query(args: argparse.Namespace) -> dict:
    cutoff = _cutoff(args.as_of, "--as-of")
    known_at = _cutoff(args.known_at, "--known-at")
    if args.session is not None and (not _valid_session(args.session)):
        raise InputError("--session must be a date (YYYY-MM-DD)")
    records = load_store(Path(args.store), must_exist=True)
    observations = query(records, cutoff, args.session, known_at, args.max_age_days)
    return {
        "schema_version": SCHEMA_VERSION,
        "as_of": utc_text(cutoff),
        "observations": observations,
    }


def main(argv: list[str] | None = None, now: datetime | None = None) -> int:
    args = _parser().parse_args(argv)
    now = now or datetime.now(timezone.utc)
    try:
        if args.max_age_days < 0:
            raise InputError("--max-age-days must be nonnegative")
        result = export(args, now) if args.command == "export" else _run_query(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except StoreError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: cannot write the store: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
