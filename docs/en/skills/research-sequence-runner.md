---
layout: default
title: "Research Sequence Runner"
grand_parent: English
parent: Skill Guides
nav_order: 122
lang_peer: /ja/skills/research-sequence-runner/
permalink: /en/skills/research-sequence-runner/
generated: false
---

# Research Sequence Runner
{: .no_toc }

An overnight strategy study stops halfway through. Which results are safe to reuse? Check the journal, inspect the frozen candidate and resume without issuing a second final request.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/research-sequence-runner.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/research-sequence-runner){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

## 1. Choose an entry point

Use the experimental runner for an offline comparison under a fixed budget. You can still run each underlying skill independently.

| Starting point | Route | Example question |
|---|---|---|
| Net return series | `pool` | Would a 10% allocation to a new strategy help after reducing the existing equity sleeve? |
| Daily signal study | `genetic` | Do any of the genetic or random finalists survive small changes to holding time? |
| Frozen rule | `frozen` | Can an independent rerun reproduce the baseline and both neighboring parameters? |

## 2. Install the bundle

Use Python 3.9+ and the full backtesting plugin or repository checkout. The standalone package needs seven installed siblings in the [sequence contract](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/research-sequence-runner/references/sequence.md). No provider account is needed. Use a local disk with reliable locking.

## 3. Gather the evidence

Keep a single research journal across related hypotheses. Prepare a quality assessment, versioned inputs, costs, comparator, ordered periods, budgets and decision criteria. Keep the final dataset with the evaluator. Supply only its SHA-256 fingerprint. An earlier inspection remains part of the history after a rename.

## 4. Try the fictional study

From the repository root, use a new example directory. The first command writes the example configuration, a separate fictional journal and an existing moving-average rule.

```bash
python3 skills/research-sequence-runner/scripts/rs_demo.py prepare --directory reports/sequence-example
python3 skills/research-sequence-runner/scripts/sequence.py plan --sequence reports/sequence-example/sequence.json --journal reports/sequence-example/journal --work-dir reports/sequence-example/work
python3 skills/research-sequence-runner/scripts/sequence.py run --work-dir reports/sequence-example/work
python3 skills/research-sequence-runner/scripts/sequence.py status --work-dir reports/sequence-example/work
```

## 5. Review the checkpoint

The baseline and two nearby lengths consume three of four runs. Review `work/decisions.jsonl` for exclusions, then `work/freeze.json` for the selected candidate and costs. At `WAITING_FOR_RELEASE` the final period is still sealed. If every candidate is eliminated, the study stops at `NO_SURVIVORS`.

## 6. Release the fictional example

For this example only, replace `REVIEWED_DIGEST` with the exact `claim_sha256` from status after reviewing the claim. The journal records a view before the request is issued. The example responder generates the separate final observations and verifies their fingerprint.

```bash
python3 skills/research-sequence-runner/scripts/sequence.py resume --work-dir reports/sequence-example/work --release REVIEWED_DIGEST
python3 skills/research-sequence-runner/scripts/rs_demo.py respond --directory reports/sequence-example
python3 skills/research-sequence-runner/scripts/sequence.py resume --work-dir reports/sequence-example/work --result reports/sequence-example/response.json
```

## 7. Read the decision

The expected result is **AUDITED / HOLD**, with four charged runs and one recorded final view. The example omits independent replay and other evidence. Inspect `work/audit/audit.json` for the auditor’s full reasons. Exit code zero means the report was produced.

## 8. Recover after interruption

Run `status` before trusting a previously written report. Use `resume` without extra arguments for a saved result awaiting acknowledgement. Supply only the original replies on `WAITING_FOR_INPUT`. If the journal shows a view but request delivery is uncertain, the runner stops for reconciliation. Never repeat final access to reconstruct an output.

## 9. Prepare a real study

Review the [input formats and examples](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/research-sequence-runner/references/routes.md) and [journal requirements](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/research-sequence-runner/references/journal.md). Keep the original files and work directory. A controlled external evaluator must enforce the locked strategy and one request per run. Preserve the history if you change any assumptions.

## 10. Respect the audit boundary

Use the [audit handoff](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/research-sequence-runner/references/audit.md) to inspect missing evidence, blockers and the original disposition. Only a clean `SHADOW_REVIEW_CANDIDATE` with human review enabled can be considered for a separate forward-test design review. This tool never starts observation or trading.
