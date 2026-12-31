# Output files and report schema

`analyze` writes `<output-dir>/strategy_portfolio_analysis_<manifest sha256, first 12 hex>/` and prints its path. The files are first written into a staging folder inside the output directory and then renamed, so a failed write leaves no partial set under the final name (a crash can leave an unused `.spa_staging_*` folder). An existing folder with the same name is replaced.

| File | Content |
|---|---|
| `analysis.json` | The report uses sorted keys, two-space indentation and no `NaN`. Computed floats round to 10 decimal places except in `allocation_timing`, which retains full precision. Positive target and move weights that would round to zero retain their precision. Configured tolerances, risk limits and costs in bps are exact. |
| `analysis.md` | lead summary first, then tables; Markdown only, every user string escaped |
| `scenarios/<id>_nav.csv` | `date,nav,net_return,nav_before_incremental_costs,incremental_cost,turnover_one_way`; starts with the anchor row. Not auditor input: it carries both `nav` and `net_return` |
| `audit_trail/<id>_weights.csv` | one row per date and phase (`funding`, `drift`, `rebalance`): NAV before and after, cost, turnover, the weight and the trade of every sleeve |
| `returns_correlation.csv`, `rolling_correlation.csv`, `overlap_matrix.csv` | matrices; `unknown` and `undefined` are explicit |
| `holdings_detail.json` | only with `--holdings-detail`: private raw snapshot weights |
| `timing/` | four CSV files only with [allocation timing](#allocation-timing) |

`--audit-trail auto` (default) writes the audit trail unless scenarios x dates x sleeves exceeds 2,000,000, in which case the report says `skipped_above_threshold`. `always` and `never` override. More than 10,000,000 cells is rejected (`analysis_too_large`).

No wall-clock time is written unless `--generated-at TEXT` is given. The text must be an ISO-8601 date or timestamp of at most 64 characters (a trailing `Z` is accepted); anything else exits 2.

Ordering: every list and every CSV column that names strategies follows the manifest's strategy order (the cash sleeve, when it is the declared zero yield, comes after the strategies). It is not sorted by ID. Scenarios follow the fixed order described below.

## Report (`strategy_portfolio_analysis_report` 1.0)

The top-level keys are `schema`, `schema_version`, `analysis_id`, `manifest_sha256`, `as_of`, `currency`, `initial_capital`, `window`, `alignment`, `strategies`, `assumptions`, `scenarios`, `redundancy`, `audit_trail`, `selection`, `notes`, `findings` and `summary`. The optional keys are [`allocation_timing`](#allocation-timing) and `generated_at`.

- `alignment`: mode, anchor, effective window, `evaluation_cutoff` (the window end: rows dated after it are never evaluated), `aligned_return_days`, calendar kind, periods per year, explained gaps and, for a common window, every exclusion.
- `strategies[].series`: the rows actually evaluated (`rows`, `first_date`, `last_date`), `evaluated_through`, `rows_in_file` and `rows_ignored_after_cutoff`. The file hash and the CSV structure cover the whole file; gaps, calendar checks and cumulative values cover only the evaluated rows.
- `assumptions`: rebalance policy and its return indices, cost convention, cash (labeled `declared zero yield` when declared), tolerances, `reconciliation` (the relative NAV tolerance used on every date and the fixed weight-total tolerance), `weight_renormalization` (every scenario whose declared weight total differed from 1 by more than 1e-12 and was divided by that total, within `weight_sum_tolerance`), risk limits, stress windows and provenance.
- `scenarios[]` in fixed order (user scenarios, grid cells, controls): `id`, `label`, `kind`, `class` (see below), `selection_status`, `declared_selection`, `selection_inherited_from`, `diagnostic`, `no_trade`, `parent`, `candidate`, `moves`, `weights`, `metrics`, `comparisons` (keys `base`, `parent`, `cash_alternative`, `passive_alternative`, `no_trade`, each with `differences` and `stress`), `diversification`, `risk` (`target`, `realized_mean`, `flag`), `limit_checks`, `holdings_concentration`.
  - The `class` of a scenario is `planned_control` for the controls the analyzer generates (cash and passive alternatives, leave-one-out, the no-trade control) and `alternative` for the allocations the user declared and the grid cells. It says whether the row is a comparison target or a thing under test.
  - `no_trade` is true for a scenario that holds its parent weights unchanged with zero entry cost. Every funded candidate has one: when its moves take everything from cash (or from the passive control for the passive alternative) the matching alternative degenerates to a no-trade scenario (`kind` stays `cash_alternative`, `moves` is empty), and a candidate whose parent is not the base also gets a `hold-<parent>` scenario of kind `no_trade_control`, compared under the key `no_trade`. For a child of the base, the base is the no-trade control and the `base` comparison is the answer. The `parent` comparison stays separate: the parent may have paid its own entry cost.
  - `selection_status` is `chosen_after_outcomes` for a scenario built on weights chosen after outcomes, whatever it declares; `selection_inherited_from` then names the parent and `declared_selection` keeps the original declaration. This holds for children, grid cells, generated controls and leave-one-out controls alike.
  - `limit_checks[]`: `status` is `breach`, `within_limit` or `not_evaluated`; a `not_evaluated` row carries a `reason`.
  - In `holdings_concentration`, `lower_bound` describes instrument coverage. `sector_lower_bound` indicates incomplete sector coverage. The latter can be true even when every instrument is known. `unclassified_sector_weight` is the fraction of scenario capital in observed non-cash holdings with missing or blank sector labels. It excludes any portion for which no positions were supplied. A complete sector-only exposure can establish sector totals while instrument overlap remains unknown.
- `redundancy.returns.pairs[]` and `redundancy.holdings` (snapshots, overlap matrix); they are never blended into one score. The `class` of a returns pair is a different field from the `class` of a scenario: it is `identical`, `near_identical`, `scaled_clone_suspect` or `none`, and `none` means that no clone relation was found at the stated tolerances, not that the pair is diversifying.
  - A holdings snapshot with coverage 0 (no rows, or only zero weights) is `unusable` with the problem `empty_snapshot`; its overlap is `unknown`. An explicit 100% `CASH` line is coverage 1 and an overlap of 0. A snapshot below `coverage_min` is `partial`: the overlap is then a lower bound and every concentration built from it has `lower_bound` true.
- Optional `redundancy.activity` records the definition, interval, `fixed_before_outcomes`, `minimum_observations`, source SHA-256, file and ignored row counts, cash treatment and non-cash pairs. A retrospective definition adds the note `activity_defined_retrospectively`. The report omits raw activity flags.
  - Each pair identifies `a` and `b` and has `counts` for `both_active`, `a_only`, `b_only`, `both_idle` and `unknown`. `coverage` is known over aligned. `share_of_known` is both active over known.
  - `all` and `both_active` each contain `n`, `correlation` with `value` and `undefined_reason`, and `joint_losses` with three counts, `frequency`, `p_b_neg_given_a_neg` and `p_a_neg_given_b_neg`. Each fraction carries its numerator, denominator and value (null for a zero denominator). See [definitions](analysis-metrics.md#strategy-activity).
- `findings[]`: `selection_bias`, `tolerance_loosened_retrospectively`, `retrospective_inputs`, `redundant_returns`, `capital_balanced_risk_concentrated`, `risk_limit_breach`, `risk_limit_not_evaluated`, `common_window`.
- `summary`: `scenario_ids` (predeclared scenarios and the base), then `what_changed`, `what_overlaps`, `cash_and_passive`, `crisis_and_drag`, `limit_breaches`, `missing_evidence` and the fixed footer. `crisis_and_drag` names the comparison counterpart of every line (the cash alternative, otherwise the base). `limit_breaches` lists breach, within-limit and not-evaluated limits apart and never says `no breach` while a limit is not evaluated.

## Allocation timing

Only a manifest with [`allocation_timing`](manifest-schema.md#allocation-timing) adds the top-level `allocation_timing` result and all four `timing/` files, even with `--audit-trail never`. These research diagnostics stay separate from scenario selection and auditor exports.

- `fixed_scenario_id`, `close_utc`, `close_overrides`, `between_changes` and `changes` describe the schedule. Each change includes `t` (aligned date index, anchor 0), `declared_weight_total` (before normalization), normalized `weights` and all three timestamps. Keep these outputs private because they reveal decisions and weights.
- `averaging` describes how to compute `average_weights`. Take the arithmetic mean of the recorded portfolio's actual weights entering each return interval, including drift and cash. Each interval counts once.
- `policies` contains `fixed` (predeclared target), `hindsight` (constant average target) and `recorded` (latest recorded target). Each reports `terminal_nav`, `terminal_nav_before_costs`, `turnover_one_way`, `incremental_cost`, `cost_drag` and `retrospective`. Cost drag includes subsequent gains or losses forgone on charges.
- `comparisons` splits `recorded_minus_fixed` into `hindsight_minus_fixed` (mix) plus `recorded_minus_hindsight` (timing). Each difference uses the first policy minus the second. The average policy and both comparisons involving it carry `retrospective: true` because they use the whole sample.

Reconcile each comparison in the portfolio currency.

```text
terminal_wealth_difference = gross_invested + gross_cash
                           - incremental_cost_difference - cost_carry_difference
                           + residual
```

The two gross terms use paths before incremental allocation fees. Strategy returns already include internal costs. `incremental_cost_difference` measures fees paid and `cost_carry_difference` captures how those fees changed subsequent gains or losses. Check that the residual is near zero. See [portfolio math](portfolio-math.md) for the calculation.

The timing CSVs retain full precision. Rows start with `date,policy,retrospective` or, for attribution, `date,comparison,retrospective`. The flag is `true` for hindsight and comparisons involving it, `false` otherwise. Replace `{sid}` with each sleeve ID.

| File | Remaining fields |
|---|---|
| `timing/nav.csv` | `nav` starts at the declared capital. `nav_post` shows the amount after funding. `net_return` is blank at the anchor and includes opening fees in the first return. `nav_before_incremental_costs` tracks the separate run without allocation fees. |
| `timing/weights.csv` | `start_weight_{sid}` entering the return interval (blank at the anchor), `end_weight_{sid}` after any closing rebalance |
| `timing/turnover.csv` | `phase`, `turnover_one_way`, `incremental_cost`, signed amount `trade_{sid}` and fee `cost_{sid}` on each leg |
| `timing/attribution.csv` | `gross_invested`, `gross_cash`, `incremental_cost_difference`, `cost_carry_difference`, daily `wealth_change_difference`, cumulative `wealth_difference`, `residual` and each sleeve's gross contribution difference `gross_pnl_{sid}` |

Compare `wealth_difference` with the difference in `nav_post` on the same date. At the anchor this includes opening costs even though both reported `nav` values still equal starting capital. Include the anchor once when summing daily contributions.

## Privacy

Redaction applies to user-supplied text at output: labels, rationales, notes, names, the alignment reason, explained-gap reasons, the producer, sector names and unknown manifest keys echoed in `notes`. Credentials, e-mail addresses, long digit runs, account-like IDs and home-directory paths become `[REDACTED]`. Identifiers (strategy `version` and `run_id`, `analysis_id`) lose credential-like content only, so build numbers and dates survive; a masked identifier or sector name gets a placeholder number (`[REDACTED]~1`, `[REDACTED]~2`) so that two different values never collapse into one. The numbers are assigned in first-seen order within one report: the same original value always gets the same number there, different values get different numbers, and nothing in the output is derived from the value itself, so it cannot be checked against a guess. The numbering is not stable across reports, and the same input still gives the same bytes. Identifiers also mask account-number shapes (letters followed by six or more digits); a date-like or short ID such as `crisis-2020-03` is kept. Strategy, scenario, grid and stress-window IDs share one strict grammar (`[a-z0-9][a-z0-9-]{0,39}`), so they carry no text that needs masking and references between them stay intact. Computed numbers, hashes and configured tolerances are never touched, so a large capital is never mangled. File paths appear by relative path only. Raw holdings never appear in `analysis.json` or `analysis.md`; instrument IDs appear as `inst-<8 hex>`.

## Exit codes

0 success. 1 output not writable, `reconciliation_failed` or an unexpected internal error (stderr names the error type only). 2 usage error or rejected input; nothing is written.
