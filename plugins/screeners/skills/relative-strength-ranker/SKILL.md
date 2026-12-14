---
name: relative-strength-ranker
description: Rank an explicitly defined US-stock universe by multi-period Relative Strength using actual cross-sectional percentiles and common dated, adjusted prices. Use when the user asks for RS leaders, RS上位銘柄, 対象銘柄全体をRSで順位付け, outperformers versus SPY/QQQ/IWM, a full-universe momentum ranking, or a reusable watchlist before VCP/CANSLIM analysis. Support current S&P 500, Nasdaq-100, US exchange-listed stocks, custom lists, FMP acquisition, and provider-independent saved snapshots. Keep original population ranks when applying technical filters; disclose exclusions and coverage. Do not substitute RSI or estimated IBD ratings.
---

# Relative Strength Ranker

Produce a reproducible ranking of the entire declared comparison universe, then select a useful watchlist. Respond in the user's language. Use the bundled calculator rather than mental arithmetic or model-generated scores.

## Choose defaults and proceed

Use these defaults when the request leaves them open. State them briefly; do not turn routine settings into a questionnaire.

| Setting | Default |
|---|---|
| Universe | Current S&P 500 constituents |
| Benchmark | SPY |
| Method | `weighted`: 3/6/9/12 months, weights 40/20/20/20% |
| Price basis | Split-adjusted prices, excluding dividends |
| Evaluation date | Latest completed US session available from the benchmark |
| Display | Top 20; retain the complete ranking in JSON/CSV |
| Technical filters | None until requested |

Honor an explicitly requested universe. For “米国株全体”, use the US-exchange listing preset and describe its exclusions, rather than silently substituting S&P 500. For “このリスト”, use the entire provided list. For a sector, market-cap band, or external index not covered by a preset, obtain the complete requested membership first, save its provenance, and pass an explicit list. Do not treat the first 40/100 records or a VCP/CANSLIM shortlist as a broad-market universe.

## Workflow

1. Resolve this installed skill directory and read [input-schema.md](references/input-schema.md) when preparing data or consuming output. Read [methodology.md](references/methodology.md) for rank, date, and price-basis semantics.
2. Create a fresh task output directory outside the installed skill. Use an absolute output path in commands. Keep the input snapshot and the outputs together for reproducibility.
3. Resolve the complete universe before fetching price histories. Preserve unavailable symbols in the roster. Obtain daily adjusted histories for every symbol and the benchmark. Use the same price basis and session dates. For exchange-wide runs or unusual leaders, read [data-quality.md](references/data-quality.md) and preserve security-type and price-history review evidence.
4. Run `scripts/rank_rs.py` over the entire snapshot. Inspect the exit code, `status`, `coverage`, exclusions, as-of date, and provenance before reporting results.
5. Apply requested technical/percentile filters after ranking. Preserve the original ranks and percentiles. Use `watchlist.txt` as a simple handoff to VCP, CANSLIM, or chart review; let the receiving skill apply its own setup rules.
6. Present the selected stocks and an explicit comparison scope. Explain data exclusions without calling unavailable data weak performance. For partial coverage, describe the ranking as provisional among available eligible stocks, not the complete universe's strongest stocks.

## Acquire data

### FMP API key available

Use the fetcher with the existing `FMP_API_KEY` environment variable. Never ask the user to paste a key into chat, put it in command-line arguments, or print it. The standalone path requires access to the relevant FMP endpoints; unavailable entitlements must remain explicit. The index-constituent endpoints and the `us-stocks` company screener may need a paid plan (HTTP 402/403 on a Basic key); an explicit `--symbols`/`--symbols-file` roster avoids them.

```bash
python3 scripts/fetch_fmp.py --universe sp500 --benchmark SPY --output /path/to/run/snapshot.json
python3 scripts/rank_rs.py --input /path/to/run/snapshot.json --output-dir /path/to/run --top 20
```

Use `--universe nasdaq100` or `--universe us-stocks` when requested. Use `--symbols AAPL,MSFT,NVDA` or `--symbols-file /path/to/symbols.txt` for an explicit roster. These examples are input syntax, not stock recommendations.

### Market-data connector available

Prefer an already available connector when there is no local key. Read [data-sources.md](references/data-sources.md), discover the current tool schema, and build the same snapshot. Persist full responses without truncation. The connector and standalone API key are separate access paths; do not claim one is configured merely because the other works.

Obtain current constituents using the provider's index-membership tool, or enumerate all requested exchange listings through the screener. Fetch complete EOD price history for the benchmark and every roster symbol, using bounded batches to respect tool/API constraints. Supply at least 253 matched dated prices for the weighted default. Keep retrieval failures in `fetch_errors` and retain the symbols in the intended roster. Do not publish a purported broad-market ranking from a convenience sample.

### User data / offline

Accept an existing snapshot directly. For adjusted-price CSVs, convert the supplied symbol/date/close records to the documented JSON shape without changing the values. Confirm the price basis from accompanying metadata; do not infer it merely from a column named `close`. Use the actual provided roster as a custom universe, not as all US stocks. If neither provider access nor usable data is available, explain the precise missing input and request a symbol list plus adjusted daily prices or an available data connection. Do not fabricate a current ranking.

## Run common requests

Run commands from this skill directory, or use absolute script paths. Use `--help` for the complete CLI.

```bash
# Default multi-period rank, with the full universe retained in output
python3 scripts/rank_rs.py --input /path/to/run/snapshot.json --output-dir /path/to/run --top 20

# Rank on the past 3 months only
python3 scripts/rank_rs.py --input /path/to/run/snapshot.json --output-dir /path/to/run-3m --method 3m --top 30

# Original universe percentile at least 90, above SMA200, within 15% of the 52-week highest close
python3 scripts/rank_rs.py --input /path/to/run/snapshot.json --output-dir /path/to/run-filtered --min-percentile 90 --above-sma200 --within-high-pct 15 --top 20

# Require nonnegative weighted benchmark excess as well
python3 scripts/rank_rs.py --input /path/to/run/snapshot.json --output-dir /path/to/run-positive --min-excess-pp 0
```

For a quick capability demonstration without data credentials, run `scripts/make_demo.py --output /path/to/demo/snapshot.json`, then the ranker. Label every such output **synthetic demonstration**. Do not show it as current market evidence.

## Explain the output

Lead with the benchmark, effective as-of date, price basis, and requested/ranked/excluded/displayed counts. Show a compact table with:

- Universe rank and symbol.
- Actual universe RS percentile (0–100; not an IBD official rating).
- Weighted price return (%) and weighted benchmark excess (percentage points).
- Available 3/6/12-month returns or excess figures.
- Above/below SMA200 and distance below the 52-week highest adjusted close, when available.

Summarize why a stock ranks highly using the measured periods. State that a high rank is relative to this universe: all stocks may be declining or underperforming SPY. Never turn rank alone into a buy/entry recommendation. Present VCP/CANSLIM as downstream analysis when useful.

Keep `rs_ranking.json` and `rs_ranking.csv` as the full ranking, including selected flags. Keep `rs_report.md` and `watchlist.txt` as the selected view. Check the JSON rather than guessing field names. Exit 1 with `ZERO_RESULT_REASON=no_rankable_stocks` means no roster symbol could be ranked; report the exclusions instead of a ranking. If a global input error occurs, honor the nonzero exit and `rs_error.json`; pre-existing files do not represent a successful new run.

## Preserve interpretation

- Compare all stocks over the same completed session and the same lookback endpoints. Exclude missing/stale dates and short histories; do not fill missing returns with zero or reduce weights for IPOs inside the full-history ranking.
- Distinguish price return from total return; the optional total-return path must use a verified split-and-dividend-adjusted series for both stocks and benchmark.
- Rank the intended universe before applying technical display filters. Report the universe used for percentiles, including any legitimate advance membership restrictions such as a user-selected sector.
- Treat `top` as an output size, never a data-acquisition limit. Disclose small populations and ties; one valid stock has no meaningful percentile.
- Treat current index/listing membership as current membership. Historical prices plus today's constituents are not a point-in-time universe or a survivorship-free backtest.
- Treat the default weights as a transparent research convention, not as an empirically optimized or guaranteed profitable rule. Do not describe the score as the official IBD RS Rating, RSI, a probability, or risk-adjusted alpha.

## Example user requests

- 「S&P 500全体をRSで順位付けして、上位20銘柄を見せて」
- 「米国上場株からRS上位を探して。200日線より上にいるものを表示して」
- 「この50銘柄をQQQ比で比較して、3か月・6か月・12か月の強さを見たい」
- 「RS上位10%を選んでから、VCP候補を調べて」
- “Rank my complete watchlist by relative strength against SPY; keep the original universe ranks after filtering.”
