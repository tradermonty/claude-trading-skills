---
name: kanchi-dividend-review-monitor
description: Monitor dividend portfolios with Kanchi-style forced-review triggers (T1-T6) and convert anomalies into OK/INSUFFICIENT_DATA/WARN/REVIEW states without auto-selling. Use when users ask for 減配検知, 8-Kガバナンス監視, 配当安全性モニタリング, REVIEWキュー自動化, or periodic dividend risk checks.
---

# Kanchi Dividend Review Monitor

## Overview

Detect abnormal dividend-risk signals and route them into a human review queue.
Treat automation as anomaly detection, not automated trade execution.

## When to Use

Use this skill when the user needs:
- Daily/weekly/quarterly anomaly detection for dividend holdings.
- Forced review queueing for T1-T6 risk triggers.
- 8-K/governance keyword scans tied to portfolio tickers.
- Deterministic `OK/INSUFFICIENT_DATA/WARN/REVIEW` output before manual decision making.

## Prerequisites

Use Python 3.9+ and the standard library. The rule engine reads a local JSON file only. Obtain data separately. Use `references/input-schema.md` and check the date, ticker identities and holdings count before running. A missing list is treated as empty by the CLI. Stop on an absent or unexpectedly empty portfolio.

Supply the inputs each trigger needs (see `references/input-schema.md`). A
trigger whose required inputs are absent or non-finite returns a `NOT_EVALUATED`
finding, and the holding becomes `INSUFFICIENT_DATA` unless a `WARN` or `REVIEW`
signal fires. `OK` requires all six triggers to be evaluated on usable inputs
with no trigger firing.

## Non-Negotiable Rule

Never auto-sell based only on machine triggers.
Always create `WARN`, `REVIEW` or `INSUFFICIENT_DATA` evidence for human confirmation first.

## State Machine

- `OK`: every trigger was evaluated on usable inputs and none fired; no action.
- `INSUFFICIENT_DATA`: at least one trigger could not be evaluated because its
  inputs were missing or non-finite; collect the missing inputs and pause optional adds.
- `WARN`: add to next check cycle and pause optional adds.
- `REVIEW`: immediate human review ticket + pause adds.

Use `references/trigger-matrix.md` for trigger thresholds and actions.

### Flat-dividend cadence caveat

When the only signal is T6 from `freeze_flag`, treat it as a `WARN` for cadence confirmation, not as proof of dividend deterioration. Many quarterly dividend payers repeat the same dividend for several quarters between annual raise cycles. In reports, phrase this as “confirm next dividend-growth cadence / pause optional adds until checked” and avoid implying a cut or broken thesis unless T1/T2/T3/T4/T5 evidence also supports escalation. Equal payments alone do not set this flag in the rule engine.

## Monitoring Cadence

- Daily:
  - T1 dividend cut/suspension.
  - T4 SEC filing keyword scan (8-K oriented).
  - T6 policy flags from the upstream dividend assessment.
- Weekly:
  - T3 proxy credit stress checks.
- Quarterly:
  - T2 coverage deterioration and T5 structural decline scoring.

## Workflow

### 1) Normalize input dataset

Collect per ticker fields in one JSON document:
- Dividend points (latest regular, prior regular, missing/zero flag).
- Coverage fields (FCF or FFO or NII, dividends paid, ratio history).
- Balance-sheet trend fields (net debt, interest coverage, buybacks/dividends).
- Filing text snippets (especially recent 8-K or equivalent alert text).
- Operations trend fields (revenue CAGR, margin trend, guidance trend).

Use `references/input-schema.md` for field definitions
and sample payload.

### 2) Run the rule engine

From the repository root, replace the input placeholder with the normalized file. In a standalone bundle use `scripts/build_review_queue.py` relative to the skill directory.

```bash
python3 skills/kanchi-dividend-review-monitor/scripts/build_review_queue.py \
  --input /path/to/monitor_input.json \
  --output-dir reports/
```

The script maps each ticker to `OK/INSUFFICIENT_DATA/WARN/REVIEW` based on T1-T6.
Expect `review_queue_YYYYMMDD.json` and `.md` in `--output-dir` (default `reports/`). The date comes from `as_of`. The optional `--output` and `--markdown` override their respective paths. Use distinct paths and a fresh directory for each run to avoid overwriting a same-date review.

Check exit status before using either file. A usage error exits 2. Invalid JSON, a non-list `holdings`, an absent, blank or non-string `ticker`, or a non-finite output value (including an overflowing payout ratio) exits 1 before either file is written. An I/O failure exits 1 and may leave a partial pair. Stop on failure. On success compare `summary` with the input count and inspect `results` against `references/review-queue.schema.json`. Report any missing inputs. Each finding carries `NOT_EVALUATED`, `WARN` or `REVIEW`. An `OK` row means every trigger was evaluated on usable inputs and none fired; a `NOT_EVALUATED` finding names the missing or non-finite input and keeps the holding out of `OK`.

### 3) Prioritize and deduplicate

If multiple triggers fire:
- Keep all findings (including `NOT_EVALUATED`) for audit trail.
- Escalate final state to highest severity only (`OK < INSUFFICIENT_DATA < WARN < REVIEW`).
- Store trigger reasons as single-line evidence.

### 4) Generate human review tickets

For each `REVIEW` ticker, include:
- Trigger IDs and evidence.
- Suspected failure mode.
- Required manual checks for next decision.

Use `references/review-ticket-template.md` output format.

## SEC Filing Guardrail

The CLI only matches the five T4 phrases in `references/trigger-matrix.md` against supplied text, including negated mentions. Review context manually. For a separate live filing check:
- Include a compliant `User-Agent` string (name + email).
- Use caching and throttling.
- Respect SEC fair-access guidance.
- In scheduled portfolio reviews where upstream filing snippets are empty, use SEC `company_tickers.json` plus `https://data.sec.gov/submissions/CIK##########.json` to enumerate recent 8-K / 8-K/A filings for each holding, then scan primary filing documents for the T4 keyword family (`Item 4.02`, non-reliance, restatement, material weakness, SEC investigation, subpoena, going concern, auditor resignation, internal control). Record the scan window, recent 8-K count, and whether hits were found. Treat "no keyword hits" as a narrow T4 scan result, not a full governance clearance.

## Output Contract

Always return:
1. Queue JSON with summary counts and ticker-level findings.
2. Markdown dashboard for quick triage.
3. Prepare the list of immediate `REVIEW` tickets separately. The CLI writes only the first two files.

## Multi-Skill Handoff

- Consume ticker universe and baseline assumptions from `kanchi-dividend-sop`.
- Feed `REVIEW` results back to `kanchi-dividend-sop` for re-underwriting and position-size review.
- Share account-type context with `kanchi-dividend-us-tax-accounting` when risk events imply account relocation decisions.

## Resources

- `scripts/build_review_queue.py`: local rule engine for T1-T6.
- `references/trigger-matrix.md`: trigger definitions, cadence, and actions.
- `references/input-schema.md`: normalized input schema and sample JSON.
- `references/review-ticket-template.md`: standardized manual-review ticket layout.
