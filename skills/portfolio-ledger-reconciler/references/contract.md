# Daily portfolio ledger contract

Start with the [ten-close example](../assets/demo.json) and compare your results with the [hand-calculated checks](../assets/expected.json). Use private copies for actual research. Supply neutral identifiers because reports contain identifiers and account balances. No network service is involved.

## Scope and input

Use one UTF-8 JSON manifest, schema `portfolio_ledger/1.0`. The model is a single long-only account in one currency with two decimal places. No borrowing, withholding, interest calculation, FX, options or short positions are modeled. A match only covers the observations supplied. Before starting, verify the trading calendar, settlement-only dates, instrument mapping, price basis and independence of the comparison data.

| Required field | Meaning |
|---|---|
| `currency` | Three uppercase letters, shared by all amounts. |
| `price_basis` | Must be `unadjusted`. Record splits and income explicitly. Adjusted closing prices can double count those events. |
| `cash_policy` | Must be `settled_only`. Reserve the entire purchase debit on its trade date. |
| `opening` | Nonnegative `settled_cash` and a `positions` object mapping stable instrument IDs to nonnegative units before the first day's events. Start with no pending settlements or claims. |
| `days` | One to 10,000 strictly increasing closes. Supply a `date`, `marks` and an independent `snapshot` for each. Begin with a close without events to measure profit from the opening balance. |
| `events` | Recorded events, including an explicit empty array for a study without inline events. |

Dates are `YYYY-MM-DD` under one consistent close convention. Include every event and every settlement or payment date through the last close. Claims due beyond that close remain open. The program cannot detect a date omitted from all inputs. No price is carried forward. The optional `fill_export` is described below.

Use JSON numbers, with absolute input values up to 10¹⁸. Cash and snapshot values have up to two decimal places. Units and per-share dividends have up to eight. Marks and fill prices can have up to 20, fill fees up to 32. Instrument and event IDs are case sensitive, up to 64 ASCII characters, starting with a letter or digit and continuing with letters, digits, dots, colons, underscores or hyphens. Keep each instrument ID stable across a split. Do not use actual account numbers.

The manifest and optional CSV are limited to 16 MiB each. The run supports 50,000 events, 500,000 daily position and fraction entries and 50,000 comparison findings. Reject duplicate JSON keys, nonfinite numbers and ambiguous dates before replay.

## Events and ordering

Every event needs a unique `id`, a `date` present in the calendar, and a `type`. The table gives additional fields in processing order. Settle earlier fills first. Within a phase, use ascending event ID except for fills, which use a unique positive integer `sequence` per day. Record same-day settlements at the fill itself. Multiple splits for one instrument on a day are ambiguous.

| Type | Additional fields | Accounting |
|---|---|---|
| `split` | `instrument`, `numerator`, `denominator`, and `payment_date` for a remainder | Multiply prior units by the ratio of new to old shares. Deliver the whole portion and keep any remainder as a separate nontradable claim. |
| `dividend` | `instrument`, `per_share`, `payment_date` | Accrue on eligible units after splits and before daily fills. Later sales cannot reduce the receivable. |
| `dividend_payment` | `source_id`, `amount` | Credit cash once and clear the original dividend. Require its scheduled date and exact accrued amount. |
| `cash_in_lieu` | `source_id`, `amount` | On the scheduled date, clear the linked fractional claim and credit the actual positive payment. The last mark cannot establish this amount. |
| `flow` | `amount` | Positive deposits and negative withdrawals change both cash and NAV. Exclude their net from investment profit. |
| `fee` | `amount` | Debit a positive standalone charge. Never repeat a commission already included in a fill. |
| `fill` | `instrument`, `side`, `quantity`, `price`, `fees`, `settlement_date`, `sequence` | Use `buy` or `sell`, positive units and price, and explicit nonnegative fees, including zero. Units change immediately. Settlement dates cannot precede trades. |

Both split terms and fill sequences must be integers from 1 through 10⁹. A split or dividend on a symbol with an outstanding fractional claim is outside this model. A payment must reference the event creating its claim. Missing payments at the due close, repeated payments, unknown actions, duplicate or conflicting IDs, missing required event fields, overselling and funding failures stop reconstruction before an unreliable close is published. Inspect the finding and preserve the source record.

## Calculation and comparison

Use decimal arithmetic with ties rounded to even. Round the total fill debit (quantity × price plus fees) or credit (quantity × price less fees) once to cents. Reject a notional that would round to zero and a sale with fees above proceeds. The separate daily fee total sums each fee rounded to cents. Round each dividend entitlement once to cents. A positive dividend that rounds to zero needs separate review.

- Purchase obligations reduce spendable cash immediately. Unsettled net sale proceeds enter NAV but cannot fund a purchase. Settlement converts the pending credit or debit to settled cash without a second NAV change.
- The `marks` object must supply a positive unadjusted price for every held instrument, including a fractional claim when whole units have reached zero. Round a split remainder to eight places for quantity comparison. Retain its original ratio for valuation. Round each instrument's combined value to cents, then sum the values. Reject a fraction that rounds to zero or one.
- Spendable cash equals settled cash minus pending purchase obligations. NAV equals spendable cash plus pending sale proceeds, outstanding dividends and total market value. Daily investment profit equals the change in NAV less net external flows. The first close and any interval without both NAVs have null profit.
- Supply all nine snapshot fields from an independent record. They are `positions`, `fractions`, `settled_cash`, `pending_proceeds`, `pending_obligations`, `spendable_cash`, `dividend_receivable`, `market_value` and `nav`. Optional `fees` and `market_values` check daily charges and per-instrument values. A complete map may omit zero balances. Missing maps are unknown. Compare the union of instruments and use zero tolerance after rounding.
- A missing or null price leaves that value, aggregate market value and NAV unknown. A missing snapshot or field stays visible. Remaining verifiable comparisons continue. Supplied snapshots never change subsequent ledger balances.

## Import recorded fills

The [execution example](../assets/execution.json) uses the [unaltered CSV](../assets/fills.csv) from the fictional Execution Feasibility Analyzer demo. Copy the USD feasible path's `fills.csv` beside the manifest. Set `fill_export.path` to its plain filename and `sha256` to its lowercase SHA-256 digest. Use the original header `date,symbol,side,quantity,price,fees,decision_date`. Provide one object in `fill_export.rows` per row in order, with `id`, `instrument` equal to the exported symbol, `sequence` and `settlement_date`. Use the date of the cash debit for a purchase in a replay that debits immediately. Independently confirm dates from the event log. No settlement dates are inferred from decision dates.

Do not repeat imported fills inline. The importer verifies file identity, row shape, instrument and dates. It cannot prove that distinct IDs represent distinct trades. Source calculations with finer cash precision may differ under this ledger's rounding convention. For a holdings-only review, the existing Portfolio Manager snapshot workflow remains independent.

## Results

- `ledger.json` contains daily quantities, per-instrument values, cash components, NAV, flows, fees, investment profit, related event IDs and close status. Both JSON reports use decimal strings for exact quantities and money. The manifest digest binds the results to the original input, including the digest of any fill export.
- `report.json` records `first_finding`, `first_divergence` and all findings in date order. The first divergence is the first numeric snapshot discrepancy. A finding may precede it. For a comparison, `difference` equals recorded minus reconstructed. A funding check instead compares available funds with the required debit. Event IDs are investigation leads. The daily ledger lists all events, while findings identify the latest position event, up to 12 outstanding sources for a balance or recent activity affecting the day.
- `report.md` summarizes comparisons and daily balances. Exit 0 means `MATCH`. Exit 1 means `MISMATCH` or `UNVERIFIED`. Missing or unsupported evidence takes precedence over numerical differences without erasing them. Exit 2 signals invalid input or an output error. Choose a fresh output directory and retain each run independently.
