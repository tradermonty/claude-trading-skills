# Input Schema

Use this normalized JSON schema for `build_review_queue.py`.

## Required Top-Level Fields

- `as_of`: supply a verified ISO calendar date (`YYYY-MM-DD`). Omitted, null or empty dates default to the current UTC date, which does not establish input freshness. Other values must be valid calendar dates in the stated format or the CLI exits before writing reports.
- `holdings`: array of ticker records. The script accepts an empty list and defaults a missing list to empty. Verify the intended universe before interpreting a zero count.

## Optional Top-Level Fields

- `schema_version`: integer emitted by `kanchi-dividend-sop`
  `build_entry_signals.py` (current: 2). Consumers MUST tolerate unknown
  future versions and unknown fields rather than failing (MJ-10).

## Holding Object

Each holding must have a nonblank string `ticker`. The CLI trims whitespace and uppercases it. An invalid ticker or a payout ratio outside the finite numeric range stops the entire batch before either report is written. Correct the row identified by its zero-based index and rerun.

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

Use finite numbers and JSON booleans. Explicitly set `dividend.is_missing` to true for a missing feed. Missing or non-finite trigger inputs produce a `NOT_EVALUATED` finding and an `INSUFFICIENT_DATA` holding status instead of a silent `OK`. T6 depends on the four boolean flags in `dividend.flags` (or directly on `dividend`).

## Sign Convention

- `cashflow.dividends_paid` and `capital_returns.dividends_paid` are distribution
  magnitudes: a positive number means cash paid to shareholders. A negative
  value (the raw cash-flow-statement outflow sign) is accepted and normalized
  to its magnitude; the finding evidence records
  `dividends_paid_sign_normalized: true`.
- `cashflow.fcf`, `ffo`, `nii` and `capital_returns.fcf` are as reported (a
  non-positive denominator with positive distributions triggers T2 `REVIEW`).
- Non-finite numbers (NaN, Infinity) are treated as missing inputs, never as
  valid observations.
- History lists (`coverage_ratio_history`, `net_debt_history`,
  `interest_coverage_history`) keep missing periods as `null`. A `null` entry is
  preserved as a gap and breaks consecutive-period checks; it is never dropped.

## Required Inputs by Trigger

| Trigger | Required inputs |
|---|---|
| T1 | `dividend.latest_regular`, `dividend.prior_regular` (or `dividend.is_missing: true`) |
| T2 | `cashflow.<denominator>` (`fcf` stock/ETF, `ffo` REIT, `nii` BDC) and `cashflow.dividends_paid` |
| T3 | `balance_sheet.net_debt_history` (3+ finite values) and `balance_sheet.interest_coverage_history` (1+ finite value) |
| T4 | nonblank filing text in `filings.recent_text`, `filings.latest_8k_text` or `filings.headlines` (non-string or blank list items are ignored) |
| T5 | `operations.revenue_cagr_5y`, nonblank string `operations.margin_trend` and `operations.guidance_trend` (null is missing), `operations.dividend_growth_stalled` |
| T6 | `dividend.flags` with boolean `cut_flag`, `variable_policy_flag`, `freeze_flag`, `special_dividend_flag` |
