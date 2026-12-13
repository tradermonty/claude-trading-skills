# Selection workflow

Use this guide to make choices, not to run every method. The recommendation is a
testable first choice under assumptions; empirical comparison determines whether
it adds value. Statistics and ML are overlapping toolsets.

## A. Identify the real question

| User's words | Reframe before selecting methods |
| --- | --- |
| Find an edge in these data | Which economically plausible association, horizon, eligible opportunity set, comparator, and exploration budget? |
| Which features matter? | Marginal association, incremental prediction, explanation of a fitted model, or net value when acted upon? |
| Predict the winners | Rank which assets on the same date, predict an absolute return, or choose whether to enter? |
| Increase win rate | Does the improvement survive changes in payoff sizes, skipped opportunities, costs and exposure? |
| Find the best exit | Time to a specified event, expected continuation return, or the outcome of a complete exit policy? |
| This backtest improved | Was the change predeclared? Which dates and trial histories were used? Do dated return paths exist? |
| Find the causal factor | What intervention, comparison and identification assumptions separate it from confounding? |

For a purely descriptive question, avoid automatically creating a prediction
model. A sensible response may be a conditional return table plus uncertainty.

## B. Choose the observation and target

| Observation | Useful target | Specific checks |
| --- | --- | --- |
| One asset per decision date | Executable forward return, risk or event probability | Autocorrelation, label overlap, few regimes |
| Many assets per date | Within-date rank or benchmark-relative return | Date groups, common shocks, historical membership, repeated assets |
| News/earnings event | Return after a known event/decision clock | Publication time, same-day event clusters, repeated firms, comparator selection |
| Executed trades | Return/duration conditional on the original entry policy | Selection bias; omitted/rejected opportunities; multiple overlapping trades |
| Portfolio date | Net return, paired difference, residual exposure | Cash and costs, matched dates, capital constraints, common factors |

Match the target to the actual action. For a top-k portfolio, rank IC and NDCG
are diagnostic objectives; the top-k portfolio's net outcome is a separate test.
For classification, specify the event, horizon, payoffs and probability calibration.
For loss management, a return quantile or downside metric may fit better than
mean return. Distinguish predicted quantile from a guaranteed loss bound.

## C. Apply feasibility gates before preference

1. **Information gate:** Can each input have been known by the historical decision?
   Missing as-of data blocks a historical claim, not a discussion of the method.
2. **Target gate:** Are entry, label end, benchmark and overlapping opportunities
   defined? If not, define them before choosing an estimator.
3. **Dependence gate:** Is the evaluation unit appropriate for common shocks,
   serial dependence, repeated entities and the intended future population?
4. **Precision gate:** Is the uncertainty likely to resolve a useful effect? Use
   effect size, variance, independent clusters, learning curves and sensitivity.
   Do not prescribe an arbitrary samples-per-feature or minimum-trades theorem.
5. **Implementation gate:** Is there an executable policy and adequate data? A
   ranking model without point-in-time fundamentals or a fill rule is a plan.

Report an unmet gate explicitly. Do not label an unavailable method best or
silently replace unavailable inputs with an economically different proxy.

## D. Build a bounded progression

Start with a simple baseline preserving the current opportunity set and rules.
Use the next model only for an explicit unresolved problem:

| Unresolved issue | Candidate extension | Evidence needed to keep it |
| --- | --- | --- |
| Many correlated predictors | Ridge/Elastic Net; grouping/ablation | Incremental OOS benefit and stability of the information group |
| Smooth curvature | Predeclared transformation, spline/GAM | Stable shape and benefit outside fitting data |
| Small number of interactions | Specified interaction or shallow tree | Conditional effect in unseen periods, bounded search |
| Complex tabular interactions | Constrained boosted trees | Improvement over the simple model after tuning and transaction costs |
| Probability used for entry | Regularized classifier plus calibration | Calibration and economically useful thresholds fitted within development |
| Heterogeneity across market states | Observable rule-based regimes first | Improvement beyond simple exposure reduction and stable deployment clock |
| Sparse subgroups | Partial pooling with defensible priors, or collect data | Prior sensitivity and honest uncertainty; no manufactured independent events |

Weak marginal correlation is not a veto on a justified interaction. Conversely,
model capacity is not evidence that an interaction exists. Retain only the small
set of extensions tied to the hypothesis; log every attempted variant.

## E. Put complementary methods in their roles

A useful sequence is: descriptive diagnostic -> baseline -> optional challenger
-> held-out incremental-value check -> executable portfolio evaluation. Wrap the
entire selection procedure in chronological validation. An uncertainty estimator
or multiple-testing correction supports a claim about a result; it does not
replace the predictive model, fix leakage, or create a trading policy.

For each chosen method record `question`, `role`, `input`, `assumptions`, `output`,
`next_decision` and `limitation`. Include one rejected alternative, why it is not
justified now and the evidence that would change the choice.

## F. Choose a decision with a useful next experiment

Return one of these with a reason:

- `advance`: run a defined next experiment; never imply live authorization.
- `simplify`: the cheaper/simpler method answers the question adequately.
- `collect_data`: a named dependency or precision limitation blocks a conclusion.
- `park`: a plausible idea has low research priority under current resources.
- `reject_claim`: evidence contradicts the specific claim under the tested scope.
- `inconclusive`: available evidence does not distinguish the relevant alternatives.

Name a primary metric and a meaningful effect before analysis. A failure to reject
zero is not an equivalence finding. To argue practical equivalence, define the
equivalence range and show appropriate uncertainty fits within it.
