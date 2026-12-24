# Trial Ledger Export (`strategy_trial_ledger` 1.0)

`journal.py export-ledger` writes the file that `trading-strategy-auditor` reads for check A6 (role `trial_ledger`). The consumer is `parse_trial_ledger` in `skills/trading-strategy-auditor/scripts/auditor_imports.py`; this export meets it exactly and adds no keys. The field list is also in the auditor's `references/evidence-import-schemas.md`.

The export is a pure function of a verified prefix of the log (`--as-of` picks the prefix). It never estimates effective trials, never converts a Sharpe unit and never chooses a winner.

## Arguments

| Flag | Rule |
|---|---|
| `--journal`, `--run-id`, `--strategy-version` | Required. `--run-id` follows the manifest rule `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$`. `--strategy-version` is 1-200 characters. Both must equal the audit manifest values, or the auditor quarantines the ledger |
| `--family` | ID or alias. Optional only when the journal has exactly one family |
| `--selection-id` | Optional only when the family's effective selections name exactly one trial |
| `--holdout-id` | Optional only when the family has exactly one holdout with role `holdout` |
| `--as-of`, `--include-params`, `--output-dir` | As for `snapshot`. Default output directory `reports/` |

## Field mapping

| Ledger field | Source |
|---|---|
| `schema`, `schema_version` | `strategy_trial_ledger`, `1.0` |
| `run_id`, `strategy_version` | the flags |
| `history_completeness` | the family's effective completeness: `complete`, `partial` (including a declared `complete` contradicted by a later import) or `unknown` |
| `selection_rule` | `selection_rule` of the chosen `selection_made` |
| `sharpe_unit`, `periods_per_year` | the `unit` and `periods_per_year` of the recorded run Sharpes. All must agree; `periods_per_year` is null for `per_period` unless every run records the same value |
| `effective_trials`, `effective_trials_method` | the family's latest effective `effective_trials_estimated`, else both null |
| `trials[].trial_id` | the trial ID |
| `trials[].date` | the trial's `occurred_at` date, else its `recorded_at` date |
| `trials[].params` | `{params_sha256, params_key_count}`, or the redacted values with `--include-params` |
| `trials[].sharpe` | the Sharpe value of the selected run (for the selected trial) or the latest effective `scored` run that is not a replay (else the latest `invalid_after_score` one). A replay never supplies it. Null when that run recorded none. A warning names a trial whose runs disagree |
| `trials[].selected` | true for the one selected trial |
| `trials[].discarded_reason` | the effective rejection's category and reason, for example `costs: ...`; null for the selected trial and for trials with no rejection |
| `holdout.period` | the holdout's declared period |
| `holdout.access_count` | the journal's count of recorded views with role `holdout` (or none) that overlap the holdout |
| `holdout.reused` | true when `access_count` is above 1, when the journal reports a reuse finding (`holdout_overlaps_seen_period`, `holdout_contained_in_seen_period`, `holdout_reused_across_branches`, `holdout_used_for_redesign`), or when access is not fully known. One plain view is not reuse |

Corrections and retractions apply as they do in every view: the latest effective version of each record is used.

## Which trials are listed

Every trial of the family is listed, so the raw count the auditor reads is the number of trials tried. Replays do not add trials. A trial with no scored run (never run, or only `failed_pre_score`), or whose scored run recorded no Sharpe, has no Sharpe: it is listed with `sharpe` null and `discarded_reason` `no scored run recorded` unless a rejection names it, counted as `unscored_trials_listed` in the printed summary, and a warning says the auditor will report the Deflated Sharpe as not tested. A rejected trial stays in the list with its `discarded_reason`.

The Sharpe of a trial comes from its latest effective non-replay run with status `scored`, else its latest non-replay `invalid_after_score` run. A replay repeats a run and never replaces its Sharpe. For the selected trial it is the run named by `selected_run_id`; if that run is not an effective scored run the export is refused as `selection_unscored`. The rejection and the selection used are the latest effective version of each.

The trial list is one family's. Holdout access is judged across the whole hypothesis lineage. When the lineage reaches other families after a pivot, their trials are not listed, so `history_completeness` is exported as `partial` with a warning even if the family is declared complete.

## File name

`strategy_trial_ledger_<journal_id>_<family_id>_<asof8>_<digest>.json`, where `<digest>` is the first 12 hex characters of the SHA-256 of the file. Exports with different `--run-id`, selectors or `--include-params` therefore never replace each other, which keeps a manifest's SHA-256 valid. The file is written to a temporary name and renamed. Exporting identical content again is a no-op. An existing file at the target path with other content is an error (exit 1).

## Refusals (exit code 2, nothing written)

| Code | Cause |
|---|---|
| `input_invalid` | `--run-id` or `--strategy-version` out of range |
| `family_required`, `reference_unresolved` | several families and no `--family`, or a name that does not resolve |
| `selection_required` | no effective `selection_made` in the family at that prefix |
| `selection_ambiguous` | more than one selected trial and no `--selection-id` |
| `selection_unscored` | the selected run is not an effective scored run, or the selected trial is not a trial of the family |
| `holdout_required` | no holdout with role `holdout`, or several and no `--holdout-id` |
| `sharpe_unit_unknown` | no listed trial has a recorded Sharpe |
| `sharpe_unit_mixed` | the recorded Sharpes use several units, or several `periods_per_year` |

A journal that is not initialized, damaged or locked exits 1 as in every other command.

## What the export does not say

- A ledger with `history_completeness` other than `complete` is valid. The auditor reports the trial count and Deflated Sharpe as not tested.
- Unknown holdout access (no complete holdout-access declaration, a view without a period, or a scored run without a period) is exported as `reused: true`, with a warning on stderr. The auditor contract has no unknown, and fresh cannot be shown.
- The raw trial count is not the number of independent trials. Supply an effective-trials estimate with its method through `effective_trials_estimated`; the auditor checks it against the raw count. An estimate whose `base_trial_count` differs from the number of scored trials in the ledger is left out (both fields null) with a warning, so a stale estimate never shrinks the trial count. More than 5000 trials draw a warning, because the auditor rejects a longer list.
- The file is evidence, not a verdict. Add it to the audit manifest with its SHA-256; the auditor decides.
