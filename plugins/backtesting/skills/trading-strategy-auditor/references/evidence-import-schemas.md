# Evidence Import Schemas

## Available in this version

- Fills CSV, episodes CSV and distributions CSV: see [daily-series-schema.md](daily-series-schema.md).

## JSON evidence imports

Each file is hash-checked, parsed with a strict JSON loader and bound to the run. It must carry `schema`, `schema_version`, and a `run_id` and `strategy_version` equal to the manifest's. Numbers must be finite, not booleans, and integers stay below 10**12. Perturbation evidence is also rejected when a measured difference exceeds its own tolerance while no change is counted, when an input is both perturbed and untested, or when the comparison window lies entirely outside the claim period. A file that fails any rule is quarantined, its artifact lists the reason, and the probe stays `NOT_TESTED` with an INSUFFICIENT_EVIDENCE blocker.

| Schema | Purpose and main fields |
|---|---|
| `strategy_trial_ledger` 1.0 | A6. `history_completeness` (`complete`, `partial`, `unknown`), `selection_rule`, `sharpe_unit`, `effective_trials`, `trials[]` (counts only; `params` are never echoed), `holdout` (`access_count`, `reused`). Unknown trial counts stay unknown |
| `strategy_perturbation_evidence` 1.0 | A2. `execution.kind` (`same_code_replay`, `independent_implementation`), `cutoff_date`, `comparison_window`, `execution_lag_sessions`, `perturbed_inputs`, `untested_inputs`, `result` (counts of changed decisions, weights and NAV), `tolerance` |
| `strategy_replay_evidence` 1.0 | A1. `replay_kind`, `code_ref`, `replayed_series_id`. The auditor recomputes divergence itself from the replayed series |
| `strategy_sensitivity_evidence` 1.0 | A7. `primary_metric`, `comparator_series_id`, `base_improvement`, `variants[]` (`start_date`, `rebalance_month`, `adjacent_parameter`, `execution_delay`, `ablation`), `predeclared_grid` |

A same-code replay divergence is INVALID_BACKTEST. An independent implementation that disagrees is INSUFFICIENT_EVIDENCE, never INVALID, because either implementation may be wrong.
