# Final audit handoff 1.0

Read `audit/audit.json` for the full auditor report. The top-level `audit.json` is a sequence receipt that binds this report, `audit/manifest.json` and their local artifacts. The summary keeps the disposition, every blocker and missing-evidence row, A1 through A10 statuses, next actions and stopping guidance. A successful command means the report was written. A `HOLD` can return exit code zero.

## Claim and dates

The adapter builds a standard audit of one preselected, versioned strategy. Version 1 covers a single-instrument rule or an addition to a fixed portfolio, with New York close decisions, execution at the next session open, no ML component and costs already in net returns. Use a different protocol if those assumptions do not describe the run.

In the plan, declare the exact `decision_inputs` used by the rule, for example `["close_price", "volume"]`. Use 1 to 64 distinct names, each containing 1 to 64 lowercase letters, digits or underscores. A2 compares these names with the perturbed inputs. The auditor compares the higher-is-better total return against the declared comparator, using the plan's minimum improvement, absolute tolerance, seed and maximum drawdown limit. It uses 500 paired resamples. A breach of the declared drawdown limit is a stopping rule. An audit needs at least 126 aligned return dates for A5.

In the final response, supply `net` and `comparator` as arrays of `[date, decimal_net_return]`, one entry per session strictly after the initial capital anchor through the final date. Use the same trading calendar, capital and currency. Each nonempty series must cover the entire period. Use `[]` to declare missing data. Summary metrics cannot replace a dated comparison. The auditor receives the actual figures reported by the evaluator separately from metrics the sequence recomputed.

## Optional final evidence

Use an empty `evidence` object when nothing else was measured. Only the following keys are accepted. Embed the data in the signed-off final response. Do not pass file paths or commands. All supplied evidence must come from the explicitly released final bundle, with the same run ID and strategy version. Keep development and validation evidence in their original stages.

| Key | Content |
|---|---|
| `replay`, `replayed` | A1 `strategy_replay_evidence` 1.0 object with `replayed_series_id` equal to `replayed`, plus the matching array of dated net returns. |
| `perturbation` | A2 `strategy_perturbation_evidence` 1.0 object with the actual comparison window, cutoff, changed decisions, weights and NAV. |
| `fills` | A4 UTF-8 CSV text with header `date,symbol,side,quantity,price,fees,decision_date`. |
| `sensitivity` | A7 object with keys `artifact` and `sensitivity`. Supply the two original JSON objects from the robustness tester's eligible final export. Its hash, period, cost basis, units, comparator, metric, run and version must agree. |
| `portfolio` | A10 analyzer export for a portfolio claim, as described below. |

The adapter obtains the A6 trial ledger directly from the selected journal. A missing export leaves an evidence gap. An external response cannot replace the ledger. Each generated artifact has a SHA-256 fingerprint. A digest identifies bytes and does not attest to how the evaluator produced them.

A7 imports adjacent-parameter and execution-delay comparisons only. The list of final checks does not itself prove that a specific sensitivity grid was declared before testing. The adapter preserves the tester's declaration and leaves independent proof of grid predeclaration unset.

## Portfolio claims

Use the analyzer's `export-auditor` output for the frozen funded scenario and final period, with `--audit-run-id` set to the final run ID. Put these keys in `evidence.portfolio`.

- `manifest_fragment` holds the parsed JSON object from the export. The base and funded candidate must both be predeclared in the final analysis. The adapter forwards the analyzer's stress windows as retrospective evidence because the sequence did not pin their dates before testing.
- `analysis_manifest` holds the exact UTF-8 text of the input analysis manifest, including the final newline. The adapter checks its digest, candidate, base weights, versions of every funded base strategy, funding transfers, period, calendar, capital, costs and rebalance assumptions. It never opens any paths from that manifest.
- `base_portfolio.csv` and `portfolio_with_candidate.csv` hold both original UTF-8 CSV texts including the anchor row. Their dates must match the candidate's final dates and both SHA-256 digests must match the fragment.
- `candidate_csv` can carry the exact input CSV text with columns `date,net_return` if its decimal formatting differs. Its values must match `net` row by row. Otherwise the generated strategy CSV must match the analyzer input hash exactly.

## Human review

The auditor alone assigns `INVALID_BACKTEST`, `INSUFFICIENT_EVIDENCE`, `ARCHIVE`, `HOLD` or `SHADOW_REVIEW_CANDIDATE`. A prompt for human review requires the last disposition, zero blockers, no missing evidence and an explicit pass on every required check. The current auditor has no import for some optional probes such as capacity and timestamp traces. Making their checks mandatory can keep even a complete sequence on hold. Preserve that result. The sequence never starts observation or trading. Every disposition retains `trade_authorization: NOT_AUTHORIZED`.
