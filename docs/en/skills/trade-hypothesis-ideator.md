---
layout: default
title: "Trade Hypothesis Ideator"
grand_parent: English
parent: Skill Guides
nav_order: 11
lang_peer: /ja/skills/trade-hypothesis-ideator/
permalink: /en/skills/trade-hypothesis-ideator/
---

# Trade Hypothesis Ideator
{: .no_toc }

Rank testable hypotheses from trade logs or market observations. You can also start from a goal, design a strategy and check its research specification without a trading history.

{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/trade-hypothesis-ideator.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/trade-hypothesis-ideator){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Prerequisites

Run the examples from the repository root. The card workflow requires Python 3.9+ and PyYAML (see `skills/trade-hypothesis-ideator/requirements.txt`). Recipe search and blueprint validation use only the standard library. No API keys are required.

## 2. Rank hypotheses from evidence

1. Run `skills/trade-hypothesis-ideator/scripts/run_hypothesis_ideator.py` with `--input` pointing to the evidence bundle and `--output-dir` to a report folder. Pass 1 writes `evidence_summary.json`.
2. Use the prompts in `skills/trade-hypothesis-ideator/prompts/` to generate and critique 1–5 hypotheses, each with an experiment and criteria for rejecting it.
3. Run the same command with `--hypotheses` pointing to the draft cards. Pass 2 writes `output_bundle.json` and `hypothesis_report.md`. The verdicts (`pursue`, `park`, `reject`) express research priority.

## 3. Design a strategy from a goal

For example, ask “Using only daily ETF data, design a test of whether weekly sizing reduces losses beyond a monthly trend rule.” Keep the original goal and constraints. Propose one design and up to two alternatives, with explicit trading rules and a comparison experiment. Use a custom design if no recipe fits.

To browse recipes for daily ETF data and look up sizing components, run

```bash
python3 skills/trade-hypothesis-ideator/scripts/ideas.py list --lang en --etf-daily
python3 skills/trade-hypothesis-ideator/scripts/toolkit.py search volatility
```

Check the required fields, permitted instruments and leverage separately. The English index points to 116 Japanese recipes by ID. A separate English catalog describes 66 components, their roles and units.

## 4. Check a specification before handoff

Save the chosen rules, sources and changes in a standalone `strategy-blueprint/v1` JSON file. Leave unmeasured `results` as `null`. Try the bundled synthetic example, then substitute your own file.

```bash
python3 skills/trade-hypothesis-ideator/scripts/toolkit.py validate skills/trade-hypothesis-ideator/examples/blueprint.json --profile composer --require-ready
```

With these flags, only `ready_for_research` exits successfully. Resolve missing information under `requires_resolution` and correct errors under `invalid`. A successful check does not verify market data, engine support or returns.

If you also need a ranked card, link the specification using `blueprint_ref`. Pass 2 rechecks the relative path and SHA-256 within `--blueprint-dir` (by default, the folder containing the draft cards) and reports the result separately from the ranking.

**YAML export is limited to eligible `pursue` cards.** If any card links to a blueprint, `--export-strategies` blocks export for the whole batch, even if the check passes. Hand off the JSON specification and its review instead.

## 5. Search stock hypotheses against research history

To check whether a stock hypothesis is new, a variant or already blocked, run the following. Both inputs are fictional examples; replace them with your own records.

```bash
python3 skills/trade-hypothesis-ideator/scripts/equity_search.py \
  --catalog skills/trade-hypothesis-ideator/examples/equity_catalog.json \
  --ledger skills/trade-hypothesis-ideator/examples/equity_ledger.json --horizon 5 --available prices sector volume
```

Omit filters to see all cards. `--available` lists the data fields you have, `--horizon` is an exact session count, and `--mechanism` takes a family or alias such as `PEAD`. A blocked or rejected family is excluded. See the skill's SKILL.md for the catalog and ledger format.
