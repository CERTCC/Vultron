#!/usr/bin/env bash
# post-pr-comment.sh — post a comment on a PR and print that comment's URL.
#
# The PR pipeline records the URL of the comment each phase posts
# (`triage_comment_url`, `execute_comment_url`). `gh pr review --comment`
# prints no URL, and `gh pr view --json comments` does not list reviews, so a
# URL "captured" after one is whichever earlier comment the reader found
# (#6098). `gh pr comment` prints the URL of the comment it just created, and
# that output is the only source this script reads: it never looks a URL up.
#
# Usage: bash .agents/skills/shared/post-pr-comment.sh <pr-number> <body-file>
#
# Prints the comment URL on stdout, and nothing else.
#
# Exit codes:
#   0 — posted; the URL printed is this PR's comment
#   1 — gh failed, or printed no comment URL for this PR (nothing to record)
#   2 — bad arguments
set -uo pipefail

PR="${1:-}"
BODY_FILE="${2:-}"
if ! [[ "$PR" =~ ^[0-9]+$ ]] || [ -z "$BODY_FILE" ]; then
  echo "Usage: post-pr-comment.sh <pr-number> <body-file>" >&2
  exit 2
fi
if [ ! -r "$BODY_FILE" ]; then
  echo "❌ post-pr-comment: cannot read body file $BODY_FILE" >&2
  exit 2
fi

# gh writes notices to stderr, so only stdout is parsed; stderr is kept apart
# and shown only when gh fails (#6847).
GH_ERR=$(mktemp)
trap 'rm -f "$GH_ERR"' EXIT

if ! OUT=$(gh pr comment "$PR" --body-file "$BODY_FILE" 2>"$GH_ERR"); then
  echo "❌ post-pr-comment: gh pr comment failed: $(cat "$GH_ERR")" >&2
  exit 1
fi

URL=$(printf '%s\n' "$OUT" | grep -E "^https://github\.com/[^/]+/[^/]+/pull/${PR}#issuecomment-[0-9]+$" | tail -n 1)
if [ -z "$URL" ]; then
  echo "❌ post-pr-comment: gh pr comment printed no comment URL for PR #${PR}" \
    "(got: ${OUT:-nothing}); record no URL rather than guess one" >&2
  exit 1
fi
printf '%s\n' "$URL"
