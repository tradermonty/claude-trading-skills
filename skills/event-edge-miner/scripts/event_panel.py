"""Read a pinned research_panel 1.0 snapshot and its #1026 structural report."""

import csv
import hashlib
import io
import json
import math
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timezone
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
        or universe.get("membership_kind", "point_in_time") != "point_in_time"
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


NY = ZoneInfo("America/New_York")


def instant(value):
    if not isinstance(value, str) or "T" not in value:
        raise ValueError("Require ISO timestamp")
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("Require timezone offset")
    return stamp.astimezone(timezone.utc)


@dataclass
class Panel:
    days: list
    closes: list
    bars: dict
    roster: list
    terminal: dict

    def open_at(self, i):
        return (
            datetime.fromisoformat(self.days[i] + "T09:30")
            .replace(tzinfo=NY)
            .astimezone(timezone.utc)
        )

    def payoff(self, sid, entry, exit_index):
        last, ret = self.terminal.get(sid, (len(self.days), None))
        if last < entry:
            raise KeyError("No entry")
        price = self.bars[entry, sid][0]
        if last < exit_index:
            return self.bars[last, sid][1] * (1 + ret) / price
        return self.bars[exit_index, sid][0] / price


def load(path, report_path, pin):
    report = json.loads(report_path.read_bytes(), object_pairs_hook=unique)
    manifest, blobs = read_files(path, report, pin)
    period = manifest["period"]
    calendar = sorted(
        (r["date"], instant(r["close_at"]))
        for r in records(blobs["calendar_file"])
        if period["start"] <= r["date"] <= period["end"]
    )
    days = [d for d, _ in calendar]
    index = {d: i for i, d in enumerate(days)}
    if len(index) != len(days) or len(days) < 3:
        raise ValueError("Invalid calendar")
    panel = Panel(days, [c for _, c in calendar], {}, [{} for d in days], {})
    for i, (day, c) in enumerate(calendar):
        if c.astimezone(NY).date().isoformat() != day or c <= panel.open_at(i):
            raise ValueError("Invalid session close")
    for r in records(blobs["membership_file"]):
        for i, d in enumerate(days):
            if r["start_date"] <= d and (not r["end_date"] or d <= r["end_date"]):
                panel.roster[i][r["security_id"]] = r["industry"]
    for r in records(blobs["security_master_file"]):
        last = r["delisting_date"]
        if last and days[0] <= last <= days[-1]:
            ret = float(r["terminal_outcome"])
            if not -1 <= ret <= 10:
                raise ValueError("Invalid terminal return")
            # A non-session delisting date settles at the last session on or before it.
            panel.terminal[r["security_id"]] = (bisect_right(days, last) - 1, ret)
    for r in records(blobs["observations_file"]):
        if r["date"] not in index:
            continue
        i = index[r["date"]]
        key = (i, r["security_id"])
        stamp = instant(r[manifest["as_of_clock"]["availability_column"]])
        if key in panel.bars or stamp < panel.closes[i]:
            raise ValueError("Duplicate or premature bar")
        if float(r["volume"]) == 0:
            continue
        positive(r["volume"])
        panel.bars[key] = (positive(r["open"]), positive(r["close"]), stamp)
    return panel, report
