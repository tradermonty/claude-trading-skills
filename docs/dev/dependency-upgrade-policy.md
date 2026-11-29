# Dependency upgrade policy

Applies to the root project (`pyproject.toml`, `uv.lock`, `requirements.lock`), which is
used for development, CI and the sandbox image. Standalone skill manifests
(`skills/*/requirements.txt`) keep their own floors for the Python 3.9 compatibility
contract and are not covered by the ranges below.

## Ranges

Runtime dependencies are limited to the **minor version CI has tested**: the floor is the
locked version and the ceiling is the next minor release. For example,
`requests>=2.34.2,<2.35` while `uv.lock` pins `requests==2.34.2`.

| Package | Range | Locked |
| --- | --- | --- |
| pyyaml | `>=6.0.3,<6.1` | 6.0.3 |
| requests | `>=2.34.2,<2.35` | 2.34.2 |
| scipy | `>=1.17.1,<1.18` | 1.17.1 |
| yfinance | `>=1.8.0,<1.9` | 1.8.0 |

`jsonschema` and `packaging` keep their existing floors. `pandas-market-calendars` stays
pinned by `config/market-calendar-dependency.yaml`.

## Upgrading

1. Raise the range in `pyproject.toml`, normally by one minor version (floor = the new
   tested version, ceiling = the next minor).
2. `uv lock`, then `uv sync --locked --extra dev --extra ci` and run the full test suite.
3. Regenerate the hash-pinned file with the command in its header:
   `uv export --locked --no-dev --no-emit-project --format requirements-txt > requirements.lock`
4. Commit `pyproject.toml`, `uv.lock` and `requirements.lock` together. CI's
   `hash-locked-install` job fails if `requirements.lock` does not match `uv.lock`, then
   installs it with `pip install --require-hashes` in a clean venv and runs a smoke test.

Dependabot (`uv` ecosystem) updates `pyproject.toml` and `uv.lock` but not
`requirements.lock`, so its PRs fail `hash-locked-install` until step 3 is run on the
branch. A major-version bump (for example yfinance 2.x) needs a reviewed changelog check
of every skill that imports the package, not only a green test run.
