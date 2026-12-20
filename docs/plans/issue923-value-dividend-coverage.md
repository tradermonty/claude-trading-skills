# Issue #923: value-dividend-screener coverage slice

Base: main 29433b83d676ba373818716abf981e6dd59ed6fa. Branch: `fix/923-value-dividend-coverage`, in an isolated worktree.

## Scope and compatibility

Add the shared schema-1.0 `evaluation_coverage` contract to value-dividend-screener only. Preserve screening thresholds, ranking, fallback scores, request sequence/budget, output paths, provenance, and existing `ZERO_RESULT_REASON`/exit/no-report behavior. Missing evidence must never increase coverage, even where legacy scoring keeps a fallback row. Do not close parent #923: six producers remain. Do not merge or modify unrelated draft #1087.

## Coverage semantics

1. Count unique nonblank symbols. FMP universe is all named non-ETF/non-fund company-screener rows before yield/ratios/candidate cap. FINVIZ universe is every requested pre-screen symbol before quote enrichment. Duplicate symbols count once; invalid unnamed rows name no member. Empty/failed universe yields universe 0/not_evaluable, without inventing a symbol.
2. Maintain a per-symbol ledger independent of the old empty-result `decided` set. Initialize named members as not_requested. Valid observed yield or ratio rejection counts evaluated without downstream inputs. Excluded-by-cap members are candidate_limit. Retain failed quote/ratio members and members skipped after a rate stop. `--top` and RSI output preference never shrink the declared universe.
3. Capture each fetch's error reason immediately, before the next request clears client state: rate_limited, plan_gated, provider_error, missing_data, invalid_data. No exception strings, response bodies or credentials in coverage. A later successful request for the same component may resolve its earlier acquisition failure; an unrelated success may not. Required-but-short histories are insufficient_history. Rate-stop current member uses rate_limited; unstarted members use not_requested (candidate-limit retains candidate_limit).
4. A detailed measured threshold rejection counts only with usable evidence for that rejecting criterion (finite observed EPS/revenue; a finite computed dividend CAGR below threshold; a finite observed yield; measured dividend-volatility rejection). Missing/empty dividend history, unavailable cadence, missing EPS and short income history do not count as measured rejection. Earlier irrelevant fetch failures need not invalidate a genuine terminal rejection.
5. A qualifying/ranked member needs usable evidence for required growth, RSI, valuation, dividend stability, sustainability, financial-health and quality components. Detect absent/null/non-finite inputs and fallback-only scores without changing historical ranking. Include additive row `evaluation_unavailable` mapping component -> reason, and count each incomplete symbol once using documented stable component order. Do not imply an incomplete ranked row was fully evaluated. REIT sustainability uses the existing supported FFO branch; do not demand non-REIT net income when not used. Validate actual fields/denominators consumed, not just nonempty payloads.
6. Fill `stats['evaluation_coverage']` on all normal return and existing FMPPlanRestrictedError paths. Nonempty JSON gets the block at top level. Print evaluated/total, verdict and reason counts in the console, including an 'undetermined' warning for incomplete zero results. No new artifact on legacy no-report exits. Extend the existing SKILL-driven Markdown report template and instructions to show counts/verdict beside Total Results, unavailable components/fallback warning, and undetermined for incomplete zero conclusions. No new Markdown generator is needed.

## TDD and implementation

Add deterministic, network-free regression fixtures first, run them against base and record expected failures, then implement the pipeline ledger and helper copy. Cover FMP/FINVIZ complete, partial and all-fetches-fail/not_evaluable; measured rejection versus missing EPS/revenue/dividend evidence; failures preserved across later successful fetches; invalid/non-finite values; missing ranking components; REIT evidence; duplicates; cap/rate stops; --top independence; nonempty CLI JSON; empty CLI no-report/exit compatibility; credential-safe diagnostics. Keep existing tests as compatibility checks. Use canonical `scripts/evaluation_coverage.py` byte-identical copy, and register it in shared parity tests.

Update `docs/dev/evaluation-coverage-contract.md` with exact universe/reason/no-report semantics, add the skill to implemented producers and remove only this skill from the remaining list. Update SKILL, report template, CHANGELOG and relevant output descriptions. Preserve provenance. Reset value-dividend security_review to not_verified in skills-index and baseline because new skill-specific security evidence is not being re-established; preserve other skills and all other axes. Record rationale instead of claiming new verification passes.

Regenerate only this skill's plugin mirror and .skill archive with repository commands; verify byte parity/archive membership excludes tests and local files. Validate the entire skill test suite, shared coverage/verification tests, relevant package/plugin/dependency/drift checks, Ruff and credential/security checks. Distinguish offline fixture evidence from live market-data behavior.

## Independent reviews and delivery

Submit this plan to a sub-agent for objective review; address findings and repeat up to 3 rounds before implementation. Submit the completed exact diff to an independent code reviewer; fix actionable findings and repeat up to 3 rounds. If findings remain, report them instead of claiming clean. After clean review and appropriate local checks, recheck branch overlap/main, commit, push, create PR with `Refs #923` and the explicitly partial scope, inspect hosted CI and report PR plus any remaining gate. Do not merge or close #923.

## Final plan review

Independent plan review, round 1: approved, no must-fix findings. The reviewer checked the current pipeline, shared contract, manual Markdown boundary and legacy zero-result/credential fixtures. Clarification: a legacy zero-result exit can remain zero for short measured income history or clean empty dividend history even though the new coverage remains unavailable; the console must say undetermined. Regenerate derived metadata only when its drift check requires it; preserve hand-written EN/JA pages and historical verification evidence.

Valuation coverage requires finite observed P/E and P/B in both modes. A successful FINVIZ pre-screen does not supply the ratios subsequently reported from FMP. Missing FINVIZ-mode ratio enrichment therefore annotates an existing row as unavailable; it does not add a new exclusion or change its score. Coverage classification must use the REIT branch chosen by the unchanged calculator; do not copy new profile flags into the stock in a way that changes that branch.

## Validation record

- Unchanged skill baseline: `python -m pytest skills/value-dividend-screener/scripts/tests -q` — 370 passed.
- Shared vendored-copy registry regression, before implementation: `python -m pytest scripts/tests/test_evaluation_coverage.py::test_standalone_copies_match_shared_contract -q` — expected failure because the Value standalone helper was absent.
- Verification reset: baseline parity tests passed (12 tests), strict index validation passed. Catalog, Navigator snapshot and quality dashboard checks found no derived drift, so those artifacts were preserved.
