"""Screen measured events independently of heuristic strategy scores."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MIN_EVENTS = 30
MIN_DATES = 10
MAX_SHARE = 0.25
FIELDS = ("gross_excess_bps", "factor_adjusted_bps", "cost_bps")


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field: {key}")
        result[key] = value
    return result


def _measurement(row, key):
    value = row.get(key)
    if value is None:
        return None
    if type(value) not in (int, Decimal) or not -(10**9) <= value <= 10**9:
        raise ValueError(f"Invalid {key}")
    value = Decimal(value)
    if value.as_tuple().exponent < -9 or (key == "cost_bps" and value < 0):
        raise ValueError(f"Invalid precision or sign for {key}")
    return value


def _market_today():
    try:
        zone = ZoneInfo("America/New_York")
    except ZoneInfoNotFoundError:  # no IANA database (e.g. Windows without tzdata)
        # Daylight time never rejects a current Eastern date.
        zone = timezone(timedelta(hours=-4))
    return datetime.now(zone).date()


def _events(rows):
    events = {}
    today = _market_today()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Expected observation object")
        if row.keys() - {"security_id", "date", *FIELDS}:
            raise ValueError(
                "Unexpected observation field. Use one draft_sha256 at file level only."
            )
        security = row.get("security_id")
        day = row.get("date")
        if not isinstance(security, str) or not re.fullmatch(r"[a-zA-Z0-9._:-]+", security.strip()):
            raise ValueError("Invalid security_id")
        if (
            not isinstance(day, str)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day)
            or date.fromisoformat(day) > today
        ):
            raise ValueError("Expected a non-future YYYY-MM-DD date")
        key = (security.strip().upper(), day)
        values = tuple(_measurement(row, field) for field in FIELDS)
        if events.setdefault(key, values) != values:
            raise ValueError(f"Conflicting observations for {key}")
    return events


def review_evidence(path: Path, draft_sha256: str, verdict: str) -> dict:
    data = json.loads(
        path.read_text(encoding="utf-8"), parse_float=Decimal, object_pairs_hook=_unique_keys
    )
    if not isinstance(data, dict) or data.get("draft_sha256") != draft_sha256:
        raise ValueError("Evidence must match draft_sha256")
    if data.keys() - {"draft_sha256", "expected_events", "observations"}:
        raise ValueError("Unexpected evidence field")
    expected = data.get("expected_events")
    rows = data.get("observations")
    if type(expected) is not int or expected < 0 or not isinstance(rows, list):
        raise ValueError("Expected nonnegative integer expected_events and observations array")
    events = _events(rows)
    n = len(events)
    if n > expected:
        raise ValueError("More unique events than expected_events")
    dates = Counter(day for _, day in events)
    securities = Counter(security for security, _ in events)
    complete = [values for values in events.values() if None not in values]
    report = {
        "draft_sha256": draft_sha256,
        "thresholds": {
            "min_events": MIN_EVENTS,
            "min_dates": MIN_DATES,
            "max_share": MAX_SHARE,
            "required_coverage": 1,
        },
        "expected_events": expected,
        "unique_events": n,
        "duplicate_rows": len(rows) - n,
        "distinct_dates": len(dates),
        "complete_events": len(complete),
        "coverage": len(complete) / expected if expected else None,
        "max_date_share": max(dates.values()) / n if n else None,
        "max_security_share": max(securities.values()) / n if n else None,
        "first_date": min(dates) if n else None,
        "last_date": max(dates) if n else None,
        "date_span_days": (
            (date.fromisoformat(max(dates)) - date.fromisoformat(min(dates))).days if n else None
        ),
    }

    def decision(code, reason):
        return {**report, "decision": code, "reason": reason}

    if len(complete) != expected:
        return decision(
            "insufficient_data",
            "Every expected event needs gross, factor-adjusted and cost measurements.",
        )
    if n < MIN_EVENTS or len(dates) < MIN_DATES:
        return decision(
            "insufficient_events", f"Require at least {MIN_EVENTS} events across {MIN_DATES} dates."
        )
    if max(report["max_date_share"], report["max_security_share"]) > MAX_SHARE:
        return decision("concentration", f"One date or security exceeds {MAX_SHARE:.0%} of events.")

    gross, adjusted, costs = map(sum, zip(*complete))
    report.update(
        mean_gross_excess_bps=float(gross / n),
        mean_factor_adjusted_bps=float(adjusted / n),
        mean_net_bps=float((adjusted - costs) / n),
        median_net_bps=float(median(adj - cost for _, adj, cost in complete)),
    )
    if gross <= 0:
        return decision("no_predictive_edge", "Mean gross excess is nonpositive.")
    if adjusted <= 0:
        return decision("factor_exposure", "Factor adjustment removes the positive mean excess.")
    if adjusted <= costs:
        return decision("cost_erosion", "Costs consume the remaining factor-adjusted excess.")
    if report["median_net_bps"] <= 0:
        return decision(
            "outlier_driven", "Median net excess is nonpositive; the typical event does not pay."
        )
    if verdict != "PASS":
        return decision("design_blocked", f"Final design verdict is {verdict}.")
    return decision(
        "ready_for_backtest",
        "Design passed with complete, dispersed events and positive gross, adjusted and net means and median net.",
    )
