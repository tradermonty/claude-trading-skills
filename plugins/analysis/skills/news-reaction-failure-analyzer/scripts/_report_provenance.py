"""Generated CLI provenance support. Edit scripts/fmp_client/report_provenance.py.tmpl."""

from contextvars import ContextVar
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_active = ContextVar("fmp_report_run", default=None)


def capture(main):
    """Keep independent CLI calls isolated, including exceptions and nested runs."""

    @wraps(main)
    def run(*args, **kwargs):
        token = _active.set({})
        try:
            return main(*args, **kwargs)
        finally:
            _active.reset(token)

    return run


def observe(url):
    """Record decoded responses, never parameters, credentials or symbol suffixes."""
    calls = _active.get()
    if calls is None:
        return
    path = urlsplit(url).path.strip("/").split("/")
    if path[:1] == ["api"]:
        path = path[1:]
    endpoint = "other"
    if len(path) >= 2 and path[0] in {"stable", "v3", "v4"}:
        resource = path[1]
        if (
            resource
            and resource.isascii()
            and resource.replace("-", "").isalpha()
            and resource.islower()
        ):
            endpoint = path[0] + "/" + resource
    calls[endpoint] = datetime.now(timezone.utc)


def _new_york_day(retrieved):
    """Convert the UTC retrieval clock, never historical data or session dates."""
    try:
        return retrieved.astimezone(ZoneInfo("America/New_York")).date()
    except ZoneInfoNotFoundError as exc:
        # Standalone installs can lack an IANA database. US rules since 2007
        # switch at 02:00 local on March's second and November's first Sunday.
        utc = retrieved.astimezone(timezone.utc)
        if utc.year < 2007:
            raise RuntimeError("Install tzdata for historical New York clocks") from exc
        start = datetime(utc.year, 3, 8, 7, tzinfo=timezone.utc)
        start += timedelta(days=(6 - start.weekday()) % 7)
        end = datetime(utc.year, 11, 1, 6, tzinfo=timezone.utc)
        end += timedelta(days=(6 - end.weekday()) % 7)
        return (utc - timedelta(hours=4 if start <= utc < end else 5)).date()


def _cutoff(payload, retrieved):
    for key in (None, "market_distribution_state", "metadata", "run_context", "parameters"):
        fields = payload if key is None else payload.get(key)
        if not isinstance(fields, dict):
            continue
        for field in (
            "as_of_resolved",
            "expected_session",
            "as_of_date",
            "as_of_effective",
            "as_of",
            "as_of_requested",
            "to_date",
            "end_date",
        ):
            value = fields.get(field)
            if not isinstance(value, str):
                continue
            try:
                return date.fromisoformat(value).isoformat(), field
            except ValueError:
                continue
    return _new_york_day(retrieved).isoformat(), "retrieval_day"


def documented(payload):
    """Describe this run's FMP responses or the local report input boundary."""
    calls = _active.get()
    if calls is None:
        return payload
    report = payload if isinstance(payload, dict) else {"results": payload}
    retrieved = max(calls.values()) if calls else datetime.now(timezone.utc)
    cutoff, basis = _cutoff(report, retrieved)
    block = {
        "schema_version": "1.0",
        "provider": "fmp" if calls else "local",
        "endpoint": ",".join(sorted(calls)) if calls else "report-input",
        "scope": "decoded_fmp_responses" if calls else "local_report_input_only",
        "retrieved_at": retrieved.isoformat(),
        "as_of": cutoff,
        "as_of_basis": basis,
        "timezone": "America/New_York",
        "adjusted": False,
        "point_in_time": False,
        "survivorship_free": False,
        "corporate_actions_handled": False,
    }
    return {**report, "data_provenance": block}
