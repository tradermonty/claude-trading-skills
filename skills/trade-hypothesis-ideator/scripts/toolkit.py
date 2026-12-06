#!/usr/bin/env python3
"""Local component lookup and research-blueprint checks. No market or trading actions."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from ideator_blueprint import check_catalog, check_design
from ideator_review import KINDS, Review, catalog, parse_json

PROFILES = ("generic", "composer")


def check_blueprint(doc, cat=None, profile="generic"):
    """Use pinned snapshots whenever provenance is supplied, even in generic mode."""
    r = Review()
    status = "absent"
    if profile not in PROFILES:
        r.error("$", "Unknown validation profile")
    if not isinstance(doc, dict):
        r.error("$", "Blueprint must be an object")
    else:
        handoff = profile == "composer" or "composer_provenance" in doc
        if handoff:
            from ideator_provenance import check_provenance

            status, cat = check_provenance(doc, profile, r)
        elif cat is None:
            cat = catalog()
        if cat is not None and check_catalog(cat)["errors"]:
            r.error("$.selected_cards", "Invalid component catalog. Run check-catalog for details.")
            cat = None
        check_design(doc, cat, r, handoff=handoff)
    return dict(r.result(), profile=profile, provenance_status=status)


def validate_bytes(raw: bytes, profile="generic"):
    """Validate and fingerprint one immutable read for CLI and linked card reviews."""
    try:
        result = check_blueprint(parse_json(raw), profile=profile)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        r = Review()
        r.error("$", f"Cannot validate specification: {exc}")
        result = dict(r.result(), profile=profile, provenance_status="invalid")
    result["specification_sha256"] = hashlib.sha256(raw).hexdigest()
    return result


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def _lookup(args, cards):
    if args.command == "show":
        by_id = {c["id"]: c for c in cards}
        unknown = [x for x in args.ids if x not in by_id]
        if unknown:
            emit({"error": "Unknown card IDs", "ids": unknown})
            return 2
        emit([by_id[x] for x in args.ids])
        return 0
    if args.kind:
        cards = [c for c in cards if c["kind"] == args.kind]
    if args.command == "search":
        if args.limit <= 0:
            raise ValueError("--limit must be positive")
        tokens = re.findall(r"[a-z0-9_-]+|[\u3040-\u30ff\u3400-\u9fff]+", args.query.casefold())
        ranked = []
        for card in cards:
            headline = " ".join([card["id"], card["name"]] + card.get("tags", [])).casefold()
            body = json.dumps(card, ensure_ascii=False).casefold()
            score = sum(3 * (t in headline) + (t in body) for t in tokens)
            if score:
                ranked.append((score, card))
        cards = [
            c for _, c in sorted(ranked, key=lambda item: (-item[0], item[1]["id"]))[: args.limit]
        ]
    emit(
        [
            {
                "id": c["id"],
                "kind": c["kind"],
                "name": c["name"],
                "roles": c["allowed_roles"],
                "tags": c["tags"],
            }
            for c in cards
        ]
    )
    return 0


def _run(args):
    if args.command == "validate":
        result = validate_bytes(Path(args.path).read_bytes(), profile=args.profile)
    elif args.command == "check-mappings":
        from ideator_provenance import check_mappings

        result = check_mappings()
    else:
        cat = catalog()
        if args.command != "check-catalog":
            return _lookup(args, cat["cards"])
        result = check_catalog(cat)
        result["card_count"] = len(cat["cards"])
    emit(result)
    if result["errors"]:
        return 2
    if (
        args.command == "validate"
        and args.require_ready
        and result["readiness"] != "ready_for_research"
    ):
        return 1
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for command in ("list", "search"):
        s = sub.add_parser(command)
        s.add_argument("--kind", choices=sorted(KINDS))
        if command == "search":
            s.add_argument("query")
            s.add_argument("--limit", type=int, default=10)
    s = sub.add_parser("show")
    s.add_argument("ids", nargs="+")
    sub.add_parser("check-catalog")
    sub.add_parser("check-mappings")
    s = sub.add_parser("validate")
    s.add_argument("path")
    s.add_argument("--profile", choices=PROFILES, default="generic")
    s.add_argument("--require-ready", action="store_true")
    args = p.parse_args()
    try:
        return _run(args)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        emit({"error": str(exc), "scope": "Local catalog/blueprint operation failed."})
        return 2


if __name__ == "__main__":
    sys.exit(main())
