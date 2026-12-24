# Packaged-Dependency Smoke Contracts (issue #349)

Context: #330 requires every executable skill to declare its runtime
dependencies in `skills/<id>/requirements.txt`. The nightly
`.github/workflows/packaged-deps-nightly.yml` smoke-tests those declarations in
clean-room venvs. Issue #349 promoted that pipeline from report-only to
fail-closed.

## Structure

- `scripts/check_skill_deps.py` declares `SMOKE_CONTRACTS` (per skill, one or
  more `SmokeContract` entries) and `PENDING_SMOKE_CONTRACTS` (wave-2
  backlog). Every third-party-required executable skill must be in one of the
  two sets — `scripts/tests/test_smoke_contracts.py` enforces the partition.
- The module is intentionally free of `subprocess`/network imports (guarded by
  `test_check_module_has_no_network_surface`), so the nightly runner can import
  the table without pyyaml or any project venv.
- `scripts/smoke_contracts_runner.py` executes the table: fresh venv per skill,
  declared-requirements-only install, reverse import probes, contract
  commands. It writes `deps-nightly-smoke.json` and exits 0 on pass, 1 on
  failure, and 2 on incomplete coverage. The workflow step maps these to a
  promotion gate (see "Promotion gate" below).
- `--root` allows running the same runner against an alternate checkout.

## Contract semantics

- `script` must be repo-relative inside `skills/<id>/scripts/`.
- `args`/`expect_exit`/`expect_out`: the clean-room command, expected exit
  code, and required output substrings (the fixture expectation).
- `fixture`: optional repo-relative file backing the expectation; verified
  present by validation and recorded in the evidence.
- Skip entries (empty `script`) require `skip_reason`; they are recorded as
  skipped in the evidence instead of executed.
- Wave-1 contracts were dry-run on the 2026-10-03 worktree; evidence links in
  the #349 PR.

## Rollout (maintainer sequencing from #349)

1. Done: the contracts, runner and exit-code PR kept
   `continue-on-error: true` — report-only promotion trial.
2. Trigger one `workflow_dispatch` run; confirm no skill row is `fail`
   (`ok: false`) and the aggregate `outcome` is `pass` or `incomplete`, and
   review the incomplete list in the `packaged-deps-nightly-report` artifacts.
   Aggregate `pass` is not reachable until the incomplete skills are resolved
   (see "Promotion gate" below).
3. Done: after the 2-week green window (all 46 runs from 2026-09-27 to
   2026-11-11 were green at job and step level), the follow-up PR removed
   `continue-on-error: true` and renamed the job to fail-closed. The nightly
   `report` step exits 0 on declaration findings, because declaration
   enforcement already fails `ci.yml` via `run_check`; a crash of that step
   does fail the run. The smoke step still runs after such a crash.

## Adding a contract (wave 2)

1. Dry-run the candidate command on a clean venv
   (`uv venv && uv pip install -r skills/<id>/requirements.txt`).
2. Add the `SmokeContract` entry with a distinctive `expect_out` token.
3. If coverage would move a skill out of `PENDING_SMOKE_CONTRACTS`, remove it
   from there in the same change — the partition test fails otherwise.

## Evidence outcomes (issue #507 partial implementation)

The runner distinguishes execution success from incomplete coverage. Its JSON
contains `skills`, aggregate `outcome`, and `summary` counts of skill outcomes:

| Outcome | Skill `ok` | Exit code | Meaning |
|---|---|---|---|
| `pass` | `true` | 0 | Every eligible skill installed, imported, and executed every declared contract successfully |
| `fail` | `false` | 1 | Table/manifest validation, setup, import, command, or assertion failed |
| `incomplete` | `null` | 2 | Pending, empty, or skipped contracts; or no eligible skills |

A skill with both executed and skipped contracts is `incomplete` with
`contracts_status: partial`. Other incomplete statuses are `pending_wave2`,
`missing` (empty contract list), and `skipped`. Errors take precedence over
incomplete coverage, both within a skill and in the aggregate. A setup failure
has `contracts_status: not_run`, an empty `contracts` list, and outcome `fail`.

Malformed requirements are a table failure before any subprocess runs, even
when another skill could pass. Table failures include `table_problems`,
`skills: []`, aggregate `outcome: fail`, and zero summary counts because no
skill was executed. An empty eligible inventory likewise has zero counts but
aggregate `outcome: incomplete`. Only skills with required third-party
requirements are eligible; these counts do not cover all repository skills.

Incomplete coverage prints GitHub `::warning::` annotations and never prints
the all-passed message. Consumers must check `outcome == "pass"` or
`ok is True`; `ok: null` is unverified, not successful evidence. Existing
consumers that only inspect the old boolean field must adopt these semantics.

### Promotion gate

The [coverage inventory](smoke-sample-coverage.csv) lists the eligible
skills. Incomplete coverage affects the 18 skills in
`PENDING_SMOKE_CONTRACTS` and the recorded skip for `portfolio-manager`. The runner
therefore exits 2 every night, and aggregate `pass` cannot occur until that
list is closed.

The nightly step maps the runner exit code as follows:

| Runner exit | Step result | Why |
|---|---|---|
| 0 | green | Aggregate `pass` |
| 1 | red | A skill or the table failed; this is the gate |
| 2 | green with a `::warning::` annotation | Incomplete coverage only; the artifact holds the outcome |
| other nonzero | red | Unexpected runner crash |

So the gate for #349 is: no skill `fail`, aggregate `pass` or `incomplete`,
and the incomplete list reviewed. Because the step stays green on incomplete,
the fail-closed job is not blocked by the pending list, but a green step is
not proof of complete coverage: read aggregate `outcome` and the per-skill
rows in the uploaded JSON. `scripts/tests/test_packaged_deps_nightly_workflow.py` pins this mapping.

Closing the incomplete list is tracked under #507, not #349. The
`portfolio-manager` skip reason is that `check_alpaca_connection.py` has no
offline CLI shape: it starts a live Alpaca connection probe immediately (see
`scripts/check_skill_deps.py`), so that command cannot run in a clean room.
A separate [offline CSV smoke](maintenance-runbook.md#offline-personal-cli-checks)
exercises the portfolio review in PR CI.

The nightly job is fail-closed since #349, so a skill `fail` or a runner crash
turns the scheduled run red. It does not unpack `.skill` archives; the existing
runner executes checkout scripts with isolated declared dependencies.

The #507 FMP fault-injection and redaction tests cover all 20 FMP-required
skills (17 production and 3 beta) with 429, timeout and empty-result responses,
checking the documented exit codes and scanning stdout, stderr and every generated
report file for the API key. Run them with
`python -m pytest -q scripts/tests/test_fmp_required_fault_injection.py`.
Keyless optional-provider runs are covered by `keyless-nightly.yml` (#1262).
Remaining #507 work includes archive execution, calendar/intraday replays, and
sampled LLM checks. No scheduled or live run is claimed here.

## Python-specific public FINVIZ fallback (#671)

The declaration gate otherwise rejects environment markers. Its sole scoped
exception is theme-detector's optional
`finvizfinance>=1.5.0; python_version >= "3.10"` declaration. Upstream 1.5.0
requires Python>=3.10. This marker lets the existing Python3.9 clean-room install
retain requests-based Elite operation; public group acquisition is explicitly
unavailable there, including environments that retain an older scraper.
Other skills, specifiers, markers and required dependencies remain rejected.
The authority is `config/market-calendar-dependency.yaml`; regenerate with
`scripts/generate_market_calendar.py`. Tests exercise marker evaluation and
rejected near-matches, library absence, Python3.9 public refusal and Elite success.
