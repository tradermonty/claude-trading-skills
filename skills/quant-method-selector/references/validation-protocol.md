# Validation protocol

## Contents

1. Information and labels
2. Chronological evaluation
3. Dependent observations and uncertainty
4. Feature diagnostics
5. Trial selection and economic evaluation
6. Reporting boundaries

## 1. Information and labels

For every row record or derive asset/event ID, decision time, feature availability
time, order/fill eligibility, label start, label end and outcome availability.
Use publication timestamps for fundamentals and event data. Separate revision
history from original releases. Check delistings, corporate actions, historical
constituents, total-return semantics, missing observations and timezones.

If a signal uses the final close, do not assume a fill at that same close unless
the order and its information cutoff could actually have met the auction rules.
For barrier labels or overlapping positions, use actual event intervals, including
right-censoring. Set tie handling when a daily bar hits both stop and target;
daily OHLC alone cannot reveal their order. Do not quietly select the favorable fill.

An old news article labeled using future commentary is not an as-of feature.
If an LLM extracts text features, freeze prompt/model/protocol, hide later prices
and commentary, audit examples, preserve source snapshots and validate forward.
Even text-only extraction cannot guarantee freedom from model memorization.

## 2. Chronological evaluation

For future trading claims, default to past -> future rolling or expanding windows.
Fix retraining cadence and window rules before evaluation. Place all assets at a
decision date in the same fold. Assess unseen-asset generalization separately if
that is the deployment goal; entity grouping alone does not establish future-time
performance. A panel's row count is not the number of independent market dates.

Within each outer training window, choose features, transformations, imputation,
scalers, winsorization thresholds, model parameters, early stopping, calibration,
portfolio thresholds and risk overlays using only inner chronological data.
Use pipelines where feasible. A deterministic same-date cross-sectional rank can
use the currently eligible, observable universe; do not confuse it with a fitted
transformation using future outcomes or full-sample distribution estimates.

For stacking or meta-labeling with a learned primary signal, generate the training
inputs to the second model through chronological out-of-fold primary predictions.
Do not train the second layer on unrealistically good in-sample primary outputs.
Keep both layers, calibration and threshold selection inside the outer evaluation.
A genuinely fixed historical rule need not be refitted, but its eligibility and
information clock still require verification.

Before fitting at cutoff c, require every training label to have become available
by c. Purge training observations whose label information overlaps the evaluation
interval under the declared event-interval convention. For a pure past-to-future
scheme, maturing-label exclusion at the boundary is often the key issue. Explain
any extra gap using shared information/dependence, not an arbitrary percentage.
The correct interval policy is determined from timestamps, not a raw row count.

If using purged/combinatorial folds that put some training dates after a test
interval, explain the distinct purpose and remove relevant overlaps plus a
justified post-test embargo. Treat such tests as supplementary stability research;
they are not a direct replay of learning only from the past. Never present CPCV
as an automatic replacement for chronological deployment evaluation.

`TimeSeriesSplit` operates on ordered samples, its `gap` is a number of samples,
and its groups argument is ignored. An asset-date panel generally needs date
grouping and interval-aware exclusion around it. Purging does not remove serial
dependence or regime shifts; those affect inference and external validity too.

Use the final holdout only after freezing the analysis. If prior searches,
feature-importance plots or manual adjustments used it, record that contamination.
An outer-fold score used to select the next architecture becomes development
evidence. Plan a genuinely unobserved period or future paper evaluation. A fixed
retraining recipe may later train on matured earlier test observations in a
walk-forward replay; it must not use later outcomes or rewrite its selection
rules based on the aggregate test results.

## 3. Dependent observations and uncertainty

Use an uncertainty method matched to the statistic and dependence structure:

- For a daily aggregate statistic or portfolio return, consider HAC inference
  with a justified lag rule, or moving/stationary block bootstrap.
- For asset-date panels, consider date/asset clustering or an appropriate panel
  covariance estimator. State which dependence it handles. Few clusters and
  persistent cross-asset/time effects can make nominal intervals unreliable.
- For cross-sectional diagnostics, form the per-date statistic first, then
  evaluate its time-series variability. Overlapping forward returns still induce
  serial dependence; the number of stocks does not solve this.
- For events, retain shared event/date shocks and repeated-firm structure. Specify
  the resampling or clustering unit and the target population explicitly.

For a paired strategy comparison, align the daily net returns and resample their
joint date blocks or the paired difference, preserving the cross-strategy relation.
For a panel, resample whole date blocks with their asset groups where that matches
the estimand. Do not IID-resample individual trades/rows by default. Choose block
length with a declared procedure and check plausible neighboring values. Explain
stationarity assumptions; bootstrap is not a generator of unseen crisis regimes.

State whether intervals are conditional on the chosen fitted policy or assess the
whole selection/refit procedure. An ordinary bootstrap of the winning strategy
does not account for all preceding model search. Do not call the standard deviation
across repeated permutations a general confidence interval for feature value.

Avoid fixed universal sample-size rules. If precision is insufficient, report
which effect sizes remain plausible and what additional independent periods or
events would help. Bayesian shrinkage also needs a justified model and prior
sensitivity; it does not convert correlated observations into new evidence.

## 4. Feature diagnostics

Distinguish marginal relationship, incremental prediction, model explanation,
and value of an executable trading rule. Use simple plots and same-date quantile
comparisons for structure; use retrained, paired ablations for incremental value.
Repeat feature selection inside each training fold. Report unstable signs or
importance across periods rather than choosing only the favorable slice.

Correlated predictors can substitute for one another. Compare information groups,
group ablations or a justified conditional permutation procedure. Use a dependence-
aware permutation scheme with an explicit null; unrestricted row shuffling can
create impossible feature combinations or destroy the time structure. Permutation
importance is a model-reliance diagnostic, not automatically a significance test.
Random-feature controls can reveal problems but cannot certify the whole pipeline.

SHAP describes a model relative to a specified background distribution. It does
not establish causality, independent alpha or out-of-sample profitability. Explain
the background, correlated-feature assumptions and evaluation period when relevant.
Never choose features on the final holdout based on a SHAP plot.

For HMMs, infer the deployed state with data available at that time, e.g.
P(state_t | observations up to t), using parameters fitted on prior training.
Full-sequence Viterbi and smoothed probabilities use later emissions. Retrospective
state labels are descriptive unless re-created online. State names/order can
change on refit; define alignment and fallback behavior without looking ahead.

## 5. Trial selection and economic evaluation

Record hypothesis, feature subsets, parameter sets, labels/horizons, split/window
choices, cost assumptions, seeds and revisions that influenced selection. A trial
ledger must include failures and human/AI-driven changes, not only finalists.
Declare a small trial budget before running; a sensitivity sweep consumes trials.

Select corrections by the claim:

- FDR controls a family-level discovery error under its dependence assumptions;
  it is not the probability that a particular strategy is profitable.
- Deflated Sharpe Ratio addresses selection inflation and non-normality under
  its inputs/assumptions. Estimate or disclose uncertainty about independent trials
  and return moments; it does not cure leakage, dependence or structural breaks.
- Reality Check/SPA compare a recorded candidate family with a declared benchmark
  using aligned loss/performance series and appropriate bootstrap assumptions.
  Missing search history prevents a claim to correct the complete search.

Do not apply all corrections mechanically. Keep the untouched/future evaluation
even when a correction is used. Label incomplete trial history as a limitation.

Hold universe, rebalance dates, fills, costs, position limits, cash treatment and
risk budget comparable. Report net performance, turnover, exposure, drawdown,
capacity assumptions and instability. Use an exposure/risk-matched comparator for
filters. Forecast loss, AUC, calibration, rank IC and NDCG diagnose different things;
none alone is the portfolio adoption objective. In a classifier, account for
conditional win/loss sizes and costs; a 0.5 probability threshold is not universal.

If combining with an existing portfolio, assess marginal net contribution and
diversification. Fit blend weights and risk parameters within training. Maintain
paired return comparisons and stress costs/delay under predeclared scenarios.

## 6. Reporting boundaries

List the primary comparison before secondary slices. Distinguish a robust average
from a result driven by one date, asset, sector or regime. Report parameter-neighbor
sensitivity without selecting a new best point on the test set. Freeze alternatives
before final measurement and include missing observations/folds.

Label evidence as design_only, exploratory, development_oos, untouched_oos,
paper_forward, or live. A simulated OOS backtest is still simulated. Output all
unmeasured values as null. Cite data/code provenance for measured results. A
planned protocol, a schema check or a review verdict is not empirical validation.
