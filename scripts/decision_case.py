"""Render and check a fictionalized practice case without reading a private journal."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

# Only text from this vocabulary and canonical dates are copied to the post.
OBSERVATIONS = {
    "market": {
        "follow_through": "The index recorded a follow-through day.",
        "correction": "The index remained in a correction.",
        "uptrend": "The index was already in an uptrend.",
    },
    "leadership": {
        "narrow": "Few leading stocks participated in the move.",
        "broad": "Leading stocks participated across several sectors.",
        "mixed": "Some groups rallied while others stalled.",
    },
    "setup": {
        "near_pivot": "The fictional candidate was just below its pivot.",
        "breakout": "The fictional candidate closed above its pivot.",
        "failed_breakout": "The fictional candidate fell back below its pivot.",
    },
}
BUDGETS = {
    "none": "I had no room for additional risk.",
    "limited": "I had room for only a small fraction of my usual risk.",
    "usual": "My usual risk budget was available.",
}
HORIZONS = {"days": "several sessions", "weeks": "several weeks"}
PRIORITIES = {
    "market": "the direction of the index",
    "leadership": "how many leading stocks confirmed the move",
    "setup": "how the candidate behaved around the pivot",
    "risk_budget": "the remaining risk budget",
}
CHOICES = {
    "simulate": ("Record a simulated entry.", "I recorded a simulated entry."),
    "wait": ("Wait for more evidence and reassess.", "I waited for more evidence."),
    "pass": ("Pass on this setup.", "I passed on this setup."),
}
RESULTS = {
    "broadened": "more stocks had joined the move.",
    "faded": "the initial rally had faded.",
    "mixed": "participation was still uneven.",
}


def _unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field.")
    return obj


def _fields(obj, *names):
    if not isinstance(obj, dict) or set(obj) != set(names):
        raise ValueError("Unexpected or missing fields. Start with the fictional template.")


def _day(value):
    if isinstance(value, str):
        try:
            day = date.fromisoformat(value)
            if day.isoformat() == value:
                return day
        except ValueError:
            pass
    raise ValueError("Use a valid YYYY-MM-DD date.")


def _label(value, labels):
    if not isinstance(value, str) or value not in labels:
        raise ValueError("Use only the documented case labels.")
    return labels[value]


def render(case: dict) -> str:
    """Construct the entire Markdown post from reviewed labels, including the reveal."""
    _fields(
        case,
        "version",
        "decided_on",
        *OBSERVATIONS,
        "risk_budget",
        "horizon",
        "priority",
        "outcome",
    )
    if case["version"] != "case-v1":
        raise ValueError("Expected case-v1.")
    decision = _day(case["decided_on"])
    facts = []
    for name, labels in OBSERVATIONS.items():
        observation = case[name]
        _fields(observation, "as_of", "state")
        as_of = _day(observation["as_of"])
        if as_of > decision:
            raise ValueError(f"The {name} observation comes after the decision.")
        facts.append(f"**{as_of}** — {_label(observation['state'], labels)}")

    budget = _label(case["risk_budget"], BUDGETS)
    horizon = _label(case["horizon"], HORIZONS)
    priority = _label(case["priority"], PRIORITIES)
    outcome = case["outcome"]
    _fields(outcome, "observed_on", "choice", "result")
    observed = _day(outcome["observed_on"])
    if observed <= decision:
        raise ValueError("The outcome must be observed after the decision.")
    answer = _label(outcome["choice"], CHOICES)[1]
    result = _label(outcome["result"], RESULTS)

    header = json.dumps({"version": "case-v1", "decided_on": decision.isoformat()})
    situation = "\n\n".join(facts)
    choices = "\n".join(f"- {prompt}" for prompt, _ in CHOICES.values())
    return f"""<!-- {header} -->

## Fictional practice case · {decision}

### What was known at the close

{situation}

### Which would you choose?

{choices}

### What I weighed most

{budget} My horizon was {horizon}. I gave the most weight to {priority}.

Write down your choice and one reason before opening the outcome. How would a different risk budget or time horizon change your answer?

Discuss the decision process only. No financial advice, buy/sell recommendations or profit claims.

<details>
<summary>Reveal the decision and outcome</summary>

{answer} By {observed}, {result}

</details>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("render", "check"):
        command = commands.add_parser(name)
        command.add_argument("source", type=Path, help="Fictionalized case JSON")
        if name == "check":
            command.add_argument("--post", required=True, type=Path, help="Exact Markdown to share")
    args = parser.parse_args()
    try:
        case = json.loads(args.source.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)
        post = render(case)
        if args.command == "render":
            sys.stdout.buffer.write(post.encode("utf-8"))
        else:
            if args.post.read_bytes().replace(b"\r\n", b"\n") != post.encode("utf-8"):
                raise ValueError("Post differs from the checked case. Render it again.")
            print("Case and post match. Review both sections for privacy before sharing.")
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        print("Could not read a valid UTF-8 case or post.", file=sys.stderr)
        return 1
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
