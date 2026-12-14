# Worked examples

These are illustrative research designs, not measured results or profitable
recommendations. Preserve the user's existing rules; use provisional assumptions
only where needed. Adjust sample size, costs and windows to actual data.

## A. Rank 52-week-high candidates using growth features

**Request:** "I select ten stocks near their 52-week highs and hold for three
months. Could EPS growth, relative strength and volatility improve selection?"

**Question:** On each actual selection date, does adding an information group
improve the fixed-horizon outcome and the net ten-stock portfolio versus the
current method? The action is cross-sectional ranking, not predicting every
stock's next daily price.

**Data:** Historical eligible assets, completed price/volume data and fundamentals
available by that date. Current membership and latest restated fundamentals are
not sufficient substitutes. Count distinct selection dates and overlapping labels
as well as stock rows. Sparse quarterly dates do not become thousands of
independent experiments by expanding the daily data frame.

**First sequence:**

1. Within development periods, compare same-date feature quantiles and rank IC
   against forward benchmark-relative returns. Examine date-to-date stability.
   Treat high-minus-low as a diagnostic, not an implemented short portfolio.
2. Keep the incumbent selection and a simple prespecified momentum score as
   controls. If the incumbent is random selection, use a fixed collection of
   seeds and its distribution; never pick the most favorable seed as baseline.
3. Group redundant momentum features. Fit a standardized Ridge or Elastic Net
   baseline only within training, testing an incremental feature-group ablation.
4. If a specific nonlinear/interaction hypothesis remains, compare one constrained
   boosted-tree challenger. A ranking objective can group assets by selection
   date; it still requires chronological evaluation and suitable label encoding.
5. Replay the same ten-stock, same-date, same-cash-budget strategy with identical
   entry/exit, costs and constraints. Report concentration, turnover and exposure.

**Validation:** Use date-grouped chronological folds with matured-label exclusions
near boundaries. Fit data transforms, model choice and thresholds in inner
training. Assess paired portfolio differences and serial dependence. Leave a
final period untouched. Set a practical improvement threshold from the expected
implementation/cost burden before measuring results.

**Not chosen initially:** A Transformer; the unresolved problem is whether the
new information group contributes at all. Weak marginal IC does not forbid one
predeclared conditional interaction experiment, but it does not justify broad
interaction mining.

**Possible outcome:** collect_data if as-of financial history is absent; simplify
if a fixed score is sufficient; advance if the locked next experiment is feasible.
None of these statuses claims the new features will work.

## B. Bad news with limited downside reaction

**Request:** "Can we buy stocks that stop falling despite bad news?"

**Question:** After a precisely timed negative-news event and a specified initial
price-response window, is subsequent executable performance better than a
predeclared comparable event group? This is initially a predictive association.

**First sequence:**

1. Define bad news using contemporaneous facts or a frozen classification protocol.
   Define the event clock and what price reaction is observable at the decision.
   If using the event day's closing response, place the earliest assumed entry
   at the next feasible session, not before the response was known.
2. Run an event study for one primary horizon, with an event-class/sector/size/
   prior-risk comparator chosen without looking at future outcomes. Report
   distributions and uncertainty, not just mean winning trades.
3. Check event/date clusters and repeated firms. Avoid pretending many stocks
   around one market shock are independent confirmations. A matched comparator
   helps describe conditional differences; it does not establish causality.
4. If heterogeneous relationships matter and sufficient distinct events exist,
   compare a regularized return model or calibrated logistic model with the
   simple rule. Keep one justified interaction, such as prior strength × response.
5. Replay executable portfolio rules with overlapping trades, liquidity and gaps.
   Compare net value, missed opportunities, and the lower tail.

**Not chosen initially:** A sentiment model trained on current retrospective
summaries or labels containing the later rally. If using modern LLM extraction,
provide only as-of text, document contamination risk and prioritize forward tests.

**Possible blocker:** Without timestamped event history and all eligible events,
an impressive anecdote set cannot estimate the strategy's overall hit rate.

## C. A small trade log and many proposed features

**Request:** "I have 85 trades and want to feed 70 features into XGBoost to avoid
losses." These numbers describe this example, not a minimum-size rule.

**Question:** Can information observable at entry improve decisions within the
original opportunity set? A trade-only log identifies outcomes conditional on
the existing entry policy. Obtain rejected opportunities before claiming a better
general entry filter or expanding the candidate universe.

First audit dates, shared market episodes, label overlap and feature timing. Use
simple conditional summaries and uncertainty. Inspect whether adding one justified
feature to a regularized logistic/return baseline is identifiable. High variance,
few independent periods and class imbalance can make conclusions unresolved.
Do not optimize dozens of cutoffs or select SHAP features across all 85 trades.
Depending on precision, recommend collecting independent opportunities or a frozen
forward shadow test. Do not claim "85 means ML is impossible" as a theorem.

If classification is warranted, probability alone is insufficient: account for
average win/loss magnitudes conditional on inputs, costs and calibration. Compare
against the unchanged original strategy and an exposure-matched alternative.

## D. A regime filter improves Sharpe

**Request:** "I fit a three-state HMM on all ten years. Avoiding one state doubled
Sharpe. Is that a useful filter?"

**Question:** Does an online, deployable state rule improve the strategy compared
with the incumbent and a simple observable risk/exposure rule?

Inspect model-fit dates and how state probabilities were computed. Whole-sample
parameters and smoothed/full-sequence state assignments can use future information.
Rebuild state estimates inside chronological training and use filtered probabilities
at each decision. Define state alignment on refits, turnover and missing-state
fallbacks. Compare against a prespecified volatility/trend rule and a risk-matched
cash allocation. Treat the reported doubling as a development observation until
the deployable procedure has been measured out of sample.

The requested method may remain a useful challenger. The repair is temporal
reconstruction and a fair baseline, not a claim that HMMs can never help.
