# Output files and report schema

`analyze` writes `<output-dir>/strategy_portfolio_analysis_<manifest sha256, first 12 hex>/` and prints its path. The files are first written into a staging folder inside the output directory and then renamed, so a failed write leaves no partial set under the final name (a crash can leave an unused `.spa_staging_*` folder). An existing folder with the same name is replaced.

| File | Content |
|---|---|
| `analysis.json` | the report below; `sort_keys`, 2-space indent, floats rounded to 10 decimals, no `NaN` |
| `analysis.md` | lead summary first, then tables; Markdown only, every user string escaped |
| `scenarios/<id>_nav.csv` | `date,nav,net_return,nav_before_incremental_costs,incremental_cost,turnover_one_way`; starts with the anchor row. Not auditor input: it carries both `nav` and `net_return` |
| `audit_trail/<id>_weights.csv` | one row per date and phase (`funding`, `drift`, `rebalance`): NAV before and after, cost, turnover, the weight and the trade of every sleeve |
| `returns_correlation.csv`, `rolling_correlation.csv`, `overlap_matrix.csv` | matrices; `unknown` and `undefined` are explicit |
| `holdings_detail.json` | only with `--holdings-detail`: private raw snapshot weights |

`--audit-trail auto` (default) writes the audit trail unless scenarios x dates x sleeves exceeds 2,000,000, in which case the report says `skipped_above_threshold`. `always` and `never` override. More than 10,000,000 cells is rejected (`analysis_too_large`).

No wall-clock time is written unless `--generated-at TEXT` is given. The text must be an ISO-8601 date or timestamp of at most 64 characters (a trailing `Z` is accepted); anything else exits 2.

Ordering: every list and every CSV column that names strategies follows the manifest's strategy order (the cash sleeve, when it is the declared zero yield, comes after the strategies). It is not sorted by ID. Scenarios follow the fixed order described below.

## Report (`strategy_portfolio_analysis_report` 1.0)

Top-level keys: `schema`, `schema_version`, `analysis_id`, `manifest_sha256`, `as_of`, `currency`, `initial_capital`, `window`, `alignment`, `strategies`, `assumptions`, `scenarios`, `redundancy`, `audit_trail`, `selection`, `notes`, `findings`, `summary`, and `generated_at` when requested.

- `alignment`: mode, anchor, effective window, `aligned_return_days`, calendar kind, periods per year, explained gaps and, for a common window, every exclusion.
- `assumptions`: rebalance policy and its return indices, cost convention, cash (labeled `declared zero yield` when declared), tolerances, risk limits, stress windows and provenance.
- `scenarios[]` in fixed order (user scenarios, grid cells, controls): `id`, `label`, `kind`, `class` (`planned_control` or `alternative`), `selection_status`, `diagnostic`, `parent`, `candidate`, `moves`, `weights`, `metrics`, `comparisons` (keys `base`, `parent`, `cash_alternative`, `passive_alternative`, each with `differences` and `stress`), `diversification`, `risk` (`target`, `realized_mean`, `flag`), `limit_checks`, `holdings_concentration`.
- `redundancy.returns.pairs[]` (each pair has `class`: `identical`, `near_identical`, `scaled_clone_suspect` or `none`) and `redundancy.holdings` (snapshots, overlap matrix); they are never blended into one score.
- `findings[]`: `selection_bias`, `tolerance_loosened_retrospectively`, `retrospective_inputs`, `redundant_returns`, `capital_balanced_risk_concentrated`, `risk_limit_breach`, `common_window`.
- `summary`: `scenario_ids` (predeclared scenarios and the base), then `what_changed`, `what_overlaps`, `cash_and_passive`, `crisis_and_drag`, `limit_breaches`, `missing_evidence` and the fixed footer.

## Privacy

Redaction applies to user-supplied text only (labels, rationales, notes, names): credentials, e-mail addresses, long digit runs, account-like IDs and home-directory paths become `[REDACTED]`. Computed numbers stay numbers, so a large capital is never mangled. File paths appear by relative path only. Raw holdings never appear in `analysis.json` or `analysis.md`; instrument IDs appear as `inst-<8 hex>`.

## Exit codes

0 success. 1 output not writable, `reconciliation_failed` or an unexpected internal error (stderr names the error type only). 2 usage error or rejected input; nothing is written.
