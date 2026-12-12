# Issue #967: recorded aftermarket quote slice

## Selection and scope

On 2026-12-08 the live queue contained only draft PR #962, head
`9d068c23093e85c701249680d074b282fc18a96e`, CLEAN with passing applicable checks
and no requested changes. Its two files (`workflows/README.md` and
`docs/plans/issue513-guided-entrypoint.md`) do not overlap this work.
Tracking Issue #332 was skipped because pre-existing branches already cover it;
its P1 split #967 had no corresponding branch or worktree before this run.

Implement the one endpoint whose real response can be recorded with available
access: `aftermarket-quote`. The connected FMP quote tool returned an AAPL
payload on 2026-12-08 with `bidPrice`/`askPrice`, whereas the standalone client
reads `bid`/`ask`. Record tool provenance without inventing raw HTTP status or
tier evidence. The client method is not wired into Phase 2 pre-market planning.

The local environment lacks `FMP_API_KEY`; the connected tools do not offer
#967's other four endpoints. Do not fabricate recorded fixtures for them.
This is a partial implementation, with `Refs #967` and no closing reference.

## Final implementation plan

1. Add failing client tests for the recorded list/dict responses, caching,
   canonical-key precedence (including zero), and legacy aliases.
2. Add failing root tests for the missing contract and required-field mutations,
   finite numeric values, consumer-fixture parity, and canary continuation.
3. Add a versioned recorded contract and a standalone skill-local fixture.
   Require symbol and finite non-null bidPrice/askPrice/volume/timestamp for the
   representative AAPL probe. Record observed bidSize/askSize as optional.
4. Correct the source template `scripts/fmp_client/extensions/parabolic.py.tmpl`,
   regenerate the client, and check generator drift. Preserve absent trade
   price/high/low as None, without synthesizing values from quotes.
5. Update only the covered endpoint's inventory row and explain remaining work.
   The existing dynamic canary budget grows 11 to 12 calls; a lower explicit
   cap still refuses before network access. Do not change workflow permissions.
6. Regenerate the affected skill package and sync its plugin distribution copy.
   Run Python 3.9 skill tests, root
   provider/generator regressions, lint/format, package and metadata drift checks,
   pre-commit and whitespace checks. Record failures or skipped checks accurately.
7. Obtain an independent implementation review, correct findings within three
   rounds, and commit/push/create one draft PR. Verify CI and
   `closingIssuesReferences: []`; do not merge or close the Issue.

## Plan review

- Round 1: P1 generation-source correction, P2 impact wording and recording/budget
  precision. All incorporated above.
- Round 2: independent reviewer found no additional issues; plan accepted.

## Remaining acceptance for Issue #967

Recorded fixtures/contracts, consumer required-field assertions and canary or
explicit plan-gating decisions are still required for `profile-bulk`,
`institutional-ownership/symbol-positions-summary`, `etf/holdings`, and
`commitment-of-traders-report`. Authorized provider access is needed to capture
those fixtures. Local tests do not establish direct HTTP entitlement, freshness,
or execution of the hosted weekly canary.

## Implementation review and validation

- Round 1: no code findings in the initial slice. Expanded provider tests then
  found a quote-substring fetch stub still returning the regular quote fixture;
  corrected with an exact aftermarket endpoint match.
- Round 2: reviewer reproduced the remaining expected-endpoint-set omission in
  the canary success test; added the new endpoint to that assertion.
- Full pre-commit also identified the plugin distribution copy as stale; synced
  the generated client into the plugin before the final review.
