# Portfolio complement study version 1.0

## Inputs and privacy

Use the [search configuration](../assets/example/search.json) and [base portfolio](../assets/example/base.json) as templates. Maintain a separate directory for each plan. The plan copies the declared files, including any holdings. Keep real inputs, snapshots and reports local. Only the installed sibling strategy-portfolio-analyzer provides the calculation engine. No package or command is selected from study files.

Use UTF-8 JSON objects with unique keys and finite numbers. The config has schema `portfolio_complement_search` and string version `schema_version: "1.0"`. The following fields are required. Unexpected configuration fields are rejected.

| Field | Meaning |
|---|---|
| `base_manifest` | Relative path from the config to a `strategy_portfolio_analysis_manifest` 1.0. Its paths are relative to the manifest itself. Use regular local files without path traversal or symlinks. |
| `revision_id` | Existing strategy-research-journal revision. Use 1–64 lowercase letters, digits, hyphens or underscores, starting with an alphanumeric character. |
| `predeclared` | Boolean. Set to true only if the search and thresholds were fixed before observing outcomes. A timestamp or file hash alone cannot prove that. |
| `candidates` | Unique IDs of role `strategy`, each declared at weight zero in the base. Each candidate needs a version of 1–128 non-whitespace characters. Use a safe identifier such as v1. A version that the analyzer would redact cannot be verified for A10 export. |
| `funding` | Each rule has a unique `id`, distinct positive-weight `donors` and a `split` of `equal` or `pro_rata`. Rule and strategy IDs use 1–40 lowercase letters, digits or hyphens, starting with a letter or digit. |
| `amounts` | Unique fractions of the entire portfolio, greater than zero and at most one. A value of 0.1 means ten percentage points. |
| `trial_cap` | Positive integer. The product of the three list lengths must fit. A rule ID denotes one research policy even when two policies happen to produce the same weights. Raw trial counts do not estimate statistical independence. |
| `screen` | Exactly the settings in the next table. |

| Screen field | Rule |
|---|---|
| `minimum_days` | Integer at least 2. Count aligned return intervals, excluding the initial NAV anchor. |
| `required_comparisons` | Unique subset of `base`, `cash_alternative`, `passive_alternative` including `base`. All three are reported. |
| `min_sharpe_gain` | Inclusive lower bound on funded minus comparator Sharpe, in ratio units, against every required comparator. |
| `max_drawdown_increase` | Inclusive upper bound on funded minus comparator positive drawdown depth. For example, 0.01 permits one percentage point more loss. |
| `exclude_clones` | When true, exclude identical, near-identical and suspected scaled copies of any funded non-cash sleeve. A byte-for-byte duplicate of a held input is always ineligible as a new addition, consistent with the analyzer’s A10 export. |
| `order`, `tie_break` | List `sharpe` and `max_drawdown` in priority order, once each. Higher Sharpe and lower drawdown are preferred. Final ties use `scenario_id` ascending. |
| `shortlist_size` | Positive integer maximum applied after Pareto screening. |

## Preparing an experiment

Start from one base scenario with complete nonnegative weights summing to one. Remove old grids, alternative scenarios, selections and leave-one-out requests. Declare cash (zero yield with a note or a net series), a passive control, the common calendar, currency, capital, rebalance policy and fees. Internal costs must already be included in net returns. Incremental fees apply to the declared legs. Use `initial_funding: from_parent` to charge the initial reallocation. Explicitly justify frictionless assumptions.

Use the sibling analyzer's v1 manifest and series contracts. Supply SHA-256 for every artifact. Use strict alignment and development files only. Do not include observations later than the window end. A separate holdout file is never opened. Historical stock membership, prices, fills and execution feasibility remain the caller's responsibility. Optional activity flags describe entire intervals. A missing flag or a zero return cannot establish inactivity.

Keep `selection: predeclared` on the base and set `provenance.scenarios.fixed_before_outcomes` explicitly. Include corresponding provenance for any risk limits and tolerance overrides. Missing or retrospective declarations disqualify the screen from shortlisting. Stress windows are descriptive. Only describe a window as predeclared when its provenance supports this.

For each candidate, funding rule and amount, create a direct transfer from the base. Equal funding deducts the same fraction of total capital from each donor. Proportional funding deducts the amount times each donor's share of the donor pool. Reject an insufficient donor. Never redistribute a shortfall. The analyzer adds cash and passive comparisons. Its limits apply to the complete matrix, including controls (20 strategies, 2,000 scenarios, 10 million scenario × date × sleeve cells). No pool truncation or candidate-specific date intersection is allowed.

## Reading the artifacts

- `plan` writes `search-plan.json` (`portfolio_complement_plan` 1.0), the expanded `manifest.json` and pinned `inputs/`. Review the scenario-to-trial mapping before scoring. IDs are stable under reordering of candidates, amounts, rules and donors. A changed study produces new trial IDs. Retain the plan digest independently in your research record.
- `evaluate` revalidates the plan, mapping, manifest and file identities, then runs the sibling analyzer. For aligned inputs, `analysis/` contains its report and exact NAV and cost paths. All comparisons use the same dates, capital and rebalance convention. The screen uses the analyzer's published precision. Decimal changes in `comparison.csv` equal funded minus control, except that Sharpe uses ratio units and total costs use portfolio currency. Stress details and pairwise correlations are JSON in CSV cells. Missing metrics stay null in JSON and blank in numeric CSV fields. Read the available session counts before interpreting correlation.
- `search.json` (`portfolio_complement_results` 1.0) records all cells, exclusions, missing comparisons, overlap warnings and ranks. A required limit breach excludes a cell. Insufficient history, a missing required measure or an untestable limit makes it unscored. A measurement with an undefined Sharpe still counts as a measured trial. An alignment failure leaves the full matrix unscored. Any unscored cell yields `INCOMPLETE` and suppresses the shortlist. A complete search with no eligible cells yields `NO_SURVIVOR`.
- Among eligible cells, another cell dominates when its Sharpe is at least as high, its maximum drawdown depth at most as large and one comparison is strict. Tied points stay on the frontier. The shortlist includes up to the declared cap. A shortlisted row also counts toward the frontier. Results describe observed outcomes only.
- `journal-events.jsonl` pairs `trial_registered` and `run_recorded` for every measurement including rejected ones. Unmeasured cells stay in the plan. Review the events and import only into the matching revision using the journal's retrospective import command. No automatic writes to a journal occur.
- `freeze` repeats the validated study, requires a shortlisted ID and writes `frozen-scenario.json` (`portfolio_complement_frozen_scenario` 1.0) plus the analyzer's A10 comparison under `a10/`. Verify the candidate version, digest, transfers, pairing and period. The selected cell is outcome-informed even when the original grid was predeclared. Never reuse the development pair as independent evidence. Carry the frozen choice into a separate study with fresh data.

Exit 0 means output was written. Check the status before proceeding. Exit 2 indicates invalid input or usage. Exit 1 indicates an output or computation failure. Use a new output directory for each invocation.
