---
name: economic-calendar
description: Build a calendar of upcoming high- and medium-impact economic releases and central bank events (CPI, jobs, GDP, FOMC, ECB, BoJ and similar), with previous values and consensus estimates, using the Financial Modeling Prep (FMP) connector. Use when the user asks what economic data or central bank events are coming up this week or next week, or wants to plan around macro events.
---

# Economic Calendar

Produce a table of upcoming market-moving economic releases. Get all data from the FMP connector. Do not ask for an API key and do not run scripts.

## Requirements

The FMP connector (Financial Modeling Prep) must be connected. If its tools are not available, tell the user to connect Financial Modeling Prep from the connector or app directory and sign in with an FMP account, then stop.

## Workflow

### 1. Set the range and scope

- Use today's date from the conversation context. The default range is the next 7 calendar days, starting today. If the user names a week or dates, use those. Keep the range at 14 days or less.
- The default countries are US, EU, UK, JP and CN. If the user names countries, use those.
- Write dates as YYYY-MM-DD.

### 2. Get the calendar

Call the FMP economics tool with endpoint `economics-calendar`, `from_date` and `to_date`. If the range is long, call it once per few days. The response covers every country and can be large.

Each row has `date` (UTC, "YYYY-MM-DD HH:MM:SS"), `country`, `event`, `currency`, `previous`, `estimate`, `actual`, `impact` (High, Medium, Low or None) and `unit`.

### 3. Filter

- Keep rows whose `country` is in scope.
- Keep `impact` High. Keep Medium only for US rows.
- Drop holidays and rows with impact None.
- When one release appears in several forms, such as MoM and YoY, keep them all but list them together.

### 4. Convert times

Convert each UTC time to US Eastern time. Remember daylight saving time: Eastern is UTC-5 from early November to mid-March and UTC-4 otherwise. If the user writes in another language or names a time zone, add that zone as a second column.

### 5. Write the report

```
# Economic Calendar: <start date> to <end date>

Generated <today>. Source: Financial Modeling Prep. Times in US Eastern.

## Key events
- Up to 5 events most likely to move US markets, with one line on why

## <Weekday, Month D>
| Time (ET) | Country | Event | Impact | Previous | Estimate |
```

Include every day in the range. For a day with no qualifying events, write "No high-impact events." Show `actual` instead of the estimate when an event has already been released, and mark it "released".

### 6. Check before replying

- Every row is inside the range and in scope.
- Times are converted with the correct daylight saving offset.
- Units are shown (%, K, M, B).

End with one line: schedules and estimates can change, so confirm a release time with the official source before acting on it. This is research information, not investment advice.
