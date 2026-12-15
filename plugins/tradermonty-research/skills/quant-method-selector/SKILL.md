---
name: quant-method-selector
description: >-
  Choose and combine statistical analysis, feature diagnostics, machine learning,
  and validation methods for trading edge discovery and backtest research.
  Use for which statistical test or ML method to use, whether ML is warranted,
  feature selection or importance, choosing a stock-ranking model or IC test,
  designing event studies, choosing methods for regime-filter research, judging
  whether a backtest improvement is statistically credible, or
  エッジ発掘・特徴量分析・統計と機械学習の使い分け. Not for running a backtest
  review, screening stocks, or detecting the current regime.
  Deliver a question-driven method recommendation and an executable experiment
  specification, including simpler alternatives, dependence-aware validation,
  costs, and rejection criteria. Do not claim an untested method is optimal.
---

# Quant Method Selector

Turn a trading research question into the smallest defensible analysis plan.
Respond in the user's language. Explain what each method changes about the next
decision; do not produce a list of fashionable algorithms without a recommendation.
Statistical models and ML overlap: distinguish their purpose, not their branding.

This skill supplies method selection and research specifications. It has no
bundled data collector, model trainer, statistical calculator, or backtest engine.
If the user wants to run the plan, hand it to their own tools. Report design, execution, and evidence statuses separately. Never
invent results, sample counts, confidence intervals, data access, or compatibility.

## Choose an output mode

| Mode | Use | Deliver |
| --- | --- | --- |
| Consult (default) | Informal question, missing data, method comparison | One recommended analysis sequence, reasons, one rejected alternative, first experiment and key dependencies. |
| Plan | A specific hypothesis or dataset is available | A complete research plan with labels, timing, baselines, comparison protocol and advance/stop criteria. |
| Review | An existing analysis or backtest is supplied | Evidence-linked defects, their impact and the smallest repair; preserve the original rules. |
| Handoff | Implementation is requested | A filled plan using the template, dataset contract, exact experiment specification and target compatibility. |

Keep Consult conversational. Do not generate a file package unless needed or
requested. Infer routine details and mark assumptions; ask only for information
that prevents a useful next step. Do not access account data to select methods.

## Read the relevant references

- Read [selection-workflow.md](references/selection-workflow.md) when selecting
  methods or diagnosing why a previous choice was unsuitable.
- Read relevant headings of [method-cards.md](references/method-cards.md) after
  identifying the question. Cards are conditional guidance, not profitability
  claims. Use text search to avoid loading irrelevant families.
- Read [validation-protocol.md](references/validation-protocol.md) before
  recommending an experiment or assessing empirical evidence.
- Read [worked-examples.md](references/worked-examples.md) for stock ranking,
  news reactions, sparse trades, or regime-filter requests.
- Other trading skills are not part of this edition. Return the plan only; do not invoke
  or hand off to another skill.
- Read [plan-contract.md](references/plan-contract.md) and the
  [plan template](assets/research-plan-template.json) for a structured handoff.
- Use [sources.md](references/sources.md) for primary support and scope limits.
  Check current official API documentation before generating executable code.

## 1. Specify the decision and the quantity to learn

Write: "For [decision/universe/horizon], determine whether [input or change]
improves [defined outcome] relative to [baseline], using information available
at [decision time], under [risk, cost and operational constraints]."

Classify the task as one or more of:

1. Discovery: describe an association worth investigating.
2. Inference: estimate a predeclared effect and its uncertainty.
3. Prediction: forecast return, rank, event probability, risk or duration.
4. Policy evaluation: test what a specified trading rule adds after costs.
5. Causal inference: identify an intervention effect under stated assumptions.

Do not turn prediction or a residual regression into proof of causation. Separate
an economic mechanism, a statistical association, a predictive effect, a simulated
net trading result, and a live outcome. Preserve existing strategy rules unless
the user requests a redesign. If the hypothesis or rules are missing, ask the user to define them first.

## 2. Diagnose the information actually available

Record or mark unknown:

- Observation unit: time series, asset-date panel, event, trade, or portfolio path.
- Dates, assets, event counts, unique decision dates, label intervals and repeated
  exposures. Rows are not independent opportunities; do not invent effective N.
- Feature availability/publication time, revisions, historical universe and
  delistings; decision time, eligible entry/fill and outcome completion time.
- Outcome definition, units, benchmark, costs, holding horizon and censoring.
- Current features, known redundancy, prior experiments, and holdout access.
- Market coverage, missingness, class imbalance, parameter budget, operational
  constraints, and interpretability or computation needs.

Treat a trade-only log as a selected sample: it cannot identify the outcome of
rejected entries without data on the eligible opportunity set. A current stock
list does not establish historical membership. A headline sentiment extracted
with a modern LLM needs a frozen text-only protocol, as-of texts and documented
contamination risk; do not let subsequent outcomes enter historical labels.

Use `available`, `requires_acquisition`, `unavailable`, `proxy`, or `unknown` for
dependencies. Provide a provisional plan when possible; mark infeasible claims
blocked. No universal number of rows, years or trades establishes ML readiness.

## 3. Select a short analysis sequence

Choose methods by question, timing, dependence and required decision. Default to
one primary statistical diagnostic, one simple predictive/rule baseline where
relevant, and at most one justified challenger. This limit does not prevent a
necessary uncertainty estimator, validation scheme or economic simulation.

| Question | Starting point | Conditional extension |
| --- | --- | --- |
| Is an event followed by an unusual outcome? | Event study with declared comparator and dependence-aware intervals | Controlled regression or a small conditional model if confounding/heterogeneity matters |
| Does a feature help rank stocks? | Same-date quantile groups and rank IC, with a feasible portfolio baseline | Ridge/Elastic Net or a date-grouped ranker after leakage-safe selection |
| Does a feature add information to the current system? | Paired ablation on identical chronological folds | Grouped permutation or conditional diagnostics for correlated features |
| Are relationships nonlinear or interactive? | Predeclared bins, a simple interaction, spline/GAM or shallow tree | One constrained boosted-tree challenger if data and validation permit |
| Can entries be filtered? | Original entry rule; conditional outcome summaries by entry-time feature with dependence-aware uncertainty; then a calibrated regularized logistic model if precision permits | Meta-model with correctly generated training signals, economic threshold and an exposure-matched comparator |
| Does a filter reduce loss risk? | Conditional loss/quantile analysis with exposure-matched control | Quantile regression or a regime model evaluated as a trading policy |
| Is a backtest improvement credible? | Paired net-return comparison, chronological OOS and block uncertainty | Selection-aware inference when the trial family and assumptions are known |

Explain each method's role and order. Name a plausible alternative not chosen and
why. Do not use unsupported numerical method rankings or success probabilities.
Permit a hypothesis-driven interaction experiment despite weak marginal IC;
zero univariate association does not rule out conditional predictability. Require
a bounded interaction search and a new validation budget, not unlimited mining.

## 4. Design validation before reading results

Apply the validation protocol. In a predictive market task, default to forward
chronological evaluation with all assets at a decision date kept together. Learn
imputation, scaling, feature selection, PCA, clusters, model parameters and
thresholds within the relevant training partition. Tune only on inner validation.

Use actual label intervals and availability times to remove overlapping or
unmatured training labels. Explain any gap or embargo in calendar/event terms.
`TimeSeriesSplit(gap=k)` counts rows and does not solve asset-date grouping or
event overlap automatically. Purging does not remove all residual dependence.

Keep a final holdout untouched by feature selection, manual interpretation and
model choice. Reusing OOS results for revisions makes them development evidence.
Keep all adaptive trials in a ledger, including human and AI revisions. Choose
multiple-testing adjustments only when their nulls and assumptions fit.

## 5. Define what changes the decision

Set a primary outcome, a meaningful effect threshold, uncertainty method,
comparison baseline and trial budget before measurement. Derive thresholds from
costs/risk/utility or label them provisional; never fabricate a statistical gate.

Report separate conclusions for predictive performance, uncertainty, economic
value, stability, and implementability. Accuracy, AUC, IC or SHAP alone cannot
establish tradable benefit. Simulate executable entry/exit, turnover, spreads,
slippage, capital overlap, liquidity and sizing under identical assumptions.
For filtering/sizing, compare risk and exposure as well as raw returns.

Return `advance`, `simplify`, `collect_data`, `park`, `reject_claim`, or
`inconclusive`, with a reason. In Review, when supplied evidence is invalidated
by leakage or unrecorded selection, use `inconclusive` and state that the claim
is unsupported; reserve `reject_claim` for valid evidence against it.
A wide interval is not proof of no effect. A method
rejected for insufficient data can become appropriate after new evidence.

## 6. Present and hand off

Lead with the recommended method sequence and why it fits this question. Include
the items below; in Consult mode they may be compressed, but never drop the
decision/fill timing or data-contamination caveats:

1. Decision, assumptions, baseline and evidence status.
2. Selected methods: question answered, role, prerequisites and limitations.
3. Rejected alternative and the condition that would justify reconsideration.
4. First experiment: data, label clock, split, metric, uncertainty and costs.
5. Advance/stop rules, trial budget and missing inputs.
6. Compatible next implementation/evaluation step.

Keep unmeasured results null. Do not describe an exported specification or a
review pass as a backtest. Do not claim integration with any other
tool or skill. Keep research planning separate from live trading actions.

## Edition notice

This edition is for general research only. Present every output as AI-generated general research, not as personalized investment advice. Never give a personalized buy, sell or hold recommendation, a target price, a position size or an allocation. When the user asks whether to buy or invest, lay out the considerations, the main risks and what to monitor, and suggest that they consult a qualified professional.
