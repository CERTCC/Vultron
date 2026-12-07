#!/usr/bin/env bash
# merged-checkout.sh — is this checkout parked on a branch that already merged?
# Usage: bash .agents/skills/shared/merged-checkout.sh
#
# Run by orient-agent at session start, from the session's launch checkout.
# The editor's language server is rooted there, so a checkout left on a merged
# branch checks every file against old code (#7060). This script only reports
# and recommends; it never switches the branch.
#
# Reports (stdout) when all hold: HEAD is on a branch other than main, the
# working tree is clean, and a merged pull request has that branch as its head
# with HEAD's commit as its head commit (so a reused branch name, or a fork's
# PR of the same name, is not taken for this branch). Silent otherwise: a
# detached HEAD, main, an unborn branch, local changes, or no such merged PR.
#
# Exit codes: 0 when the check ran (a report is stdout, not an error);
#             2 not a git checkout, or a git or PR lookup failed (reason on
#             stderr).
set -euo pipefail

if ! TOP=$(git rev-parse --show-toplevel 2>/dev/null); then
  echo "merged-checkout: not a git checkout: $(pwd)" >&2
  exit 2
fi

BRANCH=$(git symbolic-ref --quiet --short HEAD || true)
if [ -z "$BRANCH" ] || [ "$BRANCH" = "main" ]; then
  exit 0
fi
if ! STATUS=$(git status --porcelain); then
  echo "merged-checkout: git status failed in $TOP" >&2
  exit 2
fi
if [ -n "$STATUS" ]; then
  exit 0
fi

if ! SHA=$(git rev-parse --verify --quiet HEAD); then
  exit 0  # an unborn branch: nothing has merged
fi
if ! PR=$(gh pr list --repo CERTCC/Vultron --head "$BRANCH" --state merged \
  --json url,headRefOid \
  --jq "[.[] | select(.headRefOid == \"$SHA\")][0].url // empty"); then
  echo "merged-checkout: could not look up merged PRs for $BRANCH" >&2
  exit 2
fi
if [ -z "$PR" ]; then
  exit 0
fi

# The count is a hint, so a failed fetch or a missing origin/main prints "?".
git fetch -q origin main 2>/dev/null || true
BEHIND=$(git rev-list --count HEAD..origin/main 2>/dev/null || echo "?")
echo "Checkout $TOP is on $BRANCH, whose PR $PR has merged;" \
  "the tree is clean and $BEHIND commits behind origin/main."
echo "Recommend switching it to main: git -C $TOP switch main &&" \
  "git -C $TOP pull --ff-only"
