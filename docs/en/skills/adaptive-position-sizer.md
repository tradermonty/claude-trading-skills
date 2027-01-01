---
layout: default
title: "Adaptive Position Sizer"
grand_parent: English
parent: Skill Guides
nav_order: 123
lang_peer: /ja/skills/adaptive-position-sizer/
permalink: /en/skills/adaptive-position-sizer/
generated: false
---

# Adaptive Position Sizer
{: .no_toc }

Does varying risk per trade improve Sharpe after costs without deepening drawdown? Compare four accounts on the same stock signals, including orders the account could not fund.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/adaptive-position-sizer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/adaptive-position-sizer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Run the fictional study

Use Python 3.9 or newer from the repository root. The example needs no API keys. Choose fresh output directories. For a standalone installation, remove the `skills/adaptive-position-sizer/` prefix from both paths in each command.

```bash
python3 skills/adaptive-position-sizer/scripts/adaptive.py prepare --study skills/adaptive-position-sizer/assets/example --output-dir reports/sizing-plan
python3 skills/adaptive-position-sizer/scripts/adaptive.py evaluate --study skills/adaptive-position-sizer/assets/example --plan reports/sizing-plan/plan.json --output-dir reports/sizing-run
```

Read `report.md` first. The example uses two fictional stocks and $100,000 of initial capital. At a $100 entry and $95 stop, the planned risk is $5 per share. A 0.50% budget allows 100 shares. A 1.5× multiplier raises that to 150 before limits. A separate 0.60% trade cap would allow at most 120.

The example returns `COMPLETE KEEP_FIXED`. The fixed account reproduces the reference. Ridge has a lower Sharpe ratio and a larger drawdown on the final period. These results describe the fictional data only.

## 2. Compare the accounts

| Policy | What changes |
|---|---|
| `fixed` | Every signal starts with the same risk percentage. |
| `rule` | A single feature and two predefined thresholds determine the risk multiplier. |
| `ridge` | Ridge regression estimates net profit per unit of initial risk from earlier trades. |
| `matched` | A constant multiplier calibrated on earlier observations helps isolate the effect of changing total risk. |

Check `decisions.csv` for rounding, skipped orders and binding constraints. Compare actual risk including zero fills. An average multiplier of 1× can still concentrate risk in positions held at the same time.

## 3. Prepare historical inputs

Copy the example outside the repository. In `study.json`, specify session dates, costs, risk limits, model settings and the final holdout before evaluating performance. Save the plan digest separately.

- `signals.csv` records every eligible opportunity, its priority, planned entry and stop, and when each feature became available.
- `outcomes.csv` records the price observable at a funded exit (`exit_at`) and when the result becomes usable for training (`label_at`). A missed trade's hypothetical exit never sets the price of another holding.
- `marks.csv` supplies closing prices for open positions. The intraday example has no overnight holdings, so it needs only the header.
- `reference.csv` contains the dated account values from the original fixed-risk study. Resolve any mismatch before interpreting a difference.

## 4. Interpret the result

The runner treats `AAA` and `aaa` as one symbol for limits and closing marks. Sector limits also ignore case. Signal IDs remain case-sensitive.

If mean risk differs from any control by more than the relative tolerance, including the simple rule, the result is `INCONCLUSIVE`. If `constant_multiplier.feasible` is true, one fixed multiplier reproduces all Ridge holdout fills after rounding and caps. That result cannot qualify for forward testing.

Review the paired Sharpe interval, drawdown, costs and sensitivity to removing the largest winner in `results.json`. A completed replay can still favor fixed sizing. Treat an inconclusive comparison as unresolved. A promising result is a candidate for a separate forward test. For an individual share calculation, use [Position Sizer]({{ '/en/skills/position-sizer/' | relative_url }}).
