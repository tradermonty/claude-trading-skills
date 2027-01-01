# Paired execution scenarios

Use one [replay manifest](replay.md) and one [condition list](../assets/comparison.json).
Keep both files with their SHA-256 hashes. The run ID, strategy version, condition ID
and side identify each simulation. Only use fictional material for public examples.

## Inputs

Pass the second file with `--comparison`. Use the same JSON, number and identifier
rules as the manifest. Its schema is `execution_comparison/1.0`. Supply 1–32 ordered
`conditions` with distinct `id` values and two scenarios named `a` and `b`.
The number of conditions times the number of original orders cannot exceed 100,000.

All four fields below are required on each side. The first two replace the
manifest defaults for that run. Other overrides are errors. Order quantities,
IDs and clocks, priority, quote tape, initial holdings, credit terms, calendars,
USD, commissions and slippage stay fixed.

| Field | Meaning |
|---|---|
| `settled_cash` | Nonnegative opening cash in USD. Opening wealth also includes marked positions. |
| `delay_seconds` | Integer from 0 to 86,400. Reserve at submission. The order arrives after this delay and expires at that session's close. |
| `skip_order_ids` | Distinct existing IDs. A missed submission neither reserves cash nor consumes size. |
| `fixed_fee` | One amount per listed close. Supply `amount`, `dates`, `charge_ids`, `included` and `paid_by`. |

### Closing charges

Use pre-fee inputs and `included: false`. This raw-order replay rejects embedded
fixed fees, which cannot be reconstructed from a tape. Never put the same charge
in the opening balance or variable costs. For no fee use zero and two empty
arrays. Otherwise provide a positive USD amount, increasing unique session dates
strictly after the anchor, and one distinct charge ID per date in the same order.
A schedule can be reused across alternative runs. Within a run the same ID cannot
be billed twice.

As in the start-date study, apply each payment **after** that session's trading
and marking, capped at remaining wealth. Zero wealth stays zero.

- `internal` deducts cash from each independent path. It can change later reservations,
  debt and interest. A constrained account that cannot fund a payment with settled
  cash and authorized credit stops with `fixed_fee_over_limit`. The attempted debit
  is zero and the shortfall is recorded. There is no assumed liquidation.
- `external` subtracts cumulative payments from participant wealth. The account still
  trades on its own cash and credit. No interest or investment return accrues to
  outside payments. A depleted participant stays at zero even if the book recovers.

## Reading the two reports

`report.md` shows every tested condition in supplied order. `report.json`
(`execution_comparison_report/1.0`) also contains inputs, path summaries,
matched controls, terminal outcomes and charge records. Single-run files and the
auditor manifest belong to the ordinary replay only.

Each side runs the same four paths. Ideal paths retain all intended submissions
and ignore delays, quote limits and funding limits. Each path bears its own fixed
charges. Only **feasible participant net return** determines the ordering.
Comparisons use each side's own opening wealth, so compare `net_wealth` separately
when capital differs. Returns and drawdowns are fractions. Drawdown uses the running
peak in participant wealth at closes. Turnover uses prior account NAV.
`fees` records commissions, `total_fees` adds fixed payments, `interest` is separate,
and `slippage_cost` measures the adverse change from bid or ask on executed shares.
All have already affected wealth. Do not deduct them again.

The order list follows the original manifest, including submissions that did not
arrive, expired, were rejected or filled only in part. Use `order_count` and
`requested_quantity` as denominators. `outcome_counts` counts one final status per
intent. Raw `event_counts` also includes reservations and close events.
`matched_price_cost` is the extra cost to B on the smaller filled quantity, with
the sign reversed for sales. It is null with no shared fill. Commission and
quantity deltas are B minus A.

A missing quote or unknown size cannot establish a fill. A daily mark cannot
supply a minute quote. Such rows have status `unavailable` and null paired deltas.
Zero recorded fills still describe the simulated book. An observed empty side,
limit miss, expiry or cash rejection has a known outcome. Missing evidence,
noncausal sizing, invalid lag, a credit breach or nonpositive pre-charge NAV
invalidates the affected path's net results. Check `unresolved` and
`last_account_close`. A blocked ideal path cannot invalidate an otherwise
observable feasible comparison. Malformed inputs or incomplete mark and
settlement calendars fail the entire run.

### Controls and ordering

Each control starts from A and adopts only B's named settings. Its effect is its
feasible return minus A's return. The joint delay and fee effect less the two
individual effects gives `delay_fee_interaction`. Subtract the joint effect,
cash-only effect and skipped-submission effect from the total B minus A difference
to obtain `other_interactions`. A missing control leaves its dependent effects
null. These are conditional simulations, with no claim of causality.

`reversals` lists successive strict orderings that changed. A tie preserves the
last strict ordering. Unavailable evidence interrupts the sequence. An empty
list means no observed reversal. Do not interpolate a break-even point.

## Fictional example

Run the supplied comparison with `demo.json`. The order is submitted 60 seconds
before the only opening quote. Both 0 and 30 seconds of delay catch that quote.

| Condition | A net wealth | B net wealth | Observation |
|---|---:|---:|---|
| same-quote | 1,008 | 1,008 | Equal prices, zero delay cost |
| external | 1,008 | 1,004 | Two external payments of 2 each reduce B's result |
| missed | 1,000 | 1,004 | A skips the order. B still pays both charges |
| unknown | 1,008 | — | B arrives after the last available quote |

The single observed reversal is from `external` to `missed`. These are distinct
conditions. They do not establish a threshold for submission delay.
