---
name: earnings-calendar
description: Build a calendar of upcoming earnings reports for US-listed companies with a market cap of at least $2B, grouped by date and by before-open or after-close timing, using the Financial Modeling Prep (FMP) connector. Use when the user asks which companies report earnings this week or next week, wants an earnings calendar, or plans around upcoming earnings.
---

# Earnings Calendar

Produce a table of upcoming earnings reports for US-listed companies with a market cap of at least $2B. Get all data from the FMP connector. Do not ask for an API key and do not run scripts.

## Requirements

The FMP connector (Financial Modeling Prep) must be connected. If its tools are not available, tell the user to connect Financial Modeling Prep from the connector or app directory and sign in with an FMP account, then stop.

## Workflow

### 1. Set the date range

Use today's date from the conversation context. The default range is the next 7 calendar days, starting tomorrow. If the user names a week or dates, use those. Write dates as YYYY-MM-DD. Keep the range at 14 days or less.

### 2. Get the earnings calendar

Call the FMP calendar tool with endpoint `earnings-calendar`, `from_date`, `to_date` and `includeReportTimes` set to `true`.

Each row has `symbol`, `date`, `time`, `epsEstimated`, `revenueEstimated`, `fiscalPeriod`, `fiscalYear` and `confirmed`. `time` is `bmo` (before market open), `amc` (after market close) or null.

The response includes non-US listings. Drop every symbol that contains a dot, such as `BB.TO` or `0EV1.L`.

### 3. Filter by market cap

Call the FMP company tool with endpoint `batch-market-cap` and `symbols` set to the remaining symbols, in batches of up to 100. Keep only companies with `marketCap` of at least 2,000,000,000. If a symbol returns no market cap, drop it.

### 4. Add company details

For each remaining symbol, call the FMP company tool with endpoint `profile-symbol`. Take the company name, sector and exchange. Keep only companies whose exchange is NYSE, NASDAQ or AMEX. This drops OTC listings of foreign companies.

If more than 60 companies remain, get profiles for the 60 largest by market cap and exclude the rest from verified counts. Say in the report that the list was shortened.

### 5. Organize

- Group by date, then by timing: before open (`bmo`), after close (`amc`), time not announced (null).
- Within each group, sort by market cap, largest first.
- Show market cap as $X.XT, $XXXB or $X.XB.
- Show EPS and revenue estimates when present, otherwise "—".
- Mark rows where `confirmed` is false as "unconfirmed".

### 6. Write the report

```
# Earnings Calendar: <start date> to <end date>

Generated <today>. Source: Financial Modeling Prep. US-listed companies with a market cap of at least $2B.

## Summary
- Companies reporting: N (mega-cap ≥ $200B: a, large-cap $10B–$200B: b, mid-cap $2B–$10B: c)
- Busiest day: <weekday, date> (n companies)
- Largest reports: <up to 5 companies with date and timing>

## <Weekday, Month D>
### Before market open
| Company | Symbol | Market cap | Sector | EPS est. | Revenue est. |
### After market close
| ... |
### Time not announced
| ... |
```

Include every day in the range. For a day with no qualifying reports, write "No qualifying reports." Leave out a timing section that has no rows.

### 7. Check before replying

- Every date is inside the range.
- Every listed company has a market cap of at least $2B and a US exchange.
- Rows are sorted by market cap within each group.
- The counts in the summary match the tables.

End with one line: dates and estimates can change, so confirm a specific report date on the company's investor relations page before acting on it. This is research information, not investment advice.
