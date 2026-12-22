# Trigger Matrix (T1-T6)

Apply these rules to route tickers into `OK`, `INSUFFICIENT_DATA`, `WARN`, or `REVIEW`.

## Severity Policy

- `OK`: every trigger was evaluated on usable inputs and none fired; no forced action.
- `INSUFFICIENT_DATA`: at least one trigger could not be evaluated because its
  required inputs were missing or non-finite; collect the missing inputs and
  pause optional adds. A fired `WARN` or `REVIEW` still wins over this state.
- `WARN`: queue for next checkpoint and pause optional adds.
- `REVIEW`: immediate human review ticket and pause adds.

Each trigger returns a `NOT_EVALUATED` finding (named reason) when its required
inputs are absent or non-finite and no rule could fire. Non-finite numbers are
never treated as valid observations. `dividends_paid` uses a positive magnitude;
a negative raw cash-flow-statement outflow is accepted and normalized to its
magnitude (recorded as `dividends_paid_sign_normalized`).

## Trigger Definitions

| Trigger | Core signal | Default machine rule | Frequency | Default action |
|---|---|---|---|---|
| T1 | Dividend cut or suspension | `latest_regular < prior_regular * 0.99` OR `latest_regular <= 0` OR explicit `is_missing: true` | Daily | `REVIEW` |
| T2 | Coverage deterioration | Non-positive denominator with positive dividends, a payout breach or a rising historical ratio (see below) | Quarterly | `WARN/REVIEW` |
| T3 | Credit stress proxy | Rising debt or weakening interest coverage (see thresholds below) | Weekly + Quarterly confirm | `WARN/REVIEW` |
| T4 | Governance/accounting red flag | Filing text hits Item 4.02, non-reliance, restatement, material weakness, SEC investigation | Daily | `REVIEW` |
| T5 | Structural decline | Two negatives give WARN, three or more give REVIEW. Check revenue CAGR <0, margin downtrend, guidance downtrend and stalled dividend growth | Quarterly | `WARN/REVIEW` |
| T6 | Dividend-policy change (WS-1 basis flags) | `cut_flag` OR `variable_policy_flag` → `REVIEW`; `freeze_flag` OR `special_dividend_flag` → `WARN` | Daily | `WARN/REVIEW` |

**T2.** Send prior payout ratios in chronological order. Keep the current
period out of `coverage_ratio_history` if supplying current dividends and
denominator. The engine compares the current ratio with the last historical
one and also checks the last two historical ratios. Counting the same period
twice can cause a false escalation. Positive dividends on a non-positive
denominator or two consecutive ratios above 1.0 give `REVIEW`. Otherwise a
current ratio above 1.0 or a last historical ratio above 0.8 and rising from
the preceding one gives `WARN`. A missing or non-finite entry in
`coverage_ratio_history` stays as a gap (`null` in evidence); consecutive-period
checks use only the last two finite entries and never bridge the gap.

**T3.** Three strictly increasing net-debt observations give `WARN`. Escalate
to `REVIEW` if interest coverage is falling or below 2.5, or if buybacks plus
dividends exceed 110% of positive FCF. Without rising debt, interest coverage
must be both falling and below 2.5 to trigger `WARN`. A missing entry in
`net_debt_history` or `interest_coverage_history` breaks the corresponding
trend check; it is not skipped.

**T6.** A flat payment alone does not trigger T6. T6 consumes the WS-1 `dividend_basis` flags emitted by
`kanchi-dividend-sop/build_entry_signals.py` (schema v2+). Flags are read
from `dividend.flags` (preferred) or directly off `dividend`. A top-level
`schema_version` and any unknown fields are ignored, so a newer upstream
schema cannot silently break this monitor.

## Denominator Mapping For T2

| Instrument | Denominator |
|---|---|
| Stock | FCF (`CFO - CapEx`) |
| REIT | FFO (`ffo`) |
| BDC | NII |
| ETF | FCF field if supplied. Review any holdings-level proxies separately |

When the instrument's denominator is missing or non-finite, T2 is
`NOT_EVALUATED` (for a REIT, an `fcf` value does not replace a missing `ffo`).

Required inputs per trigger:

- T1: finite `dividend.latest_regular` and `dividend.prior_regular` (or `is_missing: true` → `REVIEW`).
- T2: finite `cashflow.<denominator>` and `cashflow.dividends_paid`.
- T3: `balance_sheet.net_debt_history` with at least 3 finite values and
  `balance_sheet.interest_coverage_history` with at least 1 finite value.
- T4: nonblank filing text (`filings.recent_text`, `latest_8k_text` or `headlines`; non-string or blank list items are ignored).
- T5: finite `operations.revenue_cagr_5y`, nonblank string `margin_trend` and
  `guidance_trend` (null or non-string values count as missing), and boolean
  `dividend_growth_stalled`.
- T6: the four boolean dividend flags (`cut_flag`, `variable_policy_flag`,
  `freeze_flag`, `special_dividend_flag`); any true flag fires even when other
  flags are absent, otherwise missing flags make T6 `NOT_EVALUATED`.

## Escalation Rule

If multiple triggers fire, keep all findings and set final state to highest severity:
- `OK < INSUFFICIENT_DATA < WARN < REVIEW`.

Within T2 itself, sustained breach (`>1.0` for 2 periods) takes priority over single-period breach.
