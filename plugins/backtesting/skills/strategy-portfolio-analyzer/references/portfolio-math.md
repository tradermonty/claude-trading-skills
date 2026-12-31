# Portfolio construction and costs

Notation: capital `C`, sleeves `i` (strategies and cash), returns `r_{i,t}` on the aligned dates `d_1 .. d_T` (anchor `d_0`), target weights `w_i`, parent weights `p_i`, fee rate `f_i = bps_i / 10000`.

## Timing

1. **Anchor.** The NAV row shows `NAV_0 = C`. With `initial_funding = from_parent` and a parent, trades are `(w_i - p_i) * C` and the cost is `K_0 = sum_i f_i * |trade_i|`. The base, or `initial_funding = none`, has `K_0 = 0`. Sleeves after funding are `w_i * (C - K_0)`. The internal post-funding NAV is `N_0 = C - K_0`, and the reconciliation on `d_1` starts from `N_0`. Only the reported NAV at `t = 0` is `C`.
2. **Each return date `d_t`.** Each sleeve drifts according to `V_{i,t} = V+_{i,t-1} * (1 + r_{i,t})`. For NAV inputs, the engine revalues each sleeve from its last change in units using the ratio of observed NAVs. It checks each day independently using consecutive NAVs. This preserves precision across long holds and recoveries from deep declines. Pre-trade NAV `N-_t` is their sum; realized weights are `V_{i,t} / N-_t`.
3. **Rebalance at the close of `d_t`**, only on a scheduled date and only when `t < T`. Trades are `w_i * N-_t - V_{i,t}`, cost `K_t = sum f_i * |trade_i|`, `N_t = N-_t - K_t`, sleeves `w_i * N_t`. No trade follows the last return.
4. **Reported values.** `NAV_t = N_t`; `net_return_t = NAV_t / NAV_{t-1} - 1`, so a cost lands on the date it is incurred and `K_0` lands in the first return.
5. **Cost basis.** Trades are sized on the pre-cost NAV and the cost is then taken pro rata, so post-trade weights equal the targets exactly. The second-order cost on the cost is not traded.
6. **Turnover.** One-way turnover is `0.5 * sum |trade_i| / N-_t` (divided by `C` at the anchor). The report gives per-date values, a cumulative total and an annualized value.
7. **Schedule.** `daily`: every `t < T`. `calendar`: `d_t` is a period end when the next calendar session after `d_t`, taken from the calendar and not from the data, with explained-gap dates skipped, falls in another week, month or quarter. A date that has a row is never skipped, even when it is listed as an explained gap: only a session that is really missing from the data can move the boundary. Changing or removing future returns cannot move an earlier rebalance date.
8. **Before incremental costs.** The scenario is simulated a second time with every fee set to zero. That path (`nav_before_incremental_costs`) is a separate run, not a reconstruction.

## Allocation timing

With an [allocation history](manifest-schema.md#allocation-timing), run the same engine three times, each with its own matching zero-fee path. Use the predeclared fixed target, the recorded targets and a constant hindsight target. All three use the same initial funding source, calendar and rebalance opportunities. At a scheduled close the recorded portfolio trades to the most recent effective target. On other dates its weights drift.

Let `w[i,t]` be the actual weight of sleeve `i` after the close of `d_t`, including any trades. Only `w[i,t-1]` earns return `r[i,t]`. The hindsight target is the arithmetic mean of the recorded `w[i,0] .. w[i,T-1]`, normalized for round-off. Every aligned interval counts once, regardless of elapsed calendar days. This target needs future observations. Its own realized weights may drift too, so the timing comparison is descriptive and cannot prove predictive skill.

### Daily wealth bridge

For each policy, let `G` be wealth in the separate run without allocation fees and `N` be actual wealth after fees, including `N_0 = C - K_0`. Trading costs are pro rata, so both runs have the same weights. For return interval `t`, calculate

```text
gross_pnl[i,t] = G[t-1] * w[i,t-1] * r[i,t]
carry[t]       = (G[t-1] - N[t-1]) * sum_i(w[i,t-1] * r[i,t])
N[t] - N[t-1]  = sum_i(gross_pnl[i,t]) - K[t] - carry[t]
```

At the anchor, start both policies at capital `C` and subtract just the opening charge. Carry measures the later return on money spent on fees. It can be negative on a losing day. The input returns already include internal costs.

Take the first policy minus the second for each component. Group the sleeve P&L into invested sleeves and cash, counting each once. Sum the daily differences, including funding, to explain the terminal NAV gap. The residual is the observed change in the gap less the explained change. Check its absolute value against `reconciliation_rel` times the larger gross wealth of either policy at either end of the interval. Check the terminal residual against the same tolerance times peak gross wealth, including starting capital. This keeps the check meaningful even when the gap is zero.

### Worked example

In `assets/examples/allocation-timing/`, start with 1,000 and 75% in sleeve A. Its two returns are +20% and −20%. Cash returns 0% and +2%. Only A incurs a 1% trading fee. The recorded policy moves to 100% A at the anchor, then switches entirely to cash at the first close.

- Fixed wealth ends at `(1150 - 0.375) * 0.855 = 982.929375`.
- Recorded wealth ends at `((1000 - 2.5) * 1.2 - 11.97) * 1.02 = 1208.7306`.
- The hindsight 50/50 target ends at `((1000 - 2.5) * 1.1 - 0.49875) * 0.91 = 998.0436375`.

The recorded minus fixed gap is `222.5 + 18.25 - 14.095 - 0.853775 = 225.801225`. The same gap splits into `15.1142625` from the mix comparison and `210.6869625` from the timing comparison. Do not subtract fees again from those net differences.

## Weights

The declared weights must total 1 within `weight_sum_tolerance`. A tolerance of 0 requires an exact total. Each declared weight is divided by the total. The report lists every base or child scenario whose declared total differs from 1 by more than 1e-12 under `assumptions.weight_renormalization`.

The normalized base starts the simulation. For a child scenario, moves determine the allocation. Optional normalized child weights serve as a cross-check. Only the named sources and destinations change. Even a small positive holding counts toward leave-one-out controls.

For float arithmetic such as 0.3 minus 0.1, the check against declared child weights allows at least eight units in the last place at the largest balance reached by that sleeve during the transfers. A residual within eight such units of the largest pre-withdrawal balance counts as zero. Each child, grid cell and generated control inherits the rounding history of its parent's remaining balance. For example, after a parent moves 0.28 from a 0.30 sleeve, a child can move the remaining 0.02. Once a sleeve reaches zero, the next deposit starts a new rounding scale.

## Reconciliation

On every date: sleeve values sum to the NAV within `reconciliation_rel` (a relative tolerance, from the manifest and echoed under `assumptions.reconciliation`; the same value bounds the pre-trade identity below); weights sum to 1 within the fixed absolute tolerance 1e-12, which is not configurable; the pre-trade NAV equals the previous post-trade NAV times one plus the weighted return; `N_t = N-_t - K_t`; the cost ledger total equals the sum of the daily costs; every value is finite and the NAV is positive. A failure is a defect: exit 1, `reconciliation_failed`.

## Hand checks

Start at 100. A returns +10% then -10%; B is flat. Weights 50/50, zero fees, two return dates.

- Buy-and-hold: day 1 A = 55, B = 50, NAV 105; day 2 A = 49.5, NAV **99.50**.
- Daily reset: day 1 rebalanced to 52.5 / 52.5; day 2 A = 47.25, NAV **99.75**.
- A 10 bps fee on both sleeves, daily: day 1 trades are -2.5 and +2.5, `sum |trade| = 5`, `K_1 = 0.005`, `N_1 = 104.995`, day 2 NAV **99.74525**. Day 2 is the last date, so the cost ledger holds exactly one entry: the fee is applied once.
- The same fee, buy-and-hold: no trades, NAV 99.50.
- Replacing A's day-2 return changes nothing in the day-1 rows.

## Determinism and floating point

NAV paths use `+ - * /` and `math.fsum` only and CSVs write `repr(float)`, so they are byte-identical across platforms. `sqrt` is correctly rounded. `pow` (CAGR, annualization) depends on the platform libm. Outside the full-precision `allocation_timing` block, JSON rounds metrics to 10 decimals. In rare cases the last decimal of a `pow`-derived value could differ between platforms. No builtin `sum` is used on floats.
