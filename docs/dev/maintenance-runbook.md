# Maintenance Runbook (Developer / Maintainer Operations)

This is the operational ledger for **maintaining** this repository: regenerating
derived artifacts, clearing drift-gate failures, and understanding the
self-maintenance `launchd` agents. It is **not** a general contribution guide —
it assumes you are a maintainer working on `main`.

`<repo>` below = the repository root. Never hard-code an absolute
`/Users/...` path anywhere in the repo (the `no-absolute-paths` pre-commit hook
blocks it); use `<repo>` / `$PROJECT_DIR` / `$HOME` placeholders.

Related references (this runbook links rather than duplicates):

- [`skill-automation.md`](skill-automation.md) ([日本語](skill-automation.ja.md))
  → maintainer quickstart, manual commands, scheduling, and the mode-by-mode
  side-effect boundary for the self-improvement and generation pipelines.
- [`guided-market-regime-daily.md`](guided-market-regime-daily.md)
  ([日本語](guided-market-regime-daily.ja.md)) → the guided fictional
  market-regime run, its decision diff, current limits, and the maintainer
  measurement routine.
- `CLAUDE.md` → *Pre-commit Hooks*, *Creating a New Skill*, *Creating
  Documentation Site Pages*, *Skill Self-Improvement Loop*, and *Skill
  Auto-Generation Pipeline* implementation details and test commands.
- `docs/README.md` → *Skill Doc Ownership* (the `generated:` marker), page
  templates.
- `docs/dev/metadata-and-workflow-schema.md` → the `skills-index.yaml` /
  `workflows/*.yaml` schema and validator error codes.
- `workflows/README.md`, `skillsets/README.md` → manifest schemas.
- [`claude-directory-edition.md`](claude-directory-edition.md) → the generated,
  script-free `claude-directory` branch for the Claude plugin directory. When you edit a
  skill listed in `directory/edition.json`, re-check its overrides, run
  `--update-override-base` if needed, bump `version`, then run `--update-hash`. The
  self-improvement loop skips those skills.

---

## 1. Environment setup

```bash
uv sync --extra dev --extra ci                       # runtime + dev deps + ci deps (PIL, statsmodels, ...)
pre-commit install && pre-commit install --hook-type pre-push
```

The `ci` extra is required for a full root run: with only `--extra dev`, root
collection fails on missing imports such as `PIL` and `statsmodels`. This
matches `.github/workflows/ci.yml`.

Run tests:

```bash
uv run --extra dev --extra ci pytest -q              # full suite
uv run --extra dev pytest <path>                     # a subset (dev extra is enough for most skills)
bash scripts/run_all_tests.sh                        # per-skill isolation = the pre-push gate
```

`run_all_tests.sh` runs every row with `--extra dev --extra ci`, like CI, so
optional-dependency tests (for example the edge-candidate-agent pyarrow
modules) run instead of skipping silently. It uses `install --check` as CI
does. On an Intel Mac with macOS 13, the first sync may build opencv from
source because its wheel needs macOS 14.

For skills that are primarily instructions, references, image-input workflows,
or agent orchestration, use
[`knowledge-skill-test-contract.md`](knowledge-skill-test-contract.md) as the
minimum test contract instead of skipping tests.

A fresh `git worktree` has its own venv — run `uv sync --extra dev --extra ci`
in it before a full `uv run --extra dev --extra ci pytest -q`, or collection
fails with import errors.

---

## 2. Generators / validators / drift gates

All commands run from `<repo>` root. Every generator has a `--check` mode
(used by the matching pre-commit hook + CI step) that exits non-zero on drift
without writing.

### Generators (write derived artifacts)

| Generator | Regenerate | Inputs → Outputs | pre-commit hook / CI step |
|---|---|---|---|
| `scripts/generate_catalog_from_index.py` | `python3 scripts/generate_catalog_from_index.py` | `skills-index.yaml` → catalog blocks in `README.md`, `README.ja.md`, `CLAUDE.md` (between `<!-- skills-index:* -->` sentinels) | `catalog-drift` / "README catalog drift check" |
| `scripts/generate_skill_docs.py` | `python3 scripts/generate_skill_docs.py` (missing only) · `--skill <name>` · `--overwrite` (generator-owned only) · `--force` (override protection — never in CI) | `skills/*/SKILL.md` + `references/` + `scripts/*.py` + `CLAUDE.md` + `skill-packages/*.skill` → `docs/{en,ja}/skills/*.md` (+ index) | `skill-docs-drift` / "Skill docs drift check" |
| `scripts/generate_skillset_docs.py` | `python3 scripts/generate_skillset_docs.py` (`--lang en\|ja\|all`, default `all`) | `skillsets/*.yaml` → `docs/{en,ja}/skillsets.md` | `skillset-docs-drift` / "Skillset docs drift check" |
| `scripts/generate_workflow_docs.py` | `python3 scripts/generate_workflow_docs.py` (`--lang en\|ja\|all`, default `all`) | `workflows/*.yaml` → `docs/{en,ja}/workflows.md`; JA requires complete `*_ja` prose and never falls back to EN | `workflow-docs-drift` / "Workflow docs drift check" |
| `skills/trading-skills-navigator/scripts/build_snapshot.py` | `python3 skills/trading-skills-navigator/scripts/build_snapshot.py` | `skills-index.yaml` + `workflows/*.yaml` + `skillsets/*.yaml` → `skills/trading-skills-navigator/assets/metadata_snapshot.json` | `snapshot-check` / "Navigator snapshot drift check" |

> `generate_skill_docs.py` has **no `--lang`** flag — it emits EN + JA
> together. `generate_skillset_docs.py` / `generate_workflow_docs.py` **do**
> take `--lang` (default `all`).

### Validators (no output; exit non-zero on violation)

| Validator | Command | Scope |
|---|---|---|
| `scripts/validate_skills_index.py` | `python3 scripts/validate_skills_index.py [--strict-workflows] [--strict-metadata]` | `skills-index.yaml` ↔ `skills/` bijection, enums, workflow artifact flow. Default = warn on best-effort fields; `--strict-metadata` requires `timeframe`/`difficulty`/`inputs`/`outputs`; `--strict-workflows` errors on workflow issues, including incomplete Japanese prose (`WF014`). |
| `scripts/validate_skillsets.py` | `python3 scripts/validate_skillsets.py` | `skillsets/*.yaml` manifests (SK001–SK013) + `related_workflows` coherence. Always strict. |
| `scripts/check_provider_contracts.py` | `python3 scripts/check_provider_contracts.py check` (offline, CI) · `canary` (live, weekly, report-only: `--provider fmp` via `.github/workflows/fmp-contract-canary.yml` needs `FMP_API_KEY`; `--provider trader-monty` via `.github/workflows/public-csv-contract-canary.yml` needs no key) | `config/provider-contracts/{fmp,trader-monty}/*.v*.json` structure + fixtures vs. `skills-index.yaml` owners (`check`); live response vs. contract, redacting any key (`canary`). See [`docs/dev/provider-contracts.md`](provider-contracts.md). |
| `scripts/notify_provider_drift.py` | `python3 scripts/notify_provider_drift.py --report reports/fmp-canary-report.json` (offline/read-only); scheduled FMP canary uses explicit `--apply` after health succeeds | Persists HTTP 200 fatal drift to bot-authored assigned tracking issues; validates mixed HTTP/transport evidence without mislabeling it as drift. Apply requires the Actions bot token and repository/run identifiers; use `workflow_dispatch` for manual probes, not a local user PAT. Delivery remains unverified until a real scheduled notification. See [provider contracts](provider-contracts.md#persistent-fatal-drift-tracking-659). |

### Skill-doc ownership (the `generated:` marker)

Per-page frontmatter `generated: true` = generator-owned (drift-checked,
`--overwrite` may rewrite); `generated: false` **or absent**, **or** any skill
in the `HAND_WRITTEN` frozenset = hand-maintained & protected (`--overwrite`
refuses it; `--force` is the only override and is never used in CI/pre-commit;
`--check` only verifies existence + marker validity, never content). Full
contract: `docs/README.md` → *Skill Doc Ownership*.

---

## 3. "I edited X → regenerate Y → verify Z"

| You edited | Regenerate | Verify |
|---|---|---|
| `skills-index.yaml` | `generate_catalog_from_index.py`, `build_snapshot.py` | `validate_skills_index.py --strict-workflows --strict-metadata`; `catalog-drift`, `snapshot-check` |
| `skills/<s>/SKILL.md` (or its `references/`, `scripts/`) | `generate_skill_docs.py --skill <s>` (only if its page is `generated: true`) | `generate_skill_docs.py --check`; `docs-completeness` |
| `workflows/*.yaml` | `generate_workflow_docs.py`, `build_snapshot.py` | `validate_skills_index.py --strict-workflows` (including JA completeness); `workflow-docs-drift`, `snapshot-check` |
| `skillsets/*.yaml` | `generate_skillset_docs.py`, `build_snapshot.py` | `validate_skillsets.py`; `skillset-docs-drift`, `snapshot-check` |
| Added a **new skill** | follow `CLAUDE.md` → *Creating a New Skill* (mandatory checklist: docs, index entry, catalog, README, API matrix) | `validate_skills_index.py --strict-metadata` + `pre-commit run --all-files` |

Fastest catch-all before pushing: `pre-commit run --all-files` (runs every
drift `--check`) then `bash scripts/run_all_tests.sh`.

---

## 4. Pre-commit / pre-push / CI topology

**Commit stage** (`.pre-commit-config.yaml`): hygiene
(`trailing-whitespace`, `end-of-file-fixer`, `check-yaml/toml`,
`check-merge-conflict`, `check-added-large-files`, `ruff`, `ruff-format`,
`codespell`, `detect-secrets`), local guards (`no-absolute-paths`,
`skill-frontmatter`, `docs-completeness`), then validators + drift gates
(`validate-skills-index`, `validate-skillsets`, `workflow-docs-drift`,
`skillset-docs-drift`, `skill-docs-drift`, `catalog-drift`, `snapshot-check`).

**Pre-push stage**: `validate-skills-index-strict`
(`--strict-workflows --strict-metadata`) + `pytest-pre-push`
(`scripts/run_all_tests.sh`).

**CI** (`.github/workflows/ci.yml`): `Lint`, `Test`, `Security`, and
`Metadata + Workflow checks` (runs the validators + every drift `--check`).

**CodeQL** (`.github/workflows/codeql.yml`, #611): advanced setup scanning
`python` and `actions` on push to `main`, on pull requests and weekly
(Monday 05:17 UTC). GitHub's CodeQL *default setup* must stay disabled in
Settings > Code security; the two setups conflict. Results are under
Security > Code scanning. Triage new alerts into issues or documented
dismissals.

**Non-blocking rows and skipped tests** (`scripts/run_all_tests.sh`): the
script has no skip list. Rows that CI treats as non-blocking are reported as
`KNOWN FAILURE` and do not fail the run (decided by
`ci_test_matrix.py allowed-failure`, from `config/ci-test-policy.yaml`). Each
row runs pytest with `-rfEs`; after `=== Summary: X/Y passed ===` the script
prints `=== Skipped tests: N ===`, where N sums pytest's grouped `[n]` counts,
followed by one `<row id>: SKIPPED [n] ...` line per skip group, including
module-level `importorskip` skips. Skips are reported
but never change the exit code. A skip that CI would not have is a sign the
local environment is missing an extra.

### Clearing a failing gate

- **A `*-drift` hook failed** → you changed a source but not its derived
  artifact (or hand-edited a generated file). Run the matching generator from
  §2, `git add` the result, re-commit. Never edit a generated file or the
  content between `<!-- skills-index:* -->` sentinels by hand.
- **`ruff-format` "files were modified"** → it reformatted; `git add -A` and
  re-run (`pre-commit run --all-files`). Standard, not an error.
- **`no-absolute-paths` failed** → replace the `/Users/...` literal with
  `<repo>` / `$PROJECT_DIR` / `$HOME`, or `# noqa: absolute-path` if it is a
  regex/test fixture.
- **`docs-completeness` failed** → a `skills/*/SKILL.md` lacks an EN or JA
  page; run `generate_skill_docs.py --skill <name>`.
- **PR / issue creation fails with `must be a collaborator`** → the active
  `gh` account is wrong; see §6.

---

## 5. Scheduled self-maintenance jobs

Four shipped `launchd` **templates** under `launchd/` automate repo
self-maintenance. They are templates (paths use a `$PROJECT_DIR` placeholder);
whether they are loaded is **local machine state**, so verify with `launchctl`
rather than assuming.

| Plist (`launchd/`) | Label | Schedule | Entry |
|---|---|---|---|
| `com.trade-analysis.skill-improvement.plist` | `com.trade-analysis.skill-improvement` | daily 05:00 | `scripts/run_skill_improvement.sh` → `run_skill_improvement_loop.py` |
| `com.trade-analysis.skill-generation-daily.plist` | `com.trade-analysis.skill-generation-daily` | daily 07:00 | `scripts/run_skill_generation.sh` (daily) → `run_skill_generation_pipeline.py` |
| `com.trade-analysis.skill-generation-weekly.plist` | `com.trade-analysis.skill-generation-weekly` | Saturday 06:00 | `scripts/run_skill_generation.sh` (weekly: mine + score) |
| `com.trade-analysis.skill-heartbeat.plist` | `com.trade-analysis.skill-heartbeat` | daily 08:00 | `scripts/run_skill_heartbeat.sh` (independent success watchdog) |

Install all four maintenance templates from the repository root with one command:

```bash
python3 scripts/install_launchd.py
```

The stdlib installer replaces `$HOME` and `$PROJECT_DIR` structurally, creates
`logs/`, and writes the rendered plists to `~/Library/LaunchAgents`. It validates
all four templates and existing destinations before writing anything. An
identical installed plist is retained; a differing/customized plist is refused.
Plain `cp` leaves literal placeholders and is not a supported installation.
Use `--output-dir <temporary-directory>` to inspect rendered files without
loading jobs (this also creates the repository's log directory).

Activate all four schedules explicitly:

```bash
python3 scripts/install_launchd.py --load
```

`--load` bootstraps into the current user's GUI domain on macOS; it does not
stop/restart existing services or run scoring immediately. It requires a logged-in
GUI session. Already loaded services are listed as skipped, so rerunning `--load` adds
missing services without interrupting existing jobs. Some earlier services may
have loaded before a later bootstrap failure; inspect `launchctl print` for each
exact label.

To reload changed service definitions, first check that no maintenance job is
running, then unload the affected services before rerunning `--load`. To reload
all four:

```bash
for job in skill-improvement skill-generation-daily skill-generation-weekly skill-heartbeat; do
  launchctl bootout "gui/$(id -u)/com.trade-analysis.$job"
done
```

A service not yet loaded can report an error. If the installer refuses an
existing customized plist, move only that file to a backup outside
`~/Library/LaunchAgents`, rerun the installer, and reapply intended local settings.
Keep webhook URLs private. Never delete logs/state to fix installation conflicts.
The installer does not automatically unload agents or overwrite customizations.

For a concise explanation of what each mode reads and writes, including why
`--dry-run` is not filesystem-read-only, see the
[Skill Automation Quickstart](skill-automation.md) ([日本語](skill-automation.ja.md)).
Implementation architecture, quality-gate rollback, and tests remain in
`CLAUDE.md` → *Skill Self-Improvement Loop* and *Skill Auto-Generation
Pipeline*. State / logs:

- Improvement: `logs/.skill_improvement.lock`,
  `logs/.skill_improvement_state.json`, `logs/skill_improvement.log`,
  `reports/skill-improvement-log/<date>_summary.md`.
- Generation: `logs/.skill_generation.lock`,
  `logs/.skill_generation_state.json`, `logs/.skill_generation_backlog.yaml`,
  `logs/skill_generation.log`, `reports/skill-generation-log/<date>_*.md`.

> `examples/daily-market-dashboard/launchd/com.trading.daily-dashboard.plist`
> is **not** repo maintenance — it is the user's personal example trading-app
> routine. Keep it out of maintenance reasoning.

### The generation pipeline runs in its own checkout

`run_skill_generation.sh` delegates to `run_skill_generation_isolated.py`. Both
daily and weekly modes use a dedicated standalone clone at
`~/.local/share/claude-trading-skills-generation-bot`, overridden with
`SKILL_GENERATION_CHECKOUT`. This is separate from the improvement clone. The
helper reads the primary origin's Git config (including linked-worktree metadata)
without running Git there. Primary `include`/`includeIf` or per-worktree config
are refused rather than partially interpreted; use a self-contained origin
configuration for this entry point. Effective origin URL mismatches from global
configuration are refused too; ordinary consistent URL rewrites remain supported.
Every authored Git command and the pipeline process
uses the isolated cwd; caller `--project-root` overrides are rejected. Inherited
`GIT_*` redirects are removed before Git/pipeline execution.

**Credential migration:** generation no longer evaluates primary `.envrc` or
runs direnv there. Inherit the correct `GH_TOKEN`, SSH-agent/SSH configuration,
and optional notification settings from the operator or private installed
LaunchAgent environment. Do not commit secrets or print their values. Existing
credentials stored only in `.envrc` are not automatically loaded. Templates and
live jobs are not changed by this source update; verify the active GitHub account
and local environment before activation.

The helper refuses checkout paths equal to, inside, or containing the primary or
improvement checkout, including symlink aliases. Existing `.git` files/symlinks,
common-directory redirects, mismatched Git roots/origins, nonempty non-repositories,
dirty/off-main states and unpublished/diverged main commits require manual
recovery. Synchronization is fetch plus fast-forward, with no reset, blanket clean,
branch deletion or directory removal by the helper. Pipeline's existing generated-
path rollback operations remain confined to the isolated project root.

Only `logs/` and `reports/` are shared via validated symlinks to the primary ignored
output directories. Unexpected files/directories/links are preserved and refused.
Clone-local `.git/info/exclude` adds exactly `/logs` and `/reports`, retaining
existing entries, so shared links do not trigger the untracked-file safety gate.
Tracked output paths in the clone or fetched main are refused before synchronization.
Generation backlog/history and heartbeat paths stay in the primary log directory.

Nonblocking POSIX flocks protect both shared state (`logs/.skill_generation_launcher.lock`)
and the canonical checkout (a sibling lock file). Daily/weekly contention skips
without Git or pipeline operations. Both lock descriptors are inherited by the
pipeline: killing only the helper cannot admit another run while its child is
alive. Locks are released by descriptor closure; do not delete locks to force a
run. Recovery must wait for all related processes to finish.

For recovery, inspect the dedicated clone and save any work before changing it.
Do not reset/clean/delete the primary or shared output state. After jobs stop,
move a broken clone aside for inspection or select a fresh disjoint checkout path;
do not overwrite unexpected shared-output data. Use the safe wrapper for manual tests:

```bash
bash scripts/run_skill_generation.sh --mode daily --dry-run
```

Dry-run still creates/synchronizes local clone metadata and writes local state or
reports. Disposable local-repository tests do not prove maintainer launchd operation.
After deployment and environment verification, an operator must run the exact daily
LaunchAgent in dry-run mode and retain its logs before acceptance of #658. This change
does not load jobs, edit installed plists, execute paid generation or claim that test.
Direct `run_skill_generation_pipeline.py` users must supply their own isolated
`--project-root`; use the wrapper as the default entry point.

### The improvement loop runs in its own checkout

`scripts/run_skill_improvement.sh` does **not** run the loop against your
working tree. The loop's git-safety precondition aborts on a dirty tree or a
non-`main` branch, so a maintainer's ordinary editing day would block it —
that is what stalled it for 48 days between 2026-06-13 and 2026-07-31.

The launcher instead maintains a dedicated checkout at
`~/.local/share/claude-trading-skills-bot`, overridable with
`SKILL_LOOP_CHECKOUT`. On every run it clones if absent, then
`fetch` → `checkout -B main origin/main` → `reset --hard` → `clean -fd`.
`clean` deliberately omits `-x` so gitignored paths survive, and `logs/` and
`reports/` are symlinked back to the primary repo so round-robin state,
run logs, and daily summaries stay in one place.

The isolation fix on 2026-07-31 was followed by a second stall, observed from
2026-08-01 through the 2026-11-07 audit (#652). Git's directory-only `logs/`
and `reports/` ignore patterns did not cover the symlinks created by the wrapper;
the safety check rejected them as untracked. Root-only `/logs` and `/reports`
ignore entries now cover both directories and symlinks without relaxing source
safety. Deployment and a subsequent real scheduled score must still be verified
on the maintainer machine; local fixtures are not evidence of operational recovery.

Consequences worth knowing:

- Edit freely in your working tree; the 05:00 run is unaffected.
- The loop always reviews `origin/main`, never your uncommitted work.
- `logs/.skill_improvement.lock` is shared between both checkouts, so a manual
  run and the scheduled run cannot collide.
- To reset the automation checkout, delete the directory — the next run
  re-clones it.

Never place work-in-progress directories under `skills/`. The safety check
blocks on **any** untracked path, so a staging folder there stops the loop
every night. Use the gitignored `.staging/` at the repo root instead.

### When a scheduled job "didn't do anything"

Inspect, don't assume:

```bash
launchctl list | grep -E 'skill-improvement|skill-generation'   # is it loaded?
tail -n 100 <repo>/logs/skill_generation.log                    # detailed run log
tail -n 100 <repo>/logs/launchd_skill_generation_daily_error.log # launchd stderr
sed -n '1,40p' <repo>/logs/.skill_generation_state.json          # last run + outcome
```

Common outcomes and where they come from (grep the `*.log`):

- **Lock held / stale** → another run in progress, or a stale
  `logs/.skill_*.lock` (PID-based; a dead PID is auto-reclaimed). Remove only
  if you have confirmed no live process.
- **`Not on main branch` / `Working tree has non-safe dirty files`** → the
  git-safety precondition aborted the run (by design). Clean the tree / switch
  to `main`.
- **`design_failed` / `review_failed` / `pr_failed`** (in
  `.skill_generation_state.json` / backlog) → generation pipeline outcomes;
  `review_failed` is terminal (content quality), the others retry once.
- **Quality-gate rollback** (improvement loop) → re-scored skill did not
  improve; the change was reverted by design.
- **PR not opened** → almost always the `gh` account (see §6); check the log
  tail for `must be a collaborator`.

---

## 6. The `gh` account gotcha

PR / issue creation on `tradermonty/claude-trading-skills` requires the
**`tradermonty`** `gh` account to be active. If more than one account is logged
in, the active one is global `gh` state and may be any of them at session
start. Before any `gh pr create` / `gh issue` / scheduled job that opens a PR:

```bash
gh auth switch --hostname github.com --user tradermonty
gh auth status | grep -A1 'Active account: true'
```

With a non-collaborator account active, PR creation fails with
`GraphQL: must be a collaborator (createPullRequest)`. Reverting afterward is
optional (local preference only).

---

## 7. Releasing skill-package archives

`skill-packages/*.skill` are regenerated after a skill directory changes:

```bash
python3 scripts/package_skills.py --skill <skill-name>
```

The packager excludes `tests/`, `__pycache__/`, Python bytecode, and `.DS_Store`
files from distributable archives. The `skill-docs-drift` hook's `files:`
includes `skill-packages/*.skill`, so a stale archive that feeds a
generator-owned page surfaces as drift. Repackage, `git add` the `.skill`, and
re-run `pre-commit run --all-files`.

## Automation failure notifications and heartbeat

Both `scripts/run_skill_improvement.sh` and `scripts/run_skill_generation.sh`
notify on a nonzero exit when `SKILL_LOOP_NOTIFY` is configured. Those immediate
failure notifications remain opt-in. Notifications contain only the job name, exit code, and a prompt
to read local logs; command output and exception text are never sent.

- Set `SKILL_LOOP_NOTIFY=macos` for a local macOS notification (`osascript`).
- Set `SKILL_LOOP_NOTIFY=webhook` and `SKILL_LOOP_WEBHOOK_URL` to an HTTPS
  endpoint accepting JSON `{"text": "..."}`. Redirects and URL credentials are
  rejected. Keep the URL in a local, ignored environment file or launchd
  environment, never in a committed plist or shell command history.
- These settings must reach the wrapper via its supported local environment.
  The improvement wrapper can use its trusted `.envrc`/direnv setup. Generation
  never evaluates primary `.envrc`; its credentials and notifications must be
  inherited from the operator or private LaunchAgent environment.

Notification is best effort: one request with a five-second socket timeout,
no retry, or a five-second macOS subprocess timeout. An unavailable Python
interpreter prevents delivery and produces a fixed stderr warning instead.
Notifier errors never replace the original job exit code. A killed process or
unloaded LaunchAgent cannot send its own failure notification.

Check all three job heartbeats offline:

```bash
python3 scripts/job_monitor.py --check-heartbeat --project-root .
```

Exit 0 means all success timestamps are fresh; exit 1 reports missing, invalid,
future, or stale timestamps. Thresholds are the paid-run interval plus 24 hours for improvement (96 hours
by default; see `SKILL_LOOP_MIN_INTERVAL_HOURS` below), 48 hours for daily
generation, and 14 days for weekly generation. This command reads only the two
existing `logs/.skill_*_state.json` files and does not notify or modify anything.
Use the primary repository whose logs the improvement checkout shares, or pass
its path with `--project-root`. After upgrading, jobs without a recorded success
warn until their first healthy run; old `last_run` values are not evidence of
success.

State records UTC `last_success_at` (an ISO timestamp for improvement, a mapping
with independent `daily` and `weekly` timestamps for generation). A completed
daily check with no eligible ideas or an already open PR is healthy. An
improvement run is also healthy when the LLM review completed, was merged into
the report, and returned no improvement items. When the score is below the
threshold, the LLM review is unavailable (no review prompt, no `claude` result, CLI error, budget
stop, or a failed merge re-score), and there is nothing else to improve, the run
counts as failed. A skill at or above the threshold, or one improved from
auto-review items alone, still records success without the LLM review. Other
non-healthy outcomes also count as failed: a rolled-back improvement whose score
did not rise, a failed `claude` improvement, or a missing `gh`. A failed paid run is
not retried until the next interval, so it alerts once the 24-hour grace has
passed. Dry runs, lock
skips, and failures do not refresh it. A failed improvement attempt returns
nonzero even when scoring and the summary succeeded.

Both the improvement loop and the generation pipeline run the newest `claude` on
`PATH`, not the first one. The wrappers put `/opt/homebrew/bin` ahead of the
native installer's `~/.local/bin`, so an old Homebrew copy used to win. It answered
the review prompt in prose, so no review ever parsed (#652). Each run logs the
chosen path. When several copies exist, it probes each with `--version` and logs
the versions, including the copies it skipped; a single copy or a pin is not
probed and logs `version unknown`. Relative or empty `PATH` entries are resolved
to absolute paths first. To pin an executable, set `SKILL_LOOP_CLAUDE_BIN` to an
absolute path in the plist's `EnvironmentVariables`. If the pin is not an
absolute path to an executable file, the Python job exits 1 before scoring or
generation starts; the wrapper has already synchronized the automation checkout
by then. Code that imports these scripts and calls `run()` directly, bypassing
`main()`, still runs the bare `claude` name.
The weekly pipeline passes its selected executable to both mining and scoring
children via `SKILL_LOOP_CLAUDE_BIN`; their availability checks and LLM calls
use that exact executable, including pins whose filename is not `claude`.

The LLM review call is capped by `SKILL_LOOP_REVIEW_BUDGET_USD` (default `5.00`
US dollars per call; values outside 0.01 to 10 or not numeric fall back to the
default with a warning). launchd does not pass your shell environment, so set it
in the installed `com.trade-analysis.skill-improvement` plist under
`EnvironmentVariables` and reload that agent; `install_launchd.py` preserves a
customized plist instead of overwriting it.
When the CLI reports `error_max_budget_usd`, the loop stops the review at once
instead of retrying, and the log names this variable. A review reads
many files: live probes cost $3.18 over 4 turns with the default model and
$2.07 over 9 turns with `--model sonnet`, which is why the earlier $0.50 and
$1.00 caps stopped every review. $5 is a starting point, not a guarantee (#652).
The review call may only use the read-only tools Read, Grep and Glob, and is
capped at `SKILL_LOOP_REVIEW_MAX_TURNS` turns (default `12`; integers from 1 to
40, anything else falls back to the default with a warning). The review prompt
lists files to inspect, so the model reads them before answering; the former
single turn stopped every review at its first read (#652). On
`error_max_turns` the loop stops at once, without retrying, and the log names
this variable. Set it in the plist the same way as the budget variable.

Because a review is expensive, the loop spaces paid work using
`SKILL_LOOP_MIN_INTERVAL_HOURS` (default `72`; integers from 1 to 720, anything
else falls back to the default with a warning). launchd still fires the
`StartCalendarInterval` every day. After the lock and git checks, the loop reads
`last_attempt_at` from `logs/.skill_improvement_state.json`. If it is newer than
the eligible interval, the run logs `skipping: last attempt at X, next due at Y`
and exits 0 without scoring or calling `claude`. For settings of 24 hours or
more, the eligible time is five minutes before the nominal interval expires
(default: 71 hours 55 minutes after the last attempt). This bounded startup-jitter
grace keeps a daily trigger on its third day when the previous scoring/startup
finished a few seconds later. Settings below 24 hours remain strict. The grace
does not promise DST/calendar scheduling or catch up a missed trigger.
A skip never writes
`last_success_at`. `last_attempt_at` is written right before the LLM review
starts, whatever the outcome, so a failing review is not retried before the next
eligible window either. Missing, unparsable, timezone-less or future stamps do not
block a run. `--dry-run` never spends and ignores the gate. To run now, pass
`--force`, for example `python3 scripts/run_skill_improvement_loop.py --force`.

On a second-pass pre-commit failure, the loop logs the detected failed hook IDs
from the entire captured output (ANSI color stripped) and the final 2,000 characters
of each output stream before rolling back. If no hook ID is available, the log
says `unknown`; the diagnostic tails remain available. Round-robin state advances
to the next skill on the next eligible run even after a pre-commit rollback;
a failed run does not write `last_success_at`. Selection uses `last_skill_name`
to locate the next name in the current sorted catalog, so a new earlier-sorting
skill cannot shift the numeric cursor into retrying the previous skill. Both
`last_skill_name` and the legacy `last_skill_index` are saved through the existing
attempt/completion state paths. Old states without a name, and states naming a
removed skill, retain the numeric-index fallback for their first selection;
the chosen name is then persisted. History is not a cursor fallback because it
can lag an interrupted attempt. Old states have no catalog snapshot, so their
first migrated selection cannot reconstruct historical catalog changes.
A one-skill catalog necessarily selects that sole skill again. No additional
cooldown is applied.

`job_monitor.py --check-heartbeat` derives its improvement threshold from the
same variable and default (interval plus 24 hours), so if you override the
variable in the improvement plist, set the same value in the heartbeat job's
environment as well. Success is recorded after
normal cleanup; it does not prove that a PR was merged or deployed.

The fourth template schedules `run_skill_heartbeat.sh` independently at 08:00
local time. It runs `job_monitor.py --notify-heartbeat`, checks the same success
thresholds, and defaults to a local macOS notification without opt-in. Each
unhealthy job produces one generic notification per watchdog invocation; healthy
jobs do not notify. Missing, invalid and future timestamps also notify. Delivery
failure remains best effort and never turns stale health into a successful exit.
The ordinary `--check-heartbeat` command above stays silent and read-only.

For an explicit opt-out, run `python3 scripts/install_launchd.py --notify off`.
It creates `logs/.skill_loop_notify_off`, which turns off watchdog and failure
notifications from the next run, overriding any `SKILL_LOOP_NOTIFY` value; no reload
is needed. The plists stay exact template renderings, so later updates (including
the move-aside step above) keep the opt-out without repeating it. `--notify default`
removes the file. An older hand-edited `SKILL_LOOP_NOTIFY=off` plist is refused as
customized: move it aside once and rerun with `--notify off`.
`macos` and `webhook` remain supported. The watchdog does not source `.envrc`, so
webhook settings must reach its process through its private local LaunchAgent
environment. It does not modify success state or start the monitored jobs.
Do not put webhook secrets into committed templates. Local macOS delivery depends
on OS notification permissions and the GUI session. A sleeping/offline machine or
an unloaded watchdog cannot deliver a notification; verification requires checking
its own `launchctl print`/logs as well. No agents are installed by merely checking
out this change; activate them with the installer only when ready.


## Smoke evidence layers (issue #507)

| Layer | Current evidence / remaining work |
|---|---|
| PR CI | Offline dependency declarations, table/runner regression tests, provider fixtures, workflow replay, and FMP fault-injection/redaction tests for all 20 FMP-required skills; not proof of every CLI failure path or every provider |
| Nightly | Packaged dependency runner unpacks each committed `.skill` archive with required third-party packages, runs its CLI contract and records `pass`, `fail`, or `incomplete`; the job is fail-closed since #349, so a `fail` turns the run red. A separate keyless run checks optional-provider suites. Most contracts only run `--help` |
| Weekly sample | #506 tracks the separate live happy-path sample; the reviewed manifest, sanitizer checks, renderer and public CI guard are in place for three keyless skills, while the private runner and scheduled PR remain follow-up work. It cannot establish fallback, personal-state, or failure-path coverage |
| Monthly LLM sample | Instruction-only and model-driven checks remain planned under #507; they need separate runtime/cost authorization |

Read the nightly artifact's aggregate `outcome` and per-skill rows, not only the
GitHub conclusion. Exit 2 and `ok: null` mean incomplete coverage; warnings
identify pending/skip cases. The nightly step stays green on exit 2 with a
warning annotation and fails on exit 1 or any other nonzero code, which
overrides incomplete coverage. Exit 0 with aggregate `pass` is the expected
result. A green step with a warning means that a contract is pending or skipped.
See [packaged smoke outcomes](packaged-deps-smoke.md#evidence-outcomes-issue-507-partial-implementation)
for the schema and remaining acceptance gaps. Issue #507 remains open until
its full set of layers and coverage requirements is met.

### Optional-provider tests without keys

The separate `keyless-nightly.yml` job runs daily at 06:23 UTC and on manual
dispatch. From the locked dev + CI environment run
`python -m pytest -q scripts/tests/test_keyless_nightly.py` and
`python -m scripts.keyless_nightly`. Each optional FMP or Finviz integration
(including MCP) selects its skill once. Each pytest child starts with a temporary
home and no inherited provider credentials. No repository secrets are required.
Tests may supply fictional keys or mock providers. These suite results do not
establish that every fallback reaches a useful output. The manual options demo
also has a specific keyless price assertion.

Inspect the 14-day `keyless-results` artifact. Exit 1 indicates a failure
(including zero collected tests), 2 indicates skipped cases, and 0 requires
all cases to pass. Both nonzero results fail this job. A missing artifact
also fails the upload. FMP provider fault injection is covered separately by
`python -m pytest -q scripts/tests/test_fmp_required_fault_injection.py`
(429, timeout and empty-result responses, exit codes, and API-key redaction in
stdout, stderr and generated report files); other provider failure paths remain
separate under #507.

### Smoke and sample inventory

[Smoke and sample coverage](smoke-sample-coverage.csv) gives each skill in
`skills-index.yaml` one row. It records **definitions**. For actual outcomes
check the PR test results and the nightly `deps-nightly-smoke.json` artifact.

- `smoke` requires a nightly command selected by the runner, a synthetic CLI
  test, or both. The current nightly commands check `--help` in a clean room.
  They do not exercise data retrieval or analysis. The synthetic column names
  the tests in `scripts/tests/test_kanchi_personal_smoke.py`.
- `excluded` requires a reason. The nightly selects skills with required
  third-party dependencies. A command outside that scope (`ineligible`),
  a deferred command (`pending`), any skipped commands (`partial` or `skipped`)
  or a skill with no executable script receives no nightly credit. A separate
  synthetic CLI test still counts. For example, `portfolio-manager` exercises
  CSV holdings in PR CI while its live broker probe is skipped.
- Weekly samples use the reviewed manifest in
  [`config/weekly-sample-manifest.json`](../../config/weekly-sample-manifest.json).
  The personal skills are `excluded-personal` from that live layer. The
  inventory check reads the manifest, so claiming `sample` or `both` without a
  manifest entry fails CI. See [`weekly-sample.md`](weekly-sample.md) for the
  bundle contract, status rules and rendering commands. The private runner and
  scheduled pull requests remain follow-up work for #506. Workflow replays,
  ordinary unit tests, imports and static examples are outside these counts.

When adding or renaming a skill, update the CSV in the same PR. Match the
nightly field to the command(s) in `scripts/check_skill_deps.py`, or record
the applicable gap. For new synthetic cases, bind the test to its CLI with
`@personal_cli("skill-id")` and the `skill` fixture, or use the Kanchi manifest.
Join multiple commands or tests with ` + `. Run
`python3 -m pytest -q scripts/tests/test_smoke_sample_coverage.py scripts/tests/test_kanchi_personal_smoke.py`.
The existing `repo-scripts` CI row rejects missing, duplicate and retired IDs,
unsupported coverage claims and exclusions without reasons.

### Offline personal CLI checks

Run `python3 -m pytest scripts/tests/test_kanchi_personal_smoke.py -q`
from the repository environment with the dev and CI dependencies installed.
The `repo-scripts` CI row includes these checks for all ten personal skills in
#507. The fixtures use fictional data. Each subprocess gets a temporary home
and working directory, an environment without provider keys, and a Python
audit hook that records and blocks socket attempts.

| Skill | Evidence checked |
|---|---|
| `kanchi-dividend-review-monitor` | The review queue flags a dividend cut. |
| `kanchi-dividend-us-tax-accounting` | The tax sheet distinguishes the 60-day and 61-day cases. |
| `portfolio-manager` | The CSV review reports gross and net long/short holdings. |
| `drawdown-circuit-breaker` | The ledger records a partial close just below the daily loss limit. |
| `trade-performance-coach` | The review flags a moved stop and increased size. |
| `trader-memory-core` | Manual ingest creates an IDEA in both the thesis YAML and its index. |
| `pre-trade-discipline-gate` | An order over budget produces a NO_GO report and matching journal entry. |
| `weekly-performance-digest` | The digest keeps open trims separate from cumulative closed-trade P&L. |
| `trade-hypothesis-ideator` | Pass 1 preserves rejected ideas. Pass 2 recomputes a supplied card’s priority. |
| `signal-postmortem` | A short signal with a lower manual exit has a negative price return and a TRUE_POSITIVE outcome. |

The memory case invokes `thesis_ingest.py` directly to keep the socket guard
active. The ideator uses a saved example card. These checks leave live accounts,
the Alpaca connection probe, LLM generation and provider failure paths outside
their scope.

## API metadata contract maintenance

After changing a skill's credentials or API modes, update its `integrations`
in `skills-index.yaml`, run `python3 scripts/check_api_requirements.py`, and
regenerate with `python3 scripts/generate_catalog_from_index.py`. This also
regenerates the required EN/JA README API-guidance blocks linking to the canonical
matrices and individual guides. `--check` rejects edits or missing guidance
sentinels, in addition to index-derived catalog drift. It also regenerates
website category provider badges and API matrix cells while keeping
localized descriptions/non-provider badges. Update any workflow profile and
regenerate workflow docs and Navigator snapshot/package when inputs change.
See [API declaration coverage and limits](metadata-and-workflow-schema.md#api-declarations-versus-credential-reads-653).
