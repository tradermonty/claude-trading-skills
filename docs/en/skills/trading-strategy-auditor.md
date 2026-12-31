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

**Limits of this version (1.0.0).** Most real runs end `INSUFFICIENT_EVIDENCE` or `HOLD`. `SHADOW_REVIEW_CANDIDATE` is reachable only with complete evidence: a verified strategy and comparator, a complete trial ledger, perturbation and sensitivity evidence, a beaten exposure-matched control and a tight paired interval. Stress windows are required only for the hedge, rebound and risk-control goals or when A9 is in `required_checks`. It means a human may review the strategy for prospective paper observation only. It is never trading authorization, and the report still says `NOT_AUTHORIZED`.

Computed from the supplied series: metrics, the paired stationary bootstrap interval with block-length sensitivity, break-even cost, concentration, exposure-matched control comparison, stress windows, portfolio numbers and the Deflated Sharpe ratio when the trial count is known. A `max_drawdown` interval is labelled distorted and can never rule an improvement out or archive a strategy.

Imported, not recomputed: the trial ledger, perturbation, replay and sensitivity evidence, and reports from `backtest-expert`, `manifoldbt-backtester`, the `data-quality-checker` research panel, `residual-edge-analyzer`, `edge-strategy-reviewer` (JSON only) and the quant research plan. An imported value is labelled `imported`, holds only for the inputs it names, and a hash proves which file was read, not that its contents are accurate. A malformed, mismatched or stale file is quarantined, never a crash.

Still `NOT_TESTED` because no import schema exists: timestamp trace, price availability, capacity, borrow and financing. The report reaches `full_audit` only when frozen rules, environment, code, data, seeds, a recomputed replay and a perturbation are all listed and bound.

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

Five examples ship under `assets/examples/`, each with synthetic inputs and the expected outputs produced by the CLI:

- `quick-review`: a summary and screenshot only. Ends `INSUFFICIENT_EVIDENCE` with `quick_review_only`.
- `standard-hold`: a full Standard Audit on synthetic series. Ends `HOLD` because trial history, perturbation, sensitivity and a control were not supplied.
- `stopping-rule-archive`: a predeclared drawdown limit is breached on verified evidence. Ends `ARCHIVE`.
- `illustrative-timing-hold`: a timing model against full equity and a 70% exposure control. The strategy beats the benchmark clearly but is not distinguishable from the control, so it ends `HOLD`.
- `standard-positive`: complete synthetic evidence. Ends `SHADOW_REVIEW_CANDIDATE`, which means human review for paper observation only.

For Quick Review without Python, follow `references/quick-review.md`.

## 6. Understanding the Output

`audit.json` is the source of truth. Read in this order: `disposition`, every entry of `blocking_reasons`, `missing_evidence`, then `next_actions`. The `checks` array holds one record per check with probe-level detail. A PASS on A2 `declared_clock` or A3 `dividend_treatment` means "declared and internally consistent; not independently verified". `trade_authorization` is always `NOT_AUTHORIZED`.

### Does one year, crisis or rebound carry the result?

A hedge might stay within its drawdown limit only because it worked during a single crisis. To check that possibility, add the desired options at the top level of the audit manifest. The example assumes the manifest already declares `stress_windows` and references an episodes CSV.

```json
{
  "leave_one_out": ["calendar_year", "stress_window", "top_episodes"],
  "top_episode_k": 2
}
```

- `calendar_year` removes each year separately. This can reveal a gain spread over many days in just one year.
- `stress_window` removes each declared crisis separately, including both boundary dates. Each window needs at least five paired sessions. Treat windows selected after seeing the results as exploratory.
- `top_episodes` removes the highest contributor first, then the top two together. Set `top_episode_k` (1–50) before inspecting the results and omit it when this option is off. Use `auditor_episodes.csv` from `rebound-episode-analyzer` or a standalone `entry_date,exit_date` file. Each episode runs from the entry close through the exit close, excluding the return on the entry date. Returns may not overlap. Ranking by realized daily excess makes this analysis exploratory.

Read the A7 tables alongside the full sample. Compare the return lead, both Sharpe ratios, the primary improvement against its minimum and the strategy drawdown against its limit. A missing ratio is undefined. Fewer than 126 sessions left means the comparison is untested.

The auditor removes the same dates from both series and compounds the remaining returns across gaps. Positions are never rebuilt. These sensitivity checks leave the original blockers and disposition intact. Omit `leave_one_out` and `top_episode_k` for the original report. See the [worked manifest example](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trading-strategy-auditor/references/manifest-schema.md#optional-a7-sensitivity).

### Does one scenario meet every declared objective?

A return hurdle and a drawdown limit can be cleared by different allocations. To see whether any single frozen scenario clears both, and how close each one is, add `objective_comparison` to the manifest. Declare each objective's id, direction, threshold and unit before looking at the results. Give every row the same period, capital, calendar and cost model, and its own run id. A stress case is a separate row.

Use numeric thresholds and nonnegative drawdown magnitudes. Missing or duplicated scenario and run IDs, malformed goals and truncated lists prevent a pass. The row cutoff cannot exceed the audit cutoff.

Each row is `met`, `unmet` or `indeterminate`. A known miss is unmet. Any missing metric, unit clash, date clash or required stress case that was not run blocks a pass, and the gap is listed even when something else already failed. The signed margin is headroom in that objective's own unit. A positive margin clears the threshold. Drawdown stays a positive loss, so a smaller drawdown is more headroom. A goal added after the results were seen is marked exploratory and cannot pass.

The section is a comparison only. It does not change A1-A10, a blocker, the disposition or `trade_authorization`, which stays `NOT_AUTHORIZED`. Leave the key out and the report is unchanged. See the [verdict rules](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trading-strategy-auditor/references/audit-checklist.md#optional-objective-comparison).

## 7. Tips & Best Practices

- Fix the primary metric, comparator, minimum worthwhile improvement and stop rules before testing, and record that in `claim.provenance`. Retrospective criteria cap the result at HOLD.
- Supply flow-adjusted `net_return` series or NAV series without flows. Gross returns are rejected.
- Do not treat an interval spanning zero as proof of no effect.
- Do not edit a CSV after hashing it. A hash mismatch quarantines the artifact.

## 8. Combining with Other Skills

Use it as an optional follow-up to step 4 of the `strategy-research-pipeline` workflow. Workflow manifests are unchanged, so call it on its own. Inputs may come from `backtest-expert`, `manifoldbt-backtester`, `residual-edge-analyzer` or any tool that writes a dated series; each tool's report can be imported through its adapter (see `references/upstream-adapters.md`). For HOLD or ARCHIVE with a redesign reason, the next action names `strategy-pivot-designer`.

## 9. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Exit code 2 | The manifest is unreadable, has duplicate keys or non-finite numbers, or has the wrong `schema_version`. Fix the JSON. |
| `artifact_quarantined:sha256_mismatch` | The file changed after hashing. Recompute the hash and review the change. |
| `artifact_quarantined:scope_mismatch` | The artifact scope disagrees with the claim (run id, period, units). Align them. |
| `series_probe_failed:<probe>` | The CSV violates the daily series schema. See `references/daily-series-schema.md`. |
| `reproduction_unresolved` | A reported metric lacks a convention or differs from the recomputed value. Declare the convention keys. |
| Many `*_not_tested` blockers | Evidence was not supplied. The blocker names the file kind that would enable the check. |
| `artifact_quarantined:binding_mismatch` or `stale_panel_hash` | An upstream file does not match the run or its pinned hash. Regenerate it from this run. |

## 10. Reference

- `skills/trading-strategy-auditor/SKILL.md`
- `references/manifest-schema.md`, `references/daily-series-schema.md`, `references/audit-checklist.md`, `references/report-schema.md`
- `references/upstream-adapters.md`, `references/evidence-import-schemas.md`, `references/quick-review.md`
- `assets/manifest-template.json`
