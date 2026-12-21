# Counting Rules

Counts are reported per family and per hypothesis, as of the chosen prefix of the log. They are transparency aids. **Raw counts are not statistically independent trials**, and the journal never estimates effective trials. It only stores a user-supplied estimate with its method.

| Count | Definition |
|---|---|
| `attempted_runs` | every effective `run_recorded` |
| `failed_attempts` | runs with status `failed_pre_score`. Visible, never scored |
| `scored_trials` | distinct trials with at least one `scored` or `invalid_after_score` run, so every result that informed selection is retained |
| `valid_scored_trials` | scored trials minus those whose scored runs are all `invalid_after_score` or that carry an effective `invalid_data` rejection |
| `exact_replays` | runs naming `replay_of_run_id` that are verified identical |
| `unverified_reruns` | replays that could not be verified identical |
| `discarded_variants` | trials with an effective variant-scope rejection |
| `undecided_scored_trials` | scored, not selected, not rejected |
| `selected` | selected trial IDs |
| `by_origin` | scored trials by `grid_cell`, `manual`, `ai_assistant`, `optimizer`, `portfolio_weight_search`; each counts like a grid cell |
| `budget` | `declared`, `used` (scored trials), `remaining`, `over_budget_by`, `exhausted`, `source`. An undeclared budget is `null`, never infinite |

Each scored grid cell is its own `trial_registered` plus `run_recorded`. Metrics cannot hold lists, so a grid cannot hide inside one record.

## Runs on an existing trial

A trial's declared `data_period` and `data_fingerprint` are binding. When the trial declares none, the first scored run that names one binds later runs and counts as the trial's own value everywhere else too: the variation checks below and the `--tried-params` match. A contemporaneous run that differs is rejected (`run_differs_from_trial`): register a new trial with a `variation_kind`. A retrospective run with a null period inherits the trial's declared value, otherwise its period is unknown. The first scored run of a trial is free. Any later `scored` or `invalid_after_score` run must name `replay_of_run_id` (`second_score_without_replay`).

A replay is **identical** only when both runs have non-null equal code fingerprint, data fingerprint and data period, and exactly equal metrics and Sharpe. Anything else is `not_verified`, with a `replay_mismatch` finding when a compared value differs. A replay stays a run of the same trial: the ten-variant example has 11 attempted runs and 10 trials.

## Seed, dataset, rule and period changes

- A period or data fingerprint a trial leaves open is fixed by its first scored run and counts as the trial's own in these checks. A derived trial that also leaves it open is compared at selection time. An open period on a trial with no scored run (no run, or only `failed_pre_score`) is unknown, not a difference.
- A trial with `derived_from_trial_id` whose `seed`, `data_fingerprint`, `rule_fingerprint` or `data_period` differs from its source needs a `variation_kind`: `parameter`, `seed_robustness`, `seed_selection`, `dataset_change`, `rule_change`, `period_change` or `portfolio_weight`. Otherwise it is rejected (`unclassified_variation`).
- A contemporaneous `selection_made` is rejected when trials in the family share `params_sha256` but differ in seed, data, rule or period without a `variation_kind`. A retrospective capture of a legacy selection is recorded and reported as the finding `unclassified_variation_in_selection`.
- A selected `seed_selection` or `period_change` trial raises `selection_on_nuisance_dimension`.

## Partial history

Completeness comes from the family's latest effective `history_scope_declared`. No declaration means `unknown`.

The latest effective declaration is the one whose deciding fields were set last. The deciding fields are `family_id`, `trials_completeness`, `holdout_access_completeness` and `covers_since`. A declaration ranks at its own sequence number, or at the sequence number of the latest correction that changed a deciding field. A correction that changes only `note` does not change which declaration wins.

A `complete` declaration covers the log up to its **coverage boundary** and all records in the **same import batch** as that boundary, including dated and undated runs in either order. The boundary is the event that last set the deciding fields: the declaration itself, or the latest correction that changed one of them. A correction that changes a deciding field therefore moves the boundary to the correction, so the corrected declaration covers what was recorded before it. A note-only correction leaves the boundary where it was and never removes a `completeness_contradicted` finding.

Only a batch after the boundary can contradict that declaration. A newly imported retrospective run with no occurrence date or a date on or after `covers_since` downgrades completeness to `partial` and raises `completeness_contradicted`. The journal uses sequence numbers to distinguish batches recorded in the same second.

After a date correction, this check uses the run's corrected occurrence date and its original import batch. An as-of snapshot before the correction still uses the earlier date.

When completeness is not `complete`, **every count** is reported as `{"observed_lower_bound": n, "total": "unknown"}` and `budget.remaining` is `null` with the reason `history_incomplete`. A bare total never appears.

## Predeclaration

Applies to revisions, holdouts, scope, budget, selection rule and stop criteria.

| Record | Label |
|---|---|
| contemporaneous | `before_results` when written earlier in the log (by `seq`, not by the one-second `recorded_at`) than the family's first scored run, otherwise `after_results` |
| retrospective with `occurred_at` | `claimed_before_results` or `claimed_after_results`, compared with the results' `occurred_at` |
| retrospective without `occurred_at` | `unknown` |

The journal tracks exposure separately from effective trial counts. Every previously scored version, including `invalid_after_score`, keeps its own sequence number and occurrence date in each family the trial has belonged to. A later retraction, downgrade to `failed_pre_score` or move between families cannot make an earlier result-driven revision look predeclared. If a correction first adds a score, exposure starts at the correction's sequence number.

A retrospective record is never labelled `before_results` or `after_results`; those names are reserved for what the log itself proves.

The declared budget comes from the family's latest effective revision that declares a `trial_budget`, by the same rule: a revision ranks where its own correction chain last set its budget or re-pointed it to a hypothesis of another family. A correction of another revision field does not make an older budget win. Moving a hypothesis to another family with a `hypothesis_declared` correction does not re-rank its revisions: they keep the rank of their own events in the new family. Family and hypothesis status and the effective-trials estimate are selected the same way; [event-schema.md](event-schema.md) lists the deciding fields.

A budget overrun never refuses an event. Views show `exhausted`, `over_budget_by` and the blocker `budget_exhausted`.
