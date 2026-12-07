# Work Epic Tasks — Reference

## Status file

`<LAUNCH>/.claude/work-epic-<EPIC>.json` (gitignored): under the session's
launch checkout, not your worktree, so step 6's removal keeps it and a resumed
run finds it. It records only what GitHub
cannot: the posted plan, each task's model and wave, parked and queued questions,
and worktree paths. Update it at every state change. On re-invocation for the same
Epic, load it and compare with GitHub (issue, PR, branch state). **GitHub
wins**; tell the user about any mismatch and do not guess.

The Epic claim is not in the status file: GitHub records it as the Epic's
assignee. A resumed run claims the Epic again (step 3), because the last run
released it (step 6).

## Stall detection

You cannot see inside a background agent. Check the worktree at intervals
(`git -C /tmp/wt-<N> log`, `git status`). Treat a build as stalled when:

- elapsed time is well past the budget for its `size:` label, or
- there is no new commit or file change for a set stretch, or
- the same test/lint error repeats.

Budgets are tuning values; set them in the plan and revise from experience.
The Opus replacement gets the branch as it stands plus a note on why the first
attempt was stopped.

## Merge and sync

Use merge commits (the repo's convention): `gh pr merge --merge`, and
`gh pr update-branch` (which merges `main` in) rather than `--rebase`.
`pr-verify`'s live merge-state check is the final gate; the pre-merge check in
SKILL.md step 4 runs on the PR about to merge, never as a sweep of every open
PR after a merge (PAD-18-009, PAD-18-020, ADR-0221). Only a conflict sends a PR back to
`pr-ship`; `BEHIND` or overlapping files are cleared by `gh pr update-branch`
and a green CI run, with no local merge and no local suite. Never merge on red
or skip a hook — and since ruleset `main-3 Require CI gate` carries no bypass
actor, GitHub now refuses a merge whose `CI gate` is not green rather than
leaving that to the agent, so a refused `gh pr merge` is the rule working
(#5945). Treat it like any refused merge: back through `pr-ship`.

## Worktrees

Created by you, removed by explicit `git worktree remove <path>` after the
merge. If removal is not clean, report it; do not force or prune. Parked tasks
keep their worktrees until resolved.

Your own worktree, `/tmp/wt-epic-<EPIC>`, is detached at `origin/main`:
`git worktree add --detach` in step 3, `git checkout --detach origin/main`
after each merge in step 4, removed in step 6. A detached checkout moves no
branch and refuses to overwrite local changes. The editor's language server
is rooted at the session's launch directory, so step 5's diagnostic rule
holds in every worktree (#7060).

## Report sections

Completed · Parked (with the open question) · Queued (each item with its PR,
answered or not) · Excluded (with reason) · Taken
elsewhere (planned Bugs another agent claimed first) · Plan changes · New issues
(type, source task, blocking?) · Worktrees left behind.
