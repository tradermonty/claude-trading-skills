# Paired intraday experiment, version 1.0

Run with Python 3.9+ from the unpacked directory. Use a private working
directory outside the repository for real data. Each destination must be new.
The command also prints the report, so keep console logs private.

```bash
python3 scripts/backtest_judgments.py --demo --output-dir sample
python3 scripts/backtest_judgments.py --input sample/experiment.json --output-dir replay
```

Use the first run's `experiment.json` as a complete normalized input example.
The second must reproduce `results.json` and `report.md`. For local producer
exports see [Trade Radar import](import.md). No model, feed, account or network
access is required.

## Freeze before looking at outcomes

1. Choose one strategy and evaluation period. Freeze the ordered universe,
   screening conditions, portfolio limits, baselines, feature transformations,
   model, criteria, review deadline, latency and price assumptions. Keep the
   rubric, producer versions and executable code revision. Retain outages.
2. Store the plan and archive inputs as decisions arrive, including all
   rejected names. Use one consistent time basis. Keep subsequent prices in
   a separate tape until review. Supply objective eligibility and source
   ordering independently of the AI response and all subsequent returns.
3. Lock any score mapping on earlier training data. If fitted, set
   `plan.trained_through` strictly before the first evaluation session opens.
   Leave a gap covering overlapping training outcomes and episodes. Evaluate
   once on untouched later sessions. Changes require a new plan and holdout.
   The tool checks the stated time boundary. It cannot verify provenance,
   infer a win probability, estimate market impact or validate a training set.

## Normalized JSON

Use UTC strings with seconds and an optional six-digit fractional part,
such as `2025-01-06T14:35:00.250000Z`. The top level contains `plan`,
`cycles` and `observations`. Amounts are USD. Fees and slippage are per side.

| Plan field | Meaning |
|---|---|
| `schema_version`, `strategy` | `1.0` string and one of `rebound`, `vcp`, `momentum`, `pullback`. |
| `mode` | `simulation` for fictional inputs, `retrospective` for decisions recreated later, `recorded` only for contemporaneous evidence. The normalized format trusts this declaration. |
| `watchlist`, `sessions` | Unique symbols in fixed order. Ordered sessions each have a YYYY-MM-DD `session_id`, `open`, `close` and a nonempty array of all planned `cutoffs` within that UTC day. |
| `versions` | Fixed identifiers for `model`, `rubric_id`, `template_version`, `feature_version`, `rules` and `features`. Identify the exact pre-screen, tie policy and feature formula. |
| `cadence_seconds`, optional `sample_seconds` | Primary interval, 300 for VCP. A shorter sampling interval must divide it. The first cutoff in each session anchors both clocks. Include every sample even with no candidates. |
| `resolution`, `review_ms`, `delay_ms`, `hold_seconds` | Use `quote` or `minute`, common review window, subsequent order delay and fixed holding period. Minute inputs require whole-minute samples and tape times. |
| `initial_capital`, `slots`, `allocation_usd` | Starting cash per arm, maximum concurrent places and per-attempt budget including entry costs. |
| `min_fit`, `fee_bps`, `slippage_bps` | Inclusive minimum setup fit, fees and adverse price adjustment. |

Supply one cycle per planned cutoff with unique `snapshot_id`, `session_id`,
`as_of`, optional `episode_id` and every symbol in `candidates` in watchlist
order. Give the same selloff a stable episode ID even across days. Each
candidate has the following fields.

- `symbol`, positive integer `source_rank`, boolean `eligible`, `reasons`
  array, `feature_score` from 0 to 100 (nullable for exclusions), `expires_at`
  and optional `max_entry`. Supply the last input receipt as `features_at`
  when known. No feature may come from after the cutoff. `data_status`
  defaults to `ok`. A `stale`, `missing` or `invalid` market row makes
  the day incomplete even if it was screened out.
- `judgment` has `status`, `decision_at` and `available_at` in chronological
  order from the cutoff. Use `ok` with `fit` in [0, 100] and `timing` of
  `now`, `wait` or `reject`. An explicit `abstained` is observed. Use
  `timeout`, `missing`, `failed` or another supported failure code for
  unavailable evidence and give the recorded failure time. For an
  ineligible symbol a status of `excluded` suffices.
- For VCP provide `vcp` with `status` of `confirmed`, `wait` or `missing`,
  `available_at` and a matching `signal_close_at` for a confirmation.
  Include `signal_as_of` for the source data time and `expires_at` for
  any earlier expiry. The next five-minute close is a hard deadline.
  Preserve only completed five-minute signals. The importer checks source
  evidence. The normalized input assumes the producer did so.
- For a paired flow study set `plan.flow_pair` to true, identify
  `plan.versions.flow` and add `judgment_flow` with the same format.
  Capture the same model and rubric twice on each opportunity with only the
  estimated flow inputs changed. Use actual publication times in each arm.
  Keep price features identical. Never substitute future trades or treat
  estimated flow as verified aggressor direction.

Each item in `observations` has `symbol`, observation time `at`, positive
`bid` and `ask` with bid at most ask. Use one observation per timestamp
and symbol. Minute inputs require observed quotes on that grid. OHLC bars
alone cannot reconstruct the spread, the first executable quote or seconds.

## Policies and execution

All policies decide at cutoff plus `review_ms`. Later answers are unavailable.
This intentionally equalizes review latency. Run a separate prespecified
latency scenario to measure a rules-only system acting sooner.

| Policy | Selection |
|---|---|
| `rules` | Original order of eligible names by increasing source rank. |
| `features` | Highest feature scores first. |
| `selection_only` | Rank successful responses by the arithmetic mean of fit and feature score, ignoring timing and minimum fit. This diagnostic includes the effect of abstentions and missing scores. |
| `fixed_features`, `timing_only` | Freeze the first feature shortlist and rank per session and episode. The second policy waits for `now` and minimum fit within that same list. |
| `ai` | Require `now` and minimum fit, then rank by the same equal-weight mean. This replay defines its own policy on the recorded cells. |
| `vcp_5m`, `ai_flow` | Original rank among fresh confirmations, or the AI policy using the second flow judgment. |
| `features_fast`, `ai_fast` | Same two policies at every sample, including the primary cuts. Compare AI to features at each clock and speed to speed within policy. |

Break ties by original rank then watchlist order. Each cutoff can nominate
up to `slots` names including none. With an episode ID each policy gets one
attempt per symbol per episode per session, even if unfilled. Without IDs,
each cutoff starts a new shortlist. Repeated eligible rows remain in the
denominator. Pending attempts and open positions consume cash and slots.
An occupied symbol, insufficient budget or a full book can prevent entry.
There is no substitution after a failed attempt.

Reserve available cash up to the budget in rank order. Buy whole shares at
the first observed ask strictly after review plus delay and before expiry.
Apply upward slippage, test the cap once, and include entry fees in sizing.
Sell at the first bid at or after the holding period with downward slippage
and fees. At a shared instant handle expiries, marks and exits, then prior
entries, then new submissions. Reuse realized cash immediately. No leverage,
overnight positions, queue depth, partial fills, stops, settlement checks or
broker-specific rules are modeled.

A later print at or beyond expiry establishes an observed miss. Missing
entry coverage or an unresolved exit makes that close and further account
values unknown. A provider outage leaves the skipped order unfunded and
marks that day's evidence incomplete. Its observed cash path continues.

## Read the bundle

- `results.json` has `schema_version`, `plan_digest`, `input_digest`, policy
  `arms`, `comparisons` and a `monitor` audit. Inspect each arm's `daily`,
  `metrics` and `rows`. Join rows by snapshot ID and zero-based watchlist
  index. `execution` records selected attempts. A known unfilled attempt
  earns zero. The original inputs and reasons remain in `experiment.json`.
- Subtract control net from treatment net on the intersection of complete
  sessions. Divide total difference by paired days or the corresponding
  count of eligible symbol-cutoff rows. Empty observed sessions count as
  flat days. There is no per-opportunity comparison across different clocks.
  Ties use a USD tolerance of 1e-8. Check coverage before interpreting signs.
- The bootstrap resamples entire session groups with replacement 2,000
  times using seed 1375. Sessions sharing an episode are joined transitively.
  The 2.5th and 97.5th percentiles describe the mean paired day difference.
  Fewer than two groups gives no interval. Other serial dependence, repeated
  strategy searches and unreported outages can invalidate inference.
- Exposure divides entry cost times holding duration by opening equity
  times session duration, aggregated across days. Drawdown uses observed
  net bid liquidation marks from the running equity peak. MAE and MFE are
  signed extremes from zero relative to entry cost for completed fills.
  Missing intrabar moves remain unknown. Latency measures cutoff to
  availability, including recorded failures, with nearest-rank p95.
- AI response diagnostics include every eligible row, including observations
  after an attempt and names outside the fixed cohort. A late or unavailable
  answer sets `answer_missing` and counts against `eligible_coverage` and
  toward `unavailable_decisions`. Where the policy already precludes an
  order, that outage alone leaves the day's paired outcome intact.
- Selected-only diagnostics use known outcomes. Completed-trade statistics
  exclude unfilled attempts. Check `entry_fill_rate` separately when exits
  are unresolved. Neither diagnostic replaces the paired portfolio result.
