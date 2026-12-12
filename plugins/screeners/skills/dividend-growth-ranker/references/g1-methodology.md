# G1 Selection Methodology

## Contents

- [Scope](#scope)
- [Dividend features](#dividend-features)
- [Share units](#share-units)
- [Universe and ranking](#universe-and-ranking)
- [Availability and missing evidence](#availability-and-missing-evidence)
- [Research interpretation](#research-interpretation)

## Scope

G1 ranks the growth of historical regular cash dividends. The four completed calendar years are `Y-4`, `Y-3`, `Y-2`, and `Y-1`, where `Y` is the decision year. Current-year payments affect payment recency only.

The screening engine computes selection rules and indicative weights. It does not calculate investment returns, reinvestment, realized dividends, taxes, transaction costs, or broker trades. Those require a separate holdings and accounting model.

Keep all thresholds fixed for a result identified as this G1 profile. Changes to the universe, dividend definition, exclusions, growth threshold, yield threshold, or ranking describe a different research variant and require separate validation.

## Dividend Features

Let `D0`, `D1`, `D2`, and `D3` be annual regular DPS for the four completed years, expressed in the same decision-date share units. Require all four totals to be positive and complete.

### Established first year

Require at least one regular ex-date before January 1 of `Y-4`. Four observed annual totals alone do not prove that the first year is a full dividend-paying year: a new payer's partial first year can otherwise inflate measured growth.

The pre-window event is a guard against dividend initiation; it does not replace a source's history-completeness verification. Missing events within an asserted complete year cannot be inferred by arithmetic alone.

### Growth and consistency

Compute:

```text
three_year_cagr = (D3 / D0) ** (1 / 3) - 1
annual_growth_i = D(i+1) / Di - 1
```

Require `three_year_cagr >= 0.05` and no annual DPS decrease. A flat intermediate year is allowed if the three-year CAGR passes. A positive three-year CAGR does not excuse an intervening decrease.

Apply the frozen absolute tolerance `1e-10`:

```text
cagr + 1e-10 >= 0.05
current_annual_dps + 1e-10 >= previous_annual_dps
```

Compare unrounded values. Round only for presentation.

### Yield and recency

With decision-date close `P` in the same share units:

```text
previous_year_yield = D3 / P
previous_year_yield + 1e-10 >= 0.005
age_days = decision_date - latest_regular_ex_date
age_days <= 180
```

This yield is not TTM yield, a forward annualized yield, or yield on cost. Include known current-year regular events in the latest-ex-date calculation. A recent special dividend does not reset the regular-payment clock.

### Regular distributions

Exclude a distribution if its label or frequency explicitly contains `special`, `supplemental`, `one-time`, `one time`, or `extra`, case-insensitively. Retain large payments without those labels. Do not infer special status from amount ratios or introduce variable-dividend heuristics.

Collapse duplicate regular events with the same ex-date and amount. The collapsed event counts as having an availability date when any of its duplicates supplies one, so input order does not change the missing-availability count. Reject conflicting regular amounts on one ex-date. A regular event and an explicitly special event on the same date are separate categories, not a conflict. Preserve source evidence when resolving a source conflict before building the snapshot.

## Share Units

For a confirmed as-traded DPS payment `d(t)`, normalize to the decision-date units at `T`:

```text
R(t, T) = product of true split ratios with t < effective_date <= T
decision_basis_dps(t) = d(t) / R(t, T)
```

A four-for-one split has ratio 4; a one-for-two reverse split has ratio 0.5. Same-ex-date payments are already expressed in that day's units and are not adjusted by that day's split. Verify this convention against issuer evidence when converting provider records.

Only use verified true share splits. A spin-off price adjustment, vendor continuity factor, merger, or security-identity change is not a true share split. Do not combine predecessor and successor distributions without a separately documented identity basis.

The decision price must be an as-traded decision-date close. For an already normalized dividend history, set `basis: decision_date` and `basis_date` equal to the decision date. Future splits must not change an earlier screen.

## Universe and Ranking

The original universe was the Dow membership effective at each decision date. The `g1_dow` profile requires exactly 30 unique members, but the calculator cannot independently prove membership from a ticker count: cite a dated source and verify the constituent list during acquisition.

The fixed financial/insurance exclusions are `AXP`, `GS`, `JPM`, `TRV`, and `UNH`. `V` is allowed. This explicit study mapping is not a general financial-sector classifier for custom universes. `DD` and `DWDP` remain data exclusions because the researched historical identities were unresolved.

Sort eligible names by three-year CAGR descending, then ticker ascending. Select at most ten stocks and assign each 10%:

```text
stock_weight = 0.10
bil_weight = 1 - 0.10 * number_selected
```

Do not increase the remaining stock weights when fewer than ten names pass. Zero eligible names produces a conditional 100% BIL indication. Distinguish economic rejections from missing evidence when explaining that result.

The researched rebalance convention was the last June trading-session close for selection and the next session's close for execution. The screener has no market calendar or execution simulator; an arbitrary `as_of` date does not reproduce that annual schedule by itself.

## Availability and Missing Evidence

Ignore events with ex-dates after `as_of`. Ignore a supplied `available_date` after `as_of`, even when the ex-date is earlier. Without a publication date, an occurred ex-date establishes that a distribution event happened, not that today's vendor record is an original historical vintage.

The output therefore always sets `fully_vintage_point_in_time: false`. It records the collection timestamp, applied availability rule, sources, and canonical input hash. Do not convert this into a claim that historical revisions, source errors, or membership vintage have been independently eliminated.

Missing identity, incomplete coverage, absent years, and unavailable securities produce `data:` reasons. Failed economic filters produce `rule:` reasons. Invalid units, conflicting duplicates, malformed values, or an incomplete universe stop the screen with an input error.

## Research Interpretation

This implementation was checked against 13 frozen annual G1 selections from 2014 through 2026: all 130 selected ticker/weight slots and all 390 candidate eligibility decisions matched. The comparison used the frozen study's underlying dividend and true-split evidence. This is rule-parity evidence, not a fresh return backtest or an independent out-of-sample investment result.

Dividend growth can coexist with a falling share price or deteriorating cash-flow coverage. G1 deliberately has no FCF, payout, valuation, or technical gate. Use separate research to assess those questions and label any combined strategy separately.
