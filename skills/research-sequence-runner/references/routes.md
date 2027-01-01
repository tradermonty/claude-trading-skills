# Discovery and robustness adapters v1

All routes use the installed sibling skills. Keep the final observations outside the sequence, workspace and every upstream study. Declare the SHA-256 of every development input, including nested manifests, dated files and quality inputs. File names in `explore` are relative to `inputs/`. A sibling study resolves its own references relative to the study. The runner accepts data files only. A version label never names a program to start.

Reserve one run for the final claim. Every feasible robustness request consumes one more run, including the baseline, failed responses and missing responses. Excluded or incompletely measured candidates cannot replace a failed final claim. A plan can stop with zero survivors.

## Frozen rule

Use `route: "frozen"` with `scope: "standalone"` and the following object.

```json
{"explore":{"study":"study.json"}}
```

Supply a Strategy Robustness Tester v1 study for the preselected rule. Its `rule.id` becomes the candidate ID. The plan reserves one candidate and all feasible requests in that study. The fictional `demo-ma-v1` runner executes locally. Other versions use the external exchange below.

## Route A · Existing strategy pool

Use `route: "pool"` and `scope: "portfolio"`. The example scenario ID below is the funded buffer scenario in the Portfolio Complement Search fixture.

```json
{
  "explore": {
    "search": "pool/search.json",
    "studies": {"pc-6570023ee9ebe7ed": "buffer-sensitivity.json"}
  }
}
```

1. Supply a Portfolio Complement Search v1 config and base manifest. Use the development window, common calendar, currency and capital. Budget one candidate and one run for every candidate × funding policy × amount. The search retains its own internal limits, screens and controls.
2. Before evaluating, map scenario IDs from the sibling's planning step to pinned Strategy Robustness Tester studies. Reserve all their feasible requests. The study's `rule.id` must be the scenario ID. Its `rule.parameters.weight` must equal the allocation as a fraction of total capital. Supply the candidate's strategy version and a distinct baseline run ID per study. Use the paired funded implementation and control in every response. The external evaluator must enforce the scenario's funding and rebalancing conventions.
3. Only shortlisted scenarios advance. A shortlisted scenario without a study is eliminated with `missing_robustness_study`. See `explore/pool-results/search.json` for excluded, dominated and unscored alternatives. A surviving scenario carries the exact candidate ID, weight, base weights, funding policy, transfers, rebalance terms and portfolio costs into the frozen claim.

## Route B · New rules

Use `route: "genetic"`, `scope: "standalone"` and the `idle-cash` comparator. The optional portfolio entry below requests a supplementary screen. Omit that key for a standalone search only.

```json
{"explore":{"search":"genetic/search.json","portfolio":"pool/search.json"}}
```

Supply a Genetic Strategy Search v1 config together with its Strategy Signal Library study, session grid and observations. Copy the sequence execution, family, hypothesis and revision IDs into that config. Align costs, currency and capital. The search pins its own genetic and random seeds. Its signal library regenerates the catalog and dated panel, verifies their hashes, then evaluates the two arms. Keep development folds within development and the separate validation fold within validation. The last grid date must be the validation end of the sibling study.

Reserve both arms' distinct slots up to grammar exhaustion, the sibling plan's maximum fold runs and up to three robustness requests per potential finalist. The latter includes baseline and feasible adjacent holding periods. A search limited to one-session holds reserves two requests per finalist. The runner retains both arms' historical charges, even when the same rule qualifies twice. Each distinct eligible rule gets one robustness study. The native rule fingerprint remains the candidate ID and the study's rule ID. The wrapper strategy version identifies the sequence implementation. See `explore/genetic/` for the committed search, trial history, conditions and provenance.

For the supplementary Portfolio Complement Search use zero-weight strategy slots named by arm and one-based development rank, for example `genetic-1` or `random-2`. Declare these exact IDs in the pool's candidate list and base manifest. Provide normal strategy metadata for each slot. The adapter sets its path, version and digest from the actual eligible finalist's dated net CSV. Other sleeves require their own pinned observations. Match the validation fold's start anchor, end, capital and currency. Reserve one additional candidate and run per allocation. If any requested slot is missing the runner records `MISSING_PORTFOLIO_SLOTS` and skips the entire supplementary screen. Its results are diagnostic and never change the standalone winner. The dates used for this screen are already seen. To evaluate a funded claim as the primary objective, prepare a separate Route A study and preserve prior access history.

## Validation exchange

The robustness study must use the pinned revision, implementation version, currency, capital, fee and slippage rates, comparator, objective, close decisions and next-open fills. Each entire study, including its anchor, fits inside either development or validation. Reserve the sequence's final run ID for final evaluation only.

An external runner pauses the sequence before validation execution. Read `validation-requests.json`, schema `research_validation_requests` version `1.0`. Its `requests` map associates each external study's baseline run ID with an array of Strategy Robustness Tester v1 evaluation requests. Use the pinned study, verify its request digests, then supply `--replies` with one JSON object. Map each of those same baseline run IDs to an array of v1 evaluation results. Order within arrays is immaterial. An empty array records all requests for that study as missing. A response from a different run, a duplicate or a changed digest rejects the batch. Trust in a reviewed external implementation is still required.

The tester checks dated rows, costs, baseline parity, controls and study completeness. Keep each study's report, evidence and request map in `validate/study-NNN/`. Only complete reports with a matching baseline and at least one feasible parameter, delay or nonzero price perturbation can qualify. Explicitly out-of-domain parameter neighbors stay in the report without a score. Unsupported checks disqualify the candidate. Random timing stays a descriptive control. Every other completed row must separately satisfy the study's minimum improvement and all three sequence thresholds within the declared sequence tolerance. The selected values all come from the same baseline row. Order survivors by decreasing improvement, then lower drawdown, then ascending candidate and run IDs. Annualized journal Sharpe uses the actual dated net series, sample standard deviation and 252 sessions per year. A constant series has no Sharpe. Development sensitivity evidence never substitutes for final A7 evidence.
