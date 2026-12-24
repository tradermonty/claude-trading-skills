# Trial Ledger Export (`strategy_trial_ledger` 1.0)

`journal.py export-ledger` writes the file that `trading-strategy-auditor` reads for check A6 (role `trial_ledger`). The consumer is `parse_trial_ledger` in `skills/trading-strategy-auditor/scripts/auditor_imports.py`; this export meets it exactly and adds no keys. The field list is also in the auditor's `references/evidence-import-schemas.md`.

The export is a pure function of a verified prefix of the log (`--as-of` picks the prefix). It never estimates effective trials, never converts a Sharpe unit and never chooses a winner.

## Arguments

| Flag | Rule |
|---|---|
| `--journal`, `--run-id`, `--strategy-version` | Required. `--run-id` follows the manifest rule `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$`. `--strategy-version` is 1-200 characters. Both must equal the audit manifest values, or the auditor quarantines the ledger. `--strategy-version` must also equal the `strategy_version` the selected run recorded, when it recorded one |
| `--family` | ID or alias. Optional only when the journal has exactly one family |
| `--selection-id` | Optional only when the family's effective selections name exactly one trial |
| `--holdout-id` | Optional. The holdout is the one named by the selected trial's revision in `evaluation_protocol.holdout_id`; a different `--holdout-id` is refused. Without a protocol holdout, name one when the family has several. The holdout's hypothesis must be the selected hypothesis or an ancestor |
| `--as-of`, `--include-params`, `--output-dir` | As for `snapshot`. Default output directory `reports/` |

## Field mapping

| Ledger field | Source |
|---|---|
| `schema`, `schema_version` | `strategy_trial_ledger`, `1.0` |
| `run_id`, `strategy_version` | the flags |
| `history_completeness` | the family's effective completeness: `complete`, `partial` (including a declared `complete` contradicted by a later import) or `unknown` |
| `selection_rule` | `selection_rule` of the chosen `selection_made` |
| `sharpe_unit`, `periods_per_year` | the `unit` and `periods_per_year` of the recorded run Sharpes. All units must agree. `periods_per_year` must agree where recorded: two known values (12 and 252) are refused. It is null when no run records it |
| `effective_trials`, `effective_trials_method` | the family's latest effective `effective_trials_estimated`, else both null |
| `trials[].trial_id` | the trial ID |
| `trials[].date` | the trial's `occurred_at` date, else its `recorded_at` date |
| `trials[].params` | `{params_sha256, params_key_count}`, or the redacted values with `--include-params` |
| `trials[].sharpe` | see "Which Sharpe" |
| `trials[].selected` | true for the one selected trial |
| `trials[].discarded_reason` | the effective rejection's category and reason, for example `costs: ...`. Without a rejection: `no scored run recorded` (only failed runs), `Sharpe withheld: ...` (see below) or `no Sharpe recorded`. Null for the selected trial and for trials with a usable Sharpe |
| `holdout.period` | the holdout's declared period |
| `holdout.access_count` | the journal's count of recorded views with role `holdout` (or none) that overlap the holdout |
| `holdout.reused` | true when `access_count` is above 1, when the journal reports a reuse finding (`holdout_overlaps_seen_period`, `holdout_contained_in_seen_period`, `holdout_reused_across_branches`, `holdout_used_for_redesign`), or when access is not fully known. One plain view is not reuse |

Corrections and retractions apply as they do in every view: the latest effective version of each record is used.

## Which trials are listed

Every trial of the family is listed, so the raw count the auditor reads is the number of trials tried. Replays do not add trials. A trial with no usable Sharpe is listed with `sharpe` null, counted as `unscored_trials_listed` in the printed summary, and a warning says the auditor will report the Deflated Sharpe as not tested. A rejected trial stays in the list with its `discarded_reason`.

## Which Sharpe

- **Selected trial:** the Sharpe of the run named by `selected_run_id`. The export is refused when that run is not an effective `scored` run, when it is an unverified replay (`selection_unverified_replay`), or when the trial carries an `invalid_data` rejection.
- **Other trials:** the latest effective `scored` run that is not a replay. A replay stands in only when the journal verifies it as identical to its base. A warning names a trial whose scored runs disagree.
- **Withheld:** a trial with only `invalid_after_score` results, an `invalid_data` rejection, or only unverified replays is listed with `sharpe` null, so an invalid result never feeds the Deflated Sharpe.
- A trial with no scored run, or whose scored run recorded no Sharpe, also has `sharpe` null.

The rejection and the selection used are the latest effective version of each.

The trial list is one family's. Holdout access is judged across the whole hypothesis lineage. When the lineage reaches other families after a pivot, their trials are not listed, so `history_completeness` is exported as `partial` with a warning even if the family is declared complete.

## File name

`strategy_trial_ledger_<journal_id>_<family_id>_<asof8>_<digest>.json`, where `<digest>` is the first 12 hex characters of the SHA-256 of the file. Exports with different `--run-id`, selectors or `--include-params` therefore never replace each other, which keeps a manifest's SHA-256 valid. The file is written to a temporary name and renamed. Exporting identical content again is a no-op. An existing file at the target path with other content is an error (exit 1).

## Refusals (nothing written)

Exit code 1, as in every command: the log has a torn tail (run `repair --truncate-torn-tail`), `validate` reports a rule violation, the journal is not initialized, damaged or locked, or the output path is taken (`output_conflict`).

Exit code 2:

| Code | Cause |
|---|---|
| `input_invalid` | `--run-id` or `--strategy-version` out of range |
| `family_required`, `reference_unresolved` | several families and no `--family`, or a name that does not resolve |
| `selection_required` | no effective `selection_made` in the family at that prefix |
| `selection_ambiguous` | more than one selected trial and no `--selection-id` |
| `selection_unscored` | the selected run is not an effective scored run, or the selected trial is not a trial of the family |
| `selection_unverified_replay` | the selected run is an unverified replay |
| `strategy_version_mismatch` | `--strategy-version` differs from the selected run's recorded version |
| `holdout_required`, `holdout_mismatch` | no unique holdout, or one that is not the selected trial's own |
| `sharpe_unit_unknown` | no listed trial has a usable Sharpe |
| `sharpe_unit_mixed` | the Sharpes use several units, or several `periods_per_year` |

## What the export does not say

- A ledger with `history_completeness` other than `complete` is valid. The auditor reports the trial count and Deflated Sharpe as not tested.
- Unknown holdout access (no complete holdout-access declaration, a view without a period, or a scored run without a period) is exported as `reused: true`, with a warning on stderr. The auditor contract has no unknown, and fresh cannot be shown.
- The raw trial count is not the number of independent trials. Supply an effective-trials estimate with its method through `effective_trials_estimated`; the auditor checks it against the raw count. An estimate whose `base_trial_count` differs from the number of scored trials in the ledger is left out (both fields null) with a warning, so a stale estimate never shrinks the trial count. More than 5000 trials draw a warning, because the auditor rejects a longer list.
- The file is evidence, not a verdict. Add it to the audit manifest with its SHA-256; the auditor decides.

## Known limits

The export does not detect the following. Each was weighed and left out because the check adds complexity for little benefit, or because the unchecked direction is the conservative one.

- **Stale estimate:** an estimate is dropped only when its `base_trial_count` no longer matches the scored trial count. A changed score with an unchanged count is not detected. The estimate is the user's declaration, and the auditor checks it against the raw count.
- **Repeated holdout views:** the `holdout_viewed_repeatedly` finding does not by itself set `reused`. Reuse comes from the access count and the other reuse findings.
- **Completeness:** `history_completeness` is the user's declaration. Trials that predate `covers_since` and records back-filled after `--as-of` do not lower it to `partial`.
- **Never-run trials:** a registered trial with no run stays in the list with `sharpe` null. Counting registered trials is the conservative direction for the trial count.
- **Redaction:** free text, labels and `--include-params` values go through the journal's standard redaction only. Short account IDs, named secrets and numeric values under ID-like keys can pass, and `--run-id` or `--strategy-version` is not screened. Do not put such values in the journal.
- **Publishing:** the file is written to a temporary name and renamed. A file or symlink created at the target path in that instant is not detected. Exporting is a single-user local step.
- **Size:** more than 5000 trials draws a warning and is still written. The auditor rejects such a file. A file above the auditor's 16 MiB limit is not checked.
