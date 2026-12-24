# Auditor A10 pair export (`export-auditor`)

`portfolio_analyzer.py export-auditor --manifest PATH --scenario ID [--output-dir reports/] [--generated-at ISO-8601] [--audit-run-id ID]` writes one pair for `trading-strategy-auditor` check A10, "Does it improve the portfolio?". It is an export only. It never audits, never invents a claim and never pads a short series.

## What is exported

The pair is the named scenario (`portfolio_with_candidate`) and its parent (`base_portfolio`). Both come from the same simulation as `analyze`, with the same capital, calendar, rebalance policy and cost convention, so the funded-identity probe compares like with like.

`--scenario` accepts a `funded_candidate`, a `grid_cell` or a `user_alternative` that names a candidate. It refuses, with exit 2:

| Code | Cause |
|---|---|
| `scenario_missing` | unknown id, or the parent is not in the analysis |
| `scenario_not_exportable` | the base, a generated control (`alt-cash-*`, `alt-passive-*`, `hold-*`), a leave-one-out scenario, a scenario without a candidate, a scenario whose moves do not all fund its candidate, a parent that is not the base, a base that already holds the candidate (weight above 1e-12), a candidate whose input file is byte-identical to a held strategy, or a candidate whose returns are `identical` to a held strategy in the analysis, because A10 would then measure more of the candidate, not adding it |
| `candidate_version_masked` | the candidate version would be changed by redaction, so it could no longer equal the audit claim |
| `run_id_invalid` | `--audit-run-id` is empty or does not match the auditor's `run_id` rule |
| `assumptions_mismatch` | defensive check, normally unreachable from the CLI because the assumptions are manifest-wide: currency, initial capital (relative difference above 1e-9), rebalance, cost model or date list differ between the two scenarios |
| `series_invalid:<name>` | the exported CSV fails the copied auditor series probes |

`assumptions_mismatch` guards against a future code path that simulates the two scenarios differently. A manifest that gives a scenario its own `initial_capital` different from the top level is rejected earlier by `analyze`-time validation as `capital_mismatch`. Input errors print `error: <code> <path> <detail>` on stderr and write nothing.

The folder is `<output-dir>/strategy_portfolio_auditor_export_<manifest sha256, 12 hex>_<scenario id>/` and is replaced by renaming a staged folder into place, so a crash between the two renames can leave the previous folder under a `.old-<pid>` name. With `--audit-run-id` the folder name also carries `_r<8 hex of the run id's SHA-256>`, so exports for different audit runs never overwrite each other. Re-runs with the same inputs give identical bytes.

| File | Content |
|---|---|
| `base_portfolio.csv`, `portfolio_with_candidate.csv` | `date,nav`. The anchor row is dated on the anchor session with NAV equal to the declared capital, then the post-cost NAV for each return date. Numbers use `repr(float)`. |
| `manifest_fragment.json` | `artifacts`, `series`, `calendar`, `stress_windows` and a `spa_export` block, below |
| `calendar_sessions.csv` | only for a `sessions_artifact` calendar, with the header `date` |

## Contract with the auditor

The fields match `trading-strategy-auditor/scripts/auditor_manifest.py` and `auditor_checks_more.py` (`_identity_probe`):

- Series: `value_column: nav`, `flow_treatment: none`, `basis: net`, `currency`, `total_return`, `initial_capital`, `rebalance` and `cost_model`. The two strings are identical on both series because every scenario shares the manifest-wide policy.
- `rebalance` is `buy_and_hold`, `daily` or `calendar:<frequency>`. `cost_model` names the convention and a digest of the canonical costs object, in groups of four hex characters so that no run of eight digits is masked by the auditor's redaction.
- Artifacts: role `series_csv`, `sha256` of the exported bytes, `producer: strategy-portfolio-analyzer`, and a `scope` of `period` (anchor to last return date), `units: decimal/<CUR>` and `cost_basis: net`. `run_id` is set only with `--audit-run-id`, because it has to equal the audit manifest's `run_id`.
- `calendar` is copied with its holidays and explained gaps. `stress_windows` are copied unchanged.

## Using the fragment

Merge `artifacts`, `series`, `calendar` and `stress_windows` into an audit manifest, copy the CSV files next to it, and keep your own claim. A10 applies when `claim_scope` is `portfolio` or the goal is `hedge` or `diversifier`. Set `claim.period` and `as_of` from `spa_export.claim_period` and `spa_export.as_of`. The export does not write the claim, the candidate's own strategy series or a comparator; `spa_export.not_generated` lists them.

## `spa_export` block

`schema`, `schema_version`, `analysis_sha256`, `scenario_ids`, `selection_status`, `class`, `claim_period`, `as_of`, `aligned_return_days`, `auditor_a5_minimum` (126), `meets_minimum`, `caveats`, `not_generated`, `notice` and, with `--generated-at`, `generated_at`.

Candidate identity: `spa_export.candidate` holds `id`, `name`, `version` and `input_sha256`, and the with-candidate artifact carries `scope.strategy_version` set to that version. The auditor quarantines the artifact with `scope_mismatch` when `claim.strategy.version` differs, so set the claim's strategy version to the candidate's version and compare `input_sha256` with the series you audit. Series are also refused when the NAV length differs from the dates, the first value is not the declared capital, or a value is not finite.

Stress-window provenance: `spa_export.claim_provenance_hint.stress_windows.fixed_before_testing` mirrors the analysis' `provenance.stress_windows.fixed_before_outcomes` (a missing entry is `false`). Copy it into `claim.provenance.stress_windows.fixed_before_testing` of the audit manifest; do not set it to true unless the windows were fixed before the outcomes. When it is false the caveat `stress_windows_not_predeclared` is listed. Window labels and gap reasons are redacted as in `analysis.json`.

`caveats` can hold `scenario_chosen_after_outcomes`, `grid_cell_trial_history_needed`, `below_a5_minimum`, `stress_windows_not_predeclared` and `candidate_near_identical_to:<id>` or `candidate_scaled_clone_suspect_to:<id>` for a held strategy. Each is also printed as `note: <caveat>` on stderr. The notice reads: "Export only. Not audited. The auditor decides funded identity, uncertainty and disposition." Identical normalized NAV levels are never used as evidence: capital is declared and the NAVs are in currency units.

## Exit codes

0 success, including a short series with caveats. 1 output not writable, reconciliation failure or an internal error, with the exception type only. 2 usage error or rejected input.

## Known limits

- The export does not refuse a series whose NAV nearly reaches zero. The auditor rebuilds returns from NAV levels, so an extreme path such as 100 to 1e-16 and back to 100 can differ from the analyzer's returns.
- The export does not refuse calendars that end at 9999-12-31. The auditor may fail while stepping past the last date.
