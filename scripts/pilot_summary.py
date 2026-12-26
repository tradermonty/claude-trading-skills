"""Summarize a private, consented cohort CSV without emitting participant rows."""

import argparse
import csv
import json
from pathlib import Path
from statistics import median

FIELDS = (
    "consent setup_minutes completed drop_stage errors recovered retained_day30 "
    "journal_due journal_done checks_due checks_done breaches overrides rule_changes"
).split()
STAGES = ("setup", "input", "run", "review")
PAIRS = (
    ("recovered", "errors"),
    ("journal_done", "journal_due"),
    ("checks_done", "checks_due"),
    ("overrides", "breaches"),
)


def summarize(stream):
    reader = csv.DictReader(stream)
    if reader.fieldnames != FIELDS:
        raise ValueError("Unexpected columns")
    rows = []
    for index, row in enumerate(reader, 2):
        if row["consent"] == "0":
            continue
        if None in row or row["consent"] != "1":
            raise ValueError(f"Invalid consent or row width at row {index}")
        stage = row.pop("drop_stage")
        if not all(value and value.isascii() and value.isdecimal() for value in row.values()):
            raise ValueError(f"Expected nonnegative integer counts at row {index}")
        counts = {key: int(value) for key, value in row.items()}
        if (
            counts["completed"] > 1
            or counts["retained_day30"] > 1
            or stage not in (("none",) if counts["completed"] else STAGES)
            or any(counts[a] > counts[b] for a, b in PAIRS)
        ):
            raise ValueError(f"Inconsistent metrics at row {index}")
        rows.append((stage, counts))

    def total(key):
        return sum(row[key] for _, row in rows)

    if total("completed") < 10:
        raise ValueError("Fewer than ten opted-in completions")
    return {
        "participants": len(rows),
        "completed": total("completed"),
        "completion_rate": total("completed") / len(rows),
        "median_setup_minutes_completed": median(
            row["setup_minutes"] for stage, row in rows if stage == "none"
        ),
        "retention_rate_day30": total("retained_day30") / len(rows),
        "drop_off": {stage: sum(s == stage for s, _ in rows) for stage in STAGES},
        "counts": {key: total(key) for key in FIELDS[4:]},
        "rates": {a: total(a) / total(b) if total(b) else None for a, b in PAIRS},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path)
    args = parser.parse_args()
    try:
        with args.csv_path.open(encoding="utf-8", newline="") as stream:
            print(json.dumps(summarize(stream), indent=2))
    except (ValueError, csv.Error):
        parser.error("Check schema, counts, consent and minimum cohort size")
