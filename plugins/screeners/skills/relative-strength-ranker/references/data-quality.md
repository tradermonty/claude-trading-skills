# Data-quality review for broad-universe runs

Use this reference when ranking exchange-wide populations or when an extreme score could be a security-identity or price-history problem. These are acquisition and review procedures; the calculator does not automatically correct provider data or classify every security.

## Separate the roster, retrieval, and ranking populations

Record three counts independently: the intended roster, symbols whose data were retrieved, and symbols with enough valid aligned prices to enter the ranking. A successful request may return a short IPO history, a stale last date, or missing sessions. Keep these names in the roster and disclose their exclusion. Do not replace unavailable stocks with weak scores or call a partial-price ranking the complete market's top stocks.

For a full-market connector run, persist bounded batches to task files and maintain an attempted-symbol manifest. Use modest concurrency, reduce it after rate limits, and retry only failed symbols after a short backoff. Preserve the original failures and the successful recovery records. This is an agent workflow: the standalone fetcher has bounded retries but no checkpoint/resume or cache CLI.

## Verify security identity

The US preset means active NYSE/NASDAQ/AMEX listings that FMP flags as non-ETF and non-fund. It includes foreign-company ADRs and share classes. It excludes OTC and is not an independently audited common-stock-only universe. Preferred stock, warrants, rights, debt-like listings, and SPAC units can remain.

Review the security name and stable identifiers before treating an unusual leader as an ordinary stock. An issuer's company name may omit the security type. A terminal letter alone is insufficient evidence: many ordinary-stock tickers end in W, R, or U.

Avoid naive name rules. American Depositary Share descriptions may say “right to receive” without being a rights instrument; a bank can have “Preferred” in its issuer name while issuing ordinary common stock. Ordinary LP units are also different from SPAC units. Label confirmed types explicitly and document unresolved classifications.

If producing an optional common-equity view, preserve the broad ranking and declare exactly which security types were removed. Select the reference list from the entire ranked population, not only from the broad top 200. Retain the original population ranks and percentiles, or explicitly recompute them under a separately named universe. Do not mix the two meanings.

## Review extreme histories

Large gains can be real. A low price, small capitalization, thin volume, or one-day jump is a review flag rather than automatic proof of bad data. Inspect the dated series around discontinuities and confirm splits, symbol changes, mergers, and security-class mappings from provider or issuer evidence.

When possible, compare an old anchor and the final close with an independent market-data source using the same security and adjustment basis. Raw and split-adjusted prices can legitimately differ; verify corporate actions before concluding a mismatch. Do not invent a split factor, rescale a history, or replace a price solely to make the chart look plausible.

If a history cannot be reconciled, keep the symbol in `universe.symbols`, omit its untrusted series from the calculator's `prices`, and add a sanitized validation explanation to `fetch_errors` and `provenance`. Keep the original series in a separate audit file or an explicitly labeled extra snapshot field, such as `quarantined_prices`. The calculator will report it as `missing_price_history`; the accompanying review should explain that it was withheld after a quality check rather than silently lost. Unknown extra snapshot fields are not used to calculate returns.

## Report limits precisely

State the data provider, retrieval time, price basis, actual as-of session, membership date, requested/ranked/excluded counts, and the reasons for exclusions. Explain that current membership with historical prices is a current screen, not a survivorship-free backtest. Keep real market-data runs outside the distributed skill; use `make_demo.py` for the public offline example.
