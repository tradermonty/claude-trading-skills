# Quality dashboard evidence refresh (#298)

The offline generator `scripts/generate_quality_dashboard.py` reads the committed
snapshot. `--check` tests reproducibility against that snapshot; it does not prove
that the inputs are current. A deterministic fingerprint binds static catalog
provenance to the index, policy, replay inventory and test-presence inputs. When
those inputs change, static attribution becomes unknown until a refresh; stored
historical measurements retain their separate provenance. Both dashboard pages display each measured input's
commit, time and source independently of the collection time.

## Refresh locally

With the locked development environment and authenticated read access to this
repository's Actions artifacts and issues:

```sh
uv run --locked --no-sync python scripts/refresh_quality_dashboard.py
uv run --locked --no-sync python scripts/generate_quality_dashboard.py
uv run --locked --no-sync python scripts/generate_quality_dashboard.py --check
```

The collector makes read-only GitHub API requests with `gh api`. It writes the
snapshot only after collection succeeds. API failures fail the command and leave
the old snapshot and pages untouched. Missing or expired coverage artifacts
produce unknown coverage in the new snapshot, without carrying old values forward.
The generator itself needs no network access.

Coverage is from `executable-code-coverage-report` on the latest successful
**main push** run of `ci.yml`, not necessarily the checked-out commit. The artifact
run ID and SHA are checked before its whitelisted JSON member is read. An older
CI commit remains visible as older evidence. The run update timestamp is reported
as such, not as an exact test completion timestamp.

The high-severity count uses open issues with `[P0]`/`[P1]` in their title or a
`P0`, `P1`, `priority:p0`, or `priority:p1` label, excluding PRs. This repository-wide
proxy does not clear a specific skill for release. Verification totals summarize
the catalog declarations; collecting them does not re-run skill audits.

## Interpreting the evidence

- **Beta duration.** Use a full checkout of main. The collector walks first-parent
  changes to `skills-index.yaml` and dates the current uninterrupted beta period
  from its merge or direct commit in UTC. Re-entry resets the clock. A shallow
  checkout, an edited index or a missing prior observation can leave the start
  unknown. If beta skills exist and none can be dated, the refresh stops before
  replacing the snapshot. Partial results retain only proven dates.
  The generator uses the snapshot date, so elapsed days are reproducible.
- **Drift.** Read the metadata job on the latest completed main push to `ci.yml`,
  even when the run failed. Package covers the all-skill check. Docs covers the
  skillset, skill, workflow, README catalog and dashboard checks. Navigator covers
  its snapshot. Every required step must succeed for a clean result. A failed
  check is reported explicitly. A missing or skipped check leaves the group
  unmeasured unless another check in the group failed. Coverage can come from
  a different, successful run.
- **Workflow replays.** Read `workflow-replay-report.json` from the
  `workflow-replay-report` artifact of the latest completed main push to
  `ci.yml`, even if the run failed. Count a workflow once when its
  `required-only` and `full-path` variants both completed and matched their
  golden files. Drift, execution errors and halted runs do not pass. The
  denominator comes from that report's covered workflows. The inventory row
  uses the current checkout and can differ. Missing, expired or incomplete
  results leave the measurement unknown. Duplicate variants or conflicting
  execution identities stop the refresh. Replays use offline inputs and
  include fixture and manual steps. They cannot verify live provider access.
- **Executed smoke commands.** The latest completed scheduled main run of
  `packaged-deps-nightly.yml` supplies `deps-nightly-smoke.json` from the
  `packaged-deps-nightly-report` artifact. Count command observations, including
  failed expectations. Skips and pending skills add nothing. An absent result
  file, a table error or a harness error that could discard results leaves the
  count unknown. A green job, the declarations file and the replay inventory
  cannot establish how many commands ran.
- **Dual-axis auto scores.** `dual-axis-score-report.yml` runs every Sunday
  06:17 UTC and on manual dispatch; the report job is restricted to
  `refs/heads/main`. It runs the deterministic auto
  axis of `run_dual_axis_review.py` for every catalog skill with tests skipped
  (the same auto-score mode the improvement loop uses) and uploads
  `dual-axis-score-report.json` as the `dual-axis-score-report` artifact. The
  refresh reads the newest successful completed `schedule` or `workflow_dispatch`
  run on `main`; the report must cover every current catalog skill ID, use the
  `dual_axis_auto_skip_tests` method, and carry integer scores 0..100. The
  dashboard renders 90-100 / 80-89 / 70-79 / below-70 counts and labels the row
  as auto-axis with tests skipped: the LLM axis and test execution are not
  included, so this is not the final dual-axis score. Missing, expired or
  catalog-mismatched reports leave the metric unmeasured; malformed reports,
  run/artifact identity mismatches, or a report commit that differs from the
  run `head_sha` fail the refresh. Snapshot schema version 3 stores this metric
  as an object.
- **Remaining gaps.** The [weekly live sample](https://github.com/tradermonty/claude-trading-skills/issues/506) still needs an
  attributable source and stays visible as unmeasured. A successful offline job
  cannot establish when a provider last returned usable data.

## Weekly update proposals

`quality-dashboard-refresh.yml` runs weekly and on manual dispatch. It validates
the collector and generator, refreshes the snapshot, regenerates both languages,
checks deterministic drift and docs source links, and uploads the three proposed
files as `quality-dashboard-refresh-<attempt>` (30-day retention). A separate
job proposes a changed snapshot from a
unique `automation/quality-dashboard-<run>-<attempt>` branch. If an automation PR
is already open, it retains the new artifact and skips creating another PR; merge
or close the pending PR before the next update. Branches are never force-pushed.

Both jobs check out the triggering main SHA without persisting credentials.
The refresh job only reads contents, Actions and issues. Only evidence collection
receives its read-only GH_TOKEN. A successful refresh with a nonempty dashboard
diff enables the publication job with contents and pull-requests write access.
It downloads the artifact outside the checkout, verifies the exact three paths
and the digest recorded after validation, then copies the files as data. Only
the final proposal step receives GH_TOKEN for the CLI and Git credential helper.

Keep `issues: read` explicit. The repository issues endpoint includes pull
requests, so receiving rows alone does not establish that the token can read
issues. If the count looks low, compare the open P0/P1 titles and labels
against the snapshot at collection time using an account with issue access.

In repository Settings → Actions → General, **Allow GitHub Actions to create and approve pull
requests** must be enabled for PR creation. If repository policy denies it, the
`gh pr create` step fails visibly; the uploaded evidence remains available. The
workflow does not approve or merge PRs.

`GITHUB_TOKEN`-created PRs do not normally trigger the other PR workflows. The
refresh workflow runs its own focused checks; a reviewer must arrange remaining
required checks before merging. Pages is configured to build legacy `main:/docs`;
a reviewed merge changes that source. This change does not verify a Pages deploy.

Issue #298's unknown metrics stay visible. Related #495/#496 sources are consumed
without modifying their clients, index declarations, or baseline evidence.
