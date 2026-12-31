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
| A7 | `leave_one_year_out` | info | remove each calendar year separately |
| A7 | `leave_one_stress_window_out` | info | remove each declared stress window separately |
| A7 | `leave_top_episodes_out` | info | remove the highest contributor, then the top two, and so on through K |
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

## Optional A7 sensitivity

A hedge may protect the portfolio during only one crisis. A strategy may earn its entire lead in one year without triggering the top-day or top-month concentration check. Use the [manifest options](manifest-schema.md#optional-a7-sensitivity) to see what remains. Each diagnostic starts with the same verified strategy and comparator and removes the **same return dates** from both. Requesting several diagnostics keeps their masks separate.

### Which dates are removed?

- **Calendar years** (`calendar_year`). Leave out one calendar year at a time, including partial first and last years. A return belongs to the year of its end date.
- **Crisis windows** (`stress_window`). Remove each `stress_windows` interval from start through end, inclusive. The manifest rejects overlapping windows, including shared end dates. Each window must be within the claim through `as_of` and cover at least five paired sessions. A window is exploratory unless `claim.provenance.stress_windows.fixed_before_testing` is true. The auditor cannot verify when the dates were chosen.
- **Ranked episodes** (`top_episodes`). Fix `top_episode_k` and the [episode boundaries](daily-series-schema.md#episodes-and-distributions-csv) before inspecting outcomes. Rank the eligible episodes once by descending **signed sum** of daily strategy returns minus comparator returns. Round only the ranking score to 12 decimal places and break ties by earlier entry and then earlier exit. Keep zero and negative contributions in the ranking. For each k from 1 to K remove the union of the first k episodes. Start after each entry close and include its exit close. Adjacent episodes may share a close but never a return. If episodes overlap or lack usable boundaries, the auditor cannot establish a ranking. If fewer than K episodes qualify, missing ranks are untested. Ranking depends on realized returns, so the result is always exploratory.

### Reading the comparison

The auditor compounds retained returns in their original order as consecutive sessions. A drawdown can span a gap. For example, two 10% losses separated by a full recovery become a 19% drawdown when the recovery is removed. This calculation leaves signals, positions and capital decisions as recorded. A full stateful rerun would require rebuilding them and providing separate evidence.

| Measure | Interpretation |
|---|---|
| `sessions_removed`, `sessions_left` | compare with the original return count in `full_sample`. The comparison requires at least 126 remaining sessions |
| `strategy_return`, `comparator_return`, `return_difference` | compound each retained series, then subtract the comparator's return from the strategy's |
| `annualized_difference` | raise each cumulative growth factor to the power P/n before subtracting. P is 365 for `all_days` or 252 otherwise. The retained count is n |
| `strategy_max_drawdown`, `comparator_max_drawdown` | positive peak-to-trough losses on the joined paths, including the initial anchor |
| Sharpe ratios | mean daily return divided by sample standard deviation and multiplied by √P, with a zero risk-free rate. An undefined ratio is null |
| `paired_excess` | signed sum of daily differences over the retained sessions. Compounding can give a different sign |
| `share_of_total_excess` | sum of daily differences on the removed dates divided by the full sum. A full sum of 1e-12 or less leaves the share undefined. Shares can exceed 100% when other dates lost money |
| Primary improvement | strategy minus comparator for `higher_is_better`, reversed for `lower_is_better`. As in A5, `cagr` uses P/n here and `mean_excess_return` uses P times mean daily excess |
| Thresholds | check the primary point estimate against `min_worthwhile_improvement` and the strategy's drawdown against `risk_limits.max_drawdown` when declared. Equality meets the minimum and stays within the drawdown limit, allowing 1e-12 for rounding. Compare both outcomes with the full sample |

A return lead requires `paired_excess` or `return_difference` above `metric_abs` plus 1e-12 for numerical noise. Check each measure separately. The year probe reports WARN if any year removes a lead and lists those years in `years_the_lead_depends_on`. Otherwise it reports NOT_TESTED when the full sample has no lead or a year cannot be tested. PASS only describes the lead that survived the exclusions.

The stress-window and ranked-episode probes report WARN if an exclusion removes a lead or changes a defined threshold comparison in either direction. A warning takes priority over an untested exclusion. Without a warning, an unavailable mask, undefined primary improvement or absence of a full-sample lead gives NOT_TESTED. Otherwise the probe reports PASS. The year probe retains its original lead-only rule.

These point comparisons never recompute bootstrap intervals, apply stop rules again, or change the original status, blockers or disposition. The existing manifest, input validation and A9 stress-window rules still apply independently.

## Optional objective comparison

The manifest key `objective_comparison` asks a separate question: does any one frozen scenario meet every declared objective, and how close is each objective to failing? Omit the key and the report is unchanged. The table never feeds A1-A10, never changes a blocker or the disposition, and never changes `trade_authorization`, which stays `NOT_AUTHORIZED`.

Declare the objectives before looking at the results. Each objective needs an `id`, a `direction` (`at_least`, `at_most`, `above` or `below`), a numeric `threshold` and a `unit`. `at_least` and `at_most` pass on equality. `above` and `below` do not. The direction sets the sign: `at_most` and `below` treat a smaller value as more headroom. Set `positive_loss` on a drawdown to record that its value is a loss under that convention. Anything added after the results were seen sets `declared_before_results` to false. That comparison is exploratory and every row stays `indeterminate`.

Bind `conditions` to one period, capital, calendar and cost model. Every metric in a row must come from the same scenario and the same `run`. A stress case is its own row with its own run. Keep rejected and incomplete rows. They stay in the table and cannot pass.

The signed `margin` is headroom in the objective's own unit. Positive means the threshold is cleared. Full precision is kept in `audit.json`. The Markdown and HTML round only for display. Do not add margins from different units into a score.

A row is `met` only when every objective clears its threshold and nothing required is missing. A known miss is `unmet`, even when another field is also missing, and the missing fields are still listed. Any other gap is `indeterminate`: a missing metric, a unit that is not the declared unit, a period end after `as_of`, a condition that differs from the declaration, a required stress case that is absent or not met, or a rejected or incomplete case. For `stress_levels` declared in order, `first_failure` names the first level that is missing or does not pass, and lists the levels before it. A later reversal is not a trend, and a missing level is not skipped.

## Full Audit evidence checklist

A full audit needs, in addition to Standard inputs, all of the following listed under `full_audit_evidence` and bound by hash: a frozen rules artifact, a code artifact or a `code_ref` with a commit, an environment record, at least one dated source data artifact, seeds, a replay whose divergence the auditor recomputed from a replayed series, and a perturbation evidence file. If any is missing the report stays `standard_audit` and `mode_notes` names what is missing. Label an external replay as external, and distinguish a same-code replay from an independent implementation.
