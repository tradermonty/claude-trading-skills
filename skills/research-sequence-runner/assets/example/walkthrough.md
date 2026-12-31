# From an interrupted study to a HOLD

Use a fresh directory for this fictional demonstration. Run these commands from the repository root with all eight skills installed side by side.

```bash
python3 skills/research-sequence-runner/scripts/rs_demo.py prepare --directory reports/sequence-example
python3 skills/research-sequence-runner/scripts/sequence.py plan --sequence reports/sequence-example/sequence.json --journal reports/sequence-example/journal --work-dir reports/sequence-example/work
python3 skills/research-sequence-runner/scripts/sequence.py run --work-dir reports/sequence-example/work
python3 skills/research-sequence-runner/scripts/sequence.py status --work-dir reports/sequence-example/work
```

The preparer copies the fictional robustness study, narrows the predeclared tests to adjacent moving-average lengths and creates a disposable journal. It writes a complete `sequence.json` and local inputs. It does not generate any final prices. The baseline and both neighbors use three of four runs. Inspect the candidate and costs in `work/freeze.json`. The status is `WAITING_FOR_RELEASE`. An ordinary resume leaves the period sealed.

For this **fictional study only**, substitute the 64-character `claim_sha256` printed by status for `REVIEWED_DIGEST` after inspecting the claim. For real work always obtain separate approval before releasing the period.

```bash
python3 skills/research-sequence-runner/scripts/sequence.py resume --work-dir reports/sequence-example/work --release REVIEWED_DIGEST
python3 skills/research-sequence-runner/scripts/rs_demo.py respond --directory reports/sequence-example
python3 skills/research-sequence-runner/scripts/sequence.py resume --work-dir reports/sequence-example/work --result reports/sequence-example/response.json
```

Only after release does the fictional evaluator generate the second grid and verify its precomputed fingerprint. Compare the stable fields with [expected.json](expected.json). The sequence has finished with `AUDITED`. The auditor holds the claim because the bundle deliberately omits evidence such as independent replay, future-data perturbations and fill timestamps. Keep the original decision and all blockers. Repeating `status` or `resume` without a new handoff reuses the audit. The study has consumed one final view and four runs.
