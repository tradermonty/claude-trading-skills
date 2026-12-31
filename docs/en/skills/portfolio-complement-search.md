---
layout: default
title: "Portfolio Complement Search"
grand_parent: English
parent: Skill Guides
nav_order: 117
lang_peer: /ja/skills/portfolio-complement-search/
permalink: /en/skills/portfolio-complement-search/
generated: false
---

# Portfolio Complement Search
{: .no_toc }

Would another strategy improve your portfolio after costs? Compare each addition with keeping the current mix or moving the same capital into cash or a passive investment.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/portfolio-complement-search.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/portfolio-complement-search){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

A new strategy can lose less than your existing mix in a sell-off simply because it holds less risk. Moving the same amount to cash may do just as well. This search tests one addition at a time and shows what you would have given up to fund it. An empty shortlist is a valid result.

## 2. Prerequisites

Use the repository checkout or the Trading Backtesting plugin. The skills require Python 3.9 or later. For a manual install, place [Strategy Portfolio Analyzer]({{ '/en/skills/strategy-portfolio-analyzer/' | relative_url }}) alongside this skill in the same skills directory. Both use the Python standard library and local files.

Prepare the original weights, dated net returns or NAV, trading calendar, costs, cash treatment and passive benchmark. Set each candidate's starting weight to zero. Reserve a separate period for independent evaluation and keep it out of the search inputs. The plan directory contains copies of your inputs. Keep it private.

## 3. Quick start

Ask “Compare these three additions at two weights under two funding rules. Show which ones still helped after fees and why any trials were excluded.”

Run the fictional example from the repository root with fresh output directories. Inspect the plan before evaluating it.

<!-- exec: offline -->
```bash
python3 skills/portfolio-complement-search/scripts/search.py plan \
  --config skills/portfolio-complement-search/assets/example/search.json \
  --output-dir reports/plan
python3 skills/portfolio-complement-search/scripts/search.py evaluate \
  --plan reports/plan/search-plan.json \
  --output-dir reports/search
```

## 4. How it works

1. Set the permitted funding sources, amounts, trial budget, required evidence, limits and tie rules before inspecting results. Three candidates × two sizes × two funding policies produce 12 trials. The controls are separate.
2. The analyzer values each scenario on the same dates and capital. Input series already include internal strategy fees. Allocation changes can incur additional trading costs.
3. Compare eligible portfolios on net Sharpe and maximum drawdown. A portfolio is dominated when another eligible one is at least as good on both measures and better on at least one. The remaining portfolios form the Pareto frontier. Apply the declared order and shortlist limit only after this comparison.

## 5. Check a funding decision by hand

Adding a candidate at 10% to a 60/40 portfolio requires removing ten percentage points elsewhere. With proportional funding, reduce the first weight by six points and the second by four.

| Scenario | Strategy A | Strategy B | Candidate | Cash | Passive |
|---|---:|---:|---:|---:|---:|
| Keep the original | 60% | 40% | 0% | 0% | 0% |
| Add the candidate | 54% | 36% | 10% | 0% | 0% |
| Hold cash | 54% | 36% | 0% | 10% | 0% |
| Add passive exposure | 54% | 36% | 0% | 0% | 10% |

The example starts with $10,000. The proportional move sells $600 of A and $400 of B, then buys $1,000 of the candidate. At five basis points per leg this costs $0.50 to sell and $0.50 to buy. The example gives `costly` an intentionally extreme 950 basis point rate on its own leg. Buying it would cost $95 before the $0.50 sale fee and any later rebalancing.

## 6. Read the results

| File | What to check |
|---|---|
| `search-plan.json` and `manifest.json` | Verify the input identities, search budget and funded scenarios. |
| `summary.md` and `search.json` | Check coverage first, then the shortlist and reasons for exclusion. |
| `comparison.csv` | Compare results against the same controls. A smaller positive drawdown depth means a shallower loss. |
| `journal-events.jsonl` | Review trial records, including unsuccessful attempts, before importing them. |
| `frozen-scenario.json` | Preserve one selected scenario for a separate evaluation. |

A `SHORTLISTED` search has at least one candidate to review. `NO_SURVIVOR` means every trial could be assessed and none qualified. `INCOMPLETE` means at least one trial could not be scored. The shortlist stays empty until coverage is complete.

The fictional example excludes eight trials. Three more are dominated. The remaining scenario, `pc-6570023ee9ebe7ed`, funds 10% in `buffer` entirely from equities, leaving a 50/40/10 mix. Its maximum drawdown is 0.701 percentage points shallower than the base, while its cumulative net return is 1.848 points lower. The screen favors risk-adjusted performance and allows this trade-off.

## 7. Challenge a promising result

- Ask “Did it beat the cash alternative?” A smaller drawdown may reflect holding less risk.
- Ask “How often did both strategies take risk?” Check the observation count beside each correlation. Sparse shared activity can hide overlap.
- Ask “Which comparison is missing?” A partial search cannot establish that every candidate failed.

## 8. Continue the research

Review the proposed events against the matching [Strategy Research Journal]({{ '/en/skills/strategy-research-journal/' | relative_url }}) revision. A retrospective import preserves the history but cannot establish advance registration.

Use `freeze` with one shortlisted scenario ID to capture the funding rule and export the A10 comparison for [Trading Strategy Auditor]({{ '/en/skills/trading-strategy-auditor/' | relative_url }}). The selection used development outcomes. Evaluate the fixed choice on the reserved period separately. Check order funding and fills with [Execution Feasibility Analyzer]({{ '/en/skills/execution-feasibility-analyzer/' | relative_url }}). This research tool never places orders.

## 9. Troubleshooting

- **Budget exceeded.** Reduce the planned candidate pool, number of sizes or funding policies before evaluating.
- **Mismatched dates or hashes.** Verify each source and date range. Prepare a new plan for revised inputs. Do not replace a missing observation with a zero return.
- **Missing Sharpe.** A constant series has no defined Sharpe. Check the underlying observations and retain the missing value.

## 10. Reference

`plan` reads `--config`. Both `evaluate` and `freeze` read `--plan`. Supply the selected ID with `--scenario` for `freeze`. Give each command its own `--output-dir`.

[Input and output contract](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/portfolio-complement-search/references/contract.md) · [Fictional example](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/portfolio-complement-search/assets/example)
