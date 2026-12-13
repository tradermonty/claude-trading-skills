# Methodology

## Reference series `s5_20`

All counts use regular US-stock sessions. Dates are positions on the trading calendar.

| Item | Rule |
|---|---|
| Universe | Month-end snapshot applied to the next month's signals. The research version used market cap above USD 2B, price above USD 10, average volume above 100k shares, plus security-identity and industry conditions. |
| Event day t | Close above the maximum intraday **high** of the previous 63 sessions, strictly. The day's own high is excluded. Detection needs all 63 prior highs to be finite; a missing session or non-finite close inside the window blocks the signal. Highs are set to missing wherever the close is not finite. |
| Re-detection | The same `security_id` is adopted again only 20 or more sessions after its last adopted event: t+19 is rejected, t+20 accepted. Rejected days do not move the start. The clock follows the security id across snapshots, ticker changes, exits and re-entries. |
| Hypothetical buy | Open of t+1, even when the stock gaps. An event with no t+1 session is not adopted and does not start a cooldown. |
| Outcome | Close of t+5 (the buy day is day 1). One-way cost 10 bps each side. |
| Success | `close[t+5] * 0.999 > open[t+1] * 1.001`. A tie is a failure. Nothing is rounded before the comparison. |
| Aggregate for D | Pool every valid event whose outcome session lies in D-20 .. D-1 (calendar positions). rate = wins / valid events. Events are equally weighted; daily rates are never averaged. Example: 1 of 1 on one day and 3 of 9 on another is 4 of 10, 40%. |
| Comparison | Same pool over D-40 .. D-21. `change_pp` = (rate - previous rate) x 100. Null when either side is null. |

The window is defined by the **finish** session, never by the signal or buy session. An event signalled at t finishes at t+5, first contributes at D = t+6 and last at D = t+25; at t+26 it drops out. The computation reads finish positions up to D-1 only, so it works with data through D-1 and nothing at or after D can change D's value. The value for the session after the last data date is read directly from the window D-20 .. D-1; there is no extra shift.

## Quality rules

- Prices are split-adjusted and not dividend-adjusted, one series for open, high and close.
- A missing, non-finite or non-positive open or final close excludes the event, and the exclusion is counted. Missing prices are never filled from a neighbouring day.
- Events not yet decided at D (signalled before D, outcome on or after D, or beyond the calendar) are reported separately as `unconfirmed`.
- Events are tracked after their security leaves the universe.
- Duplicates: identical repeats are collapsed; contradictory ones are errors. One security on one day is never counted twice.
- Calendar gaps are never closed. A security missing a session has a gap there.
- A market-wide data gap must not read as zero events. With daily bars the tool measures the share of the universe that has a price each session across the signal-to-outcome span (default minimum 80%, `--min-coverage`) and reports `DATA_INCOMPLETE` below it. On the FMP path a download failure rate above 5% (`--max-fail-rate`) or a stale benchmark does the same. The events-only path cannot observe coverage and says so.
- `data_through` is the last session of data used, not the date of the last event.

## Status and research multiplier

`AT_OR_ABOVE_50` (n >= 30, rate >= 50%, multiplier 1.0); `BELOW_50` (n >= 30, rate < 50%, 0.5); `INSUFFICIENT_DATA` (n < 30 or short history, null); `DATA_INCOMPLETE` (null). The multiplier is meant for new purchase amounts only. The original simulation replaced the rate with 50% when n < 30, so that case got 1.0; this tool offers that only through `--simulation-reproduction` and never rewrites the observed rate.

A finish session needs its signal 5 sessions earlier inside the calendar, so the current window is complete only after 25 calendar sessions (20-session window plus the 5-session outcome horizon) and the previous-window comparison only after 45. Shorter history, or history shorter than the detection warm-up, keeps the partial counts visible but flags them `history_insufficient` (or `previous_history_insufficient`), separate from complete-window values. Every input path applies this rule. In the research file it affects only the first 45 sessions of the 2013 calendar; the reconciled range is unaffected.

Input columns must be unique after surrounding whitespace is stripped. A repeated header is rejected, because otherwise the last copy would silently overwrite the first.

## Research background and limits

- In an exploratory backtest of BRR20, over the same 347 trades, normal sizing gave 9.53% a year with a maximum drawdown of -9.93%. Halving only new entries when the rate was weak gave 8.10% and -6.00%. A fixed-size alternative matching the average equity weight of about 28% gave 7.58% and -7.00%. Part of the drawdown reduction comes from holding less stock. Without the AI selection no comparable effect was found.
- No general edge and no future result is established. Do not change a default because it backtested well.
- 50% is not break-even: gain and loss sizes are not measured here.
- First version only: the 5-day outcome and 20-session pool. 3-day outcomes, 10-session pools, divergence from the share of stocks above the 50-day average, and sector splits are candidates for later versions.

## Universe differences

The research universe used point-in-time monthly snapshots with further selection that three simple conditions cannot reproduce. Other universes (a current S&P 500 list, your own snapshots) are different series: the CLI names them `s5_20__<name>` and caches them separately. A current-constituent list suffers survivorship bias and is shown with a warning. Numbers from different universes are not comparable.

## Data sources and what was verified

- Research path: verified offline against the research package. `scripts/reconcile_research.py` recomputed the series from the 56,720 events and the 3,503-session calendar and compared it with the supplied `rates.csv`.
- Daily-bar detection: verified with synthetic data only. The research package does not contain the daily bars or the point-in-time universe.
- FMP path: HTTP behaviour is covered by mocked tests (retry, rate limit, cache, incremental top-up, split re-adjustment refetch). Automated tests do not call the live API. Three live requests were made by the reviewer and matched the recorded contract (provider-contract owner: `historical-price-eod-full.v2`). Rows with `high <= 0` are treated as missing here, whereas the research `build.py` did not; ticker reuse by two securities is rejected on the FMP path. The price field contract is the split-adjusted `historical-price-eod/full` endpoint, as used by `relative-strength-ranker`. Check the FMP plan before bulk use: constituent endpoints can need a paid plan. See the dated [FMP plans note](https://tradermonty.github.io/claude-trading-skills/en/getting-started/#fmp-plans) for current limits, and keep the cache.
- A session's bar is treated as final only after its close and 17:00 America/New_York; the ceiling is an exchange session, so holidays and weekends no longer leave a stale date.
- The calendar comes from the shared exchange-calendar module (`pandas-market-calendars`, XNYS). Supplied calendars are checked against it; on the FMP path SPY must have a bar on every session, otherwise the run is DATA_INCOMPLETE. The module has no public list accessor, so `session_calendar.py` uses its private `_schedule`.
- DATA_INCOMPLETE is a hard gate over the 128 sessions before D (two 20-session pools, the 5-session horizon, the 63-bar lookback and the 20-session cooldown). Because the cooldown chains from earlier signals, a gap older than that can still move the value slightly. Low-coverage sessions older than that span raise a warning listing up to five dates, not DATA_INCOMPLETE. Securities that start after the calendar start are also named in a warning, since their cooldown phase can differ.
- Benchmark gaps and a stale last session make only the dates whose 128-session span contains them DATA_INCOMPLETE; the download failure rate applies to every date in a run.
- Events-only input cannot show freshness: `data_through` is null unless `--events-through` is given. The latest event must reach the last signal session that can finish in D's window (zero tolerance), otherwise the status is DATA_INCOMPLETE unless `--events-through` covers it; a quiet last week therefore needs `--events-through`.
