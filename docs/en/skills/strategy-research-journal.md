---
layout: default
title: "Strategy Research Journal"
grand_parent: English
parent: Skill Guides
nav_order: 106
lang_peer: /ja/skills/strategy-research-journal/
permalink: /en/skills/strategy-research-journal/
generated: false
---

# Strategy Research Journal
{: .no_toc }

Keep an offline, append-only research record for a strategy family. The journal remembers every hypothesis revision, trial and run, holdout view, selection and rejection with its reason, so you can still answer "what did we try, what changed after we saw results, and what validation data is untouched" after a restart or a change of assistant. It never authorizes trading.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/strategy-research-journal.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/strategy-research-journal){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

After several rounds of backtests, the hard questions are not about the last result. They are about the path: how many variants were measured, which were discarded and why, which objective changed after the holdout was viewed, and whether the validation period is still clean. The journal keeps that path as a versioned, append-only local log with stable IDs for families, hypotheses, revisions, trials and runs.

Renaming a strategy cannot reset its history. A new name is an alias of the same family, and seen validation periods are inherited through revisions, aliases, parent hypotheses and pivots.

The journal records and counts. It never estimates effective trials, never computes significance and never picks a winner. Inference and disposition belong to `trading-strategy-auditor`. Trade and position journals stay in `trader-memory-core`.

**Limits of this version (1.0.0, first increment).** Available now: record, import, validate, repair, query, diff, snapshot and `export-ledger`, the `strategy_trial_ledger` file for auditor check A6. Still to come: linking a `quant-method-selector` plan and the equity discovery ledger mapping. Raw counts are not statistically independent trials, and when history is not declared complete every count is a lower bound with an unknown total.

## 2. Prerequisites

- Python 3.9 or later. The CLI uses only the standard library.
- No API key and no network access.
- A local disk for the journal directory. Network file systems may not honour file locks.

## 3. Quick Start

Read the shipped ten-variant example. It holds ten measured variants, one verified replay, nine rejections with reasons, and an objective change after a holdout view.

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py query \
  --journal skills/strategy-research-journal/assets/examples/ten-variant --family trend-tilt
```

Create your own journal and take a snapshot:

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py init \
  --journal state/research-journal/demo --journal-id jr-demo --title "Demo research journal"
```

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py snapshot \
  --journal skills/strategy-research-journal/assets/examples/ten-variant --output-dir reports/
```

Keep real journals under `state/research-journal/`, which is git-ignored. Exit code 0 means success. Exit 1 means an I/O, lock, integrity or internal error. Exit 2 means a usage error or rejected input; nothing was written.

## 4. How It Works

1. Every record is one canonical JSON line with a content hash, a previous-line hash and a line hash. Writers take an exclusive lock, verify the whole log, validate the whole batch and only then append, one write per line, followed by an fsync.
2. A crash can leave only a detectable tail: a partial line, or an incomplete import batch. Writes are refused until `repair --truncate-torn-tail` moves those bytes aside. Damage anywhere else is `integrity_broken` and is never repaired automatically.
3. `append` records a contemporaneous event, stamped with the writer's UTC time. `import` records a retrospective one. A retrospective record never counts as predeclared. Re-importing the same events is a no-op, and a conflicting event ID is rejected.
4. A correction is a new event that supersedes an old one and carries a reason. The original stays in the log. A snapshot `--as-of` an earlier time shows the original values, and a record that was backdated but written later stays out.
5. Views are computed from a verified prefix of the log, never from the wall clock, so the same prefix gives the same bytes after a restart.

## 5. Usage Examples

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py query \
  --journal skills/strategy-research-journal/assets/examples/ten-variant --rejected --category costs
```

Lists the variants rejected on cost, with reasons and the criteria that would justify reopening them.

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py diff \
  --journal skills/strategy-research-journal/assets/examples/ten-variant --from r1 --to r2 --output-dir reports/
```

Shows what changed between two revisions: the objective moved from return to drawdown after the holdout view, with the reason, the triggering view and the ten affected trials.

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py query \
  --journal skills/strategy-research-journal/assets/examples/ten-variant --tried-params params.json
```

Answers "have we tried this before?" across every alias and branch. The file holds one parameter object.

To record your own history, write an event file (see `assets/event-template.json`) and run `append`, or collect legacy events in a JSON array or JSONL file and run `import --dry-run` before the real import.

### Export a trial ledger for the auditor

<!-- exec: offline -->
```bash
python3 skills/strategy-research-journal/scripts/journal.py export-ledger \
  --journal skills/strategy-research-journal/assets/examples/ten-variant \
  --run-id demo-run --strategy-version 1.0.0 --holdout-id ho-2022 --output-dir reports/
```

Writes `strategy_trial_ledger_<journal_id>_<family>_<asof8>_<digest>.json` for the `trial_ledger` role of `trading-strategy-auditor`. The digest keeps exports with other selectors from replacing a file a manifest already pins. `--run-id` and `--strategy-version` must equal the audit manifest values. The export lists every trial of the family (a trial with no usable Sharpe, such as an invalid result or an unverified replay, gets a null Sharpe and a warning), takes the holdout from the selected trial's own protocol and the Sharpe unit from the recorded runs, marks the ledger partial when a pivot lineage reaches other families, and refuses instead of guessing when the log is torn or has rule violations, the selected run is an unverified replay, `--strategy-version` differs from the selected run's, or the journal has no selection, several selected trials, an unclear holdout or mixed Sharpe units or frequencies. The checks it does not make are listed under "Known limits" in `references/ledger-export.md`. Unknown holdout access is exported as `reused: true` with a warning. See `references/ledger-export.md` for the full mapping.

## 6. Understanding the Output

Read the snapshot in this order.

- **Counts.** Attempted runs, valid scored trials, discarded variants, exact replays, failed attempts, remaining declared budget and holdout access are separate numbers. A verified identical replay is another run of the same trial, so the ten-variant example shows 11 attempted runs for 10 trials. A failed attempt that never scored changes only the attempted and failed counts.
- **History completeness.** When it is not `complete`, each count appears as `{"observed_lower_bound": n, "total": "unknown"}`.
- **Holdout protection.** Per holdout: access count, whether access is known, freshness (`fresh`, `used` or `unknown`) and findings such as `holdout_overlaps_seen_period` with the overlapping interval. Missing history never yields `fresh`.
- **Revision diffs.** Each change is classified as economic hypothesis, objective, evaluation protocol, data or search, with a predeclaration label. `before_results` and `after_results` are proven by the log. Retrospective records only get `claimed_before_results`, `claimed_after_results` or `unknown`.
- **Rejections.** Counted by category: invalid data, inconclusive, no benefit, costs, risk, redundancy, operational. Legacy rejections without a recorded reason are listed apart.
- **Blockers and next question.** Outstanding blockers, then the single next unresolved question.

## 7. Tips & Best Practices

- Declare the history scope with `history_scope_declared` before trusting any count. Without it every count is a lower bound.
- Record each grid cell as its own trial and run. Record manual and AI-assisted changes, portfolio-weight searches and failed attempts too.
- Record every holdout view, including repeat views and views made to redesign the strategy.
- Give each rejection a category, a reason and a reopen criterion. Legacy imports may use `legacy_unrecorded`; never invent a reason.
- Do not put raw data rows, secrets or personal paths in events. Metrics accept only numbers, and evidence is stored as a relative path with a SHA-256.
- Never commit a real journal. The examples are synthetic.

## 8. Combining with Other Skills

- Use it alongside steps 3 and 4 of the `strategy-research-pipeline` workflow. Workflow manifests are unchanged.
- `backtest-expert` and any other backtester supply the runs. Record its outcome and ticket ID as a run.
- `trading-strategy-auditor` reads the file written by `export-ledger` as its `trial_ledger` artifact (check A6).
- `quant-method-selector` plans and the `trade-hypothesis-ideator` discovery ledger are the next increment.
- Keep trade and position journals in `trader-memory-core`.

## 9. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Exit code 2 with `schema_invalid` | The event has an unknown key, a wrong type or a missing required field. Compare with `assets/event-template.json`. |
| `id_conflict` | An ID collides after normalization. `t_01` and `t-01` are the same ID. Choose a new ID. |
| `conflicting_event_id` | The event ID exists with different content. Use a new event ID, or a correction with `supersedes`. |
| `second_score_without_replay` | A trial already has a scored run. Name `replay_of_run_id`, or register a new trial with a `variation_kind`. |
| `unclassified_variation` | A seed, data, rule or period changed. Set `variation_kind`. |
| `retraction_has_dependents` | Other events refer to the entity. Retract or correct them first. |
| `torn_tail` | A write was interrupted. Run `repair --truncate-torn-tail`, then repeat the write. |
| `integrity_broken` | The log was edited or damaged. Restore it from a backup. |
| `lock_timeout` | Another writer holds the lock. Wait, or raise `--lock-timeout`. |

## 10. Reference

- `skills/strategy-research-journal/SKILL.md`
- `references/event-schema.md`, `references/counting-rules.md`, `references/holdout-protection.md`, `references/rejection-taxonomy.md`, `references/views-schema.md`
- `assets/event-template.json`
- `assets/examples/ten-variant/`
