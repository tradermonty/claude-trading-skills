# Learning-loop readiness: numeric evidence

## Catalog proposal and readiness decision (2026-12-25)

Refs #196. PR #1299 proposes the production catalog label for
`trade-performance-coach` and `stockbee-setup-fluency-trainer`. Both are
beta on the base branch at `0eb3943a`. The proposed labels reflect the
automated scores below. Approval of the promotion is pending.

Both proposed entries record all eight axes as `not_verified`. Passing CI
and inclusion in the inventory do not clear any axis. The trainer declares
FMP and reads its API key, so it joins the pinned production review set.
The coach neither declares nor reads a paid data integration. Its exclusion
from this inventory does not waive its own review.

A search of open issue titles, labels and descriptions found no specific
P0/P1 report naming either skill. #496 tracks evidence across the repository.
This check cannot rule out indirectly applicable issues. Keep the live gate
open and repeat the assessment before release. Keep #196 open while the
evidence and maintainer decision are outstanding.

## Historical numeric review

### Scope and evidence

Assessed base: `40ae281` (2026-09-27 UTC). The deterministic reviewer scored
trade-performance-coach 100/100 and stockbee-setup-fluency-trainer 96/100,
with nine tests per skill. The improvement-loop threshold is 90. These are
automated-axis scores, not independent financial or security approval.

Inspection found that NaN risk could yield a within-limit finding, an invalid
maximum could silently fall back to planned risk, and huge integers could raise
conversion overflow. The coach now validates its six consumed numeric fields
before analysis and before any CLI report writes. Zero and numeric strings remain
supported; missing/null values keep existing semantics. Loss counts must be whole
numbers. Invalid numeric evidence returns CLI exit code 2, including multi-input
sources. Existing output files are preserved on this rejection path.

Regressions cover all six fields, nonfinite and negative values, booleans, bad
strings, conversion overflow, fractional loss counts, valid boundaries, null
fallback, extreme finite risk, JSON/YAML input, and existing/new output directories.

## Remaining promotion work

- Report IDs and explicit output names still need a path-safety assessment.
- Multiple source records still use the documented shallow wrapper; validation
  of each source does not implement aggregation.
- Other input structures, boolean semantics, and malformed-file handling need
  a complete instruction/error-contract assessment.
- The trainer has not received a full independent financial/security audit in
  this slice. Its automated score alone does not establish readiness.
- Establish the applicable eight-axis evidence and live high-severity Issue gate
  described in `production-verification.md` before deciding promotion.

The original numeric fix did not change lifecycle or verification metadata. Use `Refs #196`
until both skills meet the complete acceptance criteria.

## Historical review disposition

Plan round 1 rejected score-only promotion and required distinguishing invalid
limits from missing values. Round 2 approved this bounded numeric fix, source-level
validation, output-preservation tests, and explicit remaining gaps. Implementation
review and final command results are recorded in the draft PR.
