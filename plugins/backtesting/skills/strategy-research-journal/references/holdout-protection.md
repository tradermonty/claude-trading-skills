# Holdout Protection

The journal remembers which validation data has already been seen, so a renamed branch cannot reset that history.

## Seen periods

For a hypothesis, the seen periods are the union of:

- the data period of every scored run on its revisions;
- the periods of its `holdout_viewed` events;
- the periods inherited from `parent_hypothesis_id` ancestors and from `pivoted` sources.

Aliases resolve to the same entity. The family is the union over its hypotheses and their ancestors. Periods merge as closed date intervals.

**Lineages are resolved to each member's own family and form one pool.** A pivot may move a hypothesis into another family. Parent links and pivot decisions join hypotheses into a connected lineage, in either direction. The scored, viewed and unknown periods of every hypothesis in the family's connected lineage, in whatever family it lives, count against the family's holdouts in the overlap, access-count and freshness checks. Ancestors appear as `inherited` seen periods of a hypothesis. Moving to a new family therefore never resets what was seen, and a view made in a descendant family counts for a new sibling hypothesis back in the source family. Families that are not connected by a parent link or a pivot stay independent. Counts, budget and completeness stay each family's own.

Holdout protection is monotonic in the log: once a period has been seen, no later write makes it unseen. A retracted pivot keeps its link, and so does every superseded version of a corrected pivot, so correcting a pivot to point elsewhere never drops the old edge. The holdouts of the lineage carry the info findings `pivot_retracted_seen_periods_kept` and `pivot_corrected_seen_periods_kept` with the pivot IDs.

The same holds for views and runs. A correction of a `holdout_viewed` event records the new view and keeps the old one: the period of every version, superseded or retracted, stays seen and the view is still counted once. Affected holdouts carry the info finding `view_corrected_or_retracted_seen_periods_kept`. Scored-run periods of superseded versions and of retracted runs stay seen in the same way.

The guarantee covers every kind of write that can change what a family has seen:

- `pivoted` decisions and `hypothesis_declared` parent links: every version of each keeps its lineage edge;
- `holdout_viewed`: every version, superseded or retracted, keeps its period;
- `run_recorded`: every version of a scored run, and a retracted run, keeps its period;
- `trial_registered`: every version keeps its declared `data_period`, and its `revision_id` in every version keeps the trial in each hypothesis it was ever registered under;
- `revision_declared`: every version keeps its `hypothesis_id`;
- `hypothesis_declared`: every version keeps its `family_id`.

Seen-period, lineage and holdout computations therefore use membership over every version: an entity contributes its seen periods to every family it has ever belonged to. Counts, selections and snapshot lists keep using current membership. The holdouts of the lineage carry the info finding `membership_corrected_seen_periods_kept` when a corrected trial, revision or hypothesis left the lineage, and `trial_period_corrected_seen_periods_kept` when a corrected trial or run period is still counted next to its replacement.

**Retraction never cuts a lineage.** The lineage walk also passes through retracted hypotheses, and retracting a hypothesis that any version of a pivot or parent link still names is refused with `retraction_has_dependents`.

**Membership is deliberately time-blind.** An entity or pivot edge that was ever misfiled links those families for seen-period purposes, even if the correction came right after. This can mark unrelated holdouts `used`. It never marks a seen holdout `fresh`, and bounding it in time would risk under-counting again. The info findings `membership_corrected_seen_periods_kept` and `pivot_corrected_seen_periods_kept` appear on exactly those holdouts, so the reason is visible. To avoid the overreach, declare a new holdout or family instead of correcting.

**The cost of a typo.** Widening a period by mistake cannot be undone. Once a period is seen, it stays seen, whatever correction or retraction follows. This is the intended cost of the monotonic guarantee: a holdout that was possibly touched is never reported as fresh again. Record the correct period as a new version and read the kept findings as the explanation.

A scored run or a view **without a period** is an `unknown_period` record. It overlaps every holdout in the family, and an ancestor's unknown record overlaps every holdout of the destination.

## Findings

For the redesign check, a correction that changes a revision's `content` counts at the sequence of that change, including for the initial revision. Editing only the reason leaves that sequence unchanged. Each version of a view contributes its own period at the sequence when it was recorded.

| Code | Condition |
|---|---|
| `holdout_overlaps_seen_period` | partial overlap with periods seen in the family, excluding views of this holdout. Reports the interval and the day count |
| `holdout_contained_in_seen_period` | the holdout lies fully inside seen periods |
| `holdout_overlap_unknown` | an `unknown_period` run or view exists in the family |
| `holdout_reused_across_branches` | viewed by two or more distinct hypotheses |
| `holdout_used_for_redesign` | a view with purpose `redesign`, or a revision or pivot triggered by, or recorded after, a view of an overlapping holdout in the same lineage. The lineage test uses ancestry and record order (`seq`), so a pivot or revision after a view is flagged even when `triggering_event_ids` is omitted. A pivot is judged against the lineage of its destination, which includes its source, across families |
| `pivot_retracted_seen_periods_kept` | info: a retracted pivot links into the lineage; its seen periods are kept |
| `pivot_corrected_seen_periods_kept` | info: an earlier version of a corrected pivot linked into the lineage; its seen periods are kept |
| `membership_corrected_seen_periods_kept` | info: a trial, revision or hypothesis moved out of the lineage by a correction; its seen periods are kept |
| `trial_period_corrected_seen_periods_kept` | info: a corrected trial or run period is still counted next to the new one |
| `view_corrected_or_retracted_seen_periods_kept` | info: a view was corrected or retracted; the periods of every version stay seen |
| `holdout_viewed_repeatedly` | more than one view of overlapping periods |

## Access count and freshness

`access_count_journal` counts distinct view IDs in the family's connected lineage that overlap the holdout period. A view naming a holdout uses its role at the time of that view version, even when the view supplies an explicit period. Correcting the role later preserves earlier access counts. Views without a holdout ID count by period, and an unknown period overlaps every holdout.

A `validation` view marks the period as seen without increasing the holdout access count. For example, a validation period viewed once shows `used` with zero holdout accesses. Changing its role to `holdout` leaves that earlier view classified as validation. A new view after the change counts as one holdout access.

`access_known` holds only when:

1. the family's `holdout_access_completeness` is `complete`;
2. no view lacks a period;
3. no scored run in the family lacks a data period;
4. every family in the lineage also declares `holdout_access_completeness` `complete` (reason `lineage_holdout_access_not_declared_complete`, which also covers descendant families). Declare the history scope of a new family before pivoting into it; an undeclared family in the lineage leaves every holdout of the lineage `unknown` at best.

Freshness:

- `fresh` requires known access, no overlapping views and no overlap or reuse findings.
- `used` means at least one view overlaps the period, including a validation view, or a reuse finding exists.
- Other cases are `unknown`.

Missing history never yields `fresh`. To make access known again, supersede the view or run with a correction that carries a period.

## Views that name a holdout and a period

A `holdout_viewed` event that gives both `holdout_id` and `period` must be consistent: a `period` that does not overlap the named holdout is rejected (`view_period_outside_holdout`). A **partial** overlap is accepted and the stated `period` is what counts as seen, in the seen periods and in the overlap checks of every holdout it touches. The named holdout still records the access, and the view is not an overlap finding for its own holdout. A view with only a `holdout_id` covers the holdout's whole period **as it was when the view was recorded**. The period is resolved from the holdout version in effect at each view version's `seq`, so a later correction of the holdout never moves or erases what was seen. A view named only by `holdout_id` is resolved at view time: moving that holdout's period later leaves the old period seen and the moved holdout's new period unseen. A correction of a holdout period that would leave an earlier view with an explicit `period` disjoint from it is rejected (`correction_breaks_dependent`).

## Seen-period inheritance

Pivots are decision edges. They can neither create nor break a lineage cycle, but the walk follows them, with a visited set, so seen periods flow from the old hypothesis to the new one, across families as well.
