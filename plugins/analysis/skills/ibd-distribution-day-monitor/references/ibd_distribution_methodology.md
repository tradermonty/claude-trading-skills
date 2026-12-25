# IBD Distribution Day Methodology

## Origin
Investor's Business Daily (IBD) and William O'Neil's CAN SLIM framework popularized the concept that institutional selling can be tracked by counting *Distribution Days* on major indexes. A cluster of distribution days is interpreted as a sign that institutions are unloading positions, often preceding a market correction.

## Detection Rule
A Distribution Day is detected when both conditions hold for the daily bar of an index or large ETF proxy (e.g. QQQ, SPY):

1. **Decline:** Today's close is at least 0.2% below yesterday's close (this skill uses `pct_change <= -0.002`).
2. **Higher Volume:** Today's volume is greater than the reference session's volume. Normally the reference is yesterday. On an early-close (half-day) session and the session after it, the reference is the most recent full-length session, resolved with the vendored `scripts/_market_calendar.py` XNYS calendar. The affected record carries `volume_reference: "previous_full_session"` and `volume_reference_date`.

A small *epsilon* is applied at the boundary so that floating-point noise around 0.2% does not cause flaky detection.

## Stalling days (optional)
Optional stalling days (off by default; the definition varies by source). CLI flags `--stalling-dd on|off`, `--stalling-max-gain-pct 0..1.0` (default 0.4) and `--stalling-require-lower-half on|off` (default on) fall back to the environment variables `FTD_STALLING_DD`, `FTD_STALLING_MAX_GAIN_PCT` and `FTD_STALLING_REQUIRE_LOWER_HALF`. When on, a day that is not a normal DD, changes by more than -0.2% and at most the max gain, has volume strictly above the previous session and (by default) closes in the lower half of a valid range is counted as a DD with `kind: "stalling"` (normal ones are `distribution`; the field is emitted only when stalling days are enabled). Stalling days expire like normal DDs. With the options off the output is unchanged.

## Removal Rules
A Distribution Day is removed from the active count when either:

- **Expiration:** More than `expiration_sessions` (default 25) trading sessions have elapsed since the Distribution Day occurred.
- **Invalidation:** The index has gained `invalidation_gain_pct` (default 5%) from the Distribution Day close.

This skill records the **first chronological post-DD session** to cross the invalidation threshold so that the audit trail shows exactly when invalidation happened and how many sessions after the DD.

## Invalidation Boundary Choices

The 5% invalidation rule uses `invalidation_price_source` ("high" or "close"):

- `high` (default, more conservative): the post-DD intraday high crossing 5% is enough to invalidate.
- `close`: only post-DD closing prices count.

The Distribution Day's own intraday high is **never** used to invalidate it (`invalidation_session_scope: after_distribution_day_only`). IBD's rule is "5% gain from the Distribution Day close", so DD-day high vs DD close cannot represent post-DD strength.

If the 5% threshold is reached **after** the expiration window (more than 25 sessions later), the record is treated as `expired`, not `invalidated`. The implementation enforces this by limiting the invalidation scan to the expiration window.

## Counting Buckets

`d5_count`, `d15_count`, and `d25_count` count active records satisfying `age_sessions <= N`. Note this includes age 0..N inclusive (N+1 sessions). Reports phrase this as "within N elapsed sessions" rather than "直近 N 取引日" because the latter usually means age 0..N-1.

The d25 bucket and the 25-session expiration are aligned: a record at exactly age=25 is still active and still counted in d25. A record at age=26 is expired and excluded from d25.

## Base rate and interpretation

[Issue #676](https://github.com/tradermonty/claude-trading-skills/issues/676) reports a historical replay from January 3, 2000 through November 6, 2026. At the studied revision (`a1d65fd`), the decline and higher-volume rule fired on 19.8% of sessions for `^GSPC` and 20.5% for `^IXIC`. At roughly one in five sessions, a 26-session window yields about **5.2 raw detections** on average. The active count can be lower after invalidations.

Six is close to that raw average. Other triggers, including d15 and the moving-average filter, also contributed to SEVERE, which occurred on 42% and 39% of sessions respectively. Treat SEVERE as a reason to review the distribution pattern. Its frequency in those index histories does not establish a probability of a correction. The replay used past index data and an earlier rule implementation. SPY and QQQ have their own volume, and the current detector also adjusts its volume reference around early closes.

## Trailing d25 percentile

For each symbol, `market_distribution_state.index_results[].d25_percentile` compares today's active d25 with the **50 previous sessions**, excluding today. Each prior observation includes DDs still active at its own close. A later invalidation or expiry cannot erase an earlier observation. The JSON includes `value` (0 to 100), `sample_size`, `first_date`, `last_date` and `tie_method` (`midrank`).

For example, if 20 counts are lower and 10 tie, the percentile is `100 × (20 + 10 / 2) / 50 = 50`. All ties also give 50. Adjacent windows overlap. This short comparison describes how unusual the current count is for this symbol and does not estimate future losses.

The oldest comparison needs its own 26 sessions and a preceding close and volume reference. This requires at least 77 consecutive XNYS bars through the evaluation date, sometimes more around an early close. The monitor reuses loaded data after `--as-of` slicing. If the required history or inputs are incomplete, JSON reports `null` and Markdown marks the comparison unavailable. This leaves the classification and exposure rules unchanged.

## Cluster Interpretation

These fixed thresholds classify the active counts independently of the percentile.

| Risk | Trigger |
|------|---------|
| NORMAL | `d25 <= 2` |
| CAUTION | `d25 >= 3` |
| HIGH | `d25 >= 5` OR `d15 >= 3` OR `d5 >= 2` |
| SEVERE | `d25 >= 6` OR `d15 >= 4` OR (`market_below_21ema_or_50ma` AND `d25 >= 5`) |

The MA filter (`market_below_21ema_or_50ma`) only escalates to SEVERE when the latest close is at or below both the 21EMA and the 50SMA and d25 reaches its MA threshold. If either MA cannot be computed, this escalation path is unavailable.

## TQQQ Considerations
The [exposure policy](tqqq_exposure_policy.md) reduces the suggested TQQQ allocation more than QQQ at the same elevated risk level. The index replay does not validate this mapping for either ETF.

## What This Skill Does NOT Do
- It does not declare a market top. Tops are confirmed by additional signals (broken 50DMA on the major index, leadership breakdown, etc.).
- It does not produce buy signals. Use `ftd-detector` (Follow-Through Day) for the offensive counterpart.
- It does not act on intraday volume. Stalling days (volume up, price flat) are intentionally out of scope for v1.
- It does not execute trades.

## References
- William J. O'Neil, *How to Make Money in Stocks*, McGraw-Hill (multiple editions).
- IBD Big Picture columns: distribution day counts and cluster interpretations.
