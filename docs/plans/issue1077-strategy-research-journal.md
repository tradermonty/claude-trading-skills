# Plan: Issue #1077 — `strategy-research-journal` (first increment)

Status: implementation plan, revision 3 (after two independent reviews; see §14 and §15).
Base: `origin/main` 10f69461. Branch: `feat/1077-strategy-research-journal`.

All `file:line` citations were read on 10f69461. Consumer field names are quoted from the
merged auditor code, not the #1066 plan. The issue links the #1066 plan's A6 contract at
L814-834; on 10f69461 that contract is §6.1 at L827-840.

## 0. Scope

In scope:

- A local, offline research record: a versioned, append-only JSONL event log.
- A Python CLI to:
  - init, append, import (with atomic batches), validate, repair a torn tail;
  - query, diff, snapshot;
  - link a quant-method-selector plan;
  - export `strategy_trial_ledger` 1.0 for A6;
  - map to the equity discovery ledger.
- Versioned JSON and Markdown views: timeline, revision diff, counts, rejection summary, blockers, holdout protection, next unresolved question.
- Synthetic fixtures and examples, an English SKILL.md, EN/JA ★ guides, tests, full registration.
- Python standard library only. `requirements.txt` is `# stdlib-only: ...`.
- Python ≥ 3.9 (`config/python-support.json` `"standalone_skills_minimum": "3.9"`). Therefore none of:
  - `match`;
  - `zip(strict=)`;
  - runtime `X | Y` (use `from __future__ import annotations`);
  - `datetime.fromisoformat` on `Z` (parse it by hand);
  - `datetime.UTC`.
- Deterministic. Never use builtin `sum()` on floats; use `math.fsum`, enforced by an AST test as in `skills/trading-strategy-auditor/scripts/tests/test_floats.py`.

Out of scope:

- Running backtests. No network, broker or hosted UI.
- Automatic edits to workflows, to `trader-memory-core` (trade and position journals stay there), to the ideator's equity discovery ledger, or to any other skill's files. The journal writes only under `--journal DIR` and `--output-dir`.
- Inference and disposition: these belong to the auditor. The journal never computes a DSR, never estimates effective trials and never picks a winner.

## 1. Skill layout

```
skills/strategy-research-journal/
  SKILL.md
  requirements.txt               # "# stdlib-only: packaged scripts use the Python standard library only."
  references/
    event-schema.md              # §2
    counting-rules.md            # §4
    holdout-protection.md        # §5
    rejection-taxonomy.md        # §6
    a6-export-contract.md        # §7.1-7.5
    discovery-ledger-mapping.md  # §7.6
    plan-linking.md              # §5.5
    views-schema.md              # §8.3
  assets/
    event-template.json          # one example per event type
    contracts/strategy_trial_ledger-1.0.pin.json
    examples/
      ten-variant/               # events.jsonl, expected/{snapshot.json,snapshot.md,diff.json,
                                 #   strategy_trial_ledger.json,.sha256,manifest_fragment.json}
      all-rejected/ partial-history/ unknown-access/ mixed-unit/   # expected blocked outputs
  scripts/
    journal.py                   # CLI only (argparse, exit codes, file writes)
    journal_io.py                # strict JSON, canonical bytes, sha256, safe relative paths
    journal_store.py             # lock, append, batches, read/verify, hash chain, repair
    journal_model.py             # envelope + per-type validation, ID rules
    journal_state.py             # as-of fold, corrections, graph, cycles, aliases, inheritance
    journal_counts.py            # §4
    journal_holdout.py           # §5
    journal_plan.py              # §5.5
    journal_export.py            # §7.1-7.5
    journal_discovery.py         # §7.6
    journal_views.py             # snapshot/diff/query JSON, next question
    journal_render.py            # Markdown from JSON only
    journal_redact.py            # §9
    tests/
      conftest.py                # sys.path insert of scripts/ (as the auditor's conftest)
      journal_fixtures.py        # deterministic builders; clock passed as a library parameter
      build_examples.py          # regenerates assets/examples byte-identically
      test_*.py                  # §10
```

Naming and imports:

- Modules use a `journal_` prefix, so nothing shadows another skill under `--import-mode=importlib` (`pyproject.toml:79`).
- No runtime module imports another skill, because each skill is packaged alone. Tests load the auditor and `equity_search.py` from the repo checkout (§10.4).

Quality limits:

- Every function has McCabe complexity ≤ 20 (`scripts/check_complexity_ratchet.py`, CI `ci.yml:44`). Per-type validators sit in a dispatch dict.
- Coverage target: the per-skill default is 70 (`config/ci-test-policy.yaml`); aim for ≥ 85.

Path trap: the private-path guards and review flag literal home-directory prefixes. Committed
code, references and tests must not contain them:

- In `journal_redact.py`, build the user-path pattern from parts, e.g. `"/" + "Users" + "/"`. Otherwise mark the line `# noqa: absolute-path` and say why.
- Use synthetic, assembled strings in tests.
- References describe the pattern in words.

## 2. Data model

### 2.1 Journal directory

`--journal DIR` contains:

| File | Purpose |
|---|---|
| `events.jsonl` | the log; line 1 is `journal_initialized` |
| `.journal.lock` | lock file, created by `init` and by any writer when the directory is writable |
| `events.torn-<recorded_at compact>-<sha12>.bin` | bytes moved aside by `repair`, never deleted |

The recommended location is `state/research-journal/<journal_id>/`. `state/` is git-ignored
(`.gitignore:50`) and a private root (`scripts/check_private_data_paths.py:11-22`). Committed
examples live only under `assets/examples/`.

### 2.2 Write protocol

Decision: an exclusive lock, single-line `O_APPEND` writes, a checksum on every line, a hash
chain and batch markers.

1. Lock:
   - Writers create `.journal.lock` when the directory is writable (including journals created without it), then take an exclusive lock on `.journal.lock` with `fcntl.flock(LOCK_EX|LOCK_NB)` in a retry loop up to `--lock-timeout` (default 30 s).
   - On Windows, use `msvcrt.locking(LK_NBLCK, 1)`.
   - Pattern: `skills/trader-memory-core/scripts/thesis_store_parts/locking.py:45-72,104-118`.
2. Under the lock, read and verify the whole log (§2.6). Refuse to write (exit 1) on a torn tail or a broken chain.
3. Validate every new event against the current state (§2.5). Import validates the whole batch first; nothing is written unless all events pass.
4. Assign the writer fields. Read the clock **once**, under the lock, before duplicate detection, and use that single value for the whole batch:
   - `seq` = last + 1;
   - `recorded_at` from the system UTC clock. If the clock is earlier than the last `recorded_at`, refuse with exit 1 (`clock_regression`). Never clamp.
   - `batch` = `{"id": <batch_id>, "index": i, "size": n}`. The batch id is `b-` plus 16 hex of the sha256 of the batch's concatenated `content_sha256`s plus the first `seq`. A single `append` is a batch of size 1.
5. Serialize each line canonically (§2.4) and compute `line_sha256`. Write with `os.open(path, O_WRONLY|O_APPEND)`, looping `os.write` until every line of the batch is written. Then flush:
   - `os.fsync(fd)` on all platforms;
   - on macOS, also `fcntl.fcntl(fd, fcntl.F_FULLFSYNC)` when `getattr(fcntl, "F_FULLFSYNC", None)` is available.
6. Release the lock.

Why append rather than a temp file plus atomic rename on each write:

- Rename rewrites the whole history on every write. A bug in that path could drop earlier lines, which is exactly the "silent loss" the issue forbids.
- Append never touches committed bytes.
- Both designs need the lock for concurrent writers.
- A crash leaves only a detectable tail (§2.6), and batch markers make a partial import detectable.

Rename is used only by `init` and `repair`: temp file, fsync, `os.replace`, then a directory
fsync on POSIX. Directory fsync is not available on Windows; this is documented, and the hash
chain still detects loss. Precedent for refusing mid-file damage and repairing only a torn tail:
`skills/stockbee-setup-fluency-trainer/scripts/decision_replay.py:1358-1381`.

Readers (query, diff, snapshot, export, validate):

- When `DIR` is writable, take a shared lock (`LOCK_SH`) on `.journal.lock`. Windows has no shared mode in `msvcrt`, so use the exclusive lock there.
- Lock-free reads are only for read-only directories (committed examples, package copies, read-only mounts): do a lock-free read with full verification and never create a lock file. A writable directory without a lock file gets one created by the first writer, and readers there take the shared lock.

Network filesystems may not honour `flock`. SKILL.md says to keep the journal on a local disk.

### 2.3 Envelope (every line)

| Field | Type | Rule |
|---|---|---|
| `schema` | str | `strategy_research_journal_event` |
| `schema_version` | str | `1.0`; readers refuse other versions (exit 1) |
| `seq` | int | writer; contiguous from 1 |
| `batch` | obj | writer; `{id, index, size}` |
| `event_id` | str | 2.7; default `ev-` + first 24 hex of `content_sha256` |
| `type` | str | §2.8 |
| `recorded_at` | str | writer; `YYYY-MM-DDTHH:MM:SSZ`; non-decreasing |
| `occurred_at` | str \| null | `YYYY-MM-DD` or `YYYY-MM-DDTHH:MM:SSZ`; ≤ `recorded_at`. `append`: defaults to `recorded_at` before hashing. `import`/`link-plan`: an omitted value stays `null` (unknown), allowed for every type |
| `capture` | str | writer; `contemporaneous` (`append`) or `retrospective_import` (`import`, `link-plan`). Callers cannot set it |
| `actor` | obj | `{"kind": "human"\|"ai_assistant"\|"automation"\|"unknown", "label": ID-rule str \| null}`, default `{"kind": "unknown", "label": null}`; an e-mail pattern is rejected |
| `source` | obj | `{"kind": "manual_entry"\|"backtester_output"\|"plan_import"\|"journal_import", "tool": str≤64\|null, "tool_version": str≤32\|null}`, default `manual_entry` |
| `supersedes` | str \| null | §2.9 |
| `correction_reason` | str \| null | required iff `supersedes`; 1-1000 chars |
| `payload` | obj | §2.8 |
| `content_sha256` | str | sha256 of canonical `{type, occurred_at, actor, source, supersedes, correction_reason, payload}`, computed **after** defaults are applied |
| `prev_line_sha256` | str | previous line's `line_sha256`; 64 zeros for seq 1 |
| `line_sha256` | str | sha256 of the canonical line without this field |

Writer fields in input (`seq`, `batch`, `recorded_at`, `capture`, `prev_line_sha256`,
`line_sha256`):

- `append` and `import` drop them; the writer reassigns them.
- An input `content_sha256` must equal the recomputed value, else exit 2 (`content_hash_mismatch`).

Consequence: feeding a journal's own `events.jsonl` to `import` is a no-op. Every event's
`occurred_at` is already explicit, so the hashes match, and the original `capture` and
`recorded_at` are kept (acceptance 1).

### 2.4 Canonical form and strict input

Canonical bytes are:

```
json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
           allow_nan=False).encode("utf-8") + b"\n"
```

The strict loader is copied from `skills/trading-strategy-auditor/scripts/auditor_io.py:41-94`:

- non-finite numbers rejected;
- duplicate keys rejected (`:45-51`);
- `utf-8-sig` accepted;
- bool is never a number;
- integers ≤ 10**12 (`auditor_imports.py:15`), except `seed`, which allows up to 2**64-1.

Unknown envelope or payload keys reject the event (exit 2). The one exception is a payload
`extra` object, which is kept verbatim and never rendered. Strict-input precedent:
`skills/trade-hypothesis-ideator/scripts/equity_search.py:48-54`.

Caps:

| Item | Cap |
|---|---|
| Line | 256 KiB |
| Log | 64 MiB or 200,000 events |
| Batch | 12,000 events (at least 2 x the consumer's `MAX_ITEMS` 5,000, because each grid cell is a `trial_registered` plus a `run_recorded`, plus slack for declarations) |
| Text field | 1,000 chars (notes 2,000) |
| `params` | canonical ≤ 16 KiB, depth ≤ 8 |
| `metrics` | ≤ 32 keys, values finite or null |

Lists or objects inside `metrics` are rejected, so raw data rows cannot be pasted in.

### 2.5 Validation at append/import time

Any failure here means the input is rejected: exit 2, nothing written. Checks:

- Types, enums, caps; `occurred_at ≤ recorded_at`.
- References resolve to entities already in effective state or earlier in the same batch. A forward reference is rejected.
- ID conflicts:
  - a declared ID is reused, including retracted ones;
  - a normalized collision (2.7);
  - an alias collides with another name or alias (same rule as `equity_search.py:88-100`).
- `event_id` duplicates:
  - same `event_id` and same `content_sha256` → skipped and counted in `duplicates_skipped`;
  - same `event_id` with different content → `conflicting_event_id`, and the whole batch is rejected.
- Cycles in the effective graph (2.10).
- Type rules: §2.8, §4.2-4.3 and §6.
- A budget overrun is **never** a rejection (§5.4).

The exit code follows the auditor plan §9.3 precedent (the only precedent cited): exit 2 for an unusable or rejected input.

### 2.6 Read and verify

Lines are the byte ranges ending in `\n`. Only the bytes after the last `\n` can be a
**torn fragment**.

Every newline-terminated line must have:

- strict JSON;
- a correct `line_sha256`;
- `prev_line_sha256` equal to the previous line's hash;
- contiguous `seq`;
- non-decreasing `recorded_at`;
- consistent `batch` markers.

Outcomes:

- `torn_tail`, either or both of:
  - non-empty bytes after the last `\n`;
  - a valid trailing incomplete batch: the final lines share a batch id with indexes `0..k-1` and `k < size`.

  Reads exclude the torn lines (reported as a count only). Writes are refused.
- `integrity_broken`: anything else. That includes a newline-terminated last line with a bad hash, and an incomplete batch that is not at the end. Every command exits 1 and nothing is auto-repaired.

`repair --journal DIR --truncate-torn-tail` takes the exclusive lock and:

1. writes the torn fragment **and every line of the incomplete batch** to `events.torn-*.bin`, then fsyncs it;
2. writes the kept lines to a temp file, fsyncs, `os.replace`s, then fsyncs the directory (POSIX);
3. prints the moved bytes and their sha256.

### 2.7 ID rules

Entity IDs and `event_id`:

- Pattern `^[a-z0-9][a-z0-9_-]{0,63}$`, the auditor artifact `ID_RE` (`auditor_manifest.py:159`). This also satisfies `ID_CAP` 120 for `trial_id` (`auditor_imports.py:17`) and `label()` (`equity_search.py:71-74`).
- **Exception: `run_id`** uses the auditor's `RUN_ID_RE` `[A-Za-z0-9][A-Za-z0-9._:-]{0,127}` (`auditor_manifest.py:157`), because A6 binds the ledger `run_id` to the manifest `run_id`. Example: `BT-2026.05:r3`.

Uniqueness and naming:

- Uniqueness is checked across all entity kinds on `re.sub(r"[\s_-]+", "-", id.casefold())`. `t_01` and `t-01` conflict; `BT-2026.05:r3` and `bt-2026.05:r3` conflict.
- Display names and aliases are free text of 1-120 chars, unique on the same normalized key.
- IDs are never reused or renamed. Renaming is `alias_added`, so a new name cannot reset history.

### 2.8 Event types (`*` = required)

| Type | Payload | Rules |
|---|---|---|
| `journal_initialized` | `journal_id*`, `title*` | seq 1 only |
| `family_declared` | `family_id*`, `name*`, `mechanism*` | one family = one economic mechanism |
| `alias_added` | `target_id*` (family or hypothesis), `alias*` | queries resolve aliases |
| `hypothesis_declared` | `hypothesis_id*`, `family_id*`, `name*`, `parent_hypothesis_id` (same family) | lineage edge |
| `revision_declared` | `revision_id*`, `hypothesis_id*`, `parent_revision_id` (null only for the hypothesis's first), `content*` (2.8.1), `change` (required with a parent: `reason*`, `triggering_event_ids*` (`[]` only with `trigger_note`), `affected_trial_ids*`, `declared_kinds*`) | full before/after; diff computed (§3.2) |
| `history_scope_declared` | `family_id*`, `trials_completeness*`, `holdout_access_completeness*` (each `complete`\|`partial`\|`unknown`), `covers_since*` (date), `note` | latest effective wins (§4.4) |
| `holdout_declared` | `holdout_id*`, `family_id*`, `hypothesis_id`, `role*` (`holdout`\|`validation`), `period*` `{start,end}`, `data_fingerprint` | overlap check (§5.2) |
| `trial_registered` | `trial_id*`, `revision_id*`, `params*` (object), `origin*` (`grid_cell`\|`manual`\|`ai_assistant`\|`optimizer`\|`portfolio_weight_search`), `derived_from_trial_id`, `variation_kind` (§4.3), `rule_fingerprint`, `seed` (int 0..2**64-1 or str ≤64), `data_fingerprint`, `data_period` `{start,end}`, `batch_label` | `params_sha256` stored in state |
| `run_recorded` | `run_id*` (RUN_ID_RE), `trial_id*`, `status*` (`scored`\|`failed_pre_score`\|`invalid_after_score`), `metrics` (required iff scored), `sharpe` (null, or `{value, unit: per_period\|annualized, periods_per_year: int≥1\|null}`), `strategy_version` (`^\S{1,128}$`, no whitespace), `ticket_id` (`^[A-Za-z0-9._:-]{1,128}$`, `auditor_manifest.py:158`), `code_fingerprint`/`data_fingerprint` `{kind: git_commit\|sha256\|panel_input_hash\|label, value}`, `data_period` (required iff scored and contemporaneous; may be null for retrospective imports), `replay_of_run_id`, `failure_note`, `evidence` (2.8.2) | one run scores one trial; §4.2 |
| `holdout_viewed` | `view_id*`, `holdout_id` and/or `period` (both null allowed only for retrospective imports, meaning "period unknown"), `purpose*` (`final_evaluation`\|`redesign`\|`diagnostic`\|`unknown`), `run_id`, `hypothesis_id*` | every view counts; never deduplicated by content |
| `selection_made` | `selection_id*`, `family_id*`, `hypothesis_id*`, `selected_trial_id*`, `selected_run_id*` (a scored run of that trial), `selection_rule*` (1-1000), `candidate_trial_ids*`, `rationale` | §4.3, §7 |
| `variant_rejected` | `rejection_id*`, `scope*` (`variant`\|`hypothesis`\|`family`), `target_ids*`, `category*`, `reason*`, `evidence_event_ids`, `reopen_criteria*` (≥1) | §6 |
| `reopened` | `reopen_id*`, `rejection_id*`, `criteria_met*`, `evidence_event_ids` | |
| `paused` / `resumed` / `archived` | `decision_id*`, `target_id*`, `reason*` | |
| `pivoted` | `decision_id*`, `from_hypothesis_id*`, `to_hypothesis_id*`, `reason*`, `triggering_event_ids` | **decision edge**, not lineage (§2.10, §5.1) |
| `frozen` | `decision_id*`, `revision_id*`, `reason*` | a later trial on a frozen revision → finding `trial_after_freeze` |
| `family_blocked` / `family_unblocked` | `block_id*`, `family_id*`, `anchor_trial_id` (optional), `blocker*` (text), `category*` / `block_id*`, `reason*` | §7.6 |
| `plan_linked` | `plan_link_id*`, `revision_id*`, `plan_sha256*`, `plan_path` (relative), `extracted*` (§5.5) | `link-plan` only |
| `effective_trials_estimated` | `estimate_id*`, `family_id*`, `value*` (number ≥ 1), `method*` (text, **1-200 chars**, auditor `MAX_TEXT` at `auditor_imports.py:16,128`), `base_trial_count` (writer-computed scored-trial count at record time) | user-supplied; never computed |
| `question_opened` / `question_resolved` | `question_id*`, `text*`, `target_id` / `question_id*`, `resolution*` | |
| `note` | `note_id*`, `target_id`, `text*` | |
| `event_retracted` | `{}`, with envelope `supersedes*` and `correction_reason*` | §2.9 |

2.8.1 `revision_declared.content`:

- `hypothesis*`, `mechanism*`, `falsifier*`;
- `objective*` `{primary_metric, direction}`;
- `comparator`;
- `evaluation_protocol` `{validation_scheme, selection_rule, holdout_id, cost_model}`;
- `data` `{universe, dataset_label, period}`;
- `search` `{trial_budget: int≥0|null, trial_definition: str|null, planned_grid: obj|null}`;
- `stop_criteria` (list of str).

2.8.2 `evidence`: a list of at most 20 `{role, path, sha256, bytes, description}`.

- `path` must match `PATH_RE` (`auditor_io.py:22`): relative and free of `..`. Absolute or home-directory paths are rejected (exit 2).
- `append --hash-evidence-root DIR` hashes the file with an lstat walk and `O_NOFOLLOW` (copied from `auditor_io.py:115-179`). File contents are never parsed or stored.

### 2.9 Corrections and retractions

An event with `supersedes: E` must:

- be the same type as E, or `event_retracted`;
- keep the same entity ID;
- supersede the head of E's correction chain. Otherwise `conflicting_correction`, exit 2.

The original stays in the log. The fold applies a chain head only if its
`recorded_at ≤ as_of`, so earlier snapshots show the original values and reasons (acceptance 2).

Retraction with dependents: retracting an entity-declaring event is rejected with exit 2
(`retraction_has_dependents`, listing their IDs) while any effective event references that
entity. Retract or correct the dependents first.

Findings:

- `corrected_after_selection`: a correction or retraction recorded after an effective `selection_made` that touches a trial, run, revision or holdout in that selection's family. Shown in views and in the export's `journal_provenance.findings`.

### 2.10 Graph and cycles

Lineage edges:

- `parent_hypothesis_id`
- `parent_revision_id`
- `derived_from_trial_id`
- `replay_of_run_id`

Other edges:

- `supersedes` chains are validated separately.
- `pivoted` from→to are **decision edges**. They can neither make nor break a lineage cycle, but they are walked (with a visited set) for seen-period inheritance (§5.1).

Forward references are rejected, so a lineage cycle can only arise from a correction that changes a parent link. After each candidate event, an iterative DFS with a visited set runs over the effective lineage graph. A cycle → `cycle_detected` with the IDs, exit 2. `validate` runs the same check.

## 3. As-of reconstruction, diff and queries

### 3.1 As-of

`--as-of` takes `YYYY-MM-DDTHH:MM:SSZ` or `YYYY-MM-DD`. A bare date means up to and including
`23:59:59Z` that day. The default is the last `recorded_at`.

- Records are included iff `recorded_at ≤ as_of`. `occurred_at` never decides inclusion, so a later but backdated record is excluded.
- The snapshot reports `excluded_later_records` as a count only.
- Because `recorded_at` is non-decreasing, the result is the prefix `seq ≤ k`. A trailing incomplete batch is never part of a prefix.
- The header carries `as_of`, `last_seq_included` and `log_prefix_sha256` (the `line_sha256` at k). The same prefix gives byte-identical views after a restart.

Time ordering of `occurred_at`:

- Date and datetime values are normalized to the sort key `(date, time-or-"~", seq)`. A date-only value sorts after every datetime on that day.
- "A after B" holds iff A's date > B's date, or both are datetimes on the same day and A's is later.
- A same-day date-only comparison is `ambiguous` and treated conservatively: included where inclusion is conservative (§7.2).

### 3.2 Revision diff (`diff --from REV --to REV`)

The diff compares `content` key by key (lists as wholes, objects one level deep) and maps each
changed path to a class:

| Class | Paths |
|---|---|
| `economic_hypothesis` | `hypothesis`, `mechanism`, `falsifier` |
| `objective` | `objective.*` |
| `evaluation_protocol` | `comparator`, `evaluation_protocol.*`, `stop_criteria` |
| `data` | `data.*` |
| `search` | `search.*` |

`parameter` changes are trial-level: `params` within one revision.

The output also carries:

- the reason, the triggering events and the affected trials;
- `predeclaration` (4.5) and `after_results_seen` / `after_holdout_seen`, using the same tri-state rules;
- `declared_kinds_mismatch` (a finding);
- the revision path between non-adjacent revisions.

### 3.3 Queries (`strategy_research_journal_query` 1.0, JSON or Markdown)

| Flag | Answers |
|---|---|
| `--family X` / `--hypothesis X` (ID or alias) | status, counts, blockers |
| `--trial T` | runs, rejection, reopen criteria, inherited seen periods |
| `--tried-params FILE [--family X]` | "Have we tried this before?": `exact` = same `params_sha256` and same data fingerprint and period; `same_params_other_seed_data_rule_or_period` listed separately; searched across all aliases and branches |
| `--rejected [--category costs]` | "Which rejected variants failed on cost?"; legacy rejections listed under `legacy_unrecorded` |
| `--open-questions` | unresolved questions |

Params are shown as `params_sha256` plus key count. `--include-params` adds values to JSON
output only, never to Markdown.

## 4. Counting rules (`journal_counts.py`)

### 4.1 Counts per family and hypothesis, as-of

| Count | Definition |
|---|---|
| `attempted_runs` | all effective `run_recorded` |
| `failed_attempts` | `failed_pre_score` runs; visible, never scored |
| `scored_trials` | distinct trials with ≥1 run `scored` or `invalid_after_score` (every result that informed selection) |
| `valid_scored_trials` | scored trials minus those whose scored runs are all `invalid_after_score` or that carry an effective `invalid_data` rejection |
| `exact_replays` | runs with `replay_of_run_id` verified `identical` (4.2) |
| `unverified_reruns` | runs with `replay_of_run_id` not verified identical |
| `discarded_variants` | trials with an effective `variant`-scope rejection |
| `undecided_scored_trials` | scored, not selected, not rejected |
| `selected` | selected trial IDs |
| `by_origin` | scored trials by `origin`; manual and AI changes and portfolio-weight searches count like grid cells |
| `budget` | `{declared, used: scored_trials, remaining, over_budget_by, exhausted, source}`; undeclared is `null`, never infinite |
| `holdout_access` | §5.3 |
| `independence_note` | fixed text "Raw counts are not statistically independent trials." plus the latest effective-trials estimate or `null` |

Grid rule: each scored cell is its own `trial_registered` plus `run_recorded` (an import batch).
`metrics` cannot hold lists.

### 4.2 Runs on an existing trial: replays only

The trial's declared values are binding. For a run of trial T:

- A contemporaneous run's `data_period` and `data_fingerprint` must equal the trial's declared values (when the trial declares them). Otherwise exit 2 `run_differs_from_trial`: register a new trial with `variation_kind`. Runs carry no seed, so the seed is not compared.
- A retrospective run with a null `data_period` or `data_fingerprint` inherits the trial's declared value. If the trial declares none, the run's period is `unknown_period` (§5.1).
- The first scored run of T is free.
- Any later run of T with status `scored` or `invalid_after_score` **must** name `replay_of_run_id` (a run of T). Otherwise exit 2 `second_score_without_replay`.

A replay is `identical` iff:

- both runs have non-null and equal `code_fingerprint`, `data_fingerprint` and `data_period`;
- the trial's `seed` and `params_sha256` are unchanged;
- `metrics` and `sharpe` are exactly equal.

Anything else is `not_verified`, with a `replay_mismatch` finding if a compared value differs.
A replay stays a run of the same trial. Ten-variant example: 11 attempted runs, 10 trials.

### 4.3 Classification of seed, dataset, rule and period changes

1. A `trial_registered` with `derived_from_trial_id` whose `seed`, `data_fingerprint`, `rule_fingerprint` or `data_period` differs from its source must carry `variation_kind` ∈ {`parameter`, `seed_robustness`, `seed_selection`, `dataset_change`, `rule_change`, `period_change`, `portfolio_weight`}. Otherwise exit 2 `unclassified_variation`.
2. `selection_made` backstop: if any two trials among the candidates and the selection family (§7.2) share `params_sha256` but differ in seed, data, rule or period, and the later one lacks `variation_kind`:
   - for a contemporaneous selection, the selection is rejected with exit 2 `unclassified_variation_in_selection`;
   - for a retrospective capture of a legacy selection, it is recorded and becomes a finding `unclassified_variation_in_selection` that blocks the A6 export (§7.5). It is not exit 2, because the legacy history cannot be reclassified at import time.

   This catches trials registered without `derived_from_trial_id`.
3. A selected `seed_selection` or `period_change` trial → finding `selection_on_nuisance_dimension`.

### 4.4 Partial history

Family completeness:

- comes from the effective `history_scope_declared`; none → `unknown`;
- a retrospective `run_recorded` with `occurred_at ≥ covers_since`, or with `occurred_at` null, recorded after a `complete` declaration, downgrades it to `partial` with finding `completeness_contradicted`.

When completeness is not `complete`:

- every count is emitted as `{"observed_lower_bound": n, "total": "unknown"}`;
- `budget.remaining` is `null` with reason `history_incomplete`.

The `partial-history` fixture asserts that no view contains a bare total.

### 4.5 Predeclaration (tri-state)

Applies to declarations: revision content, `holdout_declared`, `history_scope_declared`, budget,
selection rule and stop criteria.

| Record | `predeclaration` |
|---|---|
| Contemporaneous | `before_results` iff `recorded_at` < `recorded_at` of the family's first scored run (and analogously for holdout views); else `after_results` |
| Retrospective with `occurred_at` | `claimed_before_results` / `claimed_after_results`, from `occurred_at` compared with the results' `occurred_at` (unknown result times → `unknown`) |
| Retrospective without `occurred_at` | `unknown` |

A retrospective record is never labelled `before_results` or `after_results`, which are
reserved for what the log itself proves.

## 5. Holdout protection (`journal_holdout.py`)

### 5.1 Seen periods

`seen_periods(hypothesis)` is the union of:

- the `data_period` of every scored run on its revisions;
- periods of its `holdout_viewed`;
- inherited periods, from `parent_hypothesis_id` ancestors and from `pivoted` sources (decision edges), walked with a visited set.

Aliases resolve to the same entity; family = union over hypotheses. Periods merge as closed
date intervals.

`unknown_period` sentinel: a scored run or a view without a period. It overlaps **every**
holdout in the family.

### 5.2 Findings

| Code | Condition |
|---|---|
| `holdout_overlaps_seen_period` | partial intersection with family seen periods (excluding views of this holdout); interval and day count |
| `holdout_contained_in_seen_period` | fully inside |
| `holdout_overlap_unknown` | an `unknown_period` record exists in the family |
| `holdout_reused_across_branches` | viewed by ≥ 2 distinct hypotheses |
| `holdout_used_for_redesign` | a revision or pivot triggered by, or recorded after, a view of an overlapping holdout in the same lineage, or a view with `purpose: redesign` |
| `holdout_viewed_repeatedly` | more than one view of overlapping periods |
| `plan_contradiction` / `plan_difference` | §5.5 |

### 5.3 Access count and freshness

`access_count_journal` counts effective `holdout_viewed` events (role `holdout`) in the family
that overlap the target period. That covers views with a `holdout_id` and views with a period
only.

`access_known` holds only when all four are true:

- `holdout_access_completeness == complete`;
- no `unknown_period` view exists;
- no scored run with an unknown `data_period` exists in the family (`holdout_overlap_unknown`); the way out is to supersede the run or view with one that has a period (§14);
- the plan access history is not `opaque`.

`freshness`:

- `fresh` only if `access_known`, the count is 0 and there is no overlap or unknown-overlap finding;
- `used` if the count is ≥ 1 or a reuse finding is present;
- otherwise `unknown`.

Missing history never yields `fresh`.

### 5.4 Budget

An overrun never refuses an event. Views show `exhausted` and `over_budget_by`, plus the
blocker `budget_exhausted`. A budget change recorded after results is flagged (§3.2).

### 5.5 Plan linking (`link-plan --plan FILE --revision REV`)

Schema check:

- The plan is read strictly and must have `schema_version == "quant-research-plan/v1"`.
- The auditor's `adapt_quant_plan` is stricter (`auditor_adapters.py:574-582`: `readiness` and `evidence_status` allowlists and a `search_control` object). The journal accepts any v1 plan but records `auditor_compatible: false` with the failing item, so the user knows the auditor would quarantine it.

`plan_sha256` is stored and these fields are copied (template lines from
`skills/quant-method-selector/assets/research-plan-template.json`):

| Plan field (template line) | Compared with | Kind |
|---|---|---|
| `plan_id` (:3), `readiness` (:4), `evidence_status` (:5) | identity | — |
| `question.hypothesis` (:9), `question.baseline` (:13) | `content.hypothesis`, `content.comparator` | text |
| `data.provenance` (:29), `sources` (:113) | preserved | — |
| `validation.holdout_period` (:66) | the revision's holdout period | structured |
| `validation.holdout_access_history` (:67) | views (below) | structured |
| `search_control.prior_trials` (:80), `.history_completeness` (:81), `.trial_budget` (:82) | counts, completeness, budget | structured |
| `search_control.trial_definition` (:83) | `search.trial_definition` | text |
| `evaluation.primary_statistical_metric` (:89), `.primary_economic_metric` (:90), `.exposure_comparator` (:96), `.advance_if` (:98), `.stop_or_simplify_if` (:99) | `objective`, `comparator`, `stop_criteria` | text |

Size:

- A field whose canonical JSON exceeds 4 KiB is stored as `{"sha256", "bytes", "omitted": true}` and compared by hash only. A differing hash → `plan_difference` with `detail: unverifiable`.
- The `extracted` object is capped at 16 KiB after that substitution. If it still exceeds the cap, the command exits 2 (`plan_too_large`) and nothing is written.

Comparison:

- Text fields are normalized (strip, collapse whitespace, casefold, lists element-wise). Equal → nothing; different → `plan_difference` (informational).
- Structured fields (dates, integers, enums) that differ → `plan_contradiction` (warning), annotated with the journal value's `predeclaration` (4.5).
- A plan value of null → `plan_not_specified`.

`holdout_access_history` by type:

| Plan value | Handling |
|---|---|
| `null` | no information, never zero |
| int ≥ 0 | `plan_declared_access_count`, taken from the latest effective `plan_linked` for the selected revision |
| list | each item becomes a retrospective `holdout_viewed`: `view_id = "plan-" + sha256(canonical item)[:16]` (re-linking the same or an extended plan deduplicates), `hypothesis_id` = REV's hypothesis, `purpose: unknown`, `source.kind: plan_import`, period from the item's `period`/`start`/`end` keys if they parse as dates, else null (§5.1 `unknown_period`) |
| anything else | `opaque` |

Double counting against contemporaneous views is the conservative default. The user retracts
a known duplicate with a reason.

Export completeness = min(journal family completeness, plan `history_completeness`), ordered
`complete` > `partial` > other (`unknown`). This is the same "only `complete` counts" rule the
auditor applies (`auditor_adapters.py:588`, `auditor_checks_stats.py:335-337`).

## 6. Rejection taxonomy and reopening

| Category | Meaning |
|---|---|
| `invalid_data` | result unusable; leaves `valid_scored_trials` |
| `inconclusive` | evidence too weak or noisy |
| `no_benefit` | no improvement over the comparator |
| `costs` | benefit gone after costs, slippage or turnover |
| `risk` | drawdown, tail or exposure unacceptable |
| `redundancy` | duplicates an existing exposure |
| `operational` | not executable, data unavailable, capacity |
| `legacy_unrecorded` | retrospective import only; shown as "reason not recorded", never inferred |

Rules:

- A contemporaneous rejection needs a category other than `legacy_unrecorded`, a non-empty reason and ≥ 1 reopen criterion.
- A retrospective import may use `legacy_unrecorded` with `reason: null` and `reopen_criteria: null`.
- Scope effects:
  - `variant` affects only its targets, never siblings;
  - `hypothesis` affects its subtree;
  - `family` affects the family.

  The latter two appear in blockers.
- `reopened` lifts the effect from its `recorded_at`; the rejection stays in history.
- An optional `extra.subcause` label (≤ 64) supports #1032's causes (data gap, sparse signal, selection failure, exposure, cost, concentration).

## 7. Interchange

### 7.1 A6 consumer facts (verified in `skills/trading-strategy-auditor/scripts/auditor_imports.py`)

| Fact | Code |
|---|---|
| `MAX_ITEMS = 5000`, `MAX_INT = 10**12`, `MAX_TEXT = 200`, `ID_CAP = 120` | `:14-17` |
| `TRIAL_KINDS` `complete`\|`partial`\|`unknown`; `SHARPE_UNITS` `per_period`\|`annualized` | `:18-19` |
| header: `schema == "strategy_trial_ledger"`, `schema_version == "1.0"`, `run_id` and `strategy_version` equal the manifest's | `:59-73`, `:134` |
| trial: `trial_id` text 1..120; `date` `YYYY-MM-DD` (`auditor_series.py:32-38`); `params` dict; `sharpe` finite or null; `selected` bool; `discarded_reason` str or null | `:81-94` |
| holdout: `period` null or `{start,end}` with end ≥ start; `access_count` int 0..10**12; `reused` bool | `:97-109` |
| `annualized` needs an int `periods_per_year` ≥ 1; if present it must be an int ≥ 1 | `:112-121` |
| `effective_trials` null, or a number ≥ 1 with `effective_trials_method` text 1..200 | `:124-130` |
| `selection_rule` is a str | `:139` |
| ≤ 5000 trials | `:144` |
| exactly one selected | `:150-151` |

Not checked by the parser, so enforced by the journal:

- unknown top-level keys are ignored;
- trial-ID uniqueness;
- a reason on every non-selected trial.

Consumer behaviour:

- `trial_count_probe` uses `len(trials)` and needs `complete` (`auditor_checks_stats.py:339-381`).
- `holdout_probe` warns on `reused` or `access_count > 1` (`:384-409`).
- The DSR needs every Sharpe finite and divides annualized values by `sqrt(ppy)` (`:412-431`).
- `resolve_trials` needs 2 ≤ effective ≤ raw (`auditor_stats.py:333-339`).
- Artifact cap is 16 MiB (`auditor_io.py:18`).

Manifest:

- artifact `id` matches `ID_RE` (`auditor_manifest.py:159`);
- role `trial_ledger` (`:37`, cross-checked `:897-901`);
- `trial_history` is `{"artifact_id": id}` (`:741-748`);
- a declared ledger wins over role lookup (`auditor_import_step.py:86-90`).

### 7.2 Export

```
export-trial-ledger --journal DIR --selection-id S [--as-of T] [--params digest|full]
  [--declare-sharpe-unit per_period|annualized [--declare-periods-per-year N]]
  [--artifact-path NAME] --output-dir DIR
```

**Selection family.** It is every trial in the **whole family** (all hypotheses, branches and
aliases) that has a scored run in the as-of view. Family exclusion is decided on `occurred_at`
only (it defaults to `recorded_at` for `append`). A trial is excluded only when every one of its
scoring runs has a known `occurred_at`, S has a known `occurred_at`, and the run's is strictly
later than S's (§3.1; ambiguous same-day values are included). If S's `occurred_at` is null,
every trial is included. A run with a null `occurred_at` is never excluded.

The effect:

- A late retrospective import of a trial that ran before S is **included**.
- Excluded trials are reported as `trials_scored_after_selection` (a count, plus IDs in `journal_provenance`).
- Trials in the family that S's `candidate_trial_ids` omits are included, with finding `selection_omits_scored_trials`.

Ledger fields:

| Ledger field | Source |
|---|---|
| `schema`, `schema_version` | `strategy_trial_ledger`, `1.0` |
| `run_id` | S.`selected_run_id` (RUN_ID_RE; scored run of the selected trial) |
| `strategy_version` | that run's `strategy_version` |
| `history_completeness` | §5.5 min rule |
| `selection_rule` | S.`selection_rule` |
| `sharpe_unit`, `periods_per_year` | 7.3 |
| `effective_trials`, `effective_trials_method` | latest effective estimate for the family ≤ as-of, else `null`, `null` |
| `trials[]` | sorted by (first scoring `occurred_at` key, `trial_id`) |
| `.trial_id` | journal `trial_id` |
| `.date` | date of the first scoring run's `occurred_at` |
| `.params` | `digest` (default): `{"params_sha256": hex}`; `full`: verbatim. The auditor never reads values (`auditor_imports.py:94`) |
| `.sharpe` (selected trial) | `sharpe.value` of **`selected_run_id`**; if that is not the trial's first scoring run → finding `selected_run_not_first_scored` |
| `.sharpe` (other trials) | first scoring run's value, else `null` (never 0) |
| `.selected` | `trial_id == S.selected_trial_id` |
| `.discarded_reason` | selected: `null`; rejected: `"<category>: <reason>"`; legacy: `"legacy_unrecorded: no reason was recorded"`; else `"not_selected: <selection_rule>"` |
| `holdout` | 7.4 |
| `journal_provenance` (extra key) | `{journal_id, as_of, last_seq_included, log_prefix_sha256, selection_event_id, counts, trials_scored_after_selection, sharpe_unit_source, effective_trials_base_count, findings}` |

Files written when not blocked:

- `strategy_trial_ledger.json`: canonical with `indent=2`, `sort_keys`, trailing newline.
- `strategy_trial_ledger.sha256`.
- `manifest_fragment.json`:

```json
{"artifacts": [{"id": "trial-ledger-<sha12>", "path": "<artifact-path>", "sha256": "<hex>",
  "producer": "strategy-research-journal", "producer_version": "1.0.0", "role": "trial_ledger",
  "scope": {"run_id": "<run_id>", "strategy_version": "<strategy_version>"}}],
 "trial_history": {"artifact_id": "trial-ledger-<sha12>"}}
```

`<artifact-path>` defaults to the file name and must match `PATH_RE`.

### 7.3 Sharpe unit and effective trials

Sharpe unit:

- Trials that carry a Sharpe must all share one unit.
- `annualized` requires the same int `periods_per_year` on all of them.
- `per_period` with `periods_per_year` means the sampling frequency. If every per-period trial gives the same value it is exported; if none gives one, `null`; if they differ → blocked.
- No unit conversion happens in v1.
- If **no** trial has a Sharpe, `--declare-sharpe-unit` (plus `--declare-periods-per-year` for `annualized`) supplies the unit, recorded as `sharpe_unit_source: "declared_at_export"`. Without it → blocked.
- If trials do carry a unit, a declared unit must agree, else blocked.

Effective trials:

- value > exported trial count → blocked;
- 1 ≤ value < 2 → finding `effective_trials_below_two` (the auditor will not compute a DSR);
- `base_trial_count` ≠ exported trial count → finding `effective_trials_stale`;
- a method over 200 chars cannot be recorded (2.8); the export re-checks it as a backstop.

### 7.4 Holdout block

- Target holdout = `evaluation_protocol.holdout_id` of the **selected trial's revision**.
- If the family has other holdouts, they are listed in `journal_provenance` but not exported.
- `access_count` = max(`access_count_journal` for the target period, `plan_declared_access_count` when an integer). A plan integer never makes access known by itself (§5.3).
- `reused` = `access_count > 1`, or any of the findings `holdout_overlaps_seen_period`, `holdout_contained_in_seen_period`, `holdout_reused_across_branches` or `holdout_used_for_redesign`.

When the revision declares no holdout:

- with access known and zero holdout-role views in the family → `{"period": null, "access_count": 0, "reused": false}`. Access is never "known" while any scored run in the family has an unknown `data_period` (`holdout_overlap_unknown`): such a family blocks as `holdout_access_unknown`, or counts as reused, and is never exported as `access_count` 0 / `reused` false;
- with views present → `period: null`, `access_count` = all holdout-role views in the family, finding `holdout_period_undeclared`, and `reused` by the rules above.

Unknown access → blocked (7.5).

### 7.5 Blocked export

A blocked export exits 1 and writes `strategy_trial_ledger_blocked.{json,md}` (schema
`strategy_research_journal_export_blocked` 1.0). It never writes a ledger. It lists **every**
applicable reason, plus counts and provenance. The journal is unchanged.

| Code | Condition |
|---|---|
| `selection_not_found` | no effective S ≤ as-of |
| `all_rejected` / `selected_trial_rejected` | the selected trial is rejected, or there is no selection and every scored trial is rejected (never picks a winner) |
| `selected_run_not_scored` | — |
| `holdout_access_unknown` | §5.3 |
| `sharpe_unit_mismatch` / `periods_per_year_mismatch` / `sharpe_unit_undeclared` | §7.3 |
| `trial_count_exceeds_consumer_limit` | more than 5000 trials (never truncates) |
| `export_exceeds_consumer_size` | more than 16 MiB |
| `trial_date_unknown` | a trial's first scoring run has `occurred_at` null |
| `effective_trials_out_of_range` / `effective_trials_method_too_long` | §7.3 |
| `strategy_version_missing` | — |
| `integrity_broken` / `torn_tail` | §2.6 |

`partial` or `unknown` history is **not** blocked. It is exported truthfully, and the auditor
then reports trials as unknown, so there is no false completeness.

Determinism: the same prefix, as-of and flags give a byte-identical ledger, sha and fragment.
Views and exports never read the wall clock.

Version pin: `assets/contracts/strategy_trial_ledger-1.0.pin.json` records:

- `MAX_ITEMS`, `ID_CAP`, `MAX_INT`, `MAX_TEXT`;
- the enums;
- the 16 MiB cap;
- `RUN_ID_RE` and `ID_RE`.

`journal_export.py` uses the pinned values at runtime. `test_pin_matches_live_consumer` (§10.4)
fails if the auditor diverges.

### 7.6 Equity discovery ledger mapping (#1029, #1070)

Command: `map-discovery-ledger --journal DIR --family X [--as-of T] --output-dir DIR`.

The command writes a standalone ledger v1 to `--output-dir` only. The ledger file holds ONLY
the keys `version` and `entries` (`equity_search.history` calls `allow_only` at `:124` and
`:130`, so any extra key is rejected). Everything else (`unmapped`, `not_expressible`,
provenance) goes into a sidecar `discovery_ledger_<family>_<asof8>.report.json`. It never
writes to the ideator's files.

| Key | Mapping |
|---|---|
| `family` | family `name` (the user registers the name and aliases in the ideator catalog) |
| `variant` | `trial_id` |
| `parent` | `derived_from_trial_id` if emitted earlier in the family, else `null` |
| `seen_periods` | the trial's scored `data_period` plus overlapping viewed holdout periods as `"YYYY-MM-DD..YYYY-MM-DD"`; a trial with none (or only `unknown_period`) is **omitted** and listed in `unmapped`. This is forward-compatible with #1070, which rejects tested entries with empty periods |
| `status` | `"tested"` for every scored variant, **including variant-scope rejections** (`equity_search.py:198` blocks a whole family on any non-`tested` status); `"rejected"` on every emitted entry of a family with an effective `family`-scope rejection |
| `evidence` | `"strategy-research-journal <journal_id> as of <date>"` |
| `blockers` | the `blocker` text of **every** effective `family_blocked`, attached to **every** emitted entry of the family; `anchor_trial_id` is informational only |

Hypothesis-scope rejections: the ledger has no hypothesis level, and blocking the family would
over-block siblings. Entries stay `tested`, and the rejection is listed under `not_expressible`
in the output.

Refusal: if a family has an effective block or family rejection and **no** entry can be
emitted, the command exits 1. It writes `discovery_ledger_blocked.json` with reason
`family_block_not_expressible`, so a block is never dropped silently. A family with nothing
emittable and no block also exits 1, with reason `no_mappable_variants`. The blocked file is
named per family and as-of: `discovery_ledger_blocked_<family>_<asof8>.json`. The test feeds the
exact written ledger file to `search()`.

Documented consequence (`skills/trade-hypothesis-ideator/SKILL.md:45-49`): a losing variant
does not block siblings, and explicit family blocks survive.

## 8. CLI

### 8.1 Commands (`python3 skills/strategy-research-journal/scripts/journal.py <cmd>`)

| Command | Arguments | Output |
|---|---|---|
| `init` | `--journal DIR --journal-id ID --title T [--actor-kind K --actor-label L]` | DIR, `events.jsonl`, `.journal.lock`; refuses an existing non-empty log |
| `append` | `--journal DIR --event FILE\|- [--hash-evidence-root DIR] [--lock-timeout S]` | `event_id seq` |
| `import` | `--journal DIR --file FILE` (JSON array or JSONL) `[--dry-run]` | `{appended, duplicates_skipped, batch_id}` |
| `link-plan` | `--journal DIR --plan FILE --revision REV` | `plan_linked` plus views, one batch |
| `validate` | `--journal DIR [--as-of T]` | JSON report on stdout |
| `repair` | `--journal DIR --truncate-torn-tail` | §2.6 |
| `query` | `--journal DIR` + §3.3 flag `[--as-of T] [--format json\|md]` | stdout |
| `diff` | `--journal DIR --from REV --to REV [--as-of T] --output-dir DIR` | `strategy_research_journal_diff_<from>_<to>_<asof8>.{json,md}` |
| `snapshot` | `--journal DIR [--family X] [--as-of T] --output-dir DIR` (default `reports/`) | `strategy_research_journal_snapshot_<journal_id>_<asof8>.{json,md}` (CLAUDE.md:51-54) |
| `export-trial-ledger` | §7.2 | §7.2 / §7.5 |
| `map-discovery-ledger` | §7.6 | `discovery_ledger_<family>_<asof8>.json` plus `.report.json`, or `discovery_ledger_blocked_<family>_<asof8>.json` |

The clock is a parameter of the library functions (`clock=`), used only by fixtures. The CLI
has no clock override.

### 8.2 Exit codes

This follows the auditor plan §9.3 precedent.

| Code | When |
|---|---|
| 0 | success, including duplicates skipped, findings present and `validate` with warnings only |
| 1 | I/O error, lock timeout, `clock_regression`, `torn_tail`/`integrity_broken`, blocked export or mapping, internal error |
| 2 | argparse usage error; input rejected (schema, conflict, cycle, missing reason, unclassified variation, `second_score_without_replay`, `retraction_has_dependents`, `plan_too_large`) |

Errors go to `sys.stderr` (`scripts/check_cli_error_conventions.py:7-10`). There is no
`except ImportError`. Messages show `event_id`, field path and rule code, never raw file content.

### 8.3 Snapshot JSON (`strategy_research_journal_snapshot` 1.0)

Top level:

- `schema`, `schema_version`, `journal_id`, `as_of`, `last_seq_included`, `log_prefix_sha256`, `excluded_later_records`, `integrity`;
- `families[]` (id, name, aliases, status, completeness, counts, budget, holdouts with access/freshness/findings, seen periods);
- `hypotheses[]` (lineage, `revisions[]` with diff summary and `predeclaration`, `trials[]` with params digest, runs, status, rejection, reopen criteria);
- `timeline[]` (`seq`, `recorded_at`, `occurred_at`, `capture`, `type`, entity, redacted summary, flags `retrospective`/`backdated` (`occurred_at` more than 24 h before `recorded_at`)/`corrected`/`superseded`);
- `corrections[]`, `rejection_summary` (legacy separate), `plan_contradictions[]`, `plan_differences[]`, `blockers[]`, `findings[]`, `next_question`.

Markdown is rendered from the JSON only, in this order: Summary, Counts, Holdout, Revision
diffs, Rejections, Blockers, Next question, Timeline.

`next_question` is the first match in this order; each answer has a `code` and a template text:

1. integrity;
2. oldest open question;
3. `holdout_access_unknown`;
4. holdout contamination or redesign use;
5. `budget_exhausted`;
6. `undecided_scored_trials`;
7. `legacy_unrecorded` rejections;
8. completeness not `complete`;
9. plan contradictions;
10. `none`.

## 9. Redaction and privacy

`journal_redact.py` copies the patterns at `auditor_redact.py:15-31,117-139`: authorization,
bearer/basic, keyword, query key, 8+ digit runs, account-like, e-mail. It adds a user-path
pattern: a POSIX home prefix (`/Users/` or `/home/`) or a Windows drive-letter `Users`
directory, followed by one path component, replaced with `[REDACTED-PATH]`. The pattern is
assembled from parts as described in §1.

Exempt keys:

- the auditor's set (hashes and enums);
- the journal's hash and chain keys: `content_sha256`, `line_sha256`, `prev_line_sha256`, `log_prefix_sha256`, `params_sha256`, `plan_sha256`, `sha256`, `batch`, `event_id`, `seq`, `recorded_at`, `occurred_at`.

These keys still get credential-only patterns, as at `:130-136`. Redacted IDs get the `~sha8`
suffix (`:137-138`).

Scope:

- Redaction covers every view, query, diff, blocked report and mapping.
- The A6 ledger is not redacted, because its hash must bind verbatim. Its only free text is `selection_rule`, `discarded_reason` and `effective_trials_method`. Those are checked at record time: credential or user-path patterns are rejected (exit 2).
- `params` values never appear in Markdown.
- No command reads evidence contents.

## 10. Tests

### 10.1 Fixtures

Built in `journal_fixtures.py` with the clock as a library parameter and fixed IDs. There are
no hex literals in `.py` files; hashes are computed at build time.

- `ten_variant`:
  - family `momentum-tilt`; hypothesis `h-momentum`; revision `r1` (objective `cagr` higher-is-better, budget 12, holdout `ho-2022` 2022-01-01..2023-12-31); complete history declared at the start;
  - trials `t01`..`t10` scored on 2015-2021 with annualized Sharpe, ppy 252, run IDs like `BT-2026.05:r3`;
  - view `v1` of `ho-2022` for `t07`;
  - `r2` changes the objective to `max_drawdown` lower-is-better, triggered by `v1`, affecting `t01`..`t10`;
  - a verified identical replay of `t07`'s run;
  - selection `s1` choosing `t07`;
  - nine rejections: `costs` 3, `no_benefit` 2, `risk` 2, `redundancy`, `inconclusive`, each with reopen criteria;
  - alias `trend-tilt`; branch `h-trend` (parent `h-momentum`) with holdout 2023-07-01..2024-06-30.
- `all_rejected`, `partial_history` (legacy rejections), `unknown_access`, `mixed_unit`.
- `failed_attempt`: `ten_variant` plus one `failed_pre_score` run.
- `budget_overrun`: `ten_variant` plus 3 trials, 13 > 12.
- `late_import`: `ten_variant` plus a retrospective trial `t00` with `occurred_at` before `s1`, imported after `s1`.
- `family_block`: family A with one rejected variant and siblings; family B with an anchorless `family_blocked`; family C blocked with no trial that has seen periods.

### 10.2 Acceptance mapping (issue checkboxes, verbatim)

| # | Checkbox | Tests | PR |
|---|---|---|---|
| 1 | The ten-variant example above reconstructs the same timeline after restart. Reimporting it has no effect. A conflicting event ID is rejected. A failed pre-score attempt changes only the appropriate counts. | `test_acceptance.py::test_ten_variant_counts` (10 measured, 11 attempted, 1 replay, 9 reasons by category, `r2` linked to `v1` with `after_holdout_seen`, access 1), `::test_restart_same_snapshot_bytes` (new process), `::test_reimport_idempotent` (the same import file twice, and the journal's own `events.jsonl` re-imported: log bytes unchanged, `duplicates_skipped == n`), `::test_conflicting_event_id_rejected`, `::test_failed_pre_score_counts` (attempted +1, failed +1, all other counts unchanged), `::test_alias_query_sees_full_history`, `::test_run_id_manifest_regex` (`BT-2026.05:r3` accepted, normalized collision rejected) | 1 |
| 2 | A revision and a later correction preserve original values and reasons in earlier snapshots. A renamed branch overlapping a seen holdout is flagged. A budget overrun remains in the record. | `::test_snapshot_before_correction_shows_original`, `::test_correction_chain_and_retraction`, `::test_retraction_with_dependents_rejected`, `::test_backdated_record_excluded_from_as_of`, `::test_revision_diff_classes_and_predeclaration` (including retrospective tri-state), `::test_renamed_branch_partial_overlap_flagged` (interval 2023-07-01..2023-12-31), `::test_unknown_period_view_makes_freshness_unknown`, `::test_budget_overrun_recorded_and_flagged` | 1 |
| 3 | All-rejected, partial-history, unknown-access and mixed-unit fixtures cannot create false completeness or a fabricated selection. A valid export round-trips through the A6 consumer or a version-pinned contract fixture. | `test_export.py::test_all_rejected_blocked`, `::test_partial_history_exported_as_partial_no_bare_totals`, `::test_unknown_access_blocked_never_fresh`, `::test_mixed_unit_blocked`, `::test_declared_unit_when_no_sharpe`, `::test_limits_block_not_truncate`, `::test_no_zero_or_winner_invented`, `::test_late_retrospective_trial_included`, `::test_selected_sharpe_from_selected_run`, `::test_failed_pre_score_not_in_export`, `::test_unclassified_variation_selection_rejected`; `test_a6_roundtrip.py::test_real_importer_accepts_export`, `::test_real_audit_cli_verifies_fragment`, `::test_pin_matches_live_consumer` | 2 |
| 4 | A single discarded variant does not suppress unrelated siblings. Explicit family blocks survive. No secrets, raw data rows or user-specific paths in examples or rendered summaries. | `test_acceptance.py::test_discarded_variant_does_not_block_siblings`; `test_discovery_map.py::test_sibling_not_excluded_by_equity_search`, `::test_anchorless_family_block_survives_equity_search`, `::test_all_unmapped_blocked_family_refused`, `::test_hypothesis_rejection_not_expressible`, `::test_empty_seen_periods_unmapped`; `test_redaction.py::test_examples_and_views_clean`, `::test_metrics_reject_lists_and_rows`, `::test_absolute_evidence_path_rejected`, `::test_hash_keys_not_redacted` | 1 (journal, redaction), 2 (mapping) |
| 5 | Ship synthetic fixtures, English skill instructions, EN/JA guides and tests. Register as a research-only beta under `strategy-research`, update generated catalogs/Navigator, packaging and the backtesting plugin, and run repository checks. | `test_skill_contract.py::test_layout`, `::test_requirements_stdlib_marker`, `::test_skill_md_frontmatter`, `::test_examples_regenerate_byte_identical`, `::test_skills_index_entry`, `::test_workflows_unchanged`; gates §11.2 | 1 |

### 10.3 Store and model tests

`test_store.py`:

- Torn fragment after the last `\n` → writes refused; repair restores the pre-write bytes and the `.bin` exists.
- A newline-terminated last line with a bad hash → `integrity_broken`, not repairable.
- Mid-file damage and a deleted middle line (chain break) → exit 1.
- **Mid-batch crash:** patch `os.write` to fail after 3 of 5 lines of an import batch → `torn_tail`; `repair` moves all 3 lines; the import then reruns cleanly.
- Two `multiprocessing` writers × 50 appends → contiguous `seq`, valid chain.
- Lock timeout → exit 1. Clock regression → exit 1.
- Read-only directory → lock-free verified read, no lock file created.
- `F_FULLFSYNC` is used when present (monkeypatched attribute).

`test_model.py` / `test_state.py`:

- ID matrix, alias collisions, forward references, cycles via a corrected parent link.
- Pivots never form lineage cycles; inheritance terminates on a pivot loop.
- Unknown keys; the strict-JSON matrix.
- Seed up to 2**64-1 and as a string.
- `strategy_version` with whitespace rejected.
- Missing reason, category or reopen criteria; legacy rules.
- `variation_kind` requirements; `run_differs_from_trial`; `second_score_without_replay`.
- Replay identical vs not verified.
- `content_sha256` with defaults applied; writer fields dropped on import; `content_hash_mismatch`.

`test_plan.py` (PR 2), with the real template:

- null → `plan_not_specified`;
- list → content-keyed views deduplicate on relink;
- integer → max rule;
- opaque → blocks export;
- a field over 4 KiB → hashed;
- text differences are informational;
- `auditor_compatible` flag.

Other tests:

- `test_cli.py`: exit codes per command; stderr only for errors.
- `test_floats.py` (no `sum(`); `test_py39_syntax.py` (`ast.parse(..., feature_version=(3, 9))`).
- `test_no_network.py`: no `socket`, `urllib`, `http` or `subprocess` imports in `scripts/*.py`.
- `test_no_literal_user_paths.py`: AST and text scan of `scripts/`, `references/` and `assets/` for assembled home-directory prefixes.

### 10.4 Cross-skill tests (repo checkout)

A pytest fixture loads the auditor:

- `monkeypatch.syspath_prepend(REPO / "skills/trading-strategy-auditor/scripts")`, then `importlib.import_module("auditor_imports")`;
- on teardown it removes the `auditor_*` entries from `sys.modules`;
- it asserts the directory exists, so nothing is skipped silently in the repo.

`auditor_imports` imports only stdlib plus `auditor_series` and `auditor_io`.

Tests:

- `test_real_importer_accepts_export`: `parse_trial_ledger(obj, {"run_id": ..., "strategy_version": ...})` gives `reason is None`, 10 trials, `holdout == {"access_count": 1, "reused": True}` and one selected.
- `test_real_audit_cli_verifies_fragment`: build a synthetic manifest (weekday calendar, fixed strategy and benchmark NAV CSVs), merge `manifest_fragment.json`, and run `audit.py` with `sys.executable` in `tmp_path`. The artifact is `verified` and `trial_count` is `PASS`. A partial export gives `NOT_TESTED`.
- `test_pin_matches_live_consumer`: `MAX_ITEMS`, `ID_CAP`, `MAX_INT`, **`MAX_TEXT`**, `TRIAL_KINDS`, `SHARPE_UNITS`, `auditor_io.MAX_ARTIFACT_BYTES` and the `RUN_ID_RE`/`ID_RE` patterns equal the pin.

`test_discovery_map.py` loads `equity_search.py` with `importlib.util.spec_from_file_location`
(precedent: `skills/backtest-expert/scripts/tests/conftest.py:16-19`) and calls
`search(catalog, ledger)`.

Both skills are stdlib only, so the per-skill CI job (`scripts/ci_test_matrix.py:426-443`)
needs no extra dependencies.

## 11. Registration

### 11.1 Checklist (85 → 86 skills; backtesting plugin 16 → 17)

| Step | File(s) | Edit or command |
|---|---|---|
| 1 | `skills-index.yaml` | Insert before `technical-analyst` (`:2221`), after `strategy-pivot-designer` (`:2192`): `display_name: Strategy Research Journal`, `category: strategy-research`, `status: beta`, `operational_role: {type: research_only}`, summary, `timeframe: research`, `difficulty: advanced`. Integrations: `local_calculation` (calculation, not_required, "Standard-library CLI with an append-only local log; works offline") and `user_input` (local_file, required, "JSON research events entered by the user; optional quant-method-selector plan JSON; evidence files are hashed, never read"). `user_input`/`local_file` is an existing pairing (`skills-index.yaml:169-172`). Inputs: `research_events`, `optional_research_plan`, `optional_evidence_files`. Outputs: `research_journal_snapshot`, `strategy_trial_ledger`, `discovery_ledger_mapping`. `workflows: []`; no `verification` block. Enums at `scripts/validate_skills_index.py:30-73` |
| 2 | `scripts/generate_skill_docs.py` | add to `HAND_WRITTEN` (`:34-52`) |
| 3 | `docs/{en,ja}/skills/strategy-research-journal.md` | 10-section ★ guides, `generated: false`, `nav_order: 106` (max is 105); each bash block has an `<!-- exec: ... -->` marker (`scripts/check_doc_cli_examples.py:14-24`) |
| 4 | `docs/{en,ja}/skills/index.md` | `python3 scripts/generate_skill_docs.py`, then revert unrelated refreshes |
| 5 | `docs/en/skill-catalog.md`, `docs/ja/skill-catalog.md` | count `:13` (85 → 86); row after Trading Strategy Auditor in `## 6.` (`:252`); API matrix row after Strategy Pivot Designer (EN `:399`, JA `:398`); use-case bullet under "I want to validate a strategy" (EN `:320-326`) / 「戦略を検証したい」 (JA `:309-313`) |
| 6 | README.md, README.ja.md, CLAUDE.md, role matrix | `python3 scripts/generate_catalog_from_index.py` |
| 7 | quality dashboards | `python3 scripts/generate_quality_dashboard.py` |
| 8 | `skills/trading-skills-navigator/SKILL.md:21` | "85 skills" → "86 skills" (`test_recommend.py::test_skill_md_advertised_counts_match_metadata`) |
| 9 | navigator snapshot | `python3 skills/trading-skills-navigator/scripts/build_snapshot.py` |
| 10 | `plugins/backtesting/.codex-plugin/plugin.json` | add `"./skills/strategy-research-journal"` to the sorted list (`:21-37`) |
| 11 | descriptions | `plugins/backtesting/.claude-plugin/plugin.json:4`, `.codex-plugin/plugin.json:4`, `.claude-plugin/marketplace.json:47`: 16 → 17 |
| 12 | plugin copies | `python3 scripts/sync_plugin_skills.py` |
| 13 | packages | `python3 scripts/package_skills.py --skill strategy-research-journal` and `--skill trading-skills-navigator` |
| 14 | `pyproject.toml` testpaths | add `skills/strategy-research-journal/scripts/tests`; enforced by `scripts/tests/test_root_pytest_inventory.py:16-18` |
| 15 | `scripts/check_skill_deps.py` | dict entry `"strategy-research-journal": [SmokeContract("skills/strategy-research-journal/scripts/journal.py", ("--help",), expect_out=("usage:", "snapshot"))]`, next to the auditor's (`:434-440`) |
| 16 | `.pre-commit-config.yaml` | extend the detect-secrets `exclude` (`:51`, currently `\.env$\|\.json$\|\.csv$\|\.md$\|\.zip$`) with the scoped alternative `^(skills\|plugins/backtesting/skills)/strategy-research-journal/assets/examples/.*\.(jsonl\|sha256)$` (it must cover the plugin copy that `sync_plugin_skills` creates). Example logs and `.sha256` files are full of hex hashes |
| 17 | `CHANGELOG.md` | `## [Unreleased]` entry: new research-only beta skill, journal format v1.0, A6 export, discovery mapping (PR 2 extends it) |
| 18 | skillsets, workflows | none. `workflows/strategy-research-pipeline.yaml` unchanged. SKILL.md documents optional use at steps 3-4: record the final `ticket_id`, every backtest run and the `backtest-expert` outcome |

### 11.2 Gate commands

```bash
python3 scripts/validate_skills_index.py --strict-metadata --strict-workflows
python3 scripts/generate_skill_docs.py --check
python3 scripts/generate_catalog_from_index.py --check
python3 scripts/check_skill_catalog.py
python3 scripts/generate_quality_dashboard.py --check
python3 skills/trading-skills-navigator/scripts/build_snapshot.py --check
python3 scripts/package_skills.py --check
python3 scripts/check_package_drift_for_changed_skills.py
python3 scripts/sync_plugin_skills.py --check
python3 scripts/check_skill_deps.py check
python3 scripts/check_skill_deps.py smoke --skill strategy-research-journal
python3 scripts/check_cli_error_conventions.py
python3 scripts/check_complexity_ratchet.py
python3 scripts/check_doc_cli_examples.py validate
python3 scripts/check_skill_doc_parity.py --check
python3 scripts/check_private_data_paths.py
pre-commit run detect-secrets --all-files
python3 -m pytest skills/strategy-research-journal/scripts/tests \
  skills/trading-skills-navigator/scripts/tests scripts/tests/test_root_pytest_inventory.py -q
python3 scripts/ci_test_matrix.py run strategy-research-journal
ruff check . && ruff format --check . && codespell --toml pyproject.toml skills/ scripts/
bandit -c pyproject.toml -r skills/strategy-research-journal --exclude "*/tests/*"
pre-commit run --all-files
git fetch origin main && git merge-tree --write-tree origin/main HEAD
```

## 12. PR split (two PRs)

Estimate:

| Part | Lines |
|---|---|
| Engine | 2,500-3,000 |
| Tests | 2,400-2,900 |
| SKILL.md and references | 900-1,100 |
| Guides | 500-700 |
| Examples | 800-1,200 |
| Registration | ~120 |
| Generated | ~3,000 |

That is about 7,500 reviewable lines, comparable to #1066, which was split. The seam is local
records versus interchange.

**PR 1 — record, reconstruct, count, protect, view, register (`Refs #1077`).**

- Modules: `journal.py` (all commands except `link-plan`, `export-trial-ledger` and `map-discovery-ledger`), `journal_io`, `_store`, `_model`, `_state`, `_counts`, `_holdout` (without the plan part), `_views`, `_render`, `_redact`.
- References: event schema, counting, holdout, taxonomy, views.
- Example: `ten-variant` snapshot and diff.
- Tests: `test_acceptance.py`, `test_store.py`, `test_model.py`, `test_state.py`, `test_cli.py`, `test_redaction.py`, `test_floats.py`, `test_py39_syntax.py`, `test_no_network.py`, `test_no_literal_user_paths.py`, `test_skill_contract.py`.
- All of §11. Acceptance rows 1, 2, 4 (journal and redaction) and 5.
- SKILL.md and guides state that A6 export, plan linking and discovery mapping arrive next. Green on its own.

**PR 2 — interchange (`Closes #1077`).**

- Modules: `journal_plan.py`, `journal_export.py`, `journal_discovery.py`, the three CLI commands.
- References: A6 contract, mapping, plan linking; the pin.
- Examples: `all-rejected`, `partial-history`, `unknown-access`, `mixed-unit`, plus the ten-variant ledger, sha and fragment.
- Tests: `test_export.py` (including the moved `test_failed_pre_score_not_in_export`), `test_a6_roundtrip.py`, `test_discovery_map.py`, `test_plan.py`.
- Guides updated; package and plugin re-synced; CHANGELOG entry extended.
- Acceptance rows 3 and 4 (mapping). Every checkbox matched before `Closes`.

If the owner prefers one PR, commit in these two halves.

## 13. Open questions (recommended default first)

- **Q1. Selection family.** Default: the whole family, with late retrospective imports included (§7.2). Alternative: the selected lineage only.
- **Q2. No Sharpe on any trial.** Default: allow `--declare-sharpe-unit` with recorded provenance; block without it.
- **Q3. Mixed Sharpe units.** Default: block in v1, no conversion.
- **Q4. Params in export.** Default: `digest`; `full` is opt-in.
- **Q5. Blocked export/mapping exit code.** Default: 1, with an explanation file.
- **Q6. Plan access duplicates.** Default: conservative content-keyed import; the user retracts duplicates.
- **Q7. Completeness.** Default: min(journal, plan), the same rule as the auditor.
- **Q8. Network filesystems.** Default: document local disk only; the chain detects loss.
- **Q9. Capture.** Default: forced by the command; predeclaration is tri-state (4.5).

Risks:

- An auditor contract change: caught by the pin and the CLI round-trip test.
- #1070 tightening ledger validation: entries with empty periods are already omitted, and tests run against the live `equity_search.py`.
- Path-guard false positives in the journal's own redaction code: patterns are assembled (§1).

## 14. Review response

All 10 P1 and all P2 items and nits are adopted. Notes:

- **P1-1 batch atomicity:** §2.2 step 4, §2.6, §10.3 mid-batch test.
- **P1-2 `run_id`:** `RUN_ID_RE`, verified at `auditor_manifest.py:157`; normalized uniqueness kept (§2.7).
- **P1-3:** `MAX_TEXT` = 200 is applied to the method by `is_text` (`auditor_imports.py:16,128`). It is enforced at record time, pinned, and backed by a blocked reason.
- **P1-4:** `occurred_at` and periods may be null for retrospective imports; an `unknown_period` overlaps every holdout; plan views take the hypothesis of `--revision`; `trial_date_unknown` stays an export block.
- **P1-5:** §7.2.
- **P1-6:** §4.5.
- **P1-7:** §4.2, §4.3 point 2, §7.2 selected-run Sharpe.
- **P1-8:** §7.6.
  - Decision: a hypothesis-scope rejection maps to `tested` plus `not_expressible`, not to a family block, because the ideator blocks the whole family on any non-tested status (`equity_search.py:198`).
- **P1-9:** verified that the hook excludes `.json`/`.csv`/`.md` but not `.jsonl`/`.sha256` (`.pre-commit-config.yaml:51`). Scoped exclude added (§11.1 step 16) and the gate added (§11.2).
- **P1-10:** absolute paths removed; the user-path regex is described, not written; the same trap is noted for code, tests and references (§1, §9, §10.3).
- **P2 holdout with no declared period:** decided that retrospective views and scored runs with an unknown PERIOD (not "undated": the trigger is a missing period on the view or run) make access unknown, so the export is blocked until the user corrects them (§5.3, §7.4). They are not guessed into a count. The way out is to supersede the view or run with a correction that carries a period.
- **P2 auditor-adapter claim:** corrected. `adapt_quant_plan` also requires the `readiness` and `evidence_status` enums and a `search_control` object (`auditor_adapters.py:574-582`). The journal records `auditor_compatible` instead of claiming the same check (§5.5).
- **Nits:**
  - The integration id is decided as `user_input` (§11.1 step 1).
  - The `check_doc_cli_examples` subcommand risk is dropped; the checker already scans `add_parser`.
  - Navigator count cited at `SKILL.md:21`.
  - Smoke contract written as a dict entry.
  - Exit-2 precedent cited (§2.5, §8.2).
  - Date vs datetime ordering defined (§3.1).
  - Per-period ppy defined (§7.3).
  - Catalog use-case lists and CHANGELOG added (§11.1).

### Critical Files for Implementation
- skills/trading-strategy-auditor/scripts/auditor_imports.py
- skills/trading-strategy-auditor/scripts/auditor_manifest.py
- skills/trade-hypothesis-ideator/scripts/equity_search.py
- skills/trader-memory-core/scripts/thesis_store_parts/locking.py
- skills/quant-method-selector/assets/research-plan-template.json

## 15. Review round 2

A second independent review produced these items. All are adopted and the sections above are
updated in place.

- **P1-A detect-secrets exclude:** `sync_plugin_skills` copies `assets/examples` into `plugins/backtesting`, so the exclude covers both copies: `^(skills|plugins/backtesting/skills)/strategy-research-journal/assets/examples/.*\.(jsonl|sha256)$` (§11.1 step 16).
- **P1-B unknown period and export (PR 2 code):** a scored run with an unknown `data_period` (`holdout_overlap_unknown`) makes the export block as `holdout_access_unknown` or count as reused. It never exports `access_count` 0 / `reused` false (§5.3, §7.4).
- **P1-C discovery ledger file (PR 2 code):** the ledger file holds only `version` and `entries`; `unmapped`, `not_expressible` and provenance go to a `.report.json` sidecar; the blocked file is named per family and as-of; the test feeds the exact written file to `search()` (§7.6).
- **§14 wording:** the block is triggered by an unknown period, and the way out is a superseding record with a period.
- **P2 §4.2:** contemporaneous runs must equal the trial's declared period and fingerprint; a retrospective null inherits the trial's declared value, else `unknown_period`; "or seed" dropped.
- **P2 §7.2:** family exclusion uses `occurred_at` only; a run is excluded only when both dates are known and the run's is strictly later; a null selection date includes every trial.
- **P2 §4.3:** unclassified variation in a retrospective legacy selection is a finding that blocks the A6 export; exit 2 stays for contemporaneous selections.
- **P2 §2.2:** the clock is read once, under the lock, before duplicate detection.
- **P2 §2.2:** writers create `.journal.lock` when the directory is writable; lock-free reads are only for read-only directories.
- **P2 §2.4:** batch cap raised to 12,000 (at least 2 x `MAX_ITEMS` plus slack).
- **Nits:** only the auditor §9.3 precedent is cited for exit 2; `plan_declared_access_count` comes from the latest effective `plan_linked` for the selected revision.
