# Follow-up studies

Keep the original observations and both digests from `judgment_study.evaluate`.
Prepare a separate input for each analyzer. None accepts this report directly.

## Execution feasibility

Use selected `arms[policy].rows`, including failed attempts, to identify orders
for `execution-feasibility-analyzer`. Keep `symbol` and use `decision_at` as
the earliest `signal_at`. Recover frozen buy and sell intents,
sizing evidence, whole-share quantities, submission times, funding estimates
and reference prices from independent records. This replay sizes at the fill.
Copying realized shares into an earlier order would leak future prices.

Build an `execution_replay/1.0` document with the USD account, priorities,
costs, delays, anchor session, marks and settlement calendar. Add `bid_size` and
`ask_size` to the original quotes. Use null for unknown size. The target uses
whole seconds and different fill rules. It cannot reproduce the demo's
250 ms delay exactly.

## Rebound episodes

For `rebound-episode-analyzer`, supply `rebound_study/1.0` with uninterrupted
daily closes for one symbol, including history to establish the peak. Freeze
a drawdown rule or a rule that maps signals known by each close to a
boolean flag per session. True flags require a close below the running peak.
Supply the recovery, tranche, cost, matching and exit assumptions. The analyzer
rebuilds episodes and enters at least one session later. Intraday
`episode_id` values and fills cannot establish daily recoveries.

## Strategy ablation

In `strategy-ablation-analyzer`, a single component can switch from `features`
to `ai` if all other assumptions match. Generate trial IDs from a separate
`ablation_plan/1.0` with an anchor and at least four return dates.
Use that plan's `plan_sha256`, trial IDs and ordered components in
`ablation_results/1.0`. Supply unique run IDs and aligned comparator and
cash series.

For each arm's `daily` series, including idle sessions, form
`[session_id, net / start_equity, exposure_pct / 100, turnover]`.
Sum `shares * (entry_price + exit_price)` across that session's filled
`rows[].execution` records and divide by starting equity for turnover.
Check that exposure uses the same time weighting and lies in `[0, 1]`.
Withhold runs with incomplete evidence. In `judgment_demo.example()`, the
AI timeout leaves `evidence_complete` false even though the account closes.
Never drop that date or treat an unavailable judgment as a zero return.
