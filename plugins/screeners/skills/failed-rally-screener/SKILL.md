---
name: failed-rally-screener
description: Screen US stocks and ETFs for a major run-up, a correction and a failed rebound on completed daily and weekly bars. Use for post-parabolic watchlists, failed-rally alerts, 反発失敗, 戻り売り候補, or historical replay from adjusted OHLC CSV or Financial Modeling Prep.
---

# Failed Rally Screener

Build a dated watchlist. Keep watch candidates and observed breakdowns separate. This scanner can operate independently of any intraday Parabolic Short screen. It does not size positions or place orders.

## Run the screen

1. Use Python 3.10+ and install the packages listed in `requirements.txt` in a local environment. Resolve paths relative to this skill's folder. Use a fresh output directory in the user's workspace.
2. Prefer a supplied daily CSV. It needs `symbol,date,open,high,low,close` with optional `volume`. Use consistently adjusted US regular-session OHLC on New York dates, at least 140 consecutive sessions per symbol, preferably 2–3 years. A custom universe has columns `symbol,kind` with kind `Stock` or `ETF`. The bundled 45 ETFs and 30 stocks are an illustrative, fixed list.
3. If the user requests a fresh scan and a local FMP key is available, use `--fmp`. The script reads `FMP_API_KEY` from the environment. Never print a key, put it in command arguments or copy it to the dashboard. If data is unavailable, explain exactly which input is needed.
4. For a historical date, pass `--as-of YYYY-MM-DD`. Omit it to use today's New York date, or the previous day until today's scheduled close, premarket included; the closing bar is the last session on or before that cutoff, so a Friday holiday still releases its shortened week. Naming today before its scheduled close is rejected. Check the calendar coverage, rejected names and dates in `summary.json` and `excluded.csv` before interpreting a result.

```bash
python -m pip install -r requirements.txt
python scripts/screen_failed_rally.py --prices /path/to/prices.csv --as-of 2026-10-02 --out /path/to/replay
python scripts/screen_failed_rally.py --fmp --out /path/to/fresh-run
```

## Interpret defaults

- Every completed W-FRI high that matches or exceeds the preceding 26 weekly highs can start a new anchor H. Tag it as heated when H is at least 30% above the close 26 weeks earlier and 20% above that week's 20-week SMA. Cancel the previous setup upon a daily high reaching H, or once 26 subsequent weeks have passed.
- Wait for a later weekly low L at least 10% below H. On a subsequent week with a higher low, the weekly close must cross up from below L + 50% × (H − L). Freeze L for this setup. A fresh qualifying cross resets the window. A maximum recovery of 75% since the low week earns `deep_retest`. Recovery is measured using highs after that week. It may be well above recovery at the latest close.
- In the next six weeks, record the first cross from at or above to below each corresponding 20-period SMA independently. An alert may precede a later deep recovery. Use nonempty `prior_deep_week` on signals to restrict them to earlier, fully confirmed deep retests. To verify, join `weekly_history.csv` with `signals.csv` on symbol and setup, require an earlier completed and released week in `deep_retest`, and use the event's own retracement.
- CLI thresholds `--gain 30 --ext 20 --drop 10 --recovery 50 --deep 75` use percentage points. `--life 26 --window 6` use whole weeks. Preserve defaults unless a variation is requested. Report every override.
- On a Friday holiday, the weekly bar is dated with the final trading session and becomes available on Friday. Use `release` for weekly signals and the corresponding Friday for weekly snapshots. Current status records only the active setup. Past alerts survive cancellation. Events and weekly states start on a name's 140th session; earlier bars only feed the indicators.

## Report

Lead with the data cutoff, last completed week, eligible/total symbols and exclusions. Use `watchlist.csv` to distinguish `deep_retest` and `rebound` from `day_fired`, `week_fired` and `both_fired`. Group earlier `peak_watch` and `correction` separately. Include setup date, maximum recovery, latest price, available rule dates and expiry. Check `signals.csv` for new heat-qualified events by release date. `status.csv`, `weekly_history.csv` and `alerts.csv` include non-heat controls.

State if there are zero qualifying names. Do not infer expected returns, a probability of success, borrow availability or a trade instruction from a stage. The example universe and parameters were selected retrospectively. A result on this list is not a market-wide scan. See `docs/ja/skills/failed-rally-screener.md` in the repository for a Japanese guide.

CLI exit codes are 0 for success, 1 for data, network or file errors, and 2 for usage errors or a missing dependency. Missing dependencies include a requirements.txt hint.
