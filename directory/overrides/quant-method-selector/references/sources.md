# Primary sources and limits

Checked 2026-12-12. Use these sources for their stated methodological scope.
The selection workflow is a research-design synthesis, not a ranking established
by these sources. No source establishes profitability of an untested strategy.
Verify the software version in use and the current official API before coding.

| Source | Supports | Does not establish |
| --- | --- | --- |
| scikit-learn: common pitfalls | Training-only preprocessing and feature selection; leakage prevention with pipelines | That a pipeline supplies a valid financial time split automatically |
| scikit-learn: TimeSeriesSplit | Ordered expanding splits; gap measured in samples; groups ignored; spacing assumptions | Complete date-grouped panel or event-overlap handling |
| scikit-learn: nested versus non-nested cross-validation | Separating model selection from performance evaluation | A financial time-series split; the example's IID splitting must not be copied into trading without adaptation |
| scikit-learn: linear models | Ridge, Lasso, Elastic Net and regularized linear-model behavior | Universal superiority of a particular regularizer |
| scikit-learn: permutation feature importance | Model-specific reliance, held-out inspection and correlated-feature limitations | Intrinsic causal importance or proof of independent trading value |
| SHAP: predictive explanations and causal insights | Why predictive explanations are not causal effects | That an attractive SHAP plot validates a strategy |
| statsmodels: robust covariance results | HAC, cluster and panel covariance options and their parameters | That one covariance option fits all dependence structures or small samples |
| hmmlearn: API reference | Full-emission Viterbi and MAP/smoothing definitions | A deployable historical filter using future observations; avoiding such use is a consequence of the documented semantics |
| LightGBM: LGBMRanker and parameters | Group/query ranking interfaces and objective/label requirements | That ranking loss or NDCG equals net portfolio performance |
| White (2000): A Reality Check for Data Snooping | Benchmark-relative candidate-family inference under data snooping | Repair of data leakage, unavailable search history or nonstationarity |
| Bailey and Lopez de Prado (2014): The Deflated Sharpe Ratio | Selection-bias and non-normality adjustments with specified inputs | A universal certificate of genuine alpha or a replacement for future evaluation |
| Lopez de Prado (2018): *Advances in Financial Machine Learning*, Wiley | Purging, embargo, combinatorial purged cross-validation and meta-labeling concepts | That these procedures remove all dependence or validate a strategy |
| arch: multiple-comparison procedures and SPA | Implemented bootstrap comparison interfaces and assumptions | That unrecorded adaptive research is included in the candidate family |

Method cards name additional primary sources for specialized methods. Treat
blocked/unavailable sources as unverified; do not fabricate quotations or imply
that a tool description validates a financial application. Keep empirical claims
distinct from suggestions and from new hypotheses.
