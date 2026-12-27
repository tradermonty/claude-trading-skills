---
layout: default
title: "Blind Backtest Replication"
grand_parent: English
parent: Skill Guides
nav_order: 108
lang_peer: /ja/skills/blind-backtest-replication/
permalink: /en/skills/blind-backtest-replication/
generated: false
---

# Blind Backtest Replication
{: .no_toc }

Compare a frozen independent implementation with the author’s backtest after all reviewers submit. Identify the first mismatch and export A1 replay evidence.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/blind-backtest-replication.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/blind-backtest-replication){: .btn .fs-5 .mb-4 .mb-md-0 }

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
python3 skills/blind-backtest-replication/scripts/replicate.py demo \
  --output-dir reports/blind-demo
```

## 4. How it works

The coordinator prepares two packets. Each reviewer receives only the instructions, specification and inputs in `reviewer/`. After verifying the packet digest, each reviewer works independently. The coordinator freezes both submissions before the comparison role opens the reference results.

## 5. A useful check

Open `comparison/report.json`. Ada reproduces the reference. Ben records one share instead of two on January 6, even though both NAV series end at 1,008. The first difference is in the order, before any fill.

## 6. Reading the result

Compare `trace_status` with the NAV evidence. A matching NAV check can coexist with a different order. Review any limitations on independence before interpreting the result.

## 7. Good practice

Distribute only the reviewer packet. Store its digest and the first submission receipts outside the working directory. Separate file access and session histories yourself. A local digest cannot establish who opened a file.

## 8. Auditor handoff

The demo writes `comparison/ada/manifest.json`. Supply that file to the auditor as its manifest. Check A1 replay divergence alongside the trace report. Four return observations are too few for a conclusion about performance.

## 9. Troubleshooting

If comparison stops, check for a missing submission, modified file or mismatched packet digest. Preserve the first attempt and record a revision separately.

## 10. Reference

[Input formats and CLI](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/blind-backtest-replication/SKILL.md) · [Sample data](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/blind-backtest-replication/assets) · [Trading Strategy Auditor]({{ '/en/skills/trading-strategy-auditor/' | relative_url }})
