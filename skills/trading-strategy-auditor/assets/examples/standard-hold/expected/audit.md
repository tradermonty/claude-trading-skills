# Trading Strategy Audit: run-unit-001

**Disposition: HOLD**

_research only; not approval to trade_ (trade_authorization: NOT\_AUTHORIZED)

- Requested mode: standard\_audit; achieved mode: standard\_audit
- Manifest: manifest.json sha256 49cc14f2a21b
- Auditor version: 1.0.0
- Strategy: Synthetic Timing Demo 1.0.0

## Blocking reasons

| Floor | Code | Check | Message |
|---|---|---|---|
| HOLD | future\_perturbation\_not\_tested | A2 / future\_perturbation | no perturbation evidence supplied |
| HOLD | perturbation\_coverage\_not\_tested | A2 / perturbation\_coverage | no perturbation evidence supplied |
| HOLD | cost\_stress\_not\_tested | A4 / cost\_stress | a non-negative turnover column is needed on both the strategy and the comparator |
| HOLD | interval\_inconclusive | A5 / paired\_interval | the interval spans the minimum worthwhile improvement; a span over zero is not established, never proof of no effect |
| HOLD | holdout\_reuse\_not\_tested | A6 / holdout\_reuse | no trial ledger with a holdout history supplied |
| HOLD | trial\_count\_not\_tested | A6 / trial\_count | no trial ledger supplied; trials are unknown |
| HOLD | excess\_concentrated | A7 / concentration | the excess is concentrated in a few days or one month |
| HOLD | sensitivity\_variants\_not\_tested | A7 / sensitivity\_variants | no sensitivity evidence supplied |
| HOLD | exposure\_matched\_control\_not\_tested | A8 / exposure\_matched\_control | no exposure\_matched\_control series supplied |

## Checks

| Check | Probe | Class | Status | Origin | Reason |
|---|---|---|---|---|---|
| **A1** Does it reproduce? | | applicable | PASS | independently\_calculated | all required probes passed |
| A1 | calendar\_declared | testability | PASS | independently\_calculated |  |
| A1 | strategy\_series\_verified | testability | PASS | independently\_calculated |  |
| A1 | metrics\_recomputed | testability | PASS | independently\_calculated | CAGR not tested: period\_under\_one\_year |
| A1 | reported\_vs\_recomputed | testability | PASS | independently\_calculated |  |
| A1 | upstream\_inputs\_consistency | optional | NOT\_TESTED |  | no upstream assessment or run, or the strategy series is not verified |
| A1 | upstream\_context | optional | NOT\_TESTED |  | no design review or research plan supplied |
| A1 | replay\_divergence | optional | NOT\_TESTED |  | no replay evidence supplied |
| **A2** Was the decision possible then? | | applicable | NOT\_TESTED | reported | no perturbation evidence supplied |
| A2 | declared\_clock | advancement | PASS | reported | declared and internally consistent; not independently verified |
| A2 | future\_perturbation | advancement | NOT\_TESTED |  | no perturbation evidence supplied |
| A2 | perturbation\_coverage | advancement | NOT\_TESTED |  | no perturbation evidence supplied |
| A2 | timestamp\_trace | optional | NOT\_TESTED |  | no source for a timestamp trace in this version |
| **A3** Was the universe knowable? | | not\_applicable | NOT\_APPLICABLE |  | single instrument universe with a stated justification |
| A3 | dividend\_treatment | advancement | PASS | reported | declared and internally consistent; not independently verified |
| **A4** Could orders have filled? | | applicable | NOT\_TESTED |  | a non-negative turnover column is needed on both the strategy and the comparator |
| A4 | fills\_sanity | optional | NOT\_TESTED |  | no usable fills supplied |
| A4 | trade\_reconciliation | optional | NOT\_TESTED |  | no fills and no trade-level claim |
| A4 | cost\_stress | advancement | NOT\_TESTED |  | a non-negative turnover column is needed on both the strategy and the comparator |
| A4 | price\_availability | optional | NOT\_TESTED |  | no source in this version |
| A4 | capacity | optional | NOT\_TESTED |  | no source in this version |
| A4 | borrow | optional | NOT\_TESTED |  | no source in this version |
| A4 | financing | optional | NOT\_TESTED |  | no source in this version |
| **A5** How uncertain is the benefit? | | applicable | WARN | independently\_calculated | the interval spans the minimum worthwhile improvement; a span over zero is not established, never proof of no effect |
| A5 | paired\_inputs | testability | PASS | independently\_calculated |  |
| A5 | paired\_interval | advancement | WARN | independently\_calculated | the interval spans the minimum worthwhile improvement; a span over zero is not established, never proof of no effect |
| A5 | goal\_measure | advancement | PASS | independently\_calculated |  |
| **A6** How much was searched? | | applicable | NOT\_TESTED |  | no trial ledger supplied; trials are unknown |
| A6 | trial\_count | advancement | NOT\_TESTED |  | no trial ledger supplied; trials are unknown |
| A6 | holdout\_reuse | advancement | NOT\_TESTED |  | no trial ledger with a holdout history supplied |
| A6 | deflated\_sharpe | optional | NOT\_TESTED |  | Deflated Sharpe not tested: a complete trial ledger is needed |
| **A7** Does it survive small changes? | | applicable | NOT\_TESTED | independently\_calculated | no sensitivity evidence supplied |
| A7 | sensitivity\_variants | advancement | NOT\_TESTED |  | no sensitivity evidence supplied |
| A7 | concentration | advancement | WARN | independently\_calculated | the excess is concentrated in a few days or one month |
| A7 | ml\_ablation | optional | NOT\_TESTED |  | no ablation variant supplied |
| A7 | residual\_sensitivity | info | NOT\_TESTED |  | no residual-edge model variants supplied |
| **A8** What explains the gain? | | applicable | NOT\_TESTED |  | no exposure\_matched\_control series supplied |
| A8 | exposure\_matched\_control | advancement | NOT\_TESTED |  | no exposure\_matched\_control series supplied |
| A8 | hindsight\_controls | info | NOT\_TESTED |  | no hindsight control supplied |
| A8 | factor\_tilts | optional | NOT\_TESTED |  | no residual-edge report supplied |
| **A9** When does it work? | | applicable | NOT\_TESTED |  | no stress windows declared |
| A9 | stress\_windows | optional | NOT\_TESTED |  | no stress windows declared |
| A9 | residual\_regimes | info | NOT\_TESTED |  | no residual-edge regime analysis supplied |
| **A10** Does it improve the portfolio? | | not\_applicable | NOT\_APPLICABLE |  | standalone research claim; portfolio contribution out of scope |

## Series validation

All 2 supplied series passed validation.

## Missing evidence

- A2 future\_perturbation (advancement): perturbation\_evidence. no perturbation evidence supplied
- A2 perturbation\_coverage (advancement): perturbation\_evidence. no perturbation evidence supplied
- A4 cost\_stress (advancement): series\_csv. a non-negative turnover column is needed on both the strategy and the comparator
- A6 holdout\_reuse (advancement): trial\_ledger. no trial ledger with a holdout history supplied
- A6 trial\_count (advancement): trial\_ledger. no trial ledger supplied; trials are unknown
- A7 sensitivity\_variants (advancement): sensitivity\_evidence. no sensitivity evidence supplied
- A8 exposure\_matched\_control (advancement): series\_csv. no exposure\_matched\_control series supplied

## Artifacts

| Id | Role | Status | Declared sha256 | Reasons |
|---|---|---|---|---|
| art-strategy | series\_csv | verified | 66ff15fcfc37 |  |
| art-benchmark | series\_csv | verified | c5b617ffd9d6 |  |

## Next actions

- supply\_evidence: future\_perturbation: supply perturbation\_evidence. no perturbation evidence supplied
- supply\_evidence: perturbation\_coverage: supply perturbation\_evidence. no perturbation evidence supplied
- supply\_evidence: cost\_stress: supply series\_csv. a non-negative turnover column is needed on both the strategy and the comparator
- supply\_evidence: holdout\_reuse: supply trial\_ledger. no trial ledger with a holdout history supplied
- supply\_evidence: trial\_count: supply trial\_ledger. no trial ledger supplied; trials are unknown
- supply\_evidence: sensitivity\_variants: supply sensitivity\_evidence. no sensitivity evidence supplied
- supply\_evidence: exposure\_matched\_control: supply series\_csv. no exposure\_matched\_control series supplied

research only; not approval to trade.
