#!/usr/bin/env bash
# Publish a built directory edition to the claude-directory branch.
#
# Usage: bash scripts/publish_directory_edition.sh EDITION_DIR SOURCE_SHA
#
# Replaces the whole content of the branch with EDITION_DIR and pushes one new
# commit. History accumulates: the branch is created as an orphan the first time
# and is never force-pushed. Nothing is committed when the content is unchanged.
# Run from a checkout whose git remote can be pushed to.
#
# Environment overrides (used by tests): EDITION_REMOTE (default origin),
# EDITION_BRANCH (default claude-directory).
set -euo pipefail

if [ "$#" -ne 2 ]; then
  echo "Error: usage: publish_directory_edition.sh EDITION_DIR SOURCE_SHA" >&2
  exit 2
fi

edition=$1
source_sha=$2
remote=${EDITION_REMOTE:-origin}
branch=${EDITION_BRANCH:-claude-directory}

if [ ! -f "$edition/.claude-plugin/marketplace.json" ]; then
  echo "Error: $edition does not look like a built edition" >&2
  exit 1
fi

work=$(mktemp -d)
wt="$work/publish"
# A throwaway local branch carries the commit; the source branches are never touched.
tmp_branch="edition-publish-$$"
cleanup() {
  git worktree remove --force "$wt" >/dev/null 2>&1 || true
  git branch -D "$tmp_branch" >/dev/null 2>&1 || true
  rm -rf "$work"
  git worktree prune >/dev/null 2>&1 || true
}
trap cleanup EXIT

set +e
git ls-remote --exit-code --heads "$remote" "$branch" >/dev/null 2>&1
status=$?
set -e

if [ "$status" -eq 0 ]; then
  git fetch --no-tags --depth=1 "$remote" "refs/heads/$branch"
  git worktree add -b "$tmp_branch" "$wt" FETCH_HEAD
elif [ "$status" -eq 2 ]; then
  echo "Branch $branch does not exist on $remote; creating it as an orphan"
  git worktree add --orphan -b "$tmp_branch" "$wt"
else
  echo "Error: could not query $remote for branch $branch (git ls-remote exit $status)" >&2
  exit 1
fi

find "$wt" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
cp -a "$edition"/. "$wt"/

git -C "$wt" add -A
if [ -z "$(git -C "$wt" status --porcelain)" ]; then
  echo "No changes to publish"
  exit 0
fi

git -C "$wt" \
  -c user.name="github-actions[bot]" \
  -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
  commit --quiet -m "Build directory edition from $source_sha"
git -C "$wt" push "$remote" "HEAD:refs/heads/$branch"
echo "Published $source_sha to $branch"
