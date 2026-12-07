---
layout: default
title: "Fxmacrodata Calendar"
grand_parent: English
parent: Skill Guides
nav_order: 36
lang_peer: /ja/skills/fxmacrodata-calendar/
permalink: /en/skills/fxmacrodata-calendar/
generated: true
---

# Fxmacrodata Calendar
{: .no_toc }

Fetch official FXMacroData macro release-calendar events for trade planning, macro regime checks, and event-risk filters. Use before CPI, NFP, GDP, PCE, retail sales, PMI, and central-bank decision windows.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/fxmacrodata-calendar.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/fxmacrodata-calendar){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

# FXMacroData Calendar

---

## 2. Prerequisites

- **FXMacroData API key:** Optional. Set `FXMACRODATA_API_KEY` for authenticated endpoints. Public USD calendar rows can be fetched without a key; a keyless response that is not point-in-time safe is returned with a warning on stderr and in `warnings[]`.
- **Other API keys:** None used.
- **Python:** 3.9+ with the standard library only (see `requirements.txt`).
- **Network:** Access to `https://api.fxmacrodata.com/v1`.

---

## 3. Quick Start

```bash
python3 skills/fxmacrodata-calendar/scripts/fetch_calendar.py --currency usd --min-tier 1
```

---

## 4. Workflow

1. Run the calendar script:

   ```bash
   python3 skills/fxmacrodata-calendar/scripts/fetch_calendar.py --currency usd --min-tier 1
   ```

2. Review `events[]` for top-tier releases.

   Treat a nonzero exit as an unverified event-risk state, never as an empty
   calendar. Only a successful response containing `events: []` establishes
   that no matching events were returned. The client accepts results only when
   the response currency matches the request and `data_quality` confirms an
   official, current, non-proxy, non-fallback, timestamp-complete,
   point-in-time-safe source. Each event must include an announcement timestamp
   and a non-empty release identifier. The one exception is a keyless run,
   which accepts `point_in_time_safe: false`, exits 0 and warns on stderr and
   in `warnings[]`. With a key set, that response still fails.

   Check `warnings[]` in the output. It is empty for an analysis-ready
   response. A non-empty list means the events are for event-timing review
   only.

3. Fold the event timing into the trade plan:
   - pause new entries around high-impact releases;
   - reduce leverage or position size;
   - schedule follow-up review after the actual value is available;
   - explain which event and timestamp drove the adjustment.

---

## 5. Resources

**Scripts:**

- `skills/fxmacrodata-calendar/scripts/fetch_calendar.py`
