---
name: fxmacrodata-calendar
description: Fetch official FXMacroData macro release-calendar events for trade planning, macro regime checks, and event-risk filters. Use before CPI, NFP, GDP, PCE, retail sales, PMI, and central-bank decision windows.
---

# FXMacroData Calendar

Retrieve official-source macro release-calendar events from FXMacroData. Use
this skill when a trade plan needs event timing, confirmed release dates, or a
top-tier macro risk check.

## Prerequisites

- **FXMacroData API key:** Optional. Set `FXMACRODATA_API_KEY` for authenticated endpoints. Public USD calendar rows can be fetched without a key; a keyless response that is not point-in-time safe is returned with a warning on stderr and in `warnings[]`.
- **Other API keys:** None used.
- **Python:** 3.9+ with the standard library only (see `requirements.txt`).
- **Network:** Access to `https://api.fxmacrodata.com/v1`.

## Workflow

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

## Authentication

Set `FXMACRODATA_API_KEY` for authenticated FXMacroData endpoints. Public USD
calendar rows can be fetched without a key.

Without a key, the provider can answer with `data_quality.point_in_time_safe:
false` (for example when the publication time of some rows is unknown). The
script then exits 0, returns the events, prints a `Warning:` line to stderr
and repeats the message in `warnings[]` of the JSON output. The message names
the field and the provider's counts when the response has them
(`unknown_publication_time_count`, `unverified_vintage_count`). Use such
output for event-timing review only. If you need point-in-time-safe data, run
with a key or treat a non-empty `warnings[]` as a failure.

With `FXMACRODATA_API_KEY` set, `point_in_time_safe: false` still fails with
exit 1. Every other unsafe or invalid `data_quality` field fails with exit 1
with or without a key.

The client uses the canonical
`https://api.fxmacrodata.com/v1` endpoint and accepts `--min-tier` values 1,
2, or 3 only. Live calendar responses currently include `market_tier`; the
skill treats it as an extension field and requires integer values 1 through 3
for filtering, although the current `CalendarReleaseRow` OpenAPI schema does
not declare that field.
