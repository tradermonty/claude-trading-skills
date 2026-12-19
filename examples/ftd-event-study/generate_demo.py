"""Generate fictional FTD study inputs on real XNYS session dates.

The waves deliberately exercise confirmations, warnings, failures and rallies
without confirmation. Prices and volumes carry no historical market evidence.
"""

import argparse
import csv
from pathlib import Path

import pandas_market_calendars as calendars


def bar(index, offset, scale):
    """Vary the confirmation day independently from the post-event path."""
    wave, step = divmod(index, 30)
    stage = (4, 6, 8, None)[(wave + offset) % 4]
    path = (wave + offset) % 3
    day = step - 3
    volume = 1_000_000
    if day <= 0:
        close = 100 - 4 * step
    else:
        close = 88 + 0.4 * day
        if stage and day >= stage:
            close += 2
            if day == stage:
                volume = 1_800_000
            if path and day == stage + 2:
                close = 89.4  # close below the FTD low while holding the rally low
                volume = 1_400_000
        if day >= 13:
            close = 94 + 0.5 * (day - 13)  # regain the peak even without an FTD

    # At the same stage a touch holds, but a lower intraday low ends the rally.
    low = close - 0.2
    if stage and day == stage + 4:
        low = 87.5 if path == 2 else 87.8
    prices = (close - 0.1, close + 0.4, low, close)
    return [*(f"{price * scale:.2f}" for price in prices), volume]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    dates = calendars.get_calendar("XNYS").valid_days("2022-01-01", "2025-12-31")
    args.directory.mkdir(parents=True, exist_ok=True)
    for filename, offset, scale in (("sp500.csv", 0, 1), ("nasdaq.csv", 1, 2)):
        with (args.directory / filename).open("x", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["date", "open", "high", "low", "close", "volume"])
            for index, session in enumerate(dates):
                writer.writerow([session.date().isoformat(), *bar(index, offset, scale)])


if __name__ == "__main__":
    main()
