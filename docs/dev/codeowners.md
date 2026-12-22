# Code owners and the sensitive-path summary

Issue #1226 makes changes to security-sensitive files visible on pull requests.
It has two parts, `.github/CODEOWNERS` and an informational CI summary. Neither
part blocks a merge.

## What CODEOWNERS covers

Every line names `@tradermonty`. The listed areas are:

- the CODEOWNERS file, workflows and Dependabot configuration;
- agent instructions (`AGENTS.md`, `CLAUDE.md`);
- dependency manifests and lockfiles: `pyproject.toml`, every `requirements*.txt`, `uv.lock`, `docs/Gemfile` and `docs/Gemfile.lock`;
- hooks and policy: `.pre-commit-config.yaml`, `scripts/hooks/`, `.secrets.baseline` (which can allowlist a secret), `config/security-exceptions.json` (dependency audit exceptions) and `config/ci-test-policy.yaml` (which can waive tests);
- release and distribution: `scripts/release_assets.py`, `scripts/package_skills.py`, `scripts/build_directory_edition.py`, `scripts/publish_directory_edition.sh` and `.claude-plugin/marketplace.json`;
- the classifier, `scripts/report_sensitive_paths.py`.

`**/requirements*.txt` also matches the generated copies under `plugins/` and
`examples/`. Users install those copies, so one skill dependency change can
appear as several rows. This is intended.

These are deliberately not listed:

- The individual scripts that pre-commit local hooks call from outside `scripts/hooks/`. A change to the hook wiring still shows through `.pre-commit-config.yaml`.
- Per-plugin `plugin.json` files. They are generated copies, and the drift gates check them.
- The maintainer-local `launchd/` agents and `scripts/run_*.sh`. They do not run in CI or for users.

## What CODEOWNERS can and cannot enforce here

GitHub reads CODEOWNERS from the pull request's base branch. On a matching pull
request, it requests a review from the owner. A pull request cannot remove its
own review request by editing CODEOWNERS.

No branch protection rule or ruleset requires code-owner approval, so owner
review is not mandatory. Issue #610 tracks protecting `main`, and this change
leaves that unchanged. On a self-authored pull request, the owner is the
author. GitHub does not request a review from the author, and the author cannot
approve their own pull request. For the maintainer's own changes, CODEOWNERS
gives visibility, not enforcement.

Last-match-wins does not matter here, because every line has the same owner.

## Sensitive path summary in CI

The `sensitive-paths` job in `.github/workflows/ci.yml` runs on pull requests
with `contents: read` and `pull-requests: read`. The job:

1. Checks out the pull request's base commit with `persist-credentials: false`. It never checks out or runs the pull request's code.
2. Lists the changed files with `gh api repos/<repo>/pulls/<n>/files`. The list includes renames, copies and removals.
3. Runs the base commit's `scripts/report_sensitive_paths.py` against the base commit's CODEOWNERS.
4. Writes a table to the job summary. The table shows the status, the path (old → new for a rename or copy) and the matching pattern.

The summary is informational, and the job passes whether or not sensitive
paths changed. It fails if the API call fails, or if CODEOWNERS or the file
list cannot be parsed. The job compares the event's base and head SHAs with PR metadata
before and after pagination and checks the number of distinct files against
both reported counts. A mismatch (including truncation above the 3000-file
API limit) produces an incomplete-review warning instead of a verdict.
Review the full diff manually in that case.
Filenames come from the contributor, so the table renders them as code spans
with backticks, `|` and control characters replaced.

The job skips with a note when its base commit has no classifier or no
CODEOWNERS file. This happens on the pull request that adds them, and on any
pull request whose base commit predates that merge.

### Trust boundary

A `pull_request` run uses the workflow file from the pull request's merge
ref, so a pull request that edits `ci.yml` can change or remove this job. The
"read from the base commit" guarantee holds only while `.github/workflows/` is
unchanged. Such an edit is itself an owned path, and CODEOWNERS still requests
review from the base-branch copy. For that pull request, the request is the
only remaining signal, and it is not mandatory. A first-time fork
contributor's workflows also need maintainer approval before they run. `pull_request_target` would close the gap, but it brings
write-token risk, so it is not used.

## Adding a pattern

The classifier supports only two pattern forms, and the tests reject anything
else:

- a root-anchored file `/path/file` or directory `/path/dir/`;
- `**/<glob>`, where the glob has no `/` and matches the basename at any depth.

After editing CODEOWNERS, run:

```bash
python3 -m pytest scripts/tests/test_report_sensitive_paths.py -q
```

The test checks that the syntax is valid, that every owner is `@tradermonty`,
and that every pattern matches at least one tracked file. After the change
merges, `gh api repos/tradermonty/claude-trading-skills/codeowners/errors`
should return no errors.
