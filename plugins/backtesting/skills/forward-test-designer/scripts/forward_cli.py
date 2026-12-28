#!/usr/bin/env python3
"""Plan a forward test before it starts, or review recorded signals against the plan. Offline."""

import argparse
import json
import sys
from pathlib import Path

from forward_inputs import load, require
from forward_plan import journal_event, make_plan
from forward_render import plan_text, review_text
from forward_review import make_review


def _write(out, files):
    out.mkdir(parents=True, exist_ok=True)
    require(not out.is_symlink() and not any(out.iterdir()), "use a fresh output directory")
    for name, content in files.items():
        if not isinstance(content, str):
            content = json.dumps(content, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        with (out / name).open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(content)


def design(args):
    plan = make_plan(load(args.design), load(args.amends) if args.amends else None)
    files = {
        "plan.json": plan,
        "plan.md": plan_text(plan),
        "journal-event.json": journal_event(plan),
    }
    _write(args.output_dir, files)
    return f"{plan['status']} {plan['timing']['label']}"


def review(args):
    result = make_review(load(args.plan), load(args.review))
    _write(args.output_dir, {"review.json": result, "review.md": review_text(result)})
    return f"research {result['research_state']}, operating {result['operating_state']}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("design", help="write a plan with counts, time and error rates")
    one.add_argument("--design", required=True, type=Path, help="design JSON")
    one.add_argument("--amends", type=Path, help="plan.json that this design amends")
    one.set_defaults(run=design)
    two = commands.add_parser("review", help="compare recorded signals with a plan")
    two.add_argument("--plan", required=True, type=Path, help="plan.json from the design command")
    two.add_argument("--review", required=True, type=Path, help="recorded signals JSON")
    two.set_defaults(run=review)
    for command in (one, two):
        command.add_argument("--output-dir", required=True, type=Path, help="new or empty")
    args = parser.parse_args(argv)
    try:
        print(args.run(args))
        return 0
    except (OSError, ValueError, OverflowError, RecursionError, KeyError, TypeError) as error:
        print(f"forward-test: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
