# Trigger Matrix (T1-T6)

Apply these rules to route tickers into `OK`, `WARN`, or `REVIEW`.

## Severity Policy

- `OK`: no forced action.
- `WARN`: queue for next checkpoint and pause optional adds.
- `REVIEW`: immediate human review ticket and pause adds.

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
the preceding one gives `WARN`.

**T3.** Three strictly increasing net-debt observations give `WARN`. Escalate
to `REVIEW` if interest coverage is falling or below 2.5, or if buybacks plus
dividends exceed 110% of positive FCF. Without rising debt, interest coverage
must be both falling and below 2.5 to trigger `WARN`.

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

## Escalation Rule

If multiple triggers fire, keep all findings and set final state to highest severity:
- `OK < WARN < REVIEW`.

Within T2 itself, sustained breach (`>1.0` for 2 periods) takes priority over single-period breach.
