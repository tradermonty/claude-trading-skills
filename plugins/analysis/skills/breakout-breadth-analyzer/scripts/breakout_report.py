#!/usr/bin/env python3
"""JSON, history CSV and Markdown writers for breakout breadth results.

Rates are stored in 0..1, changes in percentage points, missing values as null.
Rounding happens only when text is displayed for people.
"""

from __future__ import annotations

import csv
import io
import json
import math
import os
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
HISTORY_COLUMNS = (
    "date",
    "series",
    "status",
    "wins",
    "losses",
    "n",
    "excluded",
    "unconfirmed",
    "rate",
    "previous_rate",
    "change_pp",
    "research_multiplier",
    "window_start",
    "window_end",
    "history_insufficient",
)


def _jsonable(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def history_row(record: dict, series: str) -> dict:
    row = {"date": record["as_of"], "series": series}
    for key in HISTORY_COLUMNS[2:]:
        row[key] = record.get(key)
    return _jsonable(row)


def build_document(
    records: list,
    *,
    series: str,
    universe: dict,
    parameters: dict,
    data_through: date | None,
    warnings: list,
    provenance: dict,
    fetch: dict | None,
    multiplier_mode: str,
) -> dict:
    """Top-level JSON: the final requested date's fields plus the full history."""
    latest = records[-1]
    doc = {
        "schema_version": SCHEMA_VERSION,
        "series": series,
        "as_of": latest["as_of"],
        "data_through": latest.get("data_through", data_through),
        "universe": universe,
        "parameters": parameters,
        "window_start": latest["window_start"],
        "window_end": latest["window_end"],
        "wins": latest["wins"],
        "losses": latest["losses"],
        "n": latest["n"],
        "excluded": latest["excluded"],
        "unconfirmed": latest["unconfirmed"],
        "rate": latest["rate"],
        "previous_rate": latest["previous_rate"],
        "previous_n": latest["previous_n"],
        "change_pp": latest["change_pp"],
        "status": latest["status"],
        "research_multiplier": latest["research_multiplier"],
        "multiplier_mode": multiplier_mode,
        "history_insufficient": latest["history_insufficient"],
        "incomplete_reasons": latest["incomplete_reasons"],
        "warnings": list(warnings) + list(latest.get("warnings", [])),
        "fetch": fetch,
        "provenance": provenance,
        "history": [history_row(r, series) for r in records],
    }
    return _jsonable(doc)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="", dir=path.parent, prefix=path.name + ".", delete=False
    ) as stream:
        temporary = stream.name
        stream.write(text)
    os.replace(temporary, path)


def write_json(document: dict, path: Path) -> None:
    _atomic_write(path, json.dumps(document, ensure_ascii=False, allow_nan=False, indent=2) + "\n")


def write_history_csv(document: dict, path: Path) -> None:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(HISTORY_COLUMNS)
    for row in document["history"]:
        writer.writerow(["" if row[c] is None else row[c] for c in HISTORY_COLUMNS])
    _atomic_write(path, buffer.getvalue())


def pct(value: float | None, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value * 100:.{digits}f}%"


def signed_pp(value: float | None) -> str:
    return "n/a" if value is None else f"{value:+.2f} pp"


def headline(doc: dict) -> list:
    """Opening lines: market, date, last finalised day, wins/n, rate, change."""
    n = doc["n"]
    lines = [
        "US breakout breadth (high-update follow-through), US stocks, regular sessions",
        f"As of (before the open): {doc['as_of']}   "
        f"Data through: {doc['data_through'] or 'n/a (not observable)'}",
        f"Events finalised {doc['window_start']} .. {doc['window_end']}",
        f"Wins / valid events: {doc['wins']} / {n}   Success rate: {pct(doc['rate'])}"
        f"   Change vs prior 20 sessions: {signed_pp(doc['change_pp'])}",
        f"Status: {doc['status']}   Research multiplier: "
        f"{'n/a' if doc['research_multiplier'] is None else doc['research_multiplier']}",
    ]
    return lines


def markdown(doc: dict) -> str:
    lines = ["# Breakout breadth report", ""]
    if doc["status"] in ("DATA_INCOMPLETE", "INSUFFICIENT_DATA"):
        reasons = doc["incomplete_reasons"] or (
            ["history is shorter than the window plus the outcome horizon (25 sessions)"]
            if doc["history_insufficient"]
            else []
        )
        detail = (
            "; ".join(reasons)
            if reasons
            else f"valid events {doc['n']} < {doc['parameters']['min_n']}"
        )
        lines += [f"**{doc['status']}**: {detail}", ""]
    lines += [f"- {line}" for line in headline(doc)]
    lines += [
        f"- Series: `{doc['series']}`; universe: {doc['universe']['name']}",
        f"- Excluded for bad prices: {doc['excluded']}; awaiting outcome at the open: {doc['unconfirmed']}",
        f"- Previous window rate: {pct(doc['previous_rate'])} (n={doc['previous_n']})",
        "",
        "The rate is the share of past events that kept a gain after costs. It is a historical"
        " fraction, not the probability that the next breakout rises. 50% is not a break-even line.",
        "",
    ]
    if doc["warnings"]:
        lines += ["## Warnings", ""] + [f"- {w}" for w in dict.fromkeys(doc["warnings"])] + [""]
    if len(doc["history"]) > 1:
        lines += [
            "## Recent history",
            "",
            "| Date | Status | Wins/N | Rate | Change |",
            "|---|---|---|---|---|",
        ]
        for row in doc["history"][-15:]:
            lines.append(
                f"| {row['date']} | {row['status']} | {row['wins']}/{row['n']} | "
                f"{pct(row['rate'])} | {signed_pp(row['change_pp'])} |"
            )
        lines.append("")
    lines += ["## Provenance", ""]
    for key, value in doc["provenance"].items():
        lines.append(f"- {key}: {value if value is not None else 'null'}")
    return "\n".join(lines) + "\n"


def write_markdown(document: dict, path: Path) -> None:
    _atomic_write(path, markdown(document))
