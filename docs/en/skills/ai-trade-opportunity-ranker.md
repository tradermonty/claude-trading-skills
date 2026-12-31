---
layout: default
title: "AI Trade Opportunity Ranker"
grand_parent: English
parent: Skill Guides
nav_order: 120
lang_peer: /ja/skills/ai-trade-opportunity-ranker/
permalink: /en/skills/ai-trade-opportunity-ranker/
generated: false
---

# AI Trade Opportunity Ranker
{: .no_toc }

Thirty symbols passed a rebound screen. You have time for five charts. Compare the first five in the original list with five selected for review at the same instant.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span> <span class="badge badge-optional">Jev Optional</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/ai-trade-opportunity-ranker.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/ai-trade-opportunity-ranker){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Choose which charts to review

This experimental skill ranks a watchlist or an existing shortlist separately for VCP breakouts, rebounds, momentum continuation and orderly pullbacks. One symbol can appear in several lists. A list can also be empty. Keep the original watchlist order visible beside the rankings so a delayed observation or an unanswered question remains easy to find.

## 2. Prepare a replay

Run the commands from the repository root with Python 3.9 or later. The fictional example uses the standard library and recorded answers. It works without an API key, a market feed or a broker.

## 3. Try the fictional watchlist

Ask your agent, “Replay the four example symbols. Which charts qualified for more than one setup, and which could not be evaluated?”

<!-- exec: offline ci -->
```bash
python3 skills/ai-trade-opportunity-ranker/scripts/rank_opportunities.py --demo
```

The command prints JSON. To inspect the input files or change the review limit, run the equivalent replay with explicit paths.

```bash
python3 skills/ai-trade-opportunity-ranker/scripts/rank_opportunities.py \
  --snapshot skills/ai-trade-opportunity-ranker/assets/snapshot.json \
  --recorded skills/ai-trade-opportunity-ranker/assets/recorded.json --top-k 5
```

## 4. Trace the four decisions

| Symbol | What the snapshot shows | Recorded result |
|---|---|---|
| `BREAK` | Completed close 101, pivot 100, relative volume 2× | Selected for `vcp` (92) and `momentum` (84) |
| `BOUNCE` | The last five closes are 49, 47, 45, 47 and 49 | Selected for `rebound` (88) |
| `STALE` | The latest completed bar is too old | No rank |
| `EMPTY` | No completed bar | No rank |

Nine of the 16 pairs fail the initial checks. Two simulated requests cover the seven remaining pairs, with six ratings and one abstention. The `pullback` list stays empty because the recording says to wait on `BREAK` and abstains on `BOUNCE`. Only the completed close of 101 supports the comparison with the pivot. The price of 101.50 belongs to a bar that is still forming.

## 5. Compare a shortlist with its source

Use `--shortlist candidates.json` to retain source IDs, ranks and exclusions. Read the first eligible names in `rankings.rebound.source_top_k` beside `rankings.rebound.top_k`. Check `promoted` for names that entered the review list and `displaced` for names that left it. Review the corresponding `matrix` rows to distinguish a change in setup fit from a missing answer.

The example requires a fit of at least 70 for `vcp` and `momentum`, and 65 for `rebound` and `pullback`. Only `now` qualifies. Higher fit comes first. Ties follow source rank, then registration order. An unfilled review slot stays empty.

## 6. Interpret each result

| Field | What to check |
|---|---|
| `eligible`, `status` | Check objective rules and whether a usable answer arrived in time. A high score cannot override an exclusion. |
| `fit` | The model's 0–4 setup rating scaled to 0–100. Compare it only within one strategy and rubric. |
| `confidence` | Confidence in the rating. Neither this value nor setup fit measures the probability of profit. |
| `timing` | `now` means review the chart at this cutoff. `wait`, `reject` and `abstain` stay outside the immediate review list. |
| `evidence`, `missing_inputs` | Check the observed fields and gaps before interpreting the score. |
| `rank`, `selected` | Position within the strategy and inclusion in the review list. |

## 7. Measure a larger scan

<!-- exec: offline ci -->
```bash
python3 skills/ai-trade-opportunity-ranker/scripts/benchmark_ranker.py
```

The first example retains `SIM002` and brings `SIM007`, `SIM011`, `SIM019` and `SIM027` into the five-slot rebound list. In the 500-symbol example, 1,982 of 2,000 cells have usable answers. The remaining 18 include late, failed, timed-out, rate-limited, partial and malformed responses. All 2,000 cells remain visible.

Check coverage before comparing latency. The simulation estimates one input token per four UTF-8 bytes, rounded up for each request. The illustrative rate is $0.042 per million input tokens. Measure provider latency and billing separately.

## 8. Connect your own inputs

Prepare a single cutoff with [Intraday Market State Builder]({{ '/en/skills/intraday-market-state-builder/' | relative_url }}). Match each recording to its snapshot and criteria. Keep the [VCP Intraday Entry]({{ '/en/skills/vcp-intraday-entry/' | relative_url }}) checks for the frozen plan and completed five-minute bars separate. This skill only prioritizes chart review.

For a paid external evaluation, set `TYPESAFE_API_KEY` locally and explicitly choose `--snapshot latest.json --jev`. Jev receives numeric observations, model and question identifiers, and the text of your criteria. Review the text before enabling this mode, especially when using `--rubric criteria.json`. Keep account information and private rules out of the questions. Use `--output ranking.json` to save the result and `--history audit.jsonl` for a local history.

## 9. Diagnose an empty list

Check data freshness, plan expiry and objective exclusions before checking the model. Then inspect missing inputs, timing and response status. A timeout or incomplete response leaves a gap. Preserve that gap in a replay and keep earlier judgments tied to their original cutoffs.

## 10. Reference

[Criteria](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/ai-trade-opportunity-ranker/assets/criteria.json) · [Data contract](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/ai-trade-opportunity-ranker/references/contract.md) · [Jev requests and limits](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/ai-trade-opportunity-ranker/references/jev.md) · [Snapshot](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/ai-trade-opportunity-ranker/assets/snapshot.json) · [Recorded example](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/ai-trade-opportunity-ranker/assets/recorded.json) · [Skill instructions](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/ai-trade-opportunity-ranker/SKILL.md)
