---
title: >-
  A sub-agent command that starts with cd into a worktree outside the project
  directory can wait on a permission prompt the orchestrator cannot see
type: learning
timestamp: '2026-12-07T23:00:00+00:00'
source: ISSUE-3329
signal: theme-candidate
---

**Trigger.** An orchestrator puts its builders in `/tmp/wt-<issue>` worktrees,
outside the project directory. A sub-agent stops making progress: no new
commit, no file change, no test process with that worktree as its cwd. Its last
transcript event is a Bash `tool_use` with no result, and the command starts
with `cd /tmp/wt-<issue> && …`.

**Claim.** Claude Code can prompt the user before a `cd` into a directory
outside the session's working directories, even when bypass permissions is on.
A background sub-agent's prompt goes to the maintainer, not to the
orchestrator, so the agent waits on it and the orchestrator sees only silence.
The maintainer, in turn, sees permission prompts they did not expect and
cannot place. Commands that take the path as an argument (`git -C <path>`,
absolute file paths, `uv run --directory <path>`) do not trigger it.

**Evidence.** Epic #3329 run, 2026-12-07:

- The maintainer asked: "why do you keep asking me about shell commands?
  bypass permissions is set."
- The orchestrator's own commands had used `cd /tmp/wt-…` chains.
- The PR #7067 conflict-resolution agent's last event, at 21:44, was a
  `cd /tmp/wt-4187 && …` command that never returned. The worktree was
  unchanged for 72 minutes and no process ran in it.
- The orchestrator stopped the agent and restarted it with a no-`cd` rule.

**Corroboration to look for.** Another stalled worktree agent whose last event
is an unanswered `cd` command. If one appears, add a rule to the
`work-epic-tasks` brief template and `notes/parallel-development.md`: worktree
agents never `cd` outside the project; they use `git -C`, absolute paths or
`--directory`. The orchestrator's stall check should read the last transcript
event, not only the worktree.
