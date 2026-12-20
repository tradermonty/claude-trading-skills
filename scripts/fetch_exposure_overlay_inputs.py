"""Fetch the pinned #926 index inputs locally using FMP_API_KEY."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
from pathlib import Path

import requests

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "exposure-overlay-replay"
ENDPOINT = "https://financialmodelingprep.com/stable/historical-price-eod/full"


def download(symbol: str, key: str) -> list[dict]:
    rows = []
    for year in range(2018, 2027):
        params = {
            "symbol": symbol,
            "from": f"{year}-01-01",
            "to": min(f"{year}-12-31", "2026-12-18"),
        }
        try:
            response = requests.get(
                ENDPOINT, params=params, headers={"apikey": key}, timeout=30, allow_redirects=False
            )
            response.raise_for_status()
            batch = response.json()
        except (requests.RequestException, ValueError):
            raise SystemExit(
                f"FMP request failed for {symbol} in {year}. Check plan and key."
            ) from None
        if not isinstance(batch, list) or not batch:
            raise SystemExit(f"No FMP bars for {symbol} in {year}.")
        rows.extend(batch)
    return rows


def encode_bars(rows: list[dict], columns: list[str]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in sorted(rows, key=lambda r: r["date"]):
        writer.writerow([row["date"], *(format(float(row[k]), ".15g") for k in columns[1:])])
    return buffer.getvalue().encode("utf-8")


def main() -> None:
    key = os.getenv("FMP_API_KEY", "").strip()
    if not key:
        raise SystemExit("Set FMP_API_KEY to download the local replay inputs.")
    source = json.loads((EXAMPLE / "manifest.json").read_text(encoding="utf-8"))["source"]
    verified = {}
    for name, symbol in source["symbols"].items():
        data = encode_bars(download(symbol, key), source["columns"])
        if hashlib.sha256(data).hexdigest() != source["sha256"][name]:
            raise SystemExit(
                f"{symbol}: snapshot mismatch (possible vendor revision). No files written."
            )
        verified[EXAMPLE / source["files"][name]] = data
    for path, data in verified.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    print("Verified both local inputs. Run python3 scripts/exposure_overlay_replay.py --check")


if __name__ == "__main__":
    main()
