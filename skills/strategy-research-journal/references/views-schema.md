# Views Schema

All views are versioned JSON with Markdown rendered from the JSON only. A view is a pure function of a verified prefix of the log. It never reads the wall clock, so the same prefix gives byte-identical output after a restart.

## As-of

`--as-of` takes `YYYY-MM-DDTHH:MM:SSZ` or `YYYY-MM-DD`; a bare date means up to and including `23:59:59Z` that day. The default is the last `recorded_at`. A record is included iff `recorded_at <= as_of`. `occurred_at` never decides inclusion, so a later but backdated record stays out. The header carries `as_of`, `last_seq_included`, `log_prefix_sha256` and `excluded_later_records`.

## Snapshot (`strategy_research_journal_snapshot` 1.0)

- `families[]`: ID, name, aliases, status, completeness, `counts` (including `budget`), `holdouts[]` with access and freshness and findings, seen periods.
- `hypotheses[]`: lineage, status, seen periods (own, inherited, all), counts, `revisions[]` with predeclaration and a diff summary, and `trials[]` with the parameter digest, runs, status, rejection and reopen criteria.
- `timeline[]`: sequence, `recorded_at`, `occurred_at`, capture, type, entity, a redacted summary and the flags `retrospective`, `backdated` (`occurred_at` more than 24 hours before `recorded_at`), `corrected` and `superseded`.
- `integrity` (`status`, `torn_lines_excluded`, `torn_fragment_bytes`), `corrections[]`, `rejection_summary` (`by_category`, `legacy_unrecorded`, `items`), `blockers[]`, `findings[]`, `next_question`.
- `plan_contradictions[]` and `plan_differences[]` are empty until plan linking arrives.

With `--family`, the snapshot keeps only what relates to that family: its blockers, its open questions for `next_question`, its rejections, and a timeline that includes its selections, views, rejections and decisions. A record that relates to several families, such as a rejection with targets in two, appears in each. Records with no family (an untargeted question) stay in every scope. One shared relation helper, `State.families_of`, decides this for the timeline, corrections, rejection summary, blockers and next question.

Markdown order: Summary, Counts, Holdout protection, Revision diffs, Rejections, Blockers and findings, Next question, Timeline.

## Revision diff (`strategy_research_journal_diff` 1.0)

The diff compares revision `content` key by key and maps each changed path to a class:

| Class | Paths |
|---|---|
| `economic_hypothesis` | `hypothesis`, `mechanism`, `falsifier` |
| `objective` | `objective.*` |
| `evaluation_protocol` | `comparator`, `evaluation_protocol.*`, `stop_criteria` |
| `data` | `data.*` |
| `search` | `search.*` |

Parameter changes are trial-level and do not appear in a revision diff. The output also carries the reason, the triggering events, the affected trials, `after_results_seen` and `after_holdout_seen` (`yes`, `no` or `unknown`), the predeclaration of both revisions, `declared_kinds_mismatch` and the revision path.

## Queries (`strategy_research_journal_query` 1.0)

| Flag | Answers |
|---|---|
| `--family X`, `--hypothesis X` (ID or alias) | status, counts, blockers |
| `--trial T` | runs, rejection, reopen criteria, inherited seen periods |
| `--tried-params FILE [--family X] [--data-period S..E] [--data-fingerprint V]` | "Have we tried this before?" `exact` is the same parameter digest (and the same period and fingerprint when those flags are given). Other matches are listed under `same_params_other_context`. Searches every alias and branch |
| `--rejected [--category costs]` | "Which rejected variants failed on cost?" Legacy rejections are listed apart under `legacy_unrecorded` |
| `--open-questions` | unresolved questions |

A `--family` name that does not resolve is rejected (exit 2) in every query mode. With `--trial` or `--hypothesis`, an entity of another family is rejected the same way (`family_mismatch`).

Parameters are shown as `params_sha256` and a key count. `--include-params` adds the values to JSON output only, never to Markdown. The trial is looked up by the ID you gave, before display redaction. Values pass through the same redaction, and every value under a key that names a credential (`api_key`, `password`, `authorization`, `access_key`, `private_key` and similar anywhere in the key; `pass`, `pwd`, `passwd`, `passphrase` as a whole key segment; and any key segment that starts or ends with `token` or `secret`, so `tokens`, `auth_tokens`, `mysecret`, `apitoken`, `tokenSecret` and `refresh-token` are masked, at any depth) is replaced whole by `[REDACTED]`. The only exclusions are the exact keys `tokenizer`, `tokenize`, `tokenized`, `max_tokens`, `n_tokens`, `num_tokens`, `token_count`, `max_new_tokens`, `tokens_per_second`, `tokenization`, `secretary` and `secretariat`. Other keys are kept.

## Next question

The first match in this order, each with a code and a fixed text: `integrity`, `open_question`, `holdout_access_unknown`, `holdout_contamination`, `budget_exhausted`, `undecided_scored_trials`, `legacy_unrecorded`, `history_incomplete`, then `none`.

## Findings

`holdout_*`, `pivot_retracted_seen_periods_kept`, `pivot_corrected_seen_periods_kept` and `view_corrected_or_retracted_seen_periods_kept`, `membership_corrected_seen_periods_kept`, `trial_period_corrected_seen_periods_kept` (see holdout-protection), `completeness_contradicted`, `replay_mismatch`, `trial_after_freeze`, `corrected_after_selection`, `selection_on_nuisance_dimension`, `unclassified_variation_in_selection`, `declared_kinds_mismatch`.

## Redaction

Every view passes through redaction: authorization and bearer values, assigned secrets, e-mail addresses, home-directory paths, account-like IDs and runs of 8 or more digits. Hash and enum fields are exempt except for credential patterns. No command reads evidence file contents.
