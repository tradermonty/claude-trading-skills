# Issue #513: guided workflow entrypoint

## Selection and scope

Base: `origin/main` at `2e3fff62a865cf3610f1aa045a4b4f13bdcf3c33`.
Live queue at selection: PRs #958, #959 and #960 were CLEAN, with no review
requests or comments, 91 passing checks each, and one skipped scheduled-only
external-link check. No Dependabot PRs were open.

Higher-priority #332, #921 and #652 were skipped because matching pre-existing
local/remote branches or registered worktrees already existed. Their work was
left untouched. No pre-existing branch or worktree named for #513 existed.
The root checkout was on an unrelated branch and was preserved; this run uses
an isolated worktree created from the base above.

Issue #513's fictional runner already landed in PR #603 and was extended in
PR #741. The remaining entrypoint defect is that `workflows/README.md` still
claims no runner exists. This slice corrects that claim and directs readers to
the existing English and Japanese runbooks. Runtime behavior is unchanged.
Changes are limited to that README and this plan, with no file overlap against
the three existing PRs, including their shared CHANGELOG changes.

## Final plan

1. Document the supported fictional offline runner at the workflow entrypoint:
   readiness, new run directory, run-scoped handoff, optional top-risk skip,
   pause/status exit 3, explicit decision/resume, completion exit 0.
2. State the boundary: local journal handoff only, no delivery to
   trader-memory-core; retain manual execution instructions for live data and
   other workflows. Link both existing runbooks for recovery and detail.
3. Run existing guided-run tests and exercise create/status/resume/completed
   resume; inspect run ID, hashes, statuses, journal and unchanged completed
   artifacts. Run repository metadata/document checks, pre-commit and diff checks.
4. Obtain independent implementation review, address findings (at most three
   rounds), then commit and open one draft PR. Do not merge.

## Review and acceptance

Independent plan review: one round, approved with no blocking findings.
No new tests are needed for this documentation correction; existing tests cover
the behaviors being documented.

Use `Refs #513`. The Issue remains open: journal delivery is not implemented.
Passing offline tests does not establish live-data execution or journal delivery.
Validation and implementation-review results are recorded in the PR body.
