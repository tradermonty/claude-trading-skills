#!/usr/bin/env python3
"""
Theme Detector - Uptrend Ratio Client

Fetches sector uptrend ratio data from Monty's Uptrend Ratio Dashboard
(GitHub CSV). No API key required.

Data Source: https://github.com/tradermonty/uptrend-dashboard
"""

import csv
import io
import math
import sys
from datetime import date
from typing import Optional
from zoneinfo import ZoneInfo

from _market_calendar import count_sessions

try:
    import requests

    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False


TIMESERIES_URL = (
    "https://raw.githubusercontent.com/tradermonty/uptrend-dashboard/"
    "main/data/uptrend_ratio_timeseries.csv"
)
SECTOR_SUMMARY_URL = (
    "https://raw.githubusercontent.com/tradermonty/uptrend-dashboard/main/data/sector_summary.csv"
)

# Map FINVIZ sector names to uptrend worksheet names
FINVIZ_TO_WORKSHEET = {
    "Technology": "sec_technology",
    "Healthcare": "sec_healthcare",
    "Financial": "sec_financial",
    "Consumer Cyclical": "sec_consumercyclical",
    "Consumer Defensive": "sec_consumerdefensive",
    "Industrials": "sec_industrials",
    "Energy": "sec_energy",
    "Basic Materials": "sec_basicmaterials",
    "Communication Services": "sec_communicationservices",
    "Real Estate": "sec_realestate",
    "Utilities": "sec_utilities",
}

# Reverse mapping for display
WORKSHEET_TO_DISPLAY = {v: k for k, v in FINVIZ_TO_WORKSHEET.items()}

FILENAME = "uptrend_ratio_timeseries.csv"
TIMESERIES_COLUMNS = ("worksheet", "date", "ratio", "ma_10", "slope", "trend")


def _finite(value, column: str, line_num: int, required: bool = False) -> Optional[float]:
    """Parse a finite number. Blank is None unless the value is required."""
    text = (value or "").strip()
    if not text and not required:
        return None
    try:
        number = float(text)
    except ValueError:
        number = math.nan
    if not math.isfinite(number):
        raise ValueError(f"line {line_num}: {column} is not a finite number")
    return number


def _parse_sector_rows(text: str, as_of_date: Optional[date]) -> dict[str, list[dict]]:
    """Group the sector rows by worksheet; raise ValueError on the first defect."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    seen = set()
    for name in reader.fieldnames or []:
        if name in seen:
            raise ValueError(f"duplicate column [{name}]")
        seen.add(name)
    missing = sorted(set(TIMESERIES_COLUMNS) - set(reader.fieldnames or []))
    if missing:
        raise ValueError(f"missing columns [{','.join(missing)}]")

    sector_rows: dict[str, list[dict]] = {}
    previous: dict[str, str] = {}
    for line_num, row in enumerate(reader, start=2):
        ws = (row.get("worksheet") or "").strip()
        if not ws:
            raise ValueError(f"line {line_num}: missing worksheet")
        if not ws.startswith("sec_"):
            continue
        date_str = (row.get("date") or "").strip()
        try:
            row_date = date.fromisoformat(date_str)
            if row_date.isoformat() != date_str:
                raise ValueError
        except ValueError as exc:
            raise ValueError(f"line {line_num}: invalid date") from exc
        if date_str <= previous.get(ws, ""):
            raise ValueError(f"line {line_num}: date is not in ascending order")
        previous[ws] = date_str

        parsed = {
            "date": date_str,
            "ratio": _finite(row.get("ratio"), "ratio", line_num, required=True),
            "ma_10": _finite(row.get("ma_10"), "ma_10", line_num),
            "slope_csv": _finite(row.get("slope"), "slope", line_num),
            "trend": (row.get("trend") or "").strip(),
        }
        if as_of_date is None or row_date <= as_of_date:
            sector_rows.setdefault(ws, []).append(parsed)

    if not sector_rows:
        raise ValueError("no sector rows")
    return sector_rows


def _calculate_slope(values: list[float]) -> Optional[float]:
    """Calculate slope from a list of values using simple linear regression.

    Uses least-squares fit: slope = sum((x-xbar)(y-ybar)) / sum((x-xbar)^2)

    Args:
        values: List of float values (at least 2 required)

    Returns:
        Slope value or None if insufficient data
    """
    if not values or len(values) < 2:
        return None

    n = len(values)
    x_mean = (n - 1) / 2.0
    y_mean = sum(values) / n

    numerator = sum((i - x_mean) * (v - y_mean) for i, v in enumerate(values))
    denominator = sum((i - x_mean) ** 2 for i in range(n))

    if denominator == 0:
        return 0.0

    return round(numerator / denominator, 6)


def is_data_stale(
    latest_date_str: str,
    threshold_bdays: int = 2,
    *,
    as_of_date: Optional[date] = None,
) -> bool:
    """Check if the latest data is older than threshold business days.

    Counts XNYS sessions, so exchange holidays and weekends do not age data.

    Args:
        latest_date_str: Date string in YYYY-MM-DD format
        threshold_bdays: Maximum acceptable age in business days (default 2)

    Returns:
        True if data is stale (older than threshold)
    """
    try:
        latest = date.fromisoformat(latest_date_str)
        current_date = as_of_date or _live_et_date()
        if latest > current_date:
            return True
        bdays = count_sessions(
            "XNYS",
            latest,
            current_date,
            include_start=False,
            include_end=True,
        )
        return bdays > threshold_bdays
    except (ValueError, TypeError):
        return True


def _live_et_date() -> date:
    """Return the live XNYS calendar date without machine-local time."""
    from datetime import datetime

    return datetime.now(ZoneInfo("America/New_York")).date()


def fetch_sector_uptrend_data(
    *, as_of_date: Optional[date] = None, errors: Optional[list[str]] = None
) -> dict[str, dict]:
    """Fetch sector uptrend ratio data from timeseries CSV.

    Downloads the full timeseries, extracts the latest row per sector,
    and calculates slope from the last 5 data points.

    Returns:
        Dict mapping display sector name to:
        {
            "ratio": float,       # Current uptrend ratio (0.0-1.0)
            "ma_10": float,       # 10-period moving average
            "slope": float,       # Slope from last 5 data points
            "trend": str,         # "up" or "down"
            "latest_date": str,   # YYYY-MM-DD
        }
        Empty dict on failure, including a missing column or any invalid
        sector row. The reason is printed to stderr and appended to
        ``errors`` when a list is given.
    """

    def unavailable(level: str, reason: str) -> dict[str, dict]:
        print(f"{level}: {reason}", file=sys.stderr)
        if errors is not None:
            errors.append(reason)
        return {}

    if not HAS_REQUESTS:
        return unavailable("WARNING", "requests library not installed.")

    try:
        response = requests.get(TIMESERIES_URL, timeout=30)
        response.raise_for_status()
    except Exception as e:
        return unavailable("WARNING", f"Failed to fetch uptrend timeseries: {e}")

    try:
        sector_rows = _parse_sector_rows(response.text, as_of_date)
    except (csv.Error, ValueError) as exc:
        return unavailable("ERROR", f"{FILENAME} schema drift: {exc}")

    # For each sector: sort by date, get latest, calculate slope from last 5
    result = {}
    for ws_name, rows in sector_rows.items():
        rows.sort(key=lambda r: r["date"])
        latest = rows[-1]
        display_name = WORKSHEET_TO_DISPLAY.get(ws_name, ws_name)

        # Calculate slope from last 5 ratio values
        last_n = rows[-5:] if len(rows) >= 5 else rows
        ratio_values = [r["ratio"] for r in last_n if r["ratio"] is not None]
        calculated_slope = _calculate_slope(ratio_values)

        # Prefer CSV slope if available, otherwise use calculated
        slope = latest["slope_csv"] if latest["slope_csv"] is not None else calculated_slope

        result[display_name] = {
            "ratio": latest["ratio"],
            "ma_10": latest["ma_10"],
            "slope": slope,
            "trend": latest["trend"] or ("up" if slope and slope > 0 else "down"),
            "latest_date": latest["date"],
        }

    return result


def build_summary_from_timeseries(sector_timeseries: dict[str, dict]) -> list[dict]:
    """Build a sector summary list from timeseries data.

    Fallback when sector_summary.csv is unavailable.

    Args:
        sector_timeseries: Dict from fetch_sector_uptrend_data()

    Returns:
        List of dicts with: Sector, Ratio, 10MA, Trend, Slope, Status
    """
    OVERBOUGHT = 0.37
    OVERSOLD = 0.097

    rows = []
    for sector_name, data in sector_timeseries.items():
        ratio = data.get("ratio")
        status = (
            "Overbought"
            if ratio is not None and ratio > OVERBOUGHT
            else "Oversold"
            if ratio is not None and ratio < OVERSOLD
            else "Normal"
        )
        rows.append(
            {
                "Sector": sector_name,
                "Ratio": ratio,
                "10MA": data.get("ma_10"),
                "Trend": (data.get("trend") or "").capitalize(),
                "Slope": data.get("slope"),
                "Status": status,
            }
        )
    return rows


def get_sector_uptrend_3point(sector_name: str, all_data: dict[str, dict]) -> Optional[dict]:
    """Get ratio + ma_10 + slope for a specific sector.

    Args:
        sector_name: Display name (e.g., "Technology")
        all_data: Output from fetch_sector_uptrend_data()

    Returns:
        Dict with ratio, ma_10, slope, trend, latest_date. None if not found.
    """
    return all_data.get(sector_name)
