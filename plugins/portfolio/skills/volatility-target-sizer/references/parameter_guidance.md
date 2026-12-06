# Parameter guidance: questions, not values

Every parameter below is chosen by the user. This skill ships no recommended, default or validated value for any of them, and the command-line interface has no default for the first seven. Where a number appears in an example it is illustrative only.

| Parameter | What it controls | Questions that decide it |
|---|---|---|
| `--target-vol` | Annualized volatility the weight aims at, as a decimal (20% is `0.20`). Values above 3 are rejected as a likely percentage entry. | What level of annualized volatility does the user want the holding to carry? Is it a figure for the single asset or for the whole portfolio? |
| `--cap` | Maximum weight. Above `1.0` the target needs borrowing. | Does the user's account allow borrowing at all? What are its cost, margin rules and forced-liquidation conditions? For a leveraged ETF, what exposure does the user want to hold in that product? |
| `--band` | Size of the no-trade zone, in weight points. | How many trades is the user willing to place, and how large a gap between target and holding is the user willing to tolerate? Larger bands trade less often; this is a statement about trading frequency, not about results. |
| `--lookback` | Number of returns in the volatility window. | How quickly should the target react to changes in recent volatility? Shorter windows react faster and are noisier; longer windows react slower. |
| `--periods-per-year` | Annualization factor. | How many observations per year does the series have? 252 is a common count of trading days for daily equities and 365 for daily crypto series; the user states it, and the tool does not infer it. |
| `--band-mode` | What triggers a rebalance. | Does the user track a posted target from earlier runs (`posted-target`), or compare directly with actual holdings (`holdings`)? |
| `--price-adjustment` | Declaration about split and dividend adjustment. | Were the prices adjusted? Unadjusted prices make volatility jump on split dates. |
| `--trend-sma`, `--trend-multiplier`, `--trend-delay-sessions` | Optional multiplier when the close is at or below its moving average. | Does the user want any trend-based reduction at all? How long a moving average, what multiplier between 0 and 1, and how many sessions of delay? |
| `--post-band-multiplier` | Optional extra multiplier after the band. | Does the user want a flat extra reduction of the posted target? |
| `--posted-target` / `--posted-scale` | The posted target from the user's own record. | Does the user keep a record from the previous run (`target.posted_after`)? If not, the replayed value depends on the CSV start date. |
| `--max-gap-days` | Threshold for the date-gap check. | How large a calendar gap is plausible for this series? |

## Reading an example

The examples in `SKILL.md` use values such as a target of `0.20`, a cap of `1.5` or `1.0`, a band of `0.10` or `0.05`, and a 20-return window. They exist so that the commands can run. They are illustrative, not recommended, and not validated for any asset or period.

## Things the user decides outside this tool

- Whether to trade at all, and in which product.
- How the account handles borrowing, margin, costs and taxes.
- Whether the price series fits the user's purpose, including its adjustment and its daily close convention.
- How to evaluate an approach historically (see `backtest-expert`); this skill does not.
