# Issue #977: run the trader-memory CLI from installed distributions

## Selection and boundary

Base: `4f936fa958bbb1ee30c94dca1e70c9f40744db8b` (current main).
The plugin installation's launcher selects `uv run --project` even when its
derived root has no `pyproject.toml`. This replaces a usable interpreter with
an environment missing the skill's dependencies and blocks every subcommand.
This user-facing execution failure is prioritized over larger provider-contract
projects requiring external credentials and work already owned by other agents.

Open PRs #958, #959, #962, #963, #964 and #965, Issue comments, repository
branches and registered worktrees have no overlapping trader-memory launcher
work. Existing review agents are completed. Preserve the root checkout and all
other worktrees, including untracked `.crypto_regime_cache/`.

Worktree: `/private/tmp/cts-issue977-20261206`.
Branch: `codex/issue977-plugin-cli-20261206`.
No existing thesis state, provider API, broker, or external installation is used.

## Final implementation plan

1. Add failing regressions first. Copy the actual skill to a plugin-shaped
   install and extract the actual `.skill` into a standalone layout outside the
   repository. Run the launcher with uv discoverable but no project file; a
   deterministic uv stub must prove that it is never selected. Also extract the
   archive below an unrelated project with its own `pyproject.toml`; that
   ancestor must not capture the installed skill's environment. Exercise store,
   ingest and review against disposable fictional state, including forwarded
   arguments and exit status. Keep a repository-project uv routing test.
2. Select the adjacent subcommand script for the default installed layout;
   preserve `CLAUDE_TRADING_SKILLS_REPO` as an explicit target/root override.
   Re-exec through uv only when the selected root contains `pyproject.toml`, the
   selected target is in that root's repository layout
   (`skills/trader-memory-core/scripts/<target>`), and the existing recursion
   guard permits it. Automatic root selection additionally requires the
   repository-specific `skills-index.yaml` marker; explicit repo override does
   not require that marker. A coincidental ancestor project, including one that
   installs the archive under its own `skills/`, must not qualify. Otherwise
   use `sys.executable`,
   preserving UTF-8 output, argument forwarding and child exit codes.
3. Check both jsonschema and PyYAML on the direct-interpreter path. Missing
   dependencies must return the existing launcher dependency error code (3),
   identify missing modules and give installation guidance that works without a
   repository. Do not claim uv is absent when it is present, auto-install
   packages, disable schema validation, or change persistence semantics.
4. Update the launcher contract in SKILL.md and EN/JA guides, add a CHANGELOG
   entry, regenerate the trader-memory `.skill` and marketplace copies. Keep
   unrelated generated files unchanged.

## Acceptance and validation

- Plugin and standalone distributions work with uv present and no project file:
  empty-store list, fictional manual ingest, store list and review summary.
- Explicit repo override, repository uv routing, no-uv, recursion guard,
  UTF-8, invalid commands/targets and child failures retain their contracts.
- Missing jsonschema or PyYAML produces actionable exit 3 without traceback.
- Targeted trader-memory tests and guide/packaging/import tests pass. Run Ruff,
  normal pre-commit, strict metadata/workflow checks, documentation/package/plugin
  drift gates and the required full test matrix with system Bash.
- Obtain independent plan review before implementation, then independent code
  review after validation. Resolve all findings, repeating each review at most
  three times; do not repeat a clean approval needlessly.
- Recheck live Issue/PR overlap and head before publishing. Commit and create a
  PR with `Closes #977`; do not merge or close the Issue in this task.

## Review log

- Plan review round 1: P2 finding addressed. An unrelated ancestor project could
  capture standalone execution; require repository target layout as well as a
  project file, and add an extracted-package regression under a foreign project.
- Plan review round 2: APPROVE; no unresolved findings. This is the final plan.
- Code review round 1: P2 finding addressed. A foreign project could also use a
  `skills/` install directory. Require the repository catalog marker for automatic
  selection and add an actual archive regression in that layout.
- Code review round 2: APPROVE; the reviewer independently exercised the foreign
  `skills/` installation (exit 0, empty list, no uv call), 26 launcher cases,
  source/package/plugin consistency, Ruff and whitespace checks. No findings
  remain.

## Validation record

- Before implementation: new regressions failed for the plugin uv invocation,
  standalone target lookup and missing-dependency diagnostics (5 failures).
- After launcher/package/plugin updates: all 10 new regression cases passed,
  including foreign ancestor project, all three subcommands, child exit codes,
  explicit override, recursion/no-uv fallback and both dependency failures.
- Final trader-memory suite: 839 passed, including all distribution regressions.
- Initial repo-route test attempts hit the sandbox's default uv cache access
  restriction. Re-running with a dedicated writable UV_CACHE_DIR succeeded;
  no runtime or test bypass was added.
- Existing plus new launcher cases: 26 passed. Related guide/import/plugin
  tests: 24 passed. Ruff check/format, normal staged-file pre-commit and strict
  metadata/workflow hook passed.
- Repository-wide Ruff lint/format (1,214 files) and codespell passed. The
  launcher also parses under Python 3.9; runtime tests use locked Python 3.12.14.
- The sandbox rejected localhost HTTP-server binds in unchanged FXMacroData and
  MT5 tests. Re-running those complete rows outside the sandbox, without source
  changes or real provider/broker calls, passed 115 and 103 tests respectively.
  Retain the initial matrix failures as environment evidence rather than claim
  an uninterrupted clean matrix run.
- Final matrix closeout: the initial run was 75/78 rows passed. Full reruns of
  FXMacroData (115 passed), MT5 (103 passed) and repo-scripts (5,132 passed / one
  skip) validated all 78 rows. Unique final-row totals: 19,024 passed / two
  environment skips (optional finvizfinance, legacy Ruff 0.9.6 formatter check).
  No test failure remains after these environment-corrected reruns.
