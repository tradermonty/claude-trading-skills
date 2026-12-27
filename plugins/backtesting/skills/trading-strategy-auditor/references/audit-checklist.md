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

## Probes

Origins are in brackets. A probe that needs an imported file stays `NOT_TESTED` (with its class floor) until the file is supplied and accepted.

| Check | Probe | Class | Behavior |
|---|---|---|---|
| A1 | `calendar_declared`, `strategy_series_verified`, `metrics_recomputed` | testability | computed |
| A1 | `reported_vs_recomputed` | testability if a series metric is reported, else optional | computed |
| A1 | `upstream_assessment` | optional, blockers always kept | backtest-expert and manifoldbt decisions and every upstream blocking reason, as untrusted text. `DEPLOY` is a score, never approval |
| A1 | `upstream_inputs_consistency` | optional | upstream `max_drawdown_pct / 100` against the recomputed drawdown, tolerance 0.0005. A mismatch is the INSUFFICIENT blocker `upstream_binding_doubt`, never INVALID |
| A1 | `upstream_context` | optional | edge-strategy-reviewer JSON and quant research plan. A design review satisfies no A-check; it only records that a draft was qualified for testing |
| A1 | `replay_divergence` | optional | the auditor recomputes divergence between the strategy and the replayed series. Same-code divergence is INVALID_BACKTEST; an independent implementation that disagrees is INSUFFICIENT_EVIDENCE |
| A2 | `declared_clock` | advancement, declared consistency | computed from `trading_clock`. A lag of 1 or more passes. `next_session_open` or `next_session_close` with `execution_lag_sessions` 0 contradicts itself, as does a manifoldbt `signal_delay` that differs from the declared lag (INSUFFICIENT blocker `clock_contradiction`). Same-session execution is `same_bar_execution_declared`; `other` is `clock_unspecified`. `same_session_close` with a lag of 1 or more is also a `clock_contradiction` (WARN, HOLD) |
| A2 | `future_perturbation` | advancement | imported perturbation evidence. Any changed decision or weight is INVALID_BACKTEST. A tolerance looser than 1e-6 is a HOLD blocker. The PASS lists tested and untested inputs and holds only for them |
| A2 | `perturbation_coverage` | advancement | every `decision_inputs` entry must be in `perturbed_inputs`; an undeclared list is a HOLD blocker |
| A2 | `timestamp_trace` | optional | NOT_TESTED, no import schema |
| A2 | `look_ahead_unchecked` panel flag | conditional | a research-panel gate flag, a HOLD blocker unless predeclared as accepted |
| A3 | `panel_check` | advancement | research-panel report: status, hash identity, scope binding. A stale pinned hash quarantines. An unpinned panel is NOT_TESTED. When A3 is not applicable the check record stays `NOT_APPLICABLE` but still holds `dividend_treatment` |
| A3 | `panel_warnings`, `provider_limits` | info | notes. Provider accuracy is never verified |
| A3 | `dividend_treatment` | advancement, declared consistency | computed |
| A3 | `survivorship_unchecked` panel flag | conditional | as above |
| A4 | `fills_sanity` | optional | computed from fills inside the claim period and on or before `as_of`; impossible fill is INVALID_BACKTEST. Without a calendar a same-day or too-early fill still fails; spacing that needs session counts is NOT_TESTED |
| A4 | `trade_reconciliation` | advancement if fills or a trade-level claim exist | computed from fills inside the claim period; earlier fills only rebuild carried positions, and a close with no opening fill on record is NOT_TESTED. Excluded fills are counted in `fills_excluded_outside_period` |
| A4 | `cost_stress` | advancement | break-even cost c* by bisection on 0 to 1000 bps of one-way cost times turnover. Needs a turnover column on the strategy series. No root means no break-even in range. If a cost drives any period return to -100% or below, no break-even is defined and the probe is NOT_TESTED. c* below `cost_stress_min_bps` (10) is `cost_stress_fragile` |
| A4 | `price_availability`, `capacity`, `borrow`, `financing` | optional | NOT_TESTED, no source |
| A5 | `paired_inputs` | testability | comparator verified and aligned, at least 126 aligned return days |
| A5 | `goal_inputs` | testability for income and rebound | distributions or episodes CSV present |
| A5 | `paired_interval` | advancement | paired stationary bootstrap (Politis and Romano) on the improvement. Block lengths ceil(L0/2), L0 and 2*L0, where L0 is the ceiling of the cube root of the sample size. Percentile interval at the declared confidence, 2,000 resamples by default, seed 20261066. Outcomes: supported, inconclusive (HOLD, never proof of no effect), unlikely_indicative, ruled_out. `max_drawdown` is labelled distorted by resampling: it can never rule an improvement out and never archives |
| A5 | `goal_measure` | advancement | goal-specific number: net excess return, income by trailing 12-month windows ending at the last strategy date (a window that starts more than 7 calendar days before the first return date is partial and dropped; fewer than two full windows means NOT_TESTED), drawdown reduction and upside forgone, or rebound recovery. Hedge and diversifier measures are shown as info |
| A6 | `trial_count` | testability if `selection_adjusted`, else advancement | a complete trial ledger, or NOT_TESTED. Unknown trial counts stay unknown and no adjustment is invented. A partial ledger or a quant plan with an incomplete history makes the count unknown |
| A6 | `holdout_reuse` | advancement | a reused holdout is disclosed and never called fresh; the report adds the stopping guidance to freeze the rule or stop |
| A6 | `deflated_sharpe` | optional (advancement with `min_dsr`) | Bailey and Lopez de Prado. Needs a complete ledger and at least 30 returns. The effective trial count is bounded to 2 or more and no more than the raw count; the raw count is labelled a conservative upper bound. Annualized trial Sharpes are divided by the square root of the periods per year. Identical trial Sharpes leave nothing to deflate: NOT_TESTED, never a DSR value |
| A7 | `sensitivity_variants` | advancement | no variant may flip the sign, and at least 80% of the variants (`fragility_share_min`) must meet the minimum improvement. Needs a predeclared grid (`predeclared_grid` and `sensitivity_grid` provenance). The imported base must match the recomputed improvement |
| A7 | `concentration` | advancement | share of the total paired excess from the top 5 days and from the top calendar month, each at most `concentration_max` (0.5) |
| A7 | `leave_one_year_out` | info | only with `leave_one_out: ["calendar_year"]`; see below. It never changes a status or the disposition |
| A7 | `ml_ablation` | advancement if `has_ml_component` | needs an ablation variant |
| A7 | `residual_sensitivity` | info | residual-edge model variants, shown as untrusted text |
| A8 | `exposure_matched_control` | advancement | the paired interval of the strategy against the control. A control the strategy does not beat is `explained_by_simpler_control` (HOLD). Returns identical to the control never support a timing claim |
| A8 | `hindsight_controls` | info | a control fitted with hindsight is diagnostic only, never a pass criterion |
| A8 | `factor_tilts` | optional | residual-edge verdict. `REVIEW_REQUIRED` blocks even with `RESIDUAL_EDGE` |
| A9 | `stress_windows` | per applicability table | computed from supplied series; retrospective windows or one window above 50% of the total excess is WARN, HOLD. Every window and the normal period need at least 5 observed sessions; otherwise NOT_TESTED with blocker `stress_window_unobserved` (INSUFFICIENT_EVIDENCE for a hedge goal) |
| A9 | `residual_regimes` | info | residual-edge regimes, shown as untrusted text |
| A10 | `funded_identity` | testability | computed from the declared `initial_capital`, currency, rebalance, cost model and alignment. All three declared fields are needed on both series; a missing one is NOT_TESTED, a difference is FAIL. NAV levels are not read as capital |
| A10 | `incremental` | advancement | paired interval of the portfolio with the candidate against the base portfolio |
| A10 | `hedge_split` | testability for hedge | computed: stress benefit inside windows, annualized drag outside. Without the base portfolio the contribution is unverified. Every window and the normal period need at least 5 sessions; otherwise NOT_TESTED with `stress_window_unobserved` |

## Leave one calendar year out

`concentration` looks at days and one month, so a gain spread over a single year passes it. With `leave_one_out: ["calendar_year"]` in the manifest, each calendar year is removed in turn, on the same dates from the strategy and the comparator. Years are taken by calendar date, so the first and last may be partial; `sessions_removed` shows their size.

This is a sensitivity on masked returns, not a rerun. The sessions around the gap are joined and compounded as if consecutive, so positions, capital and signals that would have carried across it are not rebuilt, and a drawdown can span the gap.

| Field | Meaning |
|---|---|
| `sessions_left` | return sessions that remain; below 126 (the `paired_inputs` minimum) the year is not tested and its figures are null |
| `strategy_return`, `comparator_return`, `return_difference` | compounded over the sessions left, strategy minus comparator |
| `annualized_difference` | the same with each side annualized geometrically over the sessions left |
| `strategy_max_drawdown`, `comparator_max_drawdown` | on the joined path |
| `paired_excess` | sum of the daily differences over the sessions left |
| `share_of_total_excess` | sum for the removed year over the sum for the full sample, as in `concentration`; null when that total is not positive. Above 100% means the other years lost |

A lead counts as gone when the paired excess or the return difference is above `metric_abs` in the full sample and at or below it without the year.

| Status | Meaning |
|---|---|
| WARN | the lead is gone without at least one year, listed in `years_the_lead_depends_on` |
| NOT_TESTED | no year removes the lead, but at least one could not be tested; or there is no lead in the full sample; or the series are not verified and aligned |
| PASS | every year was left out and some lead remained. How much is in the table; it is not evidence of robustness |

The status looks at the return lead only, also when `primary_metric` is a drawdown or a Sharpe ratio.

## Full Audit evidence checklist

A full audit needs, in addition to Standard inputs, all of the following listed under `full_audit_evidence` and bound by hash: a frozen rules artifact, a code artifact or a `code_ref` with a commit, an environment record, at least one dated source data artifact, seeds, a replay whose divergence the auditor recomputed from a replayed series, and a perturbation evidence file. If any is missing the report stays `standard_audit` and `mode_notes` names what is missing. Label an external replay as external, and distinguish a same-code replay from an independent implementation.
