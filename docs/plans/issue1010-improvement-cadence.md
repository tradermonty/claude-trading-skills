# Issue #1010: Improvement cadence and rollback diagnostics

## Scope and current evidence

Base: `887c326b6b2a1c128cd84934d252746402bddec2`. No overlapping open PR; the earlier #652 worktree is clean and its Issue closed. Work in a new isolated worktree. Do not invoke the real paid loop, change launchd, deploy scheduler code, reset shared state, or mutate other checkouts.

Current code compares exact last-attempt time plus 72 hours with the next daily startup, reproducing the reported seconds-of-jitter delay. Pre-commit already logs stdout/stderr, but only the first 500 characters, hiding later failing hooks. The selector already advances last_skill_index and persists it before paid review and again after a normal failed improvement; rollback is limited to the selected skill directory. Do not add a redundant cooldown unless reproduction demonstrates a remaining defect.

## Proposed final behavior

1. For daily-scale configured intervals (24 hours or more), allow a bounded five-minute cadence grace. next_due_after_attempt returns the actual eligible time (attempt + interval - grace), keeping log messages truthful. Intervals below 24 hours stay strict. last_attempt_at remains the actual timestamp persisted before paid work; force/dry-run, invalid/future stamp handling, success/failure meanings and monitor thresholds stay unchanged. This fixes seconds/minutes of startup jitter, not arbitrary missed triggers or DST policy.
2. When pre-commit fails after its second pass, log every detected failed hook id (parse standard '- hook id:' output after removing ANSI escapes), plus bounded diagnostic output tails for stdout/stderr (2,000 characters each). Missing ids fall back to an explicit unknown marker and available diagnostics. Keep rollback, exit behavior and fail-closed quality gates unchanged; do not log environment variables or publish runtime logs.
3. Preserve existing stable-catalog progression and add a named round-robin cursor to survive catalog insertion/reordering. Persist last_skill_name alongside last_skill_index through existing state-save paths. Choose the next current name after a saved name. For legacy states with no name, or a removed saved name, use the existing numeric-index fallback and initialize the name for future runs. Do not infer a cursor from history: it may lag an interrupted paid attempt. Legacy states contain no historical catalog, so their first migration selection cannot reconstruct past insertions; this intentionally preserves their prior index semantics. No cooldown or shared-state reset.

## Tests-first sequence

- Independent plan review, maximum 3 rounds; finalize after findings are resolved.
- Add failing frozen-clock run tests for the exact reported 72-hour jitter; boundary tests for two-day skip, five-minute grace edge, outside-grace skip, short custom intervals, and persistence before paid work. Existing invalid/future/force/dry-run tests remain valid.
- Add a failed-hook regression with more than 500 characters of successful hook output followed by multiple failures/ANSI output, asserting hook ids and useful error detail survive logging. Cover stderr-only/no-id output and bounds.
- Prove next-skill behavior on pre-commit rollback, preserving failure exit and no success stamp.
- Implement minimal helpers/changes, update maintenance-runbook cadence/rollback diagnostics and CHANGELOG. This changes only repository automation; no skill package, plugin or production-verification status changes are needed.

## Validation and publication

Run focused improvement-loop/heartbeat/launcher tests, lint/format/spelling, complexity ratchet, normal changed-file pre-commit and strict metadata/index checks. Run the full repository matrix with locked dev/CI dependencies and system bash, outside sandbox for existing localhost fixtures; all paid/provider/broker operations remain mocked/offline.

Independent code review up to 3 rounds, including state persistence, rollback boundaries, budget/cadence controls, diagnostic bounds and wrappers. Fix all actionable findings, rerun relevant checks, refresh main/Issue/open PR/worktree overlap before publication, then commit and open an English PR. Do not merge, close the Issue, or deploy the scheduler in this task. Local/CI evidence does not claim a later scheduled launchd acceptance run; record that operational boundary explicitly.

## Review log

Plan review round 1 approved with no actionable gaps. The five-minute early eligibility for intervals of at least 24 hours will be documented explicitly. Finalized before runtime implementation.

Red tests: 7 failed, 4 passed on unchanged base. The real pre-commit rollback test reached and passed both next-skill/state assertions before failing its diagnostic assertion: stable-catalog next-skill behavior is already protected. The later catalog-change refinement below identifies the remaining positional-cursor defect; no cooldown is needed.


## Plan refinement: catalog changes

Additional reproduction found that inserting an earlier-sorting skill after rollback shifts the saved positional index and reselects the same named skill. This reproduces a real path through the orchestration test, but is not proof of the cause of the historical December logs.

Refinement updates item 3 with a named cursor. Add catalog-insertion and real rollback-plus-catalog-change regressions, removed-name fallback, and legacy interrupted/stale-history controls. The stable-catalog control remains valid; the new test explains why an index-only cursor is insufficient. A history-based migration was considered but rejected in plan review round 2: history can lag the saved index after an interrupted paid attempt. Final migration uses the numeric index only when no named cursor is available, preserving legacy behavior and avoiding rewind.

Plan review round 2 found the stale-history migration problem; corrected as above. Round 3 approved the corrected final plan with no remaining findings before cursor implementation.


## Implementation review and validation

Code review round 1 approved cadence/diagnostics and the stable-catalog regression. A subsequent self-review reproduced the catalog-change defect; plan rounds 2–3 refined and approved its migration. Code review round 2 approved the final named-cursor implementation without remaining findings. Independent focused tests: improvement loop, monitor and recovery 201 passed. Ruff, format, spelling, complexity ratchet and normal changed-file pre-commit passed.

Reviewed runtime SHA256: `833fd86e12eab1c86c114f23e6e6c72ae91e722cd27842a8d15d2ff3390b593d`. No scheduler, paid process or primary state was changed. A read-only primary-state check confirmed two historical same-skill records, but the synthetic catalog-shift reproduction does not by itself establish their historical cause.

Full repository matrix: 79/79 rows passed, 19,961 pytest tests passed, 2 skipped. Skips: optional finvizfinance absent; legacy generator formatter requires Ruff0.9.6 versus locked0.17.6. Three existing numerical/duplicate-ZIP warnings in root tests. Final main/Issue/PR overlap check unchanged (887c326b); no deployment or live paid run performed.


## PR conflict repair (2026-12-10)

Existing-PR repair takes precedence over new Issue work: five non-Dependabot PRs were open. Merge main (`9b706a5e`) into PR head `5641d925` in a fresh detached temporary worktree; retain both Unreleased changelog additions and preserve the original runtime, tests and runbook byte-for-byte. No new Issue implementation, PR, deployment or paid run.

Repair plan review round 1 approved with no outstanding findings. This is separate from the original three plan rounds and two implementation rounds. Recheck the remote head before a normal push to the existing branch, then confirm CI, unchanged PR draft status, empty closing references and Issue #1010 open.

Repair validation: Python 3.9 focused improvement/recovery tests 177 passed; job-monitor tests 24 passed (201 total). Ruff check/format and catalog, skill-docs, strict metadata/workflow, skillset, workflow-docs, skillset-docs and navigator snapshot checks passed. Independent repair code review round 1 approved without findings, confirming byte-for-byte preservation of the original runtime/tests/runbook and all main-side files. All-files pre-commit completion is recorded separately. No skill package regeneration or full test matrix rerun is needed for this changelog-only conflict resolution; original PR full-matrix evidence remains historical.


The first all-files pre-commit run passed every check except a file-modification result attributed to detect-secrets while this repair record was being edited concurrently; no unexpected tracked change remained. The targeted secret check then passed. The second all-files run passed every hook after edits stopped.
