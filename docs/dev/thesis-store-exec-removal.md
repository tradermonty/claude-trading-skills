# Removing `exec()` from `thesis_store.py`: why it was deferred, and a staged plan

Status: **not done.** `skills/trader-memory-core/scripts/thesis_store.py` still runs
`_exec_parts()`, which `exec`s the seven `thesis_store_parts/*.py` fragments into its
own namespace (`# nosec B102`, `thesis_store.py:172`). It only ever executes this
package's own files, so it is a code-hygiene and audit finding, not an injection path.

## Why a one-step conversion to real modules is too risky

The single shared namespace is a contract that callers and tests rely on, and the
code behind it is money-critical (position sizing, P&L, futures direction).

1. **Monkeypatches must reach every caller.** Five tests patch names on the
   `thesis_store` module and expect code in *other* fragments to see the patch:
   `_save_thesis` (`scripts/tests/test_workflow_replay_ep.py`,
   `test_workflow_replay_shapiro.py`), `_try_state_file_lock` and
   `_STATE_LOCK_TIMEOUT` (`test_doctor_readonly.py`), and `_LOCK_PLATFORM`
   (`test_issue847_index_consistency.py`). With `from .persistence import
   _save_thesis`, a patch on the facade no longer reaches `lifecycle` or the
   position modules. Keeping these tests unchanged means a call-through design,
   not plain imports.
2. **Independent copies loaded by path.** `pre-trade-discipline-gate`
   (`check_pre_trade_discipline.py:440`) and five test files load `thesis_store.py`
   with `spec_from_file_location` under a different module name and no `sys.path`
   change. Each gets a fully separate copy, including the `_SCHEMA` cache and lock
   registries. Relative imports fail in that loading mode; absolute imports would
   share one set of fragment modules between copies.
3. **Lock wrappers are rebound in the shared globals.** After the fragments run,
   13 public writers plus `validate_state` are replaced in the namespace by
   `_serialize_state_operation(...)` wrappers. Fragments call those public names
   internally (e.g. `open_position`, `close`, `trim`, `transition`,
   `attach_*_position` dispatch across `lifecycle` / `positions_*`), so today those
   inner calls go through the wrapper (re-entrant depth counting plus preflight).
   Separate modules would bind the unwrapped functions unless every module is
   rewired, which silently changes locking and preflight behaviour.
4. **Back-references and a cycle.** `locking` (executed first) calls helpers defined
   later: `_build_thesis_for_registration` (lifecycle), `_load_index` (persistence)
   and `_read_equity_position_report` (positions_equity). `positions_equity` and
   `positions_futures` import each other. Module-level mutable state uses `global`
   (`_SCHEMA` in validation; `_LOCK_PID`, `_STATE_*` and `_OPEN_LOCK_FILES` in locking).
5. **Layout guards.** `tests/test_thesis_store_parts.py` and the mypy/ruff
   configuration (`pyproject.toml` excludes, `docs/dev/type-checking.md`) assume the
   exec layout, so any change replaces those guards as well.

### Dependency map (names each fragment uses from elsewhere)

| Fragment | Uses from |
| --- | --- |
| locking | lifecycle (1), persistence (1), positions_equity (1) — all at call time |
| validation | facade constants only (`_SCHEMA*`, `_FORMAT_CHECKER`, `_VALID_EXIT_REASONS`, `_parse_dt`) |
| persistence | facade (`INDEX_FILE`, `_TYPE_ABBR`, ...), validation (`_validate_thesis`) |
| lifecycle | facade, persistence (14), validation (4) |
| positions_equity | facade, persistence (7), validation (9), positions_futures (4) |
| positions_futures | facade, persistence (7), validation (6), positions_equity (`_sum_realized`) |
| queries | facade, persistence (3), validation (1) |

Only `validate_state` is defined twice: in queries, then wrapped in the facade.

## Staged plan

Run the saved `thesis_store` test set (1,179 tests: everything under
`skills/trader-memory-core` plus every test file naming `thesis_store`) before and
after each stage. The results must be identical, and no test may change without the
change being called out.

- **Stage 0, decision.** Choose between (a) the lowest-risk removal, inlining the
  fragments back into `thesis_store.py` in `_PART_FILES` order (identical semantics,
  but it undoes the Issue #502 split), and (b) real modules (stages 1–5). Both
  retire `test_thesis_store_parts.py`.
- **Stage 1, pin the behaviour first.** Add tests for nested writer calls
  (lock depth, preflight count) and for path-loaded copies being independent.
  Changing no code yet.
- **Stage 2, `_common.py` + leaves.** Move facade constants, `_parse_dt` and the
  format checker into `thesis_store_parts/_common.py`. Convert `validation` (which
  keeps its own `_SCHEMA` cache) and `queries`.
- **Stage 3, persistence and lifecycle.** Replace the patched seams with qualified
  lookups (`persistence._save_thesis(...)`) and have the facade forward `setattr` of
  those names to the owning module. Otherwise the five tests move to patching the
  owning module, which needs maintainer sign-off.
- **Stage 4, positions and locking.** Break the equity/futures cycle by moving
  `_sum_realized` to `_common`. Pass the three locking back-references in as
  preflight callbacks from the facade. Apply the lock wrappers where the functions
  are defined, so internal calls keep going through them.
- **Stage 5, loaders and cleanup.** Make path loading import the fragments as a
  per-copy subpackage (or replace it with a normal import plus explicit state
  isolation). Then delete `_exec_parts` and the `# nosec B102`, update the
  `pyproject.toml` excludes and `docs/dev/type-checking.md`, and confirm
  `bandit -r skills/trader-memory-core --ignore-nosec -t B102` reports nothing.
