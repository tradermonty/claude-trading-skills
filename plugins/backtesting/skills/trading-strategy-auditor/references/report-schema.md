# Report Schema: `trading_strategy_audit_report` 1.0

`audit.json` is written with sorted keys, two-space indentation, `allow_nan=False` and floats rounded to ten decimals. It holds no wall-clock field; an optional `--generated-at` value is echoed under `generated_by`. The same manifest and inputs give byte-identical output. `audit.md` and `audit.html` are rendered from the parsed JSON only.

| Key | Content |
|---|---|
| `schema`, `schema_version` | `trading_strategy_audit_report`, `1.0` |
| `run_id` | from the manifest |
| `requested_mode`, `achieved_mode`, `mode_notes` | achieved mode never exceeds the requested mode; `standard_audit` needs a hash- and scope-verified strategy series with no failed probe that covers the claim period. This version never reports `full_audit` |
| `claims` | whitelisted claim echo, `reported_metrics` with origin `reported`, `provenance` and `provenance_labels` |
| `checks` | ten records: `id`, `title`, `applicability`, `applicability_reason`, `status`, `evidence_origin`, `artifact_refs`, `observed`, `criterion`, `severity`, `disposition_floor`, `reason`, `next_action`, `advancement_required`, `notes`, `probes` |
| `disposition` | one of five |
| `blocking_reasons` | every blocker: `code`, `check_id`, `probe_id`, `floor`, `message`, `artifact_id`, `affected` |
| `next_actions` | `[{action, check_id, detail}]` |
| `generated_by` | `{tool, auditor_version}` |
| `manifest` | `{name, sha256}` |
| `manifest_errors`, `manifest_unknown_fields` | validation findings |
| `artifacts` | `id`, `role`, `producer`, `producer_version`, `path`, `sha256_declared`, `sha256_actual`, `status`, `reasons`, optional `scope_mismatch_keys`, optional `unverified_upstream_reasons` |
| `series_validation` | per-series probes and metrics, plus pair `alignment` probes |
| `stop_rules` | each rule with `met`, `predeclared`, `note` |
| `missing_evidence` | one row per NOT_TESTED testability or advancement probe |
| `stopping_guidance` | text when holdout reuse or repeated tuning is found, otherwise null |
| `redactions` | count of redacted substrings |
| `trade_authorization` | always `NOT_AUTHORIZED` |

Status values: `PASS`, `WARN`, `FAIL`, `NOT_TESTED`, and `NOT_APPLICABLE` at check level only.

## Optional A7 sensitivity

Each requested diagnostic adds one `info` probe to A7. Without a request, no diagnostic is added. Read each probe's `observed.full_sample` alongside the matching rows when available.

| Manifest option | Probe | Rows in `observed` |
|---|---|---|
| `calendar_year` | `leave_one_year_out` | `years`, with `years_the_lead_depends_on` identifying a lost lead |
| `stress_window` | `leave_one_stress_window_out` | `windows`, one per declared window |
| `top_episodes` | `leave_top_episodes_out` | `prefixes`, one cumulative exclusion for each requested rank |

Trace `observed.run_id`, `pair` and `evidence_refs` back to the audit and its artifact hashes. Read `method` and `exploratory` before interpreting the comparisons. For each cumulative row, `k` gives the number removed and `start` and `end` identify the newly added episode. The signed sum for that episode is `episode_excess`. The share covers all removed episodes, while performance covers the retained dates. The auditor counts out-of-period rows in `episodes_excluded` and same-day rows within the period in `zero_duration_episodes`. If no ranking can be made, the list is empty and the probe explains why.

Compare `strategy_sharpe`, `comparator_sharpe`, `primary_improvement`, `meets_minimum` and `within_drawdown_limit` with the full sample. Check `tested`, `changes` and any `reason`. A null Sharpe is undefined and a null drawdown test may mean no limit was declared. Markdown and HTML show these point comparisons alongside the original audit. See the [calculation rules](audit-checklist.md#optional-a7-sensitivity).

## Optional objective comparison

When the manifest includes `objective_comparison`, the report adds one `objective_comparison` object. Without the key, the field is absent and the rest of the report is unchanged. The object does not feed the disposition rules below. `affects_disposition` is false and its own `trade_authorization` repeats `NOT_AUTHORIZED`.

| Key | Content |
|---|---|
| `schema`, `schema_version` | `trading_strategy_objective_comparison`, `1.0` |
| `declared_before_results`, `exploratory` | false means every row is indeterminate |
| `objectives` | the valid objective IDs in declaration order |
| `rows` | one object per scenario: `scenario`, `run`, `period`, `capital`, `calendar`, `cost_model`, `verdict` (`met`, `unmet` or `indeterminate`), `objectives`, `unknown`, `survives_required_stress`, `rejected`, `incomplete` |
| `rows[].objectives` | `id`, `value`, `threshold`, `direction`, `unit`, `margin`, `met`, `unknown`. `margin` is the signed headroom. Null when the row cannot be scored |
| `meeting_all` | how many rows are `met` |
| `first_failure` | `{level, reason, preceding}` for the first ordered stress level that is missing or not met, otherwise null |
| `notes` | declaration errors and truncation warnings. These also appear in each row’s `unknown` list and prevent a pass |

Markdown and HTML add a "Declared objectives" section with one row per scenario. Display rounding does not change the JSON margin. See the [verdict rules](audit-checklist.md#optional-objective-comparison).

## Disposition, first matching rule

1. `INVALID_BACKTEST`: any blocker with the INVALID floor (a material run-bound reproduction contradiction, an impossible fill).
2. `INSUFFICIENT_EVIDENCE`: any INSUFFICIENT floor blocker (testability failures, quarantined artifacts, `quick_review_only`, unresolved reproduction, `manifest_invalid`).
3. `ARCHIVE`: a predeclared stop rule is met from verified evidence. Rule 2 runs first, so every testability item must be met, including a verified aligned comparator with at least 126 return days.
4. `HOLD`: any HOLD floor blocker, `rule_frozen` false (`rule_not_frozen`), or a retrospective `primary_metric`, `min_worthwhile_improvement` or `comparator_series_id` (`criteria_retrospective`). A met stop rule that is not predeclared gives `stop_rule_met_retrospective`.
5. `SHADOW_REVIEW_CANDIDATE`: no blocker at all and no FAIL or NOT_TESTED testability or advancement probe in any applicable check. Reachable only with complete evidence (see SKILL.md). It means human review for paper observation only, never trading authorization.
6. Fallback: HOLD with blocker `disposition_fallback`. Tests prove it never fires for the defined classes.

`blocking_reasons` always lists every blocker. No score is an input: disposition is invariant to `quality_score` and `DEPLOY` from any tool.

## Blocker codes

`manifest_invalid`, `quick_review_only`, `rule_not_frozen`, `criteria_retrospective`, `stop_rule_met_retrospective`, `artifact_quarantined:<reason>`, `series_probe_failed:<probe>`, `alignment_failed`, `sample_below_minimum`, `reproduction_contradiction`, `reproduction_unresolved`, `impossible_fill`, `same_bar_execution_declared`, `clock_unspecified`, `total_return_undeclared`, `total_return_mismatch`, `funded_identity_mismatch`, `clock_contradiction`, `stress_windows_retrospective`, `single_crisis_dependence`, `interval_inconclusive`, `improvement_ruled_out`, `improvement_unlikely_indicative`, `no_positive_excess`, `cost_stress_fragile`, `holdout_reused`, `dsr_below_minimum`, `sensitivity_fragile`, `sensitivity_base_mismatch`, `sensitivity_grid_retrospective`, `excess_concentrated`, `explained_by_simpler_control`, `future_information_changed_decisions`, `perturbation_inputs_untested`, `perturbation_inputs_undeclared`, `perturbation_tolerance_too_loose`, `stale_panel_hash`, `panel_identity_unpinned`, `panel_insufficient_data`, `panel_checks_skipped`, `unapproved_gate_flag:<flag>`, `upstream_blocker:<producer>:<reason>`, `upstream_not_evaluable:<reason>`, `upstream_binding_doubt`, `upstream_design_review_not_passed`, `residual_review_required`, `incremental_not_established`, `<probe>_not_tested`, `disposition_fallback`.

## Output safety

Only whitelisted fields reach the report. CSV rows, trial parameters, fill symbols, command strings and file contents are never echoed. Every string value and every object key passes a redaction pass (id-valued strings such as series ids, pair members and comparators get the same stable `~sha8` suffix as keys, and a rejected invalid artifact path is shown as `[invalid path]`) (secrets, query-string keys, account-like digit runs, e-mail addresses, truncation at 2,000 characters). Markdown escapes `& < >`, markdown syntax and bare URLs (so no autolink is created) and leaves quotes as typed; HTML escapes every string, carries no script or external URL and sets a restrictive Content-Security-Policy.
