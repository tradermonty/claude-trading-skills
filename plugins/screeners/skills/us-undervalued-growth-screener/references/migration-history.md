# Migration History (v1 → v3.6)

Historical notes, oldest first. Not needed for a fresh run; the latest note is `migration-v3.6-to-v3.6.1.md`.

---

## Migration from Schema Version 1 to Version 2

### Breaking Change

Schema version 2 is intentionally fail-closed. A version 1 input cannot be converted by relabeling `schema_version`; it lacks evidence and period semantics needed to prevent false rankings.

### Required Changes

#### 1. Add run metadata and funnel

Add `run_metadata`, `screening_funnel`, and explicit `partial`/`complete` status.

#### 2. Replace self-attestation

Remove reliance on `research_completeness`. Add:

- candidate-level `evidence` map,
- resolving `sources` rows,
- field-specific source IDs.

A Boolean claim such as `forecast_bridge_verified: true` no longer earns quality credit.

#### 3. Add corporate-action preflight

Create `corporate_action_check` with listing status, M&A status, active-symbol flag, timestamp, latest material event, and source IDs.

#### 4. Normalize capex sign and TTM period semantics

Replace ambiguous `capex_ttm` with non-negative `capex_cash_outflow`. Select one TTM method:

- `reported_ttm`
- `sum_4_discrete`
- `fy_plus_current_ytd_minus_prior_ytd`

Do not sum overlapping YTD periods.

#### 5. Separate standard and company-adjusted FCF

Use `cash_flow_ttm.standard_fcf` for OCF minus capex. Keep `company_adjusted_fcf` and its definition separate.

#### 6. Classify cash

Replace a single cash value with:

- `corporate_cash`
- `marketable_securities`
- `customer_or_settlement_funds`
- `restricted_cash`

#### 7. Replace flat valuation fields with period objects

Version 1:

```json
{
  "metric_basis": "gaap",
  "current_metric": 3.0,
  "year_2_metric": 4.2,
  "year_3_metric": 5.0
}
```

Version 2:

```json
{
  "periods": {
    "current": {"metric": 3.0, "metric_basis": "gaap", "period_kind": "fy1"},
    "year_2": {"metric": 4.2, "metric_basis": "gaap", "period_kind": "fy2", "years": 2},
    "year_3": {"metric": 5.0, "metric_basis": "gaap", "period_kind": "fy3", "years": 3}
  }
}
```

Add source type, retrieval timestamp, source IDs, analyst count, and estimate range to each period.

#### 8. Add arithmetic forecast bridge

For each future metric, provide numerator, denominator, operating drivers, metric basis, and source IDs.

#### 9. Reconcile adjusted metrics to GAAP

For every `company_adjusted` or `analyst_normalized` period, provide the GAAP metric plus labeled adjustment rows and sources.

#### 10. Use the four-status model

- `eligible`
- `review_required`
- `screened_out`
- `excluded`

Ordinary economic screen failures belong in `screened_out`; completed M&A or inactive listing belongs in `excluded`.

### Migration Procedure

1. Preserve the original v1 JSON for audit.
2. Re-run corporate-action checks and quote freshness.
3. Re-read cash-flow periods and normalize capex signs.
4. Re-query consensus with explicit GAAP/adjusted basis.
5. Build forecast and reconciliation evidence.
6. Create v2 candidate checkpoints.
7. Run strict evaluation.

There is no automatic migration script because missing evidence cannot be reconstructed safely from a v1 file alone.

---

## Migration from Schema v2 to v3

### Breaking Changes

Schema v3 makes the research run—not just each candidate—auditable and finalizable.

#### New top-level requirements

- `market_context` must contain current numeric context and source IDs.
- `global_sources` must use the strict source ledger schema.
- `screening_audit` must reference or embed a hash-verifiable row-level universe artifact.
- `run_metadata.status = complete` is valid only when every selected broad-screen symbol has a candidate record.

#### Source ledger

`supports` changed from an informal string to a required array:

```json
{"supports": ["latest_earnings", "financials.cash_flow_ttm"]}
```

Source `kind` and `tier` must be compatible. Third-party transcripts are not company IR.

#### Latest earnings

Replace a single mixed record with separate records:

```json
{
  "latest_report_type": "annual",
  "quarter": {"period_type": "quarter", "period": "Q4 FY2026"},
  "full_year": {"period_type": "full_year", "period": "FY2026"}
}
```

#### Formal valuation basis

The current formal period must be `ntm` or `fy1`. A TTM metric may be supplemental but cannot drive the constant-multiple ranking scenario.

#### Estimate breadth

A consensus horizon with fewer than the configured minimum analysts is supplemental unless accompanied by a fully sourced independent model.

#### Cash and EV/FCF

EV now uses:

```text
market cap + total debt - corporate cash - eligible marketable securities
```

Customer/settlement funds and restricted cash are excluded from shareholder-available cash.

#### New sector controls

- Commercial biopharma concentration may be derived from product and total revenue.
- Near-LOE concentrated franchises receive 6x and 8x stress scenarios.
- Auto dealerships require floorplan-adjusted leverage.
- Payments require corporate/settlement cash separation.

#### New scripts and flags

- `screen_universe.py`: complete row-level broad-screen audit.
- `research_contract.py`: schema-v3 validation.
- `evaluate_candidates.py --require-final`: exit 2 for a provisional or globally invalid run after writing diagnostics.

### Migration Procedure

1. Create current market context and global source files.
2. Run the broad-screen audit script.
3. Initialize a new v3 run; do not mutate a v2 state directory in place.
4. Convert earnings records and forward periods.
5. Correct source `supports` types and source classifications.
6. Reconcile cash/debt and forward forecast bases.
7. Save every selected candidate.
8. Run strict evaluation with `--require-final`.

---

## Migration Guide — v3.0 to v3.1

### Why v3.1 Exists

A v3.0 execution correctly refused to publish a ranking, but it failed operationally because it required near-complete financial coverage for the full market, silently used a reduced USD 10B–20B universe, selected unresolved sector-review rows using equal placeholder scores, and produced inconsistent selected/unprocessed state. The distributed standalone package also differed from the package embedded in the repository overlay.

```text
Top-level snapshot schema: 3
Screening audit schema: 3 / contract revision 3.1
Run-state schema: 2
Skill version: 3.1.0
```

v3.1 keeps the strict primary-source, accounting, and forward-valuation controls while replacing the impossible market-wide financial-completeness requirement with a two-layer coverage model.

### Required Changes

#### Screening artifacts

Old single artifact:

```text
broad-screen-results.jsonl
```

v3.1 artifacts:

```text
universe-audit-results.jsonl
broad-screen-results.jsonl
enrichment-queue.json
broad-screen-audit.json
broad-screen-shortlist.json
```

#### Audit metadata

```text
audit_schema_version: 3
contract_revision: 3.1
candidate_pool_status: sufficient | no_qualifying_candidates | insufficient_data
selection_outcome: selected | no_candidates | insufficient_data
```

#### Checkpoint attachment

Replace the legacy single `--artifact` invocation with:

```bash
--universe-artifact .../universe-audit-results.jsonl \
--candidate-artifact .../broad-screen-results.jsonl
```

#### Plan-gated fundamentals

Do not abandon the run or demand a paid endpoint. Build a transparent stratified discovery pool with `build_discovery_pool.py`, enrich that bounded pool with available estimates/fundamentals, and rerun `screen_universe.py`.

#### Status migration

| v3.0 behavior | v3.1 behavior |
|---|---|
| Missing full-universe financial fields counted as global audit failure | Missing candidate-pool economics become `needs_enrichment` |
| Review-only rows could share a placeholder score | Review rows use `broad_score=null` and cannot be selected |
| Listing-only pool could be mistaken for no candidates | `insufficient_data`; final no-candidates conclusion prohibited |
| Reduced provider scope could continue | Scope marked incomplete; final contract blocked |
| Selected count could disagree with unprocessed state | `unprocessed = selected - verified` invariant enforced |

### Package Migration

1. Replace the entire skill directory; do not mix v3.0 and v3.1 scripts or assets.
2. Start a new run directory and regenerate both audit layers.
3. Remove the old standalone package.
4. Install only the v3.1 package whose SHA-256 matches the package embedded in the v3.1 overlay.

---

## Migration v3.1 → v3.2

### Why v3.2 Exists

A v3.1 live run produced `ranking_status=final` and `no_qualifying_candidates` while 15 candidate-pool rows remained in an enrichment queue and `candidate_pool_exhausted=false`. The direct cause was a completion shortcut based on minimum attempted/evaluable counts. The same run also failed to advance strong cyclical/high-growth rows, treated growth guidelines as mechanical cutoffs, hid broad-screen review/failure rows in Markdown, and accepted universe/macro freshness evidence that was too weak.

v3.2 removes those paths.

### Version Changes

```text
Skill version: 3.2.0
Top-level snapshot schema: 3
Screening audit schema: 3
Screening contract revision: 3.2
```

### Breaking Audit Changes

v3.1 broad-screen audit artifacts are not valid v3.2 evidence. Regenerate:

```text
universe-audit-results.jsonl
broad-screen-results.jsonl
enrichment-queue.json
broad-screen-audit.json
broad-screen-shortlist.json
```

#### New scope proof

`scope.enumeration` is required:

```json
{
  "verified": true,
  "provider_reported_total": 1786,
  "rows_fetched": 1786,
  "pages_fetched": 18,
  "pagination_exhausted": true,
  "band_audit": [],
  "bands_verified": false
}
```

#### New enrichment proof

```json
{
  "attempted_count": 120,
  "resolved_count": 118,
  "unresolved_count": 2,
  "resolution_pct": 98.3333,
  "all_rows_resolved": false,
  "candidate_pool_exhaustion_declared": false,
  "candidate_pool_exhausted": false,
  "candidate_pool_covers_in_scope": false,
  "queue_count": 2,
  "queue_symbols": ["BBB", "CCC"]
}
```

Attempted is not resolved.

#### New candidate-pool coverage proof

A market-wide no-candidates conclusion requires the economic candidate pool to represent every in-scope listing symbol:

```json
{
  "in_scope_covered_count": 1786,
  "in_scope_missing_count": 0,
  "in_scope_missing_symbols": [],
  "coverage_complete": true
}
```

`candidate_pool_exhaustion_declared=true` is an operator/agent declaration. `candidate_pool_exhausted=true` is emitted only after the script independently confirms full in-scope coverage and zero unresolved rows.

#### New candidate-pool statuses

```text
sufficient
sufficient_pending_enrichment
no_qualifying_candidates
insufficient_data
```

A final no-candidates outcome requires coverage of every in-scope listing symbol, explicit pool exhaustion, zero unresolved rows, an empty queue, all final dispositions, and at least one economically assessable row.

### Candidate Decision Changes

- Growth and preferred valuation thresholds are soft guidelines.
- `near_miss_review` may advance when valuation and per-share growth justify deeper work.
- P/E 21–30 high-growth exceptions remain eligible.
- Cyclical normalization is nonblocking for broad selection; the selected deep dive must calculate mid-cycle economics before ranking.
- Bank/REIT/BDC/MLP valuation and auto-dealer floorplan-adjusted leverage remain blocking.
- `unavailable_after_enrichment` requires a specific reason and resolving source IDs.
- Enrichment queue ordering is GARP-priority based, with liquidity only a tiebreaker.

### Source and Market-Context Changes

- Dynamic market fields use `data_as_of` or publication date for freshness.
- Policy, Treasury, inflation, and GDP require official support.
- Market-implied rate-path statements require explicit source support or a sourced analyst inference.

### Report Changes

Markdown now separates:

- broad selected,
- deferred by budget,
- unresolved/review,
- unavailable after enrichment,
- broad screened out,
- broad excluded,
- deep-dive ranked/review/screened-out/excluded.

An empty deep-dive set no longer hides nonzero broad-stage dispositions.

### Upgrade Procedure

1. Replace the complete `skills/us-undervalued-growth-screener/` directory. Do not mix v3.1 and v3.2 scripts or assets.
2. Replace the committed `.skill` package with the package generated from the same v3.2 source tree.
3. Add/update the `skills-index.yaml` entry from `snippets/skills-index-entry.yaml`.
4. Discard or migrate old run-state/audit artifacts; do not resume a v3.1 broad-screen audit.
5. Re-enumerate the listing universe with pagination/band exhaustion proof.
6. Rebuild and enrich the bounded candidate pool.
7. Run the v3.2 tests and strict final smoke test.
8. Verify standalone and overlay-embedded `.skill` SHA-256 values are identical.

---

## Migration v3.2 → v3.3

### Why v3.3 Exists

A live run intended for v3.2 was generated by a stale v3.1 runtime. Subsequent review also found that forecast bridges could be circular, commercial biopharma aliases could bypass LOE stress, peak-profit risk could avoid normalization, and data quality could remain too high without cash, TTM-period, ROIC, or EBITDA evidence.

v3.3 makes those failures mechanically detectable.

### Breaking Changes

```text
skill version: 3.3.0
snapshot schema: 3
screening audit schema: 3
contract revision: 3.3
runtime fingerprint: ug-v3.3-driver-bridge-bounded-pool-20260828
```

Old audits and snapshots are not resumable. Regenerate them.

### Required Changes

1. Replace the complete skill directory and `.skill` package from the same release.
2. Verify all helper scripts with `--version`.
3. Regenerate listing, discovery, broad-screen, checkpoint, and final artifacts.
4. Add `runtime` metadata to every audit/snapshot.
5. Add a valid generation audit for bounded pools.
6. Rebuild forecasts from operating drivers rather than a preselected numerator.
7. Add TTM-period source IDs, cash classification, ROIC/EBITDA evidence, and sector/cycle evidence.
8. Use normalized `commercial_biopharma` sector semantics or a supported alias.
9. Rerun all tests and the strict final smoke test.

### Candidate Data Changes

- Forecast drivers now require sufficient information to independently calculate the metric.
- Adjusted forecasts must tie both GAAP and adjustment portions to the reconciliation.
- Cash classification records `corporate_cash`, eligible marketable securities, restricted/customer funds, and normalization method.
- TTM cash-flow methods require source IDs for reported TTM or each construction period.
- `peak_profit_risk=true` requires normalization.
- Commercial biopharma requires product concentration and LOE evidence.

### Package Migration

Delete any installed same-name older skill before installing v3.3. Confirm the package SHA-256 and `--version` output after installation. Do not trust a filename alone.

---

## Migration v3.3 → v3.4

### Why this release is breaking

A live v3.3 run exposed five discovery/orchestration defects:

1. the default USD 500M–20B request was silently rewritten to USD 3B–4B;
2. one session's volume was labeled as average daily dollar volume;
3. a pre-operating company without FY1 estimates appeared at roughly 4x using distant outer-year EPS;
4. five deterministic selections were later proposed to be reduced to two without rerunning the screen;
5. the workflow again asked the user for a separate “continue” turn.

v3.4 makes these conditions fail closed.

### Required input changes

#### Liquidity

Discovery rows need one of the supported 20+ session average-liquidity forms, plus source IDs:

```json
{
  "average_daily_dollar_volume": 12000000,
  "average_daily_dollar_volume_method": "provider_average_dollar_volume",
  "average_volume_period_days": 20,
  "liquidity_source_ids": ["quote-source"]
}
```

Raw single-session `volume` is ignored for ADDV.

#### Current forward valuation

`forward_pe` alone is no longer accepted. Use `normalize_estimates.py` or supply dated NTM/FY1 metadata, positive EPS, analyst count, source IDs, and price/EPS reconciliation.

#### Scope

The default user request remains USD 500M–20B. Internal budget pressure cannot turn a single band into the request. A genuinely narrower user request needs explicit authorization evidence and matching requested/executed bounds.

#### Selected-set commitment

Every Broad Screen-selected symbol must receive a verified terminal candidate record. Change the deep-dive budget only by rerunning `screen_universe.py`; omitted eligible names then become `deferred_by_budget` deterministically.

### Upgrade steps

1. Replace the full `skills/us-undervalued-growth-screener/` directory.
2. Replace `skill-packages/us-undervalued-growth-screener.skill`.
3. Remove stale installed/cached copies of the same skill name.
4. Verify the five runtime entry points with `--version`.
5. Rebuild discovery liquidity from provider average volume or a 20+ session series.
6. Normalize dated annual estimates through `normalize_estimates.py`.
7. Discard v3.3 audits, checkpoints, and snapshots.
8. Run the skill tests, index validation, package-drift checks, and repository CI.

---

## Migration v3.4 → v3.5

### Breaking changes

1. Runtime identity is now `3.5.0 / contract 3.5 / ug-v3.5-multilane-quality-bundle-20260828`.
2. Default deep-dive budget is five and uses multi-lane selection.
3. Candidate metrics must retain `average_volume` and `liquidity_source_ids`.
4. Provider-side share-volume filters prevent a full-listing enumeration claim.
5. Forecast bridges require `construction_method=independent_driver_model` and per-driver provenance with `target_solved=false`.
6. Discrete/YTD/reported TTM cash-flow evidence requires exact support paths.
7. Recent spin-offs and transformative M&A use `corporate_transition`, not `identity.special_case`.
8. Formal eligibility has score, FCF, ROIC, leverage, dilution, low-case, and LOE quality gates. A new `conditional` status is available.
9. Final-three categories are nullable and use category-specific thresholds.
10. Final publication requires `prepublish_audit.py` and `bundle_run_artifacts.py`.

### Candidate migration

Add driver provenance under every year-2/year-3 bridge:

```json
{
  "construction_method": "independent_driver_model",
  "driver_provenance": {
    "revenue": {
      "origin": "market_consensus",
      "source_ids": ["consensus-source"],
      "target_solved": false
    }
  }
}
```

Add exact cash-flow supports to source rows:

```text
financials.cash_flow_periods.<period-end>
financials.ttm_reconstruction.<component>
financials.cash_flow_ttm.reported_ttm
```

### Run migration

Discard v3.4 audits/checkpoints; their fingerprint is intentionally incompatible. Re-run runtime preflight, Broad Screen, candidate verification, strict evaluation, prepublication audit, and bundle generation.

---

## Migration v3.5 → v3.6

v3.6 changes the preferred execution architecture while retaining schema 3 and the contract-3.5 underwriting/evaluation semantics.

### Runtime identity

```text
skill_version       = 3.6.0
schema_version      = 3
contract_revision   = 3.5
runtime_fingerprint = ug-v3.6-claude-code-direct-fmp-20260829
```

Do not reuse v3.5 audits or checkpoints. The evidence schema is compatible, but runtime identity is intentionally different so a cached package cannot be mistaken for the direct-FMP release.

### New preferred path

```bash
export FMP_API_KEY="..."
python3 skills/us-undervalued-growth-screener/scripts/run_pipeline.py \
  --config skills/us-undervalued-growth-screener/assets/claude-code-config.example.json \
  --output-dir reports/us-undervalued-growth-screener
```

The runner keeps bulk FMP responses on disk, uses a persistent SQLite cache, normalizes FY1 estimates, validates 20-day ADDV, builds the four discovery lanes, and prints only a compact run summary. Claude Code then reads selected candidate packets and performs the existing SEC/IR underwriting and strict final sequence.

### Reused central infrastructure

The skill's `fmp_client.py` is generated from the repository-level `scripts/fmp_client/` source of truth. Run the following repository-maintenance commands from the repository root:

<!-- exec: offline -->
```bash
python3 scripts/generate_fmp_client.py
python3 scripts/generate_fmp_client.py --check
```

### New files

- `scripts/fmp_client/specials/garp.py.tmpl`
- generated `skills/us-undervalued-growth-screener/scripts/fmp_client.py`
- `skills/us-undervalued-growth-screener/scripts/run_pipeline.py`
- `skills/us-undervalued-growth-screener/assets/claude-code-config.example.json`
- `skills/us-undervalued-growth-screener/references/claude-code-execution.md`
- `commands/us-undervalued-growth-screen.md`

### Operational changes

- Direct FMP HTTP calls replace bulk FMP MCP calls in Claude Code.
- Adaptive market-cap-band splitting prevents silent company-screener truncation.
- Bulk analyst-estimate and EOD endpoints are attempted first; bounded per-symbol fallbacks remain available.
- Exact liquidity work is allocated by GARP opportunity lane.
- Raw provider payloads are never printed to stdout and should not be loaded into model context.
- The Claude Code default deep-dive commitment is three names.
- `evaluate_candidates.py`, `prepublish_audit.py`, and `bundle_run_artifacts.py` remain the publication gates.
