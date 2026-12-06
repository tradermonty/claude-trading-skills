# Input contract

One JSON object per run. The following fragment is deliberately incomplete; the repository's synthetic example `examples/vcp-intraday-entry/confirmed.json` is a full snapshot (not a market signal).

```json
{
  "schema_version": "1.0",
  "symbol": "TEST",
  "session": "2025-11-28",
  "source": "Example feed; regular session; consistent adjustment basis",
  "frozen_at": "2025-11-26T16:00:00-05:00",
  "as_of": "2025-11-28T09:35:00-05:00",
  "pivot": 100,
  "stop": 96,
  "max_entry": 102,
  "bars": [{"start": "2025-11-28T09:30:00-05:00", "open": 99, "high": 101, "low": 99, "close": 100.5, "volume": 150}]
}
```

- `session` is the exchange date, not the UTC date of a run. `frozen_at`, `as_of` and bar `start` require ISO 8601 offsets or `Z`. The engine converts to UTC and uses the XNYS schedule, including holidays, DST and early closes. Start-labeled bars only; a provider's end-labeled bar must be normalized first. Never append a fixed `-05:00` to naive summer timestamps.
- Supply completed/finalized 5-minute OHLCV, aggregating exactly one symbol and one price/share basis. Strip provisional rows at the adapter. The script enforces the elapsed time implied by `start + 5m`, but cannot independently verify feed latency, corrections, auction treatment, as-of timestamps, or adjustment basis. Do not include split-discontinuous or mixed-feed data without upstream reconciliation.
- Provide every regular slot from session open to the decision, plus all regular slots from the most recent 20 **full** sessions. Half sessions are not included in the RVOL denominator. Do not substitute a more distant complete day for a missing recent session. Missing slots before the signal fail closed; identical duplicates collapse; conflicting duplicates are invalid. Pre/postmarket rows and rows beyond the as-of cutoff are not used. The source label is descriptive, not certified provenance.
- All prices and volumes are numbers. Prices are positive; volume is nonnegative, without synthetic missing-volume fills. A zero-volume median does not pass. Structural risk is tested from the cap (`(max_entry − stop) ÷ max_entry ≤ 8%`); this is not an account risk percentage.
- Opening gap: the first bar compares its open with the pivot, so an open already above pivot is not itself a cross. A later recross from a completed close at/below can qualify. The signal bar needs a nonzero range and `close_loc ≥ 0.60`. No confirmation on a mere touch. Stop-touch precedence is conservative because intrabar order is unknown.
- `signal` mode does not inspect the next bar for an executable price. It expires at the end of the immediately following regular bar; duplicate alerts across polling runs and data delivery delays are the caller's responsibility. `replay` mode waits until the next bar is complete and computes `next_open × (1 + slippage_bps / 10000)` with a default of 5 bps. A next open at/below the pivot or a modeled price above the cap is a skip. The final regular bar has no next bar and cannot generate an entry.
- This package deliberately does not pull data, authenticate, schedule alerts, reconcile vendor daily OHLC automatically, or simulate fills/stops after entry. For full-session historical research, perform daily/intraday reconciliation as a separate, disclosed eligibility gate. Do not require the future session close for a live signal.
