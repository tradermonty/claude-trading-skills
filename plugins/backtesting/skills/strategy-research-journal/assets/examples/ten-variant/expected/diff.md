# Revision diff: r1 to r2

- As of: 2026-06-01T09:42:00Z (last event included: 43)
- Predeclaration: from before_results, to after_results
- After results were seen: yes. After a holdout view: yes.
- Changed classes: objective
- Reason: Drawdown matters more than return after the holdout view
- Triggering events: ev-view-v1
- Affected trials: t01, t02, t03, t04, t05, t06, t07, t08, t09, t10
- Declared kinds mismatch: no

| Path | Class | Before | After |
|---|---|---|---|
| objective.direction | objective | higher_is_better | lower_is_better |
| objective.primary_metric | objective | cagr | max_drawdown |
