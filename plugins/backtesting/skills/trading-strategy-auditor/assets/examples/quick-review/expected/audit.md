# Trading Strategy Audit: run-unit-001

**Disposition: INSUFFICIENT\_EVIDENCE**

_research only; not approval to trade_ (trade_authorization: NOT\_AUTHORIZED)

- Requested mode: quick\_review; achieved mode: quick\_review
- Manifest: manifest.json sha256 3d4477d6432b
- Auditor version: 1.0.0
- Strategy: Synthetic Timing Demo 1.0.0

## Blocking reasons

| Floor | Code | Check | Message |
|---|---|---|---|
| INSUFFICIENT\_EVIDENCE | calendar\_declared\_not\_tested | A1 / calendar\_declared | no calendar declared; gap and coverage probes cannot run |
| INSUFFICIENT\_EVIDENCE | metrics\_recomputed\_not\_tested | A1 / metrics\_recomputed | strategy series not verified |
| INSUFFICIENT\_EVIDENCE | reported\_vs\_recomputed\_not\_tested | A1 / reported\_vs\_recomputed | strategy series not verified; reported metrics stay reported-only |
| INSUFFICIENT\_EVIDENCE | strategy\_series\_verified\_not\_tested | A1 / strategy\_series\_verified | no strategy series supplied |
| INSUFFICIENT\_EVIDENCE | paired\_inputs\_not\_tested | A5 / paired\_inputs | declared comparator series not supplied |
| INSUFFICIENT\_EVIDENCE | quick\_review\_only |  | Quick Review alone cannot advance a strategy; supply the listed evidence files. |
| HOLD | future\_perturbation\_not\_tested | A2 / future\_perturbation | no perturbation evidence supplied |
| HOLD | perturbation\_coverage\_not\_tested | A2 / perturbation\_coverage | no perturbation evidence supplied |
| HOLD | dividend\_treatment\_not\_tested | A3 / dividend\_treatment | no strategy series supplied; total\_return treatment cannot be compared |
| HOLD | cost\_stress\_not\_tested | A4 / cost\_stress | strategy and comparator series are not verified and aligned |
| HOLD | goal\_measure\_not\_tested | A5 / goal\_measure | inputs for the return goal measure are missing or not verified |
| HOLD | paired\_interval\_not\_tested | A5 / paired\_interval | paired inputs are not verified, so no interval was computed |
| HOLD | holdout\_reuse\_not\_tested | A6 / holdout\_reuse | no trial ledger with a holdout history supplied |
| HOLD | trial\_count\_not\_tested | A6 / trial\_count | no trial ledger supplied; trials are unknown |
| HOLD | concentration\_not\_tested | A7 / concentration | strategy and comparator series are not verified and aligned |
| HOLD | sensitivity\_variants\_not\_tested | A7 / sensitivity\_variants | no sensitivity evidence supplied |
| HOLD | exposure\_matched\_control\_not\_tested | A8 / exposure\_matched\_control | no exposure\_matched\_control series supplied |

## Checks

| Check | Probe | Class | Status | Origin | Reason |
|---|---|---|---|---|---|
| **A1** Does it reproduce? | | applicable | NOT\_TESTED |  | no calendar declared; gap and coverage probes cannot run |
| A1 | calendar\_declared | testability | NOT\_TESTED |  | no calendar declared; gap and coverage probes cannot run |
| A1 | strategy\_series\_verified | testability | NOT\_TESTED |  | no strategy series supplied |
| A1 | metrics\_recomputed | testability | NOT\_TESTED |  | strategy series not verified |
| A1 | reported\_vs\_recomputed | testability | NOT\_TESTED |  | strategy series not verified; reported metrics stay reported-only |
| A1 | upstream\_inputs\_consistency | optional | NOT\_TESTED |  | no upstream assessment or run, or the strategy series is not verified |
| A1 | upstream\_context | optional | NOT\_TESTED |  | no design review or research plan supplied |
| A1 | replay\_divergence | optional | NOT\_TESTED |  | no replay evidence supplied |
| **A2** Was the decision possible then? | | applicable | NOT\_TESTED | reported | no perturbation evidence supplied |
| A2 | declared\_clock | advancement | PASS | reported | declared and internally consistent; not independently verified |
| A2 | future\_perturbation | advancement | NOT\_TESTED |  | no perturbation evidence supplied |
| A2 | perturbation\_coverage | advancement | NOT\_TESTED |  | no perturbation evidence supplied |
| A2 | timestamp\_trace | optional | NOT\_TESTED |  | no source for a timestamp trace in this version |
| **A3** Was the universe knowable? | | not\_applicable | NOT\_APPLICABLE |  | single instrument universe with a stated justification |
| A3 | dividend\_treatment | advancement | NOT\_TESTED |  | no strategy series supplied; total\_return treatment cannot be compared |
| **A4** Could orders have filled? | | applicable | NOT\_TESTED |  | strategy and comparator series are not verified and aligned |
| A4 | fills\_sanity | optional | NOT\_TESTED |  | no usable fills supplied |
| A4 | trade\_reconciliation | optional | NOT\_TESTED |  | no fills and no trade-level claim |
| A4 | cost\_stress | advancement | NOT\_TESTED |  | strategy and comparator series are not verified and aligned |
| A4 | price\_availability | optional | NOT\_TESTED |  | no source in this version |
| A4 | capacity | optional | NOT\_TESTED |  | no source in this version |
| A4 | borrow | optional | NOT\_TESTED |  | no source in this version |
| A4 | financing | optional | NOT\_TESTED |  | no source in this version |
| **A5** How uncertain is the benefit? | | applicable | NOT\_TESTED |  | declared comparator series not supplied |
| A5 | paired\_inputs | testability | NOT\_TESTED |  | declared comparator series not supplied |
| A5 | paired\_interval | advancement | NOT\_TESTED |  | paired inputs are not verified, so no interval was computed |
| A5 | goal\_measure | advancement | NOT\_TESTED |  | inputs for the return goal measure are missing or not verified |
| **A6** How much was searched? | | applicable | NOT\_TESTED |  | no trial ledger supplied; trials are unknown |
| A6 | trial\_count | advancement | NOT\_TESTED |  | no trial ledger supplied; trials are unknown |
| A6 | holdout\_reuse | advancement | NOT\_TESTED |  | no trial ledger with a holdout history supplied |
| A6 | deflated\_sharpe | optional | NOT\_TESTED |  | Deflated Sharpe not tested: a complete trial ledger is needed |
| **A7** Does it survive small changes? | | applicable | NOT\_TESTED |  | no sensitivity evidence supplied |
| A7 | sensitivity\_variants | advancement | NOT\_TESTED |  | no sensitivity evidence supplied |
| A7 | concentration | advancement | NOT\_TESTED |  | strategy and comparator series are not verified and aligned |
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

No series supplied.

## Missing evidence

- A1 calendar\_declared (testability): calendar\_csv. no calendar declared; gap and coverage probes cannot run
- A1 metrics\_recomputed (testability): series\_csv. strategy series not verified
- A1 reported\_vs\_recomputed (testability): series\_csv. strategy series not verified; reported metrics stay reported-only
- A1 strategy\_series\_verified (testability): series\_csv. no strategy series supplied
- A2 future\_perturbation (advancement): perturbation\_evidence. no perturbation evidence supplied
- A2 perturbation\_coverage (advancement): perturbation\_evidence. no perturbation evidence supplied
- A4 cost\_stress (advancement): series\_csv. strategy and comparator series are not verified and aligned
- A5 goal\_measure (advancement): series\_csv. inputs for the return goal measure are missing or not verified
- A5 paired\_inputs (testability): series\_csv. declared comparator series not supplied
- A5 paired\_interval (advancement): series\_csv. paired inputs are not verified, so no interval was computed
- A6 holdout\_reuse (advancement): trial\_ledger. no trial ledger with a holdout history supplied
- A6 trial\_count (advancement): trial\_ledger. no trial ledger supplied; trials are unknown
- A7 concentration (advancement): series\_csv. strategy and comparator series are not verified and aligned
- A7 sensitivity\_variants (advancement): sensitivity\_evidence. no sensitivity evidence supplied
- A8 exposure\_matched\_control (advancement): series\_csv. no exposure\_matched\_control series supplied

## Artifacts

| Id | Role | Status | Declared sha256 | Reasons |
|---|---|---|---|---|
| shot | screenshot | hash\_checked\_unprocessed | 497790947d46 | hash-checked only; content not read by this version |

## Next actions

- supply\_evidence: calendar\_declared: supply calendar\_csv. no calendar declared; gap and coverage probes cannot run
- supply\_evidence: metrics\_recomputed: supply series\_csv. strategy series not verified
- supply\_evidence: reported\_vs\_recomputed: supply series\_csv. strategy series not verified; reported metrics stay reported-only
- supply\_evidence: strategy\_series\_verified: supply series\_csv. no strategy series supplied
- supply\_evidence: paired\_inputs: supply series\_csv. declared comparator series not supplied
- resolve\_blocker: Quick Review alone cannot advance a strategy; supply the listed evidence files.

research only; not approval to trade.
