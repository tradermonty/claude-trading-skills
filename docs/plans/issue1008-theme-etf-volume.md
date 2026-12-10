# Issue #1008: yfinance ETF volume layout

## Scope and base

Fix only theme-detector's single-symbol yfinance ETF volume ratio path. Base is PR #1005 head `10dd429599384745945dc1cd43a7254e39978732`, which adds the strict-xfail reproduction and provider fixtures. Use a separate isolated worktree and branch; do not modify #1005. Publish a stacked PR targeting `fix/966-yfinance-contract`, to merge after #1005. Latest main checked: `4e3ae01404ea0b7c149ac015d2ea28e5bcb439b7`. No overlapping consumer fix found in open PRs, Issue comments or worktrees.

## Acceptance and implementation

1. Turn the strict xfail in `scripts/tests/test_yfinance_contracts.py` into a passing consumer test. First run it against unchanged runtime and confirm failure.
2. Add offline pandas regressions with the actual `(Price, Ticker)` MultiIndex, exact 20/60-day means and ratio; retain flat frames, 20–59-row shorter baseline, zero baseline, missing/empty/short history, and public FMP-to-yfinance fallback. Verify cached frame columns remain unchanged and post-as-of rows remain excluded.
3. Normalize the MultiIndex on a local frame before selecting Volume, as other single-ticker consumers do. Do not mutate cached/downloaded frames, alter download settings, change volume-window formulas, or change batch-stock/FMP paths. Ambiguous multi-symbol/duplicate Volume data must remain unavailable rather than averaged together.
4. Update CHANGELOG and the provider-contract known-gap prose. Sync plugin mirror and rebuild theme-detector.skill. Add isolated plugin/archive regression if practical.
5. Inspect affected verification metadata. Preserve existing not_verified statuses and accepted timeout gaps; do not claim live provider or empirical verification.

## Validation and reviews

Independent plan review, up to 3 rounds; implement tests first after approval. Run theme-detector and yfinance/provider-contract tests, package/plugin/doc drift, dependency check, lint/format/spelling, normal changed-file pre-commit and strict index gate. Run the full repository test matrix with locked dev/CI dependencies and system bash outside the sandbox for existing localhost fixtures. No live Yahoo/FMP requests or broker operations.

Independent code review, up to 3 rounds, covering data layout, cached state, fallback, malformed/short input, distribution and metadata. Fix all actionable findings, then commit and open an English stacked PR. Refresh #1005/main/Issue/open PR state before publishing; if #1005 merges, adapt the base and resolve only this task's integration changes. Preserve original checkout and other agents' work. Do not merge or close the Issue.

## Review log

Round 1: independent plan reviewer approved without actionable findings. Plan finalized before runtime implementation.

Red tests on unchanged runtime: 5 failed / 7 passed new scanner cases; existing contract reproduction failed after removing strict xfail. All failures show the Series-to-float problem.


## Implementation and review evidence

- Local `droplevel(1, axis=1)` normalization before Volume selection; require a Series to reject ambiguous multiple/duplicate columns. No cache mutation or download/window changes.
- Independent code review round 1 approved with no findings, including callers, cached state, as-of filtering, fallback, distribution parity and scoped security boundaries. No additional review round needed.
- Reviewed runtime SHA256: `4f3b6b60665a43ac557a5eb6064f4d2428045d3d91a67b8a1055a29f0d38e97c`.
- Verification metadata inspected: all eight theme-detector axes remain not_verified; accepted SDK timeout gap (#904) unchanged. No verification promotion.
- Focused tests: scanner 77 passed; theme suite 667 passed, 1 skipped (optional finvizfinance absent); yfinance contracts 127 passed, no xfails; isolated plugin/archive 2 passed. Independent reviewer repeated 206 focused tests successfully.
- Latest main `4e3ae014` is already an ancestor of PR #1005 head `10dd4295`; the stacked branch contains it without new integration changes.

- Round 2: independent reviewer approved exact-20-observation tests, corrected known-gap changelog wording, and intended integration of #1005 head 51e0c533 (CANSLIM-only main update). Independently reran 208 focused tests successfully; runtime hash unchanged.

- Full matrix on #1005 head10dd4295 plus final theme runtime/tests: 79/79 rows passed, 19,697 pytest tests passed, 2 skipped. Optional finvizfinance absent; legacy generator formatter requires Ruff0.9.6 while locked environment uses0.17.6. Three pre-existing numerical/duplicate-ZIP warnings in root tests.

- Rebased onto #1005 head `51e0c5330b7503d9520beb55b980ebc2cd5f88aa`, preserving its CANSLIM changelog entry and retaining runtime SHA256. Post-integration checks: CANSLIM 705 passed; provider/distribution/baseline 516 passed; theme 669 passed, 1 optional dependency skip.

- Normal changed-file pre-commit passed after integration. Ruff/format/spelling, complexity, dependencies, strict metadata/index and distribution checks passed.
- Publication constraint: `.github/workflows/ci.yml`, `docs-site.yml` and `skill-doc-drift.yml` restrict pull_request branches to main. The stacked PR will be Draft while #1005 is unmerged; retarget to main after #1005 merges to trigger hosted CI before marking ready. No workflow changes or merge of the unreviewed dependency are part of this issue fix.


## Follow-up after dependency merge

PR #1005 merged. Retargeted #1013 to main and integrated `9357d120db90ba31f5c1e9d90c7bff7199d25253` (provider contracts and other zero-result screeners). Resolved the changelog conflict by retaining all upstream entries plus this fix and correcting the stale known-gap sentence. The theme runtime SHA256 remains unchanged. The previous stacked-target CI gate is cleared; hosted CI must pass on the updated head before marking ready. No merge of #1013 is included in this follow-up.

Follow-up verification: provider/distribution/baseline 615 passed; theme 669 passed with the existing optional dependency skip; pre-commit passed; 25 provider contracts validated. Independent code review round 3 approved the integration with no findings and independently passed 220 focused tests.
