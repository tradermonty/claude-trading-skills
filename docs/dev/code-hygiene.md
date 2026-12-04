# Code Hygiene

## Code hygiene budget

Ruff enforces B904 (explicit exception context), B007 (unused loop variables),
B017 (specific expected exceptions), and C901. The current complexity ceiling
is 128, matching the existing maximum; it prevents growth rather than certifying
that existing complex functions are maintainable. Lower `max-complexity` in
`pyproject.toml` as those functions are simplified. The policy regression rejects
increases above 128 and global/per-file suppression of these rules.

In addition, `scripts/check_complexity_ratchet.py` enforces a tighter
`max-complexity = 20` ratchet (issue #925) against
`config/complexity-baseline.json` across `skills/` and `scripts/` (excluding
`**/tests/**`). New or unbaselined functions exceeding 20 fail CI, as do
baselined functions whose complexity increases. When splitting a baselined
function, lower its recorded complexity in `config/complexity-baseline.json` or
remove the entry once its complexity is 20 or below.

Pytest loads `scripts.pytest_firstparty_warnings` through the shared `addopts`,
including each canonical CI matrix row. Unexpected `DeprecationWarning` instances
attributed to production files under `skills/` or `scripts/` fail the session and
appear in a dedicated terminal summary. Classification uses source filenames so
flat skill imports are covered. Warnings from dependencies and test fixtures
remain visible; explicitly expected warnings captured with `pytest.warns` remain
valid. Keep the normal pytest warnings plugin enabled for this audit.
