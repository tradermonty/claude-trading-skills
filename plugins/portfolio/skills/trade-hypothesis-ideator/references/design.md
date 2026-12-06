# Research protocol

## Contents

1. Objectives and provenance
2. Data and chronology
3. Baselines and ablations
4. Validation and trial control
5. Metrics and rejection
6. Operating gates

## 1. Objectives and provenance

Specify return objective with drawdown tolerance, recovery duration, turnover,
concentration, cashflow needs and implementation constraints. Mark agent-proposed
thresholds as design assumptions, not calibrated acceptance rules. Freeze the
decision criteria before inspecting results.

Record strategy-spec hash, card versions, data snapshot/hash, code revision,
availability times and result-driven changes. Use one ledger row per experiment.
Narratives and generated examples are not observations.

## 2. Data and chronology

For each dependency record source, fields, units, coverage, adjustment, event time,
publication/availability time, ingestion lag, revisions, missing handling and
available/requires_acquisition/unavailable/proxy status. Status is checked fact.

Respect event -> availability -> decision -> order -> fill. Completed daily bars
usually support after-close decisions and later fills. A closing-auction fill
requires a pre-cutoff signal/order model; final close-dependent conditions cannot
be retroactively submitted to that auction.

Handle delisted securities, historical membership, corporate actions, eligibility
and ranking ties. Do not use today's survivors or fiscal-period-end fundamentals
before publication. Restatements/final economic releases differ from first prints.

Choose raw prices plus distributions or a documented total-return approach. Avoid
dividend double counting. Explicitly model cash yield, financing, expenses and any
tax assumption; do not label a pre-tax result after-tax.

ETF pre-inception and historical breadth extensions are proxies. Separate real,
synthetic and overlap periods and test sensitivity. Leveraged ETFs require daily
reset, costs and path dependence, not constant multiplication of a long-horizon
index return. Never invent old IV, constituents, consensus or breadth data.

## 3. Baselines and ablations

Choose a feasible baseline: buy/hold total return, a static asset mix, a simple
trend rule or the incumbent. Use identical calendars, cashflows and cost accounting.

For context and sizing modules, compare base, base+context, base+sizing and both.
Inspect average exposure, realized vol, beta and concentration. Equal volatility
does not imply equal tails/liquidity. Estimate investable scaling using development
data; label any full-sample ex-post risk match a diagnostic, not a tradable rule.

Replacing cash with gold, stocks or a fund adds that sleeve's risk. Include its
returns, covariance and costs. For contributions distinguish time-weighted return
and money-weighted IRR; give controls the same cashflow dates/amounts.

## 4. Validation and trial control

Use chronological development, validation and untouched evaluation, or a frozen
walk-forward protocol. Once a result changes the design, mark its period seen.
Independent implementation on identical data validates arithmetic, not future edge.

Address overlapping labels/holding periods across boundaries with justified
purging/gaps. Do not casually shuffle dependent time series. Random day shuffles
destroy serial structure; choose block/event resampling only with stated assumptions.

Set candidate, tunable-parameter and total-trial budgets. Count failed ideas,
windows, benchmarks chosen after results and AI-generated variants. DSR/PBO and
other multiple-testing methods need their actual inputs and are not certificates.

Stress the risks that matter: neighboring parameters, start dates, compatible
markets, delayed fills, wider spreads/costs and event concentration. Trend profits
may legitimately depend on a few trends; inspect this without requiring removal
of all major winners to leave a profitable strategy.

## 5. Metrics and rejection

Report annualized total/time-weighted return, maximum drawdown and duration,
realized vol, excess-return Sharpe with declared cash rate, tails, exposure,
turnover, capacity and costs. Trade metrics can include expectancy, win/loss
sizes, overlapping exposure and adverse excursion. Report uncertainty and distinct
market episodes; correlated trades are not independent experiments.

Predeclare mechanism and economic rejection rules, for example:
- The predicted conditional difference is absent in unseen periods.
- Practical costs or execution delay eliminate the effect.
- Additional factor/market exposure explains the apparent improvement.
- Required data cannot be reconstructed as known at decision time.
- Plausible stress breaches risk or operational constraints.

Choose minimum useful effects for the task. Never impose universal win rate,
Sharpe, reward/risk ratio, trade-count or parameter thresholds across strategies.
Expected payoff ratio alone does not establish expectancy. Historical drawdown
is not a future loss bound.

## 6. Operating gates

Keep separate labels: hypothesis -> data-ready design -> measured backtest ->
independent implementation check -> paper/forward observation -> separately
authorized live operation. These labels are not automatic approval prompts;
continue authorized work while stating its actual evidence stage.

Model rejection, partial fills, gaps, spread and fees. Resolve daily-bar entry,
stop and target ambiguity with finer data or a declared conservative rule.
Separate data/order faults from normal losing streaks. Define stop/restart and
review schedules in advance; frequent ad hoc retuning is another selection process.

## 7. Adapt the experiment to the question

- **Breakout with early exit.** If combining T11 and V14, choose a single
  entry. For example, retain T11's 30-session high and omit V14's 55-session
  entry. Specify whether entry day counts as day one, what constitutes no
  progress on day five and how an early exit, a stop and a 20-session timeout
  interact. Record every change. Compare with the same entry and stop without
  early exit. Measure both losses avoided and subsequent winners missed.
- **Dividend accumulation.** Today's yields cannot reconstruct past rankings.
  Require historical constituents, prices, ordinary dividends, cuts and dates
  known at each decision. Separate ex-date entitlement from pay-date cash
  availability. Exclude special distributions and return of capital from
  recurring income. Compare trailing 12-month ordinary cash dividends at a
  fixed horizon for identical deposits, plus total return and drawdown.
  Without point-in-time data, isolate a price-only control and mark the
  original design unresolved.
- **Volatility sizing.** Compute the order quantity with information already
  available at submission. Specify a gap or affordability constraint and what
  happens when risk estimates are zero or missing. Compare with fixed exposure
  calibrated on development data. Shifting the exposure calendar after the
  fact is only a timing diagnostic.
- **Liquidity.** Match the participation cap to the actual execution window.
  Use observable volume for order sizing. Include rejected orders, residual
  positions after partial fills and the opportunity cost of missed trades.
