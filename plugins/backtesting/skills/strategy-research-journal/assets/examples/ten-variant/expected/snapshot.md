# Strategy Research Journal

## Summary

- Journal: jr-ten-variant (Synthetic research journal)
- As of: 2026-06-01T09:42:00Z, last event included: 43
- Log prefix hash: 2c7d64723615b1867d859653e2e609d5110a2b3c727c917725f2a3d2cac432e4
- Later records excluded: 0
- Integrity: ok
- Raw counts are not statistically independent trials.

## Counts

### Momentum tilt (momentum-tilt)

History completeness: complete

| Count | Value |
|---|---|
| Attempted runs | 11 |
| Failed attempts (never scored) | 0 |
| Scored trials | 10 |
| Valid scored trials | 10 |
| Exact replays (verified identical) | 1 |
| Reruns not verified identical | 0 |
| Discarded variants | 9 |
| Scored, not selected, not rejected | 0 |

Budget: declared 12, used 10, remaining 2, over by 0.

By origin: grid_cell=10. Selected: t07.

## Holdout protection

| Holdout | Period | Views | Access known | Freshness | Findings |
|---|---|---|---|---|---|
| ho-2022 | 2022-01-01..2023-12-31 | 1 | yes | used | holdout_used_for_redesign |
| ho-2023 | 2023-07-01..2024-06-30 | 1 | yes | used | holdout_overlaps_seen_period, holdout_used_for_redesign |

- holdout_used_for_redesign on ho-2022: r2
- holdout_overlaps_seen_period on ho-2023: 2023-07-01..2023-12-31 (184 days)
- holdout_used_for_redesign on ho-2023: r2

## Revision diffs

| Revision | Parent | Predeclaration | Changed | Reason | After results | After holdout |
|---|---|---|---|---|---|---|
| r1 | - | before_results | - | - | - | - |
| r2 | r1 | after_results | objective | Drawdown matters more than return after the holdout view | yes | yes |
| r-trend-1 | - | after_results | - | - | - | - |

## Rejections

| Category | Count |
|---|---|
| costs | 3 |
| no_benefit | 2 |
| risk | 2 |
| inconclusive | 1 |
| redundancy | 1 |

Legacy rejections without a recorded reason: 0

| Rejection | Scope | Targets | Category | Reason | Would justify reopening |
|---|---|---|---|---|---|
| rej-t01 | variant | t01 | costs | Rejected on costs grounds in the sample | Reconsider if costs changes materially |
| rej-t02 | variant | t02 | costs | Rejected on costs grounds in the sample | Reconsider if costs changes materially |
| rej-t03 | variant | t03 | costs | Rejected on costs grounds in the sample | Reconsider if costs changes materially |
| rej-t04 | variant | t04 | no_benefit | Rejected on no_benefit grounds in the sample | Reconsider if no_benefit changes materially |
| rej-t05 | variant | t05 | no_benefit | Rejected on no_benefit grounds in the sample | Reconsider if no_benefit changes materially |
| rej-t06 | variant | t06 | risk | Rejected on risk grounds in the sample | Reconsider if risk changes materially |
| rej-t08 | variant | t08 | risk | Rejected on risk grounds in the sample | Reconsider if risk changes materially |
| rej-t09 | variant | t09 | redundancy | Rejected on redundancy grounds in the sample | Reconsider if redundancy changes materially |
| rej-t10 | variant | t10 | inconclusive | Rejected on inconclusive grounds in the sample | Reconsider if inconclusive changes materially |

## Blockers and findings

_none_

| Finding | Severity | Entity | Detail |
|---|---|---|---|
| holdout_used_for_redesign | warning | ho-2022 | r2 |
| holdout_overlaps_seen_period | warning | ho-2023 | 2023-07-01..2023-12-31 (184 days) |
| holdout_used_for_redesign | warning | ho-2023 | r2 |

## Next unresolved question

Was the holdout ho-2022 used for redesign or reused across branches? Decide whether it still counts as validation. (holdout_contamination)

## Timeline

| Seq | Recorded | Occurred | Capture | Type | Entity | Summary | Flags |
|---|---|---|---|---|---|---|---|
| 1 | 2026-06-01T09:00:00Z | 2026-06-01T09:00:00Z | contemporaneous | journal_initialized | jr-ten-variant |  | - |
| 2 | 2026-06-01T09:01:00Z | 2026-05-02 | contemporaneous | family_declared | momentum-tilt | Momentum tilt | backdated |
| 3 | 2026-06-01T09:02:00Z | 2026-05-02 | contemporaneous | history_scope_declared | ev-scope |  | backdated |
| 4 | 2026-06-01T09:03:00Z | 2026-05-02 | contemporaneous | hypothesis_declared | h-momentum | Momentum hypothesis | backdated |
| 5 | 2026-06-01T09:04:00Z | 2026-05-02 | contemporaneous | holdout_declared | ho-2022 |  | backdated |
| 6 | 2026-06-01T09:05:00Z | 2026-05-02 | contemporaneous | revision_declared | r1 |  | backdated |
| 7 | 2026-06-01T09:06:00Z | 2026-05-03 | contemporaneous | alias_added | ev-alias | trend-tilt | backdated |
| 8 | 2026-06-01T09:07:00Z | 2026-05-05 | contemporaneous | trial_registered | t01 |  | backdated |
| 9 | 2026-06-01T09:08:00Z | 2026-05-05 | contemporaneous | run_recorded | BT-2026.05:r1 | scored | backdated |
| 10 | 2026-06-01T09:09:00Z | 2026-05-06 | contemporaneous | trial_registered | t02 |  | backdated |
| 11 | 2026-06-01T09:10:00Z | 2026-05-06 | contemporaneous | run_recorded | BT-2026.05:r2 | scored | backdated |
| 12 | 2026-06-01T09:11:00Z | 2026-05-07 | contemporaneous | trial_registered | t03 |  | backdated |
| 13 | 2026-06-01T09:12:00Z | 2026-05-07 | contemporaneous | run_recorded | BT-2026.05:r3 | scored | backdated |
| 14 | 2026-06-01T09:13:00Z | 2026-05-08 | contemporaneous | trial_registered | t04 |  | backdated |
| 15 | 2026-06-01T09:14:00Z | 2026-05-08 | contemporaneous | run_recorded | BT-2026.05:r4 | scored | backdated |
| 16 | 2026-06-01T09:15:00Z | 2026-05-09 | contemporaneous | trial_registered | t05 |  | backdated |
| 17 | 2026-06-01T09:16:00Z | 2026-05-09 | contemporaneous | run_recorded | BT-2026.05:r5 | scored | backdated |
| 18 | 2026-06-01T09:17:00Z | 2026-05-10 | contemporaneous | trial_registered | t06 |  | backdated |
| 19 | 2026-06-01T09:18:00Z | 2026-05-10 | contemporaneous | run_recorded | BT-2026.05:r6 | scored | backdated |
| 20 | 2026-06-01T09:19:00Z | 2026-05-11 | contemporaneous | trial_registered | t07 |  | backdated |
| 21 | 2026-06-01T09:20:00Z | 2026-05-11 | contemporaneous | run_recorded | BT-2026.05:r7 | scored | backdated |
| 22 | 2026-06-01T09:21:00Z | 2026-05-12 | contemporaneous | trial_registered | t08 |  | backdated |
| 23 | 2026-06-01T09:22:00Z | 2026-05-12 | contemporaneous | run_recorded | BT-2026.05:r8 | scored | backdated |
| 24 | 2026-06-01T09:23:00Z | 2026-05-13 | contemporaneous | trial_registered | t09 |  | backdated |
| 25 | 2026-06-01T09:24:00Z | 2026-05-13 | contemporaneous | run_recorded | BT-2026.05:r9 | scored | backdated |
| 26 | 2026-06-01T09:25:00Z | 2026-05-14 | contemporaneous | trial_registered | t10 |  | backdated |
| 27 | 2026-06-01T09:26:00Z | 2026-05-14 | contemporaneous | run_recorded | BT-2026.05:r10 | scored | backdated |
| 28 | 2026-06-01T09:27:00Z | 2026-05-26 | contemporaneous | holdout_viewed | v1 | final_evaluation | backdated |
| 29 | 2026-06-01T09:28:00Z | 2026-05-27 | contemporaneous | revision_declared | r2 |  | backdated |
| 30 | 2026-06-01T09:29:00Z | 2026-05-28 | contemporaneous | run_recorded | BT-2026.05:r7b | scored | backdated |
| 31 | 2026-06-01T09:30:00Z | 2026-05-29 | contemporaneous | selection_made | s1 |  | backdated |
| 32 | 2026-06-01T09:31:00Z | 2026-05-30 | contemporaneous | variant_rejected | rej-t01 | costs | backdated |
| 33 | 2026-06-01T09:32:00Z | 2026-05-30 | contemporaneous | variant_rejected | rej-t02 | costs | backdated |
| 34 | 2026-06-01T09:33:00Z | 2026-05-30 | contemporaneous | variant_rejected | rej-t03 | costs | backdated |
| 35 | 2026-06-01T09:34:00Z | 2026-05-30 | contemporaneous | variant_rejected | rej-t04 | no_benefit | backdated |
| 36 | 2026-06-01T09:35:00Z | 2026-05-30 | contemporaneous | variant_rejected | rej-t05 | no_benefit | backdated |
| 37 | 2026-06-01T09:36:00Z | 2026-05-30 | contemporaneous | variant_rejected | rej-t06 | risk | backdated |
| 38 | 2026-06-01T09:37:00Z | 2026-05-30 | contemporaneous | variant_rejected | rej-t08 | risk | backdated |
| 39 | 2026-06-01T09:38:00Z | 2026-05-30 | contemporaneous | variant_rejected | rej-t09 | redundancy | backdated |
| 40 | 2026-06-01T09:39:00Z | 2026-05-30 | contemporaneous | variant_rejected | rej-t10 | inconclusive | backdated |
| 41 | 2026-06-01T09:40:00Z | 2026-05-31 | contemporaneous | hypothesis_declared | h-trend | Trend tilt branch | backdated |
| 42 | 2026-06-01T09:41:00Z | 2026-05-31 | contemporaneous | holdout_declared | ho-2023 |  | backdated |
| 43 | 2026-06-01T09:42:00Z | 2026-05-31 | contemporaneous | revision_declared | r-trend-1 |  | backdated |
