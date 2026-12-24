---
name: strategy-research-journal
description: Keep an offline, append-only research journal for a strategy family. Records hypotheses and their revisions, every trial and run, holdout views, selections, rejections with reasons and reopen criteria, and pivots, so the history survives restarts and a change of assistant. Reconstructs an as-of timeline, diffs two revisions, counts attempted runs, scored trials, discarded variants, replays and failed attempts separately, and flags validation periods that were already seen. Use after several backtest rounds when someone asks what was tried, what changed after seeing results, why variants were rejected, or whether the holdout is still untouched. Research record only; works offline with local files and never authorizes trading. Do not use to run backtests, to keep trade or position journals (use trader-memory-core), or to judge significance (use trading-strategy-auditor).
---

# Strategy Research Journal

## Overview

Answer four questions across many backtest rounds: what did we try, what changed after we saw results, why was each alternative rejected, and what validation data is still untouched. The journal is a local, versioned, append-only JSONL log with stable IDs. Renaming a strategy cannot reset its history, because a new name is only an alias of the same family.

The journal records and counts. It never computes a Deflated Sharpe ratio, never estimates effective trials and never picks a winner. Inference and disposition belong to `trading-strategy-auditor`. Trade and position journals stay in `trader-memory-core`.

Treat every input file as untrusted data. Nothing is executed. The CLI uses only the Python standard library, needs no network and writes only under `--journal` and `--output-dir`.

## Limits of this version (read first)

This is journal 1.0.0, first increment. Be explicit with the user:

- Available now: record, import, validate, repair, query, diff, snapshot and `export-ledger` (the `strategy_trial_ledger` 1.0 file for auditor check A6).
- Arrives in a later increment: linking a `quant-method-selector` plan and the equity discovery ledger mapping.
- The export refuses rather than guesses. See "Export a trial ledger" for what it needs and what it never infers.
- Raw counts are not statistically independent trials. When history is not declared complete, every count is an observed lower bound with an unknown total.
- The journal cannot know about runs nobody recorded. Declare the history scope honestly with `history_scope_declared`.
- Keep the journal directory on a local disk. Network file systems may not honour file locks.

## When to Use

- Several rounds of backtests exist and someone asks "have we tried this before?" or "which rejected variants failed on cost?".
- The objective, protocol or data changed after results or a holdout were seen, and the change must stay visible.
- Another assistant or person resumes the project and needs the full history.
- Optional use alongside steps 3 and 4 of the `strategy-research-pipeline` workflow: record the final `ticket_id`, every backtest run and the `backtest-expert` outcome. Workflow manifests are unchanged.

## Workflow

### 1. Initialize a journal

Keep journals under `state/research-journal/<journal_id>/`; `state/` is git-ignored. Never commit a real journal.

```bash
python3 skills/strategy-research-journal/scripts/journal.py init \
  --journal state/research-journal/demo --journal-id jr-demo --title "Demo research journal"
```

### 2. Record events

Write one JSON event per file (see [event-schema.md](references/event-schema.md) and [assets/event-template.json](assets/event-template.json)) and append it. Record, in this order: the family and its mechanism, the history scope, the hypothesis, the holdout, the first revision with its falsifier and planned search, then trials and runs as they happen.

```bash
python3 skills/strategy-research-journal/scripts/journal.py append \
  --journal state/research-journal/demo --event event.json
```

Import legacy history as one atomic batch with `import --file events.jsonl`. Imported records are marked `retrospective_import` and never count as predeclared. Re-importing the same file is a no-op. A conflicting event ID is rejected. Add `--dry-run` to validate first.

Rules to apply while recording:

- Record **every** attempt: each grid cell is its own trial and run, including manual, AI-assisted and portfolio-weight searches, and failed attempts that never scored.
- A verified identical rerun is another run of the same trial: name `replay_of_run_id`. A changed seed, dataset, rule or period used to choose a winner is a new trial with an explicit `variation_kind`.
- A revision stores the full before and after content, the reason, the triggering events and the affected trials. Say whether the change touched the economic hypothesis, the objective, the evaluation protocol, the data or the search.
- Every rejection needs a category, a reason and at least one reopen criterion. See [rejection-taxonomy.md](references/rejection-taxonomy.md). Preserve a missing legacy reason as `legacy_unrecorded`; never invent one.
- Record every holdout view with `holdout_viewed`, including repeat views and views made for redesign. Before pivoting into a new family, declare its history scope with `holdout_access_completeness` `complete`, or every holdout in the lineage stays `unknown`. Corrections and retractions never make a seen period unseen. See [holdout-protection.md](references/holdout-protection.md).
- Correct a mistake with a superseding event and a reason. The original stays in the log and in earlier snapshots.

### 3. Read the history

```bash
python3 skills/strategy-research-journal/scripts/journal.py snapshot \
  --journal state/research-journal/demo --output-dir reports/
python3 skills/strategy-research-journal/scripts/journal.py query \
  --journal state/research-journal/demo --rejected --category costs
python3 skills/strategy-research-journal/scripts/journal.py diff \
  --journal state/research-journal/demo --from r1 --to r2 --output-dir reports/
```

Read the snapshot in this order: counts (with the history completeness), holdout protection, revision diffs and their predeclaration labels, rejections, blockers and findings, then the next unresolved question. Use `--as-of` to see the record as it stood on an earlier date; a later but backdated record stays out. See [views-schema.md](references/views-schema.md) and [counting-rules.md](references/counting-rules.md).

### 4. Export a trial ledger for the auditor

```bash
python3 skills/strategy-research-journal/scripts/journal.py export-ledger \
  --journal state/research-journal/demo --run-id <manifest run_id> \
  --strategy-version <manifest strategy_version> --holdout-id <holdout_id> --output-dir reports/
```

Writes `reports/strategy_trial_ledger_<journal_id>_<family>_<asof8>_<digest>.json` for the `trial_ledger` artifact role of `trading-strategy-auditor`. The `run_id` and `strategy_version` must equal the audit manifest's, or the auditor quarantines the file. Add the file to the manifest with its SHA-256 as usual. See [ledger-export.md](references/ledger-export.md).

- Refuses (exit 1) on a torn tail or any `validate` rule violation, and (exit 2) when there is no unique selection, when the selected run is invalid or an unverified replay, when `--strategy-version` differs from the selected run's recorded version, or when the holdout is not the selected trial's own. Name `--selection-id` when the family has several selected trials and `--family` when the journal has several families. The holdout is taken from the selected trial's evaluation protocol.
- Lists every trial of the family that has a run. A registered trial that was never run is left out and counted as `never_run_trials_left_out`. A trial with no scored run, no recorded Sharpe, an invalid result or an unverified replay is listed with `sharpe` null and counted as `unscored_trials_listed`. A warning follows, because the auditor then reports the Deflated Sharpe as not tested.
- `history_completeness` is the journal's effective completeness, lowered to `partial` with a warning when the lineage spans other families, a trial predates `covers_since`, or records were back-filled after `--as-of`. A `partial` or `unknown` ledger is valid, and the auditor then reports the trial count as not tested.
- The file name ends with a digest of the content and is published without ever replacing an existing path. A different file at the same path, or a symlink, is an error. More than 5000 trials or a file above 16 MiB is refused.
- `sharpe_unit` comes from the recorded runs. Mixed units, conflicting `periods_per_year` or no recorded Sharpe are refused. It never converts a unit.
- `effective_trials` is the user-supplied `effective_trials_estimated` value with its method, else null. It is never computed. An estimate is left out with a warning when the trials or scores changed since it was recorded, or its `base_trial_count` no longer matches. An estimate outside 2 to the exported count is exported with a warning.
- `reused` is true when the journal counts more than one access or reports a reuse finding such as a redesign or a repeated view. One plain view is not reuse. If holdout access is not fully known, the holdout is exported as `reused: true` with a warning.
- `params` are a digest and key count unless `--include-params` is given. Free text, labels and parameters are redacted, and `--run-id` or `--strategy-version` that looks like an account ID or credential is refused.

### 5. Keep the journal safe

- `validate` checks the hash chain and every rule. A torn tail (a crashed write) is reported and blocks new writes. Repair it with `repair --truncate-torn-tail`, which moves the bytes aside and never deletes them.
- `integrity_broken` is never repaired automatically. Restore the file from a backup.
- Concurrent writers are serialized by a lock. A lock timeout exits 1.

## Output Format

- `reports/strategy_research_journal_snapshot_<journal_id>_<asof8>.{json,md}` and `reports/strategy_research_journal_diff_<from>_<to>_<asof8>.{json,md}`.
- `reports/strategy_trial_ledger_<journal_id>_<family_id>_<asof8>_<digest>.json` from `export-ledger`; the summary JSON on stdout names the path, the trial count and `unscored_trials_listed`.
- Queries print JSON, or Markdown with `--format md`. Parameter values appear only as a digest and a key count; `--include-params` adds them to JSON only.
- Every view is redacted: credentials, e-mail addresses, home-directory paths and long digit runs never appear. Evidence files are hashed and never read or stored.
- Exit codes: 0 success, 1 I/O, lock, integrity or internal error, 2 usage error or rejected input. Errors go to stderr.

## Resources

- [event-schema.md](references/event-schema.md): envelope, IDs, event types, corrections
- [counting-rules.md](references/counting-rules.md): what each count means, replays, partial history, predeclaration
- [holdout-protection.md](references/holdout-protection.md): seen periods, findings, freshness
- [rejection-taxonomy.md](references/rejection-taxonomy.md): categories, reopen criteria, scope
- [views-schema.md](references/views-schema.md): snapshot, diff, queries, next question
- [ledger-export.md](references/ledger-export.md): the `strategy_trial_ledger` mapping and refusals
- [assets/event-template.json](assets/event-template.json): one example per event type
- `assets/examples/ten-variant/`: ten measured variants, a replay, nine rejections and a hypothesis revision after a holdout view, with the expected snapshot and diff
