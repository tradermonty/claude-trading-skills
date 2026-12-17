# Holdout Protection

The journal remembers which validation data has already been seen, so a renamed branch cannot reset that history.

## Seen periods

For a hypothesis, the seen periods are the union of:

- the data period of every scored run on its revisions;
- the periods of its `holdout_viewed` events;
- the periods inherited from `parent_hypothesis_id` ancestors and from `pivoted` sources.

Aliases resolve to the same entity. The family is the union over its hypotheses. Periods merge as closed date intervals.

A scored run or a view **without a period** is an `unknown_period` record. It overlaps every holdout in the family.

## Findings

| Code | Condition |
|---|---|
| `holdout_overlaps_seen_period` | partial overlap with periods seen in the family, excluding views of this holdout. Reports the interval and the day count |
| `holdout_contained_in_seen_period` | the holdout lies fully inside seen periods |
| `holdout_overlap_unknown` | an `unknown_period` run or view exists in the family |
| `holdout_reused_across_branches` | viewed by two or more distinct hypotheses |
| `holdout_used_for_redesign` | a view with purpose `redesign`, or a revision or pivot triggered by, or recorded after, a view of an overlapping holdout in the same lineage |
| `holdout_viewed_repeatedly` | more than one view of overlapping periods |

## Access count and freshness

`access_count_journal` counts effective `holdout_viewed` events of the family that overlap the holdout period: views that name a `holdout_id`, views that give only a period, and views of unknown period. Views of a `validation` role holdout are still seen periods but do not count as holdout access.

`access_known` holds only when:

1. the family's `holdout_access_completeness` is `complete`;
2. no view lacks a period;
3. no scored run in the family lacks a data period.

Freshness:

- `fresh` only if access is known, the count is 0 and no overlap or unknown-overlap finding exists;
- `used` if the count is at least 1 or a reuse finding exists;
- otherwise `unknown`.

Missing history never yields `fresh`. To make access known again, supersede the view or run with a correction that carries a period.

## Seen-period inheritance

Pivots are decision edges. They can neither create nor break a lineage cycle, but the walk follows them, with a visited set, so seen periods flow from the old hypothesis to the new one.
