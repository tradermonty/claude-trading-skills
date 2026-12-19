---
layout: default
title: Share a decision case
parent: English
nav_order: 12
lang_peer: /ja/decision-cases/
permalink: /en/decision-cases/
---

# Share a decision case

The index has a follow-through day, but only a few stocks join the move. What would you do with a limited risk budget and a horizon of several sessions?

Try the [fictional case](https://github.com/tradermonty/claude-trading-skills/blob/main/examples/decision-cases/few-leaders.md). Write down your choice and a reason before opening the outcome. Then change one constraint and see if your choice changes. Keep the exercise offline while repository Discussions are unavailable.

## Make a case from a weekly review

1. Pick one decision from your [weekly review]({{ '/en/your-first-week/' | relative_url }}), including a time you passed. Keep the digest and journal private. Work from the [example JSON](https://github.com/tradermonty/claude-trading-skills/blob/main/examples/decision-cases/few-leaders.json) in a fresh local folder. The script has no journal or broker integration.
2. Remove tickers, account and order identifiers, broker information, prices, quantities, currency amounts and personal notes. Use the generic candidate in the template. Shift **all** dates by the same number of days to fictionalize them. Leave out events that could identify the original trade.
3. Use only information available by the decision close, including for same-day observations. Check the sequence against your records. The validator checks calendar dates and allowed values. It cannot tell when you actually learned a fact.
4. Record the author's choice and later observation only under `outcome`. If the template cannot express the case faithfully, keep it private.

## Format and commands

The `case-v1` JSON is the local source for a Markdown post. Each post has a short JSON header in an HTML comment, the situation, three choices, the author's priorities and a collapsed outcome. The header and the collapsed text are public.

| Fields | Allowed values |
| --- | --- |
| `version`, `decided_on` | `case-v1` and a date in `YYYY-MM-DD` |
| `market`, `leadership`, `setup` | Each has an `as_of` date on or before the decision and one `state` from its row below |
| `market.state` | `follow_through`, `correction`, `uptrend` |
| `leadership.state` | `narrow`, `broad`, `mixed` |
| `setup.state` | `near_pivot`, `breakout`, `failed_breakout` |
| `risk_budget`, `horizon` | `none`, `limited` or `usual` and `days` or `weeks` |
| `priority` | The most important factor among `market`, `leadership`, `setup` and `risk_budget` |
| `outcome` | A strictly later `observed_on` date, a `choice` of `simulate`, `wait` or `pass`, and a `result` of `broadened`, `faded` or `mixed` |

Run this example from the repository root with Python 3.11. Use a new folder if these files already exist. For a different case, edit the local copy after the first two commands and repeat only the last two.

```bash
mkdir -p reports/decision-cases
cp examples/decision-cases/few-leaders.json reports/decision-cases/case.json
python3 scripts/decision_case.py render reports/decision-cases/case.json > reports/decision-cases/post.md
python3 scripts/decision_case.py check reports/decision-cases/case.json --post reports/decision-cases/post.md
```

Share only the complete `post.md` after both commands exit 0 and you have [reviewed the content for privacy]({{ '/en/privacy/' | relative_url }}). Extra fields, free text, invalid dates and edits to either part of the post fail the check. Never attach the JSON, logs, screenshots or the original review.

## Ground rules and practice

When Discussions are available, use a neutral title and preview the post. Make sure the outcome starts collapsed. Keep the answer out of the title and replies. Discuss how time horizon and risk budget affect the reasoning. No financial advice, individual buy/sell recommendations, profit claims or guarantees.

To nominate a useful case for the [trainer]({{ '/en/skills/stockbee-setup-fluency-trainer/' | relative_url }}), ask the author for permission. Propose the fictional pair in a PR with a learning goal, an independent privacy check and a test that changing the answer leaves the prompt unchanged. Maintainers can review it for the practice set. The VCP replay command takes a separate dated screen and decision record. It cannot import a Discussion post.
