# Trade and quote features

Use timestamped trades and best quotes for the same instrument, price basis and
session. The caller resolves duplicates and trade revisions, retaining the
quote versions needed to reconstruct each print's information set.
Only observations received by the snapshot cutoff are eligible. OHLCV alone
provides no quote, aggressor or depth information.

## Quote selection

For the snapshot use the latest quote by event time at or before the cutoff.
For each trade apply the same search at the trade's event time and require
that the quote arrived by the trade's receipt time. These comparisons are
inclusive. A newer quote arriving too late cannot displace the last eligible
one. For each quote ID, use the highest revision received by that deadline.
A corrected quote may change today's spread without changing the quote seen
by a previously received print. Receipt order alone is insufficient for late
trades.

- `quote_at` and `quote_received_at` are UTC timestamps for the snapshot quote.
  For ties, report the last receipt among eligible quotes at that event time.
- `quote_status` is `missing` if none qualifies, `stale` if its event time is
  older than the permitted age, or `ambiguous` if fresh quotes tied at the
  latest timestamp disagree. Each of these leaves both spreads null.
- An `ok` quote supplies `spread_usd` (ask minus bid, USD per share) and
  `spread_bps` (10,000 times the spread divided by the quote midpoint).
  Only a real locked quote can report a zero spread.

## Trailing trade window

Include trades after cutoff minus the window through the cutoff, including
the opening print if it falls in the window. `trade_count` counts observed
prints. `trades_per_min` divides that count by elapsed window minutes,
shortened at session open. At the exact open the rate is null.
`trade_at` and `trade_received_at` identify the latest trade in the window
by event time, using the last receipt to break ties. Both are in UTC.

The `quote_midpoint` method estimates net volume in shares. A trade above
its matched midpoint adds its size, and a trade below subtracts its size.
A midpoint trade, a locked quote or a quote that fails the checks above
contributes to `unknown_volume` instead. With no classified prints
`signed_volume` is null. Equal offsetting classified trades sum to zero.
When no prints are supplied in the window, all six trade fields are null.
Consult feed coverage before comparing symbols.

For example, a 99.99 bid and 100.01 ask imply a $0.02 spread (2 bps).
Three prints of 10, 4 and 2 shares at the ask, bid and midpoint yield
+6 signed shares and 2 unknown. These are estimates. Neither the ownership
of the trades nor resting orders beyond the best quotes can be inferred.
