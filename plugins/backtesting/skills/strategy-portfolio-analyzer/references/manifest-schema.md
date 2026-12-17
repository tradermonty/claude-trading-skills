# Manifest schema v1 (`strategy_portfolio_analysis_manifest` 1.0)

The manifest is strict JSON: UTF-8 (a BOM is tolerated), no duplicate keys, no `NaN` or `Infinity`, no number outside the float range, at most 16 MiB, top level an object. Any failure exits 2. Unknown top-level keys are a note, not an error. All errors are collected (at most 60) and printed by `validate` as `{"ok": false, "errors": [{code, path, detail}]}`.

## Top level

| Field | Rule |
|---|---|
| `schema`, `schema_version` | `strategy_portfolio_analysis_manifest`, `1.0` (else `schema_mismatch`) |
| `analysis_id` | `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$`; display only |
| `as_of` | `YYYY-MM-DD`; must not be before `window.end` (`as_of_before_window_end`) |
| `currency` | `^[A-Z]{3}$` |
| `initial_capital` | finite number above zero, in `currency`: the actual starting capital of every scenario |
| `window` | `{start, end}` with `start < end` |
| `alignment` | `{"mode": "strict"}` (default) or `{"mode": "common_window", "requested_by_user": true, "reason": text}` |
| `calendar` | required. `{"kind": "weekdays", "holidays": [dates]}`, `{"kind": "all_days"}` or `{"kind": "sessions_artifact", "path", "sha256"}`; optional `explained_gaps: [{date, reason}]` |
| `strategies` | 1 to 20 entries |
| `cash` | `{"mode": "declared_zero", "note": text}` or `{"mode": "series", "strategy_id": id}`; null only when no scenario uses cash |
| `passive_control` | null or `{"strategy_id": id}` naming a strategy with role `passive_control` |
| `rebalance` | `{"policy": "buy_and_hold"}`, `{"policy": "daily"}` or `{"policy": "calendar", "frequency": "week_end" or "month_end" or "quarter_end"}`. One policy for every scenario |
| `costs` | see below. Required |
| `scenarios` | exactly one `base`, plus user scenarios |
| `leave_one_out` | null or `{"funding_rule": "pro_rata" or "to_cash" or "to_passive", "selection": "predeclared" or "chosen_after_outcomes"}` |
| `grids` | list, default empty |
| `selection` | null or `{selected_scenario_id, selection_rule, rationale}`. A user record; the analyzer never selects |
| `holdings`, `sector_exposures` | optional look-through inputs |
| `stress_windows` | `[{id, label, start, end}]`, non-overlapping |
| `risk_limits` | null or `{max_drawdown, max_volatility, max_single_weight, max_risk_share}`, each a decimal in (0, 1] or null |
| `tolerances` | optional overrides of the defaults below |
| `provenance` | `{key: {"fixed_before_outcomes": bool, "note": text}}` for `scenarios`, `grids`, `leave_one_out`, `stress_windows`, `risk_limits`, `tolerances`. A missing entry means retrospective |

## `strategies[]`

`id` (`^[a-z0-9][a-z0-9-]{0,39}$`, unique), `name` (at most 120 characters), `version`, `run_id` (or null), `role` (`strategy`, `cash` or `passive_control`), `provenance.producer`, `path` and `sha256` (relative POSIX path, no `..`, no backslash, no symlink; 64 lowercase hex), `value_column` (`nav` or `net_return`), `flow_treatment` (`none`, or `returns_are_flow_adjusted` for returns), `basis` (`net`), `internal_costs` (`included_in_net_returns`), `total_return` (bool; must agree across non-cash strategies), `return_unit` (`decimal`), `currency` (equal to the top level), `initial_capital` and `start_date` (required for `net_return`), `exposure` (`embedded_leverage`, `shorts`: `none`, `present` or `unknown`).

## `costs`

`incremental_turnover_bps` is `{"default": number >= 0, "by_strategy": {id: number >= 0}}`. A cash sleeve defaults to 0 unless listed. Every bps value must be finite and from 0 to 1000 inclusive (`field_invalid`). `turnover_convention` must be `sum_abs_traded_notional`: each leg of each trade is charged once at its own rate. `initial_funding` is `from_parent` (a scenario pays at the anchor for moving from its parent weights; the base pays nothing) or `none`. `internal_strategy_costs` must be `included_in_net_returns` and is never charged again.

## Scenarios

Every non-base scenario has a `parent` defined earlier in the list and declared `moves`. Weights are derived from moves, never inferred.

```json
{"id": "funded", "label": "Fund candidate from equity", "kind": "funded_candidate",
 "parent": "base", "candidate": "cand",
 "moves": [{"from": "equity", "to": "cand", "weight": 0.10}],
 "selection": "predeclared", "rationale": "text"}
```

- `kind`: `base`, `funded_candidate` (needs `candidate`, the target of every move) or `user_alternative`.
- `weights` is required for the base and must name every strategy, plus `cash` when cash is declared zero. For other scenarios it is optional; when given it must equal the derived weights.
- `selection`: `predeclared` or `chosen_after_outcomes`. A missing value is treated as `chosen_after_outcomes`.
- `initial_capital` on a scenario is allowed only when it equals the top level (relative difference at most 1e-9).
- `grids[]`: `{id (at most 30 characters), parent, to, from: [ids], split: "pro_rata" or "equal", amounts: [decimals], selection}`. Each amount becomes the cell `g-<grid id>-<k>`.

Generated scenarios, in this fixed order after the user scenarios and grid cells: `alt-cash-<source>` and, with a passive control, `alt-passive-<source>` for every funded candidate and grid cell; then `loo-<strategy>` for every base sleeve with weight. Generated IDs derive from the source ID (a 12-hex hash when longer than 40 characters), so reordering the manifest never changes an ID. At most 2,000 scenarios.

## Free text and types

Every container and scalar is type checked before use. All user free text (labels, rationales, notes, names, reasons, selection rules) must be a string without lone surrogates, at most 500 characters (rationales 2,000; strategy names 120; stress-window labels 200); otherwise `field_invalid`. A structure the validators did not anticipate is rejected as `manifest_unusable`, never as an internal error.

## Holdings and sectors

`holdings[]`: `{strategy_id, as_of, path, sha256}`. CSV header `instrument_id,weight[,sector]`; `instrument_id` is 1 to 64 characters of letters, digits and `._:-`; `CASH` marks a cash line; weights are fractions of the strategy's capital. A negative weight is `shorts_not_supported` and weights above 1 are `leverage_in_holdings`; either makes overlap unknown for that strategy. `sector_exposures[]`: `{strategy_id, as_of, exposures: {sector: weight}}`, used only for a strategy without a holdings snapshot. Each exposure is in [0, 1] and the exposures of one strategy total at most 1.

## Tolerances

| Key | Default |
|---|---|
| `weight_sum_tolerance` | 1e-9 (cap 1e-6) |
| `reconciliation_rel` | 1e-9 |
| `identical_abs` | 1e-12 |
| `near_identical_corr` | 0.995 |
| `near_identical_te` | 0.01 |
| `tie_abs` | 1e-12 |
| `rolling_window` | 63 |
| `risk_capital_gap` | 0.20 |
| `single_window_share_max` | 0.5 |
| `max_snapshot_age_days` | 31 |
| `coverage_min` | 0.98 |

Each value is type and range checked (`field_invalid:tolerances.<key>`): `weight_sum_tolerance`, `reconciliation_rel`, `identical_abs`, `tie_abs` in [0, 1e-6]; `near_identical_corr` in [0.5, 1]; `near_identical_te` in [0, 0.1]; `risk_capital_gap`, `single_window_share_max`, `coverage_min` in [0, 1]; `rolling_window` an integer from 2 up to the number of aligned return days; `max_snapshot_age_days` an integer in [0, 3650]. Every value is echoed in the report. A tolerance looser than its default without `provenance.tolerances.fixed_before_outcomes` is flagged `tolerance_loosened_retrospectively`.

## Rejection codes

`manifest_unusable`, `schema_mismatch`, `field_invalid:<path>`, `duplicate_id`, `unknown_strategy`, `path_invalid`, `symlink_rejected`, `sha256_mismatch`, `too_large`, `unreadable`, `currency_mismatch`, `mixed_gross_net`, `dividend_treatment_mismatch`, `cash_assumption_missing`, `assumption_missing:<field>`, `calendar_missing`, `weights_sum_invalid`, `negative_weight`, `leverage_not_supported`, `unfunded_addition`, `undeclared_funding`, `capital_mismatch`, `series_invalid:<strategy>:<probe>`, `window_mismatch`, `window_too_short`, `anchor_missing`, `anchor_not_session`, `as_of_before_window_end`, `too_many_scenarios`, `grid_amount_exceeds_source`, `analysis_too_large`.
