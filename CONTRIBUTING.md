# Contributing to Claude Trading Skills

Start with a small problem that another person can reproduce. Examples include a
workflow recipe, a correction to skill metadata or API requirements, a clearer
starter prompt, a missing test fixture, or a pitfall you found during real use.
See the [project vision](PROJECT_VISION.md#16-community-and-governance)
([日本語](PROJECT_VISION.ja.md#16-コミュニティと運営方針)) and the
[Code of Conduct](CODE_OF_CONDUCT.md).

**Keep decisions with the user.** This project provides no financial advice.
Keep individual buy/sell recommendations, profit guarantees and broker execution
out of contributions. Use fictional inputs and remove personal information,
account exports, credentials and private session data. Follow [SECURITY.md](SECURITY.md)
for sensitive reports.

## Report a problem or propose a change

Search [Issues](https://github.com/tradermonty/claude-trading-skills/issues)
and [pull requests](https://github.com/tradermonty/claude-trading-skills/pulls)
for work already in progress. If you find a match, add a minimal example to it.
Otherwise [choose an issue form](https://github.com/tradermonty/claude-trading-skills/issues/new/choose).
For a bug, include the skill, command, platform, expected result and actual result.
A documentation fix can start with the page and the step where you got stuck.

## Set up a development checkout

Start a branch from current `main` in your clone. From its root, use Git, uv
and a [supported Python version](config/python-support.json). The commands
below select Python 3.11 and include the optional CI dependencies.

```bash
uv sync --python 3.11 --locked --no-install-project --extra dev --extra ci
uv run --no-sync pre-commit install --hook-type pre-commit --hook-type pre-push
uv run --no-sync python -m pytest scripts/tests/test_github_templates.py -q
```

Activate the environment before using Git so local hooks find the project
dependencies. Use `source .venv/bin/activate` in Bash or Zsh, or
`.venv\Scripts\Activate.ps1` in PowerShell.

For a code change, reproduce the failure with a test, make the change and rerun
the relevant suite. For example, to test position sizing, run
`uv run --no-sync python -m pytest skills/position-sizer/scripts/tests -q`.
Keep provider calls offline with fixtures. For instruction-only changes, check
the [knowledge skill test contract](docs/dev/knowledge-skill-test-contract.md).

## Add or update a skill

Edit the source in `skills/<skill-name>/`. The `name` in the YAML frontmatter of
`SKILL.md` must match the directory. Describe when the skill should run, the inputs
it needs and what to do if they are missing. For a new skill, follow the
[creation checklist](CLAUDE.md#creating-a-new-skill).

1. Register the skill in [skills-index.yaml](skills-index.yaml), including its
   API requirements. Add tests and register new test paths in `pyproject.toml`
   where appropriate. For executable Python helpers, declare dependencies in
   `skills/<skill-name>/requirements.txt`. Use `# stdlib-only` when the helpers
   use only the standard library.
2. Update the skill count, category entry and API Requirements Matrix row in
   both the [English](docs/en/skill-catalog.md) and [Japanese](docs/ja/skill-catalog.md)
   catalogs. If adding a category, include it in both catalogs and both READMEs.
3. Run `uv run --no-sync python scripts/generate_catalog_from_index.py`.
   Check the English and Japanese README descriptions and API sections.
   For skills requiring keys, check the provider entries against the actual
   modes and prerequisites. Edit the index to correct generated blocks.
4. After index or workflow changes, run
   `uv run --no-sync python skills/trading-skills-navigator/scripts/build_snapshot.py`.
   Run `uv run --no-sync python scripts/generate_quality_dashboard.py` when its
   inputs change, including the skill index.
5. Run `uv run --no-sync python scripts/package_skills.py --skill <skill-name>`
   for each changed skill and repeat with `--check`. For plugin skills run
   `uv run --no-sync python scripts/sync_plugin_skills.py` and repeat with
   `--check`. Replace `<skill-name>` with the directory name in these commands.
6. With the package in place, run
   `uv run --no-sync python scripts/generate_skill_docs.py --skill <skill-name> --overwrite`.
   Review the generated English page, Japanese stub and indexes. Update
   [handwritten guides](docs/README.md) directly. Run
   `uv run --no-sync python scripts/generate_skill_docs.py --check` and
   include the corresponding generated changes in your PR.

The [maintenance runbook](docs/dev/maintenance-runbook.md) maps changes to
generators and validation commands.

## Open a pull request

Use the [PR template](.github/pull_request_template.md). Link the issue, explain
what changed for the user and add an entry under Unreleased in
[CHANGELOG.md](CHANGELOG.md) for a user-visible change. Run the relevant checks
and review the diff, including the files staged for commit.

```bash
uv run --no-sync pre-commit run --all-files
git diff --check
git diff --cached --check
bash scripts/run_all_tests.sh
```

The last command runs each test group in isolation and also runs at pre-push.
Report what passed, what was skipped and what still needs validation. Distinguish
offline examples from live provider results.
