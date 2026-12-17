"""Loading and declaration validation for the research panel contract (issue #1026).

The contract (``references/research-panel-contract.md``) is a JSON manifest that
points at CSV files. This module reads those files with the standard library
only, hashes them, validates the declarations and returns a ``Panel`` whose
unusable parts are ``None``. It never raises for bad *content*; problems become
findings so the report can say INSUFFICIENT_DATA instead of crashing.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

CONTRACT = "research_panel"
SCHEMA_VERSION = "1.0"

DECISION_RULES = ("next_session_open", "same_day_close")
SECURITY_TYPES = ("common_stock", "adr", "etf", "preferred", "reit", "other")
PRICE_ADJUSTMENTS = ("raw", "split_adjusted", "split_and_dividend_adjusted")
DELISTING_RETURNS = ("included", "excluded", "not_applicable")

ROSTER_COLUMNS = ["security_id", "start_date", "end_date", "industry"]
MASTER_COLUMNS = [
    "security_id",
    "symbol",
    "security_type",
    "listing_date",
    "delisting_date",
    "delisting_reason",
    "terminal_outcome",
]
OBS_COLUMNS = ["date", "security_id", "open", "high", "low", "close", "volume"]
CALENDAR_COLUMNS = ["date"]

SEVERITY_RANK = {"blocking": 0, "warning": 1, "info": 2}
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
MEMBERSHIP_KINDS = ("point_in_time", "fixed_basket")
AVAILABILITY_ATTESTATIONS = ("assumed_from_decision_rule",)


# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------


@dataclass
class _FindingBucket:
    severity: str
    message: str
    items: list = field(default_factory=list)
    details: dict | None = None


class FindingSet:
    """Accumulates findings by code; examples are capped when serialised."""

    def __init__(self) -> None:
        self._buckets: dict[str, _FindingBucket] = {}
        self.gate_flags: set[str] = set()

    def add(
        self,
        code: str,
        severity: str,
        message: str,
        items: list,
        details: dict | None = None,
    ) -> None:
        if not items:
            return
        bucket = self._buckets.get(code)
        if bucket is None:
            bucket = _FindingBucket(severity, message)
            self._buckets[code] = bucket
        bucket.items.extend(items)
        if details is not None:
            bucket.details = details

    def as_list(self, max_examples: int) -> list[dict]:
        ordered = sorted(
            self._buckets.items(), key=lambda kv: (SEVERITY_RANK[kv[1].severity], kv[0])
        )
        result = []
        for code, bucket in ordered:
            entry: dict[str, Any] = {
                "code": code,
                "severity": bucket.severity,
                "message": bucket.message,
                "count": len(bucket.items),
                "examples": bucket.items[:max_examples],
            }
            if bucket.details is not None:
                entry["details"] = bucket.details
            result.append(entry)
        return result


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def parse_date(text: Any) -> date | None:
    if not isinstance(text, str) or not _DATE_RE.match(text.strip()):
        return None
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        return None


def parse_number(text: Any) -> tuple[float | None, str | None]:
    """Return (value, None) or (None, reason) with reason not_numeric/not_finite."""
    if not isinstance(text, str) or "_" in text:
        return None, "not_numeric"
    try:
        value = float(text.strip())
    except ValueError:
        return None, "not_numeric"
    if not math.isfinite(value):
        return None, "not_finite"
    return value, None


def parse_timestamp(text: Any, tz: ZoneInfo) -> datetime | None:
    """Parse an ISO-8601 timestamp; naive values are read in ``tz``.

    A date without a time of day is rejected: a knowledge timestamp is required.
    """
    if not isinstance(text, str) or not _TIMESTAMP_RE.match(text.strip()):
        return None
    try:
        parsed = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=tz)


def parse_clock_time(text: Any) -> tuple[int, int] | None:
    if not isinstance(text, str):
        return None
    match = re.match(r"^(\d{2}):(\d{2})$", text.strip())
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    return (hour, minute) if hour < 24 and minute < 60 else None


def safe_name(text: Any) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(text)).strip("._")
    return cleaned or "unknown"


# ---------------------------------------------------------------------------
# Manifest declarations
# ---------------------------------------------------------------------------


def _nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _check_enum(errors: list[str], block: Any, key: str, allowed: tuple, path: str) -> None:
    value = block.get(key) if isinstance(block, dict) else None
    if value is None:
        errors.append(f"{path}.{key}: missing")
    elif value not in allowed:
        errors.append(f"{path}.{key}: {value!r} is not one of {list(allowed)}")


def _check_source(errors: list[str], source: Any) -> None:
    if not isinstance(source, dict):
        errors.append("source: missing or not an object")
        return
    for key in ("provider", "dataset"):
        if not _nonempty_str(source.get(key)):
            errors.append(f"source.{key}: missing or empty")
    try:
        retrieved = datetime.fromisoformat(
            str(source.get("retrieved_at")).strip().replace("Z", "+00:00")
        )
    except ValueError:
        retrieved = None
    if retrieved is None or retrieved.tzinfo is None:
        errors.append("source.retrieved_at: must be an ISO-8601 timestamp with a UTC offset or Z")


def _check_clock(errors: list[str], clock: Any) -> None:
    if not isinstance(clock, dict):
        errors.append("as_of_clock: missing or not an object")
        return
    try:
        ZoneInfo(str(clock.get("timezone")))
    except (KeyError, ValueError, OSError):
        errors.append(f"as_of_clock.timezone: {clock.get('timezone')!r} is not an IANA timezone")
    if not _nonempty_str(clock.get("observation_time")):
        errors.append("as_of_clock.observation_time: missing or empty")
    _check_enum(errors, clock, "decision_rule", DECISION_RULES, "as_of_clock")
    if "availability" in clock and clock["availability"] not in AVAILABILITY_ATTESTATIONS:
        errors.append(
            f"as_of_clock.availability: {clock['availability']!r} is not one of "
            f"{list(AVAILABILITY_ATTESTATIONS)} (or omit it)"
        )
    column = clock.get("availability_column")
    if column is not None and not _nonempty_str(column):
        errors.append("as_of_clock.availability_column: must be a column name or null")
    elif column is not None and column.strip() in OBS_COLUMNS:
        errors.append(
            "as_of_clock.availability_column: must be a separate knowledge-timestamp column, "
            f"not {column.strip()!r}"
        )
    if column is not None and parse_clock_time(clock.get("decision_time")) is None:
        errors.append(
            "as_of_clock.decision_time: required as HH:MM when availability_column is set"
        )


def _check_universe(errors: list[str], universe: Any) -> None:
    if not isinstance(universe, dict):
        errors.append("universe: missing or not an object")
        return
    for key in ("name", "membership_file", "security_master_file"):
        if not _nonempty_str(universe.get(key)):
            errors.append(f"universe.{key}: missing or empty")
    kind = universe.get("membership_kind")
    if kind is not None and kind not in MEMBERSHIP_KINDS:
        errors.append(
            f"universe.membership_kind: {kind!r} is not one of {list(MEMBERSHIP_KINDS)} (or omit it)"
        )
    allowed = universe.get("allowed_security_types")
    if not isinstance(allowed, list) or not allowed:
        errors.append("universe.allowed_security_types: must be a non-empty list")
        return
    bad = [a for a in allowed if a not in SECURITY_TYPES]
    if bad:
        errors.append(f"universe.allowed_security_types: {bad} not in {list(SECURITY_TYPES)}")


def _check_corporate_actions(errors: list[str], block: Any) -> None:
    if not isinstance(block, dict):
        errors.append("corporate_actions: missing or not an object")
        return
    _check_enum(errors, block, "price_adjustment", PRICE_ADJUSTMENTS, "corporate_actions")
    _check_enum(errors, block, "delisting_returns", DELISTING_RETURNS, "corporate_actions")
    if not isinstance(block.get("total_return"), bool):
        errors.append("corporate_actions.total_return: must be a boolean")


def _check_period(errors: list[str], period: Any) -> None:
    if not isinstance(period, dict):
        errors.append("period: missing or not an object")
        return
    start, end = parse_date(period.get("start")), parse_date(period.get("end"))
    if start is None:
        errors.append("period.start: missing or not YYYY-MM-DD")
    if end is None:
        errors.append("period.end: missing or not YYYY-MM-DD")
    if start and end and start > end:
        errors.append("period: start is after end")


def validate_declarations(manifest: dict) -> list[str]:
    """Return a list of declaration errors (empty when valid)."""
    errors: list[str] = []
    if manifest.get("contract") != CONTRACT:
        errors.append(f"contract: must be {CONTRACT!r}")
    version = manifest.get("schema_version")
    if version is None:
        errors.append("schema_version: missing")
    elif version != SCHEMA_VERSION:
        errors.append(f"schema_version: {version!r} is not supported (expected {SCHEMA_VERSION!r})")
    _check_source(errors, manifest.get("source"))
    _check_clock(errors, manifest.get("as_of_clock"))
    _check_universe(errors, manifest.get("universe"))
    for key in ("observations_file", "calendar_file"):
        if not _nonempty_str(manifest.get(key)):
            errors.append(f"{key}: missing or empty")
    _check_corporate_actions(errors, manifest.get("corporate_actions"))
    _check_period(errors, manifest.get("period"))
    return errors


# ---------------------------------------------------------------------------
# CSV loading
# ---------------------------------------------------------------------------


@dataclass
class LoadedFile:
    role: str
    path: str
    sha256: str | None = None
    rows: int | None = None
    records: list[dict] | None = None


def _file_hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _resolve(base: Path, rel: Any, role: str, findings: FindingSet) -> Path | None:
    if not _nonempty_str(rel):
        return None
    candidate = Path(rel)
    if candidate.is_absolute() or ".." in candidate.parts:
        findings.add(
            "file_path_invalid",
            "blocking",
            "Referenced file path must be relative and stay inside the manifest directory",
            [{"role": role, "path": rel}],
        )
        return None
    target = (base / candidate).resolve()
    try:
        target.relative_to(base.resolve())
    except ValueError:
        findings.add(
            "file_path_invalid",
            "blocking",
            "Referenced file path must be relative and stay inside the manifest directory",
            [{"role": role, "path": rel}],
        )
        return None
    if not target.is_file():
        findings.add(
            "file_missing",
            "blocking",
            "Referenced file does not exist",
            [{"role": role, "path": rel}],
        )
        return None
    return target


def _parse_header(
    header: list[str], role: str, rel: str, required: list[str], findings: FindingSet
) -> list[str] | None:
    names = [h.strip() for h in header]
    seen: dict[str, int] = {}
    for name in names:
        if name:
            seen[name] = seen.get(name, 0) + 1
    dups = sorted(n for n, c in seen.items() if c > 1)
    if dups:
        findings.add(
            "csv_duplicate_header",
            "blocking",
            "CSV header contains duplicate column names",
            [{"role": role, "path": rel, "columns": dups}],
        )
        return None
    missing = [c for c in required if c not in seen]
    if missing:
        findings.add(
            "csv_missing_columns",
            "blocking",
            "CSV is missing required columns",
            [{"role": role, "path": rel, "columns": missing}],
        )
        return None
    return names


def load_csv(
    base: Path, rel: Any, role: str, required: list[str], findings: FindingSet
) -> LoadedFile:
    """Read, hash and parse one CSV. ``records`` is None when it is unusable."""
    loaded = LoadedFile(role=role, path=rel if isinstance(rel, str) else "")
    target = _resolve(base, rel, role, findings)
    if target is None:
        return loaded
    raw = target.read_bytes()
    loaded.sha256 = _file_hash(raw)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        findings.add(
            "csv_unreadable",
            "blocking",
            "CSV is not valid UTF-8",
            [{"role": role, "path": rel}],
        )
        return loaded
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        records = _read_records(reader, role, rel, required, findings)
    except csv.Error as exc:
        findings.add(
            "csv_parse_error",
            "blocking",
            "CSV could not be parsed",
            [{"role": role, "path": rel, "line": reader.line_num, "error": str(exc)}],
        )
        return loaded
    if records is None:
        return loaded
    loaded.records = records
    loaded.rows = len(records)
    return loaded


def _read_records(
    reader: Any, role: str, rel: Any, required: list[str], findings: FindingSet
) -> list[dict] | None:
    header = next(reader, None)
    if header is None:
        findings.add(
            "csv_missing_columns",
            "blocking",
            "CSV is missing required columns",
            [{"role": role, "path": rel, "columns": list(required)}],
        )
        return None
    names = _parse_header(header, role, str(rel), required, findings)
    if names is None:
        return None
    records, malformed = [], []
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != len(names):
            malformed.append(
                {
                    "role": role,
                    "path": rel,
                    "line": reader.line_num,
                    "expected_fields": len(names),
                    "got_fields": len(row),
                }
            )
            continue
        cells = {n: c.strip() for n, c in zip(names, row) if n}
        cells["_line"] = reader.line_num
        records.append(cells)
    findings.add(
        "csv_row_malformed",
        "blocking",
        "CSV row has a different number of fields than the header (row dropped)",
        malformed,
    )
    return records


# ---------------------------------------------------------------------------
# Panel assembly
# ---------------------------------------------------------------------------


@dataclass
class Interval:
    start: date
    end: date | None
    industry: str
    line: int

    def contains(self, day: date) -> bool:
        return self.start <= day and (self.end is None or day <= self.end)


@dataclass
class Panel:
    manifest: dict
    decl_ok: bool
    files: dict[str, LoadedFile]
    manifest_sha256: str
    manifest_name: str = "manifest.json"
    availability_column: str | None = None
    availability_attested: bool = False
    retrieved_at: datetime | None = None
    tz: ZoneInfo | None = None
    period: tuple[date, date] | None = None
    allowed_types: set[str] = field(default_factory=set)
    calendar: list[date] | None = None
    roster: dict[str, list[Interval]] | None = None
    master_rows: list[dict] | None = None
    master: dict[str, dict] | None = None
    observations: list[dict] | None = None


def _date_issue(role: str, record: dict, column: str) -> dict:
    return {
        "role": role,
        "line": record["_line"],
        "column": column,
        "value": record.get(column, ""),
    }


def _parse_calendar(loaded: LoadedFile, findings: FindingSet) -> list[date] | None:
    if loaded.records is None:
        return None
    first_lines: dict[date, int] = {}
    bad, duplicates = [], []
    for rec in loaded.records:
        parsed = parse_date(rec["date"])
        if parsed is None:
            bad.append(_date_issue(loaded.role, rec, "date"))
        elif parsed in first_lines:
            duplicates.append(
                {
                    "role": loaded.role,
                    "date": parsed.isoformat(),
                    "first_line": first_lines[parsed],
                    "line": rec["_line"],
                }
            )
        else:
            first_lines[parsed] = rec["_line"]
    findings.add("invalid_date", "blocking", "Value is not a valid YYYY-MM-DD date", bad)
    findings.add("duplicate_calendar_date", "blocking", "Calendar date is repeated", duplicates)
    return sorted(first_lines)


def _parse_roster(loaded: LoadedFile, findings: FindingSet) -> dict[str, list[Interval]] | None:
    if loaded.records is None:
        return None
    roster: dict[str, list[Interval]] = {}
    bad, blank = [], []
    for rec in loaded.records:
        if not rec["security_id"]:
            blank.append({"role": loaded.role, "line": rec["_line"]})
            continue
        start = parse_date(rec["start_date"])
        end = parse_date(rec["end_date"]) if rec["end_date"] else None
        if start is None:
            bad.append(_date_issue(loaded.role, rec, "start_date"))
        if rec["end_date"] and end is None:
            bad.append(_date_issue(loaded.role, rec, "end_date"))
        if start is None or (rec["end_date"] and end is None):
            continue
        roster.setdefault(rec["security_id"], []).append(
            Interval(start, end, rec["industry"], rec["_line"])
        )
    findings.add("invalid_date", "blocking", "Value is not a valid YYYY-MM-DD date", bad)
    findings.add("blank_security_id", "blocking", "Row has a blank security_id", blank)
    return roster


def _parse_master(
    loaded: LoadedFile, findings: FindingSet
) -> tuple[list[dict] | None, dict[str, dict] | None]:
    if loaded.records is None:
        return None, None
    rows, bad, blank = [], [], []
    for rec in loaded.records:
        if not rec["security_id"]:
            blank.append({"role": loaded.role, "line": rec["_line"]})
            continue
        row = dict(rec)
        for column in ("listing_date", "delisting_date"):
            value = rec[column]
            row[column] = parse_date(value) if value else None
            if value and row[column] is None:
                bad.append(_date_issue(loaded.role, rec, column))
        rows.append(row)
    findings.add("invalid_date", "blocking", "Value is not a valid YYYY-MM-DD date", bad)
    findings.add("blank_security_id", "blocking", "Row has a blank security_id", blank)
    index: dict[str, dict] = {}
    for row in rows:
        index.setdefault(row["security_id"], row)
    return rows, index


def _parse_observations(loaded: LoadedFile, findings: FindingSet) -> list[dict] | None:
    if loaded.records is None:
        return None
    rows, bad, blank = [], [], []
    for rec in loaded.records:
        parsed = parse_date(rec["date"])
        if parsed is None:
            bad.append(_date_issue(loaded.role, rec, "date"))
            continue
        if not rec["security_id"]:
            blank.append({"role": loaded.role, "line": rec["_line"]})
            continue
        row = dict(rec)
        row["date"] = parsed
        rows.append(row)
    findings.add("invalid_date", "blocking", "Value is not a valid YYYY-MM-DD date", bad)
    findings.add("blank_security_id", "blocking", "Row has a blank security_id", blank)
    return rows


def _check_file_aliases(files: dict[str, LoadedFile], findings: FindingSet) -> None:
    """Two roles must not point at files with identical content."""
    by_hash: dict[str, list[str]] = {}
    for role in sorted(files):
        if files[role].sha256:
            by_hash.setdefault(files[role].sha256, []).append(role)
    findings.add(
        "file_role_alias",
        "blocking",
        "Two input roles point at files with identical content",
        [
            {"roles": roles, "sha256": digest}
            for digest, roles in sorted(by_hash.items())
            if len(roles) > 1
        ],
    )


def load_panel(
    manifest: dict, manifest_path: Path, manifest_bytes: bytes, findings: FindingSet
) -> Panel:
    """Validate declarations, load every referenced file, return a ``Panel``."""
    errors = validate_declarations(manifest)
    if errors:
        findings.add(
            "manifest_invalid",
            "blocking",
            "Manifest declarations are missing or invalid",
            errors,
        )
    base = manifest_path.parent
    universe = manifest.get("universe") if isinstance(manifest.get("universe"), dict) else {}
    availability = None
    clock = manifest.get("as_of_clock")
    if isinstance(clock, dict) and _nonempty_str(clock.get("availability_column")):
        availability = clock["availability_column"].strip()
    obs_required = OBS_COLUMNS + ([availability] if availability else [])
    files = {
        "membership_file": load_csv(
            base, universe.get("membership_file"), "membership_file", ROSTER_COLUMNS, findings
        ),
        "security_master_file": load_csv(
            base,
            universe.get("security_master_file"),
            "security_master_file",
            MASTER_COLUMNS,
            findings,
        ),
        "observations_file": load_csv(
            base, manifest.get("observations_file"), "observations_file", obs_required, findings
        ),
        "calendar_file": load_csv(
            base, manifest.get("calendar_file"), "calendar_file", CALENDAR_COLUMNS, findings
        ),
    }
    panel = Panel(
        manifest=manifest,
        decl_ok=not errors,
        files=files,
        manifest_sha256=_file_hash(manifest_bytes),
        manifest_name=manifest_path.name,
        availability_column=availability,
        availability_attested=isinstance(clock, dict)
        and clock.get("availability") in AVAILABILITY_ATTESTATIONS,
    )
    _check_file_aliases(files, findings)
    if panel.decl_ok:
        panel.retrieved_at = datetime.fromisoformat(
            manifest["source"]["retrieved_at"].strip().replace("Z", "+00:00")
        )
        panel.tz = ZoneInfo(manifest["as_of_clock"]["timezone"])
        panel.period = (
            parse_date(manifest["period"]["start"]),
            parse_date(manifest["period"]["end"]),
        )
        panel.allowed_types = set(universe["allowed_security_types"])
    panel.calendar = _parse_calendar(files["calendar_file"], findings)
    panel.roster = _parse_roster(files["membership_file"], findings)
    panel.master_rows, panel.master = _parse_master(files["security_master_file"], findings)
    panel.observations = _parse_observations(files["observations_file"], findings)
    return panel
