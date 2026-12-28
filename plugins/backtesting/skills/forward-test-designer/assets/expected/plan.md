# Forward test plan demo-1336, version 1

**READY**, **PROSPECTIVE**. Research only: this plan starts nothing, places no orders and promotes no strategy.

- The historical estimate comes from data used for selection and is probably too high.
- At the upper end of the spread interval the test does not fit the maximum time.

## Frozen design

- Strategy 1.0, data fictional-signals-v1, journal revision demo-1336-revision
- Prepared 2026-01-05, observation from 2026-01-12
- Hypothesis: The fictional entry rule earns more per trade than the benchmark over the same days.
- Comparator: Benchmark return over the holding days of the same trade (paired difference)
- Outcome: Trade return minus benchmark return, percent per trade, net of commissions, spread and slippage
- One event: Signals within five sessions of each other
- History used to select the strategy: 2019-01-01 to 2024-12-31

## Observations and time

|  | Independent events | Complete trades | Eligible signals | Weeks (80% range) |
|---|---|---|---|---|
| Needed for the worthwhile effect | 337 | 1011 | 1065 | 106.4 (99.0 to 113.8) |
| Planned | 337 | 1011 | 1065 | 106.4 (99.0 to 113.8) |

The spread is an estimate. Its 95% interval is 3.55 to 4.58 percent per trade, which means 266 to 442 events, or 84.0 to 139.6 weeks.

Hand check without the t correction: 334.9 events.

The planned sample detects an effect of 0.5 percent per trade with 80% power at the last look. Its power for the worthwhile effect is 80.0%.

## Error rates

4000 simulated tests with seed 1336, 95% interval for the simulation noise in brackets. Each look uses alpha 0.025 (0.05 divided by looks, 2, and strategies tested, 1).

| True effect | Size | Effect supported | Worthwhile effect ruled out | Undecided |
|---|---|---|---|---|
| no effect | 0 | 4.4% (3.8% to 5.1%) | 82.0% (80.8% to 83.2%) | 13.6% (12.6% to 14.7%) |
| weaker | 0.25 | 32.5% (31.1% to 34.0%) | 33.2% (31.8% to 34.7%) | 34.2% (32.8% to 35.7%) |
| worthwhile | 0.5 | 81.0% (79.8% to 82.2%) | 3.9% (3.4% to 4.6%) | 15.1% (14.0% to 16.2%) |
| historical | 0.8 | 99.6% (99.4% to 99.8%) | 0.0% (0.0% to 0.1%) | 0.4% (0.2% to 0.6%) |

- Effect supported in the first row is the false alarm rate. In the worthwhile row it is the power, and ruled out is the chance to stop wrongly.
- False alarms if every look used the undivided alpha: 8.3% (7.5% to 9.2%)
- False alarms if the trades in one event were counted as independent: 8.5% (7.7% to 9.4%)

## If an assumption is wrong

| Case | Events needed | Weeks needed | Events by planned end | Power then |
|---|---|---|---|---|
| as planned | 337 | 106.4 | 337 | 80.0% |
| 20% fewer complete records | 337 | 133.0 | 269 | 70.6% |
| half the signals | 337 | 212.8 | 168 | 50.5% |
| spread 25% higher | 526 | 166.1 | 337 | 61.1% |
| weaker effect | 1342 | 423.8 | 337 | 28.8% |
| correlation 0.7 | 404 | 127.6 | 337 | 72.5% |

## Looks

The event count triggers a look. The date is only an estimate.

| Look | Independent events | Expected date | Critical t |
|---|---|---|---|
| 1 | 169 | 2027-01-21 | 1.974 |
| 2 | 337 | 2028-01-27 | 1.967 |

## Decision rules, in this order

| State | When | Action |
|---|---|---|
| STOP_RISK_LIMIT | a declared risk limit is exceeded | Stop and review the strategy. |
| REPAIR_DATA | a risk metric is not reported, or complete records are below the minimum overall or in a finished time window | Recover the records. If that is impossible, close the test as unanswered or amend the plan before seeing outcomes. No test is made. |
| KEEP_COLLECTING | no look is due, or the due look does not decide | Continue recording under the same rules. No estimate is shown between looks. |
| NO_WORTHWHILE_EFFECT | the confidence limit at a look excludes the worthwhile effect | Stop this test. Reopen only under the declared conditions. |
| EFFECT_SUPPORTED | the confidence limit at a look excludes zero | Close the test and start a separate review. This never promotes a strategy. |
| EFFECT_AGAINST | a two-sided test finds a negative effect | Stop this test. Reopen only under the declared conditions. |
| TOO_FEW_OBSERVATIONS | the maximum time has passed before the next look | Close as unanswered, or amend the plan before seeing outcomes. |
| INCONCLUSIVE | the last look does not decide | Close as unanswered. This does not show that there is no effect. |

- Minimum complete rate: 90.0%, overall and in every finished window of 13 weeks
- Risk limits: drawdown\_percent at most 15
- Operating objectives, judged separately from the research question: monthly\_net\_percent at least 1
- Reopen the research when: The data vendor corrects prices that change at least one signal / A new hypothesis with its own journal revision exists

## Denominators

- `eligible_signals`: Every signal the frozen rules produce, including missed ones.
- `decision_rate`: (closed + open + unfilled) / eligible signals
- `fill_rate`: (closed + open) / (closed + open + unfilled)
- `complete_rate`: closed / (eligible signals - open)
- `independent_events`: Distinct events with a closed signal and no open one.

## Assumptions

- Outcomes inside one event are equally correlated. Different events are independent. Trades that overlap in time or share one market move belong to one event.
- Events have the declared size. Unequal sizes change the count.
- The effect and the spread stay the same during the whole test. The spread interval covers sampling error in the history, not a change of market.
- Event means are close to normal. With rare large losses the false alarm rate can be several times higher than shown.
- Missed records remove whole events at random. If bad outcomes go missing more often, no sample size repairs the result.
- The alpha is divided equally by looks times strategies (Bonferroni). This is cautious.
- Calendar time runs to the last needed signal. Add the holding period.

Plan SHA-256 `4bf1034239c3aa22b79437587a7ca3194c7561b25a25c3f8d32be97347a98721`
