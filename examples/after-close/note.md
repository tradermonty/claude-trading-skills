# US close review • 2026-11-27 • COMPLETE

Fictional example. Copy locally and replace the dates, sources, readings, levels and checks each session. Keep one note per completed session. Mark it INCOMPLETE while any required evidence is missing.

Reviewed 2026-11-27 at 13:30 America/New_York. XNYS closed at 13:00. The prior close was November 25 because November 26 was a holiday.

| Saved evidence | Prior | Current |
|---|---|---|
| Local inputs | `previous.json` | `current.json` |
| FTD report cutoff | 2026-11-25 | 2026-11-27 |
| Distribution report cutoff | 2026-11-25 | 2026-11-27 |
| Last actual ^GSPC bar | 2026-11-25 final | 2026-11-27 final |
| Last actual ^IXIC bar | 2026-11-25 final | 2026-11-27 final |
| Last actual QQQ bar | 2026-11-25 final | 2026-11-27 final |
| Last actual SPY bar | 2026-11-25 final | 2026-11-27 final |

## What changed

- ^GSPC stayed FTD_CONFIRMED from November 20. First close below the FTD-day low on November 27. Rally low held.
- ^IXIC moved from FTD_WINDOW to FTD_CONFIRMED on November 27. No warning or rally failure.
- QQQ went from two active distribution days to one. November 18 was invalidated on November 27. November 23 remains active.
- SPY stayed at one active day. October 21 expired and November 27 entered the list.

## Optional levels

| Symbol | Source session | Level | Rule | November 27 observation |
|---|---|---:|---|---|
| ^GSPC | 2026-11-20 | 6,150 | Close strictly below FTD-day low warns | Close 6,140 • warning |
| ^GSPC | 2026-11-13 | 6,010 | Intraday low strictly below frozen rally low fails | Low 6,110 • held |

## Human review before the November 30 open

- [ ] Check for revisions to final daily price and volume, especially the early-close volume comparison with November 25.
- [ ] Recheck the ^GSPC warning against both recorded levels and verify the ^IXIC confirmation.
- [ ] Resolve any remaining gaps before carrying the comparison forward. None in the complete example.

If using `incomplete.json`, replace the current column and conclusions. Only the SPY comparison survives. Mark **INCOMPLETE** and carry these checks forward.

- [ ] Refresh the stale ^IXIC bar, then verify both index sessions and regenerate the FTD report.
- [ ] Check QQQ history access, refresh the distribution report and reconcile the active dates. Leave the change unknown if access remains restricted.
