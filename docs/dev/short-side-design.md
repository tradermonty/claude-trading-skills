# Short-side research workflow proposal (#715)

Status: awaiting maintainer decisions. Keep the Navigator response
`manifest_status: deferred`. No skillset, workflow or routing change is
authorized by this proposal. Nothing here is a trade recommendation.

## Proposed decisions

| Question | Proposed choice | Why |
|---|---|---|
| Audience | Reuse `short-strategy-trader` and require an explicit statement of prior short-selling experience for this request | An intent match cannot establish experience. A second persona would still need confirmation. |
| Admission | Require explicit equity short research intent and experience together | Never infer eligibility from a ticker, bearish sentiment or a prior session. |
| Scope | Limit the first `advanced-satellite` release to `risk-off-short-daily` | Leave options, event and thematic strategies for separate reviews under the broader vision. |
| Safeguards | Require the ordered checks below with human confirmation and no overrides | An unanswered question cannot authorize the next step. |

Until routing is approved, or if eligibility is missing, explain the gap:
“Short-side planning is unavailable here. I can explain the risks or help
review the market environment.” Do not offer a candidate list or plan.
Keep unrelated intents such as short holding periods and written options
on their existing routes.

## Proposed gates after approval

1. Read the current session's `market-regime-daily` evidence and the human
   `exposure_decision`. This decision concerns swing exposure. None of
   allowed, restricted or cash-priority alone establishes short eligibility.
   Require an explicit human risk-off assessment and separate permission
   for this research. Stop on missing, stale or conflicting evidence, or
   any restriction prohibiting new risk. Define freshness and the additional
   permission field before implementing the workflow.
2. Run `drawdown-circuit-breaker`. Require a current clear result. A halt,
   reduced-risk state, unknown status or absent history stops the workflow.
3. Ask the user to confirm current borrow availability, locate, cost,
   recall risk and applicable short-sale restrictions (SSR). Stop on
   missing confirmation, active restriction or unknown state. Do not
   access a broker or collect account identifiers.
4. Require `pre-trade-discipline-gate` and a human review of loss limits,
   gaps, squeezes and exit assumptions. A short can lose more than its
   initial value. Stops cannot guarantee a fill price. Reject incomplete,
   failed or overridden checks.
5. Only then allow `parabolic-short-trade-planner` to produce an educational
   scenario. Require a separate human review of the output. Never place
   orders. Invalidate downstream confirmations if inputs or session change.

## Offline acceptance matrix for the implementation PR

Use fictional symbol DEMO, fixed dates and local inputs. Record reached
steps and assert zero planner calls for every stopped case.

| Variation from an eligible fictional case | Expected result |
|---|---|
| No experience, negation, ambiguous answer, or different persona | Explain the gap |
| Short-term holding question or option writing | Existing unrelated route |
| Missing, stale or contradictory regime, or cash priority alone | Stop before drawdown |
| Halt, reduced risk or unavailable history | Stop before borrow review |
| No locate, unknown cost, active or unknown SSR | Stop before discipline review |
| Checklist rejected, unanswered or overridden | Stop before planner |
| Change session or symbol after confirmation | Discard stale confirmations |
| All checks pass, final human review pending | One scenario, no execution |

Replay each gate with a missing answer and an explicit refusal. Require
English and Japanese routing tests, strict workflow and skillset validation,
and both generated guides. Record the maintainer decision on each row of
the proposal and the regime contract before writing manifests.
