"""Refresh Finviz preset IDs from saved, signed-out stock and ETF All-tab HTML."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

OUTPUT = Path(__file__).resolve().parents[1] / "skills/finviz-screener/references/presets.json"
# These large lists change with listings. Check the selected value in the UI.
DYNAMIC = {"etf_sponsor", "etf_tags", "etf_trackedindex"}
# Elite-only menu entries that open a dialog or a custom range, not filter values.
UI_CONTROLS = {"modal", "modal_intraday", "frange"}


def read_page(path: Path, kind: str) -> tuple[dict, set[str], dict]:
    html = path.read_text(encoding="utf-8")
    data, _ = json.JSONDecoder().raw_decode(html, html.index('{"url":'))
    if data["screenerType"] != kind or data["settings"]["hasUserPremium"]:
        raise ValueError(f"Expected public {kind} page")
    spec = data["filters"]
    rows = spec["filters"]
    if {row["key"] for row in rows} != set(spec["tabOrder"]["all"]):
        raise ValueError("Save the complete All tab (ft=4)")
    values = {}
    elite = set()
    elite_values = {}
    for row in rows:
        key = row["key"]
        if row.get("isEliteOnly"):
            elite.add(key)
        options = list(row["options"])
        elite_options = []
        for group in row.get("optionGroups", []):
            (elite_options if group.get("isEliteOnly") else options).extend(group["options"])
        elite_options += [opt for opt in options if opt.get("isEliteOnly")]
        if key in DYNAMIC:
            values[key] = None
            continue
        values[key] = " ".join(
            opt["value"] for opt in options if opt["value"] and not opt.get("isEliteOnly")
        )
        extra = [opt["value"] for opt in elite_options if opt["value"] not in UI_CONTROLS | {""}]
        if extra:
            elite_values[key] = " ".join(extra)
    return values, elite, elite_values


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stocks", type=Path)
    parser.add_argument("etf", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    stocks, stock_elite, stock_extra = read_page(args.stocks, "stocks")
    etf, etf_elite, etf_extra = read_page(args.etf, "etf")
    common = {key: val for key, val in stocks.items() if key in etf and val == etf[key]}
    catalog = {
        "common": common,
        "stock": {k: v for k, v in stocks.items() if k not in common},
        "etf": {k: v for k, v in etf.items() if k not in common},
        "elite": sorted(stock_elite | etf_elite),
        # Values that only an authenticated Elite session can select.
        "elite_values": {"stock": stock_extra, "etf": etf_extra},
    }
    text = json.dumps(catalog, indent=2, sort_keys=True) + "\n"
    if args.check:
        if OUTPUT.read_text(encoding="utf-8") != text:
            raise SystemExit("Finviz filter options changed. Review the diff before publishing.")
    else:
        OUTPUT.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
