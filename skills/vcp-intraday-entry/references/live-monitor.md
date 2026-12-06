# Optional live monitor — no delivery or orders

```sh
python3 scripts/check_vcp_intraday_entry.py --mode live --input snapshot.json \
  --planner planner.json --screener original-screener.json --state-dir local-alert-state
```

Only `ALERT_READY` is eligible for a downstream notification. Keep offline `CONFIRMED` and replay outcomes out of notification routing. A trusted feed adapter must record offset-aware `as_of` and `received_at`. The CLI uses its wall clock, rejects future or out-of-order timestamps, snapshots older than 90 seconds and signals delivered more than 90 seconds after the confirming bar close. The total time from the confirming bar close to the wall-clock decision must be no more than 90 seconds (inclusive), and the CLI re-reads the clock after evaluation so processing time counts; receipt and snapshot timing limits cannot be added together. A still-evaluable signal also expires when the next bar closes, regardless of snapshot timestamps. Poll after each bar finalizes (09:35 ET onward); do not assume the provider delivers at the boundary. An alert does not check the current ask or guarantee timely delivery. Paper logs should compare the fresh ask to the cap and track outcomes of volume rejects separately.

Live requires an approved `ACTIONABLE_PREBREAKOUT` for the exact symbol/session, an original screener export matching Planner source metadata, and plan and screen created before open after the prior close. It recalculates Planner levels from that screener's unbuffered pivot and contraction and copies only the levels and freeze time into the calculation. Order templates are not forwarded. Upstream screener reports may have naive `generated_at`; pass `--screener-timezone IANA_ZONE` only if the timezone on the producer was independently confirmed. No timezone inference. This checks consistency, not cryptographic provenance or live feed integrity.

Use the same persistent state directory for every poll. Atomic claims suppress duplicates by symbol/session/signal slot; do not split the state across workers on separate stores. The claim precedes output, so a crash or delivery failure can lose an alert rather than send it twice. Do not wire stdout directly to a broker. No scheduler, feed adapter or notification sender is included.

## Strict vs same-slot research check

1. Freeze one pivot-touch cohort and apply the same trigger-day slot and daily-OHLC reconciliation gates before comparing `--mode replay --reference-policy strict` with `--mode replay --reference-policy same_slot`. Keep the stop, price cap, execution proxy, and slippage unchanged. Do not relax missing slots between the current session open and the trigger, because they may conceal a prior stop touch.
2. Count insufficient-data decisions, newly eligible modeled entries, and entries whose first qualifying slot changed. Report the original touch denominator and the trigger-day reconciliation denominator. State whether historical reference sessions were reconciled to daily OHLC or only checked for slot completeness; the latter cannot reproduce a backtest that required both.
3. Keep `strict` mandatory in live mode. More modeled opportunities are a coverage result, not better P/L. Track volume-rejected candidates' shadow outcomes and the fraction of timely alerts with an executable quote inside the cap before evaluating a change to the live rule.
