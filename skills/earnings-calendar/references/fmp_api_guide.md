# FMP Earnings Calendar API Guide

This reference provides guidance on using the Financial Modeling Prep (FMP) Earnings Calendar API to retrieve upcoming earnings announcements for US stocks.

## FMP API Overview

Financial Modeling Prep (FMP) provides a comprehensive financial data API with earnings calendar endpoints that return structured JSON data including announcement dates, EPS estimates, revenue estimates, and actual results for publicly traded companies.

**Official Documentation**: https://site.financialmodelingprep.com/developer/docs/earnings-calendar-api

## API Endpoint

**Earnings Calendar Endpoint**:
```
https://financialmodelingprep.com/stable/earnings-calendar
```

### Authentication

The client sends the `apikey` HTTP header. Get a key from the [FMP developer site](https://site.financialmodelingprep.com/developer/docs) and verify access to both the calendar and profile endpoints. For a dated Basic-key example and request counts, see [API Call Optimization](#api-call-optimization).

## Request Parameters

### Required Parameters

| Parameter | Type | Description | Example |
|-----------|------|-------------|---------|
| `from` | date | Start date (YYYY-MM-DD) | `2025-11-03` |
| `to` | date | End date (YYYY-MM-DD) | `2025-11-09` |
| `includeReportTimes` | string | Must be the literal string `"true"` or `"false"` (any other value, including a JSON boolean, is HTTP 400). Only `"true"` includes the `time` field in the response (#352) — omitting the parameter drops `time` from every row entirely. | `true` |

### Constraints

- **Maximum Records**: 4000 records per request
- **Maximum Date Range**: 90 days
- **Rate limits** depend on the key's plan and other requests sharing its quota.
- **Date Format**: YYYY-MM-DD (ISO 8601)

### Example Request

```bash
curl -H "apikey: ${FMP_API_KEY}" \
  "https://financialmodelingprep.com/stable/earnings-calendar?from=2025-11-03&to=2025-11-03&includeReportTimes=true"
```

## Response Format

### JSON Structure

The examples below assume the request included `includeReportTimes=true`
(see above); without it, the `time` key is omitted from every row entirely.

```json
[
    {
        "symbol": "AAPL",
        "date": "2025-11-04",
        "eps": null,
        "epsEstimated": 1.54,
        "time": "amc",
        "revenue": null,
        "revenueEstimated": 123400000000,
        "fiscalDateEnding": "2025-09-30",
        "updatedFromDate": "2025-11-01"
    },
    {
        "symbol": "MSFT",
        "date": "2025-11-05",
        "eps": null,
        "epsEstimated": 2.75,
        "time": "amc",
        "revenue": null,
        "revenueEstimated": 56200000000,
        "fiscalDateEnding": "2025-09-30",
        "updatedFromDate": "2025-11-02"
    },
    {
        "symbol": "GOOGL",
        "date": "2025-11-05",
        "eps": null,
        "epsEstimated": 2.10,
        "time": null,
        "revenue": null,
        "revenueEstimated": 88500000000,
        "fiscalDateEnding": "2025-09-30",
        "updatedFromDate": "2025-11-02"
    }
]
```

The third row above shows a report the provider has not yet confirmed a
session for: `time` is `null`, which `normalize_timing()` maps to `"TAS"`
(to-be-announced) rather than "bmo"/"amc".

### Field Descriptions

| Field | Type | Description |
|-------|------|-------------|
| `symbol` | string | Stock ticker symbol |
| `date` | string | Earnings announcement date (YYYY-MM-DD) |
| `eps` | number/null | Actual EPS (null if not yet announced) |
| `epsEstimated` | number | Estimated EPS by analysts |
| `time` | string/null | Timing: `"bmo"` (before market open), `"amc"` (after market close), or `null` (session not yet confirmed by the provider). Only present when the request carries `includeReportTimes=true`; otherwise the key is absent entirely (#352). |
| `revenue` | number/null | Actual revenue (null if not yet announced) |
| `revenueEstimated` | number | Estimated revenue by analysts |
| `fiscalDateEnding` | string | Fiscal period ending date |
| `updatedFromDate` | string | Last update date for this entry |

## Timing Conventions

### BMO (Before Market Open)
- API value: `"bmo"` or `"pre-market"`
- Announced before US market opens at 9:30 AM ET
- Typically around 6:00-8:00 AM ET
- **Impact**: Provides time for market to digest before trading begins

### AMC (After Market Close)
- API value: `"amc"` or `"after-market"`
- Announced after US market closes at 4:00 PM ET
- Typically around 4:00-5:00 PM ET
- **Impact**: Overnight reaction, gap up/down at next day's open

### TBA (To Be Announced)
- API value: `"tba"` or `null`
- Specific time not yet announced
- Could be BMO or AMC
- Monitor company investor relations for updates

## Filtering by Market Cap

The calendar omits market cap. The fetcher requests one day at a time to reduce the risk of losing dates to the provider's row limit. It then requests each distinct symbol separately, including symbols that will later be excluded.

```http
GET /stable/earnings-calendar?from=2025-11-03&to=2025-11-03&includeReportTimes=true
GET /stable/profile?symbol=AAPL
```

A profile response contains fields such as these:

```json
[
    {
        "symbol": "AAPL",
        "companyName": "Apple Inc.",
        "marketCap": 3000000000000,
        "exchange": "NASDAQ",
        "sector": "Technology",
        "industry": "Consumer Electronics"
    }
]
```

A finite numeric market cap below $2B excludes a symbol even when the exchange is missing. At or above the floor, the US listing filter also requires a nonblank exchange. The fetcher stops if it cannot evaluate every symbol.

## Python Implementation Strategy

From the skill directory, run the bundled CLI with `FMP_API_KEY` set. Check its exit status before parsing stdout, even when stdout contains `[]`. A failed fetch must stop the report workflow.

```python
import json
import subprocess
import sys

result = subprocess.run(
    [sys.executable, "scripts/fetch_earnings_fmp.py", "2025-11-03", "2025-11-09"],
    check=True,
    stdout=subprocess.PIPE,
    text=True,
)
earnings = json.loads(result.stdout)
```

## API Key Management - Multi-Environment Support

### Environment 1: Claude Code (CLI)

Set environment variable:
```bash
export FMP_API_KEY="your-api-key-here"
```

Access in Python:
```python
import os
api_key = os.environ.get('FMP_API_KEY')
```

### Environment 2: Claude Desktop

Configure MCP server settings or use environment variable in system.

### Environment 3: Claude Web

API key cannot be stored persistently. Request from user during execution:

**Workflow**:
1. Check for environment variable
2. If not found, prompt user: "Please provide your FMP API key"
3. Store in session variable for current conversation
4. Use for all API calls in this session

**Security Note**:
- Key stored only in conversation context
- Forgotten when session ends
- User should use free tier or limited-scope keys

## Error Handling

### Common Errors

**401 Unauthorized**:
```json
{
    "Error Message": "Invalid API KEY. Please retry or visit our documentation to create one FREE https://site.financialmodelingprep.com/developer/docs"
}
```
Solution: Verify API key is correct

**429 Rate Limit Exceeded**:
```json
{
    "Error Message": "Limit Reach. Please upgrade your plan or visit our documentation for more details at https://site.financialmodelingprep.com/developer/docs"
}
```
Check the remaining quota and rerun the full date range when it fits.

**400 Bad Request**:
- Invalid date format
- Date range exceeds 90 days
- Missing required parameters

### Incomplete profile coverage

The CLI exits 1 if any profile cannot be evaluated. Check stderr for the number of affected symbols and `ZERO_RESULT_REASON`. If some rows would pass, the fetcher withholds the partial list and emits `incomplete_profile_evaluation`. If all profiles are unavailable, the fetcher emits `no_profiles_returned` and writes `[]` by default or an empty `results` array with `--with-provenance`. In both cases, skip the report and retry the full range once access or data is restored.

## Data Quality Considerations

### Accuracy
- FMP data is generally reliable for earnings dates
- EPS and revenue estimates updated regularly from analyst consensus
- Companies can change dates last-minute; verify critical dates

### Completeness
- Covers most US publicly traded companies
- Some smaller companies may have limited data
- Pre-IPO companies won't appear until trading begins

### Timeliness
- API updated regularly throughout the day
- Earnings dates typically known 2-4 weeks in advance
- Some companies announce dates very close to earnings (1-2 days prior)

### Data Freshness
- Check `updatedFromDate` field for last update timestamp
- Estimates may change as earnings date approaches
- Time field (`bmo`/`amc`/`tba`) may update closer to date

## Best Practices

### 1. Calculate Date Range Accurately
Always get current date first:
```python
from datetime import datetime, timedelta

today = datetime.now()
start_date = (today + timedelta(days=1)).strftime("%Y-%m-%d")
end_date = (today + timedelta(days=7)).strftime("%Y-%m-%d")
```

### 2. Share profiles within a run

Each distinct symbol needs one profile request across all queried days. The stable profile endpoint used here does not support comma-separated batches.

### 3. Cache Results
For repeated analyses within same day:
```python
import json
from pathlib import Path

def cache_earnings_data(data, cache_file="earnings_cache.json"):
    """Save earnings data to cache file"""
    cache_path = Path(cache_file)
    cache_path.write_text(json.dumps(data, indent=2))

def load_cached_data(cache_file="earnings_cache.json", max_age_hours=6):
    """Load cached data if recent enough"""
    cache_path = Path(cache_file)
    if not cache_path.exists():
        return None

    # Check cache age
    cache_age = datetime.now() - datetime.fromtimestamp(cache_path.stat().st_mtime)
    if cache_age.total_seconds() > max_age_hours * 3600:
        return None

    return json.loads(cache_path.read_text())
```

### 4. Handle Missing Data Gracefully
```python
def safe_get(data, key, default="N/A"):
    """Safely get value from dict with default"""
    value = data.get(key)
    return value if value is not None else default
```

### 5. Sort and Prioritize by Market Cap
```python
def sort_by_market_cap(earnings):
    """Sort earnings by market cap descending"""
    return sorted(
        earnings,
        key=lambda x: x.get("marketCap", 0),
        reverse=True
    )
```

## API Call Optimization

A small Basic-key run succeeded on November 10–11, 2026 ([#707](https://github.com/tradermonty/claude-trading-skills/issues/707)). Check the current plan and remaining quota before a larger run.

For a fresh run, budget one calendar request per date including both endpoints, one profile request per distinct symbol before filtering, and additional requests for retries. For example, 7 days and 244 symbols require 251 requests before retries. A simulated quota of 250 leaves one symbol unevaluated. The client waits 60 seconds and retries HTTP 429 once, which costs another request. Other tools may share your key's quota. Reuse only successful results for the same date range and label any shorter run with its actual dates.

## Alternative Endpoints

### For Real-Time Market Cap Data

**Market Capitalization Endpoint**:
```
GET /api/v3/market-capitalization/{symbol}?apikey=KEY
```

Returns current market cap only (faster, but requires per-symbol calls).

### For Historical Earnings Results

**Historical Earnings Endpoint**:
```
GET /api/v3/historical/earning_calendar/{symbol}?apikey=KEY
```

Returns past earnings results with actual vs. estimated comparisons.

## Comparison: FMP vs Other Data Sources

| Feature | FMP API | Finviz | Yahoo Finance |
|---------|---------|--------|---------------|
| **Access Method** | REST API | Web Scraping | Web Scraping |
| **Authentication** | API Key | None | None |
| **Data Format** | JSON | HTML | HTML |
| **Rate Limit** | Plan-dependent | IP-based | IP-based |
| **Reliability** | High | Medium | Medium |
| **Market Cap Filter** | Via Profile API | Built-in | Manual |
| **EPS Estimates** | ✓ | ✗ | ✓ |
| **Revenue Estimates** | ✓ | ✗ | ✓ |
| **Timing Info** | ✓ | ✓ | ✓ |
| **Historical Data** | ✓ | ✗ | Limited |
| **Free Tier** | Check access and quota | ✓ | ✓ |

**Recommendation**: FMP API is the most reliable and structured option for programmatic access.

## Troubleshooting

### Problem: API returns empty array

**Solutions**:
- Verify date range is valid (future dates)
- Check date format is YYYY-MM-DD
- Verify API key is active
- Try wider date range (e.g., +14 days instead of +7)

### Problem: Some major companies missing

**Solutions**:
- Company may not have announced earnings date yet
- Some companies announce dates very late (1-2 days before)
- Cross-reference with company investor relations website
- Check if company is on earnings date hold

### Problem: Market cap data missing

**Solutions**:
- Company profile may not be available
- Use alternative market cap endpoint
- Fall back to manual market cap lookup
- Some thinly traded stocks may lack profile data

### Problem: Rate limit hit unexpectedly

**Solutions**:
- Check other scripts/tools using same API key
- Implement caching to reduce repeated calls
- Add delays between requests
- Consider upgrading to paid tier

## Example Output Structure

After fetching and processing FMP data:

```python
{
    "symbol": "AAPL",
    "companyName": "Apple Inc.",
    "date": "2025-11-04",
    "time": "amc",
    "marketCap": 3000000000000,
    "sector": "Technology",
    "industry": "Consumer Electronics",
    "epsEstimated": 1.54,
    "revenueEstimated": 123400000000
}
```

This enriched data can then be organized by date, timing, and market cap for the final earnings calendar report.

## Resources

- **FMP Documentation**: https://site.financialmodelingprep.com/developer/docs
- **API Key Signup**: https://site.financialmodelingprep.com/developer/docs
- **Earnings Calendar API**: https://site.financialmodelingprep.com/developer/docs/earnings-calendar-api
- **Company Profile API**: https://site.financialmodelingprep.com/developer/docs/companies-key-metrics-api
- **Rate Limits**: https://site.financialmodelingprep.com/developer/docs/pricing

---

*This guide is optimized for the earnings-calendar skill and FMP API integration.*
