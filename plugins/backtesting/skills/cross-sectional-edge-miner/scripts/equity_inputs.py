"""Read a pinned research_panel 1.0 snapshot and its #1026 structural report."""

import csv
import hashlib
import io
import json
import math
from datetime import datetime
from zoneinfo import ZoneInfo


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    output = dict(pairs)
    if len(output) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return output


def verify(report, pin, hashes):
    if (
        report["schema"] != "research_panel_check"
        or report["schema_version"] != "1.0"
        or report["status"] not in ("PASS", "WARN")
        or report["gate_flags"] != []
        or report["blocking_reasons"]
        or report["structural_checks"]["checks_skipped"]
        or any(f["severity"] == "blocking" for f in report["structural_checks"]["findings"])
    ):
        raise ValueError("Incomplete or blocked #1026 report")
    combined = digest("\n".join(sorted(hashes)).encode())
    payload = {
        "checker_version": report["checker_version"],
        "gate_flags": [],
        "input_hash": combined,
        "report_schema": report["schema"],
        "report_schema_version": report["schema_version"],
        "thresholds": {k: str(v) for k, v in report["thresholds"].items()},
    }
    calculated = digest(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode())
    if (
        combined != report["inputs"]["input_hash"]
        or pin != report["check_hash"]
        or pin != calculated
    ):
        raise ValueError("Panel or checker hash mismatch")


def read_files(path, report, pin):
    raw = path.read_bytes()
    manifest = json.loads(raw, object_pairs_hook=unique)
    hashes = [digest(raw)]
    if hashes[0] != report["inputs"]["manifest"]["sha256"]:
        raise ValueError("Manifest mismatch")
    universe = manifest["universe"]
    clock = manifest["as_of_clock"]
    actions = manifest["corporate_actions"]
    if (
        manifest["contract"] != "research_panel"
        or manifest["schema_version"] != "1.0"
        or universe["membership_kind"] != "point_in_time"
        or clock["decision_rule"] != "next_session_open"
        or clock["observation_time"] != "close"
        or clock["timezone"] != "America/New_York"
        or clock["decision_time"] != "09:30"
        or actions["total_return"] is not True
        or actions["price_adjustment"] != "split_and_dividend_adjusted"
        or actions["delisting_returns"] != "included"
    ):
        raise ValueError(
            "Require historical membership, next US open and total returns including delistings"
        )
    blobs = {}
    for role in ("calendar_file", "membership_file", "security_master_file", "observations_file"):
        rel = (universe if role in ("membership_file", "security_master_file") else manifest)[role]
        target = (path.parent / rel).resolve()
        if not target.is_relative_to(path.parent.resolve()):
            raise ValueError("Path outside panel directory")
        blobs[role] = target.read_bytes()
        hashes.append(digest(blobs[role]))
        if hashes[-1] != report["inputs"]["files"][role]["sha256"]:
            raise ValueError("File mismatch: " + role)
    verify(report, pin, hashes)
    return manifest, blobs


def records(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    names = [k.strip() for k in reader.fieldnames]
    if len(names) != len(set(names)) or not all(names):
        raise ValueError("Invalid CSV header")
    for row in reader:
        if None in row or None in row.values():
            raise ValueError("Malformed CSV row")
        yield {k.strip(): v.strip() for k, v in row.items()}


def positive(value):
    x = float(value)
    if not math.isfinite(x) or x <= 0:
        raise ValueError("Expected positive finite price or size")
    return x


def load(path, report_path, pin):
    report = json.loads(report_path.read_bytes(), object_pairs_hook=unique)
    manifest, blobs = read_files(path, report, pin)
    period = manifest["period"]
    days = sorted(
        r["date"]
        for r in records(blobs["calendar_file"])
        if period["start"] <= r["date"] <= period["end"]
    )
    if len(set(days)) != len(days) or not days:
        raise ValueError("Invalid calendar")
    for a, b in zip(days, days[1:]):
        if (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7]) > 1:
            raise ValueError("Missing month in calendar")
    roster = list(records(blobs["membership_file"]))
    master = {r["security_id"]: r for r in records(blobs["security_master_file"])}
    market = {}
    bars = {}
    calendar = set(days)
    for r in records(blobs["observations_file"]):
        day = r["date"]
        if day not in calendar:
            continue
        stamp = datetime.fromisoformat(r[manifest["as_of_clock"]["availability_column"]])
        if stamp.tzinfo is None:
            raise ValueError("Timestamp needs UTC offset")
        local = stamp.astimezone(ZoneInfo("America/New_York"))
        if local.date().isoformat() != day or local.hour < 16:
            raise ValueError("Require same-day post-close availability (16:00 ET or later)")
        benchmark = positive(r["market_close"])
        if market.setdefault(day, benchmark) != benchmark:
            raise ValueError("Inconsistent benchmark")
        history = bars.setdefault(r["security_id"], {})
        if day in history:
            raise ValueError("Duplicate observation")
        history[day] = (
            positive(r["open"]),
            positive(r["close"]),
            positive(r["market_cap"]),
            positive(r["volume"]),
        )
    return days, roster, master, bars, [market[d] for d in days], report
