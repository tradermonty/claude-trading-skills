"""Compare frozen traces and produce A1 replay inputs from the dated NAVs."""

import csv
import io
import math
import re
from collections import Counter
from decimal import Decimal

from blind_files import COLUMNS, digest, encode, put, require

NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?", re.ASCII)


def parse_trace(data, spec):
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    require(next(reader, None) == COLUMNS, "incorrect trace header")
    sessions = set(spec["calendar"])
    rows, navs = {}, {}
    for num, values in enumerate(reader, start=2):
        require(
            len(values) == len(COLUMNS) and all(v.strip() for v in values),
            f"invalid trace row {num}",
        )
        row = dict(zip(COLUMNS, values))
        day, key = row["date"], row["key"]
        require(day in sessions, f"off-calendar trace row {num}")
        require((day, key) not in rows, f"duplicate trace key at row {num}")
        for field in ("weight", "nav"):
            s = row[field]
            require(
                len(s) <= 64 and NUMBER.fullmatch(s) and math.isfinite(float(s)),
                f"invalid {field} at row {num}",
            )
        require(float(row["nav"]) > 0, "NAV must be positive")
        require(
            Decimal(navs.setdefault(day, row["nav"])) == Decimal(row["nav"]),
            f"inconsistent portfolio NAV on {day}",
        )
        rows[day, key] = row
    require(rows, "empty trace")
    return rows, navs


def _different(field, left, right, tolerances):
    if field in tolerances:
        return abs(Decimal(left) - Decimal(right)) > Decimal(str(tolerances[field]))
    return left != right


def differences(author, reviewer, spec):
    counts, missing, first = Counter(), [], None
    for day, key in sorted(author.keys() | reviewer.keys()):
        a, b = author.get((day, key)), reviewer.get((day, key))
        if a is None or b is None:
            missing.append(
                {"date": day, "key": key, "absent_from": "author" if a is None else "reviewer"}
            )
            changed = [("row", a, b)]
        else:
            changed = [
                (f, a[f], b[f])
                for f in COLUMNS[2:]
                if _different(f, a[f], b[f], spec["tolerances"])
            ]
        for field, left, right in changed:
            counts[field] += 1
            if first is None:
                first = {"date": day, "key": key, "field": field, "author": left, "reviewer": right}
    return {"first_difference": first, "mismatch_counts": dict(counts), "missing_keys": missing}


def _nav_result(calendar, original, replayed, kind):
    # The auditor uses re-anchored relative NAV differences, not raw trace tolerances.
    limit = 1e-9 if kind == "same_code_replay" else 1e-4
    anchor = calendar[0]
    first, worst = None, 0.0
    for day in calendar[1:]:
        left = float(original[day]) / float(original[anchor])
        right = float(replayed[day]) / float(replayed[anchor])
        require(
            left > 0 and right > 0 and math.isfinite(left) and math.isfinite(right),
            "NAV outside the auditor range",
        )
        relative = abs(left - right) / left
        require(math.isfinite(relative), "NAV difference outside the auditor range")
        worst = max(worst, relative)
        if relative > limit and first is None:
            first = day
    return {"first_divergence_date": first, "max_abs_nav_rel_diff": worst}


def export_replay(root, spec, submission, original, replayed):
    """Emit one self-contained fragment to merge into a matching audit manifest."""
    reviewer = submission["reviewer"]
    kind = submission["replay_kind"]
    series_id = "replay-" + reviewer
    scope = {
        "run_id": spec["run_id"],
        "strategy_version": spec["strategy_version"],
        "period": {"start": spec["calendar"][0], "end": spec["calendar"][-1]},
        "cost_basis": "net",
        "units": "decimal/" + spec["currency"],
    }
    evidence = {
        "schema": "strategy_replay_evidence",
        "schema_version": "1.0",
        "run_id": spec["run_id"],
        "strategy_version": spec["strategy_version"],
        "replay_kind": kind,
        "code_ref": submission["code_ref"],
        "seed": spec["seed"],
        "replayed_series_id": series_id,
        "data_artifact_ids": [],
        "producer_claimed_result": _nav_result(spec["calendar"], original, replayed, kind),
    }
    nav = "date,nav\n" + "".join(f"{day},{replayed[day]}\n" for day in spec["calendar"])
    artifacts = []
    root.mkdir()
    for path, role, data in (
        ("nav.csv", "series_csv", nav.encode()),
        ("replay.json", "replay_evidence", encode(evidence)),
    ):
        put(root / path, data)
        artifacts.append(
            {
                "id": f"{reviewer}-{role}",
                "path": path,
                "sha256": digest(data),
                "producer": "blind-backtest-replication",
                "producer_version": "1.0",
                "role": role,
                "scope": scope,
            }
        )
    series = {
        "id": series_id,
        "artifact_id": artifacts[0]["id"],
        "role": "replayed_strategy",
        "value_column": "nav",
        "basis": "net",
        "currency": spec["currency"],
        "total_return": True,
        "flow_treatment": "none",
    }
    put(root / "manifest-fragment.json", encode({"series": [series], "artifacts": artifacts}))
