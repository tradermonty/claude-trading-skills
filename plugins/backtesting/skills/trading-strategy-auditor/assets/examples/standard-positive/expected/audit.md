# Trading Strategy Audit: run-unit-001

**Disposition: SHADOW\_REVIEW\_CANDIDATE**

_research only; not approval to trade_ (trade_authorization: NOT\_AUTHORIZED)

- Requested mode: standard\_audit; achieved mode: standard\_audit
- Manifest: manifest.json sha256 994bee55a421
- Auditor version: 1.0.0
- Strategy: Synthetic Timing Demo 1.0.0

## Blocking reasons

None.

## Checks

| Check | Probe | Class | Status | Origin | Reason |
|---|---|---|---|---|---|
| **A1** Does it reproduce? | | applicable | PASS | imported, independently\_calculated | all required probes passed |
| A1 | calendar\_declared | testability | PASS | independently\_calculated |  |
| A1 | strategy\_series\_verified | testability | PASS | independently\_calculated |  |
| A1 | metrics\_recomputed | testability | PASS | independently\_calculated | CAGR not tested: period\_under\_one\_year |
| A1 | reported\_vs\_recomputed | optional | NOT\_TESTED |  | no reported series metric to compare |
| A1 | upstream\_assessment | optional | PASS | imported |  |
| A1 | upstream\_inputs\_consistency | optional | PASS | independently\_calculated |  |
| A1 | upstream\_context | optional | NOT\_TESTED |  | no design review or research plan supplied |
| A1 | replay\_divergence | optional | NOT\_TESTED |  | no replay evidence supplied |
| A1 | upstream\_score\_only | info | PASS | imported | the upstream quality\_score, verdict and any DEPLOY decision are scores, not approval; they never change this audit's status |
| **A2** Was the decision possible then? | | applicable | PASS | imported, reported | all required probes passed |
| A2 | declared\_clock | advancement | PASS | reported | declared and internally consistent; not independently verified |
| A2 | future\_perturbation | advancement | PASS | imported |  |
| A2 | perturbation\_coverage | advancement | PASS | imported |  |
| A2 | timestamp\_trace | optional | NOT\_TESTED |  | no source for a timestamp trace in this version |
| **A3** Was the universe knowable? | | not\_applicable | NOT\_APPLICABLE |  | single instrument universe with a stated justification |
| A3 | dividend\_treatment | advancement | PASS | reported | declared and internally consistent; not independently verified |
| **A4** Could orders have filled? | | applicable | PASS | independently\_calculated | all required probes passed |
| A4 | fills\_sanity | optional | NOT\_TESTED |  | no usable fills supplied |
| A4 | trade\_reconciliation | optional | NOT\_TESTED |  | no fills and no trade-level claim |
| A4 | cost\_stress | advancement | PASS | independently\_calculated |  |
| A4 | price\_availability | optional | NOT\_TESTED |  | no source in this version |
| A4 | capacity | optional | NOT\_TESTED |  | no source in this version |
| A4 | borrow | optional | NOT\_TESTED |  | no source in this version |
| A4 | financing | optional | NOT\_TESTED |  | no source in this version |
| **A5** How uncertain is the benefit? | | applicable | PASS | independently\_calculated | all required probes passed |
| A5 | paired\_inputs | testability | PASS | independently\_calculated |  |
| A5 | paired\_interval | advancement | PASS | independently\_calculated |  |
| A5 | goal\_measure | advancement | PASS | independently\_calculated |  |
| **A6** How much was searched? | | applicable | PASS | imported, independently\_calculated | all required probes passed |
| A6 | trial\_count | advancement | PASS | imported |  |
| A6 | holdout\_reuse | advancement | PASS | imported |  |
| A6 | deflated\_sharpe | optional | PASS | independently\_calculated | no min\_dsr declared; the value is reported only |
| **A7** Does it survive small changes? | | applicable | PASS | imported, independently\_calculated | all required probes passed |
| A7 | sensitivity\_variants | advancement | PASS | imported |  |
| A7 | concentration | advancement | PASS | independently\_calculated |  |
| A7 | ml\_ablation | optional | PASS | imported | an ablation variant was supplied; its result is shown in sensitivity\_variants |
| A7 | residual\_sensitivity | info | PASS | imported | residual-edge model variants \(from an upstream file, not trusted\): ff3: BASELINE\_EXPLAINED |
| **A8** What explains the gain? | | applicable | PASS | imported, independently\_calculated | all required probes passed |
| A8 | exposure\_matched\_control | advancement | PASS | independently\_calculated |  |
| A8 | hindsight\_controls | info | NOT\_TESTED |  | no hindsight control supplied |
| A8 | factor\_tilts | optional | PASS | imported |  |
| **A9** When does it work? | | applicable | PASS | imported, independently\_calculated | all required probes passed |
| A9 | stress\_windows | optional | PASS | independently\_calculated |  |
| A9 | residual\_regimes | info | PASS | imported | residual-edge regimes \(from an upstream file, not trusted\): vol=high n=80 ADEQUATE |
| **A10** Does it improve the portfolio? | | not\_applicable | NOT\_APPLICABLE |  | standalone research claim; portfolio contribution out of scope |

- A2 future\_perturbation tested inputs: \["close\_price"\]; untested inputs: none

## Series validation

All 3 supplied series passed validation.

## Missing evidence

None.

## Artifacts

| Id | Role | Status | Declared sha256 | Reasons |
|---|---|---|---|---|
| art-strategy | series\_csv | verified | b619ddd55c11 |  |
| art-benchmark | series\_csv | verified | 145ee507c230 |  |
| art-control | series\_csv | verified | 87a82819b81e |  |
| ledger | trial\_ledger | verified | 30f59cf30ed3 |  |
| per | perturbation\_evidence | verified | 4f7212cb6edc |  |
| sen | sensitivity\_evidence | verified | 65404ad39abd |  |
| be | upstream\_report | verified | f121b89c731c |  |
| res | upstream\_report | verified | 803b03149cf2 |  |

## Next actions

- human\_review: Recommend human review for prospective paper observation only. This is not approval to trade.

research only; not approval to trade.
