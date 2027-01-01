# Offline execution replay contract

## Scope and assumptions

Version 1.0 models a single USD account, fixed whole-share orders and long positions. All clocks are UTC. The supplied tape defines the opportunities in the simulation. The tool checks the declared times and their sequence. It cannot prove that the tape, signal, sizing price or priority was actually available at that time. Keep the upstream evidence. Never treat these simulated cash and borrowing rules as a broker's terms.

## Input

Use one UTF-8 JSON document up to 16 MiB. The SHA-256 of the exact input bytes identifies the run alongside its ID and strategy version. Retain the input unchanged and use a fresh output directory for each run. The [example](../assets/demo.json) contains all required fields. Unknown fields, duplicate keys, invalid numbers and incomplete mark or settlement coverage for a fill are errors. Use JSON numbers with at most eight decimal places and absolute values up to 10¹². Dates are `YYYY-MM-DD` and timestamps are `YYYY-MM-DDTHH:MM:SSZ`.

| Field | Contract |
|---|---|
| `schema`, `currency` | `execution_replay/1.0` and `USD` |
| `run_id`, `strategy_version` | 1–128 ASCII letters, digits, dots, underscores, colons or hyphens. Start with a letter or digit. The same format applies to strategy and order IDs. Symbols have a 32-character limit. |
| `priority`, `base_strategies` | All distinct strategy IDs, highest priority first, and a subset defining the control. An empty subset holds the opening portfolio. |
| `account` | Nonnegative `settled_cash`, `positions` mapping symbols to positive integer quantities, nonnegative `credit_limit` and decimal `annual_interest` between 0 and 1. No initial unsettled proceeds or outstanding orders. |
| `costs` | Nonnegative one-way `commission_bps` and `slippage_bps` up to 9999. |
| `delay_seconds` | Integer from 0 through 86400 applied to submission. |
| `minimum_lag_sessions` | Minimum number of trading sessions after sizing, including 0 for intraday execution. A mandatory next-session rule uses 1. |
| `sessions` | 2–10000 ordered sessions with distinct dates and UTC `open` before `close` on the same day. The first close anchors NAV. No fills on this day. `marks` maps each held symbol to its positive closing price. Provide marks for all paths. |
| `settlement_days`, `settlement_lag` | Increasing unique dates independent of trading dates, extending through the final settlement. Lag 1 uses the first listed day strictly after trade. Lag 0 settles at fill time on a settlement day or at the start of the next listed day otherwise. Maximum 30. |
| `quotes` | Unique time and symbol pairs within trading hours. Each has `symbol`, `at`, positive `bid` ≤ `ask`, and nonnegative integer `bid_size` and `ask_size`. Use null for unknown size and 0 for an observed empty side. Each record represents new, independently consumable size. Repeated snapshots of unchanged liquidity can overstate capacity. |
| `orders` | Frozen order records as described below. |

Each intent requires a unique `id`, `strategy`, `symbol`, `side` (buy or sell) and a positive integer `quantity` up to 10⁹. The remaining fields record what the simulation knows.

- `signal_at` ≤ `sized_at` ≤ `submitted_at`. The three dates must be in the supplied sessions. Submission can occur before the open of the intended session and must occur by its close.
- `sizing_price_at` is the timestamp of a supplied quote or close for that symbol at or before sizing. Use null only for a quantity determined independently of any price. A future source fails the timing check.
- `reserve_price` is a positive per-share funding estimate fixed in advance for a buy. A sell uses null and reserves shares. `limit` is a positive execution price bound or null for market. Both sides use the first eligible quote only.
- `ideal_price` is the positive hypothetical reference fill. Freeze this separately from the sizing inputs. The feasible path never uses this price to size, reserve or fill.

## Path rules

Each path starts from the same positions, cash and calendar. `base` replays just the base strategies with constraints. `feasible` replays all strategies with constraints. `ideal_base` and `ideal` use the same respective order sets at reference prices at submission or the open, whichever comes later. They ignore delay, quote availability, limits, credit limits, slippage and size restrictions, retain commission and financing costs, and disclose funding gaps. They cannot sell absent inventory. This creates two matched comparisons without attributing the base strategy's own execution losses to the added strategy.

1. At midnight charge interest on prior-day debt using actual calendar days over 365, rounded to cents with ties to even. Then release that day's pending proceeds. Negative settled cash represents borrowing. Reserved cash earns and costs nothing. The model includes no income, corporate actions, taxes, cash flows or forced liquidation. An interest breach is flagged.
2. At submission reserve the full buy estimate including commission or the full sell quantity. Sort simultaneous submissions by strategy priority then order ID. Process all reservations at a timestamp before any fills there. Unsettled cash is unavailable. Reject an uncovered order and record the USD shortfall for a purchase.
3. Match by the first quote at or after arrival and strictly after sizing within the session. Earlier submissions have first claim on the same quote, then priority and ID. Take ask for buys and bid for sells, adjust adversely by slippage and enforce the limit. Missing quotes and unknown size remain separate from measured zero. Expire unmatched requests by close.
4. Release the request's reservation. Partial execution is possible only from limited quoted size. Cancel any remainder. If the executable amount plus fees exceeds available cash and credit after other reservations, reject it without resizing or consuming liquidity. Debit purchases immediately. Add net sale proceeds to pending cash until settlement.
5. Check cash plus unsettled proceeds against opening cash plus sales less buys, fees and cumulative interest after each event. Check reservations against holdings. At each close, require no active orders. NAV equals settled cash plus unsettled proceeds plus marked holdings. Missing marks or nonpositive NAV stop the run.

## Outputs and interpretation

- `report.json` includes input identity, assumptions, first violation and event counts per path, aggregate and maximum cash shortfalls, peak debt, fees, interest, net total return, maximum drawdown and turnover. Drawdown is a positive loss fraction from the running closing peak, including the anchor. Turnover sums daily absolute fill notionals divided by the prior closing NAV.
- The retained fraction is (feasible return − base return) / (ideal return − ideal base return). It can be negative or greater than one. A nonpositive denominator or unresolved evidence yields null. Read both increments. A modeled rejection or partial fill can reduce the numerator.
- `events.json` records each order and dated account changes by path, including settlement dates and remaining funds. Review these before drawing any conclusion from a daily series. JSON summaries use floating-point display. Computation and CSV amounts use decimals.
- `base.csv`, `feasible.csv`, `ideal_base.csv` and `ideal.csv` contain `date,nav,turnover`. `fills.csv` contains the feasible path's `date,symbol,side,quantity,price,fees,decision_date` with the sizing date as decision date. `sessions.csv` lists trading dates.
- `audit-manifest.json` binds feasible and base daily series, feasible fills and sessions by hash for a standard retrospective review. It uses zero as the diagnostic minimum increment. The rules of any upstream model and its validation remain outside this replay. The auditor only sees daily dates and can flag ambiguous round trips when sales came from opening inventory.

## Reproduce an opening gap

Copy the demo, give it a new run ID, set settled cash to 210 and the first ask to 110. The fixed two-share intent reserves 200, needs 220 at the open and fails with `cash_at_fill` and a 10 USD shortfall. Cash stays 210 throughout. The reference profit is 8 USD and the feasible increment is zero. Removing all quotes instead leaves execution unresolved and the retained fraction null.

## Paired studies

For two execution methods on the same tape, use the optional
[paired comparison](comparison.md). It preserves the four replay paths and
charges fixed costs at the close on explicitly supplied dates.
