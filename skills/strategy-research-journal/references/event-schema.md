# Event Schema (`strategy_research_journal_event` 1.0)

The journal is a local append-only JSONL log, `events.jsonl`, inside the directory named by `--journal`. Line 1 is `journal_initialized`; a stored log that is empty or does not start with it is refused by every reader (`journal_not_initialized`, exit code 1 like any store or integrity error, for reads and for `append` alike), while `init` and `repair` work on the raw file. Every line is one canonical JSON object. Readers refuse any other `schema_version`.

## Envelope

| Field | Rule |
|---|---|
| `schema`, `schema_version` | `strategy_research_journal_event`, `1.0` |
| `seq` | writer-assigned, contiguous from 1 |
| `batch` | writer-assigned `{id, index, size}`; one `append` is a batch of size 1 |
| `event_id` | caller-chosen or `ev-` plus 24 hex characters of `content_sha256`. A writer-filled `base_trial_count` is left out of that hash |
| `type` | one of the types below |
| `recorded_at` | writer-assigned UTC `YYYY-MM-DDTHH:MM:SSZ`, never decreasing |
| `occurred_at` | `YYYY-MM-DD` or a UTC datetime, never later than `recorded_at`. `append` defaults it to `recorded_at`. `import` leaves an omitted value `null`, which means unknown |
| `capture` | writer-assigned: `contemporaneous` (`append`) or `retrospective_import` (`import`). Callers cannot set it |
| `actor` | `{kind: human, ai_assistant, automation or unknown, label: ID or null}` |
| `source` | `{kind: manual_entry, backtester_output, plan_import or journal_import, tool, tool_version}` |
| `supersedes`, `correction_reason` | a correction or retraction of an earlier event; the reason is required |
| `payload` | per type, see below. Unknown keys are rejected. An `extra` object is kept verbatim and never rendered |
| `content_sha256` | hash of the canonical content after defaults are applied |
| `prev_line_sha256`, `line_sha256` | hash chain; 64 zeros before line 1 |

Writer fields in an input file are dropped and reassigned. An input `content_sha256` must equal the recomputed value. Feeding the journal's own `events.jsonl` to `import` is therefore a no-op.

## IDs

- Entity IDs and `event_id`: `^[a-z0-9][a-z0-9_-]{0,63}$`.
- `run_id` uses the manifest rule `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$`, for example `BT-2026.05:r3`.
- Uniqueness is checked across every entity kind on a normalized key: case-folded, with runs of space, underscore and hyphen collapsed to one hyphen. `t_01` and `t-01` conflict, and so do `BT-2026.05:r3` and `bt-2026.05:r3`.
- Types without an ID field of their own (`alias_added`, `history_scope_declared`, `family_unblocked`, `question_resolved`) are keyed by their `event_id`. That key goes through the same uniqueness check, so such an event cannot reuse an existing entity ID (`id_conflict`).
- Display names and aliases are free text of 1-120 characters, unique on the same key. IDs are never reused or renamed. A new name is an `alias_added` event, so renaming cannot reset history.

## Types

`*` marks a required field.

| Type | Payload |
|---|---|
| `journal_initialized` | `journal_id*`, `title*`. Written by `init` only |
| `family_declared` | `family_id*`, `name*`, `mechanism*`. One family is one economic mechanism |
| `alias_added` | `target_id*` (family or hypothesis), `alias*` |
| `hypothesis_declared` | `hypothesis_id*`, `family_id*`, `name*`, `parent_hypothesis_id` (same family) |
| `revision_declared` | `revision_id*`, `hypothesis_id*`, `parent_revision_id`, `content*`, `change`. A revision with a parent needs `change`: `reason*`, `triggering_event_ids*` (empty only with `trigger_note`), `affected_trial_ids*`, `declared_kinds*` |
| `history_scope_declared` | `family_id*`, `trials_completeness*`, `holdout_access_completeness*` (`complete`, `partial` or `unknown`), `covers_since*`, `note`. The latest effective declaration wins (see "Which record wins" below) |
| `holdout_declared` | `holdout_id*`, `family_id*`, `hypothesis_id`, `role*` (`holdout` or `validation`), `period*`, `data_fingerprint` |
| `trial_registered` | `trial_id*`, `revision_id*`, `params*`, `origin*`, `derived_from_trial_id`, `variation_kind`, `rule_fingerprint`, `seed`, `data_fingerprint`, `data_period`, `batch_label` |
| `run_recorded` | `run_id*`, `trial_id*`, `status*` (`scored`, `failed_pre_score`, `invalid_after_score`), `metrics`, `sharpe`, `strategy_version`, `ticket_id`, `code_fingerprint`, `data_fingerprint`, `data_period`, `replay_of_run_id`, `failure_note`, `evidence` |
| `holdout_viewed` | `view_id*`, `holdout_id`, `period`, `purpose*`, `run_id`, `hypothesis_id*`. Every view counts and is never deduplicated by content. A `period` disjoint from the named holdout is rejected (`view_period_outside_holdout`) |
| `selection_made` | `selection_id*`, `family_id*`, `hypothesis_id*`, `selected_trial_id*`, `selected_run_id*`, `selection_rule*`, `candidate_trial_ids*`, `rationale` |
| `variant_rejected` | `rejection_id*`, `scope*` (`variant`, `hypothesis`, `family`), `target_ids*`, `category*`, `reason`, `evidence_event_ids`, `reopen_criteria` |
| `reopened` | `reopen_id*`, `rejection_id*`, `criteria_met*`, `evidence_event_ids` |
| `paused`, `resumed`, `archived` | `decision_id*`, `target_id*`, `reason*` |
| `pivoted` | `decision_id*`, `from_hypothesis_id*`, `to_hypothesis_id*`, `reason*`, `triggering_event_ids`. A decision edge, never a lineage edge |
| `frozen` | `decision_id*`, `revision_id*`, `reason*`. A later trial on the revision raises `trial_after_freeze` |
| `family_blocked` | `block_id*`, `family_id*`, `anchor_trial_id`, `blocker*`, `category*` |
| `family_unblocked` | `block_id*`, `reason*` |
| `effective_trials_estimated` | `estimate_id*`, `family_id*`, `value*` (number >= 1), `method*` (1-200 characters), `base_trial_count` (writer-computed). User-supplied; the journal never computes it |
| `question_opened`, `question_resolved` | `question_id*`, `text*`, `target_id` / `question_id*`, `resolution*` |
| `note` | `note_id*`, `target_id`, `text*` |
| `event_retracted` | empty payload; the envelope carries `supersedes*` and `correction_reason*` |

`plan_linked` (quant-method-selector plan linking) is not part of this increment.

### Revision `content`

`hypothesis*`, `mechanism*`, `falsifier*`, `objective*` (`primary_metric`, `direction`), `comparator`, `evaluation_protocol` (`validation_scheme`, `selection_rule`, `holdout_id`, `cost_model`), `data` (`universe`, `dataset_label`, `period`), `search` (`trial_budget`, `trial_definition`, `planned_grid`), `stop_criteria`. Every revision stores the full before and after state; the diff is computed.

### Run `evidence`

At most 20 items of `{role, path, sha256, bytes, description}`. `path` must be relative and free of `..`; absolute and home-directory paths are rejected. `append --hash-evidence-root DIR` hashes the file with an lstat walk that refuses symlinks. File contents are never parsed or stored.

## Limits

Line 256 KiB. Log 64 MiB or 200,000 events. Batch 12,000 events. Text 1,000 characters (notes 2,000). `params` at most 16 KiB and depth 8. `metrics` at most 32 numeric or null values; lists, objects and rows are rejected, so raw data cannot be pasted in. Integers are capped at 10^12, except `seed`, which may reach 2^64-1.

## Corrections

An event with `supersedes` must have the same type (or be `event_retracted`), keep the same entity ID and supersede the latest version of the chain. The original line stays in the log. An as-of snapshot recorded before the correction shows the original values and reasons. Retracting an entity that other effective events still reference is refused with `retraction_has_dependents`. A stored line whose `supersedes` names no earlier event, or an event of another type, cannot come from the writer: every read reports it as `integrity_broken` with the line number.

### Which record wins

Four values come from one record chosen among several: a family's history scope, its effective-trials estimate, its trial budget, and the status of a family or hypothesis. In each case the **latest effective** record wins. Retracted records never take part.

A record ranks at the sequence number where its **deciding value** was last set. That is the original event when no correction changed the deciding value. Otherwise it is the latest correction that changed it. A correction that changes only other fields, such as a note or a reason, keeps the record's rank: it cannot make an older record win over a later one.

| Value | Record | Deciding value |
|---|---|---|
| history scope | `history_scope_declared` of the family | `family_id`, `trials_completeness`, `holdout_access_completeness`, `covers_since` |
| effective-trials estimate | `effective_trials_estimated` of the family | `family_id`, `value`, `method`, `base_trial_count` |
| trial budget | `revision_declared` that declares `content.search.trial_budget`, on a hypothesis of the family | `content.search.trial_budget` and the family of the revision's `hypothesis_id`, as set by the revision's own events. A correction of the hypothesis that moves it to another family does not re-rank its revisions |
| status | `paused`, `resumed` or `archived` naming the target | `target_id` |

Status is `paused`, `active` after `resumed`, or `archived`, from the winning decision, and `active` when no decision names the target. A budget's `source` is the winning revision. An as-of snapshot applies the same rule to the log as it stood at that time.

First-version and first-run conditions are judged at the position of the event being corrected: correcting the first revision or the first scored run after later ones exist is allowed, and a later replay never demotes the first run. A correction that would leave an existing selection, block, view or holdout pointing across families, or leave a selected run unscored, is refused with `correction_breaks_dependent`, so an invalid selection never stays silently valid. The same final-state check refuses a correction that would leave a later scored run of a trial without `replay_of_run_id`, give a hypothesis two root revisions, or create an unclassified variation among the trials a contemporaneous selection could see. `validate` evaluates these invariants on the final corrected state as well, and lists them with `final_state: true`.

Importing the same batch again is a no-op even when `base_trial_count` was left out and filled by the writer: the stored value is kept and compared. A different `value` or an explicitly different `base_trial_count` is still `conflicting_event_id`.
