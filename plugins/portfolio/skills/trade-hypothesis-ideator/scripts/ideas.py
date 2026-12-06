#!/usr/bin/env python3
"""Read the bundled strategy notebook offline with Python 3.9+."""

import argparse
import json
import re
import sys
import unicodedata

from ideator_review import ROOT, read_json

NOTEBOOK = ROOT / "references" / "notebook.json"
INDEX = NOTEBOOK.with_name("index.md")
CHAPTERS = {"T": 17, "R": 18, "F": 17, "E": 17, "S": 15, "M": 16, "V": 16}
ROLES = {"選別": "selection", "売買": "trading", "配分": "allocation", "執行": "execution"}
TIERS = {"日足": "Daily", "公表履歴": "Historical releases", "専門": "Specialized"}
REF_FIELDS = ("rule", "requirements_and_pitfalls", "comparator_and_rejection")
# Japanese text may touch either side of an ID. Exclude ASCII tokens like ATR14.
REF = re.compile(r"(?<![A-Za-z0-9_])[TRFESMV][0-9]{2}(?![A-Za-z0-9_])")


def linked(card):
    for field in REF_FIELDS:
        for ref in dict.fromkeys(REF.findall(card[field])):
            if ref != card["id"]:
                yield field, ref


def index(records, expected, fields):
    by_id = {}
    for record in records:
        key = record["id"]
        if key in by_id or key not in expected:
            raise ValueError(f"重複または不明なID {key}")
        for field in fields:
            value = record[field]
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{key} の {field} に文字列が必要です")
        by_id[key] = record
    missing = expected - by_id.keys()
    if missing:
        raise ValueError("欠落しているID " + " ".join(sorted(missing)))
    return by_id


def load():
    book = read_json(NOTEBOOK)
    ids = {f"{c}{i:02}" for c, n in CHAPTERS.items() for i in range(1, n + 1)}
    cards = index(
        book["cards"],
        ids,
        REF_FIELDS
        + (
            "name",
            "hypothesis",
            "horizon",
            "category",
            "mechanism",
        ),
    )
    sources = index(
        book["sources"],
        {f"B{i:03}" for i in range(1, 141)},
        (
            "author_or_org",
            "title",
            "url",
            "scope_and_limitations",
        ),
    )
    for key, card in cards.items():
        if (
            card["chapter"] != key[0]
            or card["role"] not in ROLES
            or card["distance"] not in ("近似", "転用", "着想")
            or card["data_tier"] not in TIERS
            or not isinstance(card["etf_daily"], bool)
            or (card["etf_daily"] and card["data_tier"] != "日足")
        ):
            raise ValueError(f"{key} の分類に不整合があります")
        if card["validation"] != "untested":
            raise ValueError(f"{key} の未検証フラグが変わっています")
        refs = card["source_ids"]
        if (
            not isinstance(refs, list)
            or not refs
            or len(set(refs)) != len(refs)
            or set(refs) - sources.keys()
        ):
            raise ValueError(f"{key} の出典IDが不正です {refs}")
        for field, ref in linked(card):
            if ref not in cards:
                raise ValueError(f"{key} の {field} に不明な参照があります {ref}")
    return cards, sources


def norm(s):
    return unicodedata.normalize("NFKC", s).casefold()


def english_labels(cards):
    """Read discovery labels from the ID, recipe and horizon tables in index.md."""
    labels = {}
    for line in INDEX.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        key, name, horizon = (cell.strip() for cell in line.strip("|").split("|"))
        if key in ("ID", "---"):
            continue
        if key not in cards or key in labels or not name or not horizon:
            raise ValueError(f"Invalid English index row for {key}")
        card = cards[key]
        labels[key] = {
            "name": name,
            "horizon": horizon,
            "role": ROLES[card["role"]],
            "data_tier": "ETF daily" if card["etf_daily"] else TIERS[card["data_tier"]],
        }
    if list(labels) != list(cards):
        raise ValueError("English index must cover all recipe IDs in notebook order")
    return labels


def listing(cards, args, labels):
    rows = []
    for key, card in cards.items():
        if (
            (args.chapter and args.chapter != card["chapter"])
            or (args.role and args.role not in (card["role"], ROLES[card["role"]]))
            or (args.daily and card["data_tier"] != "日足")
            or (args.etf_daily and not card["etf_daily"])
        ):
            continue
        tier = "ETF日足" if card["etf_daily"] else card["data_tier"]
        label = labels.get(key, {})
        if args.keyword:
            fields = [s for s in card.values() if isinstance(s, str)]
            fields.extend(label.values())
            if not any(norm(args.keyword) in norm(s) for s in fields + card["source_ids"] + [tier]):
                continue
        display = label or card
        rows.append(
            (
                key,
                display["role"],
                display["horizon"],
                label.get("data_tier", tier),
                display["name"],
            )
        )
    if labels:
        print(f"{len(rows)} recipes (notebook order, all untested)")
        print("ID\tRole\tHorizon\tData\tName")
    else:
        print(f"{len(rows)}件（帳面の掲載順・全案未検証）")
        print("ID\t役割\t期間\tデータ\t名前")
    for row in rows:
        print(*row, sep="\t")


def show(cards, sources, ids, labels=None):
    requested = list(dict.fromkeys(ids))
    unknown = [key for key in requested if key not in cards and key not in sources]
    if unknown:
        raise ValueError(("Unknown ID " if labels else "不明なID ") + " ".join(unknown))
    queue = [key for key in requested if key in cards]
    count = len(queue)
    seen = set(queue)
    source_ids = dict.fromkeys(key for key in requested if key in sources)
    links = []
    # Appended cards are visited in turn, with cycles and shared references deduplicated.
    for key in queue:
        source_ids.update(dict.fromkeys(cards[key]["source_ids"]))
        for field, ref in linked(cards[key]):
            links.append({"from": key, "field": field, "to": ref})
            if ref not in seen:
                queue.append(ref)
                seen.add(ref)
    result = {
        "requested_ids": requested,
        "cards": [cards[key] for key in queue[:count]],
        "supporting_cards": [cards[key] for key in queue[count:]],
        "links": links,
        "sources": [sources[key] for key in source_ids],
    }
    if labels:
        result["english_labels"] = {key: labels[key] for key in queue}
    return result


def main():
    parser = argparse.ArgumentParser(description="Explore untested recipes and sources offline.")
    commands = parser.add_subparsers(dest="command", required=True)
    ls = commands.add_parser("list", help="List recipes in notebook order")
    ls.add_argument("--daily", action="store_true", help="Daily data tier, including ETF recipes")
    ls.add_argument("--etf-daily", action="store_true", help="ETF daily candidates only")
    ls.add_argument("--role", choices=(*ROLES, *ROLES.values()))
    ls.add_argument("--chapter", choices=tuple(CHAPTERS), type=str.upper)
    ls.add_argument("--keyword", help="Substring in original fields, IDs or enabled English labels")
    detail = commands.add_parser(
        "show", help="Show original records, linked recipes and sources as JSON"
    )
    detail.add_argument("ids", nargs="+", type=str.upper, metavar="ID")
    check = commands.add_parser(
        "check", help="Verify notebook integrity and English index coverage"
    )
    for command in (ls, detail, check):
        command.add_argument(
            "--lang",
            choices=("ja", "en"),
            default="ja",
            help="Discovery labels and search language (default ja). Original records stay in Japanese.",
        )
    args = parser.parse_args()
    try:
        cards, sources = load()
        labels = english_labels(cards) if args.lang == "en" or args.command == "check" else {}
        if args.command == "list":
            listing(cards, args, labels)
        elif args.command == "show":
            print(json.dumps(show(cards, sources, args.ids, labels), ensure_ascii=False, indent=2))
        elif args.lang == "en":
            print(f"OK {len(cards)} recipes (all untested), {len(sources)} sources")
        else:
            print(f"OK カード{len(cards)}件（全案未検証）・出典{len(sources)}件")
    except (ValueError, KeyError, TypeError, OSError, OverflowError, RecursionError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
