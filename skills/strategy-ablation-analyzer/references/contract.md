# Study contract

## Freeze the plan

Use [plan.json](../assets/plan.json) and [results.json](../assets/results.json) as templates. Use UTF-8 JSON files up to 64 MiB each. Unknown fields, duplicate object keys and nonfinite numbers are rejected. Omit `--results` to generate trial IDs before running a study. Never present a plan written after inspecting results as predeclared.

| Plan field | Meaning |
|---|---|
| `schema`, `run_id`, `revision_id` | `ablation_plan/1.0`, reserved full-model run ID, existing journal revision. Run IDs begin with a letter or digit and contain up to 128 ASCII letters, digits, dots, underscores, colons or hyphens. |
| `strategy_version`, `data_version` | Frozen rule version (run ID syntax, 64 characters at most) and data snapshot description. |
| `comparator_series_id`, `universe` | External control series in the audit manifest and frozen investable set. Comparator and revision IDs start with a lowercase letter or digit, allow lowercase letters, digits, underscores and hyphens, and have up to 64 characters. |
| `capital`, `currency`, `costs`, `execution_timing` | Common positive starting capital, three uppercase currency letters, net cost and cash assumptions, and decision-to-fill convention. There are no external flows. Backtest every variant under these assumptions and retain the underlying evidence. |
| `anchor_date`, `dates` | Initial close followed by 4–20,000 distinct, increasing ISO return dates. Include idle days. No return row on the anchor. The operator supplies the session calendar. |
| `primary_metric` | `total_return` (higher is better) or `max_drawdown` (lower positive loss is better). |
| `components` | Ordered list of 1–32 unique names matching `[a-z][a-z0-9_-]{0,30}`. Keep the empty model's underlying rules unchanged. |
| `requires` | Map a rule to its mandatory components. For example, use `{"confirm":["filter"]}` if confirmation cannot run alone. Cycles and unknown names are errors. An infeasible trial stays invalid. No prerequisite is added automatically. |
| `interactions`, `predeclared_grid` | List of unordered pairs of distinct names, and a boolean declaration covering the grid, interaction tests, comparator and cash contrasts. The operator must substantiate predeclaration independently. |
| `block_size`, `resamples`, `seed` | Integer sessions per block (2 through half the sample length), 100–10,000 replicates and a nonnegative resampling seed below 10¹². Choose a block length for the dependence horizon before inspecting results. |
| `rebalance_bps` | Additional one-way cost in basis points (0–9999) on transfers between comparator and cash. Internal trading costs are already in each supplied net return. |

## Run the grid

Record every distinct feasible set from `grid.json`. The empty model, each singleton, ordered prefixes, full set, each full-minus-one set and selected pairs can share trial IDs. The original order is retained within each set. The plan digest is SHA-256 of sorted compact JSON in UTF-8 (Python `json.dumps(plan, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)`, no newline). Each trial ID includes the first 24 hex digits of the same digest operation on `[plan_sha256, ordered_components]`. Reuse the generated identifiers exactly.

The results schema is `ablation_results/1.0`. Supply `plan_sha256`, `comparator`, `cash` and `runs`. Each run contains `trial_id`, `components`, unique `run_id` and `rows`. The full model alone uses the plan's run ID. Avoid journal ID collisions after normalizing case and separators. A run must match the corresponding component list in order. For missing results omit that run. Invalid, duplicate or unplanned results stop analysis. Preserve additional searches as separate exploratory studies and count them in the journal.

Each series contains exactly one row per return date in order, written as `[date, net_return, exposure, turnover]`. Use decimal fractions. Net returns must exceed −1 and be at most 10. Long-only exposure is the fraction invested for that return interval, between 0 and 1. Turnover is absolute traded notional divided by prior equity, between 0 and 10⁶. The cash series can earn a declared net rate and must have zero exposure and turnover. A digest binds the supplied data to the declared plan. It cannot verify how an external backtester produced the rows.

## Read each contrast

Compound each net path from unit wealth at the anchor. Drawdown is the largest positive fraction lost from a running closing peak. Report mean exposure, cumulative turnover and annualized Sharpe using the arithmetic mean of daily net returns, a zero hurdle, sample standard deviation and 252 sessions. Near-zero volatility leaves Sharpe and any associated difference null.

Let S be total return or the negative of maximum drawdown. In the CSV, positive `estimate` means a favorable primary effect in decimal units. Multiply by 100 for percentage points. Each `delta_*` is the raw signed difference before direction adjustment, including the raw change in positive drawdown.

| Row | Estimate |
|---|---|
| `add:A` | S(A) − S(empty) |
| `step:A` | S(prefix through A) − S(previous prefix) |
| `remove:A` | S(full) − S(full without A). Positive means the rule helped in context. |
| `interaction:A:B` | S(A,B) − S(A) − S(B) + S(empty). This measures non-additivity on the selected metric. |
| `vs_comparator`, `vs_cash`, `vs_matched` | S(trial) − S(control). The ID after the label identifies the trial. |

The add and removal effects generally do not sum to the total. The cumulative increments telescope when every prefix exists. Additional `--explore A B` requests are exploratory and never change the grid. The control weight is the trial's realized mean exposure divided by the comparator's. A target above comparator exposure requires leverage and remains unmatched. A zero target uses cash. This matches average exposure only, not the daily timing, industry risks or volatility.

The control resets to that fixed comparator weight w each session. Before transfer costs its return is w times comparator return plus (1 − w) times cash return. Start at target. On subsequent days, transfer the absolute difference between w and the preceding drifted weight. Multiply opening wealth by one minus transfer times `rebalance_bps` / 10,000, then apply the blended return. Report transfer plus w times comparator turnover. In the example the sleeve transfer cost is zero and internal trades cost 10 bps. Equal net returns can therefore have different turnover. The weight uses future sample information and stays fixed during resampling.

For each comparison draw uniform starting indices with replacement using the declared seed. Take consecutive circular blocks, wrap across the end, truncate to the observed length and apply identical indices to every leg. Recompute the whole primary effect, then interpolate percentiles at 2.5% and 97.5%. A nonfinite or nonpositive wealth path stops scoring. Block boundaries can distort drawdowns. These intervals condition on the grid and realized control weights. They do not address multiple comparisons, model selection or a short sample.

## Handoff

Review the trial table before importing any events. `journal.json` includes the plan and all cells, with roles, problems, run IDs and per-run row digests. For a journal already containing the matching revision, first confirm that the IDs are available. Use the journal's retrospective import workflow with `journal-events.jsonl` to record one registration and one run per scored cell. Identical repeated imports are idempotent. Missing or invalid cells do not create fictitious scored runs. Keep the original results and any failed-run history separately.

A7 takes the full strategy's improvement against the external comparator as `base_improvement`. Each variant measures the corresponding full-minus-one strategy against that same comparator. This differs from the rule's incremental contribution. A missing full run, missing feasible removal or lack of any eligible removal withholds the A7 export. Other missing results force the exported predeclaration flag to false. A dependency violation excludes only the infeasible cell.

Copy `sensitivity.json` unchanged beside the corresponding auditor manifest and append the object in `artifact.json` to `artifacts`. Use matching run, version, comparator, metric, direction, currency, cost basis, anchor, session dates and net series. The auditor also checks its own provenance for a predeclared grid. The execution record describes recomputation of supplied rows using this analyzer. Its seed controls statistical resampling. It does not attest to the backtester's random state or rerun the trading code. A short example can verify the file while leaving the substantive probe untested. The auditor owns the final disposition.
