# PR #959 review follow-up (2026-12-07)

## Selection and scope

Live `gh issue list`, `gh pr list`, `gh pr view` and `gh pr checks` found nine
non-Dependabot open PRs. No new Issue or PR is started under the queue cap.
Prioritize existing PR #959 (Refs #923): merge conflict plus the unresolved
review finding that fallback-ranked rows falsely count as complete evidence.
The dirty root checkout and pre-existing worktrees are untouched. Work is in
`/private/tmp/cts-pr959-review-repair-20261207`, starting at exact PR head
`9aef3239dd575bd0b71da6b0763dde7a21ea3358`.

## Final plan

1. Merge current origin/main in this isolated checkout. Resolve only the
   CHANGELOG conflict, preserving both entries.
2. Preserve existing scores, rankings and exit behavior. Track unavailable
   required component evidence independently from inclusion in results.
   Capture failed-fetch reasons before later requests reset client state;
   preserve disabled-endpoint failure causes across circuit-breaker skips.
3. Require usable configured C/A/N/S/L/I/M evidence, including market history
   and a usable relative benchmark path. Explicit RS disable excludes L;
   supported Finviz ownership recovery remains available. Measured annual
   nonpositive EPS remains evaluated. Keep zero EPS during annual extraction
   rather than treating a real zero as a missing value; its score stays zero.
4. Aggregate one reason per symbol in C/A/N/S/L/I/M order before --top.
   JSON rows identify unavailable components. Explain fallback ranks and
   undetermined incomplete results in Markdown, SKILL and bilingual guides.
5. Add real-client fake-session regressions for complete and unavailable data,
   partial and all-stock failures, circuit-breaker skips, calculator
   insufficiency, nonpositive EPS, benchmark/market gaps, supported Finviz
   recovery, explicit RS disable and top-limit independence. No live calls.
6. Regenerate packages/plugin copies, run the specified validation gates and
   independent code review, commit and push to the existing PR branch only.
   Keep Refs #923, closingIssuesReferences empty, and Issue #923 open. Do not
   merge. Create no new PR in this run.

## Independent review

- Plan round 1 requested configured RS-disable semantics, measured rejection
  handling, immediate error capture and silent M/L/I fallback accounting.
- Plan round 2 approved the revised plan without blocking findings.
- Code round 1 found genuine zero annual EPS misclassified as missing, plus
  lost endpoint failure reasons after circuit-breaker skips. Both fixed with
  regressions; S/L windows are separately targeted.
- Code round 2 found an empty-primary EPS alias regression. Restored all existing
  falsey-primary fallbacks while retaining genuine numeric zero, and reverted
  an incidental change outside the annual calculator path.
- Code round 3 approved with no actionable findings; independently verified
  224 targeted tests on Python 3.9, generator/package/plugin checks and whitespace.
  A mistakenly changed pre-existing missing-EPS assertion was restored before
  this approval; no fourth review was needed.

## Validation

- Final changed-skill tests: Python 3.9, **612 passed**.
- Final skill + shared coverage contract: Python 3.12, **623 passed**.
- New coverage module: **24 passed**. The three all-post-profile-failure cases
  each failed against original PR source, falsely returning complete.
- Python 3.9 combined run initially hit three unchanged replay failures from
  `Path.write_text(newline=...)`; Python 3.12 passed those same tests.
- Ruff lint/format, package freshness, catalogs, generated skill docs, strict
  metadata/workflows, skillsets, workflow/skillset docs, navigator snapshot,
  plugin sync, FMP generator, complexity ratchet and whitespace checks passed.
- Full-file pre-commit passed with the large-file hook split out. Its one-batch
  run stalled in `git check-attr`; only this run's stalled descendants were
  stopped. The same large-file hook passed on every tracked path in batches
  of 40. No hook or configuration was changed.
- Full-suite execution initially failed on sandbox uv-cache access; rerun with
  the existing cache and system `/bin/bash` completed: **78/78 rows passed,
  19,036 tests passed / 2 environment-dependent skips** (optional finvizfinance,
  legacy Ruff 0.9.6-only format test). The broad run started before the last
  review edits; the final changed-skill/shared-contract suites above were
  rerun separately after those edits. All other rows completed successfully.

Local tests use synthetic data and do not establish live provider behavior. Issue #923 covers other screeners, so
this CANSLIM-only follow-up cannot close it.
