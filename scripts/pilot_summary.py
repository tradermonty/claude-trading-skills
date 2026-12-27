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
FOLLOWUP = FIELDS[FIELDS.index("retained_day30") :]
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
        if None in row or None in row.values() or row["consent"] != "1":
            raise ValueError(f"Invalid consent or row width at row {index}")
        stage = row.pop("drop_stage")
        # Only a fully blank follow-up block denotes nonresponse.
        if all(row[key] == "" for key in FOLLOWUP):
            for key in FOLLOWUP:
                del row[key]
        if not all(value and value.isascii() and value.isdecimal() for value in row.values()):
            raise ValueError(f"Expected nonnegative integer counts at row {index}")
        counts = {key: int(value) for key, value in row.items()}
        if (
            counts["completed"] > 1
            or ("retained_day30" in counts and counts["retained_day30"] > 1)
            or stage not in (("none",) if counts["completed"] else STAGES)
            or any(counts[a] > counts[b] for a, b in PAIRS if a in counts)
        ):
            raise ValueError(f"Inconsistent metrics at row {index}")
        rows.append((stage, counts))

    completed = sum(row["completed"] for _, row in rows)
    if completed < 10:
        raise ValueError("Fewer than ten opted-in completions")
    respondents = [row for _, row in rows if "retained_day30" in row]
    totals = {key: sum(row[key] for _, row in rows) for key in ("errors", "recovered")}
    for key in FOLLOWUP:
        totals[key] = sum(row[key] for row in respondents) if respondents else None
    return {
        "participants": len(rows),
        "completed": completed,
        "completion_rate": completed / len(rows),
        "median_setup_minutes_completed": median(
            row["setup_minutes"] for stage, row in rows if stage == "none"
        ),
        "day30_respondents": len(respondents),
        "day30_nonresponses": len(rows) - len(respondents),
        "retention_rate_day30": totals["retained_day30"] / len(respondents)
        if respondents
        else None,
        "drop_off": {stage: sum(s == stage for s, _ in rows) for stage in STAGES},
        "counts": totals,
        "rates": {a: totals[a] / totals[b] if totals[b] else None for a, b in PAIRS},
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
