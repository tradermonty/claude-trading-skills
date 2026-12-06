# Blueprint contract

Use schema_version `strategy-blueprint/v1`. Copy the bundled JSON template and
replace every TBD. Keep an Explore-mode answer conversational; create structured
files for Design/Handoff only when useful. This format is engine-independent,
not edge-finder-candidate/v1 or a broker order payload.

## Contents

1. Fields
2. Feature and card contracts
3. Evidence/results
4. Linter behavior
5. Experiment ledger
6. Composer provenance

## 1. Fields

| Field | Contract |
| --- | --- |
| strategy_id, title, user_intent | Stable identifier, human label, requested objective. |
| research_status | hypothesis, design_complete, backtested, paper_observed, live_observed. Status must describe actual work, not aspiration. |
| constraints | Asset classes, direction, borrowing/derivatives/leveraged-product permissions, gross security and look-through exposure caps, currency, frequency, horizon, objective, risk and cashflows. |
| assumptions | Explicit provisional decisions; avoid repeated clarification when sensible defaults suffice. |
| hypothesis | Mechanism, economic source/beneficiary, persistence, accepted risks, expected effect, alternative explanations, falsifiers and evidence provenance. |
| selected_cards | Objects with id, version, role and reason. Role must be allowed by that card. |
| rejected_cards | Objects with id or description and reason; show why extra indicators were unnecessary. |
| custom_cards | Optional cards for mechanisms not in the catalog. Use id, version, kind, name, allowed_roles, outputs and evidence; include actual source references/limitations. |
| data_contracts | Unique id, source, status, fields, start/end, price_basis, available_at_rule, event_time_rule, timezone, calendar, revision_policy and missing_policy. For a proxy also set proxy_for, proxy_validation and separate_proxy_reporting=true. |
| universe | Definition, point-in-time membership/eligibility, tie policy, delistings and data_ids. Fixed instruments have symbol, asset_class, embedded_leverage and is_derivative. |
| features | Defined below; each measurement needs unit/time/history contracts. |
| decision_clock | Availability, decision, submission and earliest eligible fill, timezone/calendar. Explicit signal_uses_completed_bar, fill_delay_bars and same_bar_fill. Same-bar claims need a justified pre-cutoff/intrabar model. |
| rules | Context, selection, entry, exit, rebalance, conflict_priority and ordered pseudocode. For allocation rules specify target weight calculation, drift, execution and evaluation timing. |
| position_sizing | Method, formula, risk input, units, floor, allowed weights, security/gross/look-through caps, sum/invalid-estimate policy and embedded leverage model. |
| cash_policy | Instrument, contemporaneous yield/funding model and distribution accounting. |
| execution | Order/fill model, per-side fees/slippage in bps, assumptions, gaps, partial fills, capacity and market halts. |
| validation | Benchmarks, ablations, exposure/risk controls, chronological split, seen periods, overlap handling, stress, neighborhoods, metrics and numerical/task-specific acceptance/rejection criteria. |
| trial_control | Candidate limit/count, tunable parameter budget/list, total trial budget, planned/run counts and ledger. |
| integrations | target, status (compatible/adapter_required/unsupported/not_checked), and reason. Check against current skill contracts. |
| results | null until measured. Do not put predicted CAGR/Sharpe here. |

Use strings such as "not applicable: fixed ETF list; no ranking" where justified;
TBD, TODO, UNSET, empty mandatory text and placeholder brackets are unresolved.
A complete design can still need data acquisition; do not describe it as ready to
backtest merely because all prose fields are filled.

## 2. Feature and card contracts

Each selected card pins an exact version. Every feature must refer to a selected
indicator card (including a properly defined custom indicator). Use:

```json
{
  "id": "rv20",
  "card_id": "I-RV",
  "role": "sizing",
  "formula": "sample_std(simple_total_returns_over_20_completed_sessions, ddof=1) * sqrt(252)",
  "output_unit": "return_std_annual",
  "numeric_scale": "fraction",
  "lookback_bars": 20,
  "lag_bars": 0,
  "data_ids": ["prices"],
  "available_at": "after the last input session close and feed validation",
  "missing_policy": "no new risk before 20 valid returns",
  "parameters": {"annualization_observations": 252, "ddof": 1}
}
```

State whether today's completed input is included. A lag of zero is compatible
with next-session execution; it does not authorize the already-finished close.
A 20-return window needs at least 21 valid prices. Recursively smoothed indicators
also need a seed/warm-up choice. Calendar/timezone belongs to the source contract.

Units must match the catalog output or have an explicit `conversion` object:
from_unit, to_unit, formula, kind (unit_conversion/model_estimate), justification.
A mathematical rescaling (percent to fraction) differs from estimating volatility
from ATR. A model conversion requires evidence and independent validation; the
checker can only identify that it exists. A sizing feature must have the same
risk units as its target.

For multi-asset designs explicitly state covariance estimator, weight timing,
cash treatment, turnover and look-through exposure. The basic checker does not
solve covariance or portfolio construction.

Use canonical position_sizing.method values: fixed_weight, equal_weight,
stop_risk, vol_target, inverse_vol, risk_budget or custom. Unknown method names
are rejected rather than bypassing specialized checks. A custom method needs
custom_validation describing its estimator and constraint tests. Express embedded
leverage as a nonnegative magnitude and explain direction separately in the rules.

## 3. Evidence/results

Use evidence objects with kind, reference, supports and limits. Distinguish
literature, user_observation, measured_backtest, forward_observation and synthetic.
An empty evidence list can be honest for a hypothesis; never fill it with invented
observations. Literature-level support does not mean this rule was backtested.

For measured results include run_id, data_snapshot_id, code_revision,
measured_at, artifacts and metrics. These fields are provenance claims the checker
cannot independently verify. Keep raw result artifacts and the exact specification.

## 4. Linter behavior

Run `python3 scripts/toolkit.py validate <path>`.
Exit 2 means invalid structure or explicit contradictions. Exit 0 means no hard
errors, but read readiness and warnings. With `--require-ready`, exit 1 also flags
unresolved requirements. Missing data, placeholders, proxies lacking validation
and incomplete semantic contracts prevent ready_for_research. Even that label
only means the explicitly supplied research contracts passed these checks.

The checker validates card versions/roles, declared feature units, basic timing,
vol-target estimator/units/floor, user constraints, data references, results
provenance and trial bounds. It cannot prove execution causality, formulas,
statistical validity, true data coverage, source authority or economic advantage.
Do not convert warnings into a cosmetic pass: resolve the underlying issue.

Use `check-catalog` after changes to the toolkit to check ID/source consistency.
Search/list/show do not fetch prices or calculate indicators.

## 5. Experiment ledger

Each run should record experiment_id, strategy_spec_hash, card_versions,
data_snapshot_id, hypothesis_before_results, preregistered_at, training/test
windows, parameters_tried, results_seen, changes_after_results, decision and
rejection_reason. Include abandoned designs. The linter returns a SHA-256 of the
actual input file; retain it with the run. Reformatting that file changes its hash.

The JSON template is intentionally not a valid completed handoff. Use the
[worked example](integration-map.md) for reasoning examples, not as performance evidence or optimized
parameters.

## 6. Composer provenance

Use `--profile composer --require-ready` for handoffs. The default
`generic` profile accepts an older v1 blueprint without provenance and does
not certify its origin. Both profiles check the extension whenever present.
Missing provenance blocks readiness in the composer profile. Duplicate JSON
keys and non-finite or unrepresentable numbers are rejected. Sizing inputs
must have the correct role, measurement scale and declared data dependencies.

Include the following fields in `composer_provenance`. Start from the
[template](../assets/blueprint-template.json) for the bundled snapshots.

| Field | Contents |
|---|---|
| schema_version | `trade-idea-composer-provenance/v1` |
| recipe_catalog | `namespace` = `trade-idea-composer`, `snapshot_date`, raw file `sha256` |
| component_catalog | `namespace` = `strategy-design-toolkit`, `version`, raw file `sha256` |
| origin | `recipe_composition` or `custom_design` |
| recipe_refs | One entry per adopted recipe, or [] for a custom design |
| custom_origin | null for a composition. Otherwise supply `description`, `why_no_recipe` and `source_refs`. |

Each entry in `recipe_refs` has a `recipe_id`, the complete set of
`source_ids` from that recipe, a list of `used_parts`, a list of
`changes` and a list of `component_bindings`. Record each change using
`field`, `original`, `proposed` and `reason`. An empty list declares
no changes. Each binding specifies `component_id`, `version` and `role`
matching a selected card. Defining a custom card alone does not select it.

Custom sources can reference notebook IDs (`B...`), catalog IDs (`S-...`)
or external objects with `url`, `claim` and `limitations`. A custom
hypothesis may have no sources. Explain the limits of the evidence.

Unknown extension versions, incorrect namespaces and contradictory bindings
are invalid. A missing pin or a snapshot unavailable locally requires
resolution. Keep the old specification unchanged and recover the matching
catalogs offline. The checker still tests independent constraints and avoids
judging historical IDs against an unmatched catalog.

### Updating the catalogs

The notebook preserves all 116 recipe and 140 source records from the
2026-12-06 snapshot. Removing one private label in a supplementary example
changed its original SHA-256
`325761db6c1b297251f02201bbd7cb27ef03696612d7a7fcbeec997c6343be71`.
The 66-component catalog retains its original bytes and 21 source records.
The two sets of source records may cite the same work.

Keep rule edits in the source catalogs. Refresh the public snapshots, English
index, mapping, template and new examples together. Preserve earlier revisions
for previously issued handoffs. Run `ideas.py check`, `toolkit.py check-catalog`
and `toolkit.py check-mappings` from the scripts directory. A mapping marked
`reviewed` describes a human-readable correspondence. Inspect conditions
and uncovered parts for `partial` entries. For `unmapped` entries, derive
and explain any bindings from the original records. A mapping never
certifies the resulting strategy.
