# Search plan and resume protocol 1.0

## Before planning

Use the [complete configuration](../assets/example/search.json). All fields are required. Use UTF-8 JSON with unique keys and finite numbers. Keep the configuration under 2 MiB. Put the local [signal study](../assets/example/study.json) beside the configuration. The study must satisfy strategy-signal-library's `signal-study/v1` contract for a single instrument.

Generate its panel once with the installed sibling's `evaluate` command. Copy `catalog_sha256`, `panel_sha256` and `data_sha256` from its coverage report. Map each permitted condition name to its exact `rule_id` from the catalog. The planner regenerates the catalog and ordered panel in memory and checks all three pins. Each rule ID fixes the indicator versions, parameter values, lag and comparison. Supply a separate compiled condition for each permitted parameter set. No fitting or other transformations take place in the search.

| Field | Constraint |
|---|---|
| `schema`, `schema_version` | `genetic_strategy_search`, string `1.0` |
| `execution_id` | Assign a unique lowercase ID for each independent search budget, even when the seeds and data match. Use 1–64 ASCII letters, digits, underscores or hyphens, starting with a letter or digit. |
| `family_id`, `hypothesis_id`, `revision_id` | Existing linked journal entities. Use distinct lowercase ASCII IDs of 1–64 letters, digits, underscores or hyphens with an initial letter or digit. |
| `rationale`, `falsifier` | Describe the proposed mechanism and the outcome that would contradict it. Up to 1,000 characters each. |
| `instrument`, `calendar`, `signal_study` | Exact security ID and calendar. Use a local JSON filename. Keep source revision, price basis and scheduled bars consistent. Limit the grid to 20,001 sessions and 200,000 condition rows. |
| `conditions`, `max_conditions`, `holding_sessions` | Pinned comparisons, maximum conjunction size of 1–3, and 1–64 unique positive integer holding intervals of at most 1,000 sessions. See [grammar](grammar.md). |
| `capital`, `currency`, `costs` | Capital from 1e-8 to 1e12, three uppercase letters, per-side fee and slippage in basis points from 0 to 9,999 each and under 10,000 combined. No currency conversion. |
| `annualization`, `minimum_round_trips`, `ranking` | 1–366 observations per year, 1–10,000 completed trips **in every fold**, and `median_sharpe_worst_drawdown_complexity_id`. See [scoring and fills](evaluation.md). |
| `development`, `validation`, `embargo_sessions` | One to eight development folds, one later validation fold, and an integer 0–20,000 unused sessions between every pair. Each fold has a distinct ID, a start anchor and an inclusive end. Provide at least two scored sessions after every anchor. |
| `validation_seen` | Must be false. Review prior history first. Never reset the flag on data already used in a redesign. |
| `seeds`, `crossover_probability`, `mutation_probability` | Separate integer seeds for genetic and random arms, from zero through 999,999,999,999. Both probabilities are in [0, 1]. |
| `limits` | Up to 300 distinct slots and 3,000 proposals per arm. Up to 30 generations, 100 per population, 100 per tournament, 0 through population size retained as elite parents, and 1–10 finalists per arm. Declare up to 5,000 total fold runs. |

Reserve at least as many proposals and population slots across generations as distinct slots. With S equal to the lesser of the grammar size and per-arm slots, D development folds and F finalists per arm, reserve at least `2 × (S × D + min(F, S))` fold runs. The sum of all requested session counts including anchors must fit 500,000 before dispatch. Smaller grammars stop at exhaustion. Unused validation slots never become development slots.

## Time boundaries

Include warm-up before the first anchor. Keep the final validation date at the end of the grid. Never put holdout rows into a signal study or work directory. Development scores use only their assigned dates. The planner reads the validation inputs to verify the full data pins. The optimizer sees no validation scores, dates or bars. This separation relies on the researcher keeping the reserved data private. If you inspect those input observations while designing a rule, mark the period seen in the journal and supply new dates.

## Dispatch

Record the execution ID in your research log before dispatch. It enters the plan digest and therefore the trial, run and validation view IDs. The plan does not consult a global registry. Reusing the same ID and inputs identifies the same execution and can cause the journal to skip duplicate events. Resume the original directory after interruption. A new ID does not make previously viewed dates fresh.

Use one writer per local work directory. Store a separate copy of the plan digest. Run `plan` once and choose either automatic `run` or the manual sequence. For the latter, repeat these commands with the same directory until the shortlist appears.

```bash
python3 skills/genetic-strategy-search/scripts/search.py propose --work-dir reports/genetic
python3 skills/genetic-strategy-search/scripts/search.py evaluate --work-dir reports/genetic
python3 skills/genetic-strategy-search/scripts/search.py ingest --work-dir reports/genetic
```

- `propose` writes immutable `batch-NNN/proposals.json` and `requests.json` arrays. The last batch freezes **both** finalist lists before validation. Dispatch marks validation seen even if its results never arrive. When neither arm qualifies there is no validation dispatch.
- `evaluate` supplies `results.json` using the reference runner. To substitute an implementation of the identical protocol, skip this command and give `ingest --results PATH` one result array. No runner path comes from the study. Use explicit failure codes. Do not omit failed trials. Partial, duplicated, unsolicited, stale or changed responses cannot advance the checkpoint.
- The local evaluator saves an `interrupted` failure before each fold and atomically replaces it with the result on completion. On interruption, resume with `run` or `evaluate`. The in-flight fold stays charged as failed. Completed folds are reused and only unstarted folds can execute. Preserve pending attempt files until the batch is committed. External evaluators must provide their own durable attempt tracking.
- `ingest` replays each successful dated series and commits results in request order. A failed request consumes its full allocation. `run` can finish a partially dispatched reference search. After completion, `run` verifies recorded evidence and regenerates reports without new trials. Preserve the entire directory across interruptions.
- Commands return 0 on success, 2 on invalid input and 1 on I/O errors. Stop on changed evidence. Recover a consistent snapshot instead of editing a checkpoint. Independent backups and journal history are needed to detect wholesale replacement or reuse in another directory.

## Evidence

`search-plan.json` contains the catalog, pinned session states, OHLC, configuration, source revision, version and actual grammar count. `checkpoint.json` binds the plan, ordered batch receipts and validation access. Digests use SHA-256 over compact sorted UTF-8 JSON without ASCII escaping or a trailing newline, excluding a record's own digest. Signal catalog and panel file pins retain the upstream exact-byte convention.

- `proposals.jsonl` contains every development suggestion including rejected operations, parents and duplicates. `trials.jsonl` lists each admitted development or validation evaluation with the complete rule, generation, seed, fold metrics, ledger, run IDs and dated references. A reference uses a relative file path and JSON Pointer. Keep the accompanying requests and results.
- `journal-events.jsonl` is retrospective input for strategy-research-journal. Verify the family, hypothesis and revision before importing. Each arm, rule, seed and phase has its own trial and one aggregate journal run. Component fold runs are linked under `extra.folds`. Failed evaluations remain recorded. A new selection seed changes trial identity. No event claims an identical replay. Validation dispatches with final reports include a diagnostic view. If you abandon a pending validation, log the view manually.
- `shortlist.json` preserves development order, costs through linked requests, matched best median Sharpe, coverage differences, failures and overlap. A null comparison means at least one arm lacks an eligible trial. In each arm, `parent_derived_slots` counts accepted rules produced from parents and `fallback_slots` counts replacements sampled after the retry allowance ran out. Zero parent-derived slots means no evolved rules were evaluated. Deterioration is development median minus validation Sharpe. Consult validation eligibility separately. Each completed validation finalist includes a [robustness study and optional portfolio CSV](evaluation.md).
- Keep the full history for A6. For an eligible trial, the journal Sharpe uses the pooled daily net returns from its scored sessions and the plan's annualization. No return is inserted between disjoint folds. The median of the fold Sharpes remains the separate ranking metric. Importing a history only establishes lower bounds. Supply an explicit human selection and a separate holdout declaration in the journal to export a ledger. Never infer an effective number of independent tests. Only the auditor assigns research dispositions. No order, significance claim or manifoldbt export is supported.
