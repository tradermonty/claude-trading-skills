# Evidence and independent review

## What motivated the rule

The prior S&P 500 historical reconstruction (2021–2025, no market gate; fixed stop, entry ceiling and 20-session time stop) compared entry methods on the same pre-open candidate cohort with historical intraday reconciliation. These are summary observations from the earlier portfolio engine, **not** a profitability test of this CLI.

| Method | Cumulative at 5 bps each way | Maximum drawdown | Closed trades |
|---|---:|---:|---:|
| Completed 5-minute price and same-slot RVOL | +25.15% | 18.70% | 456 |
| Completed 5-minute price, no RVOL gate | +13.52% | 32.27% | 693 |
| Next bar after touch (not true stop-order execution) | −0.35% | 32.14% | 606 |
| Daily close plus volume, next daily open | +2.80% | 3.07% | 25 |

At 20 bps per side, the two 5-minute close-confirmation variants were +11.38% with RVOL and −3.85% without. The daily variant had higher average realized R on a much smaller sample (+0.29R versus +0.12R for 5-minute+RVOL); lower portfolio return does not prove inferior trade quality. The historical sample excluded unmatched data: only 1,453 of 2,106 pivot-touch plans qualified. Inclusion bias, costs, comparability of exposure, and unused-period validation remain unresolved. The artifact does not contain vendor market data or credentials.

## Implementation parity check

The standalone CLI was replayed locally at 5 bps on all 1,453 pre-reconciled 2021–2025 candidate-days. First executable-slot decision and price-cap outcome agreed on 1,451 cases. Two differed: CFG (2024-10-28; one extra modeled entry) and FTNT (2025-06-30; earlier modeled entry). Both were exactly 0.60 on decimal OHLC; the legacy binary-float engine computed values just below 0.60. The CLI deliberately uses decimals to enforce inclusive 0.60. This is a rule parity check, not an independent P/L verification. The raw historical input is not included in this repository.

## Strict vs same-slot reference audit

The same 2021–2025 research cohort was replayed under both reference policies at 5 bps (see [live monitor](live-monitor.md) for the procedure). Counts are decisions, not trades or P/L.

| Measure | strict | same_slot |
|---|---:|---:|
| Pivot-touch plans in the cohort | 2,106 | 2,106 |
| Trigger-day daily OHLC reconciliation matched | 1,889 | 1,889 |
| REPLAY_ELIGIBLE | 641 | 759 |
| SKIP | 989 | 1,076 |
| DATA_INSUFFICIENT | 237 | 31 |
| INVALIDATED | 22 | 23 |

Between the two arms, 206 decisions changed, and 118 of them became newly modeled entries under `same_slot`. No entry changed its first executable slot. Caveat: the audit retained trigger-day daily OHLC reconciliation in both arms; for historical reference days it tests slot completeness only, not daily OHLC reconciliation. It is not a portfolio replay, so more modeled entries are a coverage result, not better P/L. `strict` stays mandatory in live mode.

## Review priorities

1. Verify plan timestamps and the use of earlier sessions only; test the partial bar, future row, holiday, early close, DST and same-slot reference behavior.
2. Independently verify whether a provider uses start- or end-labeled bars and distinguishes finalized data from provisional data.
3. Watch for 5-minute boundary / decimal arithmetic discrepancies with older research code. Operational alert expiry and next-completed-bar replay visibility are intentional safety boundaries, not historic portfolio assumptions.
4. Validate the manual map from the daily planner (`pivot_price`, `stop_loss_price`, `worst_entry`); never carry provider order payloads across this boundary.
5. Test the edge on independently licensed data and an untouched period; compare the same universe, stops, trading costs, trading capital and coverage. Report false positives and misses. Run in observation/paper mode before evaluating any execution integration.
