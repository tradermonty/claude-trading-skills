# Manifest schema v1 (`strategy_portfolio_analysis_manifest` 1.0)

The manifest is strict JSON: UTF-8 (a BOM is tolerated), no duplicate keys, no `NaN` or `Infinity`, no number outside the float range, at most 16 MiB, top level an object. Any failure exits 2. Unknown top-level keys are a note, not an error. All errors are collected (at most 60) and printed by `validate` as `{"ok": false, "errors": [{code, path, detail}]}`.

## Top level

| Field | Rule |
|---|---|
| `schema`, `schema_version` | `strategy_portfolio_analysis_manifest`, `1.0` (else `schema_mismatch`) |
| `analysis_id` | `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$`; display only, masked in the report when it looks like a credential |
| `as_of` | `YYYY-MM-DD`; must not be before `window.end` (`as_of_before_window_end`) |
| `currency` | `^[A-Z]{3}$` |
| `initial_capital` | finite number above zero, in `currency`: the actual starting capital of every scenario |
| `window` | `{start, end}` with `start < end` |
| `alignment` | `{"mode": "strict"}` (default) or `{"mode": "common_window", "requested_by_user": true, "reason": text}` |
| `calendar` | required. `{"kind": "weekdays", "holidays": [dates]}`, `{"kind": "all_days"}` or `{"kind": "sessions_artifact", "path", "sha256"}`; optional `explained_gaps: [{date, reason}]`. A date may be listed once (`duplicate_id`) and only when it has no row in any series inside `[window.start, window.end]` (`explained_gap_observed`): a gap is declared for a session that is really missing. A declaration before the window start or after its end is never checked against rows, because those rows are not evaluated |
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
| `activity` | optional [interval flags](#activity) for comparing returns on shared active dates |
| `allocation_timing` | optional [recorded allocations](#allocation-timing) for comparing timing with a fixed mix and a retrospective average |
| `stress_windows` | `[{id, label, start, end}]`, non-overlapping. `id` uses the strategy ID grammar and must be unique (`duplicate_id` at `stress_windows[i].id`) |
| `risk_limits` | null or `{max_drawdown, max_volatility, max_single_weight, max_risk_share}`, each a decimal in (0, 1] or null. Any other key is rejected (`field_invalid:risk_limits.<key>`), so a misspelled limit can never be silently ignored |
| `tolerances` | optional overrides of the defaults below |
| `provenance` | `{key: {"fixed_before_outcomes": bool, "note": text}}` for `scenarios`, `grids`, `leave_one_out`, `stress_windows`, `risk_limits`, `tolerances`. A missing entry means retrospective |

## `strategies[]`

`id` (`^[a-z0-9][a-z0-9-]{0,39}$`, unique), `name` (at most 120 characters), `version`, `run_id` (or null), `role` (`strategy`, `cash` or `passive_control`), `provenance.producer`, `path` and `sha256` (relative POSIX path, no `..`, no backslash, no symlink; 64 lowercase hex), `value_column` (`nav` or `net_return`), `flow_treatment` (`none`, or `returns_are_flow_adjusted` for returns), `basis` (`net`), `internal_costs` (`included_in_net_returns`), `total_return` (bool; must agree across non-cash strategies), `return_unit` (`decimal`), `currency` (equal to the top level), `initial_capital` and `start_date` (required for `net_return`), `exposure` (`embedded_leverage`, `shorts`: `none`, `present` or `unknown`).

## Activity

Omit `activity` to keep the original inputs and outputs. To enable it, add this object to the manifest, replacing the example digest with the SHA-256 of the entire CSV.

```json
{
  "activity": {
    "path": "activity.csv",
    "sha256": "<64 lowercase hex characters>",
    "definition": "any_gross_exposure",
    "interval": "previous_aligned_close_to_close",
    "fixed_before_outcomes": true,
    "minimum_observations": 2
  }
}
```

The definition and interval above are the only accepted values. Set `fixed_before_outcomes` to false if the rule or sample minimum was chosen after seeing results. Only `minimum_observations` is optional within this object. It is an integer from 2 to 200,000, default 2, and applies to both correlations in the [activity comparison](analysis-metrics.md#strategy-activity).

```csv
start_date,date,strategy_id,active
2001-02-02,2001-02-05,a,1
2001-02-02,2001-02-05,b,0
2001-02-05,2001-02-06,b,unknown
```

Use one row per strategy and return interval. `start_date` is the previous aligned close (exclusive) and `date` is the current close (inclusive). The first interval starts at the effective anchor. A weekend, holiday or explained gap can span several calendar days. Use the entire aligned interval even then.

- `1` means nonzero gross exposure outside cash at any point, including a position opened and closed intraday. Offsetting long and short positions still count.
- `0` requires evidence of no exposure throughout the interval. A flat return, a zero portfolio weight or a closing snapshot alone cannot establish inactivity.
- `unknown` or an omitted row means insufficient evidence. Use this for a closing snapshot without interval records.

Use the exact header above, ISO dates and known non-cash IDs, including any passive control. Rows may be unordered. Duplicate strategy and end-date keys, reversed intervals and unaligned dates inside the effective window are rejected. Rows ending on or before the anchor or after the last aligned date are structurally checked and counted in `rows_ignored`. The same file safety and size limits apply as for a series, including 200,000 total CSV data rows across strategies.

## Allocation timing

Omit `allocation_timing` to skip this analysis and its files. The fictional daily example in `assets/examples/allocation-timing/` adds this object at the top level.

```json
{
  "allocation_timing": {
    "fixed_scenario_id": "base",
    "close_utc": "21:00:00Z",
    "between_changes": "rebalance_to_last_target",
    "changes": [
      {
        "information_cutoff": "2001-02-05T20:00:00Z",
        "decision_at": "2001-02-05T20:30:00Z",
        "effective_at": "2001-02-05T21:00:00Z",
        "weights": {"a": 1, "cash": 0}
      },
      {
        "information_cutoff": "2001-02-06T20:59:00Z",
        "decision_at": "2001-02-06T21:00:00Z",
        "effective_at": "2001-02-06T21:00:00Z",
        "weights": {"a": 0, "cash": 1}
      }
    ]
  }
}
```

- `fixed_scenario_id` must name a user scenario whose selection remains `predeclared` after checking its ancestors. Require `provenance.scenarios.fixed_before_outcomes: true`. Use the original record to verify this claim and the timestamps.
- Use UTC to whole seconds (`YYYY-MM-DDTHH:MM:SSZ`). Each row requires `information_cutoff <= decision_at <= effective_at`. Decisions and effective times must each increase strictly in file order.
- The first target takes effect at the aligned anchor close. Later targets require a scheduled rebalance close with another return interval ahead. The ending interval earns the old allocation's return. Switching fees apply at the close and the new weights earn the next interval's return. `buy_and_hold` allows only the anchor.
- Set `close_utc` in `HH:MM:SSZ`. For exceptions such as an early close, add the optional `close_overrides` map from aligned dates to close times, for example `{"2001-02-06": "18:00:00Z"}`, and use the actual timestamps in that day's record. Unknown fields in the timing object or its changes are rejected.
- Supply every sleeve in each `weights` object, including zero weights and any cash sleeve. Use nonnegative fractions totaling one within `weight_sum_tolerance`. The number of aligned dates (including the anchor) multiplied by the number of sleeves must be at most 500,000.
- `rebalance_to_last_target` is the only supported rule. All three portfolios rebalance to their own latest targets on **every** scheduled close, even without a new decision. Weights drift between opportunities. With `from_parent`, all start from the fixed scenario's parent weights (the base itself for a fixed base). With `none`, opening trades incur no fees.

## `costs`

`incremental_turnover_bps` is `{"default": number >= 0, "by_strategy": {id: number >= 0}}`. A cash sleeve defaults to 0 unless listed. To charge a cash fee, use `cash` for `declared_zero` or the cash strategy ID for `series`. Every bps value must be finite and from 0 to 1000 inclusive (`field_invalid`).

`turnover_convention` must be `sum_abs_traded_notional`. Each leg of each trade is charged once at its own rate. `initial_funding` is `from_parent` (a scenario pays at the anchor for moving from its parent weights and the base pays nothing) or `none`. `internal_strategy_costs` must be `included_in_net_returns` and is never charged again.

## Scenarios

Every non-base scenario has a `parent` defined earlier in the list and declared `moves`. Weights are derived from moves, never inferred.

```json
{"id": "funded", "label": "Fund candidate from equity", "kind": "funded_candidate",
 "parent": "base", "candidate": "cand",
 "moves": [{"from": "equity", "to": "cand", "weight": 0.10}],
 "selection": "predeclared", "rationale": "text"}
```

- `id` of a user scenario follows the strategy ID grammar and must not start with `hold-`, which is reserved for the generated no-trade controls (`reserved_id_prefix`).
- `kind`: `base`, `funded_candidate` (needs `candidate`, the target of every move) or `user_alternative`.
- `weights` is required for the base and must name every strategy, plus `cash` when cash is declared zero. For other scenarios it is optional; when given it must equal the derived weights.
- `selection`: `predeclared` or `chosen_after_outcomes`, validated the same way for the base, user scenarios and grids. A missing value is treated as `chosen_after_outcomes` (a note `selection_status_defaulted`); any other value is `field_invalid:<path>.selection`. A scenario, grid cell or leave-one-out control built on a parent that was chosen after outcomes is itself `chosen_after_outcomes` and diagnostic whatever it declares: the report keeps the declaration in `declared_selection`, names the parent in `selection_inherited_from` and notes `selection_inherited_hindsight`. It stays out of the lead summary.
- Every move needs a `from` and a `to` that name a declared strategy (or `cash`). A missing or null `to` is `field_invalid:<path>.moves[j].to`; a missing `from` is `unfunded_addition`. A scenario that cannot be built always carries an error; if a build raised none and a declared scenario is still missing, `scenario_missing` or `scenario_unbuildable` rejects the manifest.
- A declared weight total that differs from 1 by up to `weight_sum_tolerance` is accepted and every weight is divided by that total. For differences greater than 1e-12, the report records the original total under `assumptions.weight_renormalization`. This also covers optional child weights used to check the declared moves.
- `initial_capital` on a scenario is allowed only when it equals the top level (relative difference at most 1e-9).
- `grids[]`: `{id (at most 30 characters), parent, to, from: [ids], split: "pro_rata" or "equal", amounts: [decimals], selection}`. Each amount becomes the cell `g-<grid id>-<k>`. A source may be named only once (`field_invalid:grids[i].from`); an amount that the pooled sources cannot fund is `grid_amount_exceeds_source`.

After the user scenarios and grid cells, each funded candidate and grid cell gets `alt-cash-<source>` and, with a passive control, `alt-passive-<source>`. Next comes `hold-<parent>` (the no-trade control) once for every non-base parent of a funded candidate. Finally, `loo-<strategy>` covers each eligible non-cash base sleeve with positive weight.

An alternative whose sources already are its target holds the parent weights with no entry cost and is marked `no_trade`. In a pro-rata leave-one-out control, the largest move absorbs rounding error so the removed sleeve ends at exactly zero even with `weight_sum_tolerance` 0. A control that cannot be built is `control_unbuildable`. Generated IDs derive from the source ID (a 12-hex hash when longer than 40 characters), so reordering the manifest never changes an ID. At most 2,000 scenarios.

## Free text and types

Every container and scalar is type checked before use. User text must be a string without lone surrogates or validation returns `field_invalid`. The 500-character limit covers labels, notes, reasons, selection rules, sector names in `sector_exposures` and unknown top-level keys echoed in notes. Rationales allow 2,000 characters, strategy names 120 and stress-window labels 200. A structure the validators did not anticipate is rejected as `manifest_unusable`.

## Holdings and sectors

Sector names in `sector_exposures` must be nonblank. A holdings CSV can omit the sector column or leave a sector blank. The report counts affected non-cash positions toward `unclassified_sector_weight` and still uses them for instrument overlap.

`holdings[]`: `{strategy_id, as_of, path, sha256}`. CSV header `instrument_id,weight[,sector]`; `instrument_id` is 1 to 64 characters of letters, digits and `._:-`; `CASH` marks a cash line; weights are fractions of the strategy's capital. A negative weight is `shorts_not_supported` and weights above 1 are `leverage_in_holdings`; either makes overlap unknown for that strategy. `sector_exposures[]`: `{strategy_id, as_of, exposures: {sector: weight}}`, used only for a strategy without a holdings snapshot. Each exposure is in [0, 1] and the exposures of one strategy total at most 1. Two entries for the same strategy and date are rejected in both lists (`duplicate_snapshot`): the file order must never decide which one wins. A snapshot whose coverage is 0 (no rows, or only zero weights) is `unusable` with the problem `empty_snapshot` and its overlap is unknown; a row with a different column count than the header makes it `unusable` with `ragged_row`. An explicit `CASH,1` line is coverage 1 and an overlap of 0. A snapshot below `coverage_min` is `partial`, which makes overlap and concentration lower bounds.

## Tolerances

| Key | Default |
|---|---|
| `weight_sum_tolerance` | 1e-9 (cap 1e-6) |
| `reconciliation_rel` | 1e-9 (range 1e-14 to 1e-6; a tighter value is below float round-off and is rejected); the relative tolerance of the per-date NAV reconciliation (sleeve values against NAV, and the pre-trade return identity). The weight-total check uses a fixed 1e-12 |
| `identical_abs` | 1e-12; two return series whose largest daily difference is at or below it are `identical` |
| `near_identical_corr` | 0.995 |
| `near_identical_te` | 0.01 |
| `tie_abs` | 1e-12; a signed difference with `abs(to - from)` at or below it (in the metric's own unit) is a tie. A total excess return at or below it also leaves the stress-window shares and the single-episode flag undefined |
| `rolling_window` | 63 |
| `risk_capital_gap` | 0.20 |
| `single_window_share_max` | 0.5 |
| `max_snapshot_age_days` | 31 |
| `coverage_min` | 0.98 |

Each value is type and range checked (`field_invalid:tolerances.<key>`): `weight_sum_tolerance`, `identical_abs`, `tie_abs` in [0, 1e-6]; `reconciliation_rel` in [1e-14, 1e-6]; `near_identical_corr` in [0.5, 1]; `near_identical_te` in [0, 0.1]; `risk_capital_gap`, `single_window_share_max`, `coverage_min` in [0, 1]; `rolling_window` an integer from 2 up to the number of aligned return days; `max_snapshot_age_days` an integer in [0, 3650]. Every value is echoed in the report exactly as configured and is passed explicitly to every decision it controls. A tolerance looser than its default without `provenance.tolerances.fixed_before_outcomes` is flagged `tolerance_loosened_retrospectively`.

## Rejection codes

`manifest_unusable`, `schema_mismatch`, `field_invalid:<path>`, `duplicate_id`, `unknown_strategy`, `path_invalid`, `symlink_rejected`, `sha256_mismatch`, `too_large`, `unreadable`, `currency_mismatch`, `mixed_gross_net`, `dividend_treatment_mismatch`, `cash_assumption_missing`, `assumption_missing:<field>`, `calendar_missing`, `weights_sum_invalid`, `negative_weight`, `leverage_not_supported`, `unfunded_addition`, `undeclared_funding`, `capital_mismatch`, `series_invalid:<strategy>:<probe>`, `window_mismatch`, `window_too_short`, `anchor_missing`, `anchor_not_session`, `as_of_before_window_end`, `too_many_scenarios`, `grid_amount_exceeds_source`, `analysis_too_large`, `explained_gap_observed`, `duplicate_snapshot`, `control_unbuildable`, `scenario_unbuildable`, `scenario_missing`, `reserved_id_prefix`.
