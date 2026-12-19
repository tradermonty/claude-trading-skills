# Strategy portfolio analysis

> Descriptive estimates only. No uncertainty test or research disposition; use trading-strategy-auditor. Not a trade instruction.

## What changed

- base: equity 60.0%, div 30.0%, cash 10.0%
- funded: moves 10.0% from equity to cand (parent base); resulting weights: equity 50.0%, div 30.0%, cand 10.0%, cash 10.0%
- g-cg-1: moves 5.0% from equity to cand (parent base); resulting weights: equity 55.0%, div 30.0%, cand 5.0%, cash 10.0%
- g-cg-2: moves 10.0% from equity to cand (parent base); resulting weights: equity 50.0%, div 30.0%, cand 10.0%, cash 10.0%
- g-cg-3: moves 15.0% from equity to cand (parent base); resulting weights: equity 45.0%, div 30.0%, cand 15.0%, cash 10.0%

## What overlaps

- funded: returns correlation with equity -0.17; div -0.01; cash undefined (zero_volatility); holdings overlap equity 60.0%, div unknown; diversification no duplicate of a parent sleeve found at the stated tolerances
- g-cg-1: returns correlation with equity -0.17; div -0.01; cash undefined (zero_volatility); holdings overlap equity 60.0%, div unknown; diversification no duplicate of a parent sleeve found at the stated tolerances
- g-cg-2: returns correlation with equity -0.17; div -0.01; cash undefined (zero_volatility); holdings overlap equity 60.0%, div unknown; diversification no duplicate of a parent sleeve found at the stated tolerances
- g-cg-3: returns correlation with equity -0.17; div -0.01; cash undefined (zero_volatility); holdings overlap equity 60.0%, div unknown; diversification no duplicate of a parent sleeve found at the stated tolerances

## Cash and passive comparison

- funded: vs cash alternative (alt-cash-funded): cumulative net return -3.4% -> -3.6%: change -0.2 percentage points (lower); max drawdown 7.4% -> 7.2%: change -0.3 percentage points (lower drawdown); annualized volatility 8.9% -> 8.8%: change -0.1 percentage points (lower volatility) \| vs passive alternative (alt-passive-funded): cumulative net return -2.8% -> -3.6%: change -0.8 percentage points (lower); max drawdown 7.7% -> 7.2%: change -0.5 percentage points (lower drawdown); annualized volatility 9.3% -> 8.8%: change -0.5 percentage points (lower volatility)
- g-cg-1: vs cash alternative (alt-cash-g-cg-1): cumulative net return -3.9% -> -4.0%: change -0.1 percentage points (lower); max drawdown 8.2% -> 8.1%: change -0.1 percentage points (lower drawdown); annualized volatility 9.8% -> 9.7%: change -0.1 percentage points (lower volatility) \| vs passive alternative (alt-passive-g-cg-1): cumulative net return -3.6% -> -4.0%: change -0.4 percentage points (lower); max drawdown 8.3% -> 8.1%: change -0.3 percentage points (lower drawdown); annualized volatility 10.0% -> 9.7%: change -0.3 percentage points (lower volatility)
- g-cg-2: vs cash alternative (alt-cash-g-cg-2): cumulative net return -3.4% -> -3.6%: change -0.2 percentage points (lower); max drawdown 7.4% -> 7.2%: change -0.3 percentage points (lower drawdown); annualized volatility 8.9% -> 8.8%: change -0.1 percentage points (lower volatility) \| vs passive alternative (alt-passive-g-cg-2): cumulative net return -2.8% -> -3.6%: change -0.8 percentage points (lower); max drawdown 7.7% -> 7.2%: change -0.5 percentage points (lower drawdown); annualized volatility 9.3% -> 8.8%: change -0.5 percentage points (lower volatility)
- g-cg-3: vs cash alternative (alt-cash-g-cg-3): cumulative net return -2.9% -> -3.2%: change -0.3 percentage points (lower); max drawdown 6.6% -> 6.2%: change -0.4 percentage points (lower drawdown); annualized volatility 8.0% -> 7.9%: change -0.1 percentage points (lower volatility) \| vs passive alternative (alt-passive-g-cg-3): cumulative net return -1.9% -> -3.2%: change -1.2 percentage points (lower); max drawdown 7.0% -> 6.2%: change -0.8 percentage points (lower drawdown); annualized volatility 8.8% -> 7.9%: change -0.9 percentage points (lower volatility)

## Crisis benefit and normal-period drag

- funded vs cash alternative (alt-cash-funded): crisis difference synthetic-drawdown +0.7 pp; normal-period drag -3.3 pp a year; observations inside: synthetic-drawdown n=10; outside: n=80
- g-cg-1 vs cash alternative (alt-cash-g-cg-1): crisis difference synthetic-drawdown +0.4 pp; normal-period drag -1.7 pp a year; observations inside: synthetic-drawdown n=10; outside: n=80
- g-cg-2 vs cash alternative (alt-cash-g-cg-2): crisis difference synthetic-drawdown +0.7 pp; normal-period drag -3.3 pp a year; observations inside: synthetic-drawdown n=10; outside: n=80
- g-cg-3 vs cash alternative (alt-cash-g-cg-3): crisis difference synthetic-drawdown +1.1 pp; normal-period drag -4.9 pp a year; observations inside: synthetic-drawdown n=10; outside: n=80

## Limit breaches

- base: breach: max_drawdown 0.0899 above limit 0.0500 (+3.99 pp, predeclared); max_single_weight 0.6000 above limit 0.5500 (+5.00 pp, predeclared)
- funded: breach: max_drawdown 0.0716 above limit 0.0500 (+2.16 pp, predeclared) / within limit: max_single_weight
- g-cg-1: breach: max_drawdown 0.0807 above limit 0.0500 (+3.07 pp, predeclared) / within limit: max_single_weight
- g-cg-2: breach: max_drawdown 0.0716 above limit 0.0500 (+2.16 pp, predeclared) / within limit: max_single_weight
- g-cg-3: breach: max_drawdown 0.0624 above limit 0.0500 (+1.24 pp, predeclared) / within limit: max_single_weight

## Missing evidence

- 90 aligned return days, below the auditor's minimum of 126 for an export
- hindsight scenarios are diagnostic only: trim-div
- Some holdings lack sector labels, so affected sector totals are lower bounds. See unclassified_sector_weight for each scenario.
- embedded leverage and shorts unknown for: equity, div, cand, spy

## Scenarios

| id | kind | class | selection | total return | max drawdown | volatility | Sharpe | costs |
|---|---|---|---|---|---|---|---|---|
| base | base | planned_control | predeclared | -4.4% | 9.0% | 10.7% | -1.12 | 0.00 |
| funded | funded_candidate | alternative | predeclared | -3.6% | 7.2% | 8.8% | -1.11 | 0.03 |
| trim-div | user_alternative | alternative | chosen_after_outcomes \(diagnostic\) | -5.2% | 9.3% | 10.6% | -1.35 | 0.01 |
| g-cg-1 | grid_cell | alternative | predeclared | -4.0% | 8.1% | 9.7% | -1.12 | 0.01 |
| g-cg-2 | grid_cell | alternative | predeclared | -3.6% | 7.2% | 8.8% | -1.11 | 0.03 |
| g-cg-3 | grid_cell | alternative | predeclared | -3.2% | 6.2% | 7.9% | -1.10 | 0.04 |
| alt-cash-funded | cash_alternative | planned_control | generated_control | -3.4% | 7.4% | 8.9% | -1.04 | 0.01 |
| alt-passive-funded | passive_alternative | planned_control | generated_control | -2.8% | 7.7% | 9.3% | -0.79 | 0.01 |
| alt-cash-g-cg-1 | cash_alternative | planned_control | generated_control | -3.9% | 8.2% | 9.8% | -1.08 | 0.01 |
| alt-passive-g-cg-1 | passive_alternative | planned_control | generated_control | -3.6% | 8.3% | 10.0% | -0.97 | 0.01 |
| alt-cash-g-cg-2 | cash_alternative | planned_control | generated_control | -3.4% | 7.4% | 8.9% | -1.04 | 0.01 |
| alt-passive-g-cg-2 | passive_alternative | planned_control | generated_control | -2.8% | 7.7% | 9.3% | -0.79 | 0.01 |
| alt-cash-g-cg-3 | cash_alternative | planned_control | generated_control | -2.9% | 6.6% | 8.0% | -0.98 | 0.01 |
| alt-passive-g-cg-3 | passive_alternative | planned_control | generated_control | -1.9% | 7.0% | 8.8% | -0.58 | 0.02 |
| loo-equity | leave_one_out | planned_control | predeclared | 5.0% | 1.6% | 5.7% | 2.43 | 0.06 |
| loo-div | leave_one_out | planned_control | predeclared | -8.9% | 14.1% | 16.0% | -1.55 | 0.03 |

Labels: base = Base allocation; funded = Funded funded; trim-div = Trim the diversifier after seeing results; g-cg-1 = cg cell 1; g-cg-2 = cg cell 2; g-cg-3 = cg cell 3; alt-cash-funded = cash alternative for funded; alt-passive-funded = passive alternative for funded; alt-cash-g-cg-1 = cash alternative for g-cg-1; alt-passive-g-cg-1 = passive alternative for g-cg-1; alt-cash-g-cg-2 = cash alternative for g-cg-2; alt-passive-g-cg-2 = passive alternative for g-cg-2; alt-cash-g-cg-3 = cash alternative for g-cg-3; alt-passive-g-cg-3 = passive alternative for g-cg-3; loo-equity = Leave out equity; loo-div = Leave out div

## Signed differences

- funded vs base (base):
  - cumulative net return -4.4% -> -3.6%: change +0.8 percentage points (higher)
  - max drawdown 9.0% -> 7.2%: change -1.8 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 8.8%: change -1.9 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -1.11: change +0.00 (higher)
  - incremental costs 0.00 -> 0.03: change +0.02 (higher costs)
- funded vs cash alternative (alt-cash-funded):
  - cumulative net return -3.4% -> -3.6%: change -0.2 percentage points (lower)
  - max drawdown 7.4% -> 7.2%: change -0.3 percentage points (lower drawdown)
  - annualized volatility 8.9% -> 8.8%: change -0.1 percentage points (lower volatility)
  - Sharpe ratio -1.04 -> -1.11: change -0.08 (lower)
  - incremental costs 0.01 -> 0.03: change +0.02 (higher costs)
- funded vs passive alternative (alt-passive-funded):
  - cumulative net return -2.8% -> -3.6%: change -0.8 percentage points (lower)
  - max drawdown 7.7% -> 7.2%: change -0.5 percentage points (lower drawdown)
  - annualized volatility 9.3% -> 8.8%: change -0.5 percentage points (lower volatility)
  - Sharpe ratio -0.79 -> -1.11: change -0.32 (lower)
  - incremental costs 0.01 -> 0.03: change +0.01 (higher costs)
- trim-div vs base (base):
  - cumulative net return -4.4% -> -5.2%: change -0.8 percentage points (lower)
  - max drawdown 9.0% -> 9.3%: change +0.3 percentage points (higher drawdown)
  - annualized volatility 10.7% -> 10.6%: change -0.1 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -1.35: change -0.23 (lower)
  - incremental costs 0.00 -> 0.01: change +0.01 (higher costs)
- g-cg-1 vs base (base):
  - cumulative net return -4.4% -> -4.0%: change +0.4 percentage points (higher)
  - max drawdown 9.0% -> 8.1%: change -0.9 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 9.7%: change -1.0 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -1.12: change -0.00 (lower)
  - incremental costs 0.00 -> 0.01: change +0.01 (higher costs)
- g-cg-1 vs cash alternative (alt-cash-g-cg-1):
  - cumulative net return -3.9% -> -4.0%: change -0.1 percentage points (lower)
  - max drawdown 8.2% -> 8.1%: change -0.1 percentage points (lower drawdown)
  - annualized volatility 9.8% -> 9.7%: change -0.1 percentage points (lower volatility)
  - Sharpe ratio -1.08 -> -1.12: change -0.04 (lower)
  - incremental costs 0.01 -> 0.01: change +0.01 (higher costs)
- g-cg-1 vs passive alternative (alt-passive-g-cg-1):
  - cumulative net return -3.6% -> -4.0%: change -0.4 percentage points (lower)
  - max drawdown 8.3% -> 8.1%: change -0.3 percentage points (lower drawdown)
  - annualized volatility 10.0% -> 9.7%: change -0.3 percentage points (lower volatility)
  - Sharpe ratio -0.97 -> -1.12: change -0.15 (lower)
  - incremental costs 0.01 -> 0.01: change +0.01 (higher costs)
- g-cg-2 vs base (base):
  - cumulative net return -4.4% -> -3.6%: change +0.8 percentage points (higher)
  - max drawdown 9.0% -> 7.2%: change -1.8 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 8.8%: change -1.9 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -1.11: change +0.00 (higher)
  - incremental costs 0.00 -> 0.03: change +0.02 (higher costs)
- g-cg-2 vs cash alternative (alt-cash-g-cg-2):
  - cumulative net return -3.4% -> -3.6%: change -0.2 percentage points (lower)
  - max drawdown 7.4% -> 7.2%: change -0.3 percentage points (lower drawdown)
  - annualized volatility 8.9% -> 8.8%: change -0.1 percentage points (lower volatility)
  - Sharpe ratio -1.04 -> -1.11: change -0.08 (lower)
  - incremental costs 0.01 -> 0.03: change +0.02 (higher costs)
- g-cg-2 vs passive alternative (alt-passive-g-cg-2):
  - cumulative net return -2.8% -> -3.6%: change -0.8 percentage points (lower)
  - max drawdown 7.7% -> 7.2%: change -0.5 percentage points (lower drawdown)
  - annualized volatility 9.3% -> 8.8%: change -0.5 percentage points (lower volatility)
  - Sharpe ratio -0.79 -> -1.11: change -0.32 (lower)
  - incremental costs 0.01 -> 0.03: change +0.01 (higher costs)
- g-cg-3 vs base (base):
  - cumulative net return -4.4% -> -3.2%: change +1.2 percentage points (higher)
  - max drawdown 9.0% -> 6.2%: change -2.7 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 7.9%: change -2.7 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -1.10: change +0.02 (higher)
  - incremental costs 0.00 -> 0.04: change +0.03 (higher costs)
- g-cg-3 vs cash alternative (alt-cash-g-cg-3):
  - cumulative net return -2.9% -> -3.2%: change -0.3 percentage points (lower)
  - max drawdown 6.6% -> 6.2%: change -0.4 percentage points (lower drawdown)
  - annualized volatility 8.0% -> 7.9%: change -0.1 percentage points (lower volatility)
  - Sharpe ratio -0.98 -> -1.10: change -0.12 (lower)
  - incremental costs 0.01 -> 0.04: change +0.03 (higher costs)
- g-cg-3 vs passive alternative (alt-passive-g-cg-3):
  - cumulative net return -1.9% -> -3.2%: change -1.2 percentage points (lower)
  - max drawdown 7.0% -> 6.2%: change -0.8 percentage points (lower drawdown)
  - annualized volatility 8.8% -> 7.9%: change -0.9 percentage points (lower volatility)
  - Sharpe ratio -0.58 -> -1.10: change -0.52 (lower)
  - incremental costs 0.02 -> 0.04: change +0.02 (higher costs)
- alt-cash-funded vs base (base):
  - cumulative net return -4.4% -> -3.4%: change +1.0 percentage points (higher)
  - max drawdown 9.0% -> 7.4%: change -1.6 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 8.9%: change -1.8 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -1.04: change +0.08 (higher)
  - incremental costs 0.00 -> 0.01: change +0.00 (higher costs)
- alt-passive-funded vs base (base):
  - cumulative net return -4.4% -> -2.8%: change +1.6 percentage points (higher)
  - max drawdown 9.0% -> 7.7%: change -1.3 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 9.3%: change -1.3 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -0.79: change +0.33 (higher)
  - incremental costs 0.00 -> 0.01: change +0.01 (higher costs)
- alt-cash-g-cg-1 vs base (base):
  - cumulative net return -4.4% -> -3.9%: change +0.5 percentage points (higher)
  - max drawdown 9.0% -> 8.2%: change -0.8 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 9.8%: change -0.9 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -1.08: change +0.04 (higher)
  - incremental costs 0.00 -> 0.01: change +0.00 (higher costs)
- alt-passive-g-cg-1 vs base (base):
  - cumulative net return -4.4% -> -3.6%: change +0.8 percentage points (higher)
  - max drawdown 9.0% -> 8.3%: change -0.7 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 10.0%: change -0.7 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -0.97: change +0.15 (higher)
  - incremental costs 0.00 -> 0.01: change +0.01 (higher costs)
- alt-cash-g-cg-2 vs base (base):
  - cumulative net return -4.4% -> -3.4%: change +1.0 percentage points (higher)
  - max drawdown 9.0% -> 7.4%: change -1.6 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 8.9%: change -1.8 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -1.04: change +0.08 (higher)
  - incremental costs 0.00 -> 0.01: change +0.00 (higher costs)
- alt-passive-g-cg-2 vs base (base):
  - cumulative net return -4.4% -> -2.8%: change +1.6 percentage points (higher)
  - max drawdown 9.0% -> 7.7%: change -1.3 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 9.3%: change -1.3 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -0.79: change +0.33 (higher)
  - incremental costs 0.00 -> 0.01: change +0.01 (higher costs)
- alt-cash-g-cg-3 vs base (base):
  - cumulative net return -4.4% -> -2.9%: change +1.5 percentage points (higher)
  - max drawdown 9.0% -> 6.6%: change -2.3 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 8.0%: change -2.6 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -0.98: change +0.14 (higher)
  - incremental costs 0.00 -> 0.01: change +0.01 (higher costs)
- alt-passive-g-cg-3 vs base (base):
  - cumulative net return -4.4% -> -1.9%: change +2.4 percentage points (higher)
  - max drawdown 9.0% -> 7.0%: change -2.0 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 8.8%: change -1.9 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> -0.58: change +0.54 (higher)
  - incremental costs 0.00 -> 0.02: change +0.02 (higher costs)
- loo-equity vs base (base):
  - cumulative net return -4.4% -> 5.0%: change +9.4 percentage points (higher)
  - max drawdown 9.0% -> 1.6%: change -7.4 percentage points (lower drawdown)
  - annualized volatility 10.7% -> 5.7%: change -5.0 percentage points (lower volatility)
  - Sharpe ratio -1.12 -> 2.43: change +3.55 (higher)
  - incremental costs 0.00 -> 0.06: change +0.06 (higher costs)
- loo-div vs base (base):
  - cumulative net return -4.4% -> -8.9%: change -4.5 percentage points (lower)
  - max drawdown 9.0% -> 14.1%: change +5.1 percentage points (higher drawdown)
  - annualized volatility 10.7% -> 16.0%: change +5.4 percentage points (higher volatility)
  - Sharpe ratio -1.12 -> -1.55: change -0.43 (lower)
  - incremental costs 0.00 -> 0.03: change +0.03 (higher costs)

## Redundancy from returns

| pair | correlation | n | class | joint losses |
|---|---|---|---|---|
| equity / div | -0.067 | 90 | none | 20 of 50 |
| equity / cand | -0.172 | 90 | none | 20 of 50 |
| equity / spy | 0.178 | 90 | none | 29 of 50 |
| equity / cash | undefined (zero_volatility) | 90 | none | 0 of 50 |
| div / cand | -0.007 | 90 | none | 19 of 38 |
| div / spy | 0.069 | 90 | none | 18 of 38 |
| div / cash | undefined (zero_volatility) | 90 | none | 0 of 38 |
| cand / spy | -0.175 | 90 | none | 19 of 44 |
| cand / cash | undefined (zero_volatility) | 90 | none | 0 of 44 |
| spy / cash | undefined (zero_volatility) | 90 | none | 0 of 42 |

## Redundancy from holdings (separate evidence)

Status: snapshots_supplied

- cand: ok
- div: missing
- equity: ok
- spy: missing

## Risk contributions (target weights)

- base: equity 98.0%, div 2.0%, cand 0.0%, spy 0.0%, cash 0.0%; capital balanced but risk concentrated
- funded: equity 97.5%, div 3.2%, cand -0.6%, spy 0.0%, cash 0.0%; capital balanced but risk concentrated
- trim-div: equity 99.8%, div 0.2%, cand 0.0%, spy 0.0%, cash 0.0%; capital balanced but risk concentrated
- g-cg-1: equity 98.2%, div 2.5%, cand -0.7%, spy 0.0%, cash 0.0%; capital balanced but risk concentrated
- g-cg-2: equity 97.5%, div 3.2%, cand -0.6%, spy 0.0%, cash 0.0%; capital balanced but risk concentrated
- g-cg-3: equity 95.4%, div 4.0%, cand 0.6%, spy 0.0%, cash 0.0%; capital balanced but risk concentrated
- alt-cash-funded: equity 96.9%, div 3.1%, cand 0.0%, spy 0.0%, cash 0.0%; capital balanced but risk concentrated
- alt-passive-funded: equity 91.4%, div 3.0%, cand 0.0%, spy 5.6%, cash 0.0%; capital balanced but risk concentrated
- alt-cash-g-cg-1: equity 97.6%, div 2.4%, cand 0.0%, spy 0.0%, cash 0.0%; capital balanced but risk concentrated
- alt-passive-g-cg-1: equity 95.5%, div 2.5%, cand 0.0%, spy 2.0%, cash 0.0%; capital balanced but risk concentrated
- alt-cash-g-cg-2: equity 96.9%, div 3.1%, cand 0.0%, spy 0.0%, cash 0.0%; capital balanced but risk concentrated
- alt-passive-g-cg-2: equity 91.4%, div 3.0%, cand 0.0%, spy 5.6%, cash 0.0%; capital balanced but risk concentrated
- alt-cash-g-cg-3: equity 96.0%, div 4.0%, cand 0.0%, spy 0.0%, cash 0.0%; capital balanced but risk concentrated
- alt-passive-g-cg-3: equity 85.1%, div 3.7%, cand 0.0%, spy 11.2%, cash 0.0%; capital balanced but risk concentrated
- loo-equity: equity 0.0%, div 100.0%, cand 0.0%, spy 0.0%, cash 0.0%
- loo-div: equity 100.0%, div 0.0%, cand 0.0%, spy 0.0%, cash 0.0%

## Findings

- selection_bias: chosen after viewing outcomes; diagnostic, potential selection bias
- capital_balanced_risk_concentrated: risk share far above capital weight
- risk_limit_breach: a declared limit is exceeded

## Assumptions and alignment

- window 2024-01-01 to 2024-05-06, 90 aligned return days, anchor 2024-01-01, mode strict
- rebalance {'policy': 'calendar', 'frequency': 'month_end'}; costs: sum of absolute traded notional times bps, initial funding from_parent
- cash: {'mode': 'declared_zero', 'note': 'declared zero yield for the uninvested sleeve', 'label': 'declared zero yield'}; Sharpe uses a zero risk-free rate
- starting capital 100.00 USD

---

Descriptive estimates only. No uncertainty test or research disposition; use trading-strategy-auditor. Not a trade instruction.
