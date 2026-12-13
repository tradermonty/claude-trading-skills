---
layout: default
title: "Cross-Sectional Edge Miner"
grand_parent: English
parent: Skill Guides
nav_order: 102
lang_peer: /ja/skills/cross-sectional-edge-miner/
permalink: /en/skills/cross-sectional-edge-miner/
generated: false
---

# Cross-Sectional Edge Miner

Compare historical US equity rankings on identical monthly cohorts. This experimental tool measures predictive power before portfolio construction.

## Monthly comparison

Supply a checked research_panel 1.0 snapshot. Each observation also needs contemporaneous market_cap and market_close. Record the checker hash before use. Install NumPy and run with Python 3.11+ from the repository root. Set CHECK_HASH to the recorded value.

```bash
python3 skills/cross-sectional-edge-miner/scripts/mine_edges.py --manifest panel/manifest.json --report panel/check.json --check-hash "$CHECK_HASH" --horizon 21 --trials 3
```

Inspect the top quintile versus simple momentum, adjusted rank IC and the incremental IC controlling for momentum. Entry uses the next open. The default 21-session cohorts can overlap. Report all prior trials and costs. An unavailable interval gives no evidence of significance.

[Methodology](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/cross-sectional-edge-miner/references/methodology.md)
