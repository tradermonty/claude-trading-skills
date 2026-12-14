# Method cards

Use these cards as conditional choices, not a leaderboard. Select the smallest set that answers the research question. The proposed combinations and trading safeguards are research-design guidance; the linked sources explain methods and assumptions, not profitability of a proposed strategy. No card runs computations.

## Contents

- Association and edge discovery: M01–M03
- Feature reduction and prediction: M04–M08
- Incremental contribution and explanation: M09–M10
- Conditional market behavior: M11
- Uncertainty and selection: M12–M15
- Specialized targets and deferred methods: M16–M20

All learned transformations, feature selection, thresholds, calibration, model selection and state definitions belong inside the training process. Choose chronological, dependency-aware validation before fitting. A model explanation is not causal identification; a predictive score is not portfolio profit. Do not infer sample sufficiency from a universal row-count threshold.

## Association and edge discovery

### M01 — Quantile sorts and cross-sectional rank IC

- **Question:** Does a known-at-decision feature order subsequent outcomes within the same selection date?
- **Conditions:** Define the eligible historical universe, executable forward return, horizon, ties, missing values and date weights. Compute Spearman rank IC within dates; use time-series uncertainty for the resulting IC series. Define quantile boundaries without future outcomes.
- **Comparator:** Existing ranking, an economically simple score, or a prespecified random/uniform eligible portfolio.
- **Output:** Quantile outcomes and counts, monotonicity, date-level IC distribution, turnover and period stability. A top-minus-bottom diagnostic need not imply permission for short trades.
- **Stop/misuse:** Do not pool all asset-date rows into an independent correlation test; overlap, sector composition and market exposure can explain the result. Positive IC need not improve a top-10 portfolio after costs.
- **Next:** M03 for conditional associations; M05/M08 for combining signals; M12 for uncertainty; executable portfolio comparison.
- **Primary source:** [SciPy: Spearman correlation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.spearmanr.html). The within-date trading application is this skill's proposed design.

### M02 — Event study and matched descriptive comparisons

- **Question:** What happens after a timestamped event or a prespecified reaction to it, relative to a benchmark?
- **Conditions:** Preserve event publication/availability time; distinguish estimation, reaction and tradable outcome windows. Fit expected-return models using available prior data. Specify event selection and comparison groups before outcomes; account for calendar and issuer clustering.
- **Comparator:** Market/sector-adjusted outcomes and comparable events selected using pre-event covariates.
- **Output:** Event counts, conditional abnormal returns, dispersion and uncertainty by a limited set of prespecified horizons.
- **Stop/misuse:** An end-of-day reaction cannot support an earlier fill. Restated news, overlapping events and outcome-based event definitions invalidate inference. Matching alone does not establish a causal effect.
- **Next:** M03 for controls, M06 for a trade/pass probability, M12 for dependency-aware intervals. Defer modeling when independent events are too sparse for useful precision.
- **Primary source:** [MacKinlay (1997), Event Studies in Economics and Finance](https://www.jstor.org/stable/2729691).

### M03 — Regression, HAC and panel-aware inference

- **Question:** Is the association incremental to specified controls, and how uncertain is the estimated effect?
- **Conditions:** Separate explanatory estimation from prediction. State the functional form, controls, unit and target. Use HAC for appropriate serially dependent time-series statistics or cluster/panel covariance for the actual dependence structure; specify lags/clusters and finite-sample limitations.
- **Comparator:** Intercept-only, existing factors or the same model without the proposed feature.
- **Output:** Effect size, units, uncertainty, residual diagnostics and stability; distinguish conditional association from causal effect.
- **Stop/misuse:** Ordinary independent-error t-tests on overlapping stock-date observations can overstate precision. Robust covariance does not fix omitted variables, lookahead, few clusters or an incorrect causal design. Do not report naive post-selection p-values as confirmatory.
- **Next:** M05 for regularized prediction, M09 for incremental utility, M12/M13 for uncertainty and multiplicity.
- **Primary sources:** [statsmodels: HAC covariance](https://www.statsmodels.org/stable/generated/statsmodels.stats.sandwich_covariance.cov_hac.html); [two-group cluster covariance](https://www.statsmodels.org/stable/generated/statsmodels.stats.sandwich_covariance.cov_cluster_2groups.html).

## Feature reduction and prediction

### M04 — Redundancy checks and mutual information

- **Question:** Which features repeat the same information, and are there candidate nonlinear dependencies worth investigating?
- **Conditions:** Examine feature provenance, rank/linear correlations, missingness and economically related groups. Estimate mutual information with appropriate continuous/discrete treatment and sensitivity checks; perform outcome-informed selection only inside training.
- **Comparator:** One representative per related feature family and simple linear/rank association.
- **Output:** Feature groups, retained representatives and explicitly exploratory nonlinear candidates.
- **Stop/misuse:** Mutual information estimates are not significance tests, do not give an effect direction, and are not incremental value conditional on other features. Redundant predictors can exchange apparent importance. PCA preserves variance, not necessarily predictive information.
- **Next:** M05 for correlated predictors; M07/M08 for a justified nonlinear challenger; M09 for group-level incremental contribution.
- **Primary source:** [scikit-learn: mutual_info_regression](https://scikit-learn.org/stable/modules/generated/sklearn.feature_selection.mutual_info_regression.html).

### M05 — Ridge, Lasso and Elastic Net

- **Question:** Can several features improve a continuous forecast or ranking while limiting coefficient complexity?
- **Conditions:** Use a defined executable target and a time-aware pipeline. Fit scaling and choose penalties inside training. Consider Ridge for distributed correlated signals, Lasso for a defensible sparse hypothesis, or Elastic Net when sparsity and correlated groups both matter.
- **Comparator:** Historical mean, a simple score, and an unregularized small model where estimable.
- **Output:** Outer-period predictions, incremental score/portfolio performance and coefficient stability across refits.
- **Stop/misuse:** Nonzero coefficients are not independent discoveries. Lasso may select unstable representatives of correlated features. Regularization does not cure data leakage or justify ordinary post-selection significance tests.
- **Next:** M09 for ablations; M07/M08 only when a nonlinear hypothesis warrants extra flexibility; M12 for paired performance differences.
- **Primary source:** [scikit-learn: linear models and regularization](https://scikit-learn.org/stable/modules/linear_model.html).

### M06 — Logistic regression and probability calibration

- **Question:** Can the probability of a precisely defined event improve trade/pass or risk decisions?
- **Conditions:** Define the event, horizon, base rate and asymmetric consequences. Use regularization where appropriate. Estimate calibration on separate chronological training subdivisions; supply a time-aware splitter rather than a library's default non-chronological K-fold.
- **Comparator:** Constant event probability and the current trade/pass rule.
- **Output:** Held-out probabilities, log loss/Brier score, calibration and decision utility at a training-selected threshold; include profit and loss magnitudes when mapping probability to money.
- **Stop/misuse:** Higher accuracy, AUC or win probability does not imply higher expected profit. A calibrated event probability is not a return forecast; a 0.5 threshold is not automatically appropriate.
- **Next:** M07/M08 for justified nonlinearities, M09 for incremental value, executable cost-aware decision evaluation.
- **Primary sources:** [scikit-learn: LogisticRegression](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.LogisticRegression.html); [probability calibration](https://scikit-learn.org/stable/modules/calibration.html).

### M07 — GAM or a shallow decision tree

- **Question:** Is a low-complexity nonlinear response or a small interaction useful beyond a linear baseline?
- **Conditions:** Choose GAM smooth terms for a smooth-effect hypothesis, or a shallow tree for a limited interaction/rule hypothesis. Select smoothness, depth, leaf support and pruning inside training. State extrapolation limits.
- **Comparator:** M05 or M06 with prespecified simple transformations.
- **Output:** Unseen-period improvement plus a response curve or compact rule, with support counts and stability.
- **Stop/misuse:** Attractive in-sample curves and thresholds are not evidence. Thinly supported leaves and repeatedly chosen breakpoints invite overfitting; GAM term p-values after adaptive fitting need additional care.
- **Next:** M09 for ablation; M08 only if the remaining interaction hypothesis justifies it; M12 for paired uncertainty.
- **Primary sources:** [pyGAM documentation](https://pygam.readthedocs.io/en/latest/); [scikit-learn: decision trees](https://scikit-learn.org/stable/modules/tree.html).

### M08 — Tree ensembles and learning to rank

- **Question:** Do nonlinear interactions in tabular features improve prediction or within-date selection?
- **Conditions:** Choose one bounded challenger family, such as boosting or random forests. Keep tuning, early stopping and target transformations inside training. For ranking, preserve selection-date query groups and define relevance labels without leaking future information into inputs.
- **Comparator:** M05/M06 and the current ranking or trading rule.
- **Output:** Chronological out-of-sample predictions, rank/probability/regression metrics suited to the target, then the same feasible portfolio comparison.
- **Stop/misuse:** Tree impurity importance is not evidence of useful features. Large row counts may represent few market episodes. A better ranking loss or NDCG does not guarantee better net returns. Do not choose a model from its best seed.
- **Next:** M09/M10 for diagnosis, M12 for uncertainty, M13–M15 when the search design warrants them.
- **Primary sources:** [LightGBM objectives and parameters](https://lightgbm.readthedocs.io/en/stable/Parameters.html); [scikit-learn: ensemble methods](https://scikit-learn.org/stable/modules/ensemble.html).

## Incremental contribution and explanation

### M09 — Grouped/conditional permutation and refitted ablation

- **Question:** Does an information family improve the fitted model or the whole refitted strategy beyond alternatives?
- **Conditions:** Evaluate useful models on unseen periods. Group related predictors; design permutations to preserve relevant calendar/sector/dependence constraints. Conditional permutation needs a defensible conditional sampling scheme. For ablation, refit the reduced pipeline inside the same training windows.
- **Comparator:** Original model/pipeline on identical observations, and a prespecified negative-control feature or group where useful.
- **Output:** Paired changes in predictive metrics and portfolio utility, with time/seed stability. Distinguish fixed-model reliance from the value of refitting without the feature.
- **Stop/misuse:** Naive shuffling can create implausible data. Low individual importance under correlation does not prove a group useless; conditional importance is model/sampler-dependent. Do not select features repeatedly against the final holdout.
- **Next:** M04 to consolidate redundant groups; M10 for local explanation; M12 for paired uncertainty.
- **Primary sources:** [scikit-learn: permutation importance](https://scikit-learn.org/stable/modules/permutation_importance); [Strobl et al. (2008): conditional variable importance](https://link.springer.com/article/10.1186/1471-2105-9-307).

### M10 — SHAP and model explanation

- **Question:** Which inputs account for a fitted model's predictions under the chosen explanation convention?
- **Conditions:** First establish relevant unseen-period predictive performance. State background/reference data, feature-dependence treatment and the observations explained; use only permitted historical data for backgrounds when evaluating past decisions.
- **Comparator:** Simple coefficients/curves, grouped ablation and direct prediction changes.
- **Output:** Local/global attribution patterns and diagnostic hypotheses to test separately.
- **Stop/misuse:** Attribution is neither a causal effect nor proof of a tradable edge. Correlated features can redistribute credit. Large SHAP values do not establish incremental utility, statistical significance or future stability.
- **Next:** M09 to test incremental contribution, M03 for a specified association, M18 only for a real causal question with identification assumptions.
- **Primary source:** [SHAP: interpreting predictive models and causal insights](https://shap.readthedocs.io/en/latest/example_notebooks/overviews/Be%20careful%20when%20interpreting%20predictive%20models%20in%20search%20of%20causal%20insights.html).

## Conditional market behavior

### M11 — Observable regimes, clustering and HMM

- **Question:** Does a relationship or risk profile differ across identifiable market conditions?
- **Conditions:** Begin with a small, prespecified observable regime rule. If clustering/HMM adds a clear benefit, fit transforms, state count and parameters within past training data. For decisions at t, use filtering based on observations available through t; preserve interpretable state mapping across refits.
- **Comparator:** No regime filter and a simple contemporaneously observable trend/volatility partition.
- **Output:** State probabilities/descriptors, occupancy and transition stability, then conditional out-of-sample incremental utility.
- **Stop/misuse:** Full-history smoothing or decoding can use future observations. Attractive ex-post bull/bear labels are not a live indicator. Rare states, unstable labels and a filter that merely reduces exposure require scrutiny; compare at similar risk/exposure.
- **Next:** M03/M07 for interactions, M06 for decision filters, M12 for uncertainty, cost-aware portfolio ablation.
- **Primary sources:** [hmmlearn API: smoothing uses all emissions](https://hmmlearn.readthedocs.io/en/stable/api.html); [scikit-learn: clustering](https://scikit-learn.org/stable/modules/clustering.html).

## Uncertainty and selection

### M12 — Block bootstrap and paired resampling

- **Question:** How uncertain is a statistic or the improvement over a baseline under an explicit dependence model?
- **Conditions:** Define the sampling unit and dependence horizon. Resample contiguous date blocks and preserve the same-day cross-section or the whole portfolio vector when appropriate. Resample candidate/baseline together; justify block length and examine reasonable sensitivity. State stationarity limits.
- **Comparator:** Point estimate and a dependence-appropriate analytical interval where available.
- **Output:** Interval/distribution for a prespecified statistic or paired difference, with resampling assumptions and block sensitivity.
- **Stop/misuse:** Independent trade/row resampling can erase serial dependence and common shocks. Resampling does not create new regimes. Bootstrapping the chosen winner alone does not include selection uncertainty; distinguish a fixed-strategy interval from evaluation of the research procedure.
- **Next:** M13–M15 for the specific multiplicity question, or future-paper evaluation when history cannot resolve uncertainty.
- **Primary source:** [arch: time-series bootstraps](https://arch.readthedocs.io/en/latest/bootstrap/timeseries-bootstraps.html).

### M13 — False discovery rate control

- **Question:** Among a defined family of discoveries, can the expected false-discovery proportion be controlled?
- **Conditions:** Supply valid individual p-values and a recorded hypothesis family. Use Benjamini–Hochberg only with its independence/appropriate positive-dependence conditions; consider Benjamini–Yekutieli under more general dependence, recognizing conservatism. Account for adaptive selection before claiming confirmatory control.
- **Comparator:** Raw effect sizes and p-values; a smaller prespecified confirmatory family.
- **Output:** Adjusted p-values/rejection set and the assumptions under which the stated control applies.
- **Stop/misuse:** An adjusted p-value is not the probability that a specific signal is false. FDR does not repair invalid base tests, hidden searches, leakage or absent economic materiality.
- **Next:** M09 for incremental practical value, M12 for effect uncertainty and untouched-period confirmation.
- **Primary source:** [statsmodels: fdrcorrection, BH and BY](https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.fdrcorrection.html).

### M14 — Deflated Sharpe Ratio

- **Question:** How does a selected Sharpe estimate compare with a selection-adjusted reference under the DSR assumptions?
- **Conditions:** Retain the trial ledger, return sample, sample size and relevant moments; explain how trial dependence/effective independent trials and Sharpe dispersion are estimated. Keep return frequency and Sharpe units consistent; inspect time dependence separately.
- **Comparator:** Unadjusted Sharpe plus the selected strategy's untouched-period, feasible-return performance.
- **Output:** Conditional DSR diagnostic and sensitivity to uncertain search/dependence inputs.
- **Stop/misuse:** Do not apply a guessed trial count as a certification. DSR is not the unconditional probability that an edge exists and does not eliminate leakage, nonstationarity, serial-dependence issues or unrecorded research choices.
- **Next:** M12 for dependence-aware effect uncertainty, M15 for a recorded comparative-loss question, and genuinely new observations.
- **Primary source:** [Bailey and López de Prado (2014): The Deflated Sharpe Ratio](https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf).

### M15 — Superior Predictive Ability test and related model comparisons

- **Question:** Does any member of a specified candidate set improve expected loss over a benchmark?
- **Conditions:** Align feasible benchmark/candidate loss series on the same observations; declare loss and candidate family. Assess the stationary/weak-dependence and bootstrap assumptions, block choice and studentization. Preserve cross-model dependence when resampling.
- **Comparator:** The prespecified benchmark and raw paired loss differences.
- **Output:** A test of the benchmark-versus-family null under stated assumptions, plus effect sizes and sensitivity.
- **Stop/misuse:** Rejection does not identify every superior model or prove the chosen winner will profit. Candidate-dependent missing observations, hidden adaptive searches and structural breaks limit the interpretation. A loss metric must represent the actual decision objective.
- **Next:** Separate winner selection/confirmation, M12 for a prespecified paired difference and prospective validation.
- **Primary sources:** [Hansen (2005): A Test for Superior Predictive Ability](https://www.tandfonline.com/doi/abs/10.1198/073500105000000063); [arch SPA implementation](https://arch.readthedocs.io/en/latest/multiple-comparison/generated/arch.bootstrap.SPA.html).

## Specialized targets and deferred methods

### M16 — Quantile regression

- **Question:** Do predictors help estimate a conditional downside/median/upside quantile rather than the conditional mean?
- **Conditions:** Choose quantiles from the decision need before results. Ensure relevant tail support and fit inside training; evaluate pinball loss, realized coverage and conditional stability across unseen periods.
- **Comparator:** Historical/unconditional quantile and a simple volatility-scaled risk rule.
- **Output:** Conditional quantile forecasts and calibration diagnostics; a separately tested mapping to sizing or eligibility.
- **Stop/misuse:** A conditional quantile is neither a guaranteed loss bound nor automatically a valid drawdown forecast. Sparse tails and quantile crossing need explicit handling. Do not tune quantiles to maximize the final backtest.
- **Next:** M07/M08 for justified nonlinear quantiles, M12 for uncertainty and portfolio-risk comparison.
- **Primary source:** [scikit-learn: QuantileRegressor](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.QuantileRegressor.html).

### M17 — Survival and competing-risk analysis

- **Question:** How long until a defined event, accounting for observations that end before it occurs?
- **Conditions:** Define origin, target event, censoring and competing events, and make the censoring assumptions explicit. For target/stop questions, treat competing outcomes appropriately; restrict time-varying covariates to information available at each time.
- **Comparator:** Fixed holding periods and simple unconditional survival/event-rate summaries.
- **Output:** Survival/hazard or cumulative-incidence estimates with appropriate time-dependent calibration and uncertainty; then a separate exit-policy simulation.
- **Stop/misuse:** Treating a stop loss or an informative strategy exit as ordinary independent censoring can bias results. Knowing event timing does not by itself optimize exits; unavailable intrabar order cannot be inferred from daily bars.
- **Next:** M12 for uncertainty and executable comparisons of exit policies with identical entries/risk budgets.
- **Primary source:** [scikit-survival: introduction and censoring](https://scikit-survival.readthedocs.io/en/stable/user_guide/00-introduction.html).

### M18 — Causal inference, conditionally deferred

- **Question:** What would change under an intervention, rather than what predicts an outcome?
- **Conditions:** Define treatment/intervention, estimand, temporal ordering, overlap and an identification strategy. State confounding assumptions. Use double ML only when its identification and nuisance-model conditions fit; use time/dependence-aware cross-fitting rather than assuming an IID example is suitable.
- **Comparator:** A clear descriptive association and a simpler identified design, if one exists.
- **Output:** An explicitly assumption-dependent causal estimate, diagnostics and sensitivity, or an identification blocker.
- **Stop/misuse:** Do not infer causality from SHAP, matching or forecast accuracy. Double ML does not make unobserved confounding disappear. Do not require causal identification merely to test a predictive trading rule.
- **Next:** M03 for descriptive work when identification is unavailable; specialist causal design before further computation.
- **Primary source:** [EconML: Orthogonal/Double Machine Learning](https://www.pywhy.org/EconML/spec/estimation/dml.html).

### M19 — Neural/deep models, conditionally deferred

- **Question:** Is representation learning for sequences, text or other structured inputs needed beyond simpler features/models?
- **Conditions:** State why the representation is necessary; audit timestamps and pretrained-data provenance, supply a feasible training budget, and compare under the same chronological protocol. Justify data diversity and precision without a universal sample threshold.
- **Comparator:** M05/M08, or fixed prespecified features extracted from the same information set.
- **Output:** Reproducible out-of-sample gains, seed/training sensitivity, compute cost and execution implications.
- **Stop/misuse:** Architecture novelty and parameter count are not evidence. A modern text model may encode knowledge unavailable during a historical test; do not label such extraction point-in-time clean without support. Avoid unbounded architecture/seed search.
- **Next:** M09/M12 and prospective testing if historical contamination cannot be ruled out.
- **Primary source:** [scikit-learn: neural-network models and optimization limitations](https://scikit-learn.org/stable/modules/neural_networks_supervised.html). The historical pretraining audit is a safeguard of this skill, not a guarantee supplied by the library.

### M20 — Reinforcement learning, conditionally deferred

- **Question:** Is the problem genuinely sequential control, with current actions changing later states, constraints or rewards?
- **Conditions:** Define observable state, allowed action, transition model, costs, reward and constraints. Justify simulator fidelity or offline action coverage; preserve historical information limits. Evaluate on separate chronological environments and stress assumptions about fills/impact.
- **Comparator:** Fixed rules or a supervised forecast followed by a deterministic allocation/execution policy.
- **Output:** Policy behavior and robust incremental decision utility under explicit environment assumptions, including failure cases.
- **Stop/misuse:** A historical price-replay simulator does not prove counterfactual execution or impact. A high training reward can exploit the simulator. Do not use RL for an ordinary static prediction question or allow exploratory live orders.
- **Next:** Specialist offline-policy/simulator evaluation; independent forward/paper assessment before any separate live-execution request.
- **Primary source:** [OpenAI Spinning Up: RL concepts, policies and environments](https://spinningup.openai.com/en/latest/spinningup/rl_intro.html).
