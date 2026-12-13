#!/usr/bin/env python3
"""
Breadth CSV Client - Fetch 200DMA breadth from TraderMonty's public CSV.

Lightweight client for auto-fetching S&P 500 breadth data (% above 200DMA)
from the market-breadth-analysis GitHub Pages CSV. No API key required.

Data source:
  https://tradermonty.github.io/market-breadth-analysis/market_breadth_data.csv
"""

import csv
import io
import math
import sys
from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

import requests

DEFAULT_DETAIL_URL = "https://tradermonty.github.io/market-breadth-analysis/market_breadth_data.csv"

TIMEOUT = 30

FILENAME = "market_breadth_data.csv"
DETAIL_COLUMNS = (
    "Date",
    "S&P500_Price",
    "Breadth_Index_Raw",
    "Breadth_Index_200MA",
    "Breadth_Index_8MA",
    "Breadth_200MA_Trend",
    "Bearish_Signal",
    "Is_Peak",
    "Is_Trough",
    "Is_Trough_8MA_Below_04",
)


def fetch_breadth_200dma(
    url: str = DEFAULT_DETAIL_URL,
    *,
    as_of_date: Optional[date] = None,
) -> Optional[dict]:
    """
    Fetch the latest 200DMA breadth value from TraderMonty CSV.

    Returns:
        Dict with keys: value (0-100%), date (str), is_fresh (bool),
        days_old (int), source (str).
        None if the fetch fails, the CSV is empty, or any column or row is
        invalid. The reason is printed to stderr.
    """
    rows = _fetch_detail_csv(url)
    if as_of_date is not None:
        rows = [row for row in rows if _row_on_or_before(row, as_of_date)]
    if not rows:
        return None

    latest = rows[-1]
    raw_value = latest["Breadth_Index_Raw"]
    value = round(raw_value * 100, 2)
    date_str = latest["Date"]

    freshness = _check_data_freshness(date_str, as_of_date=as_of_date)

    return {
        "value": value,
        "date": date_str,
        "is_fresh": freshness["is_fresh"],
        "days_old": freshness["days_old"],
        "source": "TraderMonty CSV",
    }


def _fetch_detail_csv(url: str) -> list:
    """Fetch and parse the detail CSV. Returns rows in date ascending order.

    One invalid column or row rejects the whole file. Dropping only the bad row
    would publish an older value as the latest one.
    """
    try:
        resp = requests.get(url, timeout=TIMEOUT)
        resp.raise_for_status()
    except (requests.RequestException, OSError, ValueError) as exc:
        print(f"ERROR: Failed to fetch {FILENAME}: {exc}", file=sys.stderr)
        return []

    try:
        return _parse_detail_csv(resp.text)
    except (csv.Error, ValueError) as exc:
        print(f"ERROR: {FILENAME} schema drift: {exc}", file=sys.stderr)
        return []


def _parse_detail_csv(text: str) -> list:
    """Parse the whole CSV body; raise ValueError naming the first defect."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    reader.fieldnames = [(name or "").strip() for name in reader.fieldnames or []]
    seen = set()
    for name in reader.fieldnames:
        if name in seen:
            raise ValueError(f"duplicate column [{name}]")
        seen.add(name)
    missing = sorted(set(DETAIL_COLUMNS) - set(reader.fieldnames))
    if missing:
        raise ValueError(f"missing columns [{','.join(missing)}]")

    rows: list = []
    for line_num, raw_row in enumerate(reader, start=2):
        try:
            row = _parse_detail_row(raw_row)
        except ValueError as exc:
            raise ValueError(f"line {line_num}: {exc}") from exc
        if rows and row["Date"] <= rows[-1]["Date"]:
            raise ValueError(f"line {line_num}: Date is not in ascending order")
        rows.append(row)
    return rows


def _row_on_or_before(row: dict, as_of_date: date) -> bool:
    try:
        row_date = date.fromisoformat(row["Date"])
    except (KeyError, TypeError, ValueError):
        return False
    return row_date <= as_of_date


def _check_data_freshness(
    date_str: str,
    max_stale_days: int = 5,
    *,
    as_of_date: Optional[date] = None,
) -> dict:
    """Check if data date is within acceptable freshness window.

    Uses business days so Friday data remains fresh on Monday.
    Future dates return is_fresh=False, days_old=None.
    """
    from utils import count_business_days

    try:
        data_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return {"is_fresh": False, "days_old": None}

    today = as_of_date or datetime.now(ZoneInfo("America/New_York")).date()

    # Reject future dates
    if data_date > today:
        return {"is_fresh": False, "days_old": None}

    biz_days = count_business_days(data_date, today)
    return {
        "is_fresh": biz_days <= max_stale_days,
        "days_old": biz_days,
    }


def _parse_detail_row(raw: dict) -> dict:
    """Convert a raw CSV row dict to properly typed values."""
    row = {}
    for column in DETAIL_COLUMNS:
        value = (raw.get(column) or "").strip()
        try:
            if column == "Date":
                if date.fromisoformat(value).isoformat() != value:
                    raise ValueError
                row[column] = value
            elif column == "Breadth_200MA_Trend":
                row[column] = int(value)
            elif column.startswith(("Bearish_", "Is_")):
                row[column] = _parse_bool(value)
            else:
                row[column] = float(value)
                if not math.isfinite(row[column]):
                    raise ValueError
        except ValueError as exc:
            raise ValueError(f"invalid {column}") from exc
    return row


def _parse_bool(val: str) -> bool:
    """Parse boolean from CSV string; reject unknown spellings."""
    normalized = val.strip().lower()
    if normalized in ("true", "1", "yes"):
        return True
    if normalized in ("false", "0", "no"):
        return False
    raise ValueError("not a boolean")
