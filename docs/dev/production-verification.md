# Production Verification Criteria

`status: production` is the catalog lifecycle label. It is not, by itself, proof that a skill's
trading logic is correct. Every production skill therefore has a separate `verification` block in
`skills-index.yaml`. The block records what has actually been verified and exposes gaps without
changing the existing lifecycle status.

## Values

- `passed`: the criterion is fully satisfied by skill-specific, auditable evidence.
- `not_verified`: the criterion is applicable or its applicability has not been cleared, but the
  repository does not contain enough evidence to claim it passed.
- `not_applicable`: the criterion clearly does not apply. The baseline must record why.

`passed` is an AND claim: every requirement listed for that axis must be satisfied. Test presence,
a high documentation score, aggregate green CI, or a repository-wide scan is not sufficient on its
own.

## Axis criteria

| Axis | `passed` requires | `not_applicable` is allowed when |
|---|---|---|
| `instruction_contract` | Complete trigger, prerequisites, input/output and failure semantics; every JSON/YAML output has a referenced schema; executable entry points and operator steps are unambiguous. | Normally never for a production skill. |
| `unit_tests` | Every executable helper script has automated happy-path, boundary, and error-path fixtures; fail-closed behavior and output-schema conformance are demonstrated; the recorded command exits 0. | The skill has no executable helper scripts. |
| `workflow_contract` | Every canonical workflow handoff involving the skill is exercised by a contract test, including schema and decision-gate behavior. | The skill is not referenced by a canonical workflow. |
| `end_to_end_replay` | Applicable workflows have deterministic required-only and full-path replays plus relevant failure-mode fixtures, with no partial state writes on failure. | The skill is not referenced by a canonical workflow. |
| `data_provenance` | Applicable outputs record source identifiers or URLs and an as-of timestamp, and tests cover missing/stale provenance. | The skill makes no external or market-data claim. |
| `financial_logic_review` | Money, price, quantity, date, unit, and currency semantics are reviewed; NaN, Infinity, negative, and extreme values are rejected where invalid; formulas and fail-closed behavior are independently checked. | The skill contains no trading or financial logic. |
| `empirical_validation` | Predictive or performance claims have reproducible, point-in-time, cost-aware validation with assumptions and evidence pinned to the assessed revision. | The skill makes no predictive or performance claim. |
| `security_review` | Skill-specific input/output, credential, dependency, path, and data-exposure review is recorded; relevant security checks pass. | Exceptional only; repository-wide SAST or secret scanning alone does not make this `passed`. |

The production criteria in issue #292 map to these axes as follows:

- Script test inventory, happy/boundary/error fixtures, fail-closed tests, and schema validation:
  `unit_tests` (with the schema itself also required by `instruction_contract`).
- Numeric, date, unit, and currency validation: `financial_logic_review` and `unit_tests`.
- Source and as-of recording: `data_provenance`.
- Canonical handoffs and executable workflow replay: `workflow_contract` and
  `end_to_end_replay`.
- No open high-severity issue: the live release gate described below.

## Interpreting readiness

`all_applicable_axes_passed` means, and only means:

1. all eight declarations are present and valid;
2. every value is `passed` or `not_applicable`; and
3. no axis is `not_verified`.

It is not a complete production release decision. Before release, query the current GitHub issue
state and confirm that no open high-severity issue applies to the skill. This live gate is recorded
under `external_release_gates` in the baseline but is not frozen into an axis or added to reviewer
scores.

## Baseline and evidence

[`production-verification-baseline.yaml`](production-verification-baseline.yaml) records the audited
Git commit/date, shared conservative profiles, and the complete production-skill mapping. Profiles
may reuse `not_verified` and clearly justified `not_applicable` decisions. A `passed` value must be
a skill-specific override with evidence such as:

- command, exit status, and target paths;
- test or schema paths tied to the assessed commit; or
- manual reviewer, date, and exact files reviewed.

The parity test in `scripts/tests/test_production_verification_baseline.py` requires the baseline to
cover exactly the current production IDs and to resolve to the same eight values stored in
`skills-index.yaml`.

The [2026-10-14 unit-test inventory](production-verification-unit-tests-audit-20261014.md)
records production helper/test discovery and outstanding audit work at a pinned revision.
It is preparation evidence, not an axis pass or a completed test audit.

## Keeping evidence current

Verification is valid only for the repository revision it accompanies. When a skill's scripts,
tests, workflow contracts, schemas, data sources, or financial logic change, re-run the recorded
evidence and update it. If the evidence is not re-established in the same change, reset the affected
axis to `not_verified`. New production skills must add both the complete index block and a baseline
mapping.

For production skills with `unit_tests: passed`, the strict metadata check compares
`inputs_sha256` in that skill's baseline evidence with the checkout. The fingerprint covers
Python files under the skill's `scripts/` and `tests/`, the contents of `scripts/tests/fixtures/`
and `tests/fixtures/` (excluding `__pycache__` and `.DS_Store`), its `requirements.txt` if
present, and its `*.schema.json` files. It includes file paths, so renames also invalidate evidence.
The check works in a shallow checkout. It does not cover shared dependencies, workflow
changes or external data. Review those separately.

On `IDX016`, reset the declaration in both files or repeat the skill-specific assessment.
Record the actual command, result, date and revision along with the new fingerprint.
For example, after reviewing the tests and running the matrix row, collect the fingerprint with

```bash
python3 scripts/backfill_unit_tests_evidence.py --skill drawdown-circuit-breaker --skip-run
```

Read `results[0].inputs_sha256` in `reports/unit_tests_evidence.json`. This command
only inventories files. Copying the hash alone does not establish a pass.
If an automated improvement only stages files under the skill, a change to these
inputs will stop at strict validation. Carry the change into a manually reviewed PR
with the corresponding evidence update or reset in the baseline and index.
See the [unit-test inventory](issue-496-unit-tests-backfill.md) for examples.
When adding or resetting a production declaration, include a short note for any
unverified helper in the remaining evidence table. Remove the row when the
skill passes. The baseline test compares the table with the index.

For `instruction_contract: passed`, strict validation also checks the files
shipped to users, including SKILL.md, references and templates. `IDX017`
requires a separate per-skill override with a dated command, a full
`assessed_commit` identifying the reviewed revision and one `inputs_sha256`.
Run the documented commands, compare actual reports with their referenced
schemas, and verify the operator instructions on failure paths before recording
a pass. For example, to compute the digest after reviewing position-sizer, run

```bash
python3 -c 'from pathlib import Path; from scripts.validate_skills_index import instruction_inputs_sha256; print(instruction_inputs_sha256(Path("skills/position-sizer")))'
```

A matching digest establishes only that the local inputs still match. Neither
gate detects changes to external consumers or test helpers outside the skill.
If the assessment cannot be repeated, reset the affected declaration to
`not_verified` in both the baseline and the index. The instruction check applies
only to this axis. Other axes still require separate review.

The dual-axis reviewer displays these declarations in a separate non-scoring section. It does not
treat index metadata as independently verified fact and does not add verification values or gaps to
the auto, LLM, or final score.

See the [2026-12-16 financial logic review](financial-logic-review-20261216.md) for regression checks on #1088, #1089 and #1090.

### Security review drift

For a production skill with `security_review: passed`, strict metadata validation
checks the same shipped files and test inputs as the instruction contract. On
`IDX018`, repeat the [checklist](security-review-checklist.md) or reset the
axis to `not_verified` in both the baseline and index. Record the reviewer,
reviewed files, collector command, assessed commit and date. After review, use
the matching result's `inputs_sha256` in `reports/security_review_evidence.json`.
For example, to collect the evidence for one skill, run

```bash
python3 scripts/backfill_security_review.py --skill pead-screener --reviewer-confirmed pead-screener
```

The collector also emits a digest for unconfirmed skills. A digest by itself
does not prove the checklist passed. Shared dependencies outside the skill,
provider behavior and deployed configuration require separate review.

The 19 pre-existing declarations retain their original assessments.
`drift_baseline_commit` dates the start of change detection for those entries.
The November 15 inventory at `7b236db9` recorded automated scans without named
reviewers. Only that historical assessment can use the scan field in place of
a reviewer, file list and collector. Reassess changed entries under the current
checklist before renewing a pass.
