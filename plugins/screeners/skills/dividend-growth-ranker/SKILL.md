---
name: dividend-growth-ranker
description: >-
  Screen and rank US dividend growers using the researched G1 rules: four completed calendar years of regular dividends, at least 5% three-year DPS growth, no annual decrease, and at least 0.5% previous-year dividend yield. Use for G1 stock selection, dated dividend-growth screens, transparent rejection audits, or reproducing historical G1 selections from a documented snapshot. Produce an indicative top-ten allocation and residual BIL weight without RSI, valuation, cash-flow filters, or broker orders.
---

# Dividend Growth Ranker

## Overview

Apply the frozen G1 dividend-growth selection rules to a documented, dated snapshot. Rank eligible stocks by three-year regular dividend-per-share (DPS) growth and explain every inclusion and rejection.

Keep this workflow separate from `dividend-growth-pullback-screener`, whose technical timing and financial filters define a different strategy. G1 evaluates the dividend record; it does not establish that future distributions are funded by strong free cash flow.

## Prerequisites

- Use Python 3.9 or later. The bundled script uses only the standard library.
- Prepare the snapshot described in bundled `references/input-schema.md` ([source](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/dividend-growth-ranker/references/input-schema.md)).
- Obtain documented market data through an available connector or supplied files. The script itself needs no API key and makes no network requests. Provider subscriptions may be required for the acquisition step.
- Use USD prices and dividends with a documented common share basis.

## Workflow

### 1. Fix the decision date and universe

Use an explicitly requested historical date or the latest verified completed US trading session. Require the price date and universe effective date to equal `as_of`; do not substitute an intraday quote or a current universe into a historical screen.

Choose an explicit profile:

- `g1_dow`: provide the 30 Dow constituents effective on that date, with membership sources.
- `custom`: provide the complete requested universe and describe the result as G1 rules applied to that universe.

Do not silently truncate a universe to fit a provider request budget. Represent a member with unavailable evidence as an explicit unavailable record. An incomplete universe is a validation error.

The researched strategy selected at the last June trading-session close and executed at the following session's close. An arbitrary-date screen is an off-cycle observation, not an instruction to rebalance immediately.

### 2. Prepare and audit the evidence

Read bundled `references/data-acquisition.md` ([source](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/dividend-growth-ranker/references/data-acquisition.md)) before converting provider data. Preserve sources, collection time, coverage dates, and security identity.

Include:

1. A decision-date closing price in decision-date share units.
2. Regular and explicitly special dividend events covering four completed calendar years, plus earlier history establishing that the first year was not a dividend-initiation fragment.
3. Current-year events through the decision date for the 180-day recency test.
4. Either DPS already expressed in decision-date units, or as-traded DPS with a complete, verified true-share-split ledger.

Use `available_date` when source publication evidence exists. Leave it absent when unknown; the script then uses the occurred ex-date and discloses the missing publication evidence. Do not invent historical availability dates from the retrieval timestamp.

Exclude future ex-dates and future availability dates. Do not classify a large payment as special merely because its amount is unusual. Resolve conflicting duplicate records and ambiguous share units before screening.

### 3. Run the deterministic screen

For a prepared snapshot, run:

```bash
python3 skills/dividend-growth-ranker/scripts/screen_dividend_growth.py \
  --input-json path/to/snapshot.json \
  --output-dir reports/
```

For the bundled fictional demonstration, run:

<!-- exec: offline ci -->
```bash
python3 skills/dividend-growth-ranker/scripts/run_example.py \
  --output-dir reports/
```

The example runner locates its bundled snapshot relative to the installed skill, so input lookup is independent of the working directory. It contains synthetic companies and prices. Never present it as a current market screen.

### 4. Read the full audit

Open the generated JSON and Markdown. Review `summary.data_incomplete_count`, all candidate `reasons`, and the source/basis fields before summarizing selected names.

Distinguish:

- `selected`: eligible and within the first ten ranks.
- `eligible_not_selected`: passed the rules but ranked below the first ten.
- `rejected`: at least one economic rule or evidence requirement failed.
- `rule:` reasons: economic eligibility failed.
- `data:` reasons: evidence was unavailable, incomplete, or identity was unresolved.

An unavailable candidate can change the ranking. Treat the reported residual BIL weight as conditional on the supplied evidence; it does not resolve incomplete data.

### 5. Explain the result

Report the decision date, profile, universe source, selected names, rank, annual DPS, three-year CAGR, previous-year yield, and latest regular ex-date. Include exclusions and data gaps, not just the winners.

State that the yield filter uses the previous completed calendar year's regular DPS divided by the decision close. Do not relabel it as TTM yield, forward yield, yield on cost, or expected income.

Keep the generated artifacts in English. Discuss their interpretation in the user's preferred language. Do not claim future outperformance or generate orders from the indicative allocation.

## Frozen G1 Rules

| Component | Requirement |
|---|---|
| Dividend window | Decision year minus four through decision year minus one |
| First-year evidence | At least one regular ex-date before the first window year |
| Three-year DPS CAGR | At least 5% |
| Annual DPS changes | No decrease across the four completed years |
| Previous-year yield | At least 0.5% |
| Regular-payment recency | Latest regular ex-date at most 180 calendar days old |
| Ranking | CAGR descending; ticker ascending on ties |
| Allocation | Up to ten stocks, 10% each; unfilled slots assigned to BIL |

Retain the frozen financial/insurance exclusions `AXP`, `GS`, `JPM`, `TRV`, and `UNH`; allow `V`. Retain `DD` and `DWDP` as unresolved historical-identity exclusions. This is a fixed study mapping, not an automatic classifier for every bank or insurer in a custom universe.

Apply the absolute numeric tolerance `1e-10`. Do not add FCF, payout-ratio, RSI, valuation, or price-momentum gates to a result labeled G1. Read [references/g1-methodology.md](references/g1-methodology.md) for formulas and interpretation limits.

## Output

Create these files under `--output-dir` (default `reports/`):

- `g1_dividend_growth_YYYY-MM-DD.json`: all candidates, selected names, allocations, rule version, sources, counters, warnings, and canonical input SHA-256.
- `g1_dividend_growth_YYYY-MM-DD.md`: readable selection and rejection report.
- `g1_dividend_growth_YYYY-MM-DD.csv`: one audit row per universe member.

Expect exit code 0 on success, 1 for invalid input or file errors, and 2 for invalid CLI arguments. Correct malformed snapshots before using any result.

## Resources

- [references/g1-methodology.md](references/g1-methodology.md): formulas, fixed exclusions, rebalance convention, and empirical scope.
- [references/input-schema.md](references/input-schema.md): input and output contracts, split representations, and missing-data behavior.
- [references/data-acquisition.md](references/data-acquisition.md): source workflow, provider unit checks, and historical evidence limits.
- [assets/example_snapshot.json](assets/example_snapshot.json): fictional offline example.
- `scripts/screen_dividend_growth.py`: standalone calculator and report generator.
- `scripts/run_example.py`: portable runner for the bundled fictional snapshot.
