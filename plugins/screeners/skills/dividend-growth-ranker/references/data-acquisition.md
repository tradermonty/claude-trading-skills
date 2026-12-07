# Acquiring a G1 Snapshot

## Contents

- [Workflow](#workflow)
- [FMP field and endpoint cautions](#fmp-field-and-endpoint-cautions)
- [Historical evidence](#historical-evidence)
- [Integrity checks](#integrity-checks)

## Workflow

The bundled calculator is offline. Obtain inputs through an available market-data connector, a separately managed API client, or supplied CSV/JSON files. Normalize them into the snapshot schema before running the script. Preserve the original evidence separately so the snapshot can be reconstructed.

1. **Decision date:** establish a completed US trading-session close. During a session, use the latest completed session unless a different dated screen is requested. The calculator checks matching dates, not exchange-calendar or intraday completeness.
2. **Universe:** obtain the Dow members effective on that date, or the complete user-requested custom universe. Record the membership source and effective date. Never backfill a historical screen with today's constituents.
3. **Identity:** verify that each ticker's prices, dividends, and corporate actions describe the same security. Retain CIK/security-identity evidence in the acquisition records when available. Do not splice renamed, merged, spun-off, or reused tickers by text alone.
4. **Price:** obtain the unadjusted, as-traded close on the decision date, in USD.
5. **Dividends:** request the four completed calendar years, current-year events through the decision date, and sufficient prior history to establish a regular payment before the first window year. Preserve ex-dates, explicit regular/special labels, cash amount units, declaration/publication evidence, and source identifiers.
6. **Splits:** verify all true share splits from the start of the dividend history through the decision date if DPS is supplied as traded. Verify exclusions of vendor synthetic continuity adjustments. Normalize with the bundled engine or provide documented decision-date-basis DPS.
7. **Coverage:** resolve pagination, missing years, duplicate events, provider corrections, and unsupported symbols. Record unavailable members explicitly. Set completeness assertions only after checking the source evidence.
8. **Snapshot:** save normalized JSON with the collection timestamp, sources, and declared basis. Run the calculator and retain its canonical input hash alongside the original snapshot.

Request only the data required for the stated universe. If a provider limit prevents completing it, keep missing members as unavailable; do not replace the universe with the successfully fetched subset.

## FMP Field and Endpoint Cautions

When an FMP connector exposes these capabilities, use the advertised interface and schema:

- Company dividend history: `dividends-company` in the calendar connector, corresponding to the stable dividends API.
- Corporate split history: `splits-company` in the calendar connector.
- Unadjusted EOD price: `historical-price-eod-non-split-adjusted` in the chart connector.

Connector names and available enum values can change. Inspect the actual callable schema. In particular, a tool description that mentions index constituents does not prove that the callable endpoint enum exposes them. Use a supported constituent source or a documented membership file.

FMP's price guide shows that the **non-split-adjusted endpoint uses an `adjClose` field despite returning as-traded prices**. Do not infer adjustment basis from the field's name. Verify endpoint semantics, response provenance, and representative split dates, then copy the correct close into normalized `price.close`.

FMP's dividend documentation identifies `date` as the ex-dividend date. Do not substitute payment dates or declaration dates for it. Preserve a separate availability/publication field when it is supported by evidence.

Do not assume that an arbitrary provider's `dividend` versus `adjDividend` field establishes a verified historical share basis. Check provider documentation and issuer split records. If the unit convention cannot be established, mark the member unavailable instead of mixing raw dividends with adjusted prices.

Primary documentation:

- [FMP historical price API guide](https://site.financialmodelingprep.com/how-to/fmp-historical-price-apis-from-light-charts-to-dividendadjusted-analysis)
- [FMP company dividend API](https://site.financialmodelingprep.com/developer/docs/stable/dividends-company)
- [FMP developer documentation](https://site.financialmodelingprep.com/developer/docs)

Do not claim a paid plan is sufficient from a stale pricing table. Confirm the required endpoint access in the actual environment. The offline engine itself has no API key, paid-plan, HTTP, or broker dependency.

## Historical Evidence

Separate three dates:

- **Ex-date:** the distribution event date used to group annual regular DPS and test payment recency.
- **Availability date:** when the supplied information was public, if supported by source evidence.
- **Collection timestamp:** when this snapshot's evidence was retrieved.

A historical event retrieved today is not automatically an original historical data vintage. Its vendor value may contain later corrections. Preserve known availability dates and original source references, but do not invent a vintage guarantee.

The engine ignores future ex-dates and future supplied availability dates. When publication dates are missing, it uses already occurred ex-dates and emits a disclosure. It always reports `fully_vintage_point_in_time: false`; this prevents a selection replay from being presented as an independently verified archive of every historical record version.

The G1 selector does not consume financial statements. Do not add current FCF or payout data to a historical G1 decision. A separate G2-style financial-quality study needs filing dates, accession identities, historical revisions, and a defined filing cutoff.

## Integrity Checks

Confirm these specific properties before marking the snapshot complete:

- All expected universe members are present once, including unavailable records.
- Price and dividend amounts use USD and compatible share units.
- Current and historical tickers refer to the intended securities.
- Every completed window year is covered, and a genuine regular payment predates the first year.
- Provider row limits did not truncate early history or recent payments.
- Explicit specials remain labeled; large ordinary payments are not discarded by guesswork.
- True split factors exclude spin-off price adjustments and future effective splits.
- Conflicting duplicate events are resolved with sources, not silently overwritten.

Keep the acquisition evidence with the resulting snapshot. The script can validate the declared contract and arithmetic; it cannot prove that a source's completeness assertion or historical constituent list is correct without that evidence.
