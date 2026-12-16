---
layout: default
title: "Trading Strategy Auditor"
grand_parent: English
parent: Skill Guides
nav_order: 105
lang_peer: /ja/skills/trading-strategy-auditor/
permalink: /en/skills/trading-strategy-auditor/
generated: false
---

# Trading Strategy Auditor
{: .no_toc }

Independently audit a completed backtest before forward testing. The skill binds each evidence file to the run by SHA-256 and scope, recomputes metrics from dated NAV or return series, and ends with one research disposition (INVALID_BACKTEST, INSUFFICIENT_EVIDENCE, ARCHIVE, HOLD or SHADOW_REVIEW_CANDIDATE) plus the smallest test that could change it. It never authorizes live trading.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/trading-strategy-auditor.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/trading-strategy-auditor){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

The auditor answers one question after a backtest: what did this test actually establish, and what should happen next? It keeps reproduction, data and execution integrity, incremental benefit and portfolio contribution as separate answers, and never lets a quality score or a `DEPLOY` decision from another tool override a blocker.

**Limits of this version (1.0.0-pr1).** Most real runs end `INSUFFICIENT_EVIDENCE` or `HOLD`. A well-formed Standard Audit with every file supplied still ends `HOLD`, because several checks are not implemented yet. `SHADOW_REVIEW_CANDIDATE` is not reachable, and the achieved mode is capped at `standard_audit`.

Implemented now: manifest and artifact binding, daily series validation, recomputed cumulative return, CAGR, maximum drawdown and Sharpe, reported-versus-recomputed comparison, fills sanity and trade reconciliation, declared trading clock, total-return treatment, stress-window and portfolio-pair numbers, the `risk_limit_breached` stop rule and goal-input checks.

Arrive later and are reported `NOT_TESTED`: the paired bootstrap interval, Deflated Sharpe and trial-ledger import, perturbation, replay and sensitivity evidence import, the five upstream adapters, exposure-matched controls, concentration and cost stress. Declared files for these are hash-checked and listed as `hash_checked_unprocessed`.

## 2. Prerequisites

- Python 3.9 or later. The CLI uses only the standard library.
- No API key and no network access.
- A JSON manifest and the files it declares: a dated NAV or net-return CSV for the strategy, plus a comparator series when a comparison is claimed.

## 3. Quick Start

```bash
python3 skills/trading-strategy-auditor/scripts/audit.py \
  --manifest skills/trading-strategy-auditor/assets/examples/standard-hold/manifest.json \
  --output-dir reports/
```

The CLI writes `reports/trading_strategy_audit_<manifest sha12>/audit.json`, `audit.md` and `audit.html`. Exit code 0 means a report was written, whatever the disposition. Exit 1 means an output or internal error. Exit 2 means a usage error or an unusable manifest.

## 4. How It Works

1. Validate the manifest. Schema problems become a `manifest_invalid` blocker and all checks stay `NOT_TESTED`.
2. Read each declared artifact safely (relative path, no symlinks, regular files only, size caps), verify its SHA-256 and bind its scope to the claim.
3. Validate each daily series and recompute metrics with `math.fsum` and index-order products, so the output is deterministic.
4. Compare reported metrics with recomputed ones under declared conventions, tolerances and materiality thresholds.
5. Evaluate checks A1 to A10, each probe carrying a requirement class and an evidence origin.
6. Apply the disposition rules in order. The first match wins: INVALID_BACKTEST, INSUFFICIENT_EVIDENCE, ARCHIVE, HOLD, SHADOW_REVIEW_CANDIDATE, with a HOLD fallback.
7. Redact, then render the Markdown and HTML from the parsed JSON only.

## 5. Usage Examples

Three examples ship under `assets/examples/`, each with synthetic inputs and the expected outputs produced by the CLI:

- `quick-review`: a summary and screenshot only. Ends `INSUFFICIENT_EVIDENCE` with `quick_review_only`.
- `standard-hold`: a full Standard Audit on synthetic series. Ends `HOLD` because later checks are not implemented.
- `stopping-rule-archive`: a predeclared drawdown limit is breached on verified evidence. Ends `ARCHIVE`.

For Quick Review without Python, follow `references/quick-review.md`.

## 6. Understanding the Output

`audit.json` is the source of truth. Read in this order: `disposition`, every entry of `blocking_reasons`, `missing_evidence`, then `next_actions`. The `checks` array holds one record per check with probe-level detail. A PASS on A2 `declared_clock` or A3 `dividend_treatment` means "declared and internally consistent; not independently verified". `trade_authorization` is always `NOT_AUTHORIZED`.

## 7. Tips & Best Practices

- Fix the primary metric, comparator, minimum worthwhile improvement and stop rules before testing, and record that in `claim.provenance`. Retrospective criteria cap the result at HOLD.
- Supply flow-adjusted `net_return` series or NAV series without flows. Gross returns are rejected.
- Do not treat an interval spanning zero as proof of no effect.
- Do not edit a CSV after hashing it. A hash mismatch quarantines the artifact.

## 8. Combining with Other Skills

Use it as an optional follow-up to step 4 of the `strategy-research-pipeline` workflow. Workflow manifests are unchanged, so call it on its own. Inputs may come from `backtest-expert`, `manifoldbt-backtester`, `residual-edge-analyzer` or any tool that writes a dated series; adapters for their reports arrive in the next release. For HOLD or ARCHIVE with a redesign reason, the next action names `strategy-pivot-designer`.

## 9. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Exit code 2 | The manifest is unreadable, has duplicate keys or non-finite numbers, or has the wrong `schema_version`. Fix the JSON. |
| `artifact_quarantined:sha256_mismatch` | The file changed after hashing. Recompute the hash and review the change. |
| `artifact_quarantined:scope_mismatch` | The artifact scope disagrees with the claim (run id, period, units). Align them. |
| `series_probe_failed:<probe>` | The CSV violates the daily series schema. See `references/daily-series-schema.md`. |
| `reproduction_unresolved` | A reported metric lacks a convention or differs from the recomputed value. Declare the convention keys. |
| Many `*_not_tested` blockers | Expected in this version. They list the evidence that later releases will import. |

## 10. Reference

- `skills/trading-strategy-auditor/SKILL.md`
- `references/manifest-schema.md`, `references/daily-series-schema.md`, `references/audit-checklist.md`, `references/report-schema.md`
- `references/upstream-adapters.md`, `references/evidence-import-schemas.md`, `references/quick-review.md`
- `assets/manifest-template.json`
