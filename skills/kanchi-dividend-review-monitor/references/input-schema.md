# Input Schema

Use this normalized JSON schema for `build_review_queue.py`.

## Required Top-Level Fields

- `as_of`: supply a verified ISO calendar date (`YYYY-MM-DD`). Without it the CLI uses the current UTC date, which does not establish input freshness.
- `holdings`: array of ticker records. The script accepts an empty list and defaults a missing list to empty. Verify the intended universe before interpreting a zero count.

## Optional Top-Level Fields

- `schema_version`: integer emitted by `kanchi-dividend-sop`
  `build_entry_signals.py` (current: 2). Consumers MUST tolerate unknown
  future versions and unknown fields rather than failing (MJ-10).

## Holding Object

```json
{
  "ticker": "ABC",
  "instrument_type": "stock",
  "dividend": {
    "latest_regular": 0.50,
    "prior_regular": 0.52,
    "is_missing": false,
    "flags": {
      "cut_flag": false,
      "freeze_flag": false,
      "special_dividend_flag": false,
      "variable_policy_flag": false
    }
  },
  "cashflow": {
    "fcf": 1200.0,
    "ffo": null,
    "nii": null,
    "dividends_paid": 900.0,
    "coverage_ratio_history": [0.72, 0.85]
  },
  "balance_sheet": {
    "net_debt_history": [3000.0, 3400.0, 3800.0],
    "interest_coverage_history": [4.6, 3.8, 2.9]
  },
  "capital_returns": {
    "buybacks": 250.0,
    "dividends_paid": 900.0,
    "fcf": 1200.0
  },
  "filings": {
    "recent_text": "8-K filed. No restatement language.",
    "latest_8k_text": "Item 4.02 non-reliance ...",
    "headlines": ["Company files 8-K", "Audit committee review announced"]
  },
  "operations": {
    "revenue_cagr_5y": -1.2,
    "margin_trend": "down",
    "guidance_trend": "down",
    "dividend_growth_stalled": true
  }
}
```

Use oldest-to-newest history. When current payout inputs are present, supply only prior periods in `cashflow.coverage_ratio_history`.

## Minimal Viable Input

If upstream data is partial, include at least:
- `ticker`
- `instrument_type`
- `dividend.latest_regular`
- `dividend.prior_regular`

Use finite numbers and JSON booleans. Explicitly set `dividend.is_missing` to true for a missing feed. Absent values alone can skip checks silently. T6 depends on the supplied flags.
