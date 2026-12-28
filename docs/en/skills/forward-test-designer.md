---
layout: default
title: "Forward Test Designer"
grand_parent: English
parent: Skill Guides
nav_order: 113
lang_peer: /ja/skills/forward-test-designer/
permalink: /en/skills/forward-test-designer/
generated: false
---

# Forward Test Designer
{: .no_toc }

Is three months of paper trading enough? Work out how many independent trades the question needs, and decide what each result will mean before you see it.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/forward-test-designer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/forward-test-designer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

A strategy should beat its benchmark by 0.5% per trade, and single trades scatter by 4%. A one-sided test with 5% false alarms and 80% power needs 398 independent trades. How long that takes depends on the signal:

| Signal | Trades | Weeks |
|---|---:|---:|
| 10 independent trades a week | 398 | 40 |
| 2 independent trades a week | 398 | 199 |
| 10 a week in groups of three with correlation 0.5 | 798 | 80 |

## 2. Prerequisites

Python 3.9 or later, a frozen strategy version, and a revision in the Strategy Research Journal. From the history you need the spread of trade outcomes, the number of independent events and the usual signal frequency. Without a spread, or with fewer than 20 independent events, the skill gives no count.

## 3. Quick start

<!-- exec: offline -->
```bash
python3 skills/forward-test-designer/scripts/forward_cli.py design \
  --design skills/forward-test-designer/assets/design.json \
  --output-dir reports/forward-plan
```

Try asking, "My rule gives about two signals a week. How long must I paper trade before the result means something?"

## 4. How it works

1. Trades that overlap or follow one market move count as one event. The count is calculated for events, with Student's t.
2. Weeks follow from the signal frequency and the share of complete records.
3. A simulation with a fixed seed runs the planned test with no effect, a weaker effect, the worthwhile effect and the historical estimate.
4. The error rate is divided over all looks and all strategies tested together.
5. The plan is saved with a SHA-256 hash. An amendment is a new file that names the old hash.

## 5. Check the example

The fictional design has 10 signals a week in groups of three, 95% complete records and two looks. Open `plan.md`:

| Entry | Expected result |
|---|---|
| Status | `READY`, `PROSPECTIVE` |
| Needed | 337 independent events, 1,011 trades, 106 weeks |
| Spread interval | 266 to 442 events, 84 to 140 weeks |
| False alarms with no effect | 4.4% of 4,000 simulated tests |
| Worthwhile effect found | 81.0% |
| Half the signals | Power at the planned end falls to 50.5% |

## 6. Reading the result

`UNDERPOWERED` means the needed events do not fit the maximum time. The plan then shows the smallest effect the sample can detect. `TOO_FEW_EVENTS` plans no test. `NO_ESTIMATE` says which input is missing. A plan is `RETROSPECTIVE` when outcomes were seen, when the observation had already begun, or when it overlaps the data used to choose the strategy.

Read the spread interval before the single count. The historical estimate usually looks too good, because the strategy was chosen for it.

## 7. Review recorded signals

<!-- exec: offline -->
```bash
python3 skills/forward-test-designer/scripts/forward_cli.py design \
  --design skills/forward-test-designer/assets/design.json \
  --output-dir reports/forward-plan-review
python3 skills/forward-test-designer/scripts/forward_cli.py review \
  --plan reports/forward-plan-review/plan.json \
  --review skills/forward-test-designer/assets/review.json \
  --output-dir reports/forward-review
```

After four fictional weeks the research state is `KEEP_COLLECTING`: 12 independent events are recorded and the first look needs 169. The operating objective of 1% a month is `UNMET` at 0.4%. The two answers stay apart. Missed and unfilled signals stay in the denominator, and no estimate is shown between looks.

## 8. Combining with other skills

Append `journal-event.json` to the [Strategy Research Journal]({{ '/en/skills/strategy-research-journal/' | relative_url }}) before the start. The journal adds its own time stamp. Choose the method and comparator with the [Quant Method Selector]({{ '/en/skills/quant-method-selector/' | relative_url }}), and check the backtest with the [Trading Strategy Auditor]({{ '/en/skills/trading-strategy-auditor/' | relative_url }}).

## 9. Troubleshooting

"Use a share of at least" means that a look would come before 20 independent events. "Lower simulations" appears when the simulation would take too long. "Plan was changed after it was written" means that `plan.json` was edited. Use `--amends` with a new design instead.

The calculation assumes independent events, a constant effect and roughly normal event means. Rare large losses can raise the false alarm rate several times over. It cannot repair records that are missing because the outcome was bad. The skill gives no trading advice, starts no observation and places no orders.

## 10. Reference

[Workflow](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/forward-test-designer/SKILL.md) · [Fields, formulas and limits](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/forward-test-designer/references/contract.md) · [Fictional files and expected output](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/forward-test-designer/assets)
