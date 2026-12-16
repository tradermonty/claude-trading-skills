# Audit Checklist: A1-A10, Requirement Classes and Status

## Requirement classes

| Class | Meaning | Effect when not PASS |
|---|---|---|
| `testability` | the declared claim cannot be evaluated without it | blocker with floor INSUFFICIENT_EVIDENCE |
| `advancement` | needed before SHADOW_REVIEW_CANDIDATE, not to evaluate the claim | blocker with floor HOLD |
| `optional` | computed when inputs exist | no blocker, except a FAIL with a defined floor (for example an impossible fill, INVALID_BACKTEST) |
| `info` | context | recorded as a note; never affects status |
| `declared_consistency` | a subtype of advancement: checks that the manifest's own declarations are present and consistent | may PASS on `reported` origin with `pass_basis: "declared and internally consistent; not independently verified"` |

Only two probes are declared-consistency probes: A2 `declared_clock` and A3 `dividend_treatment`. No other probe passes on reported evidence.

A check's status is the worst (FAIL > NOT_TESTED > WARN > PASS) of its testability and advancement probes and of every optional probe that emits a blocker, whatever that probe's status. An optional probe without a blocker, and every info probe, never changes the status; when nothing is left to aggregate the status is PASS if some probe ran and NOT_TESTED otherwise, and the check severity shows a warning when an optional probe was WARN or FAIL. A9 stress-window warnings always emit a HOLD blocker, so they aggregate even when the probe is optional. `NOT_APPLICABLE` needs a documented rule and is never set because data are missing.

Evidence origins: `reported` (from the manifest or an unverified file), `imported`, `independently_calculated`, `replayed`.

## Applicability by goal and scope

| Check | Rule |
|---|---|
| A1-A8 | applicable for every goal |
| A3 | not applicable only for a `single_instrument` universe with a non-empty `justification`. `dividend_treatment` still runs as a pair probe |
| A9 | probes are advancement for `hedge`, `rebound`, `risk_control`; optional otherwise |
| A10 | applicable when `claim_scope = portfolio` or goal is `hedge` or `diversifier`; otherwise not applicable with the reason "standalone research claim; portfolio contribution out of scope" |

Goal measures: return needs net excess return; income needs distributions, cuts and total return; hedge needs funded stress benefit and normal-period drag; rebound needs independent episodes and recovery time; risk control needs drawdown reduction and upside forgone; diversifier needs marginal portfolio benefit.

## Probes and status in this version

| Check | Probe | Class | This version |
|---|---|---|---|
| A1 | `calendar_declared`, `strategy_series_verified`, `metrics_recomputed` | testability | computed |
| A1 | `reported_vs_recomputed` | testability if a series metric is reported, else optional | computed |
| A1 | `upstream_inputs_consistency`, `upstream_context`, `replay_divergence` | optional | NOT_TESTED; declared files give a HOLD blocker |
| A2 | `declared_clock` | advancement, declared consistency | computed from `trading_clock`. A lag of 1 or more passes. `next_session_open` or `next_session_close` with `execution_lag_sessions` 0 contradicts itself: WARN with the HOLD blocker `clock_contradiction`. Same-session execution is `same_bar_execution_declared`; `other` is `clock_unspecified` |
| A2 | `future_perturbation`, `perturbation_coverage` | advancement | NOT_TESTED (importer next release) |
| A2 | `timestamp_trace` | optional | NOT_TESTED, no source |
| A3 | `panel_check` | advancement | NOT_TESTED (adapter next release). When A3 is not applicable the check record stays `NOT_APPLICABLE` but still holds the `dividend_treatment` probe, so its blockers carry check id A3 |
| A3 | `provider_limits` | info | note |
| A3 | `dividend_treatment` | advancement, declared consistency | computed |
| A4 | `fills_sanity` | optional | computed when fills exist; impossible fill is INVALID_BACKTEST. A next-session execution implies a lag of at least 1 session even when `execution_lag_sessions` is 0 |
| A4 | `trade_reconciliation` | advancement if fills or a trade-level claim exist | computed. Fills but no reported counts: derived and PASS. Trade-level claim without fills: NOT_TESTED, HOLD. Neither: NOT_TESTED, no blocker |
| A4 | `cost_stress` | advancement | NOT_TESTED |
| A4 | `price_availability`, `capacity`, `borrow`, `financing` | optional | NOT_TESTED, no source |
| A5 | `paired_inputs` | testability | comparator verified and aligned, at least 126 aligned return days |
| A5 | `goal_inputs` | testability for income and rebound | distributions or episodes CSV present |
| A5 | `paired_interval`, `goal_measure` | advancement | NOT_TESTED (bootstrap next release) |
| A6 | `trial_count` | testability if `selection_adjusted`, else advancement | NOT_TESTED. Unknown trial counts stay unknown |
| A6 | `holdout_reuse` | advancement | NOT_TESTED |
| A6 | `deflated_sharpe` | optional (advancement with `min_dsr`) | NOT_TESTED |
| A7 | `sensitivity_variants`, `concentration` | advancement | NOT_TESTED |
| A7 | `ml_ablation` | advancement if `has_ml_component` | NOT_TESTED |
| A8 | `exposure_matched_control` | advancement | NOT_TESTED |
| A8 | `hindsight_controls` | info | note |
| A8 | `factor_tilts` | optional | NOT_TESTED |
| A9 | `stress_windows` | per applicability table | computed from supplied series; retrospective windows or one window above 50% of the total excess is WARN, HOLD |
| A10 | `funded_identity` | testability | computed (capital, currency, rebalance, cost model, alignment) |
| A10 | `incremental` | advancement | point estimates shown; interval NOT_TESTED |
| A10 | `hedge_split` | testability for hedge | computed: stress benefit inside windows, annualized drag outside |

## Full Audit evidence checklist

A full audit needs, in addition to Standard inputs: a frozen rules artifact, a code reference or snapshot, an environment record, dated source data, seeds, at least one replay and one perturbation evidence file. In this version these files are hash-checked and listed; none is parsed, and the requested mode is capped at `standard_audit`. Label an external replay as external, and distinguish a same-code replay from an independent implementation.
