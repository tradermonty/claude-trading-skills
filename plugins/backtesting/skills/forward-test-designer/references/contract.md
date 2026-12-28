# Design contract

## Design fields

Start from [design.json](../assets/design.json). Unknown or missing fields, duplicate keys and nonfinite numbers are errors.

| Field | Meaning |
|---|---|
| `schema`, `plan_id`, `revision_id` | `forward_test_design/1.0`, an ID for the plan and the existing journal revision. Lowercase letters, digits, `_` and `-`. |
| `strategy_version`, `data_version` | Frozen rules and data. |
| `prepared_on`, `observation_start`, `outcomes_seen` | Dates as declared by the user, and whether any forward outcome was known. |
| `amendment_reason` | `null`, or the reason if the plan amends another one. |
| `hypothesis`, `outcome` | The claim, and the name, unit and cost basis of one net outcome. |
| `comparator` | `paired_difference`: each outcome is the trade minus the comparator over the same days. `fixed_hurdle`: the outcome is net of a constant. Two separate groups are refused. |
| `test` | `greater` or `two_sided`, `alpha`, `power`, number of strategies tested together, and looks as shares of the final sample, ending with 1. |
| `effects` | `worthwhile`: smallest mean outcome worth acting on. `weaker`: a smaller effect for comparison. `historical`: the backtest estimate or `null`. |
| `history` | Independent events, standard deviation of single trade outcomes or `null`, and the periods, marked if they were used for selection. |
| `sampling` | Eligible signals per week, trades per event, correlation inside an event or `null`, the rule that defines an event, the expected share of complete records and the maximum weeks. |
| `coverage` | Minimum share of complete records, overall and per finished time window. |
| `risk_limits`, `operating_objectives`, `reopen_when` | Limits that stop the test, goals judged separately, and conditions for reopening the research. |
| `simulations`, `seed` | 1,000 to 100,000 runs, and a fixed seed. |

## Calculation

With trade spread s, m trades per event and correlation r, one event mean has the standard deviation `s * sqrt((1 + (m - 1) * r) / m)`, called u. For the worthwhile effect d the textbook count is

`events = ((z_alpha + z_power) * u / d)^2`

For s = 4, d = 0.5, one-sided 5% and 80% power this is (1.645 + 0.842)² × 64 = 395.7 independent trades. The planned test uses Student's t with an estimated spread, which needs slightly more: 398. At 10 trades a week that is 39.8 weeks, at 2 a week 199. Groups of three with r = 0.5 double the trades: 266 events, 798 trades. Half the effect needs four times as many.

- **Power** averages the normal curve over the distribution of the estimated spread. This is the noncentral t distribution.
- **Several tests.** `alpha` is divided by looks times strategies (Bonferroni). The total false alarm rate then stays at or below `alpha`. A sequential method such as alpha spending would need fewer events and is not offered.
- **Calendar.** Weeks are events times m, divided by signals per week and by the share of complete records. The 80% range assumes that events arrive at random at a constant rate (Poisson).
- **Spread interval.** 95% chi-square interval with (independent events - 1) degrees of freedom. It assumes normal outcomes. With 20 events the count itself can lie between 0.58 and 2.13 times the estimate, so a shorter history gives no count.
- **Simulation.** Every run draws single trades with a shared part per event, takes the event means and applies the same t limits and stop rules as the review. All scenarios use the same draws. Brackets are 95% Wilson intervals for the simulation noise only.
- **Sensitivity** changes one input at a time and shows the power that is left at the planned end. A look has at least 20 events.

## Limits

- Events are assumed to be independent. If market phases connect them, use a wider event rule.
- The simulation uses normal outcomes. With many small gains and rare large losses the false alarm rate is much higher. In a separate check, 2% of trades lost 25 times the usual scatter and the true mean was zero. A one-sided 5% test then raised false alarms in 35% of samples with 50 trades, 14% with 150 and 9% with 400. The reason is simple: 50 trades contain no such loss with probability 0.98^50 = 36%.
- The spread and the effect can change in a new market. The spread row in the sensitivity table shows a 25% increase only.
- Events of unequal size change the count. Use a typical size and check the review for the real number of events.
- No sample size repairs records that are missing because the outcome was bad.

## Review file

Copy [review.json](../assets/review.json). `plan_sha256` ties it to one plan. `looks_tested` is the value from the previous review, 0 at first. `metrics` holds the declared risk and operating metrics. Each record is `[signal_id, date, event_id, status, outcome]`. List every signal the frozen rules produce, also those nobody acted on. Use the signal date. The window starts on `observation_start` and lasts exactly `max_weeks` weeks. A record after `as_of` or outside this window invalidates the review. A later review can summarize signals from the original window without extending it.

| Status | Meaning |
|---|---|
| `closed` | Decision recorded, filled, final net outcome known. Only this status has an outcome. |
| `open` | Filled, outcome not final. Its whole event waits, because quick exits would otherwise be counted first. |
| `unfilled` | Decision recorded, no fill. |
| `missed` | No decision was recorded in time. |

Unfilled and missed signals stay in the denominator of the complete rate. Rules are checked in this order: risk limits, complete records, whether a look is due, and the result of the look. The mean of the event means is compared with its t limits:

- the upper limit is below the worthwhile effect: `NO_WORTHWHILE_EFFECT`, even if the mean is above zero
- the lower limit is above zero: `EFFECT_SUPPORTED`
- neither: `KEEP_COLLECTING`, or `INCONCLUSIVE` at the last look

Operating objectives never change the research state. A missed monthly target is no evidence against the hypothesis, and a good month is no evidence for it.

## Journal

`journal-event.json` is a `note` on the declared revision. Its `extra` object holds the hashes of the plan and, for an amendment, of the plan before. Append it with the journal's `append` command, because `import` marks events as retrospective. The journal stores `extra` in `events.jsonl` and does not show it in its reports, but the note ID there carries the first 24 digits of the plan hash. The hash proves which file was meant, not when it was written. The journal's `recorded_at` is the evidence for the time.
