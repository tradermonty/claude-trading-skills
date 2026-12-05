# Issue #332: Binance funding consumer boundary

## Selection and ownership

Selected the highest-priority open tracker, P0 #332, for a bounded Binance funding consumer-contract slice. Base: `2e3fff62a865cf3610f1aa045a4b4f13bdcf3c33`. New branch/worktree: `codex/issue332-binance-funding-contract-20261205`, `/private/tmp/cts-issue332-binance-20261205`.

Open PRs #958 (launchd) and #959 (CANSLIM coverage), registered worktrees and Issue comments were checked. Existing #921, #652, #508 and security-review work is excluded. No current overlap was found in the crypto funding consumer. Preserve all other checkouts.

Reproduced on the base: two valid selected funding rows followed by a malformed selected rate return and cache the valid prefix, which the funding calculator treats as available. Boolean response rates are also coerced to numeric values. Cached funding bypasses response validation.

A single keyless public GET returned HTTP 451. Do not bypass that restriction, claim a live compatible response, or fabricate a recorded response fixture. This slice uses explicitly synthetic offline fixtures and does not register Binance as fully covered by the provider-wide canary. #332 remains open for recorded live fixtures, scheduled probing and all other remaining providers/endpoints.

## Final implementation plan

1. Add regression tests before changes for the malformed-selected-row partial-publication bug, boolean coercion and invalid cached funding. Retain valid-cohort cache behavior.
2. Add a small stdlib-only Binance payload helper with fixed diagnostic codes. Accept the existing bulk response list and inspect row structure/symbols before selecting requested USDT pairs. Normalize only selected rates; reject missing, non-numeric, boolean, non-finite, overflow and outside-[-1,1] selected rates. Reject duplicate selected symbols. Unselected instruments can legitimately have no funding rate and must not invalidate valid requested perpetuals. Missing requested pairs are permitted (not every tracked coin has a listed USDT perpetual); do not claim cohort completeness.
3. Validate the entire selected batch before returning or caching any value. Validate nonempty cached maps as numeric finite bounded rates whose keys belong to the exact requested cohort. Malformed/foreign-key caches are not returned; attempt one normal fetch path to recover. Empty caches do not suppress recovery.
4. Preserve optional funding semantics: acquisition/payload failure yields an empty funding map, so the component is unavailable and its weight is redistributed. Preserve the fatal MissingDependencyError convention. Do not cache failure/partial results. Cache-write failure must not discard otherwise validated optional data. Keep diagnostics fixed, with no provider values, raw bodies or exception text.
5. Add an explicit scope/behavior note to the crypto skill and bilingual guides; update CHANGELOG. Rebuild the crypto .skill and resync its marketplace mirror. No scoring thresholds, report schema, CoinGecko contracts, shared provider tooling, workflows, credentials or settings changes.

## Acceptance and validation

- A valid prefix followed by any invalid selected row yields no usable partial map and writes no new cache; the real funding calculator/pipeline marks funding unavailable.
- Valid string/numeric rates, zero and boundaries -1/1 remain valid; malformed strings, booleans, None, NaN/Infinity, huge integers and out-of-range rates cannot be published/cached.
- Valid partial listings and irrelevant delivery/non-USDT rows remain compatible; duplicate selected rows and malformed response containers fail closed.
- Valid cache avoids network; invalid/corrupt/foreign-cohort cache refreshes and is replaced only by a wholly valid result. Failed refresh never returns stale invalid data.
- Offline fake transport covers HTTP 451/429/5xx and transport exceptions without a live request; missing requests still propagates as MissingDependencyError.
- Run crypto suite and isolated marketplace test, package/source and plugin byte-drift checks, CLI dependency/error checks, Ruff check/format, required repository hooks and appropriate broader tests. Separate local evidence from hosted CI and live acquisition.

## Review and delivery gates

Independent subagent plan review before implementation, up to three rounds; address all actionable findings and record the final plan. Independent subagent code review after implementation, up to three rounds; fix findings, rerun relevant checks, then commit and create an English PR. Do not merge or close #332 in this task. Recheck overlap and head/base before publishing.

## Review log

Plan round 1: APPROVE, no actionable findings. Independent reviewer confirmed the reproduced defects, partial-listing compatibility, whole-batch/cache validation, MissingDependencyError preservation and the honest HTTP 451/live-evidence boundary. This is the final plan; implementation may proceed. No additional plan rounds are needed.

Code round 1: APPROVE, no actionable findings. Reviewer independently ran 198 crypto tests, source/package/plugin synchronization checks, malformed-row permutations and additional numeric-boundary probes. Confirmed optional funding compatibility and explicit live/canary limitations.

Code round 2: APPROVE, no new findings. After regenerating the generator-owned EN guide, reviewer verified its behavior/limitations, skill-doc drift, source/package/plugin consistency and whitespace. No runtime or test changes occurred after round 1. This is the final reviewed implementation.

## Validation record

- TDD baseline: 35 failed / 5 passed against the unchanged implementation.
- Implemented crypto suite and isolated marketplace regression: 198 passed.
- CI-equivalent crypto coverage command: 198 passed, 94% overall; new boundary helper 97%.
- Ruff check and format: passed. Broader required checks are recorded in the PR.
- Public acquisition: one keyless GET, HTTP 451; no successful live response or scheduled-run claim.
- All 76 matrix rows verified: 75 skill rows passed (13,532 tests), then the repo-scripts row passed under system Bash (5,132 passed / 1 skipped). Total successful tests: 18,664; two environment-dependent skips overall (optional finvizfinance and the Ruff-0.9.6-specific format test).
- The initial common-row run timed out in unchanged dashboard publication tests using Homebrew Bash. Those 15 tests and the complete common row passed with macOS system Bash first in PATH; no implementation change was needed.
- Normal staged-file pre-commit checks and strict metadata pre-push passed. The all-files hook attempt stalled in an existing large-file Git-attribute scan; it is not recorded as passed. Existing provider contracts (18), docs/catalog/snapshot drift, packaged dependencies and source/plugin mirrors passed.
