# Does a newly confirmed follow-through day hold?

This offline replay compares new confirmations with earlier rallies on the same
rally day and with all usable closes. The [example tables](summary.md) use
**fictional prices and volumes** on 1,003 exchange sessions. They illustrate
how observations enter each denominator. They provide no evidence about
historical market performance or the predictive power of the score.

## Reproduce the example

From the repository root, use Bash and Python 3.12 with the locked
`market-calendar` dependencies installed (for example, `uv sync --locked
--extra market-calendar` and `source .venv/bin/activate`). Leave the detector's
`FTD_*` overrides unset. The replay needs no data service or credentials.

```bash
work=$(mktemp -d)
python examples/ftd-event-study/generate_demo.py "$work/bars"
options=(
  --sp500 "$work/bars/sp500.csv" --nasdaq "$work/bars/nasdaq.csv"
  --first 2022-01-03 --through 2025-12-31 --holdout 2025-01-02
  --source fictional --price-basis raw --manifest "$work/study.json"
)
python -m scripts.ftd_study freeze "${options[@]}"
cmp "$work/study.json" examples/ftd-event-study/study.json
python -m scripts.ftd_study run "${options[@]}" --output-dir "$work/report"
cmp "$work/report/summary.md" examples/ftd-event-study/summary.md
```

The [manifest](study.json) pins the detector from revision
`3920d5178b8a69cfb3f329306a6660acbf6ddd89` by file content, along with the
study code, input bytes, exchange calendar, parameters, split and horizons.
A changed detector or study requires a new freeze. Use a fresh output directory.
The generated `results.json` includes the manifest, exclusions, state counts,
event dates, matched dates, separate scores and per-metric interval status.

## What made it into the example?

Each series has 499 warm-up sessions and 254 usable development closes through
2024-12-31. The holdout starts on 2025-01-02 and has 250 usable closes through
2025-12-31. The final column counts pairs where both sides have 20 more sessions
in the same split. One pair per instrument is right-censored in the holdout.

| Series | Split | First / last new FTD | New FTDs | Eligible control days | Matches | Complete at 20 |
|---|---|---|---:|---:|---:|---:|
| ^GSPC | Development | 2024-01-29 / 2024-11-22 | 6 | 40 | 5 | 5 |
| ^GSPC | Holdout | 2025-01-13 / 2025-12-26 | 7 | 49 | 5 | 4 |
| ^IXIC | Development | 2024-01-31 / 2024-11-26 | 6 | 38 | 6 | 6 |
| ^IXIC | Holdout | 2025-01-15 / 2025-12-30 | 7 | 51 | 6 | 5 |

All four event samples are too small for an interval. The fictional ^GSPC
confirmation on 2025-01-13 had a score of 85. Its 2025-01-21 reassessment
scored 59. The latter reading only contributes outcomes after January 21.

## Supply local bars

- Provide one UTF-8 CSV each for `^GSPC` and `^IXIC`, with the exact header
  `date,open,high,low,close,volume`. To substitute a QQQ series, set
  `--nasdaq-symbol QQQ` in both commands. Keep proxy results separate.
- Use unique, ascending XNYS dates in `YYYY-MM-DD` format within the inclusive
  bounds. Use final New York session bars, including scheduled early closes,
  with finite positive OHLCV and open and close within the daily range.
  Omit a missing row. Never forward-fill. A missing or misaligned bar on
  either leg excludes both readings until a complete 500-session window returns.
- Declare `--price-basis raw` or `split-adjusted` consistently across the
  series and document volume adjustments. Use `--source archived` for bars as
  available at each close or `revised` for backfilled history. Save the vendor,
  retrieval time and revision policy with the files. Hashes detect changes but
  cannot establish when the data was available.
- Select the split before examining outcomes. Include at least 500 sessions
  before the first holdout close. Prior bars can warm up the holdout detector.
  Development outcomes stop at the boundary and matching restarts there.

## How to read the tables

1. At each close, rerun the production detector and post-FTD monitor on the
   trailing window through that session. Count a new `FTD_CONFIRMED` only
   when its confirmation date equals that close. Persistent confirmations and
   `UPTREND_RESUMED` do not increment the count. Attribute the combined score
   only to its selected instrument. A null score means no attributable reading.
2. For each event, take the most recent unused earlier `FTD_WINDOW` close on
   the same rally day within that instrument and split. A control may later
   confirm. Unmatched events remain in the full event sample. A missing
   forward bar or a truncated window removes both sides of a pair without
   rematching. The unconditional comparison uses all usable decision closes.
3. Measure 5, 20 and 60 sessions from the decision close. Report mean price
   return, fraction positive and mean worst close-to-running-peak drawdown
   including the starting close. A breach requires an intraday low strictly
   below the frozen rally low. A touch holds. A warning requires a close below
   the FTD low through the first breach, inclusive. Price returns and drawdowns
   continue through the horizon even after a breach.
4. Freeze a separate reading five sessions later for the same still-active
   confirmation with an attributable score. Measure only from that later close.
   This survivor sample excludes early failures and changes in score source.
5. Approximate 95% intervals for individual means use Bartlett HAC with lags
   through H − 1 on the original session grid. Fewer than 10 cases or five
   non-overlapping windows yields `insufficient_sample`. Zero variation also
   suppresses the interval. Normal intervals can extend beyond percentage
   bounds. These are descriptive group estimates. Matching on stage alone
   leaves differences in market regime and supplies no causal comparison,
   paired significance test or calibrated probability.
