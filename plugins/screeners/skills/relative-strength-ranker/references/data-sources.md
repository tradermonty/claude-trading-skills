# Data sources

Use `input-schema.md` for the normalized snapshot. The standalone fetcher saves normalized data and provenance, not a raw-response archive. When a connector or external acquisition workflow retains original responses, keep them with task artifacts outside the installed skill. Read `data-quality.md` for full-universe recovery and source-review procedures.

## Standalone FMP

Run `scripts/fetch_fmp.py --help` for options. Read `FMP_API_KEY` from the environment only. The path requires a configured key, HTTPS access and entitlement to the requested endpoints.

Use current constituent endpoints for S&P 500 and Nasdaq-100. The US-listed preset enumerates active NYSE/NASDAQ/AMEX non-ETF/non-fund listings, including ADRs/share classes represented by the provider. Do not describe it as verified common-stock-only or US-domiciled stocks. Preserve the provider's selection notes, enumeration evidence and completeness flag. Do not preselect by performance or technical criteria.

Use `/stable/historical-price-eod/full` for split-adjusted prices. FMP's FAQ states that `close` is split-adjusted and `adjClose` includes split and dividend adjustments. Use the dividend-adjusted endpoint and its `adjClose` field for total-return mode; never silently fall back to price-only `close`.

## Connected FMP tools

Discover current tool schemas. In the ChatGPT FMP integration available during creation:

- `indexes`, endpoint `sp-500`, returns current S&P 500 constituents. Endpoint `nasdaq` provides the Nasdaq constituent preset; verify that it corresponds to the requested Nasdaq-100 universe.
- `search`, endpoint `search-company-screener`, supports exchange, active status, ETF/fund flags, page/limit and share-class options. Iterate to exhaustion; check repeated pages. A full page at a limit does not establish completeness. Mark `universe.complete=false` if enumeration cannot be established.
- `chart`, endpoint `historical-price-eod-full`, accepts `symbol`, `from_date`, `to_date`. The total-return alternative is `historical-price-eod-dividend-adjusted`. Do not use the non-split-adjusted endpoint.

Request roughly 18 months of daily history and validate the actual 253-session requirement. Persist full responses programmatically, not just the visible preview. Populate `prices[symbol]` with dated closes, keep every intended symbol, and save sanitized retrieval failures. A successful tool status alone does not establish complete data.

Use the latest completed benchmark session. Exclude today's provisional daily bar before US Eastern 17:00. Check freshness against the requested date and exchange calendar if needed. Tool access and a standalone API key are separate; one does not configure the other.

## Other providers and user CSVs

Establish adjustment basis, daily calendar, membership and coverage before normalizing another provider's data. Do not mix dividend-adjusted stocks with a price-only benchmark. A column named `close` does not prove split adjustment. Preserve dates/values and never forward-fill price gaps.

## Official sources

- EOD prices: https://site.financialmodelingprep.com/developer/docs/stable/historical-price-eod-full
- Adjustment FAQ: https://site.financialmodelingprep.com/faqs?code=chart
- S&P 500 membership: https://site.financialmodelingprep.com/developer/docs/stable/sp-500
- Nasdaq membership: https://site.financialmodelingprep.com/developer/docs/stable/nasdaq
- Screener: https://site.financialmodelingprep.com/developer/docs/stable/search-company-screener

Check current official documentation when a schema changes. Save endpoint identifiers without credentials.
