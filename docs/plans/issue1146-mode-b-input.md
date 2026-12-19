# Issue #1146 — PEAD Mode B input errors

Base: main `29433b83d676ba373818716abf981e6dd59ed6fa`. Fresh isolated branch `fix/1146-pead-mode-b-input`.

## Scope and acceptance

Malformed operator-supplied Mode B input currently aborts with an unhandled traceback. It already fails closed with exit 1; fix the CLI diagnostic boundary rather than change screening or trading logic. Invalid input must emit a concise ERROR on stderr, exit 1, perform no provider/history work, and create no report. Preserve valid and partial-valid inputs, input order, grade filtering, Mode A, API budgets, evaluation coverage and provenance. Keep `results=[]` invalid/exit1; valid records all rejected by min-grade remain the existing exit0/no-report `no_input_candidates` case.

Live Issue #1146 is open/unassigned with no comments. Open PRs #1087 and #1147 do not modify PEAD; Changelog/index entries are shared-file overlap only. Old PEAD coverage worktree is clean and ancestor of main. Old market-cap branch is a separate Mode A scope; leave it untouched. Preserve the original dirty checkout and all existing PRs/worktrees. Do not merge or close Issues without separate authorization.

## Implementation plan

1. Write deterministic failing regression tests first. Cover real CLI malformed JSON, root non-object values, unsupported schema, absent/non-list/empty results, all-invalid records, invalid UTF-8, directory/unreadable/racing read errors, and Python JSON numeric-decoding-limit ValueError. Assert exit1/no traceback/no report. Patch transport in in-process main fixtures to prove no downstream fetch; use fictional key and zero budget in subprocess controls. Retain successful valid/partial-valid and grade-filtered-empty controls.
2. Add explicit root-dict and per-record-dict guards to `validate_input_json`. Invalid members are warned/skipped. Guard string enum membership for timing/grade so list/dict fields are skipped instead of throwing TypeError. Preserve existing direct-validator ValueError text (including schema mismatch value) and supported field/value semantics. Do not tighten financial numbers, dates, tickers, duplicate policy or ordering in this ticket.
3. Add narrow read/parse/validation exception handling inside `_get_candidates_mode_b`, using explicit UTF-8. Handle OSError, UnicodeError, JSONDecodeError (safe line/column only), decoder ValueError, and explicit validation ValueError. Emit fixed actionable categories plus the input path, never the raw exception or payload. A small shared local error helper is acceptable. Do not catch AttributeError/TypeError/Exception around the whole function/main; programmer errors remain visible.
4. Narrow invalid-record warnings to record index and known field/problem descriptions; omit raw symbol, arbitrary keys and invalid timing/grade values. Add synthetic plain and URL-encoded marker regressions proving stdout/stderr do not echo malformed payloads or read-error text. Pure-validator exception compatibility is separate from the CLI's safe diagnostic.
5. Update Changelog and a short canonical SKILL input-failure note if needed. Sync only PEAD's plugin mirror and regenerate its `.skill` archive with repository tooling; verify source/helper parity and no tests/caches in the package. No transport/client/dependency/schema/financial-formula changes.

## Verification metadata and gates

PEAD has `unit_tests` and `security_review` passed. Refresh the existing unit-test evidence by running the recorded PEAD matrix install/run with new boundary fixtures and recording command/results/date/source digest in the baseline. Maintain unit_tests only if that evidence is re-established; otherwise reset. Reset security_review to not_verified in index and baseline because its old automated scan does not assess the changed input/diagnostic boundary. Retain historical evidence, preserve other skills/axes, and do not invent a new full security pass.

Run the complete PEAD suite (unchanged baseline: 240 passed), its recorded matrix install/check/run, shared coverage/production-baseline regressions, Ruff/format, strict metadata, complexity ratchet (lower baseline only if required), CLI/docs/private-data/security/dependency gates, scoped plugin/archive checks and existing generated-artifact drift checks. Regenerate catalog/snapshot/quality only if checks require it; preserve hand-written EN/JA pages and historical quality evidence. Run the repository's required full pre-push matrix in the permitted environment using the locked dev/CI interpreter and task-specific temp/cache paths, so localhost fixtures are not spuriously blocked. Keep optional/version skips distinct from success.

## Review and delivery

Submit this plan for independent objective review; fix findings and repeat at most three rounds before implementing. After implementation, obtain independent full-diff/public-boundary code review and fix findings, at most three rounds. Record the reviewed source/tree, commit only after all must-fix findings are addressed, non-force push a dedicated branch and create a PR referencing #1146. Verify published head, archive/source parity and hosted CI. No merge or Issue closure is implied by this request.

## Final plan review

Independent plan review, round 1: APPROVE, no must-fix findings. The reviewer checked the current implementation, Issue acceptance and existing validator/Mode B compatibility controls (13 tests passed). The existing full PEAD baseline passed all 240 tests.
