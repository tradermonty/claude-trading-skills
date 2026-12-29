---
layout: default
title: "Data Quality Checker"
grand_parent: English
parent: Skill Guides
nav_order: 12
lang_peer: /ja/skills/data-quality-checker/
permalink: /en/skills/data-quality-checker/
---

# Data Quality Checker
{: .no_toc }

Review English or Japanese market commentary, check a historical equity panel before research, or compare snapshots from multiple data providers offline.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/data-quality-checker.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/data-quality-checker){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

The Markdown checker flags price scale, instrument notation, date and weekday,
allocation total and unit errors for review. The research panel checker can
block incomplete data. The comparison tool locates disagreements between
snapshots and preserves each panel's own checks.

---

## 2. When to Use

- Before publishing a weekly strategy blog or market analysis report
- After generating automated market summaries
- When reviewing translated documents (English/Japanese) for data accuracy
- When combining data from multiple sources (FRED, FMP, FINVIZ) into one report
- As a pre-flight check for any document containing financial data
- Before rerunning a study when providers disagree on a price, index constituent or corporate action

---

## 3. Prerequisites

- Python 3.9+
- No external API keys required
- No third-party Python packages required (uses only standard library)

---

## 4. Markdown Quick Start

```bash
# Check a markdown file
python3 skills/data-quality-checker/scripts/check_data_quality.py \
  --file reports/weekly_strategy.md

# Run specific checks only
python3 skills/data-quality-checker/scripts/check_data_quality.py \
  --file report.md --checks price_scale,dates,allocations

# With reference date for year inference
python3 skills/data-quality-checker/scripts/check_data_quality.py \
  --file report.md --as-of 2026-02-28 --output-dir reports/
```

---

## 5. Markdown Workflow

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

---

## 6. Resources

**References:**

- `skills/data-quality-checker/references/common_data_errors.md`
- `skills/data-quality-checker/references/instrument_notation_standard.md`
- `skills/data-quality-checker/references/research-panel-contract.md`
- `skills/data-quality-checker/references/panel-comparison.md`

**Scripts:**

- `skills/data-quality-checker/scripts/check_data_quality.py`
- `skills/data-quality-checker/scripts/check_research_panel.py`
- `skills/data-quality-checker/scripts/compare_research_panels.py`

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

## Research panel mode

Before equity edge mining, check that a research panel can support the study.
`check_research_panel.py` reads a `research_panel` 1.0 manifest and its CSV
files, compares the observations to an independently declared, dated roster,
and writes a machine-readable report. It works offline and uses structural
checks only. Incomplete inputs end as `INSUFFICIENT_DATA`; the checker never
infers "no edge".

```bash
# Check a panel manifest and write the JSON and markdown reports
python3 skills/data-quality-checker/scripts/check_research_panel.py \
  --manifest path/to/manifest.json \
  --output-dir reports/

# Run the bundled synthetic example (clean panel, expected PASS)
python3 skills/data-quality-checker/scripts/check_research_panel.py \
  --manifest skills/data-quality-checker/assets/research_panel_example/clean/manifest.json \
  --output-dir reports/

# Run the broken variant (expected INSUFFICIENT_DATA, exit code 1)
python3 skills/data-quality-checker/scripts/check_research_panel.py \
  --manifest skills/data-quality-checker/assets/research_panel_example/broken/manifest.json \
  --output-dir reports/
```

The manifest declares the source, the as-of clock, the roster and security
master files, the trading calendar, corporate-action treatment and the
evaluation period. The report covers coverage by date, missing and unexpected
names, duplicate keys, late data, invalid prices and unresolved terminal
outcomes. It echoes thresholds such as `--min-coverage` and carries an
`input_hash` over the input files and a `check_hash` that also covers the
thresholds. Report file names end with the first 12 characters of `check_hash`.
Every threshold value enters the hash as a string, so non-Python consumers can recompute it.
The calendar must be an independent exchange calendar and extend at least one
session past the period end.

Two declarations lower the gate and appear in the top-level `gate_flags` list.
`universe.membership_kind: "fixed_basket"` adds `survivorship_unchecked`, and
`as_of_clock.availability: "assumed_from_decision_rule"` adds
`look_ahead_unchecked` when no availability column exists. Without that
attestation a missing availability column blocks the report. Reject a PASS or
WARN report with any gate flag unless you explicitly opt in.

Threshold options, all echoed in the report:

| Option | Default | Meaning |
|---|---|---|
| `--min-annual-turnover` | 0.01 | Required exits and delistings per member per year on a long period. Entries do not count. 0 disables the check and adds the gate flag `survivorship_unchecked`. |
| `--max-missing-sessions-per-security` | 2 | A member below `--min-security-coverage` blocks only when it misses more sessions than this, so short halts pass. |
| `--stop-tolerance-sessions` | 2 | Sessions a last bar may precede the period end with no delisting. Never applied before a delisting date. |
| `--max-tail-gap-securities` | 2 | Securities sharing such a tail gap before it blocks as `tail_gap_cluster`. |

A membership exit without a delisting must be `continues_trading`, or the report blocks with `exit_outcome_invalid`. Rows before a security's first roster interval are the warning `pre_inclusion_observations`. Rows after a `continues_trading` exit are the info finding `post_exit_observations`; use them only for forward returns of positions formed while the security was a member. Exit code 0 means PASS or WARN, 1 means
INSUFFICIENT_DATA and 2 means a usage or input error.

The report always states `provider_verification.performed = false`. Whether the
roster matches the real index history, whether prices match the provider and
whether delisting returns are accurate are not checked here.

Full contract: `skills/data-quality-checker/references/research-panel-contract.md`.

## Compare provider snapshots

Supply one `--manifest` per dated `research_panel` snapshot. With three
snapshots, the tool compares all three pairs. Use the same durable
`security_id` across sources. Each pair covers the union of IDs and trading
dates, so a ticker change stays with the same security and a missing delisted
security remains visible.

```bash
python3 skills/data-quality-checker/scripts/compare_research_panels.py \
  --manifest a/manifest.json --manifest b/manifest.json \
  --output-dir reports/ --abs-tol 0.01 --rel-tol 0.0001
```

Declare `source.currency` for monetary comparisons. Add `source.upstream`
and `source.calendar` when known. The optional observation columns
`symbol`, `split_factor`, `dividend_amount` and `dividend_ex_date` describe
each dated row. On an adjusted panel, supply `raw_close` for the unadjusted
price. On a raw panel, supply `adjusted_close` with
`corporate_actions.adjusted_close_basis`.

Start with `research_panel_comparison_<hash12>.md` for coverage, the first
divergence, the largest differences and affected sessions. Inspect the
discrepancy table in the matching `.json` for membership, prices, corporate
actions, terminal outcomes and gaps. Retain each panel's hashes and gate
flags. Shared or unknown upstream sources cannot establish independent
corroboration. The tool neither verifies providers directly nor ranks them.

Exit code 0 means comparison completed, even with differences. Code 1 means
a report was produced with insufficient panel data or no common usable
observations. Code 2 indicates a usage, input or write error. See
`skills/data-quality-checker/references/panel-comparison.md` for the full contract.
