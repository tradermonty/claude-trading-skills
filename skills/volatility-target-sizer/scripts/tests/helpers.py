"""Synthetic-data helpers for the volatility-target-sizer tests (no real prices)."""

from __future__ import annotations

import os
from collections.abc import Sequence
from datetime import date, timedelta


def iso_dates(n: int, start: str = "2024-01-01") -> list[str]:
    first = date.fromisoformat(start)
    return [(first + timedelta(days=i)).isoformat() for i in range(n)]


def alt_closes(segments: Sequence[tuple[float, int]], start: float = 100.0) -> list[float]:
    """Alternating +amp / -amp simple returns; each segment is (amp, number_of_returns)."""
    closes = [start]
    sign = 1.0
    for amp, count in segments:
        for _ in range(count):
            closes.append(closes[-1] * (1.0 + sign * amp))
            sign = -sign
    return closes


def lcg_closes(n: int, seed: int = 7, scale: float = 0.012, start: float = 100.0) -> list[float]:
    """Deterministic pseudo-random closes from a linear congruential generator."""
    closes = [start]
    state = seed
    for _ in range(n - 1):
        state = (1103515245 * state + 12345) % (2**31)
        u = state / 2**31 - 0.5
        closes.append(closes[-1] * (1.0 + u * 2.0 * scale))
    return closes


def write_csv(
    path: str,
    dates: Sequence[str],
    closes: Sequence[object],
    header: str = "date,close",
    comment: str = "",
) -> str:
    with open(path, "w", encoding="utf-8") as fh:
        if comment:
            fh.write(comment + "\n")
        fh.write(header + "\n")
        for d, c in zip(dates, closes):
            fh.write(f"{d},{c}\n")
    return path


def write_wide_csv(path: str, dates: Sequence[str], columns: dict) -> str:
    names = list(columns)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("date," + ",".join(names) + "\n")
        for i, d in enumerate(dates):
            fh.write(d + "," + ",".join(str(columns[n][i]) for n in names) + "\n")
    return path


def single_args(csv_path: str, out_dir: str, **overrides: object) -> list[str]:
    """CLI arguments for `single` with illustrative values (not recommendations)."""
    opts = {
        "--prices-csv": csv_path,
        "--lookback": "20",
        "--periods-per-year": "252",
        "--target-vol": "0.20",
        "--cap": "1.5",
        "--band": "0.10",
        "--band-mode": "posted-target",
        "--output-dir": out_dir,
    }
    for key, value in overrides.items():
        opts["--" + key.replace("_", "-")] = value
    args = ["single"]
    for key, value in opts.items():
        if value is None:
            continue
        args.append(key)
        if value is not True:
            args.append(str(value))
    return args


def list_files(path: str) -> list[str]:
    return sorted(os.listdir(path)) if os.path.isdir(path) else []
