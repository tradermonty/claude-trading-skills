# Claude directory edition

A generated, script-free edition of a few skills for the Claude plugin
directory. The full plugins under `plugins/` are unchanged.

## Why the edition exists

The Claude plugin directory rejects plugins from publishers that are not
Verified if they contain Python, JavaScript or TypeScript, shell scripts, hooks
or local MCP servers. Only Markdown, text, JSON, YAML and image files are
accepted. This repository's owner is not Verified, and most skills ship Python
tools, so they cannot be submitted as they are.

Skills that need no scripts can be submitted. Rather than maintain a second copy
by hand, one source (`skills/`) feeds both editions: the full plugins on `main`
and a generated edition on the `claude-directory` branch.

## How it works

| Piece | Path | Role |
|---|---|---|
| Manifest | `directory/edition.json` | Plugin name, display name, version, description, keywords and the list of skills. JSON only, so the builder stays stdlib-only. |
| Builder | `scripts/build_directory_edition.py` | Copies the listed skills, writes `plugin.json`, `marketplace.json` and `README.md`, copies `LICENSE` and the logo, then validates the result. |
| Publisher | `scripts/publish_directory_edition.sh` | Replaces the content of the `claude-directory` branch with a built tree and pushes one commit. |
| Workflow | `.github/workflows/claude-directory-edition.yml` | On push to `main` and on manual dispatch: build, then publish. |
| CI gate | `Claude directory edition validation` step in `.github/workflows/ci.yml` | Runs `--validate-only`, so a pull request that breaks the edition fails before merge. |

Output tree, which is the root of the `claude-directory` branch:

```
.claude-plugin/marketplace.json
plugins/<name>/.claude-plugin/plugin.json
plugins/<name>/skills/<skill>/...
plugins/<name>/assets/logo.png
README.md
LICENSE
```

Commands:

```bash
python3 scripts/build_directory_edition.py --validate-only     # what CI runs
python3 scripts/build_directory_edition.py --out /tmp/edition  # build into an empty or absent directory
python3 scripts/build_directory_edition.py --check /tmp/edition # exit 1 and list paths when the tree differs
```

`--check` ignores a top-level `.git`, so it also works on a checkout of the
branch. Two builds from the same sources are byte-identical.

### What the builder copies and drops

- It reuses `should_include` and `iter_package_files` from
  `scripts/package_skills.py`, the same exclusions as `sync_plugin_skills.py`:
  no `tests/`, `__pycache__`, `.pyc` or `.DS_Store`.
- It also drops a skill's top-level `agents/` folder. That folder holds Codex
  metadata such as `agents/openai.yaml`, which the Claude edition does not use.
  Only the top-level folder is dropped; a nested folder with the same name is
  kept. The rule is `EDITION_EXCLUDED_TOP_LEVEL_DIRS` in the builder and is
  covered by a test.

### Validations

Each one fails the build. Nothing is only a warning.

- Every output file has an allowed type: `.md .txt .json .yaml .yml .png .jpg
  .jpeg .gif .svg .webp`, or the exact name `LICENSE` or `README.md`.
- No file has an executable bit, and there are no symlinks.
- No `hooks/` or `bin/` directory, and no `.mcp.json` or `mcp.json`. A
  `commands/` directory is allowed only if it holds nothing but allowed types.
- Every listed skill exists, has a `SKILL.md`, and its frontmatter `name`
  equals the directory name.
- A text scan of every `.md`, `.txt`, `.json`, `.yaml` and `.yml` file in each
  copied skill rejects references to `scripts/`, `python ` and `python3 `,
  `pip install`, `uv run`, `requirements.txt`, `.py` file names, `subagent_type`
  and `agents/` paths. Each hit is printed as `path:line`. A line that says a
  skill has no `requirements.txt`, such as "no `requirements.txt`", is not a hit.

## Adding a skill

A skill qualifies when all of these hold:

1. It has no scripts. Its value is in the instructions and references.
2. It works with Claude's built-in web search or an approved connector, and
   needs no API key that the user must set in an environment variable.
3. It passes the validation above. Run `--validate-only` after adding it.

Then add the skill name to `directory/edition.json`, bump `version`, and run the
builder. The next push to `main` publishes it.

If the validation fails, fix the skill in `skills/` only when the fix is also
right for the full edition. Otherwise leave the skill out of the edition.

## Future candidates

- `scenario-analyzer`: depends on the repo-level agents in `agents/` through the
  Task tool, so it fails the scan. It becomes a candidate once those agents are
  bundled inside the skill.
- Skills that use the official FMP connector instead of Python scripts.

## Submission

The directory submission tracks the `claude-directory` branch. The branch is
generated: do not edit it and do not send pull requests to it. The workflow adds
one commit per change and never force-pushes, so the history accumulates. The
branch is created as an orphan on the first run.
