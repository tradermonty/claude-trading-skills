# Learning-loop promotion review

## Coach promotion proposal, 2026-12-27 Pacific

Refs #196. Promote only Trade Performance Coach. Keep the trainer in beta
and leave the issue open. Evidence below covers 00f3e527, including the
shipped coach instructions. Refresh evidence if those inputs change.

| Check | Coach | Trainer |
|---|---|---|
| Deterministic review | 100/100 | 96/100 |
| Skill tests | 426 passed | 326 passed |
| Workflow tests | Trade memory and monthly review | Stockbee fluency |
| Replay | Both variants matched | Both variants matched |

The three replay suites passed 142 tests in total. Offline replays use
recorded human decisions. Both full coach paths check the bundled report
schema. Required-only paths omit the optional coach. The coach performs
local process review without external data, predictions or return claims.
The two inapplicable axes and six passes are recorded in the baseline.

### Coach arithmetic and scope

The integer reference in test_risk_limits_against_integer_hundredths
checks 3,216 pairs of limits and observations against the three R-based
rules. Size becomes critical only above 125%, heat warns above 90% and
becomes critical above 100%, and positive weekly losses breach at the
limit. Planned risk below an explicit maximum can still trigger a warning.
The suggested cap uses the smallest of the available plan, maximum and
0.5R. Tests cover zero, nonfinite values, invalid counts, partial exits,
price contradictions and gaps on both sides of a stop. Prices are compared
within a single record. No currency conversion or calendar return is computed.

### Coach checklist

Codex repeated the [checklist](security-review-checklist.md) for the
current local CLI on macOS and Python 3.12.14. Scope is the files named
in the baseline. This is a repository checklist assessment, not an external
certification. The script delta from fdf31fbf changes phrase matching
and the proposed risk limit. The reviewed I/O implementation is unchanged.

- Credentials and exposure. The helper reads no provider credentials or
  broker configuration. The reports contain private user data and source
  paths. Keep the local output directory and optional stdout private.
- Paths. No shell or subprocess is used. The user selects the directory.
  Report IDs and leaf names are checked. Existing output targets must be
  writable regular files distinct from the input. Files are staged beside
  their targets. Multiple replacements do not form an atomic transaction.
- Inputs and network. No network calls. Checked the bounded JSON/YAML
  loaders, missing-evidence notices, field validators and exit-2 paths
  against the CLI tests. The repository mechanical check returned clean
  and network inapplicable. The paid-provider inventory excludes the coach.
- Dependencies. The dependency check accepted PyYAML, the only nonstandard
  runtime dependency. The JSON-only and absent-YAML cases are tested.
  Windows, simultaneous writers and upstream package internals were outside
  this assessment.

No open skill-specific P0/P1 was identified from issue titles, labels and
bodies on 2026-12-27. #496 tracks repository-wide evidence. Recheck at release.

### Trainer progress and remaining evidence

The shipped schema covers model rows, three report types and eight replay
record types. Tests exercise serialized outputs including the ledger,
abandonment and reveal history. Price coverage reports the last normalized
session per requested symbol and distinguishes missing and old series.
An update with recovered data clears the earlier missing-price error.

Before promotion, review the complete instruction and helper contracts,
including the FMP path. Bind per-record sources and as-of dates across
updates, verify adjustment and stop conventions, evaluate cohort filters
using point-in-time data and costs, and complete the trainer checklist.
Synthetic examples establish behavior only.

## Historical decision, 2026-12-26 (Pacific)

Keep both skills in beta and #196 open. PR #1299 fixes the risk comparisons
and dashboard counts. It does not promote either skill. The table summarizes
review evidence for future assessment. Repeat the applicable checks against
the promotion revision before changing the catalog or production baseline.

The coach previously treated 0.90R against 0.72R and 0.45R against 0.36R
as critical. Both are exactly 25% over their limits and now produce a warning
and REVIEW_REQUIRED on the clean loss fixture. The adjacent value above
0.90R still triggers a critical finding. Heat at exactly 90% of the limit
does not trigger a proximity warning. All 192 coach tests passed locally.
Reassess the financial rules before recording a production pass.

| Verification axis | Trade Performance Coach | Stockbee Setup Fluency Trainer |
|---|---|---|
| Instructions | Passed | Reference schemas for all model book and replay outputs |
| Unit tests | Passed | Demonstrate schema conformance across helpers |
| Workflow contract | Passed | Passed |
| End-to-end replay | Passed | Passed |
| Data provenance | No external data claims | Cover source, as-of and stale inputs across updates |
| Financial logic | Recheck the corrected boundaries at promotion | Review reference price fallbacks and adjustment consistency |
| Empirical validation | No predictive or performance claims | Validate cohort filters point in time with costs |
| Security review | Checklist passed at fdf31fbf, repeat at promotion (see review below) | Pending checklist including the FMP integration |

The [coach checklist review at 62d031d8](https://github.com/tradermonty/claude-trading-skills/commit/2eb11e0dd7792223edb9456ca0e2a2f905404916)
reported failures for incomplete setup and regime evidence, omitted risk
limits, deeply nested inputs, YAML expansion and report ID handling.
The arithmetic changes in #1299 did not clear those findings. Refer to the
linked review for its scope, reviewer and evidence. Keep the production
baseline limited to production skills.

#1328 fixed them. Separate Claude agents that did not write the fixes then
repeated the checklist. Two earlier versions, 944b545c and 507cca75, failed on
input/output. The third review, at fdf31fbf, passed all five dimensions with no
blocking finding. It ran on macOS with Python 3.14.6 and PyYAML 6.0.3, and did
not cover Windows, concurrent writers or PyYAML's own supply chain. The change
that records this result also fixes two of its non-blocking points: chasing a
Morgan stock was not tagged, and the proposed risk cap could exceed the
trader's own limit. That change edits the reviewed script, so the pass does not
carry over to a promotion. Repeat the review at the promotion revision.

The trainer reads an FMP credential and will need to join the production
inventory on promotion. The coach uses local records. Both require the skill-specific
review described in [the checklist](security-review-checklist.md).

The open GitHub issue query covered titles, labels and bodies. No specific
P0 or P1 report against either skill was found. #496 tracks repository-wide
verification gaps and remains relevant. Recheck applicability at release.

## Evidence refresh after #1323 and #1326

The input fixes are on main through #1326, and #1323 changed the coach's loss
wording rules. The recorded commands
were repeated at merge commit b657f59c on 2026-12-26. The coach passed 183 tests,
the trainer 322 and the three replay suites 142. The offline replay matched the
committed outputs. Only axes already marked passed were refreshed. These results predate the boundary correction.

## Earlier trainer workflow checks on 2026-12-26

[CI for 55b35fe3](https://github.com/tradermonty/claude-trading-skills/actions/runs/51981466533)
checked the stricter price loader. The trainer and repository test suites
passed, including the handoff and rollback tests. The [offline replay](https://github.com/tradermonty/claude-trading-skills/actions/runs/51981466533/job/160718979890)
matched the committed outputs for both required-only and full-path runs.
These checks refresh only the trainer's workflow contract and replay evidence.
These checks did not clear the other axes.

## Historical evidence for cda5bb3a

The deterministic reviewer scored the coach 100/100 (103 tests) and the
trainer 96/100 (286 tests), above 90. The three replay suites recorded in
[the baseline](production-verification-baseline.yaml) passed all 142 tests.
The offline golden comparison passed. No live provider or broker was used.

### Coach

The helper consumes five risk quantities in R and one whole loss count.
Prices, trade dates, quantities and conversion rates are not used to
compute monetary outcomes. With planned risk 2R and an explicit cap of 1R,
actual risk of 1R is within the limit. At 1.25R the excess is exactly 25%
and triggers a warning. At 1.26R the excess is 26% and is critical.
With a heat cap of 10R, 9R is exactly 90%, 10R warns and 10.01R breaches.
Loss counts of two, three and four give no drawdown note, warning and
critical respectively. Tests exercise these boundaries, missing limits,
negative and nonfinite inputs, overflow and malformed records.

Both workflow reports now validate against the same schema including
signal-postmortem labels. These labels are preserved without inferring
cash profitability. Repeated input files previously produced a shallow
wrapper. The CLI now requires a single pre-aggregated monthly record.
Names, flags and file errors are checked before writing. Separate report
writes do not provide transactional recovery from disk errors.

### Trainer

The offline fixture excludes the setup day. For entry 100, the next two
sessions reach 110 and 95 and finish at 104. The expected result is +4%
forward return, +10% MFE, -5% MAE and a stop touch at 95 on day one.
Nonfinite results stay pending. Invalid calendar dates and inconsistent
OHLC values stop updates before model book writes. The mixed scenario
fixture now has lows at or below both open and close. The as-of drift
fixture retains a changed close within the high. Neither change alters
the expected decisions.

The fluency replay exercises native ingest, update and summary with a
recorded manual journal gate. The two coach workflows use the optional
coach only on their full paths. Manual decisions remain fixture inputs.
