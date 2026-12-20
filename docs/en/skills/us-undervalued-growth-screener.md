---
layout: default
title: "US Undervalued Growth Screener"
grand_parent: English
parent: Skill Guides
nav_order: 74
lang_peer: /ja/skills/us-undervalued-growth-screener/
permalink: /en/skills/us-undervalued-growth-screener/
generated: true
---

# US Undervalued Growth Screener
{: .no_toc }

Autonomously screen NYSE, Nasdaq, and NYSE American operating-company stocks for undervalued-growth/GARP opportunities using forward same-basis valuation, driver-derived EPS/FCF forecasts, primary-source financial verification, SBC and dilution controls, sector and cycle normalization, auditable candidate-pool coverage, and fail-closed final reporting. Use when asked to find, screen, rank, or refresh US undervalued-growth stocks, including minimal requests with no ticker list or parameters.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/us-undervalued-growth-screener.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/us-undervalued-growth-screener){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

Run an end-to-end US undervalued-growth/GARP screen from a minimal request. Find companies whose EPS or FCF per share can compound enough to support attractive two- to three-year returns **without assuming multiple expansion**, while controlling for accounting basis, forecast construction, SBC, dilution, leverage, cyclicality, corporate actions, peer context, source freshness, and evidence quality.

**Claude Code is the preferred execution environment.** In Claude Code, run the local direct-FMP pipeline once. The Python process performs bulk retrieval, persistent caching, FY1 normalization, liquidity calculation, four-lane discovery, and deterministic broad screening while keeping raw FMP payloads on disk and out of the model context. Claude reads only the compact run summary and selected candidate packets, then completes SEC/IR underwriting and the existing strict evaluation sequence.

Treat a request such as **“use this skill to screen for undervalued-growth stocks” as complete**. Resolve defaults, collect current data, choose a viable acquisition path, checkpoint the work, repair obtainable blockers, and return the finished result in the same task. Never ask the user to supply a ticker list, API-plan details, output path, or a separate “continue” instruction unless the user explicitly narrows the scope.

**Deep-dive budget and lane coverage:** The bounded direct-FMP path defaults to `max_deep_dive_candidates: 3`. Three selected names cannot represent all four research lanes. The default lane targets are core GARP 2, high-growth exception 1, quality near miss 1, and cyclical normalization 1 (five slots total). A three-name run prioritizes candidates across lanes; it does not promise one name per lane. For a five-slot lane-first selection, set `max_deep_dive_candidates: 5` in a local copy of `assets/claude-code-config.example.json` and rerun the bounded pipeline with that config. Eligible candidates and diversification preferences still determine actual lane representation. The separate full-snapshot path requires `full_snapshot_deep_dive_candidates: 5`. See `references/claude-code-execution.md` for selection and budget-change details.

---

## 2. When to Use

Use this skill to:

- Discover and rank US-listed undervalued-growth or GARP stocks.
- Screen operating-company common stocks on NYSE, Nasdaq, and NYSE American.
- Test whether EPS or FCF-per-share growth alone supports roughly 30%–50% upside over two to three years.
- Refresh a prior screen after earnings, guidance, filings, corporate actions, or estimate revisions.
- Compare candidates on forward valuation, growth durability, ROIC, standard FCF, SBC, dilution, peers, cycle risk, and sector-specific KPIs.

Do not use it for:

- A generic single-ticker report after a stock is already selected; use `us-stock-analysis`.
- Pure dividend, momentum, technical-pattern, pre-revenue biotechnology, or merger-arbitrage screening.
- Automatic order placement.

---

## 3. Prerequisites

- Python 3.9 or later.
- `requests` for direct FMP access and `PyYAML` for the optional discovery recall check. Both are in `requirements.txt`.
- `FMP_API_KEY` in the environment for Claude Code direct mode. Never commit or print the key.
  ```bash
  export FMP_API_KEY=your_key_here
  # Plan probe before a long run: prints only the HTTP status (200 = OK; 402/403 = plan lacks company-screener)
  curl -s -o /dev/null -w '%{http_code}\n' "https://financialmodelingprep.com/stable/company-screener?limit=1&apikey=$FMP_API_KEY"
  ```
- Current SEC, company-IR, and macro sources accessible for selected-company underwriting.
- Writable `reports/` and `.cache/` directories.
- Discovery needs a plan that includes the stable `company-screener` endpoint (HTTP 402/403 on the free plan, reported as a plan restriction, with no legacy v3 fallback; see `docs/en/getting-started.md#fmp-plans`). Other bulk endpoint failures fall back to bounded per-symbol enrichment and are disclosed in diagnostics.

---

## 4. Quick Start

```bash
python3 skills/us-undervalued-growth-screener/scripts/manage_run_state.py save-candidate \
  --run-dir reports/us-undervalued-growth-screener/<run-id>/run \
  --candidate reports/us-undervalued-growth-screener/<run-id>/candidates/<SYMBOL>.json \
  --stage verified
```

---

## 5. Workflow

### Step 1 — Run direct discovery in Claude Code

For Claude Code, start with the direct runner above. It creates the run directory, listing and candidate-pool audits, compact candidate packets, `run-summary.json`, and `NEXT_ACTION.json`. Follow `NEXT_ACTION.json` without asking the user for confirmation. The manual commands below remain the fallback for hosts that cannot execute direct HTTP code.

### Steps 1B–3 — Manual host fallback

Hosts that cannot run direct HTTP code follow `references/manual-host-fallback.md` (run directory, pool build/normalize/audit, checkpoint).

### Step 4 — Complete selected deep dives

For every selected symbol:

1. Perform corporate-action preflight first.
2. Verify the latest quarter and full year separately.
3. Build standard FCF and TTM evidence.
4. Normalize cash classification.
5. Build same-basis current/year-2/year-3 valuation periods.
6. Construct the independent forecast bridge.
7. Reconcile adjusted metrics to GAAP.
8. Source ROIC, EBITDA, SBC, dilution, peers, and sector/cycle evidence.
9. Save the candidate as `verified`, even when the final candidate status will be `review_required`, `screened_out`, or `excluded`.

```bash
python3 skills/us-undervalued-growth-screener/scripts/manage_run_state.py save-candidate \
  --run-dir reports/us-undervalued-growth-screener/<run-id>/run \
  --candidate reports/us-undervalued-growth-screener/<run-id>/candidates/<SYMBOL>.json \
  --stage verified
```

While `candidate_pool_status` is `sufficient_pending_enrichment`, `--stage verified` is refused. Deep dives may proceed, but save them with `--stage draft`. Finish enrichment, rerun the broad screen, and reattach the resolved audit with `set-screening-audit`, then save each candidate as `verified`. A verified candidate cannot be downgraded to draft, and `set-screening-audit` is rejected once any candidate is verified.

### Step 5 — Complete and assemble

Run `manage_run_state.py precheck --run-dir <run>` after `init` and again before evaluation. It verifies that `market_context.as_of` and every source `retrieved_at` (plus `published_at` / `data_as_of`) are at or before `analysis_as_of` and that shared source IDs keep one definition across the global and candidate ledgers; `assemble` enforces the same timestamp-ordering and shared-ledger checks. See `references/checkpointing.md`.

```bash
python3 skills/us-undervalued-growth-screener/scripts/manage_run_state.py set-status \
  --run-dir reports/us-undervalued-growth-screener/<run-id>/run \
  complete

python3 skills/us-undervalued-growth-screener/scripts/manage_run_state.py assemble \
  --run-dir reports/us-undervalued-growth-screener/<run-id>/run \
  --output reports/us-undervalued-growth-screener/<run-id>/final/final-snapshot.json
```

### Step 6 — Strict evaluation and repair loop

```bash
python3 skills/us-undervalued-growth-screener/scripts/evaluate_candidates.py \
  --input reports/us-undervalued-growth-screener/<run-id>/final/final-snapshot.json \
  --artifact-root reports/us-undervalued-growth-screener/<run-id> \
  --output-dir reports/us-undervalued-growth-screener/<run-id>/final \
  --language ja \
  --strict \
  --require-final
```

Do not present a formal result unless the exit code is `0` and the output contains:

```text
contract.valid = true
ranking_status = final
unprocessed_candidates = []
runtime.contract_revision = 3.5
```

### Step 7 — Prepublication audit and self-contained bundle

Locate the generated final JSON and Markdown, then run:

```bash
python3 skills/us-undervalued-growth-screener/scripts/prepublish_audit.py \
  --report-json reports/us-undervalued-growth-screener/<run-id>/final/<report>.json \
  --report-md reports/us-undervalued-growth-screener/<run-id>/final/<report>.md \
  --artifact-root reports/us-undervalued-growth-screener/<run-id> \
  --output reports/us-undervalued-growth-screener/<run-id>/final/prepublish-audit.json

python3 skills/us-undervalued-growth-screener/scripts/bundle_run_artifacts.py \
  --run-dir reports/us-undervalued-growth-screener/<run-id> \
  --report-json reports/us-undervalued-growth-screener/<run-id>/final/<report>.json \
  --report-md reports/us-undervalued-growth-screener/<run-id>/final/<report>.md \
  --output reports/us-undervalued-growth-screener/<run-id>/final/us-undervalued-growth-screen-<date>.zip
```

Both commands must exit `0`. Present the self-contained ZIP together with the report.

### Optional offline discovery regression check

From the repository root, replay the fictional fixture without an API key. Its nine symbols come from issue #345. The dates and outcomes are synthetic.

```bash
python3 -m pytest -q skills/us-undervalued-growth-screener/scripts/tests/test_discovery_recall.py
```

For historical analysis, supply a dated gold set and the directory containing `run-summary.json` from a recorded direct or full-snapshot screen. Use the date each symbol was a live candidate and cite its source. The JSON shows each discovery stage, provider-pool Recall@30 and Recall@50, lane counts and the fraction of valid gold estimates missing from the pool. A later screen cannot be used for an earlier candidate. See `references/discovery-recall.md` for the cutoffs and denominators.

```bash
python3 skills/us-undervalued-growth-screener/scripts/discovery_recall.py \
  --gold-set gold.yaml --run-dir /path/to/recorded-run
```

---

## 6. Resources

**References:**

- `skills/us-undervalued-growth-screener/references/autonomous-execution.md`
- `skills/us-undervalued-growth-screener/references/checkpointing.md`
- `skills/us-undervalued-growth-screener/references/claude-code-execution.md`
- `skills/us-undervalued-growth-screener/references/data-acquisition-layers.md`
- `skills/us-undervalued-growth-screener/references/data-contract.md`
- `skills/us-undervalued-growth-screener/references/discovery-recall.md`
- `skills/us-undervalued-growth-screener/references/full-universe-snapshot.md`
- `skills/us-undervalued-growth-screener/references/manual-host-fallback.md`
- `skills/us-undervalued-growth-screener/references/methodology-ja.md`
- `skills/us-undervalued-growth-screener/references/methodology.md`
- `skills/us-undervalued-growth-screener/references/migration-history.md`
- `skills/us-undervalued-growth-screener/references/migration-v3.6-to-v3.6.1.md`
- `skills/us-undervalued-growth-screener/references/original-prompt-mapping.md`
- `skills/us-undervalued-growth-screener/references/output-template.md`
- `skills/us-undervalued-growth-screener/references/research-checklist.md`
- `skills/us-undervalued-growth-screener/references/review-regression-matrix.md`
- `skills/us-undervalued-growth-screener/references/scoring-rubric.md`
- `skills/us-undervalued-growth-screener/references/sector-kpis.md`
- `skills/us-undervalued-growth-screener/references/source-evidence-and-financial-controls.md`

**Scripts:**

- `skills/us-undervalued-growth-screener/scripts/build_discovery_pool.py`
- `skills/us-undervalued-growth-screener/scripts/build_provider_prefilter_pool.py`
- `skills/us-undervalued-growth-screener/scripts/bundle_run_artifacts.py`
- `skills/us-undervalued-growth-screener/scripts/coverage_semantics.py`
- `skills/us-undervalued-growth-screener/scripts/discovery_recall.py`
- `skills/us-undervalued-growth-screener/scripts/estimate_snapshot.py`
- `skills/us-undervalued-growth-screener/scripts/evaluate_candidates.py`
- `skills/us-undervalued-growth-screener/scripts/evaluation_candidate.py`
- `skills/us-undervalued-growth-screener/scripts/evaluation_common.py`
- `skills/us-undervalued-growth-screener/scripts/evaluation_financials.py`
- `skills/us-undervalued-growth-screener/scripts/evaluation_ranking.py`
- `skills/us-undervalued-growth-screener/scripts/evaluation_report.py`
- `skills/us-undervalued-growth-screener/scripts/evaluation_valuation.py`
- `skills/us-undervalued-growth-screener/scripts/fmp_client.py`
- `skills/us-undervalued-growth-screener/scripts/manage_run_state.py`
- `skills/us-undervalued-growth-screener/scripts/normalize_estimates.py`
- `skills/us-undervalued-growth-screener/scripts/pipeline_common.py`
- `skills/us-undervalued-growth-screener/scripts/pipeline_discover.py`
- `skills/us-undervalued-growth-screener/scripts/pipeline_enrichment.py`
- `skills/us-undervalued-growth-screener/scripts/pipeline_snapshot.py`
- `skills/us-undervalued-growth-screener/scripts/pipeline_universe.py`
- `skills/us-undervalued-growth-screener/scripts/prepublish_audit.py`
- `skills/us-undervalued-growth-screener/scripts/research_contract.py`
- `skills/us-undervalued-growth-screener/scripts/run_pipeline.py`
- `skills/us-undervalued-growth-screener/scripts/screen_universe.py`
- `skills/us-undervalued-growth-screener/scripts/screening_semantics.py`
- `skills/us-undervalued-growth-screener/scripts/skill_version.py`
