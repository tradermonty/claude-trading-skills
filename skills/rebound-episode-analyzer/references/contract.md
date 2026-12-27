# Rebound study contract

## Freeze inputs before comparing outcomes

Copy [the fictional study](../assets/example.json). Use one UTF-8 JSON object up to 16 MiB. The exact top-level fields follow. Additional fields, duplicate keys, numeric booleans and nonfinite observations are invalid. A decimal return of 0.01 means 1%.

| Field | Meaning |
|---|---|
| `schema`, `study_id` | `rebound_study/1.0` and a user-assigned key matching `[a-z0-9][a-z0-9_-]{0,39}`. Change the key when changing the instrument, rules or basis. |
| `price_basis`, `observation_clock` | `adjusted_close` or `close`, observed at `close`. Use a consistent series and point-in-time adjustments. Raw closes can produce spurious drawdowns on splits or distributions. |
| `signal` | Either `{"kind":"drawdown","threshold":0.1}` or `{"kind":"flag"}`. The threshold is at least 1e-12 and below 1. In flag mode each bar must include a boolean `signal` known by that close. A true flag requires a close below the running peak. |
| `execution_lag`, `exit_sessions` | Integer sessions from signal to fill (1–252) and from first fill to common liquidation (1–2520). |
| `recovery`, `reset_sessions` | `prior_peak` and 1–252 consecutive signal-free sessions closing at or above that peak. |
| `capital_limit`, `max_entries`, `cost_bps` | Budget per episode in arbitrary currency units (1e-8 to 1e12), 1–100 equal tranches including the initial purchase, and 0–9999 basis points per side on traded value. |
| `match` | Integer `lookback` of 2–252 daily returns, `drawdown_tolerance` and `volatility_tolerance` in decimal units from 1e-12 to 1. Choose tolerances before inspecting outcomes. |
| `seed`, `resamples` | Nonnegative integer below 10¹² and 100–10,000 bootstrap replicates. |
| `bars` | One uninterrupted instrument or strategy sleeve, 1–20,000 rows in strictly increasing ISO date order. Each row requires `date` and a positive `close` from 1e-8 to 1e12. Only flag mode includes `signal`. |

The operator supplies the session calendar. Include every session, even while flat. Missing sessions shorten observed horizons. The analyzer cannot detect omitted exchange sessions, validate data revisions or reconstruct history before the first close. Supply enough lead-in to establish the peak.

Each bar may carry `"regime":{"as_of":"2025-03-13","breadth":0.34,"uptrend":0.29}`. Use one or both fractions in [0,1] and the date they became available by the close. A future date is invalid. Missing, partial or stale readings yield `unknown`. Two same-day readings at least 0.5 give `strong`, both below 0.5 give `weak`, and the remaining pairs give `mixed`. The first signal fixes the group. These labels are diagnostics only.

## How one decline is counted

At close t, update the running maximum H and test whether the close is at most H times (1 − threshold), or use the supplied flag. Each qualifying session is one signal day. The first starts an episode with ID `ep-<study_id>-<first signal date>`. Freeze its reference peak. A later trough cannot move that signal. Future observations can complete its outcomes.

1. Reserve a tranche at the signal and simulate its fill after the lag. Existing reservations count against the limit. Once reserved, a tranche fills on schedule even if the price recovers meanwhile. A reservation beyond the data remains pending.
2. Until reset, all additional signals are repeats. Record a skip if recovery already occurred, the holding period ended, the lagged purchase would land on or after liquidation, or the budget is fully reserved. An observed first purchase and each filled add-on count as entries.
3. The first close reaching the frozen peak marks recovery. Count trading sessions from the first signal. Liquidate all purchases on the scheduled close regardless of recovery. Each position must be flat and the required streak present at the same close before a later signal starts a new episode. The streak can begin before liquidation. The running high still tracks new highs.
4. Keep open trades, pending orders, unrecovered episodes and incomplete windows visible. Never substitute a final observed price for a missing exit. A closed loss can still await recovery. Recovery statistics include only observed recoveries and can understate the wait.

## Compare deployment and timing

All paths start with the same capital limit for each episode. Fractional units are allowed and idle cash earns zero. For cost rate c = cost_bps / 10,000 the net return on a funded purchase is (exit / fill) × (1 − c) / (1 + c) − 1. Entry costs are inside the tranche budget. With K permitted entries, m fills and funded returns r₁ through rₘ, the episode returns use the full budget as denominator.

| Field | Calculation |
|---|---|
| `first_fill_net` | r₁, used for comparison with the control on invested capital |
| `first_only_net` | r₁ / K, all unused tranches stay in cash |
| `with_addons_net` | Sum of all funded returns divided by K |
| `incremental_net` | With add-ons less first only, including the effect of deploying more funds |
| `same_spend_upfront_net` | m × r₁ / K, a retrospective comparison using the number of fills eventually observed |
| `timing_delta` | With add-ons less the same-spend upfront result |

Returns are episode statistics. They omit compounding across episodes, liquidity, taxes, settlement and execution uncertainty. Compare portfolio funding separately with strategy-portfolio-analyzer.

## Controls and forward windows

Match first signals chronologically to earlier non-signal dates without replacement. For both dates use the drawdown from the running peak through the **preceding** close and the unannualized sample standard deviation of the last `lookback` simple returns through that close. The historical lag and holding period must end strictly before the first signal. Require both absolute differences within tolerance. Minimize Euclidean distance after dividing each difference by its tolerance. The seed resolves ties within numerical precision. Tolerance and nearest-distance comparisons allow the larger of 5 × 10⁻¹⁶ and 10⁻¹² times the comparison scale for roundoff. Retain unmatched cases, including insufficient history and exhausted matches. The control delta subtracts the matched net return from r₁, conditional on a complete pair. Non-signal dates can fall inside earlier declines. Distinct control windows can still share returns.

Measure each 1, 3, 5, 10 and 20 session window from the lagged reference close, even for hypothetical skipped purchases. A forward window is independent of the scheduled trade exit. Record both costs, a win for strictly positive net return, and the largest and smallest gross close relatives minus one (MFE and MAE), including zero at entry. These excursions omit intraday moves. Truncated windows retain their observed lengths and null outcomes. Two windows of equal length overlap when they share at least one observed close-to-close return. Merely touching at an endpoint does not count. The signal map flags cross-episode overlaps separately.

## Estimates and audit

For each measure, average available observations within an episode, then average episode means equally. The win rate uses zero or one per observation. Each estimate supplies observation and episode counts. The repeat cohort includes filled add-ons, skips and pending orders, so the cohorts cannot be summed. The path win rate uses the staggered return. Resample whole episode means with replacement using the seed and interpolate the 2.5th and 97.5th percentiles. Report the largest absolute change from deleting a single episode, its ID and the resulting mean. With fewer than two episodes the interval and deletion diagnostic are unavailable. Intervals are pointwise, assume independent episodes and can be too narrow for overlapping windows or related market shocks. They do not correct for selection or multiple tests.

In `episodes.csv`, `exit_date` is the scheduled liquidation actually observed. For the trading-strategy-auditor rebound check, `auditor_episodes.csv` instead contains first fill and recovery in the exact columns `entry_date,exit_date`. Include only trades with an observed liquidation and a recovery on or after that first fill. The auditor measures elapsed calendar days. A header alone provides no evidence. Report excluded cases alongside any audit. A successful CLI invocation exits 0 even for incomplete outcomes. Invalid inputs and output conflicts exit 2.
