---
layout: default
title: "Genetic Strategy Search"
grand_parent: English
parent: Skill Guides
nav_order: 120
lang_peer: /ja/skills/genetic-strategy-search/
permalink: /en/skills/genetic-strategy-search/
generated: false
---

# Genetic Strategy Search
{: .no_toc }

If you can test 100 rules, does evolving the most promising ones beat sampling at random? Try both methods on the same fictional daily data, then trace the top result back to its first fill.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/genetic-strategy-search.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/genetic-strategy-search){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Run the fictional comparison

Use Python 3.9+ with an IANA time zone database that includes `America/New_York`. Planning requires [Strategy Signal Library]({{ '/en/skills/strategy-signal-library/' | relative_url }}) installed alongside this skill. Both are in the repository. Start at its root and choose a new output directory. The example runs offline.

<!-- exec: offline -->
```bash
python3 skills/genetic-strategy-search/scripts/search.py plan --config skills/genetic-strategy-search/assets/example/search.json --output-dir reports/genetic
python3 skills/genetic-strategy-search/scripts/search.py run --work-dir reports/genetic
```

`plan` checks the input fingerprints and finds 315 permitted rules for the fictional instrument `DEMO`. Each combines one to three conditions with a holding period of one, two or four sessions. `run` completes the search and checks the frozen finalists on a separate period. Keep the final holdout entirely outside the input files.

## 2. Compare equal budgets

Open `reports/genetic/shortlist.json`. Under `matched`, check `slots_per_arm` before reading `best_median_sharpe`. With the supplied seeds, **the methods tie**. They select the same top rule. Genetic search finds more rules eligible for ranking, but its best score shows no advantage over random sampling in this example.

| Development results | Genetic | Random |
|---|---:|---:|
| Suggestions | 249 | 100 |
| Duplicates within the method | 122 | 0 |
| Rejected proposals | 27 | 0 |
| Distinct rules tested | 100 | 100 |
| Rules eligible for ranking | 35 | 23 |
| Best median net Sharpe | 3.3732 | 3.3732 |

Genetic search starts with random rules and uses earlier scores to choose parents. It can combine their conditions or change one part of a rule. Random search samples without replacement. Both draw from the same [rule set](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/genetic-strategy-search/references/grammar.md).

The methods share 28 rules. Both evaluate those rules separately, so 200 slots cover 172 distinct rules. Two development periods per slot give 400 runs. Two finalists per method add four validation runs, bringing the total to **404**. A failed evaluation consumes its slot. Duplicates and rejected suggestions consume proposal budget only.

## 3. Trace one round trip

Under `arms.genetic.finalists[0]`, the rule requires both `quiet` and `recent_decline`. Annualized volatility from the last two daily returns must be below 40%, and the two-session return must be negative. The rule holds for one open-to-open interval. Inspect `development_folds[0].ledger[0]` on the fictional calendar.

| Event | Observation |
|---|---|
| January 20, 2025 at 16:05 Eastern | Both conditions were true at the decision time. |
| January 21 open | The evaluator enters at 108. |
| January 22 open | The evaluator exits at 109. |

Fees of 2 basis points and slippage of 3 basis points cost 0.05% on each side. The net return is `(109 / 108) × (0.9995 / 1.0005) − 1`, or **0.8251%**. The [fill ledger and scoring formulas](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/genetic-strategy-search/references/evaluation.md) explain the daily marks.

Only an all-true decision while flat can open a position. Check `unknown` for indeterminate decisions and `purged` for entries whose planned exit would fall beyond the fold. A missing price bar fails that fold.

## 4. Interpret validation

Each development period must have a defined Sharpe ratio and at least two round trips in this example. The top rule scores 2.2570 and 4.4894. Their median is 3.3732. Ties favor lower worst drawdown, then fewer conditions, then rule ID. If nothing qualifies, an empty list is a valid result.

Both lists are frozen before validation. The common leader scores 3.7468 on validation, with just two round trips. Its `sharpe_deterioration` is about −0.3736 because the calculation subtracts validation Sharpe from the development median. A negative value means the score improved. These short fictional periods cannot establish statistical significance.

Treat the validation dates as **seen** as soon as validation requests are issued, even if execution stops. If you abandon a pending batch, record that access in your journal. Inspecting validation data during rule design also counts as a view. Choose fresh validation dates for any redesign and keep the original ranking intact.

## 5. Plan your own search

Copy the [example configuration](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/genetic-strategy-search/assets/example/search.json) and its local signal study. Assign a unique `execution_id` to each independent search. To resume after an interruption, reuse the original work directory. A fold interrupted during local evaluation counts as a failed attempt. Record the family, hypothesis, revision, economic rationale and what would disprove it. Use a single instrument and calendar. Copy the catalog, panel and data digests from Signal Library's `coverage.json` and the allowed rule IDs from `signal-catalog.json`. If inputs are missing or fingerprints disagree, resolve the source data before proceeding.

Choose the costs, seeds, ranking, trade minimum and limits before inspecting scores. Start after indicator warm-up and separate chronological periods by the declared number of unused sessions. The sample leaves two sessions between periods. Keep the study and outputs private when using your own data.

## 6. Resume and review the evidence

Repeat the same `run` command to resume. For manual review, use `propose`, `evaluate` and `ingest` with the same `--work-dir` for one batch at a time. The [file contract](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/genetic-strategy-search/references/contract.md) describes result checks and recovery.

- Preserve `search-plan.json`, `checkpoint.json` and the batch directories together. Investigate a stale checkpoint or altered request before continuing.
- Compare `proposals.jsonl` with `trials.jsonl` to distinguish duplicate suggestions from actual evaluations. Follow each `series_ref` to its dated returns. Keep failed attempts and `journal-events.jsonl` for the matching [Strategy Research Journal]({{ '/en/skills/strategy-research-journal/' | relative_url }}) revision. A new selection seed counts as new research.
- A finalist's `handoff` points to a frozen [Strategy Robustness Tester]({{ '/en/skills/strategy-robustness-tester/' | relative_url }}) study and a dated net-return CSV for [Portfolio Complement Search]({{ '/en/skills/portfolio-complement-search/' | relative_url }}). Those dates are already observed. Keep the full search record for the auditor's A6 review. Trial counts alone cannot tell you how many alternatives are independent.

This experimental tool produces a research shortlist. [Trading Strategy Auditor]({{ '/en/skills/trading-strategy-auditor/' | relative_url }}) handles the audit decision. The search never authorizes orders.
