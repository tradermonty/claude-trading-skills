---
layout: default
title: "Failed Rally Screener"
grand_parent: English
parent: Skill Guides
nav_order: 104
lang_peer: /ja/skills/failed-rally-screener/
permalink: /en/skills/failed-rally-screener/
generated: false
---

# Failed Rally Screener

Track US stocks and ETFs after a heated weekly run-up and a correction. The screener separates names still waiting for a rebound from names whose rebound has failed below the 20-day or 20-week SMA. It runs only on completed daily and weekly bars, does not size positions and never places orders. Experimental.

## Run a screen

Use Python 3.10+ and install `skills/failed-rally-screener/requirements.txt`. Pass a new or empty output directory each time.

```bash
# Historical replay from your own adjusted daily OHLC CSV
python3 skills/failed-rally-screener/scripts/screen_failed_rally.py --prices prices.csv --as-of 2026-10-02 --out runs/oct02

# Fresh scan with FMP_API_KEY set in the environment
python3 skills/failed-rally-screener/scripts/screen_failed_rally.py --fmp --out runs/latest
```

The price CSV needs `symbol,date,open,high,low,close` with optional `volume`. Use consistently split- and dividend-adjusted US regular-session bars on New York dates, at least 140 sessions per symbol and preferably 2-3 years. No price data is bundled. `--fmp` reads the dividend-adjusted daily endpoint; access and call limits depend on the FMP plan.

Without `--as-of`, the cutoff is today's New York date, or the previous day until today's scheduled close, premarket included. A market holiday has no session, so the cutoff stays on that date. The last session on or before the cutoff supplies the closing bar, so on a Friday holiday the shortened week is released that Friday. Naming today before its close is rejected. Other names that fail the data checks are listed in `excluded.csv`, but if SPY is in the universe and fails, including an unusable FMP response, the run stops. The bundled universe (45 ETFs, 30 stocks) is a fixed, retrospectively chosen example; pass `--universe` with `symbol,kind` columns (`Stock` or `ETF`) for your own list.

## Rules

| Flag (default) | Meaning |
|---|---|
| `--gain 30`, `--ext 20` | A weekly high at or above the prior 26 weekly highs is heated when it is 30% above the close 26 weeks earlier and 20% above the 20-week SMA |
| `--drop 10` | The correction needs a later weekly low at least 10% below the high |
| `--recovery 50` | A setup starts when, on a higher-low week, the weekly close crosses up through 50% of the high-low range |
| `--deep 75` | A maximum recovery of 75% or more marks `deep_retest` |
| `--window 6`, `--life 26` | Weeks a setup is watched, and the longest a high is tracked |

Thresholds are percentage points and windows are whole weeks. A daily high that reaches the anchor high cancels the setup, before any same-day SMA break. Within the window, the first daily close that moves from at or above the 20-day SMA to below it, and the first weekly close that does the same against the 20-week SMA, are recorded separately. A close that was already below its SMA does not fire.

## Read the output

| File | Contents |
|---|---|
| `summary.json`, `excluded.csv` | Cutoff, last completed week, rules, counts, input hashes, and excluded names with reasons |
| `watchlist.csv` | Heated names by stage: `deep_retest`, `rebound`, `day_fired`, `week_fired`, `both_fired`, then `correction` and `peak_watch` |
| `signals.csv` | Heated breakdown events. `signal` is the bar date and `release` the date the rule is known. `prior_deep_week` is the first Friday a deep retest was confirmed before the break |
| `status.csv`, `weekly_history.csv`, `alerts.csv` | All states and events, including non-heated controls |

A name becomes screenable on its 140th session. Earlier bars feed the indicators, but `alerts.csv`, `signals.csv` and `weekly_history.csv` start on that date, so a replay shows only what a live run could have seen. An FMP 404 excludes that name only, except SPY, which stops the run. A stage is a research label. It carries no expected return, probability of success, borrow availability or trade instruction. The thresholds were chosen from a few retrospective cases and are not validated.

[SKILL.md](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/failed-rally-screener/SKILL.md)
