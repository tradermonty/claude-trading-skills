# Issue #993: stop treating missing CANSLIM evidence as measurements

## Selection and scope

Base main: `5a746713a0bafe80e39e40a1523585fe8d13c605`.
Branch: `codex/issue993-canslim-missing-evidence-20261208`.
New worktree: `/private/tmp/cts-issue993-20261208`.

Open Issues/PRs, comments, branches, registered worktrees and this thread's agents
were checked before selection. #967 has a reserved worktree; #652 and #513 also
have existing work. #994 explicitly has low priority. #993 is an independently
reproducible current scoring defect affecting real stable-quote input, so it is
prioritized over speculative CSV protection and larger cross-provider projects.
No matching #993 work was found. Preserve the dirty root and all other worktrees.

Limit changes to CANSLIM's N/A calculators, their pipeline/report integration,
regressions, relevant skill/EN/JA/coverage documentation and generated copies.
Do not change shared FMP clients/contracts, provider acquisition, scoring weights,
the seven-component schema, other screeners, broker behavior or existing state.
Use synthetic HTTP responses; no credentials or live API calls.

## Confirmed baseline

- A quote at 110 / yearHigh 110 / volume 2,000,000 with absent avgVolume scores
  N=60 and error=None; adding measured avgVolume=900,000 scores N=100.
- EPS [8, 4, 2, 1] without annual revenue scores A=82; proportional measured
  revenue scores A=100. Missing revenue is appended as fabricated zero.
- Existing `_component_reason()` only observes calculator errors, so these
  results appear fully evaluated despite unavailable evidence.

## Final implementation plan

1. Write regressions first for both reproductions and the real fake-HTTP CLI.
   Do not patch the calculators or scoring in integration cases. Verify reports,
   evaluation_unavailable, whole-universe coverage and call counts.
2. Fetch the existing 90-bar S history once before N; share it with S. Preserve
   valid positive finite quote avgVolume when provided. Otherwise derive an
   arithmetic average from 50 historical volumes, excluding the newest bar so
   the possible current session never contributes to its own comparison. Require
   at least 51 newest-first rows; do not skip bad consumed rows to fill the
   window. Volumes must be numeric, finite and nonnegative (never bool); the
   average must be positive. Reuse the existing price-bar validation helper.
   This is a documented 50-bar reference, not a claim to reproduce the provider's
   undocumented average. No extra API call or timestamp inference is introduced.
3. A missing/invalid current volume or unusable average returns an explicit N
   error and unknown breakout/volume ratio, with the existing unavailable score
   fallback. Existing coverage then marks N unavailable rather than measuring
   "no breakout". Preserve normal scoring and the strict >1.4 volume threshold.
   Expose whether the average came from the quote or historical reference.
   Identify the unavailable input explicitly. Only when N requires the history
   average and that fetch failed, propagate its immediately captured reason
   (plan_gated/rate_limited/provider_error/etc.) to N. Missing or invalid quote
   fields retain their own missing-data reason; never inherit a stale fetch error.
4. Keep all four annual revenue values as measurements or unknowns. Compute
   revenue CAGR only with four finite nonnegative values and a positive opening
   denominator. Genuine ending zero is measured (-100% CAGR), not missing.
   When revenue validation is unavailable, retain the EPS-only score/stability,
   skip the buyback penalty, leave revenue CAGR null, and attach an explicit
   calculator error/quality warning so A is unavailable in coverage. Preserve
   real nonpositive EPS as a measured rejection and all valid-input scoring.
5. Render unavailable N volume/revenue validation clearly in per-stock Markdown,
   in addition to the existing whole-report undetermined warning. Update the
   skill, EN/JA guides and coverage contract, and add CHANGELOG. Regenerate only
   the CANSLIM package and marketplace copies; keep unrelated files unchanged.

## Acceptance and tests

- Stable-shaped quote without avgVolume plus usable history: breakout recovered,
  N=100 for the issue example and complete coverage when other inputs are valid.
- A valid quote average keeps existing scores without needing a history average.
- Absent/short/zero-average history and null/bool/nonfinite/negative/bad consumed
  volume are unavailable, never a false measured no-breakout; no partial-window
  salvage. Current volume zero is a valid measured no-breakout.
- The newest history bar is excluded; a large newest-bar volume cannot change
  the denominator. Exactly the configured 50 reference bars are consumed.
- Missing/null/invalid revenue at any of four positions, and zero opening revenue,
  produce no fabricated CAGR/buyback penalty and unavailable A. Real ending-zero
  and flat revenue retain measured penalties; normal revenue retains A=100.
- CLI complete/partial/not_evaluable fixtures verify N/A reasons, JSON nulls,
  Markdown diagnostics and no additional history fetch. Keep --disable-rs,
  measured EPS rejection, other valid component behavior and existing exits.
- Stable quote without avgVolume plus failed 90-bar fetch (402/429/500) retains
  the fetch reason on N and the whole-universe reason. A usable quote average
  plus history failure leaves N evaluated; invalid current volume is never
  mislabeled with the history's failure reason.
- Exercise isolated marketplace/archive copies against deterministic fixtures.
- Run CANSLIM tests and relevant coverage/report/document/package checks. Run
  repository Ruff/format/codespell, staged-file pre-commit, strict metadata and
  required full test matrix with system Bash and a dedicated uv cache. Run the
  matrix outside the sandbox because existing tests bind localhost/IPC sockets;
  retain skip/failure evidence accurately.

## Review and delivery

Obtain objective plan review before implementation. Fix findings and repeat at
most three times; a clean approval does not require redundant rounds. After
implementation, obtain independent code review with the same maximum. If any
findings remain, do not claim the plan/code approved. Record each outcome here.

After validation and approval, recheck live main/Issue/PR overlap, commit and
create an English PR with `Closes #993`. Do not merge or close the Issue in this
task. Keep hosted CI separate from local validation.

## Review log

- Plan round 1: P2 addressed. Preserve the history acquisition reason when N
  depends on that failed history rather than masking it as missing quote data;
  add the failure-source and available-quote-average CLI regressions above.
- Plan round 2: APPROVE; no outstanding findings. This is the final plan.
- Code round 1: no functional findings; one P2 evidence finding addressed. The
  existing CANSLIM security pass only referenced the old 2026-11-22 review.
  Re-establish the relevant checks and update only that skill's baseline record.
- Code round 2: APPROVE; no unresolved findings. The independent reviewer
  verified the refreshed collector result, baseline parity, source hashes and
  strict metadata checks; functional code was unchanged from round 1.

## Implementation evidence

- Pre-change CANSLIM baseline: 621 passed. The new calculator regressions first
  failed (56 failed / two passed); both installed-copy regressions also failed
  before package/plugin regeneration.
- Final focused CANSLIM suite: 705 passed, including real fake-HTTP CLI and
  isolated marketplace/archive cases. Related coverage/documented-CLI/import
  tests: 89 passed.
- Reusing the bundled price helper initially broke direct calculator demos;
  isolated regressions caught this and the demos now resolve the parent helper
  explicitly. Both run under `python -I` from a foreign directory.
- Normal staged-file pre-commit, package/plugin/document drift, strict metadata,
  whitespace and focused Ruff checks passed. Repository-wide Ruff/format (1,224
  files) and codespell passed.
- Required full matrix completed before the documentation-only rebase: **79/79 rows passed,
  19,442 tests passed / two environment skips**. The skips are optional
  finvizfinance unavailable and the legacy formatter test requiring Ruff 0.9.6
  while the locked environment supplies 0.17.6. The common row passed 5,199 tests
  with its one skip and three existing boundary/duplicate-member warnings.
  System Bash, a dedicated uv cache and an environment allowing localhost/IPC
  were used; no test was excluded or modified to bypass a failure.

## Pre-publication integration

Main advanced to `7c8f30697af26eccfefcd168b9fc8599cfd40eb6` while validation was
running (PR #996, Japanese guide parity). Rebased the reviewed implementation
onto that main without conflicts. The four reviewed runtime hashes above remain
unchanged; both upstream Japanese command corrections and this Issue's evidence
documentation are retained. A third independent code-review round checks this
integration delta. The full matrix is repeated on the integrated tree.

- Code round 3: APPROVE; the independent reviewer confirmed the integration
  delta exactly matches upstream #996, both Japanese instruction sets and both
  CHANGELOG entries remain, runtime/package hashes and security evidence are
  unchanged, and parity/whitespace checks pass. No new findings.
- Post-rebase full matrix: **79/79 rows passed, 19,442 tests passed / two
  environment skips**, exit 0. The common row passed 5,199 tests / one skip.
  No runtime changes were made after the independent reviews.

## Security evidence refresh (2026-12-08)

Independent reviewer: OpenAI Codex `code_review_993`. Reviewed the changed
calculators, pipeline and report writer plus unchanged credential/network paths
in `fmp_client.py`, `finviz_stock_client.py` and `check_institutional_endpoint.py`.
Provider-supplied numeric data is validated without shell invocation; unavailable
values become null with fixed diagnostics. No credential reader, request,
dependency or report destination was added. Standalone demos add only the fixed
parent of `__file__` for the bundled helper, never a provider/user path.

Re-ran `python3 scripts/backfill_security_review.py --skill canslim-screener
--reviewer-confirmed canslim-screener --output-dir reports/issue993-security`:
exit 0, proposed passed, no gap reasons, `mechanical.clean=true`; hardcoded,
shell, exception-key-leak and network-timeout findings are empty. Also re-ran
`python3 scripts/check_skill_deps.py check`: exit 0 (the warnings concern other
skills). This updates the existing security evidence, not the other seven axes.

Final reviewed source SHA-256 (paths below `skills/canslim-screener/scripts/`):

| File | SHA-256 |
|---|---|
| calculators/growth_calculator.py | `0088e48156c32c73a6217116687371b5a9f89a5fba5a1a0842882863ae789b96` |
| calculators/new_highs_calculator.py | `e0aebcb3363c636398467157b79bdb3aaba3cd85cfb47e0ab3b7dffa75ecbe7c` |
| screen_canslim.py | `6757a741395e60afdefb44a650ea242c0865377fd8e1ae89b2bdd920d385a12d` |
| report_generator.py | `11f391cc5d3c149de2f323ff16949960802dada084d84fa979953a89e6c01317` |
