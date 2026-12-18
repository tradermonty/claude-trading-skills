---
name: trade-hypothesis-ideator
description: >
  Rank trading hypotheses from evidence, design a strategy from a goal, or check a research blueprint.
  Use trade logs, journal snippets or market observations for ranked experiments and kill criteria.
  For requests to combine trading ideas, design entry and exit rules or plan a backtest, draw on
  116 sourced recipes and 66 typed components. Offer an engine-independent research handoff.
---

# Trade Hypothesis Ideator

Choose the path from the request. Work offline. Do not place orders or present a
hypothesis, score or specification check as measured performance.

| Request | Path | Deliver |
|---|---|---|
| Search individual stock mechanisms against past research | Equity search | Ranked, unrated and excluded proposals with history |
| Rank observations or process a structured evidence bundle | Evidence (existing workflow) | 1–5 ranked hypothesis cards |
| Design a strategy from a goal or combine ideas | Explore or Design | One primary design and up to two alternatives, concrete rules for the first experiment and a control |
| Hand a design to an implementer or check an existing specification | Handoff | A separate blueprint, inspection results and unresolved items |

Keep the ordinary evidence workflow independent of the design catalogs. For a
mixed request, carry forward the chosen hypothesis, data limits and original
constraints. Do not invent a trade log or scores to use the design path.

## Equity search

For individual stocks, run from this skill's directory. Both inputs below are
fictional examples. Replace both with your research records before use.

```bash
python3 scripts/equity_search.py --catalog examples/equity_catalog.json \
  --ledger examples/equity_ledger.json --horizon 5 --available prices sector volume
```

Omit filters to inspect all cards. Supply all required fields in `--available`,
an exact session count in `--horizon`, or a family or alias in `--mechanism`
(e.g. `PEAD`). Names ignore case and treat spaces, underscores and hyphens alike.

- Register one family per causal mechanism, including all historical aliases.
  Keep threshold and horizon changes in that family. Use unique variant IDs
  across families. Set parent to an earlier ledger variant or null for a root.
  Describe the signal, counterparty, persistence, resolution, timed control and
  falsifier. Check control executability and point-in-time data manually.
- Duplicate JSON keys and unknown fields are rejected at every level. Each `tested` ledger entry requires a nonempty `seen_periods` list.
- Ledger v1 has one entry per historical variant, parents first. Record seen
  periods (never reuse as holdout), evidence text or null, and blockers.
  A blocked or rejected entry or any outstanding blocker excludes the whole
  family. A tested ID is excluded too. Other proposals in a known family
  are parameter variants. For families absent from the ledger, only the first
  card in catalog order counts as new, even when filters hide it. Review aliases
  manually since the tool cannot detect an unregistered paraphrase.
- Rate each proposal from 0 (least favorable) to 4 (most favorable) for
  evidence, independence, feasibility, sample adequacy, cost efficiency and
  portfolio contribution. Cite a source for numeric evidence. Use null for
  unknowns. History is shown separately and never supplies missing ratings.
  Complete proposals sort by descending equal-weight mean then variant ID.
  Incomplete proposals stay unrated. These priorities are research judgments,
  never performance estimates. The command reads inputs without updating them.

## Evidence workflow

Use Python 3.9+ with PyYAML. Read the original input alongside the extracted
summary. The JSON requires objective, strategy_context, market_context and
constraints. Trade log summaries and journal entries are optional.

1. Normalize the input and extract the evidence.
2. Use `prompts/system_prompt.md` and `prompts/developer_prompt_template.md`
   with `{{evidence_summary}}`. Preserve any constraints omitted from the summary.
3. Apply `prompts/critique_prompt_template.md`. Keep variants used as controls
   within the experiment. Rank distinct hypotheses in Pass 2.

Run these commands from the repository root.

```bash
python3 skills/trade-hypothesis-ideator/scripts/run_hypothesis_ideator.py \
  --input skills/trade-hypothesis-ideator/examples/example_input.json \
  --output-dir reports/

python3 skills/trade-hypothesis-ideator/scripts/run_hypothesis_ideator.py \
  --input skills/trade-hypothesis-ideator/examples/example_input.json \
  --hypotheses reports/raw_hypotheses.json \
  --output-dir reports/
```

Pass 1 writes `evidence_summary.json`. Pass 2 writes `output_bundle.json`
and `hypothesis_report.md` with `pursue`, `park` or `reject`. See the
[hypothesis types](references/hypothesis_types.md) and
[evidence quality guide](references/evidence_quality_guide.md).

For **unlinked evidence cards only**, optional `--export-strategies` uses
the legacy exporter for supported families. It infers rules and may insert
defaults. Inspect `strategies/<candidate_id>/strategy.yaml`, `metadata.json`
and `strategy_exports.json` before use. Never remove a link to enable export.

## Goal-based design

No API keys or additional skills are required. The two lookup and validation
scripts use the Python standard library. Run these commands from this skill's
directory, or use absolute paths to the scripts.

```bash
python3 scripts/ideas.py list --lang en --etf-daily
python3 scripts/ideas.py show T02 V01
python3 scripts/toolkit.py search 'trend volatility'
python3 scripts/toolkit.py show I-RV R-VOL-TARGET
```

1. Extract the user's constraints, incumbent rules, data, horizon, objective
   and benchmark. If unspecified, assume daily US stocks or ETFs, long only,
   no borrowing, derivatives or leveraged products, at most 100% invested.
2. Search the [English index](references/index.md) by purpose. Read the
   specific recipes, linked cards and sources in the [notebook](references/notebook.json).
   The source text is Japanese. Use English by default and honor the user's requested language.
   The ETF daily filter narrows inputs only. Check leverage, instruments and
   actual available fields separately.
3. Choose one main hypothesis and at most one complementary recipe by default.
   Explain the incremental effect and one reason to reject a plausible alternative.
   Use the [mapping](references/recipe-component-map.json) as a guide, then
   check the [component catalog](references/catalog.json) and
   [composition rules](references/composition-rules.md). Use a custom design
   if no recipe fits. Retrieve only relevant records.
4. In Explore, give the best candidate's executable rule, a control, a
   falsifier and the main missing inputs. In Design, apply the
   [research protocol](references/design.md). Define the decision clock,
   sizing cap and zero/missing-input rules even in a short answer.
   Identify each recipe and source, the part retained, changes and limitations.
   Distinguish definitions and published family evidence from the untested rule.

## Handoff

Read the [blueprint contract](references/blueprint-contract.md). Complete
the [template](assets/blueprint-template.json) without reselecting the
hypothesis. Leave results null until measured. The
[synthetic example](examples/blueprint.json) demonstrates two decision clocks.
Run the same check on the **actual saved file** and report readiness, errors,
warnings and the file hash.

```bash
python3 scripts/toolkit.py validate examples/blueprint.json --profile composer --require-ready
```

The JSON is the authoritative specification. If ranked cards are also
requested, link the file via `blueprint_ref` on the corresponding card.
Do not pass a blueprint to the YAML exporter. See
[integration boundaries](references/integration-map.md) for path resolution,
readiness and unsupported conversions. A clean check does not prove data
availability, rule validity or profitability.
