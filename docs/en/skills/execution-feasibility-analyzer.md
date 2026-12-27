---
layout: default
title: "Execution Feasibility Analyzer"
grand_parent: English
parent: Skill Guides
nav_order: 110
lang_peer: /ja/skills/execution-feasibility-analyzer/
permalink: /en/skills/execution-feasibility-analyzer/
generated: false
---

# Execution Feasibility Analyzer
{: .no_toc }

Replay orders against available prices, cash and settlement dates. Compare feasible fills with idealized results and export a ledger and A4 fills.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/execution-feasibility-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/execution-feasibility-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

Use the fictional five-session study `demo-1330` to check the result by hand. Start with USD 1,000. At the first 16:00 New York close above 99, schedule a two-share purchase of DEMO. It fills at 100 the next session. With no fees and closes of 100, 101, 102, 103 and 104, the daily NAV is **1,000 → 1,002 → 1,004 → 1,006 → 1,008**.

## 2. Prerequisites

Run from the repository root with Python and a fresh output directory. The example uses only the standard library and synthetic data.

## 3. Quick start

<!-- exec: offline -->
```bash
python3 skills/execution-feasibility-analyzer/scripts/replay_execution.py \
  --manifest skills/execution-feasibility-analyzer/assets/demo.json \
  --output-dir reports/execution-demo
```

## 4. How it works

Advance the base and combined accounts independently under both idealized and feasible assumptions. Reserve funds at submission, apply the declared priority, check the first eligible quote and release sale proceeds according to the settlement calendar.

## 5. A useful check

On January 7 the feasible path spends 200 and retains 800 in cash. Two shares marked at 101 give 1,002. In a separate copy of the example, reduce settled cash to 150 and use a fresh output path. The requested purchase now exceeds the budget by 50.

## 6. Reading the result

Trace orders and reservations in `events.json`. Compare `feasible.csv`, `base.csv` and the idealized paths. The retained fraction compares incremental returns only when the ideal increment is positive and comparable.

## 7. Good practice

The simulation uses whole shares, long positions and the first eligible quote. The remaining quantity is canceled. Missing quote size cannot establish capacity. Use separate trading and settlement calendars, including holidays.

## 8. Auditor handoff

Give the auditor `audit-manifest.json` with its referenced files. A4 can reconcile `fills.csv`. Keep the event ledger for intraday details. Unsupported checks remain untested. No order is transmitted.

### Optional combined example for #1330

With all three skills installed, run the quick starts for `blind-backtest-replication`, `lookahead-bias-tester` and this skill. Use the original `demo-1330` inputs throughout.

1. Copy the entire `reports/blind-demo/comparison/ada/` directory to a fresh `reports/joint/`. The original manifest includes four artifacts.
2. From `reports/lookahead-demo/`, copy the four files listed in `artifacts.json`. Append their four entries to the `artifacts` array in the copied manifest.
3. Copy `reports/execution-demo/fills.csv`. From `audit-manifest.json`, append the `fills_csv` artifact and copy the top-level `fills` object to the root of the copied manifest. Keep all paths, scopes and hashes unchanged.
4. Run `python3 skills/trading-strategy-auditor/scripts/audit.py --manifest reports/joint/manifest.json --output-dir reports/joint-audit`. Expect nine verified artifacts. Four daily returns still give `INSUFFICIENT_EVIDENCE`. To check integrity, change just the fills digest in a second copy and audit to a fresh directory. Only the fills should be quarantined.

Keep the other variants separate. A full-sample normalizer in the lookahead tests repeats deterministically but changes historical decisions. In a fresh execution run set `account.settled_cash` to 210 and `quotes[0].ask` to 110 with a new `run_id`. The same two shares fit the 200 reservation but cost 220 at the open. Expect a 10 dollar shortfall and zero retained benefit.

## 9. Troubleshooting

For a rejected order, inspect the first violation, available cash and reservations. If an expected sale has not released cash, check its settlement date. Extend the declared calendar if it ends before settlement.

## 10. Reference

[Input formats and CLI](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/execution-feasibility-analyzer/SKILL.md) · [Sample data](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/execution-feasibility-analyzer/assets) · [Trading Strategy Auditor]({{ '/en/skills/trading-strategy-auditor/' | relative_url }})
