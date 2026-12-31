# Optional end-of-session review

The monitor runs independently of the
[Research Shadow Monitoring workflow](https://github.com/tradermonty/claude-trading-skills/blob/main/docs/dev/research-shadow-monitoring.md)
from issue #1361.

1. Advance the clock through session close. Save the final view, committed
   event history, full upstream matrices and market snapshots locally.
   Include the session, versions and observation cutoffs. Preserve missing
   decisions and expiry, even when no charts qualified.
2. Compare the day's expected and observed records using the definitions
   frozen in the registered forward plan. Count an independent episode once.
   Keep watchlist refreshes and changes in rank separate from the plan's
   signal records. An expired candidate can still have been observed earlier.
3. Investigate incomplete coverage before marking a complete no-signal day.
   Record list changes, delayed data and outages as exceptions. Prepare the
   workflow's cumulative `research_shadow/1.0` manifest separately. The
   monitor JSONL alone cannot establish a fill, outcome or registered signal.
4. Keep this demonstration in rehearsal. Formal data requires the existing
   human approval, matching registration and session evidence. The monitor
   never promotes a test or starts a scheduler.
