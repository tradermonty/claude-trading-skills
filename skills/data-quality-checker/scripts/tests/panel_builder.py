"""Synthetic research-panel builder shared by the research panel tests.

``clean_spec()`` returns a small, fully valid panel as plain Python data
(4 fictional securities x 5 sessions, one delisting). Tests mutate the spec and
call ``write_panel`` to materialise it as a manifest plus CSV files.
"""

from __future__ import annotations

import copy
import csv
import json
from pathlib import Path

SESSIONS = ["2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06"]
IDS = ["SEC0001", "SEC0002", "SEC0003", "SEC0004"]

OBS_FIELDS = ["date", "security_id", "open", "high", "low", "close", "volume", "available_at"]
ROSTER_FIELDS = ["security_id", "start_date", "end_date", "industry"]
MASTER_FIELDS = [
    "security_id",
    "symbol",
    "security_type",
    "listing_date",
    "delisting_date",
    "delisting_reason",
    "terminal_outcome",
]


def _obs_row(date: str, sid: str) -> dict:
    return {
        "date": date,
        "security_id": sid,
        "open": "10.00",
        "high": "11.00",
        "low": "9.50",
        "close": "10.50",
        "volume": "1000",
        # 22:00Z on the session date, long before the next session open (14:30Z, EST).
        "available_at": f"{date}T22:00:00Z",
    }


def clean_spec() -> dict:
    observations = []
    for date in SESSIONS:
        for sid in IDS:
            if sid == "SEC0004" and date > "2026-03-04":
                continue
            observations.append(_obs_row(date, sid))
    return {
        "manifest": {
            "contract": "research_panel",
            "schema_version": "1.0",
            "source": {
                "provider": "synthetic-provider",
                "dataset": "unit-test-panel",
                "retrieved_at": "2026-03-10T12:00:00Z",
                "notes": "fictional",
            },
            "as_of_clock": {
                "timezone": "America/New_York",
                "observation_time": "close",
                "decision_rule": "next_session_open",
                "decision_time": "09:30",
                "availability_column": "available_at",
            },
            "universe": {
                "name": "Test Universe",
                "membership_file": "membership.csv",
                "security_master_file": "security_master.csv",
                "allowed_security_types": ["common_stock", "adr"],
            },
            "observations_file": "observations.csv",
            "calendar_file": "calendar.csv",
            "corporate_actions": {
                "price_adjustment": "split_and_dividend_adjusted",
                "total_return": True,
                "delisting_returns": "included",
            },
            "period": {"start": "2026-03-02", "end": "2026-03-06"},
        },
        "membership": [
            {
                "security_id": "SEC0001",
                "start_date": "2026-01-02",
                "end_date": "",
                "industry": "Software",
            },
            {
                "security_id": "SEC0002",
                "start_date": "2026-01-02",
                "end_date": "",
                "industry": "Banks",
            },
            {
                "security_id": "SEC0003",
                "start_date": "2026-01-02",
                "end_date": "",
                "industry": "Retail",
            },
            {
                "security_id": "SEC0004",
                "start_date": "2026-01-02",
                "end_date": "2026-03-04",
                "industry": "Biotech",
            },
        ],
        "master": [
            {
                "security_id": "SEC0001",
                "symbol": "ALFA",
                "security_type": "common_stock",
                "listing_date": "2020-01-02",
                "delisting_date": "",
                "delisting_reason": "",
                "terminal_outcome": "",
            },
            {
                "security_id": "SEC0002",
                "symbol": "BRVO",
                "security_type": "common_stock",
                "listing_date": "2020-01-02",
                "delisting_date": "",
                "delisting_reason": "",
                "terminal_outcome": "",
            },
            {
                "security_id": "SEC0003",
                "symbol": "CRSN",
                "security_type": "adr",
                "listing_date": "2020-01-02",
                "delisting_date": "",
                "delisting_reason": "",
                "terminal_outcome": "",
            },
            {
                "security_id": "SEC0004",
                "symbol": "DLTA",
                "security_type": "common_stock",
                "listing_date": "2020-01-02",
                "delisting_date": "2026-03-04",
                "delisting_reason": "acquired",
                "terminal_outcome": "0.05",
            },
        ],
        "observations": observations,
        "calendar": [{"date": d} for d in SESSIONS + ["2026-03-09"]],
    }


def spec_copy() -> dict:
    return copy.deepcopy(clean_spec())


def _write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_panel(
    directory: Path,
    spec: dict,
    *,
    obs_fields: list[str] | None = None,
    skip_files: tuple[str, ...] = (),
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    manifest = spec["manifest"]
    obs_fields = obs_fields if obs_fields is not None else OBS_FIELDS
    targets = {
        "membership_file": (ROSTER_FIELDS, spec["membership"], "universe"),
        "security_master_file": (MASTER_FIELDS, spec["master"], "universe"),
        "observations_file": (obs_fields, spec["observations"], None),
        "calendar_file": (["date"], spec["calendar"], None),
    }
    for key, (fields, rows, parent) in targets.items():
        holder = manifest.get(parent, {}) if parent else manifest
        rel = holder.get(key) if isinstance(holder, dict) else None
        if not isinstance(rel, str) or key in skip_files:
            continue
        target = directory / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        _write_csv(target, fields, rows)
    manifest_path = directory / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest_path
