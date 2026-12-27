---
layout: default
title: "Lookahead Bias Tester"
grand_parent: English
parent: Skill Guides
nav_order: 109
lang_peer: /ja/skills/lookahead-bias-tester/
permalink: /en/skills/lookahead-bias-tester/
generated: false
---

# Lookahead Bias Tester
{: .no_toc }

Check whether removing or changing future data alters earlier decisions, orders or NAV. Report untested inputs and export A2 perturbation evidence.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/lookahead-bias-tester.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/lookahead-bias-tester){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

Use the fictional five-session study `demo-1330` to check the result by hand. Start with USD 1,000. At the first 16:00 New York close above 99, schedule a two-share purchase of DEMO. It fills at 100 the next session. With no fees and closes of 100, 101, 102, 103 and 104, the daily NAV is **1,000 → 1,002 → 1,004 → 1,006 → 1,008**.

## 2. Prerequisites

Run from the repository root with Python and a fresh output directory. The example uses only the standard library and synthetic data.

## 3. Quick start

<!-- exec: offline -->
```bash
python3 skills/lookahead-bias-tester/scripts/lookahead.py \
  --manifest skills/lookahead-bias-tester/assets/example.json \
  --output-dir reports/lookahead-demo
```

## 4. How it works

Repeat the frozen run first. Then remove later observations and, in a separate run, change their values. At each cutoff compare observable selections, decisions, orders, weights and NAV against the baseline.

## 5. A useful check

The example uses two cutoffs and one price input. Look for four comparisons in `report.json`. All four should pass. A centered moving average that reads future rows can change an older signal and produce a first difference.

## 6. Reading the result

Read the status, earliest change and untested inputs together. A missing rerun leaves coverage incomplete. A baseline that changes on repeat must be resolved before attributing differences to future data.

## 7. Good practice

For another strategy, prepare the rerun requests with `--prepare`. Refit transformations within each permitted window in your own trusted runner. Return its records with `--responses`. Freeze the seed, publication times and input versions before comparison.

## 8. Auditor handoff

Use `artifacts.json` to add the exported A2 files to a matching manifest. Keep the full report for changes near a cutoff that the daily evidence format cannot express. A passing test covers only the declared inputs and windows.

## 9. Troubleshooting

If the replay fails to align, check timestamps, offsets, response hashes and seed. Mark unknown publication timing as unverified. A missing input must not be counted as a successful test.

## 10. Reference

[Input formats and CLI](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/lookahead-bias-tester/SKILL.md) · [Sample data](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/lookahead-bias-tester/assets) · [Trading Strategy Auditor]({{ '/en/skills/trading-strategy-auditor/' | relative_url }})
