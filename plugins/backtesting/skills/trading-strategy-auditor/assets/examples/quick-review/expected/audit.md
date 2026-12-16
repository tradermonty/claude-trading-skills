# Trading Strategy Audit: run-unit-001

**Disposition: INSUFFICIENT\_EVIDENCE**

_research only; not approval to trade_ (trade_authorization: NOT\_AUTHORIZED)

- Requested mode: quick\_review; achieved mode: quick\_review
- Manifest: manifest.json sha256 ebfdd615e5b5
- Auditor version: 1.0.0-pr1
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
| HOLD | future\_perturbation\_not\_tested | A2 / future\_perturbation | no perturbation evidence supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| HOLD | perturbation\_coverage\_not\_tested | A2 / perturbation\_coverage | no perturbation evidence supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| HOLD | dividend\_treatment\_not\_tested | A3 / dividend\_treatment | no strategy series supplied; total\_return treatment cannot be compared |
| HOLD | cost\_stress\_not\_tested | A4 / cost\_stress | cost stress not implemented in auditor 1.0.0-pr1 |
| HOLD | goal\_measure\_not\_tested | A5 / goal\_measure | goal measure for return not implemented in auditor 1.0.0-pr1 |
| HOLD | paired\_interval\_not\_tested | A5 / paired\_interval | paired bootstrap interval not implemented in auditor 1.0.0-pr1 |
| HOLD | holdout\_reuse\_not\_tested | A6 / holdout\_reuse | no trial ledger with holdout history supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| HOLD | trial\_count\_not\_tested | A6 / trial\_count | no trial ledger supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| HOLD | concentration\_not\_tested | A7 / concentration | concentration of paired excess not implemented in auditor 1.0.0-pr1 |
| HOLD | sensitivity\_variants\_not\_tested | A7 / sensitivity\_variants | no sensitivity evidence supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| HOLD | exposure\_matched\_control\_not\_tested | A8 / exposure\_matched\_control | comparison with an exposure-matched control not implemented in auditor 1.0.0-pr1 |

## Checks

| Check | Probe | Class | Status | Origin | Reason |
|---|---|---|---|---|---|
| **A1** Does it reproduce? | | applicable | NOT\_TESTED |  | no calendar declared; gap and coverage probes cannot run |
| A1 | calendar\_declared | testability | NOT\_TESTED |  | no calendar declared; gap and coverage probes cannot run |
| A1 | strategy\_series\_verified | testability | NOT\_TESTED |  | no strategy series supplied |
| A1 | metrics\_recomputed | testability | NOT\_TESTED |  | strategy series not verified |
| A1 | reported\_vs\_recomputed | testability | NOT\_TESTED |  | strategy series not verified; reported metrics stay reported-only |
| A1 | upstream\_inputs\_consistency | optional | NOT\_TESTED |  | no upstream assessment supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| A1 | upstream\_context | optional | NOT\_TESTED |  | no design review or research plan supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| A1 | replay\_divergence | optional | NOT\_TESTED |  | no replay evidence supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| **A2** Was the decision possible then? | | applicable | NOT\_TESTED | reported | no perturbation evidence supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| A2 | declared\_clock | advancement | PASS | reported | declared and internally consistent; not independently verified |
| A2 | future\_perturbation | advancement | NOT\_TESTED |  | no perturbation evidence supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| A2 | perturbation\_coverage | advancement | NOT\_TESTED |  | no perturbation evidence supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| A2 | timestamp\_trace | optional | NOT\_TESTED |  | no source for a timestamp trace in this version |
| **A3** Was the universe knowable? | | not\_applicable | NOT\_APPLICABLE |  | single instrument universe with a stated justification |
| A3 | dividend\_treatment | advancement | NOT\_TESTED |  | no strategy series supplied; total\_return treatment cannot be compared |
| **A4** Could orders have filled? | | applicable | NOT\_TESTED |  | cost stress not implemented in auditor 1.0.0-pr1 |
| A4 | fills\_sanity | optional | NOT\_TESTED |  | no usable fills supplied |
| A4 | trade\_reconciliation | optional | NOT\_TESTED |  | no fills and no trade-level claim |
| A4 | cost\_stress | advancement | NOT\_TESTED |  | cost stress not implemented in auditor 1.0.0-pr1 |
| A4 | price\_availability | optional | NOT\_TESTED |  | no source in this version |
| A4 | capacity | optional | NOT\_TESTED |  | no source in this version |
| A4 | borrow | optional | NOT\_TESTED |  | no source in this version |
| A4 | financing | optional | NOT\_TESTED |  | no source in this version |
| **A5** How uncertain is the benefit? | | applicable | NOT\_TESTED |  | declared comparator series not supplied |
| A5 | paired\_inputs | testability | NOT\_TESTED |  | declared comparator series not supplied |
| A5 | paired\_interval | advancement | NOT\_TESTED |  | paired bootstrap interval not implemented in auditor 1.0.0-pr1 |
| A5 | goal\_measure | advancement | NOT\_TESTED |  | goal measure for return not implemented in auditor 1.0.0-pr1 |
| **A6** How much was searched? | | applicable | NOT\_TESTED |  | no trial ledger supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| A6 | trial\_count | advancement | NOT\_TESTED |  | no trial ledger supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| A6 | holdout\_reuse | advancement | NOT\_TESTED |  | no trial ledger with holdout history supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| A6 | deflated\_sharpe | optional | NOT\_TESTED |  | no complete trial ledger for Deflated Sharpe supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| **A7** Does it survive small changes? | | applicable | NOT\_TESTED |  | no sensitivity evidence supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| A7 | sensitivity\_variants | advancement | NOT\_TESTED |  | no sensitivity evidence supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| A7 | concentration | advancement | NOT\_TESTED |  | concentration of paired excess not implemented in auditor 1.0.0-pr1 |
| A7 | ml\_ablation | optional | NOT\_TESTED |  | no ablation evidence supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| A7 | residual\_sensitivity | info | NOT\_TESTED |  | residual-edge sensitivity echo not implemented in auditor 1.0.0-pr1 |
| **A8** What explains the gain? | | applicable | NOT\_TESTED |  | comparison with an exposure-matched control not implemented in auditor 1.0.0-pr1 |
| A8 | exposure\_matched\_control | advancement | NOT\_TESTED |  | comparison with an exposure-matched control not implemented in auditor 1.0.0-pr1 |
| A8 | hindsight\_controls | info | NOT\_TESTED |  | diagnostic comparison with hindsight controls not implemented in auditor 1.0.0-pr1 |
| A8 | factor\_tilts | optional | NOT\_TESTED |  | no residual-edge report supplied; its importer is not implemented in auditor 1.0.0-pr1 |
| **A9** When does it work? | | applicable | NOT\_TESTED |  | no stress windows declared |
| A9 | stress\_windows | optional | NOT\_TESTED |  | no stress windows declared |
| A9 | residual\_regimes | info | NOT\_TESTED |  | regime echo not implemented in auditor 1.0.0-pr1 |
| **A10** Does it improve the portfolio? | | not\_applicable | NOT\_APPLICABLE |  | standalone research claim; portfolio contribution out of scope |

## Series validation

No series supplied.

## Missing evidence

- A1 calendar\_declared (testability): calendar\_csv. no calendar declared; gap and coverage probes cannot run
- A1 metrics\_recomputed (testability): series\_csv. strategy series not verified
- A1 reported\_vs\_recomputed (testability): series\_csv. strategy series not verified; reported metrics stay reported-only
- A1 strategy\_series\_verified (testability): series\_csv. no strategy series supplied
- A2 future\_perturbation (advancement): perturbation\_evidence. no perturbation evidence supplied; its importer is not implemented in auditor 1.0.0-pr1
- A2 perturbation\_coverage (advancement): perturbation\_evidence. no perturbation evidence supplied; its importer is not implemented in auditor 1.0.0-pr1
- A4 cost\_stress (advancement): evidence. cost stress not implemented in auditor 1.0.0-pr1
- A5 goal\_measure (advancement): evidence. goal measure for return not implemented in auditor 1.0.0-pr1
- A5 paired\_inputs (testability): series\_csv. declared comparator series not supplied
- A5 paired\_interval (advancement): evidence. paired bootstrap interval not implemented in auditor 1.0.0-pr1
- A6 holdout\_reuse (advancement): trial\_ledger. no trial ledger with holdout history supplied; its importer is not implemented in auditor 1.0.0-pr1
- A6 trial\_count (advancement): trial\_ledger. no trial ledger supplied; its importer is not implemented in auditor 1.0.0-pr1
- A7 concentration (advancement): evidence. concentration of paired excess not implemented in auditor 1.0.0-pr1
- A7 sensitivity\_variants (advancement): sensitivity\_evidence. no sensitivity evidence supplied; its importer is not implemented in auditor 1.0.0-pr1
- A8 exposure\_matched\_control (advancement): series\_csv. comparison with an exposure-matched control not implemented in auditor 1.0.0-pr1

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
