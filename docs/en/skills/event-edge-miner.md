---
layout: default
title: "Event Edge Miner"
grand_parent: English
parent: Skill Guides
nav_order: 103
lang_peer: /ja/skills/event-edge-miner/
permalink: /en/skills/event-edge-miner/
generated: false
---

# Event Edge Miner

Study earnings surprises, muted and contrary responses and busy reporting days against same-industry peers.

## Compare cohorts

Use Python 3.11+ and run from the repository root. Add actual session close_at timestamps to the calendar before checking the panel. Set CHECK_HASH to the trusted report hash. Supply the first announced figures and timestamped consensus available before each release.

```bash
python3 skills/event-edge-miner/scripts/mine_events.py --manifest panel/manifest.json --report panel/check.json --check-hash "$CHECK_HASH" --events events.json
```

The study starts at the open after the initial reaction close. Inspect one extra day of delay and cost stresses. Compare 1, 5, 20 and 60 sessions. Review missing forecasts, missing fills, overlapping events and eligible date counts before interpreting the intervals.

Compare `before_open` and `after_close` at the same horizon, entry delay and cost. The event field `release_timing` uses the New York publication time. Releases on non-trading dates form the separate `non_session` group.

[Methodology](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/event-edge-miner/references/methodology.md) · [JSON](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/event-edge-miner/assets/events.json)
