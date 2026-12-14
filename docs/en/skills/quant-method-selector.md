---
layout: default
title: "Quant Method Selector"
grand_parent: English
parent: Skill Guides
nav_order: 80
lang_peer: /ja/skills/quant-method-selector/
permalink: /en/skills/quant-method-selector/
generated: false
---

# Quant Method Selector
{: .no_toc }

Choose the statistics, feature analysis, machine learning, and validation that fit a trading research question. The skill returns a simple baseline, a short method sequence, and a first experiment designed so that leaked information or repeated trials do not inflate the result.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/quant-method-selector.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/quant-method-selector){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

This skill answers questions such as "Which statistical test or ML method should I use?", "Is ML justified here?", and "Is this backtest improvement credible?". It turns the question into the smallest analysis plan that can support or reject a specific claim.

A typical answer contains:

- the decision being studied, the baseline, and the assumptions
- one recommended analysis sequence, with the role of each method
- one alternative that was not chosen, and what evidence would justify it later
- the first experiment: data, label timing, chronological split, metric, uncertainty estimate, and costs
- rules for advancing or stopping, and the inputs that are still missing

**This is a research-design skill.** It has no data fetcher, statistics engine, model trainer, or backtest simulator. It does not find an edge by itself and does not claim that any method is optimal or profitable. Results that have not been measured stay empty (`null`) in its plans.

The skill is registered as `experimental` with the role `research_only`. It is not connected to any automated workflow.

---

## 2. Prerequisites

| Item | Requirement |
|---|---|
| API keys | None |
| Python packages | None at runtime. The skill has no executable scripts; its offline contract test uses the repository's development dependencies |
| Your input | A research question in plain language. A description of the data, the current strategy rules, or an existing analysis makes the answer more specific |

You do not need to prepare data before asking. If information is missing, the skill states its assumptions and returns a provisional plan. If a missing item blocks a useful answer, it names that item.

---

## 3. Quick Start

Ask in plain language, for example:

```text
I select ten stocks near their 52-week highs and hold them for three months.
Could EPS growth, relative strength, and volatility improve the selection?
Which analysis should I run first?
```

The skill answers in **Consult** mode by default. It recommends a short sequence, for example same-date quantile groups and rank IC, then a regularized baseline, then a replay of the actual ten-stock portfolio. It also explains why it would not start with a complex model, and what data must be available as of each selection date.

To install, download the `.skill` package above, or copy `skills/quant-method-selector/` into your skills directory.

---

## 4. How It Works

### Four output modes

| Mode | When it is used | What you get |
|---|---|---|
| Consult (default) | An informal question, missing data, or a method comparison | One recommended sequence, reasons, one rejected alternative, the first experiment, key dependencies |
| Plan | A specific hypothesis or dataset is available | A complete research plan: labels, timing, baselines, comparison protocol, advance/stop criteria |
| Review | You supply an existing analysis or backtest | Defects linked to evidence, their impact, and the smallest repair. Your original rules are preserved |
| Handoff | You ask for implementation | A filled `quant-research-plan/v1` plan, a dataset contract, an exact experiment specification, and the target's compatibility |

### Selection steps

SKILL.md has six steps. The first five shape the analysis; the sixth presents the result and any handoff.

1. **State the decision.** For example: "For [universe and horizon], determine whether [input] improves [outcome] versus [baseline], using information available at [decision time], under [cost and risk constraints]." The task is classified as discovery, inference, prediction, policy evaluation, or causal inference. A predictive result is not presented as proof of causation.
2. **Check the available information.** This covers the observation unit, unique decision dates, label intervals, when each feature was actually known, historical universe membership, costs, and earlier experiments. Rows are not treated as independent opportunities. No fixed number of rows, years, or trades decides whether ML is appropriate.
3. **Choose a short sequence.** By default, the sequence has one primary statistical diagnostic, one simple baseline, and at most one justified challenger.
4. **Design validation before reading results.** Evaluation is chronological. All assets of one decision date stay together. Overlapping or unfinished labels are removed from training. Scaling, feature selection, and tuning are fitted only inside the training data. A final holdout stays untouched, and every trial is recorded.
5. **Define what changes the decision.** The primary metric, a meaningful effect size, the uncertainty method, and the trial budget are fixed before measurement. The result is one of `advance`, `simplify`, `collect_data`, `park`, `reject_claim`, or `inconclusive`.
6. **Present and hand off.** The answer leads with the recommended sequence and keeps unmeasured results empty. Integration with another skill is claimed only after that skill's current contract has been read.

### Method cards

The reference library has 20 method cards, grouped as follows:

| Group | Methods |
|---|---|
| Association and edge discovery | Quantile sorts and rank IC; event studies; regression with HAC/panel-aware inference |
| Feature reduction and prediction | Redundancy checks and mutual information; Ridge/Lasso/Elastic Net; logistic regression with calibration; GAM or shallow trees; tree ensembles and learning to rank |
| Incremental contribution and explanation | Grouped/conditional permutation and refitted ablation; SHAP |
| Conditional market behavior | Observable regimes, clustering, HMM |
| Uncertainty and selection | Block bootstrap; false discovery rate; Deflated Sharpe Ratio; Superior Predictive Ability and related tests |
| Specialized and deferred | Quantile regression; survival analysis; causal inference, deep learning, and reinforcement learning (each used only under stated conditions) |

Each card describes the question it answers, when it applies, the comparison baseline, its output, common misuse, and primary sources. The cards are conditional guidance, not a ranking of methods.

---

## 5. Usage Examples

### Example 1: Ranking stocks with new features

**Prompt:** "Could EPS growth and relative strength improve my top-ten selection of 52-week-high stocks?"

**What the skill does:** It treats the task as a same-date ranking problem, not as predicting each stock's daily price. It starts with quantile groups and rank IC, keeps your current selection as the control, and tests a feature group with a regularized model. It replays the same ten-stock portfolio with identical costs. It requires fundamentals as they were known on each date, not the latest restated values.

### Example 2: Stocks that hold up after bad news

**Prompt:** "Can we buy stocks that stop falling despite bad news?"

**What the skill does:** It defines the news event and the time the price reaction was known. It places the earliest entry after that point, and runs an event study against a comparison group chosen before looking at outcomes. It checks for clusters of events on the same date. It does not start with a sentiment model whose labels may contain the later rally.

### Example 3: A small trade log and many features

**Prompt:** "I have 85 trades and want to feed 70 features into XGBoost to avoid losses."

**What the skill does:** It explains that a trade-only log shows outcomes only for trades you actually took. It audits dates, shared market episodes, and feature timing, and starts with simple conditional summaries and one justified feature in a regularized model. It may recommend collecting more independent opportunities or running a frozen forward test. It does not claim that 85 trades makes ML impossible as a fixed rule.

### Example 4: Reviewing a regime filter

**Prompt:** "I fit a three-state HMM on ten years of data. Avoiding one state doubled Sharpe. Is that a useful filter?"

**What the skill does (Review mode):** It points out that whole-sample parameters and smoothed states can use future information. It asks for the model to be refit inside chronological training with filtered probabilities at each decision, and compares the result with a simple volatility or trend rule and a risk-matched cash allocation. The doubled Sharpe is treated as a development observation, not a validated result.

### Example 5: Japanese request

**Prompt:** 「エッジ発掘に統計と機械学習をどう使い分ければいいか教えて」

**What the skill does:** It answers in Japanese, asks only for the information that blocks a useful next step, and returns the same structure as above.

---

## 6. Understanding the Output

| Item | Meaning |
|---|---|
| Evidence status | How far the claim has been tested: `design_only`, `exploratory`, `development_oos`, `untouched_oos`, `paper_forward`, or `live` |
| Readiness | Whether the plan can be implemented: `provisional`, `ready_for_implementation`, or `blocked`. A ready plan can still be completely untested |
| Dependency status | For each input: `available`, `requires_acquisition`, `unavailable`, `proxy`, or `unknown` |
| Target compatibility | For a handoff to another skill: `compatible`, `adapter_required`, `unsupported`, or `not_checked` |
| Recommendation | `advance`, `simplify`, `collect_data`, `park`, `reject_claim`, or `inconclusive`, with a reason |

In Handoff mode the plan follows `assets/research-plan-template.json` (`quant-research-plan/v1`). This format belongs to this skill. No existing exporter or workflow in the repository reads it, and the skill has no runtime validator for it.

A wide confidence interval is reported as "inconclusive", not as proof of no effect. `advance` means "run the next defined experiment". It never authorizes live trading.

---

## 7. Tips & Best Practices

- Describe the action you actually take: rank stocks on a date, decide whether to enter, or choose an exit. The right method depends on that action.
- Say when each piece of data became available. Point-in-time availability decides what a historical test can claim.
- Tell the skill about earlier experiments, including discarded variants. The number of trials changes how much a good result can be trusted.
- Keep a final test period that you have not looked at. Results you reuse while revising a strategy count as development evidence.
- Treat accuracy, AUC, IC, and SHAP as diagnostics. Tradable value needs a cost-aware simulation of the actual entry and exit rules.
- SHAP explains a fitted model; it does not prove that a feature causes returns.

---

## 8. Combining with Other Skills

| Skill | How they fit together |
|---|---|
| [Trade Hypothesis Ideator]({{ '/en/skills/trade-hypothesis-ideator/' | relative_url }}) | Creates hypotheses and strategy blueprints. Pass the chosen hypothesis here to design the analysis |
| [Edge Strategy Designer]({{ '/en/skills/edge-strategy-designer/' | relative_url }}) | Drafts trading rules. This skill adds the comparison experiments and validation plan |
| [Backtest Expert]({{ '/en/skills/backtest-expert/' | relative_url }}) | Reviews execution friction, parameter sensitivity, and robustness of a backtest. Give it the split design and measured results from the plan |
| [Residual Edge Analyzer]({{ '/en/skills/residual-edge-analyzer/' | relative_url }}) | Tests whether realized strategy returns add value beyond declared exposures. Use it for return attribution, not feature attribution |
| [Edge Candidate Agent]({{ '/en/skills/edge-candidate-agent/' | relative_url }}) | Exports only specific strategy families. A statistical or ML plan is not automatically exportable; check its current interface first |

These are manual handoffs. The skill is not registered in any workflow, and it does not claim compatibility with a target until that target's current contract has been checked.

---

## 9. Troubleshooting

### The answer is a plan, not numbers

This is expected. The skill itself has no execution engine. Run the experiment with your own tools or another skill, then ask the skill in Review mode to assess the measured results.

### The skill asks for data I do not have

It asks only for items that block the next step, such as when a feature was known or which stocks were in the universe at the time. If the item cannot be obtained, the plan marks it `unavailable` or `proxy`. Claims that depend on it are marked as blocked.

### The skill will not recommend a complex model

It escalates only when a simpler baseline leaves a specific problem unresolved and the data and validation can support the larger model. Describe the unresolved problem, for example an interaction you expect, to get a bounded challenger experiment.

### My backtest result was downgraded

Typical reasons: the model or feature selection used the whole sample, labels overlapped across the split, the holdout was reused during revisions, or many variants were tried. The review names the defect and the smallest repair.

---

## 10. Reference

| File | Contents |
|---|---|
| `SKILL.md` | Modes, the six-step procedure, and output rules |
| `references/selection-workflow.md` | How to reframe the question, feasibility gates, and bounded escalation |
| `references/method-cards.md` | 20 method cards (M01–M20) |
| `references/validation-protocol.md` | Information timing, chronological evaluation, dependence and uncertainty, feature diagnostics, trial control |
| `references/worked-examples.md` | Four examples: stock ranking, bad-news reaction, a small trade log, an HMM regime filter |
| `references/integration.md` | Boundaries with other skills in this repository |
| `references/plan-contract.md` | Status values and the required content of a structured plan |
| `references/sources.md` | Primary sources and scope limits |
| `assets/research-plan-template.json` | The `quant-research-plan/v1` template |

**Status:** experimental, research_only. **API:** none. **Workflows:** none.
