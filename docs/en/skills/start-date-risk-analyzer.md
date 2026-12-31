---
layout: default
title: "Start Date Risk Analyzer"
grand_parent: English
parent: Skill Guides
nav_order: 114
lang_peer: /ja/skills/start-date-risk-analyzer/
permalink: /en/skills/start-date-risk-analyzer/
generated: false
---

# Start Date Risk Analyzer
{: .no_toc }

How often did the first year end in a loss? Compare starting months and see how long it took to regain the opening balance.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/start-date-risk-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/start-date-risk-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

In the fictional example, a slice of an ongoing strategy gained 1.9% over the first year. A new account starting on the same date lost 6%. The ongoing strategy held a position through a rebound. The new account stayed in cash and paid twelve monthly fees.

| Mode | What it measures | Evidence needed |
|---|---|---|
| `existing_history` | Performance from a chosen close, including positions already held | One flow-adjusted series |
| `new_account` | What an independently simulated account could hold and execute from that close | A separate replay for each start, with capital, initial positions, funding and execution constraints |

The analyzer reads saved results offline. It cannot recreate a new account by rescaling an existing portfolio. It makes no trading recommendations and submits no orders.

## 2. Prerequisites

Use Python 3.9 or later with the standard library. Provide a local manifest, an observation calendar, a cutoff (`as_of`), starting dates, horizons in months, currency, opening capital and fee dates. For each CSV, supply the SHA-256 digest and select exactly one value column, either `nav` or decimal `net_return`. Remove the effect of deposits and withdrawals before analysis.

## 3. Quick start

Run this from the repository root. Choose a new output directory on each run.

<!-- exec: offline -->
```bash
python3 skills/start-date-risk-analyzer/scripts/start_date_risk.py \
  --manifest skills/start-date-risk-analyzer/assets/example/manifest.json \
  --output-dir reports/start-date-demo
```

Try asking, “Compare the first 3, 6 and 12 months after each start. Which accounts fell below opening capital and how long did recovery take? Show which starts both histories cover.”

## 4. How it works

1. Each start is an opening balance at a declared close. The next interval supplies the first return. The example uses month-end closes, so a February 2019 month-end start reaches its first anniversary on February 29, 2020.
2. Apply the interval return to the balance, then deduct any scheduled fixed fee if the input excludes it. A charge on the opening close does not apply to that start.
3. Within each horizon, measure return after fees and the largest decline from a running peak, including opening capital. Measure recovery in calendar days from the first close below opening capital to the first later close back at or above it.
4. Freeze completed windows at their endpoints. Check recovery through the cutoff separately. A later rebound can change the cutoff status while leaving a completed window unchanged.

## 5. Check the example

The example starts with USD 1,000 and charges USD 5 each month. The following results use a March 31, 2020 cutoff.

| Starting close | Ongoing history, 12 months | New account, 12 months | Eligible for comparison |
|---|---:|---:|---|
| Jan 31, 2019 | +1.9% | −6.0% | Yes |
| Feb 28, 2019 | +14.0% | +4.0% | Yes |
| Mar 31, 2019 | −6.0% | Missing replay | No |
| Feb 29, 2020 | Incomplete | Incomplete | No |

For the January start, the ongoing balance falls to USD 895 in February after a 10% loss and one fee. It rises 20% in March and pays another fee, leaving USD 1,069. The maximum drawdown is 10.5% and recovery takes 31 days. The balances at 3, 6 and 12 months are USD 1,064, 1,049 and 1,019.

In the January cash-only replay, twelve fees cost USD 60. Doubling the opening capital to USD 2,000 in an otherwise identical flat replay cuts the percentage loss from 6% to 3%.

## 6. Reading the output

Read `report.md` for the comparison and `report.json` for individual records.

| JSON field | What to check |
|---|---|
| `scenarios[].windows` | The start, horizon, status, net return, drawdown and recovery dates |
| `scenarios[].summary` | Losing starts divided by complete starts, worst and median outcomes, and exclusions |
| `scenarios[].through_cutoff` | Starts awaiting first recovery and balances currently below opening capital |
| `comparisons[].eligible_starts` | The complete starts common to both scenarios for the stated horizon |

The ongoing history lost money on 1 of 3 complete first years. Restricting both scenarios to the same two starts gives 0 of 2 losses in the ongoing history and 1 of 2 in the new accounts. The missing March replay explains the difference in denominators.

## 7. Tips for interpretation

- Adjacent one-year windows share most of their returns. Their loss frequency describes these starts and cannot establish an independent probability of future loss.
- A balance can recover once and fall below the opening amount again. Check both cutoff measures.
- The example only observes month-end closes. It cannot show losses and recoveries between them. Use a complete session calendar and matching inputs for a daily study.

## 8. Combining with other skills

For an ongoing history from [Strategy Portfolio Analyzer]({{ '/en/skills/strategy-portfolio-analyzer/' | relative_url }}), use one `scenarios/<id>_nav.csv`. Set `anchor` to the date in its first row and `value_column` to `nav`. The analyzer ignores the other value columns. Record the digest of the whole CSV. Keep costs already reflected in NAV and add only fees still owed. A new account needs its own replay for each start.

## 9. Troubleshooting

| Status or issue | What to do |
|---|---|
| `incomplete` | Wait for the full horizon. A partial window contributes to neither wins nor losses. |
| `missing_replay` | Supply the independent replay for that date or keep the exclusion visible. |
| `missing_data` | Check the calendar and original rows. Never fill a missing observation with a zero return. |
| Unexpected fee impact | Check the currency, charge dates and `fixed_fee.included`. Set it to true only when the series already includes the stated fee. |

## 10. Reference

`--manifest` identifies the local JSON input. `--output-dir` names the new folder for the two reports. Keep real records and outputs private.

[Input and calculation contract](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/start-date-risk-analyzer/references/contract.md) · [Fictional inputs](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/start-date-risk-analyzer/assets/example) · [Hand-calculated checks](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/start-date-risk-analyzer/assets/example/expected.json)
