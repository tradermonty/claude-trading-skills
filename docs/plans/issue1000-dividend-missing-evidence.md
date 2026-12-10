# Issue #1000: Dividend missing evidence

## Scope and acceptance

Correct the four reported paths in the value-dividend and dividend-growth-pullback screeners. Missing/null evidence must not be counted as a measured rejection. Empty runs containing an unresolved candidate emit `ZERO_RESULT_REASON=incomplete_evaluation` and exit 1. Fully measured rejections remain exit 0; successful candidates retain ranking/output. Existing all-universe missing-column reasons remain intact. No provider-contract work, live API calls, or broker operations.

Base: b3d4b4a9e021e16c183904df3de4367925f99e47. Open PRs and worktrees checked; no Issue #1000 implementation found. Existing dividend zero-result branch is predecessor work already in main.

## Implementation

1. Write failing offline regression tests for null/missing dividend rows in both screeners, a mixed universe with a null annual dividend plus a measured yield rejection, missing debt in pullback balance sheets, and absent/null revenue in value statements. Exercise the CLI reason/exit path, actual analyzers, measured-zero and measured-failure controls, and mixed successful/unavailable candidates.
2. Reuse regular-dividend eligibility validation (including special/future payment exclusions) to distinguish unusable dividend evidence from valid empty/short history. Avoid duplicating dividend parsing or changing the existing eligibility policy.
3. Validate the value screener Gate 1 numeric fields before arithmetic; mark incomplete rows without replacing missing values with zero. Preserve universe-wide field-specific diagnostics.
4. Validate revenue observations inside the growth analyzer before comparisons and use the same evidence predicate for rejection accounting. Missing/unusable observations skip the candidate as unresolved; reported zero or negative values retain existing measured rejection semantics.
5. In pullback financial-health decisions, record a threshold rejection only when a measured health issue exists. Unavailable-only health results remain fail-closed but unresolved, and are not included in measured-exclusion statistics. Preserve non-positive equity/high leverage/low current ratio decisions even when another optional measurement is missing.
6. Document missing-evidence semantics in both English/Japanese user guides and the applicable developer contract; add changelog entry. Sync plugin mirrors and rebuild both .skill packages. Verify installed distribution behavior where practical.
7. Check production-verification axes for these skills; independently review affected security boundaries and refresh recorded evidence if warranted, otherwise reset stale evidence per repository policy.

## Validation and review

Independent plan review (up to 3 rounds), followed by tests-first implementation. Run each screener suite separately (shared module names), relevant distribution/metadata tests, dependency checks, lint/format/spelling, staged pre-commit and strict index validation. Run the full repository test matrix using locked dev/CI dependencies and system bash. Offline fixtures only; localhost fixtures may require execution outside the sandbox.

Independent code review (up to 3 rounds) includes callers, malformed evidence, mixed outcomes, security boundaries, distribution copies, and verification metadata. Fix actionable findings and repeat targeted checks. Refresh main, Issue comments/open PRs before publishing; preserve unrelated checkout changes. Commit and create an English PR referencing #1000; do not merge or close the issue in this task.

## Review log

Round 1: independent plan reviewer approved with no actionable gaps. Existing malformed-balance-sheet exclusion-count expectation will be updated to the new measured-only contract. Plan finalized before implementation.

Red tests: 8 value-screener cases and 6 pullback cases failed against the unchanged base, covering all four reported paths (including null revenue, invalid scalar controls).


## Implementation and review evidence

- Code review round 1: P2 huge integers could raise OverflowError in the new numeric guard. Fixed the shared helper to return False, added Gate 1 and mixed-ranking revenue huge-integer regressions.
- Round 2: independent reviewer approved with no remaining findings; confirmed all five security checklist dimensions for both skills, including existing transport/credential/path/dependency boundaries.
- Reviewer-confirmed collector: both skills proposed passed with no gap reasons. Dependency check passed. Existing security values retained with dated refresh evidence; no other verification axis promoted.
- Source screening script SHA256: value `55972b62356989376e9fafb4e292e768bba3533658e436209fcf30f7e9ec66bc`; pullback `022b38c50eace42b2bf0faffc06155cbca1cd72a2fcfbac4bcd9c15e0273c590`.
- Commands: `python scripts/backfill_security_review.py --skill value-dividend-screener --skill dividend-growth-pullback-screener --reviewer-confirmed value-dividend-screener --reviewer-confirmed dividend-growth-pullback-screener --assessed-commit b3d4b4a9e021e16c183904df3de4367925f99e47 --output-dir reports/issue1000-security`; `python scripts/check_skill_deps.py check`. The assessed commit is the base; the reviewed patch runtime is pinned by the SHA256 above.
- Focused verification: value 364 tests, pullback 296 tests, isolated plugin/archive 4 tests passed. Missing-revenue CLI tests were rerun against the unchanged base with the corrected real cadence fixture: 3 failed, proving they reach the reported bug.

- Pre-commit initially found the existing complexity ratchet increased by one branch. Consolidated revenue evidence validation into a shared helper used by the analyzer and rejection accounting, keeping pipeline complexity at its prior baseline. Focused 364 + 4 tests and complexity ratchet pass after the refactor.

- Round 3: independent reviewer approved final revenue-helper refactor, source/plugin/archive parity, and production-baseline evidence; security confirmation retained for final SHA256. Upstream FXMacroData-only changes inspected with no runtime interaction.

- Full matrix: 79/79 rows passed; 19,539 pytest tests passed, 2 skipped. Skips: optional finvizfinance absent; legacy FMP generator formatter requires Ruff 0.9.6 (locked environment uses 0.17.6). Three existing numerical/duplicate-ZIP warnings in repo scripts.
- Integrated main 4e3ae01404ea0b7c149ac015d2ea28e5bcb439b7 (#1003 FXMacroData contract), preserving both changelog entries and both developer-contract sections. Dividend runtime hashes unchanged. Post-integration affected tests and checks rerun separately; the full-matrix count above is from the pre-integration base plus final dividend runtime.

- Post-integration: provider-contract/FXMacroData/distribution/baseline tests 420 passed; value 364 passed; pullback 296 passed; provider check validated 19 contracts. Strict metadata/index and normal changed-file pre-commit passed.
