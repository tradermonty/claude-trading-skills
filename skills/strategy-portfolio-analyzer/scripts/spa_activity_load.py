"""Read optional interval-level exposure flags against the existing return calendar."""

from __future__ import annotations

import spa_io
import spa_series as S
import spa_series_load as SL

_REQUIRED = {"path", "sha256", "definition", "interval", "fixed_before_outcomes"}
_HEADER = ["start_date", "date", "strategy_id", "active"]
_FLAGS = {"1": True, "0": False, "unknown": None}


def _validate(chk, entry):
    if not isinstance(entry, dict) or set(entry) not in (
        _REQUIRED,
        _REQUIRED | {"minimum_observations"},
    ):
        chk.bad(
            "activity",
            "expected " + ", ".join(sorted(_REQUIRED)) + " and optional minimum_observations",
        )
        return False
    before = chk.total
    if entry["definition"] != "any_gross_exposure":
        chk.bad("activity.definition", "must be any_gross_exposure over the entire interval")
    if entry["interval"] != "previous_aligned_close_to_close":
        chk.bad("activity.interval", "must be previous_aligned_close_to_close")
    if not isinstance(entry["fixed_before_outcomes"], bool):
        chk.bad("activity.fixed_before_outcomes", "must be true or false")
    minimum = entry.get("minimum_observations", 2)
    if type(minimum) is not int or not 2 <= minimum <= spa_io.MAX_CSV_ROWS:
        chk.bad(
            "activity.minimum_observations", f"must be an integer in [2, {spa_io.MAX_CSV_ROWS}]"
        )
    return chk.total == before


def _aligned_flags(rows, dates, ids):
    """Check the whole file, counting only intervals inside the effective window."""
    index = {d: i for i, d in enumerate(dates[1:])}
    flags = {sid: [None] * len(index) for sid in ids}
    seen = set()
    ignored = 0
    for number, (start, end, sid, value) in enumerate(rows, 1):
        left, right = S.parse_date(start), S.parse_date(end)
        if left is None or right is None or left >= right:
            raise ValueError(f"row {number} needs YYYY-MM-DD dates with start_date before date")
        if sid not in flags:
            raise ValueError(f"row {number} needs a known non-cash strategy_id")
        if value not in _FLAGS:
            raise ValueError(f"row {number} needs active equal to 1, 0 or unknown")
        key = (right, sid)
        if key in seen:
            raise ValueError(f"row {number} repeats a date and strategy_id")
        seen.add(key)
        if right <= dates[0] or right > dates[-1]:
            ignored += 1
            continue
        i = index.get(right)
        if i is None or left != dates[i]:
            raise ValueError(f"row {number} must span two consecutive aligned closes")
        flags[sid][i] = _FLAGS[value]
    return flags, ignored


def read_activity(chk, entry, base_dir, budget, model):
    if not _validate(chk, entry) or model.dates is None:
        return None
    data = SL.read_bound(chk, base_dir, entry, "activity", budget)
    if data is None:
        return None
    try:
        header, rows = spa_io.read_csv_rows(data)
        if header != _HEADER:
            raise ValueError("expected CSV header " + ",".join(_HEADER))
        flags, ignored = _aligned_flags(rows, model.dates, model.strategy_sleeves)
    except (spa_io.CsvError, ValueError) as exc:
        chk.bad("activity", str(exc))
        return None
    if not entry["fixed_before_outcomes"]:
        chk.note("activity_defined_retrospectively", "Activity definitions are retrospective.")
    return {
        "definition": entry["definition"],
        "interval": entry["interval"],
        "fixed_before_outcomes": entry["fixed_before_outcomes"],
        "minimum_observations": entry.get("minimum_observations", 2),
        "sha256": entry["sha256"],
        "rows_in_file": len(rows),
        "rows_ignored": ignored,
        "flags": flags,
    }
