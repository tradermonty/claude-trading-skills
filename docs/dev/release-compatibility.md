# Release and compatibility policy

The repository uses stable SemVer tags `vMAJOR.MINOR.PATCH` for the **whole repository**. A tagged release includes every `.skill` archive from that tag, its matching `workflows/` and `skillsets/` source, release notes, and `SHA256SUMS`. Skill packages have no separate versions. Tags containing `-` (SemVer prereleases such as `v1.2.0-rc.1`) are excluded by the workflow trigger and start no run. Any other `v*` tag that is not exactly `vMAJOR.MINOR.PATCH`, for example `v1.2` or `v1.2.3+build`, starts a run that fails at the tag check, so the run is red and nothing is published. The workflow sets GitHub's latest Release explicitly from SemVer ordering: only a tag higher than every published stable tag becomes latest.

Increase MAJOR for incompatible skill inputs/outputs, metadata, or workflow contracts; MINOR for backward-compatible skills or workflows; PATCH for backward-compatible fixes and documentation. While major is zero, explain any incompatible change explicitly in the migration guide. Preserve a dated version section in [CHANGELOG.md](https://github.com/tradermonty/claude-trading-skills/blob/main/CHANGELOG.md) with **Skills**, **Workflows**, and **Breaking metadata** entries, even when a category has no changes.

The CHANGELOG must be UTF-8 and use exactly `## [X.Y.Z] - YYYY-MM-DD` (no `v` in the heading), with a valid ISO date. Each release must contain one nonempty subsection headed exactly `### Skills`, `### Workflows`, and `### Breaking metadata`. Fourth-level headings and bold labels do not substitute for these headings. For example:

```markdown
## [1.2.3] - 2026-10-12

### Skills
- Fixed input validation.

### Workflows
- No changes.

### Breaking metadata
- No changes.
```

## Package and manifest compatibility

| Release | `.skill` assets | `workflows/` and `skillsets/` | Support rule |
| --- | --- | --- | --- |
| Unreleased (main) | Unreleased (main) | Unreleased (main) | Development snapshot only; use one commit for all components. |

Add a concrete `vX.Y.Z` row before creating each tag, with that exact tag in the first three columns. The release builder refuses a tag without its row. It reads only this rendered four-column table: the `Release` header row, then a `---` separator row, then contiguous rows. Rows inside HTML comments, code fences, or indented code blocks do not count. Escape a literal pipe in a cell as `\|`. For a release, use all `.skill` assets and workflow/skillset manifests from the **same tag**. Cross-version mixing is unverified and unsupported unless a future row explicitly documents and tests it. The Python/OS support matrix is separate: [compatibility-matrix.md](compatibility-matrix.md).

## Release procedure

1. Finish the [production verification gates](production-verification.md), including live high-severity Issue review. The first `v1.0.0` waits for the P0 CI/provider work tracked in Issues #293 and #332.
2. Update `CHANGELOG.md` and the table above for the chosen stable tag. Record skill additions/changes/deprecations, workflow changes, and breaking metadata changes. Add migration instructions for every incompatible or renamed skill.
3. Merge the release metadata changes to `main`, require normal CI green, then create and push the tag on that reviewed main commit. Do not tag an unmerged branch.
4. The tag workflow checks main ancestry and that the remote tag did not move; validates every committed `.skill` against its source, including ZIP member safety; then prepares sorted assets, `SHA256SUMS`, and release notes. It creates a **draft** GitHub Release, downloads the uploaded assets, compares their bytes and checksums, and publishes only after verification. An interrupted or failed run leaves a draft for manual investigation; it does not overwrite an existing Release. The final step reads every page of the releases API, excludes drafts, and passes an explicit latest flag to `gh release edit`: a patch tag for an older line, such as `v1.0.1` after `v1.1.0`, is published without moving `releases/latest`. Runs share one non-cancelling concurrency group, so releases publish one at a time. GitHub keeps only one pending run per group, so a third tag pushed while two runs are queued cancels the middle pending run before it starts and no draft is created; re-run that workflow. Push release tags one at a time.
5. [Verify one download](#verify-one-download) from the latest Release before installing. To check a full set, run `sha256sum -c SHA256SUMS` (Linux) or `shasum -a 256 -c SHA256SUMS` (macOS) in the directory containing all the assets.

## Verify one download

Save one `.skill` file and `SHA256SUMS` from the same [release](https://github.com/tradermonty/claude-trading-skills/releases/latest) in a fresh directory. Keep both filenames unchanged. For example, with the files in `downloads/`, run this from a repository checkout with Python 3.11 or newer:

```bash
python3 scripts/release_assets.py verify-download --asset downloads/position-sizer.skill
```

Expect `position-sizer.skill: OK` and exit code 0. The command reads the adjacent manifest and checks only the named file. If verification fails, stop and download both files again from the intended tag.

Without a checkout, run `sha256sum position-sizer.skill` (Linux) or `shasum -a 256 position-sizer.skill` (macOS) in the download directory. Compare all 64 hexadecimal digits with the entry for that exact filename in `SHA256SUMS`. A match checks consistency with the manifest. The manifest covers only the tagged skill assets, excluding snapshots of `main` and GitHub source archives.

## Repository prerequisite: tag ruleset

The repository has an active tag ruleset named `protect-release-tags`. The workflow runs the YAML found at the tagged commit, so a check written inside that YAML can be removed by whoever creates the tag. Only repository settings can enforce the policy.

- Target: tags matching `refs/tags/v*`.
- Rules: restrict creation, updates, and deletion.
- Bypass list: maintainers and admins only. The Write role must not be a bypass actor.
- Enforcement: Active.
Verify the configuration with an account that can edit the ruleset.

1. Run `gh api --paginate repos/tradermonty/claude-trading-skills/rulesets` and find the ID of `protect-release-tags`.
2. Run `gh api repos/tradermonty/claude-trading-skills/rulesets/30067179` using the ID from step 1 if it has changed. Check that `target` is `tag`, `enforcement` is `active`, and `conditions.ref_name` includes only `refs/tags/v*` with no exclusions. Confirm that `rules` contains `creation`, `update`, and `deletion`.
3. Check that `bypass_actors` contains only the two `RepositoryRole` entries for Maintain (4) and Admin (5), both with `bypass_mode` set to `always`. GitHub can omit this field for callers without ruleset write access. If it is missing, repeat the check with an authorized account. `current_user_can_bypass` describes only the caller.

Branch protection on `main` is the other half of the trust chain, because the workflow requires the tag commit to be an ancestor of `main`.

## Deprecation and migration template

For each removed, renamed, or incompatible skill/workflow, add a guide linked from the relevant CHANGELOG release entry. Use this structure:

```markdown
# Migrate from <old name> to <new name> in vX.Y.Z

- Affected assets and workflow IDs:
- Last compatible release:
- Input, output, metadata, or configuration change:
- Steps to move local files and settings (including backup):
- How to verify with fictional or paper data:
- Rollback: install the prior tag's matching .skill assets and manifests together.
```

Keep old release assets available for rollback. Never silently rename a package or imply that swapping only a `.skill` archive preserves compatibility with a different-tag workflow manifest.

## Proposed main branch ruleset (#610)

[protect-main.json](protect-main.json) is a **disabled** template. It does
not change the active release tag ruleset. It targets only main, disallows
deletion and force pushes, and requires a current PR branch with zero required
approvals and no bypass actors. Both required checks use GitHub Actions
(app 15368). Required CI checks the result of each blocking CI job including
the test matrix. Sensitive path summary is informational. Keep the needs list
current when adding jobs. Build and validate docs site is a separate check.

1. Merge the aggregate job first. Verify both contexts and their app IDs
   on a new PR, including a docs-only change. Check that a failed test
   blocks Required CI. Confirm bots can update their PR branches.
2. Have a repository administrator review the [GitHub ruleset fields](https://docs.github.com/en/rest/repos/rules)
   and compare current settings. Only after approval, activate the reviewed
   branch ruleset and read back the effective rules on main. Do not duplicate
   an existing ruleset.
3. Verify a stale branch and a failing PR are blocked. Use an isolated
   disposable repository with identical rules and a non-bypass actor to test
   direct push rejection. A [dry run](https://git-scm.com/docs/git-push)
   sends no update and cannot establish server rejection. Never probe the
   live default branch with a real write. Record actual enforcement evidence
   separately from the rehearsal.
4. If legitimate merges are blocked unexpectedly, an administrator can
   return this branch ruleset to disabled while investigating. Leave the tag
   protection unchanged.
