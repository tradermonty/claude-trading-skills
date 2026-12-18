---
layout: default
title: After-close market review
grand_parent: English
parent: Playbooks
nav_order: 22
lang_peer: /ja/playbooks/after-close/
permalink: /en/playbooks/after-close/
---

# What changed at the US close?

Compare two completed sessions. Keep the index follow-through days (FTDs) and ETF distribution days (DDs) on separate lines in a [local note](https://github.com/tradermonty/claude-trading-skills/blob/main/examples/after-close/note.md). Carry unresolved questions into the next morning's human review. The existing `market-regime-daily` morning workflow still works without paid data.

## Choose your inputs

- **Saved reports** — Keep each session's two JSON reports and the dated daily bars used to generate them. Reviewing them and running the [fictional examples](https://github.com/tradermonty/claude-trading-skills/tree/main/examples/after-close) needs no network or API key. The optional comparison script uses the repository Python environment with `pandas-market-calendars==5.2.2` and New York timezone data.
- **Fresh reports** — Run [FTD Detector]({{ '/en/skills/ftd-detector/' | relative_url }}) and [IBD Distribution Day Monitor]({{ '/en/skills/ibd-distribution-day-monitor/' | relative_url }}) separately. Live requests require `FMP_API_KEY` and access to the requested history and quotes. FTD Detector can also use a prepared local snapshot with `--input-dir`. Keep the same symbols and settings across both sessions.

## Verify the dates before comparing

1. Convert the review instant to `America/New_York`. Use the XNYS calendar to find the latest session whose scheduled close has passed, then its immediate predecessor. Skip holidays and weekends. Before an early close, the preceding session is still the latest completed one. Stop if the calendar cannot be verified.
2. For **each session**, copy the example JSON structure into a local file. These are manual extracts. Do not pass raw detector reports to the script. Enter the two verified report cutoffs and each symbol's last actual daily bar date as `YYYY-MM-DD`. Set `final` to true only after confirming the provider has finalized prices and volume for that bar. A file timestamp, `generated_at` or a retrieval-day `data_provenance.as_of` cannot prove this.
3. If a cutoff is unknown or the report mixes sessions, enter `null` for that report's date. Mark provisional bars with `"final": false`. For errors, data gaps, unavailable volume comparisons or missing history, use `{"unavailable":"missing"}` for the affected symbol. Preserve verified readings separately. An unknown change gives no evidence of a clean market.

| Evidence | Fields to copy or check |
|---|---|
| Index report | Check `metadata.instruments` for `sp500` (^GSPC) and `nasdaq` (^IXIC). A QQQ proxy cannot fill the ^IXIC row. Verify `ftd_session` against both histories or the snapshot's `metadata.data_source.latest_bar_date`. Check `market_state.session_mismatch` and `data_gap`. |
| Each index | Copy `state`. For confirmed or invalidated FTDs copy `ftd.ftd_date` and the `warning_date` and `invalidation_date` from `ftd_lifecycle`. Use null dates only for known false flags. |
| ETF report | Take `dd_session` from `market_distribution_state.as_of`. Match QQQ and SPY in `market_distribution_state.index_results` by symbol. Check each `today.date` against `audit.session_dates` and the underlying bars. Check `audit.symbols_unavailable` for plan restrictions. |
| Each ETF | Copy dates from `active_distribution_days` into `active`. Map each `removed_distribution_days` date to its `status` in `removed`. Use empty collections only for verified empty lists. |

## Walk through two closes

Run from the repository root. At 13:30 ET on Friday, November 27, 2026, the 13:00 early close has passed. Thursday was a holiday, so the comparison starts on Wednesday, November 25.

```bash
python3 scripts/review_market_close.py --as-of 2026-11-27T13:30:00-05:00 examples/after-close/previous.json examples/after-close/current.json
```

| Symbol | November 25 | November 27 | What changed |
|---|---|---|---|
| ^GSPC | FTD_CONFIRMED | FTD_CONFIRMED | First close below the November 20 FTD low. A warning only. |
| ^IXIC | FTD_WINDOW | FTD_CONFIRMED | New confirmation dated November 27. |
| QQQ | 2 active DDs | 1 | November 18 invalidated. November 23 remains. |
| SPY | 1 active DD | 1 | October 21 expired. November 27 added. |

Record optional levels with the symbol, source date, value and exact comparison. In the note, ^GSPC closed at 6,140 below the November 20 FTD low of 6,150. Its intraday low of 6,110 held above the November 13 rally low of 6,010. Only a strict break below the frozen rally low fails that price test. For `RALLY_FAILED`, check `rally_attempt.end_reason` for a timeout. Record `FTD_INVALIDATED` with its failure date. `UPTREND_RESUMED` alone adds no FTD.

Compare DD dates even if the count holds. Keep the monitor's removal reasons and full-session volume reference on shortened sessions and the following session. Investigate unexplained removals or backfills before accepting the comparison.

## Try incomplete evidence

```bash
python3 scripts/review_market_close.py --as-of 2026-11-27T13:30:00-05:00 examples/after-close/previous.json examples/after-close/incomplete.json
```

The result is **INCOMPLETE**. SPY still shows the replacement. ^GSPC has a current bar, but ^IXIC ends on November 25 and the FTD cutoff is unverified. QQQ has `{"unavailable":"plan_gated"}`. Carry the following into the next session, Monday, November 30.

- [ ] Refresh ^IXIC and verify both index dates before using the new FTD report.
- [ ] Check QQQ access and refresh its DD history. Keep the prior count as historical evidence only.
- [ ] Recheck final bars for revisions. Replace the note for November 27 when corrected. Keep one entry per symbol, event type and event date.

The script prints a replacement note and writes nothing. Repeating the same inputs gives the same comparison. Read the heading and checklist even on successful exit. **COMPLETE** describes the supplied evidence, without assessing market risk.

**Optional local reminder** — Weekdays at 17:15 `America/New_York`, skip non-session dates and check that the close has passed and all bars are final. If data are pending, defer the affected comparisons and revisit at 08:30 in the same zone on the next session. This recipe enables no jobs, sends no notifications and takes no broker actions.
