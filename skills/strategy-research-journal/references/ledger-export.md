# Trial Ledger Export (`strategy_trial_ledger` 1.0)

`journal.py export-ledger` writes the file that `trading-strategy-auditor` reads for check A6 (role `trial_ledger`). The consumer is `parse_trial_ledger` in `skills/trading-strategy-auditor/scripts/auditor_imports.py`; this export meets it exactly and adds no keys. The field list is also in the auditor's `references/evidence-import-schemas.md`.

The export is a pure function of a verified prefix of the log (`--as-of` picks the prefix). It never estimates effective trials, never converts a Sharpe unit and never chooses a winner. Free text and parameters are redacted: credentials, e-mail addresses, user paths, long digit runs, short account IDs such as `U1234567` and `client_secret=...` assignments never appear. With `--include-params`, numeric values under credential or ID-like keys (`account_id`) are masked.

## Arguments

| Flag | Rule |
|---|---|
| `--journal`, `--run-id`, `--strategy-version` | Required. `--run-id` follows the manifest rule `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$`. `--strategy-version` is 1-200 characters. Both must equal the audit manifest values, or the auditor quarantines the ledger. A value that looks like an account ID or a credential is refused. `--strategy-version` must also equal the `strategy_version` the selected run recorded, when it recorded one |
| `--family` | ID or alias. Optional only when the journal has exactly one family |
| `--selection-id` | Optional only when the family's effective selections name exactly one trial |
| `--holdout-id` | Optional. The holdout is the one named by the selected trial's revision in `evaluation_protocol.holdout_id`; a different `--holdout-id` is refused. Without a protocol holdout, name one when the family has several. The holdout's hypothesis must be the selected hypothesis or an ancestor |
| `--as-of`, `--include-params`, `--output-dir` | As for `snapshot`. Default output directory `reports/` |

## Field mapping

| Ledger field | Source |
|---|---|
| `schema`, `schema_version` | `strategy_trial_ledger`, `1.0` |
| `run_id`, `strategy_version` | the flags |
| `history_completeness` | the family's effective completeness, lowered to `partial` with a warning when the hypothesis lineage spans other families, when a listed trial predates the declared `covers_since`, or when retrospective trial or run records were back-filled after `--as-of` |
| `selection_rule` | `selection_rule` of the latest effective `selection_made` |
| `sharpe_unit`, `periods_per_year` | the `unit` and `periods_per_year` of the recorded run Sharpes. All units must agree. `periods_per_year` must agree where recorded: two known values (12 and 252) are refused. It is null for `per_period` when no run records it |
| `effective_trials`, `effective_trials_method` | the family's latest effective `effective_trials_estimated`, only while it still describes the exported trials; else both null |
| `trials[].trial_id` | the trial ID |
| `trials[].date` | the trial's `occurred_at` date, else its `recorded_at` date |
| `trials[].params` | `{params_sha256, params_key_count}`, or the redacted values with `--include-params` |
| `trials[].sharpe` | see "Which Sharpe" |
| `trials[].selected` | true for the one selected trial |
| `trials[].discarded_reason` | the latest effective rejection's category and reason, for example `costs: ...`. Without a rejection: `no scored run recorded` (only failed runs), `Sharpe withheld: ...` (see below) or `no Sharpe recorded`. Null for the selected trial and for trials with a usable Sharpe |
| `holdout.period` | the holdout's declared period |
| `holdout.access_count` | the journal's count of recorded views with role `holdout` (or none) that overlap the holdout |
| `holdout.reused` | true when `access_count` is above 1, when the journal reports a reuse finding (`holdout_overlaps_seen_period`, `holdout_contained_in_seen_period`, `holdout_reused_across_branches`, `holdout_used_for_redesign`, `holdout_viewed_repeatedly`), or when access is not fully known. One plain view is not reuse |

Corrections and retractions apply as they do in every view: the latest effective version of each record is used.

## Which trials are listed

A trial is listed when it has at least one run. A trial that was registered but never run was not tried: it is left out, counted as `never_run_trials_left_out` in the printed summary, and a warning says so. A trial whose runs all failed before scoring is listed, because an attempt was made. Replays never add trials. A rejected trial stays in the list with its `discarded_reason`.

## Which Sharpe

- **Selected trial:** the Sharpe of the run named by `selected_run_id`. The export is refused when that run is not an effective `scored` run, when it is an unverified replay (`selection_unverified_replay`), or when the trial carries an `invalid_data` rejection.
- **Other trials:** the latest effective `scored` run that is not a replay. A replay stands in only when the journal verifies it as identical to its base. A warning names a trial whose scored runs disagree.
- **Withheld:** a trial with only `invalid_after_score` results, an `invalid_data` rejection, or only unverified replays is listed with `sharpe` null, so an invalid result never feeds the Deflated Sharpe.
- A trial with no scored run, or whose scored run recorded no Sharpe, also has `sharpe` null. Every trial with a null Sharpe is counted as `unscored_trials_listed`, and a warning says the auditor will report the Deflated Sharpe as not tested.

## Effective-trials estimate

The estimate is exported only when it still describes the ledger: its `base_trial_count` equals the number of trials with a scored run, and the family's original scored results (trial IDs, run IDs, statuses and Sharpe values, replays left out) are unchanged since the estimate was recorded. Otherwise both fields are null with a warning, so a stale estimate never shrinks the trial count. An estimate outside 2 to the exported count is exported with a warning; the auditor does not test the Deflated Sharpe.

## File name and publishing

`strategy_trial_ledger_<journal_id>_<family_id>_<asof8>_<digest>.json`, where `<digest>` is the first 12 hex characters of the SHA-256 of the file. Exports with different `--run-id`, selectors or `--include-params` therefore never replace each other, which keeps a manifest's SHA-256 valid. The file is written under a temporary name, synced, and published with a hard link that fails when anything already exists at the path. Exporting identical content again is a no-op. Existing content that differs, or anything that is not a regular file such as a symlink, is an error (exit 1) and is never replaced.

## Refusals (nothing written)

Exit code 1, as in every command: the log has a torn tail (run `repair --truncate-torn-tail`), `validate` reports a rule violation, the journal is not initialized, damaged or locked, or the output path is taken (`output_conflict`).

Exit code 2:

| Code | Cause |
|---|---|
| `input_invalid` | `--run-id` or `--strategy-version` out of range or sensitive-looking |
| `family_required`, `reference_unresolved` | several families and no `--family`, or a name that does not resolve |
| `selection_required` | no effective `selection_made` in the family at that prefix |
| `selection_ambiguous` | more than one selected trial and no `--selection-id` |
| `selection_unscored` | the selected run is not an effective scored run, or the trial is not in the family or has no run |
| `selection_unverified_replay` | the selected run is an unverified replay |
| `strategy_version_mismatch` | `--strategy-version` differs from the selected run's recorded version |
| `holdout_required`, `holdout_mismatch` | no unique holdout, or one that is not the selected trial's own |
| `sharpe_unit_unknown` | no listed trial has a usable Sharpe |
| `sharpe_unit_mixed` | the Sharpes use several units, or several `periods_per_year` |
| `ledger_too_large` | more than 5000 trials, or a file above the auditor's 16 MiB limit |

## What the export does not say

- A ledger with `history_completeness` other than `complete` is valid. The auditor reports the trial count and Deflated Sharpe as not tested.
- Unknown holdout access (no complete holdout-access declaration, a view without a period, or a scored run without a period) is exported as `reused: true`, with a warning on stderr. The auditor contract has no unknown, and fresh cannot be shown.
- The raw trial count is not the number of independent trials. Supply an effective-trials estimate with its method through `effective_trials_estimated`.
- The file is evidence, not a verdict. Add it to the audit manifest with its SHA-256; the auditor decides.
