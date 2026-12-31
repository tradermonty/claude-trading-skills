---
layout: default
title: "Portfolio Ledger Reconciler"
grand_parent: English
parent: Skill Guides
nav_order: 116
lang_peer: /ja/skills/portfolio-ledger-reconciler/
permalink: /en/skills/portfolio-ledger-reconciler/
generated: false
---

# Portfolio Ledger Reconciler
{: .no_toc }

Rebuild an account day by day from recorded fills and locate the first difference in cash, shares or net asset value (NAV).
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/portfolio-ledger-reconciler.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/portfolio-ledger-reconciler){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

The fictional account below ends with USD 596 after starting with USD 500. Did it earn USD 96? A USD 100 deposit explains the increase. The account **lost USD 4** in fees. Rebuilding each close also reveals whether the cash was available to spend and whether any income was counted twice.

## 2. Prerequisites

Use Python 3.9 or newer and the standard library. Work offline with one currency, stable instrument and event IDs, opening balances, recorded fills, settlement dates, unadjusted closing prices and independent end-of-day snapshots. Keep private records and reports local. This research tool has no broker connection and sends no orders.

## 3. Quick start

Try asking, “Rebuild this account and show the first difference, the amounts on both sides and the events I should inspect.” From the repository root, use a new output directory.

<!-- exec: offline -->
```bash
python3 skills/portfolio-ledger-reconciler/scripts/reconcile_ledger.py \
  --manifest skills/portfolio-ledger-reconciler/assets/demo.json \
  --output-dir reports/ledger-demo
```

## 4. How it works

1. Start with the opening balances. Release settlements due that day, apply splits and establish dividend entitlements.
2. Apply recorded payments, external flows and fees, then process fills in their declared sequence. A purchase commits funds immediately. Unsettled sale proceeds cannot fund another purchase.
3. Value holdings and unpaid fractional entitlements at unadjusted closing prices. Add settled cash, pending proceeds and dividends receivable, then subtract obligations to get NAV. Compare each field against the independent snapshot.

## 5. Check the example by hand

Amounts are in USD. Start with 400 in cash and one DEMO share worth 100. Each trade settles on the following session.

| February 2025 | What changed | Spendable cash | NAV |
|---|---|---:|---:|
| 3 | Opening close | 400 | 500 |
| 4 | Bought two shares at 100 and owed a fee of 1 | 199 | 499 |
| 5 | Paid 201. A 2-for-1 split turned three shares at 100 into six at 50 | 199 | 499 |
| 6 | Six shares closed at 49 and earned a dividend receivable of 6 | 199 | 499 |
| 7 | Sold four at 49. Proceeds of 195 after fees await settlement | 199 | 498 |
| 10 | Received 195 and the original dividend of 6 despite holding only two shares | 400 | 498 |
| 11 | Deposited 100. Investment profit for the day was zero | 500 | 598 |
| 12 | A 1-for-4 reverse split left zero whole shares and a half-share claim worth 98 | 500 | 598 |
| 13 | Received 98 in cash for the fraction | 598 | 598 |
| 14 | Paid a service fee of 2 | 596 | 596 |

## 6. Read the output

Read `report.md` for the findings, `report.json` for structured comparisons and `ledger.json` for the daily reconstruction. Monetary amounts use decimal strings. After the opening close, `investment_pnl` measures the change in NAV less the day's net external flow.

| Result | Action |
|---|---|
| `MATCH` (exit 0) | The supplied records agree under the stated conventions. Check that the source records were complete and independent. |
| `MISMATCH` (exit 1) | Inspect the earliest difference and its event IDs before considering later dates. |
| `UNVERIFIED` (exit 1) | Resolve missing evidence or an unsupported event before relying on the comparison. |
| Exit 2 | Check the input format, files and output directory. |

## 7. Test a discrepancy

Remove the final `service` event from a **copy** of the demo, retain every snapshot and rerun into a fresh directory. On February 14, reconstructed cash and NAV both reach 598 while the record shows 596. Use the original source to investigate the gap. Never rewrite a snapshot to force a match.

## 8. Combine with other skills

The second example reads the exact `fills.csv` from the fictional [Execution Feasibility Analyzer]({{ '/en/skills/execution-feasibility-analyzer/' | relative_url }}) demo. That replay debits purchases immediately, so its January 7 purchase has a same-day cash debit in `execution.json`. Two shares bought at 100 close at 101, giving 800 cash plus 202 of holdings. Daily NAV progresses from 1,000 to 1,002, 1,004, 1,006 and 1,008.

<!-- exec: offline -->
```bash
python3 skills/portfolio-ledger-reconciler/scripts/reconcile_ledger.py \
  --manifest skills/portfolio-ledger-reconciler/assets/execution.json \
  --output-dir reports/ledger-execution
```

Keep the export beside its manifest. Verify its SHA-256 and supply an ID, matching instrument, sequence and settlement date for each CSV row in file order. Avoid entering the same fills again in `events`. For a holdings-only comparison, use [Portfolio Manager]({{ '/en/skills/portfolio-manager/' | relative_url }}).

## 9. Troubleshooting

- If a split or dividend creates a sudden jump, check whether prices already include that action. Include a payment date and a separate linked payment for each dividend or fractional claim.
- Supply a mark even when a fraction is the only asset left. Never infer a missing payment from the quoted price.
- If a fill cannot be funded, review prior commitments and settlement dates. Reconstruction can stop before that day's close.

## 10. Reference

`--manifest` selects the local JSON input. `--output-dir` selects a new directory. Both are required.

[Input contract and workflow](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/portfolio-ledger-reconciler/references/contract.md) · [Fictional examples](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/portfolio-ledger-reconciler/assets) · [Expected results](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/portfolio-ledger-reconciler/assets/expected.json)
