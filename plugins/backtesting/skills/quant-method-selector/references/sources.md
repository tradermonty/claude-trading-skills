# Primary sources and limits

Checked 2026-12-12. Use these sources for their stated methodological scope.
The selection workflow is a research-design synthesis, not a ranking established
by these sources. No source establishes profitability of an untested strategy.
Verify the installed software version and current official API before coding.

| Source | Supports | Does not establish |
| --- | --- | --- |
| [scikit-learn: common pitfalls](https://scikit-learn.org/stable/common_pitfalls.html) | Training-only preprocessing and feature selection; leakage prevention with pipelines | That a pipeline supplies a valid financial time split automatically |
| [scikit-learn: TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html) | Ordered expanding splits; gap measured in samples; groups ignored; spacing assumptions | Complete date-grouped panel or event-overlap handling |
| [scikit-learn: nested versus non-nested cross-validation](https://scikit-learn.org/stable/auto_examples/model_selection/plot_nested_cross_validation_iris.html) | Separating model selection from performance evaluation | A financial time-series split; the example's IID splitting must not be copied into trading without adaptation |
| [scikit-learn: linear models](https://scikit-learn.org/stable/modules/linear_model.html) | Ridge, Lasso, Elastic Net and regularized linear-model behavior | Universal superiority of a particular regularizer |
| [scikit-learn: permutation feature importance](https://scikit-learn.org/stable/modules/permutation_importance.html) | Model-specific reliance, held-out inspection and correlated-feature limitations | Intrinsic causal importance or proof of independent trading value |
| [SHAP: predictive explanations and causal insights](https://shap.readthedocs.io/en/latest/example_notebooks/overviews/Be%20careful%20when%20interpreting%20predictive%20models%20in%20search%20of%20causal%20insights.html) | Why predictive explanations are not causal effects | That an attractive SHAP plot validates a strategy |
| [statsmodels: robust covariance results](https://www.statsmodels.org/stable/generated/statsmodels.regression.linear_model.RegressionResults.get_robustcov_results.html) | HAC, cluster and panel covariance options and their parameters | That one covariance option fits all dependence structures or small samples |
| [hmmlearn: API reference](https://hmmlearn.readthedocs.io/en/stable/api.html) | Full-emission Viterbi and MAP/smoothing definitions | A deployable historical filter using future observations; avoiding such use is a consequence of the documented semantics |
| [LightGBM: LGBMRanker](https://lightgbm.readthedocs.io/en/stable/pythonapi/lightgbm.LGBMRanker.html) and [parameters](https://lightgbm.readthedocs.io/en/stable/Parameters.html) | Group/query ranking interfaces and objective/label requirements | That ranking loss or NDCG equals net portfolio performance |
| [White (2000): A Reality Check for Data Snooping](https://www.ssc.wisc.edu/~bhansen/718/White2000.pdf) | Benchmark-relative candidate-family inference under data snooping | Repair of data leakage, unavailable search history or nonstationarity |
| [Bailey and Lopez de Prado (2014): The Deflated Sharpe Ratio](https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf) | Selection-bias and non-normality adjustments with specified inputs | A universal certificate of genuine alpha or a replacement for future evaluation |
| Lopez de Prado (2018): *Advances in Financial Machine Learning*, Wiley | Purging, embargo, combinatorial purged cross-validation and meta-labeling concepts | That these procedures remove all dependence or validate a strategy |
| [arch: multiple-comparison procedures](https://arch.readthedocs.io/en/latest/multiple-comparison/multiple-comparisons.html) and [SPA](https://arch.readthedocs.io/en/stable/multiple-comparison/generated/arch.bootstrap.SPA.html) | Implemented bootstrap comparison interfaces and assumptions | That unrecorded adaptive research is included in the candidate family |

Method cards provide additional primary links for specialized methods. Treat
blocked/unavailable sources as unverified; do not fabricate quotations or imply
that a tool description validates a financial application. Keep empirical claims
distinct from suggestions and from new hypotheses.
