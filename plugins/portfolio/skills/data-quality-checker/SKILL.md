---
name: data-quality-checker
description: Validate data quality in market analysis documents and blog articles before publication, and check point-in-time equity research panels before edge mining. Use when checking for price scale inconsistencies (ETF vs futures), instrument notation errors, date/day-of-week mismatches, allocation total errors, and unit mismatches. Supports English and Japanese content. Markdown mode is advisory. Research panel mode (check_research_panel.py) compares observations to a dated roster offline and blocks incomplete inputs with INSUFFICIENT_DATA instead of inferring no edge. Compare dated provider snapshots offline to find disagreements in membership, prices, splits, dividends and delistings.
---

## Overview

Detect common data quality issues in market analysis documents before
publication. The checker validates five categories: price scale consistency,
instrument notation, date/weekday accuracy, allocation totals, and unit usage.
The Markdown checker flags issues for human review. The **research panel
mode** can block a structurally incomplete historical dataset. **Panel
comparison** locates discrepancies between two or more supplied snapshots
and retains each panel's own checks.

## When to Use

- Before publishing a weekly strategy blog or market analysis report
- After generating automated market summaries
- When reviewing translated documents (English/Japanese) for data accuracy
- When combining data from multiple sources (FRED, FMP, FINVIZ) into one report
- As a pre-flight check for any document containing financial data

## Prerequisites

- Python 3.9+
- No external API keys required
- No third-party Python packages required (uses only standard library)

## Workflow

### Step 1: Receive Input Document

Accept the target markdown file path and optional parameters:
- `--file`: Path to the markdown document to validate (required)
- `--checks`: Comma-separated list of checks to run (optional; default: all)
- `--as-of`: Reference date for year inference in YYYY-MM-DD format (optional)
- `--output-dir`: Directory for report output (optional; default: `reports/`)

### Step 2: Execute Validation Script

Run the data quality checker script:

```bash
python3 skills/data-quality-checker/scripts/check_data_quality.py \
  --file path/to/document.md \
  --output-dir reports/
```

To run specific checks only:

```bash
python3 skills/data-quality-checker/scripts/check_data_quality.py \
  --file path/to/document.md \
  --checks price_scale,dates,allocations
```

To provide a reference date for year inference (useful for documents without
explicit year in dates):

```bash
python3 skills/data-quality-checker/scripts/check_data_quality.py \
  --file path/to/document.md \
  --as-of 2026-02-28
```

### Step 3: Load Reference Standards

Read the relevant reference documents to contextualize findings:

- `references/instrument_notation_standard.md` -- Standard ticker notation,
  digit-count hints, and naming conventions for each instrument class
- `references/common_data_errors.md` -- Catalog of frequently observed errors
  including FRED data delays, ETF/futures scale confusion, holiday oversights,
  allocation total pitfalls, and unit confusion patterns

Use these references to explain findings and suggest corrections.

### Step 4: Review Findings

Examine each finding in the output:

- **ERROR** -- High confidence issues (e.g., date-weekday mismatches verified
  by calendar computation). Strongly recommend correction.
- **WARNING** -- Likely issues that need human judgment (e.g., price scale
  anomalies, notation inconsistencies, allocation sums off by more than 0.5%).
- **INFO** -- Informational notes (e.g., mixed bp/% usage that may be
  intentional).

### Step 5: Generate Quality Report

The script produces two output files:

1. **JSON report** (`data_quality_YYYY-MM-DD_HHMMSS.json`): Machine-readable
   list of findings with severity, category, message, line number, and context.
2. **Markdown report** (`data_quality_YYYY-MM-DD_HHMMSS.md`): Human-readable
   report grouped by severity level.

Present the findings to the user with explanations referencing the knowledge
base. Suggest specific corrections for each issue.

## Output Format

### JSON Finding Structure

```json
{
  "severity": "WARNING",
  "category": "price_scale",
  "message": "GLD: $2,800 has 4 digits (expected 2-3 digits)",
  "line_number": 5,
  "context": "GLD: $2,800"
}
```

### Markdown Report Structure

```markdown
# Data Quality Report
**Source:** path/to/document.md
**Generated:** 2026-02-28 14:30:00
**Total findings:** 3

## ERROR (1)
- **[dates]** (line 12): Date-weekday mismatch: January 1, 2026 (Monday) -- actual weekday is Thursday

## WARNING (2)
- **[price_scale]** (line 5): GLD: $2,800 has 4 digits (expected 2-3 digits)
  > `GLD: $2,800`
- **[allocations]**: Allocation total: 110.0% (expected ~100%)
```

## Research Panel Mode

Use before any equity edge mining, backtest or screen that depends on
historical membership. A clean current stock list cannot establish who was in
the universe on a past date, so this mode compares observations to an
independently declared, dated roster.

### Step 1: Prepare the manifest

Collect a `research_panel` 1.0 manifest and its CSV files: dated roster
(`membership_file`), security master with delistings and terminal outcomes,
trading calendar, and the observation panel. Read
`references/research-panel-contract.md` for the fields. Do not invent missing
declarations; missing or unknown values block the report.

### Step 2: Run the checker

```bash
python3 skills/data-quality-checker/scripts/check_research_panel.py \
  --manifest path/to/manifest.json \
  --output-dir reports/
```

Thresholds are options and are echoed in the report:
`--min-coverage` (default 0.98), `--min-security-coverage` (default 0.95),
`--max-missing-sessions-per-security` (default 2, so short trading halts pass),
`--stop-tolerance-sessions` (default 2), `--max-tail-gap-securities` (default 2),
`--max-examples` (default 20),
`--min-delisting-period-days` (default 730), `--min-turnover-period-days`
(default 365) and `--min-annual-turnover` (default 0.01; 0 disables the
static-roster check and adds the `survivorship_unchecked` gate flag). The calendar must be
an independent exchange calendar and extend at least one session past
`period.end`.

Two manifest declarations lower the gate and are reported as gate flags.
`universe.membership_kind: "fixed_basket"` declares a fixed roster and adds
`survivorship_unchecked`. `as_of_clock.availability:
"assumed_from_decision_rule"` attests availability when there is no
`availability_column` and adds `look_ahead_unchecked`. Without the attestation,
a missing availability column blocks the report. The bundled synthetic example runs
offline:

```bash
python3 skills/data-quality-checker/scripts/check_research_panel.py \
  --manifest skills/data-quality-checker/assets/research_panel_example/clean/manifest.json \
  --output-dir reports/
```

### Step 3: Read the status

- `PASS`: no blocking findings and no warnings. Exit code 0.
- `WARN`: warnings only, for example a declared exclusion of delisting returns.
  Exit code 0. State the warnings when handing the panel on.
- `INSUFFICIENT_DATA`: at least one blocking finding, such as coverage below the
  threshold, conflicting duplicates, late data, invalid member prices or
  unresolved terminal outcomes. Exit code 1. Do not run edge mining on the
  panel and do not describe the result as "no edge".
- Exit code 2 means a usage or input error, for example an unreadable manifest.

### Step 4: Report honestly

The JSON report (`research_panel_check_<universe>_<period_end>_<check_hash12>.json`) holds the
status, blocking reasons, per-file SHA-256 hashes, the combined `input_hash`, the `check_hash`,
findings with capped examples, a per-date coverage table and thresholds. Always
state that `provider_verification.performed` is false: the roster, prices,
corporate-action adjustments, delisting returns and symbol mappings were not
verified against the provider. Downstream skills should gate on `status` and
`check_hash`, which also covers the thresholds and gate flags. Reject a PASS or
WARN report that has any `gate_flags` entry unless the user explicitly opts in.

## Panel Comparison

Use this optional offline comparison before repeating a study with different
providers or retrieval dates. Ask for at least two research panel manifests
with a common durable `security_id` namespace. Read
`references/panel-comparison.md` for the additional columns and declarations.
Record the upstream feed and currency when known. Keep a dated `symbol`
column for ticker changes. Never infer IDs from matching tickers.

```bash
python3 skills/data-quality-checker/scripts/compare_research_panels.py \
  --manifest north/manifest.json --manifest south/manifest.json \
  --abs-tol 0.01 --rel-tol 0.0001 --output-dir reports/
```

Declare the price and dividend tolerances before comparing. Both default to
zero. Start with the Markdown summary for each pair and inspect the JSON
discrepancy table for the earliest affected date, missing keys and largest
differences. State coverage, incompatible bases and any shared or unknown
upstream source. Do not fill gaps, select a provider or treat snapshot
agreement as independent verification.

Exit 0 means the comparison completed, including any disagreements. Exit 1
produces an `INSUFFICIENT_DATA` report if a panel is blocked or a pair lacks
aligned observations. Exit 2 means a usage, input or write error. Preserve
the single-panel flags and hashes for downstream checks.

## Resources

- `scripts/check_data_quality.py` -- Main validation script
- `scripts/check_research_panel.py` -- Research panel CLI and report builder
- `scripts/compare_research_panels.py`, `scripts/panel_comparison.py` -- Offline snapshot comparison
- `references/panel-comparison.md` -- Comparison fields, tolerances and report contract
- `scripts/research_panel_io.py`, `scripts/research_panel_checks.py` -- Loading and structural checks
- `references/research-panel-contract.md` -- Research panel input and report contract
- `assets/research_panel_example/` -- Synthetic clean and broken panels
- `references/instrument_notation_standard.md` -- Notation and price scale reference
- `references/common_data_errors.md` -- Common error patterns and prevention

## Key Principles

1. **Advisory mode** (markdown checker only): All findings are warnings for human review. The script
   always exits with code 0 on successful execution, even when findings are
   present. Exit code 1 is reserved for script failures (file not found, parse
   errors).

2. **Section-aware allocation checking**: Only percentages within allocation
   sections (identified by headings like "配分", "Allocation", or table columns
   like "ウェイト", "目安比率") are checked. Random percentages in body text
   (probability, RSI, YoY growth) are ignored.

3. **Bilingual support**: Handles both English and Japanese date formats,
   weekday names, and section headings. Full-width characters (％, 〜, en-dash)
   are normalized before processing.

4. **Year inference**: For dates without an explicit year, the checker infers
   the year using (in priority order): the `--as-of` option, a YYYY pattern
   found in the document title/metadata, or the current year with a 6-month
   cross-year heuristic.

5. **Digit-count heuristic**: Price scale validation uses digit counts (number
   of digits before the decimal point) rather than absolute price ranges. This
   approach is resilient to price changes over time while still catching
   ETF/futures confusion errors.

### Supported weekday checks

The checker accepts `YYYY-MM-DD`, `YYYY/MM/DD`, `M/D` and Japanese
`M月D日` dates followed by a weekday. Numeric dates accept English three-letter
or full names (case-insensitive), or Japanese `火` / `火曜日` style labels.
Use matching ASCII `(Tue)` or full-width `（火）` parentheses, optionally
preceded by spaces or tabs. Japanese weekday labels also accept mixed-width
parentheses for compatibility. Dates accept Unicode decimal digits, including
full-width digits. Tight ranges such as `11/10(火)-11/12(水)` and
`12/9-12/10(金)` check every dated endpoint. A year prefix written as
`2025-11/10(水)` is ambiguous, so the weekday is reported only when it is
wrong for both that year and the inferred year. Invalid calendar dates and unrecognized labels
are outside this weekday check and are skipped, not reported as valid dates.
An explicit numeric year always wins. Yearless forms reuse `--as-of` year
inference (including the existing six-month rollover), then document year,
filename year, or current year. Supply `--as-of` for reproducible checks.
Every computed mismatch is an advisory **ERROR**, including Japanese forms
that previously produced WARNING. Findings still leave the CLI exit status 0.
