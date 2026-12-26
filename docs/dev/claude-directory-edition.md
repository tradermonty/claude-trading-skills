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
| Manifest | `directory/edition.json` | Plugin name, display name, version, description, keywords, the list of skills, one summary and one example prompt per skill, the edition notice, per-skill `exclude` lists, `overrides_base` and `content_sha256`. JSON only, so the builder stays stdlib-only. |
| Overrides | `directory/overrides/<skill>/...` | Files that replace or add files in the edition copy of a skill. |
| Builder | `scripts/build_directory_edition.py` | Copies the listed skills, applies exclusions and overrides, appends the edition notice, writes `plugin.json`, `marketplace.json` and both READMEs, copies `LICENSE` and the logo to `.claude-plugin/icon.png`, where the directory listing reads it, then validates the result. It ships no other copy of the logo: the directory refuses an update that adds, removes or changes any image or font relative to the live version. |
| Publisher | `scripts/publish_directory_edition.sh` | Replaces the content of the `claude-directory` branch with a built tree and pushes one commit. |
| Workflow | `.github/workflows/claude-directory-edition.yml` | On push to `main` and on manual dispatch: build, then publish. |
| CI gate | `Claude directory edition validation` step in `.github/workflows/ci.yml` | Runs `--validate-only`, so a pull request that breaks the edition fails before merge. |

Output tree, which is the root of the `claude-directory` branch:

```
.claude-plugin/marketplace.json
plugins/<name>/.claude-plugin/plugin.json
plugins/<name>/README.md
plugins/<name>/skills/<skill>/...
plugins/<name>/.claude-plugin/icon.png
README.md
LICENSE
```

The root `README.md` is the branch notice. `plugins/<name>/README.md` is the plugin
README that the directory submission reads: one line per skill, how the plugin
works, three example prompts, a "Not investment advice" section, support and
privacy links, and one line about the full edition.

Commands:

```bash
python3 scripts/build_directory_edition.py --validate-only     # what CI runs
python3 scripts/build_directory_edition.py --out /tmp/edition  # build into an empty or absent directory
python3 scripts/build_directory_edition.py --check /tmp/edition # exit 1 and list paths when the tree differs
python3 scripts/build_directory_edition.py --update-hash       # record content_sha256 after bumping version
python3 scripts/build_directory_edition.py --update-override-base  # accept new upstream files after re-checking overrides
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

### Exclusions, overrides and the edition notice

- `exclude` in the manifest maps a skill to relative paths that are dropped from
  the edition copy. A path that does not exist upstream fails the build.
- Files under `directory/overrides/<skill>/` replace the upstream file of the same
  path, or add a file when there is none. Overrides go through every validation
  below, including overridden `SKILL.md` files.
- `overrides_base` records the sha256 of each upstream file that an override
  replaces. When the upstream file changes, the build fails with "re-check the
  override, then run `--update-override-base`". Compare the new upstream file with
  the override, port what applies, then run `--update-override-base` and
  `--update-hash`. An entry without an override file is stale and also fails.
- An override whose recorded upstream file was renamed or deleted fails with
  "upstream renamed or deleted; re-check the override". `--update-override-base`
  errors in that case and for a stale entry; it never drops an entry silently. Remove
  or port the override, or remove the entry, deliberately.
- Every Markdown link to a relative path must resolve inside the edition copy.
  A link to an excluded or missing file fails, so removing a file also means
  removing the links to it, usually through an override. This check itself ignores
  fenced code blocks, `http(s):` links and `#fragment` links, but the directory text
  policy under Validations rejects all links and fences in skill text.
- The builder appends a short "Edition notice" section to every `SKILL.md`, after
  any override. The text is `edition_notice` in the manifest. It tells Claude to
  present outputs as AI-generated general research and never to give personalized
  buy, sell or hold recommendations, target prices, position sizes or allocations.

Current overrides and exclusions:

- `us-stock-analysis`: `SKILL.md` and `references/report-template.md` keep the
  analytical workflow and replace the rating, target price, entry, sizing, exit and
  allocation outputs with bull, base and bear scenarios, a valuation range with
  assumptions, key risks and what to monitor. `references/technical-analysis.md` changes
  only the trade-setup wording: the risk/reward step becomes invalidation levels and
  what to monitor, and the ATR note says it gauges typical price swings. The margin of
  safety line in `fundamental-analysis.md` stays upstream, because it is a standard
  valuation concept and does not frame a buy decision. The other references stay upstream.
- `scenario-analyzer`: the upstream `SKILL.md` hands the analysis and the review to two
  repo-level agents through the Task tool, which the edition cannot bundle. The
  `SKILL.md` override runs both as passes in one conversation: a primary scenario
  analysis, then a critical review pass that challenges the first. It also replaces
  the recommended-stocks lists and the final investment judgment with
  companies most exposed in each direction, what changed after the review, key risks
  and what to monitor, and presents the report in the conversation, saving a file only
  when asked. The references stay upstream.
- `quant-method-selector`: `references/integration.md` is excluded because it
  points to skills that are not in the edition, and the `SKILL.md` override says
  that other trading skills are not part of this edition. The override also removes the
  routes to other skills and the claim that the plugin continues with tools: a missing
  hypothesis goes back to the user, and a plan to run goes to the user's own tools.
- `market-news-analyst`: `references/report_template.md` renames the Market Positioning
  Insights block to Market Signals, described at the market level. The `SKILL.md`
  override uses WebSearch, names official sources in plain text and applies the
  upstream scoring and missing-data rules without the repository workflow.
  Version 0.2.5 removes the 0.1.1 text exemption. Confirm directory acceptance
  separately because the directory rejected edits in 0.2.2 and 0.2.3 as
  "text changed in a plugin with commands".
  `references/trusted_news_sources.md` names
  organisations instead of domains.
- Directory text policy overrides: `quant-method-selector` (`SKILL.md`,
  `references/method-cards.md`, `references/sources.md`) drops every web address and
  markdown link, keeping author, year and title as plain text, and points to its own
  files with backticked paths. `scenario-analyzer` (`SKILL.md`,
  `references/scenario_playbooks.md`) has no fenced blocks: the report and scenario
  templates sit between a "Template begins" line and an "End of template" line, short
  lists become bullets, and the workflow diagram is an indented block.
  `us-stock-analysis` writes "USD 1.2B for billions" instead of a dollar sign form, and its
  `SKILL.md` says only that there are no executable scripts, without a file name.
  The `method-cards.md` label "Stop/misuse" is "Misuse limits".
  Keep these in step with upstream through `--update-override-base`.

### Version policy and content hash

`version` must be strict semver `MAJOR.MINOR.PATCH`: no prerelease suffix, no
build metadata, no leading zeros.

`content_sha256` is the hash of the built `plugins/<name>/` folder. The algorithm:
take every file under the plugin folder in sorted relative-path order and feed
`<path> NUL <byte length> NUL <bytes>` to sha256. `plugin.json` is hashed without
its `version` field, so changing only the version does not change the hash.

Any change to the plugin content, whether from `skills/`, an override, the notice or
the manifest text, changes the hash. `--validate-only`, `--out` and `--check` then
fail until you bump `version` and run `--update-hash`.

`content_version` is the `version` at the time the hash was recorded. The rules:

- `--update-hash` refuses, and writes nothing, when the digest changed and
  `version` still equals `content_version`. Bump `version` first.
- It also refuses when `version` is not greater than `content_version`, so a
  downgrade is rejected. Versions compare numerically, so `0.10.0` is above `0.9.0`.
- On success it writes `content_sha256` and `content_version` (the current
  `version`) and nothing else. It still refuses if any other validation fails.
- `--validate-only`, `--out` and `--check` fail when `content_version` differs from
  `version`. A bump without `--update-hash` is half-done.
- A manifest with no `content_version` is treated as a first record, so the first
  `--update-hash` writes it.

This keeps the version submitted to the directory in step with the content.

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
  copied skill rejects references to `scripts/`, the lowercase words `python` and
  `python3`, `pip install`, `uv run`, `requirements.txt`, `.py`, `.sh`, `.js`,
  `.ts`, `.mjs` and `.cjs` file names, `bash`, `sh` or `node` run on a file,
  `npx`, `| sh` and `| bash`, `subagent_type` and `agents/` paths. Each hit is
  printed as `path:line`. The language name "Python", hosts such as
  `docs.python.org` and names such as Node.js are not hits. A phrase that says a
  skill has no `requirements.txt`, such as "no `requirements.txt`", is not a hit;
  "Mono requirements.txt" is.
- Markdown cannot carry executable content. A `SKILL.md` frontmatter `hooks` key,
  an `allowed-tools` value that includes Bash, a `!` followed by a backtick at the
  start of a line or after whitespace, and a fenced block that opens with three
  backticks and `!` all fail, in every copied Markdown file.
- An SVG that contains `<script` or an `on*=` event attribute fails.
- Directory text policy. The Claude plugin directory refused edition 0.2.1 with "Text
  changed in a plugin with commands": a plugin that has code blocks, install or download
  words, package manager names, settings or credentials file names, variables such as
  `$TOKEN` or web addresses may not change its text, and links must be plain
  `[text](target)`. Rather than rely on a plugin that carries those, every `.md`, `.txt`,
  `.json`, `.yaml` and `.yml` file under the plugin's `skills/` tree is scanned
  (`DIRECTORY_TEXT_PATTERNS`) and each hit is printed as `path:line` with the reason.
  Rejected: `http://`, `https://` and `www.`; domain-like names ending in com, org, gov,
  io, net, edu, ai, int, co.uk, or.jp, eu, co, jp, uk or cn (file names such as `SKILL.md`
  and abbreviations such as "e.g." and "U.S." are fine); markdown inline, reference and
  definition links; code fence lines opened with three backticks or three tildes; `$NAME`
  and `${...}`; HTML character codes such as `&#39;`; the file names `CLAUDE.md`,
  `AGENTS.md`, `requirements.txt`, `settings.json` and `.env`; the hook names
  SessionStart, PreToolUse, PostToolUse, UserPromptSubmit, SubagentStop and PreCompact;
  option flags such as `--name` after whitespace or at the start of a line (horizontal
  rules and table separators are fine); `window.` and `document.` followed by a name;
  `subagent` and `sub-agent`; the HTML tags `<script` and `<a `; the tool name
  WebFetch and the words URL and URLs; and the whole words
  install, installed, installing, installation, installs, download, downloads,
  downloaded, downloading, npm, npx, pip, pip3, yarn, pnpm, curl, wget and brew in any
  letter case. Use plain organisation names, backticked relative paths and plain or
  indented text instead. `plugin.json` and the READMEs are generated outside the skills
  tree and keep their support, privacy and homepage addresses. SVG files are outside this
  policy: the edition ships the unchanged live image assets, and the directory refuses
  any change to them.
- `live_unchanged` in `directory/edition.json` maps `<skill>/<path>` to the sha256 of
  the built file, edition notice included, as published in the live version. Such a
  file skips the directory text policy only while
  the built bytes still match; any edit fails the build until the text is restored or
  the entry is removed, and an entry for a file the edition does not ship also fails.
  The directory does not re-check text that did not change, so this keeps an older
  file that predates the policy. The other scans still run on it. Never update an entry
  just to make the build pass: change the file only when the directory accepts text
  edits to it, then remove the entry.

## Adding a skill

A skill qualifies when all of these hold:

1. It has no scripts. Its value is in the instructions and references.
2. It works with Claude's built-in web search or an approved connector, and
   needs no API key that the user must set in an environment variable.
3. It passes the validation above. Run `--validate-only` after adding it.

Then add the skill name, a summary and an example prompt to
`directory/edition.json`, bump `version`, run `--update-hash`, and run the
builder. The next push to `main` publishes it. A skill whose output is a
recommendation to buy, sell or allocate needs an override that replaces those
outputs with scenarios, ranges and risks, as `us-stock-analysis` does.

If the validation fails, fix the skill in `skills/` only when the fix is also
right for the full edition. Otherwise leave the skill out of the edition.

## Future candidates

- Skills that use the official FMP connector instead of Python scripts.

## Submission

The directory submission tracks the `claude-directory` branch. The branch is
generated: do not edit it and do not send pull requests to it. The workflow adds
one commit per change and never force-pushes, so the history accumulates. The
branch is created as an orphan on the first run.

### Editing an edition skill

The skill self-improvement loop (`scripts/run_skill_improvement_loop.py`) skips every
skill listed in `directory/edition.json`. An automated pull request that touches such a
skill fails CI until a person bumps `version` and reviews the overrides. If the
manifest is missing or unreadable, the loop skips nothing and logs a warning. The skill
auto-generation pipeline only creates new skills, so it needs no such rule.

When you edit an edition skill by hand:

1. Re-check each override of that skill against the changed upstream file.
2. Run `--update-override-base` if an override needed no change or was ported.
3. Bump `version`.
4. Run `--update-hash`, then `--validate-only`.
