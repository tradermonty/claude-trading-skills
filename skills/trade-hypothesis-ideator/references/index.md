# Recipe index

All 116 hypotheses are untested. Names and horizons are English discovery labels.
Use the recipe ID to retrieve the original Japanese rule, pitfalls, comparator and source limits
from [the notebook](notebook.json). Check [the component map](recipe-component-map.json)
before reusing a rule. A listed horizon may describe a decision interval or a holding period.

From the skill directory, run `python3 scripts/ideas.py list --lang en --etf-daily` to find
ETF candidates. Use `--keyword` for a substring search across English labels and original
fields. For example, `python3 scripts/ideas.py show --lang en V01` returns the original
records and separate English labels. Omit `--lang en` for the original Japanese interface.

## T — Trend and breadth

| ID | Recipe | Horizon |
| --- | --- | --- |
| T01 | Hold assets with positive momentum relative to Treasury bills | 1 month |
| T02 | Switch at month-end using a ten-month simple moving average (SMA) | 1 month |
| T03 | Rank relative strength by 12-month momentum skipping the latest month | 1 month |
| T04 | Rotate into leading sectors | 1 month |
| T05 | Select stocks near their 52-week highs | 1 month |
| T06 | Favor momentum stocks with more up days | 1 month |
| T07 | Rank residual momentum after removing market exposure | 1 month |
| T08 | Avoid high turnover among recent winners | 3 months |
| T09 | Cut exposure to recent winners after a crash | 1 month |
| T10 | Buy a price channel breakout | Weeks to months |
| T11 | Buy a breakout after three narrowing ranges (VCP proxy) | 20 sessions |
| T12 | Buy a breakout on a surge in volume | 20 sessions |
| T13 | Track when most stocks reclaim their 50-day moving averages | Weekly |
| T14 | Adjust exposure using counts of new highs and lows | Weekly |
| T15 | Buy a sharp breadth reversal after declines dominate | 40 sessions |
| T16 | Look for a follow-through day on higher volume from rally day four | 20 sessions |
| T17 | Halve exposure after a cluster of distribution days | Daily decision |

## R — Reversals, relative value and intraday patterns

| ID | Recipe | Horizon |
| --- | --- | --- |
| R01 | Exit a short-term reversal quickly after a steep drop | 2 sessions |
| R02 | Screen monthly losers for low share turnover | 1 month |
| R03 | Look for sector ETF reversals when VIX is high | 3 sessions |
| R04 | Buy an index selloff on heavy volume | 1 session |
| R05 | Look for stocks under selling pressure from fund redemptions | 1 month |
| R06 | Select stocks with sharp declines relative to peers outside earnings windows | 5 sessions |
| R07 | Find long-term laggards excluding the latest year | Monthly reset |
| R08 | Buy the lagging stock in a matched pair | Up to 20 sessions |
| R09 | Buy declines unexplained by the sector ETF | 5 sessions |
| R10 | Trade stocks that lag their sector leaders | 1 session |
| R11 | Buy a closed-end fund when its discount to net asset value widens | Up to 60 sessions |
| R12 | Trade the last half hour after a strong morning | 30 minutes |
| R13 | Delay opening purchases of stocks attracting attention | Delay purchase by 30 minutes |
| R14 | Look for buying demand at the same time of day | 30 minutes |
| R15 | Hold stocks with strong overnight returns until the open | Overnight |
| R16 | Test overnight rebounds after late selling | Overnight |
| R17 | Test whether intraday reversals survive the bid-ask spread | 30 minutes |
| R18 | Delay a purchase using size at the best bid and ask | Delay up to 5 seconds |

## F — Fundamentals and shareholder payouts

| ID | Recipe | Horizon |
| --- | --- | --- |
| F01 | Select value stocks trading cheaply relative to book equity | 1 year |
| F02 | Account for debt in valuation using enterprise value | 6 months |
| F03 | Add research and development spending to book equity | 1 year |
| F04 | Screen value stocks for nine signs of financial recovery | 1 year |
| F05 | Rank gross profit per dollar of assets | 6 months |
| F06 | Select firms whose earnings are backed by cash flow | 6 months |
| F07 | Avoid rapid asset growth | 1 year |
| F08 | Select profitable small caps with low debt | 6 months |
| F09 | Combine profitability, growth and financial strength | 6 months |
| F10 | Combine dividend yield and net buyback yield | 6 months |
| F11 | Look for buybacks that reduced shares outstanding | 6 months |
| F12 | Rank consistent dividend payers on four measures | 1 year |
| F13 | Exclude high dividend yield stocks after earnings turn negative | 3 months |
| F14 | Avoid extreme dividend payout ratios | 6 months |
| F15 | Require three years of cash flow coverage for dividends | 1 year |
| F16 | Select low-beta stocks | 3 months |
| F17 | Avoid high idiosyncratic volatility | 1 month |

## E — Earnings and corporate events

| ID | Recipe | Horizon |
| --- | --- | --- |
| E01 | Trade post-earnings announcement drift (PEAD) after positive surprises | 20 sessions |
| E02 | Require both earnings and revenue surprises | 20 sessions |
| E03 | Look for earnings beats overlooked on busy reporting days | 20 sessions |
| E04 | Test delayed reaction to Friday morning earnings | 20 sessions |
| E05 | Look for EPS upgrades above peer forecasts | 20 sessions |
| E06 | Defer purchases following a downgrade to sell | Exclude for 60 sessions |
| E07 | Look for suppliers after gains in a major customer | 1 month |
| E08 | Track strength in stocks covered by the same analyst | 1 month |
| E09 | Exclude firms with large changes to annual risk disclosures | Until next annual report |
| E10 | Look for fewer negative words in management replies | 20 sessions |
| E11 | Buy a selloff on news similar to earlier reports | 5 sessions |
| E12 | Look for a weekly surge in ticker searches | 10 sessions |
| E13 | Identify irregular insider purchases in Form 4 filings | 20 sessions |
| E14 | Avoid holding through IPO lockup expiration | 3 sessions either side of expiration |
| E15 | Track the spread to an all-cash takeover offer | Until deal closes or fails |
| E16 | Rank patent grants per dollar of research and development | 1 year |
| E17 | Test the predictive value of earnings call transcripts | 20 sessions |

## S — Fund flows, seasonality and sentiment

| ID | Recipe | Horizon |
| --- | --- | --- |
| S01 | Select sector ETFs with slow growth in shares outstanding | 1 month |
| S02 | Select by breadth of institutional ownership | 3 months |
| S03 | Avoid heavy exposure to inflows into popular funds | 1 year |
| S04 | Avoid stocks vulnerable to simultaneous redemptions | 3 months |
| S05 | Time recurring purchases using stock and bond returns | Long term, purchase shifted 1 session |
| S06 | Test continued buying after index addition announcements | Several days |
| S07 | Select index deletions that remain listed | 1 year |
| S08 | Trade four sessions around the turn of the month | 4 sessions |
| S09 | Buy year-end losers at the start of the year | 5 sessions |
| S10 | Select stocks with strong returns in the same calendar month | 1 month |
| S11 | Revisit the pre-FOMC announcement drift | About 1 day |
| S12 | Select small caps after pessimistic investor sentiment | 1 month |
| S13 | Avoid stocks with high short interest | 1 month |
| S14 | Select stocks when opening option purchases favor calls | 1 session |
| S15 | Select stocks with low option volume relative to share volume | 1 week |

## M — Macroeconomic signals and asset markets

| ID | Recipe | Horizon |
| --- | --- | --- |
| M01 | Reduce equity exposure in stages when the yield curve inverts | Monthly reset |
| M02 | Switch to consumer staples as unemployment rises | Monthly reset |
| M03 | Test whether credit stress signals protect dividend stocks | Monthly reset |
| M04 | Reenter corporate bonds as financial conditions normalize | 8 weeks |
| M05 | Select intermediate Treasuries using forward rates | 1 year |
| M06 | Select intermediate Treasuries using yield curve roll-down | 1 year |
| M07 | Test a rebound after a ten-year Treasury auction | About 2 hours intraday |
| M08 | Shorten bond duration when stock and bond returns move together | Monthly reset |
| M09 | Hold gold when real yields fall | Monthly reset |
| M10 | Allocate to commodities by the source of inflation | Monthly reset |
| M11 | Hold oil during backwardation | Weekly reset |
| M12 | Test whether commodity exporters' currencies lead commodity prices | Monthly reset |
| M13 | Hold emerging market stocks when the dollar weakens | Monthly reset |
| M14 | Rank currencies by short-term deposit rates | 1 month |
| M15 | Test weekly momentum in bitcoin | Weekly reset |
| M16 | Halve bitcoin exposure when the futures premium spikes | Weekly reset |

## V — Volatility, allocation and exits

| ID | Recipe | Horizon |
| --- | --- | --- |
| V01 | Size equity exposure with inverse volatility to target 12% annual volatility | 1 week |
| V02 | Reduce exposure more aggressively using inverse variance | 1 month |
| V03 | Cut exposure only during extreme volatility | 1 week |
| V04 | Scale exposure using downside volatility | 1 week |
| V05 | Blend short- and long-term risk estimates | 1 week |
| V06 | Restore exposure when short-term implied volatility subsides | Days to weeks |
| V07 | Measure the gap between implied and realized variance | 1 month |
| V08 | Buy a reversal after a decline exceeds the implied range | 3 days |
| V09 | Weight ETFs by inverse volatility | 1 month |
| V10 | Equalize risk contributions using correlations | 1 month |
| V11 | Scale QLD and gold using estimated portfolio volatility | 1 week |
| V12 | Limit concentration in stocks shared by multiple strategies | 1 month |
| V13 | Set a stop using the trading range | Up to 20 days |
| V14 | Exit stalled breakouts early | 5 to 20 days |
| V15 | Use different rank thresholds for buying and selling | Monthly review |
| V16 | Skip small changes in target weights | Weekly review |
