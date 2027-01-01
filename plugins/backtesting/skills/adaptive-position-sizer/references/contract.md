# Adaptive sizing study v1.0

## Reproduce an experiment

Copy the [example directory](../assets/example/study.json) outside the source tree. Use its
exact column order. Run `scripts/adaptive.py prepare --study DIR --output-dir PLAN`,
archive the plan digest independently, then run
`scripts/adaptive.py evaluate --study DIR --plan PLAN/plan.json --output-dir RUN`.
Use fresh destinations. The installed package runs with Python 3.9+ and its standard
library. No network is required.

The example contains 120 fictional opportunities across 60 sessions. Each day two
simultaneous $100 entries have $95 stops. The account starts at $100,000 and
risks 0.50% per trade. In the independent fixed reference, each quantity is the
floor of current equity divided by 1,000. Entry costs are $0.015 per share.
At exit, each share contributes the exit price less $100, $0.005 commission
and one basis point of the exit price, in addition to the entry cost.

The 20-session holdout starts on 2024-02-29. Expected results are `COMPLETE`,
`KEEP_FIXED`, and zero fixed NAV error. Fixed sizing ends at $99,573.55 with
a 1.98% drawdown. Ridge ends at $97,984.20 with a 2.67% drawdown.
The model was able to score every holdout opportunity and still performed worse.
Short demonstration periods only illustrate the calculations.

## Files to freeze

Use UTF-8 CSV with one header row. Dates use YYYY-MM-DD. All instants use
YYYY-MM-DDTHH:MM:SSZ in UTC. A session is the UTC date for this US equity
study. Supply one frozen long-only strategy in USD, whole shares, one entry and
one exit per ID, including otherwise eligible trades the original account missed.

| File | Required columns and meaning |
|---|---|
| `signals.csv` | `signal_id,symbol,sector,decision_at,priority,blocked,entry,stop` followed by `feature,feature_at` pairs in allowlist order. Unique ID, integer priority, 0/1 block, executable entry quote at the decision, and a positive stop below entry. |
| `outcomes.csv` | `signal_id,exit_at,exit_price,label_at`. One subsequent exit per ID and the first time its outcome became available, at or after exit. Preserve gap fills through stops. Supply hypothetical outcomes under the frozen rules for missed trades. |
| `marks.csv` | `date,symbol,close`. Unique positive closing prices for every session from entry through the day before exit. No forward filling. Header only is valid for intraday trades. |
| `reference.csv` | `date,nav`. Independently calculated positive fixed-policy NAV on every session, in order, including idle days. **Start the final account flat at initial capital** on the last fold date. |

Symbols and sectors are case-insensitive ASCII identifiers. The reader uppercases
them for exposure limits and mark lookup. It rejects conflicting sectors for a
symbol and duplicate daily marks after normalization. Signal IDs remain case-sensitive.

A funded exit requires an executable price observable at `exit_at`. The account
settles that fill then, even when the outcome becomes usable for training later
at `label_at`. If the price was unavailable at the stated exit, the input does
not meet this contract. For a zero fill, the hypothetical exit price is used only
for outcome analysis and eligible training labels. It never revalues another lot.

Feature names use lowercase letters, digits and underscores with an initial letter.
Enter a numeric value and its actual availability time together or leave both blank.
Features published after the decision invalidate the study. Do not use revised
data, final session statistics at midday, future outcomes or in-sample predictions
from a learned primary strategy. Input timestamps and completeness are declarations.
The tool cannot independently establish historical availability.

Use `study.json` with exactly the fields in the example.

| Fields | Meaning |
|---|---|
| `schema_version`, `strategy` | Version string `1.0` and a frozen object with version identifier, universe, entry, stop, exit and priority rules. These are descriptive data. The runner never executes them. |
| `trial_id`, `prior_trials`, `holdout_used`, `complete_opportunities` | New trial ID, earlier IDs and two explicit booleans. Retain all attempts, including failures. Set the first flag for any prior inspection of the final period. Set the second false for an executed-only log. |
| `sessions`, `folds` | Ordered unique calendar and outer refit dates, all on that calendar. Each fit takes effect at UTC midnight. The last date in folds starts the final holdout. |
| `capital`, `base_risk_pct`, `max_trade_risk_pct`, `max_open_risk_pct`, `max_position_pct`, `max_sector_pct` | Starting dollars and limits in percentage points of current equity. 0.5 means 0.5%. Base risk must be positive. Zero limits block opening risk. |
| `reference_shares`, `fee_per_order`, `fee_per_share`, `slippage_bps` | Positive integer label size and nonnegative costs per filled leg. Supply gross prices before these charges. |
| `features`, `rule_feature`, `rule_low`, `rule_high` | Up to 32 declared predictors, one of those predictors and its increasing rule boundaries. |
| `min_train`, `ridge_alpha` | Minimum eligible training labels and fixed positive penalty. |
| `min_sessions`, `min_trades`, `min_coverage` | Minimum holdout dates, funded trades per policy, and fraction of all opportunities with an active model decision. |
| `nav_tolerance`, `risk_tolerance`, `min_sharpe_gain` | Maximum absolute reference error in dollars (up to one cent), maximum relative deployed-risk gap against each control (0.1 means 10%), and nonnegative minimum Sharpe gain. |
| `seed`, `block_sessions`, `bootstrap_samples`, `shuffle_samples` | Integer seed, positive contiguous block length, 100–100,000 paired samples and 1–10,000 randomizations. Fix these before evaluation. |

## Chronology and account accounting

1. For each opportunity compute reference net R as gross dollar profit less both legs'
   costs divided by reference shares times entry-to-stop distance. Losses can exceed 1R.
   The model excludes blocked rows, missing features and outcomes that have not
   matured strictly before the refit session. It never learns from the account's
   discretionary share counts.
2. Fit expanding Ridge with population-standardized predictors, an unpenalized
   intercept and a penalty on the sum-of-squares objective. Constant columns have
   zero weight. Collect earlier daily out-of-fold predictions only once their
   labels mature. At a refit use the inclusive lower and upper thirds of those scores
   (at least three). Keep parameters and cutoffs frozen until the next refit.
3. Fixed always requests 1×. Rule uses the designated raw feature. Ridge uses its
   predicted R. Low, middle and high request 0.5×, 1× and 1.5× respectively.
   Boundary ties within 1e-12, missing required predictors, insufficient history
   and collapsed cutoffs revert to 1×. Matched uses the mean multiplier computed
   on the calibration scores at those cutoffs, fixed for that fold. It can equal
   1×. No policy normalizes against future exposures.
4. Start separate cash-funded accounts. Process timestamps in order, exits first,
   then ascending priority and signal ID. Mark the symbol on each observable entry
   quote and funded exit. Keep prior marks for other symbols until the next
   observation. Use closing marks only after that day's
   events. Round shares down after applying stop-risk, remaining open initial risk,
   symbol, sector and all-in entry cash caps. Charge costs once per actual leg.
   A trading block always wins. Account limits constrain new entries. A later gap or
   market drift can still increase losses or concentration. No interest, borrowing,
   partial fills, taxes, dividends or unmodeled corporate actions are assumed.
5. Carry holdings between development refits. The final evaluation has its own
   starting cash and admits only signals decided during the holdout. An earlier
   trade spanning that boundary settles solely in the development ledger.
   Exclude its subsequent returns from the final account. The holdout model never
   refits. Use the original fixed reference with the same reset convention.

## Outputs and decision

- `plan.json` fingerprints the strategy, configuration and input files. Archive that
  digest outside the study. Editing either a plan or the original files requires a
  new trial. A digest alone cannot prove preregistration or that a holdout was unused.
- `decisions.csv` contains all policies and IDs, decision, exit and label timestamps,
  model cutoff date, score, thresholds,
  fallback, multiplier, account balance, planned and effective risk, share counts,
  limiting constraint, costs, realized P&L and reference R. The latter outcomes are
  strictly for attribution. For an arithmetic check, use `account_size`, `entry`,
  `stop` and `handoff_risk_pct` as the Position Sizer fixed-fractional CLI values.
  A neighboring floating-point encoding may be needed to preserve the exact
  `risk_shares` floor. A blank handoff means skip the check. Final shares can be
  smaller due to cash or concentration limits. Never use a preview as an order.
- Each `daily_<policy>.csv` gives date, period, cash, NAV, net return, peak open
  initial risk, peak and closing exposure, two-way turnover and costs. Track the
  dollar and percentage peaks independently at the open, after each event including
  fees and after closing marks. These are peaks over observed events only. Split by
  period before charting NAV. Use daily net returns for paired analysis. Do not
  interpret the holdout funding reset as a gain or loss.
- `results.json` and `report.md` separate completion from evidence. Fold metrics
  use 252 sessions per year, sample volatility, zero risk-free rate and positive
  drawdown magnitude. Undefined ratios are null. Bucket summaries use reference R.
  Average the recorded decimal risk percentages, including zero fills, without
  rounding before comparison. A gap exactly at the tolerance passes this check.
  Compare mean deployed risk separately from exposure and simultaneous open
  risk. `risk_gap_pct_points` reports Ridge minus each of fixed,
  rule and matched. Gate each comparison on the absolute gap divided by that
  control's mean risk. A zero denominator or a gap above `risk_tolerance` makes
  the comparison inconclusive.
- `constant_multiplier` checks whether one positive multiplier could have produced
  every Ridge holdout fill, including fallbacks and misses. For base risk dollars
  B (`base_risk_dollars`), stop distance d (`risk_per_share`) and q shares, the
  interval starts at q × d / B, inclusive. It ends at (q + 1) × d / B, exclusive,
  unless q equals the independent ceiling (`capacity_shares`). A capped fill
  imposes no upper bound, represented by null. Matching earlier fills preserves
  cash, NAV and capacity for the next decision. Intersect the intervals exactly
  before rounding bounds for display. If `feasible` is true, the allocation
  cannot establish incremental value. Never tune sizing to that holdout range.
- Resample the same circular blocks of daily returns for Ridge and fixed. Use
  percentile endpoints 2.5% and 97.5% of paired Sharpe differences. Require at
  least two blocks of data and 95% valid draws. The interval is conditional on the
  frozen study. It cannot correct repeated model selection on a reused holdout.
- Within-time shuffles permute only active multipliers at identical timestamps.
  A null percentile indicates unavailable evidence. This diagnostic cannot test
  timing across dates. Stress all policies at twice the costs and then remove the
  same largest realized Ridge winner in a separate replay. Keep predictions frozen.
- `FORWARD_TEST_CANDIDATE` requires sufficient coverage, matched risk, variation in
  funded sizes after caps, a positive lower interval endpoint, no deeper drawdown
  than fixed and a Sharpe gain strictly above the declared hurdle versus all three
  controls. Otherwise keep fixed sizing when evidence is complete. Reused holdouts,
  partial logs, unresolved risk gaps, sparse history or undefined inference are
  `INCONCLUSIVE`. A baseline mismatch suppresses policy comparisons. Invalid inputs,
  funding violations or incomplete replays stop with exit code 2. Resolve the
  diagnostic and discard incomplete output directories.
