# Manifest Schema: `trading_strategy_audit_manifest` 1.0

The manifest is UTF-8 JSON (a BOM is tolerated). Duplicate keys, `NaN`, `Infinity`, numbers outside the float range and files over 16 MiB make the manifest unusable (exit code 2). Unknown top-level keys are listed as notes, not errors. A wrong `schema` or `schema_version` is fatal; every other problem becomes a `manifest_invalid` blocker, the report is still written, and all checks stay `NOT_TESTED`.

## Top level

| Field | Rule |
|---|---|
| `schema`, `schema_version` | `trading_strategy_audit_manifest`, `1.0` |
| `run_id` | `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$`. Display only, never a filename |
| `requested_mode` | `quick_review`, `standard_audit` or `full_audit` |
| `as_of` | `YYYY-MM-DD`, the evidence cut-off. Series rows, fills, distributions and episodes after it are never used. `claim.period.end` after `as_of` is an input inconsistency: blocking reason `as_of_before_period_end`, INSUFFICIENT_EVIDENCE |
| `claim` | object, below |
| `calendar` | `{"kind": "weekdays", "holidays": [date]}`, `{"kind": "all_days"}` or `{"kind": "sessions_artifact", "artifact_id": id}` (CSV with header `date`). Optional `explained_gaps: [{date, reason}]`. Null or missing calendar leaves gap and coverage probes `NOT_TESTED` |
| `artifacts` | array of evidence files |
| `series` | array of daily series |
| `stress_windows` | `[{id, label, start, end}]`, non-overlapping |
| `leave_one_out` | optional list of `calendar_year`, `stress_window`, `top_episodes` in any combination. Repeated names run once. Omitted, null or empty runs none. Other names are invalid |
| `top_episode_k` | integer from 1 to 50, required only for `top_episodes`. Omit it otherwise |
| `trial_history`, `fills`, `episodes`, `distributions` | null or `{"artifact_id": id}` |
| `upstream_evidence` | `[{artifact_id, kind, expected, accepted_gate_flags}]`. `kind` is one of `backtest_expert_assessment`, `manifoldbt_run`, `research_panel_check`, `residual_edge_report`, `edge_strategy_review`, `quant_research_plan`. `expected` pins the producer's identity (`check_hash` or `input_hash` for a panel, `draft_id` and `draft_artifact_id` for a design review). `accepted_gate_flags` counts only when `claim.provenance.accepted_gate_flags.fixed_before_testing` is true. See [upstream-adapters.md](upstream-adapters.md) |
| `full_audit_evidence` | null or an object: `frozen_rules_artifact`, `code_artifact`, `code_ref` (`{repo, commit}`), `environment_artifact`, `data_artifacts`, `seeds`, and the id lists `replay`, `perturbation`, `sensitivity`. An id listed under `replay`, `perturbation` or `sensitivity` must also be an artifact with the matching role. A full audit is reached only when every item is present and bound. See [audit-checklist.md](audit-checklist.md) |
| `objective_comparison` | optional object, below. Omitted or null adds nothing to the report. Any other type is a manifest error and the table is left out |

## Optional A7 sensitivity

For a working example, copy the `assets/examples/standard-hold` folder and save the following as `episodes.csv` beside the copied manifest.

```csv
entry_date,exit_date
2024-04-12,2024-04-19
2024-04-19,2024-04-26
```

Append an artifact to the existing `artifacts` array with ID `periods`, path `episodes.csv`, role `episodes_csv`, scope `{"run_id":"run-unit-001"}` and the file's actual SHA-256 in `sha256`. Match the scope to the manifest’s `run_id` when adapting this example. Add or replace these top-level fields in the copied manifest, keeping both series and their artifacts.

```json
{
  "leave_one_out": ["stress_window", "top_episodes"],
  "stress_windows": [
    {"id": "march", "label": "March stress", "start": "2024-03-04", "end": "2024-03-08"}
  ],
  "episodes": {"artifact_id": "periods"},
  "top_episode_k": 2
}
```

If selecting this window after seeing the results, set `claim.provenance.stress_windows.fixed_before_testing` to `false`. Run the audit on the copy. Of the original 260 returns, 255 remain after removing the March window alone. The higher-contributing April episode ends on April 26. Removing that episode leaves 255 returns, then removing both leaves 250. See the [masking and ranking rules](audit-checklist.md#optional-a7-sensitivity).

## Optional objective comparison

`objective_comparison` is a frozen table, not another A-check. The values below are invented. They are not read from a backtest.

```json
{
  "objective_comparison": {
    "declared_before_results": true,
    "objectives": [
      {"id": "return", "direction": "at_least", "threshold": 0.10, "unit": "ratio"},
      {"id": "drawdown", "direction": "at_most", "threshold": 0.20, "unit": "ratio", "positive_loss": true}
    ],
    "conditions": {
      "period": {"start": "2024-01-02", "end": "2024-12-31"},
      "capital": 100000,
      "calendar": "weekdays",
      "cost_model": "net-1bps-2bps"
    },
    "stress_levels": ["mild", "severe"],
    "scenarios": [
      {
        "id": "balanced",
        "run": "balanced-run",
        "period": {"start": "2024-01-02", "end": "2024-12-31"},
        "as_of": "2025-01-15",
        "capital": 100000,
        "calendar": "weekdays",
        "cost_model": "net-1bps-2bps",
        "units": {"return": "ratio", "drawdown": "ratio"},
        "metrics": {"return": 0.11, "drawdown": 0.15}
      }
    ]
  }
}
```

Each objective needs a unique ID, a unit, a finite numeric threshold and a direction of `at_least`, `at_most`, `above` or `below`. Use `positive_loss: true` for drawdown. Both the threshold and the observation must then be nonnegative. A quoted number, an invalid objective or a truncated list prevents a pass even if every remaining goal is met. Only `declared_before_results: true` permits a prospective pass.

Each scenario needs its own unique `id` and `run`. Match the declared period, positive capital, calendar and cost model. Use YYYY-MM-DD dates with start before end and end on or before the row's `as_of`. The row cannot use evidence dated after the audit cutoff. Names and units are nonblank strings up to 64 characters with no surrounding whitespace. Supply at most 20 objectives and 50 scenarios.

Use `stress_levels` to order up to 20 distinct scenario IDs. The report names the first missing or nonpassing level and retains the individual results. For required stress checks within a scenario, add a nonempty `stress` list of up to 20 entries such as `{"id": "shock", "run": "balanced-shock", "met": true}`. Each needs a distinct ID and run and a boolean outcome. Omit `stress` when no such check is required. See the [verdict rules](audit-checklist.md#optional-objective-comparison).

## `claim`

| Field | Allowed values |
|---|---|
| `strategy` | `{name, version}` |
| `ticket_id` | string matching `^[A-Za-z0-9._:-]{1,128}$` or null |
| `goal` | `return`, `income`, `hedge`, `rebound`, `risk_control`, `diversifier` |
| `claim_scope` | `standalone` or `portfolio` |
| `primary_metric` | `{name, direction}`; name in `cagr`, `total_return`, `annualized_return`, `max_drawdown`, `sharpe`, `mean_excess_return`; direction `higher_is_better` or `lower_is_better` |
| `comparator_series_id` | id of a series with role `benchmark`, `control` or `exposure_matched_control`, or null |
| `benchmark` | string or null |
| `units` | `{"return_unit": "decimal", "currency": "USD"}` |
| `period` | `{start, end}` dates |
| `universe` | `{kind: single_instrument / fixed_list / point_in_time_panel, name, justification}` |
| `trading_clock` | `{timezone, observation_time, decision_time, execution, execution_lag_sessions}`; execution in `next_session_open`, `next_session_close`, `same_session_close`, `other` |
| `costs` | `{basis: "net", description, commission_bps, slippage_bps}` |
| `risk_limits` | `{max_drawdown: decimal in (0,1) or null}` |
| `decision_inputs` | list of strings |
| `has_ml_component`, `selection_adjusted`, `rule_frozen` | booleans |
| `tolerances` | optional numbers: `metric_abs` 0.0005, `ratio_abs` 0.005, `material_abs_pct` 0.01, `material_abs_ratio` 0.10, `material_count_rel` 0.02, `costs_rel` 0.005, `material_costs_rel` 0.05, `single_window_share_max` 0.5 |
| `decision_criteria` | `{min_worthwhile_improvement, confidence_level 0.90/0.95, resamples 500..10000, seed, stop_rules, min_dsr}` |
| `required_checks` | list of `A1`..`A10`; promotes optional probes of those checks to advancement. It cannot demote |
| `reported_metrics` | list of reported figures, below |
| `provenance` | claim field name to `{fixed_before_testing, source_artifact, note}`. Keys must be claim field names (for example `primary_metric`, `tolerances`, `stress_windows`); any other key is a manifest error and is never echoed |

`stop_rules` kinds: `risk_limit_breached` (max drawdown above the limit by more than 1e-12) and `improvement_ruled_out`. `improvement_ruled_out` is met only when the whole paired interval at every block length lies below `min_worthwhile_improvement` and the metric is not `max_drawdown`. It archives only when `stop_rules`, `primary_metric`, `min_worthwhile_improvement` and `comparator_series_id` are all predeclared. The `sensitivity_grid` provenance key marks a predeclared sensitivity grid.

Predeclared versus retrospective: a field is predeclared only when `provenance[field].fixed_before_testing` is true. The auditor cannot verify when it was fixed, so the label says `predeclared (declared only)` or `predeclared (artifact-hashed, timing not verified)`. A retrospective `primary_metric`, `min_worthwhile_improvement` or `comparator_series_id` blocks with HOLD (`criteria_retrospective`). So does any tolerance set looser (larger) than its default unless `provenance.tolerances.fixed_before_testing` is true. The effective tolerances are echoed in the A1 criterion. A stop rule counts as predeclared only when `stop_rules` and its inputs (`risk_limits`) are predeclared.

## `reported_metrics`

```json
{"metric": "max_drawdown", "value": 0.18, "decimals": 2, "source_artifact": "report-1",
 "convention": {"basis": "nav_peak_to_trough", "peak_includes_anchor": true}}
```

Metrics: `cagr`, `total_return`, `annualized_return`, `max_drawdown`, `sharpe`, `trade_count`, `total_costs`. Every convention key is required and only the keys in the table are used; any other key, or a value that is not a short string, number or boolean, is dropped without being echoed (the report shows `convention_fields_dropped`), that metric is `NOT_TESTED` (`convention_mismatch: unknown or invalid convention fields`) and the audit continues; `{}`, null or a missing key is `convention_undeclared`.

| Metric | Required convention |
|---|---|
| `total_return` | `{"basis": "nav_end_over_anchor", "period": "claim_period"}` |
| `cagr` | `{"day_count": "act_365_25", "period": "claim_period"}` |
| `annualized_return` | `{"periods_per_year": 252, "compounding": "geometric"}` (365 for an `all_days` calendar) |
| `sharpe` | `{"periods_per_year": 252, "risk_free": "zero", "stdev": "sample"}` |
| `max_drawdown` | `{"basis": "nav_peak_to_trough", "peak_includes_anchor": true}` |
| `trade_count` | `{"unit": "round_trips"}` or `{"unit": "fills"}` |
| `total_costs` | `{"currency": "USD", "includes": "fees_only"}` |

## `artifacts`

Each entry: `id` (`^[a-z0-9][a-z0-9_-]{0,63}$`, unique), `path` (relative POSIX path, no `..`, no symlink component), `sha256` (64 lowercase hex), `producer`, `producer_version`, `role`, `scope`.

Roles: `series_csv`, `calendar_csv`, `fills_csv`, `episodes_csv`, `distributions_csv`, `trial_ledger`, `upstream_report`, `replay_evidence`, `perturbation_evidence`, `sensitivity_evidence`, `frozen_rules`, `code_snapshot`, `environment_record`, `report_document`, `screenshot`, `research_plan`, `strategy_draft`, `panel_file`, `other`.

`scope` keys (each optional; null means not stated): `run_id`, `strategy_version`, `ticket_id`, `period` (must cover the claim period), `universe`, `units` (`decimal/USD`), `cost_basis`, `benchmark`. A stated key that differs from the claim quarantines the artifact with `scope_mismatch`.

Failure reasons: `path_invalid`, `symlink_rejected`, `not_regular_file`, `too_large`, `unreadable`, `sha256_mismatch`, `scope_mismatch`, `parse_error`, `schema_invalid`, `manifest_invalid`. Any quarantined artifact is an INSUFFICIENT_EVIDENCE blocker; fix the file or remove it from the manifest. A hash establishes identity, not data accuracy.

Artifact status in the report: `verified` (hash-checked, scope-bound and parsed), `hash_checked_unprocessed` (hashed only, a role the audit does not read), `quarantined`. A quarantined upstream file lists its own reasons as untrusted text, capped in length.

## `series`

`id`, `artifact_id`, `role` (`strategy` exactly once; `base_portfolio` and `portfolio_with_candidate` at most once each, `benchmark`, `control`, `exposure_matched_control`, `base_portfolio`, `portfolio_with_candidate`, `replayed_strategy`), `value_column` (`nav` or `net_return`), `currency`, `flow_treatment` (`none` or `returns_are_flow_adjusted`), `basis` (`net`), `total_return` (bool), `initial_capital` and `start_date` (required for `net_return` series), `fitted_with_hindsight`, `match_basis`, `rebalance`, `cost_model`.
