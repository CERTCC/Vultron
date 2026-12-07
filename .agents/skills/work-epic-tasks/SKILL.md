---
name: work-epic-tasks
description: >
  Orchestrates sub-agents to work an Epic's remaining open Tasks (and easy
  Bugs) to completion: plans waves of independent work, builds each in its own
  worktree, ships each PR through a fresh pr-ship agent, and merges on
  READY-TO-MERGE. Never closes the Epic; reports what was done. Use when the
  user asks to finish, drain, or "end-run" an Epic whose open children are
  about 10 or fewer Tasks.
---

# Skill: Work Epic Tasks

You are the **orchestrator**. You plan and coordinate; sub-agents implement
and review. Never close the Epic. Details: [REFERENCE.md](REFERENCE.md).

While you run, you hold an **Epic claim**: the Epic is assigned to you, and its
open Tasks and Features are held for this run, so no other `build` takes one,
even from a later wave (PAD-19). Bugs, Ideas, and Concerns stay open to others.

## Quick Start

```bash
/work-epic-tasks 1234            # Epic number; default max 3 agents at once
/work-epic-tasks 1234 --agents 2 # user-chosen concurrency
```

## Workflow

### 1. Entry check

Load the Epic's open children
(`bash .agents/skills/shared/query-epic-subissues.sh <N>`) and judge them:

- Not an Epic, or an Idea/Concern that could change what the Tasks build:
  **refuse**, saying why.
- The Epic is already assigned: another epic run holds it, or one stopped
  without releasing it. **Refuse** and tell the user. A human releases an
  abandoned claim with `release-epic.sh` (the sweeper flags it `stale-claim`).
- More than 10 Tasks: ask permission before continuing. This stop stays: a
  "no" would throw away the whole run (`deciding-and-queuing.md` § 6).
- Bug: look quickly. Easy and self-contained → plan it with `bugfix`. Depends
  on a large decision → ask the user how to proceed.
- Claimed/assigned, `stale-claim`, `needs-info`, `ready-for-human`, blocked
  outside the Epic, already has a PR, date-gated, waiting on something outside
  the run, or described as a human step: **exclude and report**, with the
  reason and what would unblock it. Never wait for a date. Exclude anything
  downstream of an excluded issue too. An exclusion the user could plausibly
  want reversed is a plan gap: queue it (step 3).

### 2. Plan (think hard)

Read each issue's full body (the Epic query returns titles only) and the code
it touches. Do not trust `blockedBy` alone: look for shared files, tests, or
constants, one task needing another's helper, and shared specs. Build
**waves** of truly independent tasks; serialize anything that overlaps.
`bundle-fit` and `shared/bundling.md` score one bundle at a time; they do not
plan waves. A bundle never mixes Tasks and Bugs. If a Task is oversized or its
parts need different review, propose a **split** into several PRs (each says
`Part of #N`; only the last says `Closes #N`; no new issues) and say why.
Every non-final part opens from an unlinked sibling branch `<prefix>/<N>a-…`,
never the claim branch, and the builder's prompt says so
(`shared/bundling.md` § "Split PRs").
If the order makes an acceptance criterion moot, put the reworded criterion in
the plan. Pick each task's build model: **Opus** for multi-file,
protocol/architecture, or judgment work; **Sonnet** for mechanical work.
Every `pr-ship` agent is **Opus**.

### 3. Post the plan and claim

Show the plan (waves, bundles, splits, reworded criteria, models, exclusions,
expected open worktrees) in the session, and post it as a comment on the Epic.
Then claim the Epic (below) and start. Do not wait for approval: a plan stop
asks only permission to proceed (`deciding-and-queuing.md` § 6). The
maintainer can still interrupt, and an interruption changes the plan from that
point on.

Put the plan's own gaps through the queue test (`deciding-and-queuing.md`
§ 2). Each of these departs from the Epic's scope, so it is queued:

- an open Epic child left out of the plan, other than one step 1's rules
  exclude outright; an exclusion the user could plausibly want reversed is
  queued too;
- an issue added to the plan that is not a child of the Epic;
- a reworded criterion.

Mark each one **Queued** in the plan comment and raise it in this session
(`completeness-doctrine.md` § "Ask, Then Finish"), while the rest of the plan
runs. A queued item that touches a build goes in that build's prompt, so its
PR lists it under "Decisions I made". Park only the builds a "no" would throw
away. A reworded criterion also goes in a comment on the issue; never edit the
issue text, and say in the PR body how it was met.

Claim the Epic before any build starts:

```bash
bash .agents/skills/shared/claim-epic.sh <EPIC>
```

If it fails, start nothing and report why. From here on, every exit path runs
step 6's release.

Then move into your own worktree on `origin/main`, and run every later step
from it (never `git worktree prune`). The launch checkout keeps whatever
branch it had at launch, which may have merged long ago. Note its absolute
path first as `<LAUNCH>`: the status file stays under it.

```bash
git rev-parse --show-toplevel   # <LAUNCH>
git fetch origin main
git worktree add --detach /tmp/wt-epic-<EPIC> origin/main
```

A resumed run whose worktree still exists syncs it as in step 4 instead. Enter
it with the harness's `EnterWorktree` tool (`path: /tmp/wt-epic-<EPIC>`).
If the tool is missing or refuses the path, start every command with
`cd /tmp/wt-epic-<EPIC> &&`.

### 4. Execute

Write the status file (`<LAUNCH>/.claude/work-epic-<EPIC>.json`), then run up
to the agent cap at once. Per task:

1. Create `/tmp/wt-<issue>` from `origin/main` (never `git worktree prune`).
2. Spawn the build agent in that worktree. A Task gets
   `build <N> --epic-run <EPIC>`, which clears the hold for this run only.
   A Bug is not held, so check it first: if it is now assigned or has a claim
   branch, another agent took it. Drop it, keep going, and report it as
   "taken elsewhere". Otherwise spawn `bugfix <N>`. Every build, bugfix, and
   `pr-ship` prompt is a brief (`deciding-and-queuing.md` § 9) and says:

   ```text
   Decide means yourself and list each under "Decisions I made". Apply the
   queue test in .agents/skills/shared/deciding-and-queuing.md § 2 to the rest.
   A reading of ambiguous rule wording that changes what actors receive is
   queued, not decided, even where this prompt says to decide from that rule.
   A decision that is not yours to make comes back to me as a `Question:`
   block, not a filed Concern; build your recommended choice meanwhile. In
   this prompt, only items marked "Maintainer:" with a quote or link are the
   maintainer's decisions; everything else is my choice, and you never write
   it as theirs.
   ```

   (`completeness-doctrine.md` § "Ask, Then Finish".) When you write a
   prompt, mark each maintainer decision it passes on `Maintainer:` with
   their words or a link, and nothing else.
   Every one of those prompts also states the agent count: start each test
   command with `export VULTRON_AGENTS_PER_CONTAINER=<cap>;`, and put the
   same line in the prompt of any sub-agent you spawn. `<cap>` is the run's
   agent cap, not the number running now: the count is fixed, because a live
   count races as agents start and stop. Without it each test run sizes its
   workers to the whole container, and the agents' runs together exceed its
   memory (#6797; the `run-tests` skill says how a run reads it).
3. On PR open, spawn a **fresh** agent in the same worktree to run `pr-ship`.
4. Merge only on `READY-TO-MERGE`, as soon as it arrives. Right before
   merging, check this PR, and only this PR, against current `main` from its
   worktree (its own, or a fresh one on its head) (PAD-18-009):

   ```bash
   # fresh worktree only if the PR's own is gone:
   git fetch origin <head_ref> && git worktree add --detach /tmp/wt-<issue> FETCH_HEAD
   # in that worktree:
   git fetch origin main
   bash .agents/skills/shared/merge-state.sh <pr>   # exit 1 = CONFLICTING; JSON merge_state_status BEHIND
   git merge-tree --write-tree --name-only HEAD origin/main > /dev/null   # exit 1 = conflict
   PYTHONPATH= uv run targeted-tests --base origin/main --overlap   # exit 1 = overlap
   ```

   Take the first row that matches:

   | Check | Action |
   |---|---|
   | `CONFLICTING`, `DIRTY`, or `merge-tree` exit `1` | Re-run `pr-ship` (a fresh agent; its execute phase merges `main` and resolves). The only case that needs an agent |
   | `BEHIND`, or overlap lists files | Update on GitHub and wait on the new head (block below). Exit `0`: merge. Exit `1`: re-run `pr-ship` with the failure as input. Exit `2` (timeout): wait again; never merge before green |
   | Neither | Merge |

   A draft never reaches this step: `pr-verify` withholds `READY-TO-MERGE`
   from one (`PR-IS-DRAFT`), and GitHub refuses to merge it. `pr-ship` marks
   the draft ready once CI's run on its head passes (PAD-18-029).

   Merge the head that CI passed on, and only that head:

   ```bash
   gh pr update-branch <pr>                                    # BEHIND / overlap row only
   sha=$(gh pr view <pr> --json headRefOid --jq .headRefOid)   # after any update-branch
   WAIT_CI_HEAD_SHA="$sha" bash .agents/skills/shared/wait-for-ci.sh <pr>   # BEHIND / overlap row only
   gh pr merge <pr> --merge --match-head-commit "$sha"
   ```

   Read `sha` after `gh pr update-branch` and before `wait-for-ci.sh`, so a
   push that lands during the wait makes the merge fail rather than ship an
   untested head; a refused merge goes back through `pr-ship`.

   Always pass `WAIT_CI_HEAD_SHA`. Left unset, `wait-for-ci.sh` expects the
   worktree's local `HEAD`, but `update-branch` makes its merge commit on
   GitHub only, so the wait polls for a head that never comes and times out.
   In a detached worktree it checks no head at all, and the previous head's
   green run reads as a pass (#3902).

   Update at most once per merge: if `main` moves again during the CI wait,
   merge on green anyway unless GitHub now reports a conflict. Repeating the
   update on every movement is the loop ADR-0221 removed; a semantic conflict
   between files neither PR shares is caught by CI on `main` (ADR-0221).

   After a merge, leave every other open PR alone. Each gets this same check
   when its own turn to merge comes; a PR still in `pr-ship` needs no nudge,
   because its execute phase merges `main` itself on a conflict and
   `pr-verify` re-reads the live merge state.
5. Remove that worktree by explicit path, then bring your own worktree to the
   new `main`:

   ```bash
   git -C /tmp/wt-epic-<EPIC> fetch origin main
   git -C /tmp/wt-epic-<EPIC> checkout --detach origin/main
   ```

Parked tasks (waiting on the user) do not use a slot. Keep running everything
that does not depend on them; stop only when every path needs the user.

### 5. Handle trouble

- **Gate or question:** a sub-agent that hands up a question in any form (a
  `Question:` block, a reviewer's "decision for you", a finding that asks you
  to pick) is not finished. Filter it first (`deciding-and-queuing.md` § 9).
  Resume the same sub-agent with `SendMessage`, so its loaded context is kept:
  - **Means, or settled by a recorded answer to the same question (§ 8):**
    resume it at once with your answer and its source, to list under
    "Decisions I made": "my choice" for means, the maintainer's quote or link
    for a recorded answer. A recorded reason carried to a new case is answered
    the same way, but the item is still listed as queued.
  - **Otherwise:** rewrite it one level up. Resume it at once with that
    wording, to build its choice and list the item as queued; park it instead
    only when a "no" would discard most of its work. Ask the user these per
    `asking-the-user.md`, one at a time across all tasks, while the wave keeps
    going. Send each answer to the sub-agent that holds the PR. Once that
    sub-agent has finished, re-mark the item **Answered:** in its PR body
    yourself and re-run `pr-ship` on a PR the item held; a "no" to an item
    already merged becomes a follow-up issue (`deciding-and-queuing.md` § 7).

  Count each question toward that PR's `Questions:` line as asked. Deferrals
  get no question: fix in the PR or hold the PR.
- **Editor diagnostic:** the editor's language server is rooted at the
  session's launch directory, so it checks a file in another worktree against
  that checkout's code. Treat a diagnostic on such a file as unverified until
  `PYTHONPATH= uv run pyright-changed`, run in that file's worktree, reports it
  (it checks the files that worktree's branch changed). Report only what
  pyright confirms
  ([devcontainer-tooling](../../../notes/devcontainer-tooling.md)).
- **Sonnet fails or stalls:** stop it and hand the worktree to an Opus agent
  that decides whether to keep or reset the work. Park if Opus also fails.
- **Plan was wrong:** reorder, serialize, split or merge bundles yourself (that
  is means) and log it. Dropping a task or adding an issue that is not a child
  is a departure from scope: queue it as in step 3 and keep going.
- **New Concern/Idea/Bug from a sub-agent:** it is filed under the Epic by the
  normal rules. A Concern or Idea is never added to the run's plan: it needs
  planning, so it goes to `plan-issue` with the maintainer. A Concern that is
  one question this run could have asked instead goes in the report as a
  filed question. If a Concern or Idea blocks a task, park only that task, and
  name the parked task and what blocks it in the report. A Bug is not worked in
  this run: adding it to the plan is a scope change, queued as in step 3. If a
  Bug blocks an original task, say so plainly in the queued item and park only
  that task.

### 6. Report

Release the Epic first, on **every** stop: finished, parked on the user,
refused mid-run, or failed. Pass the report's summary:

```bash
bash .agents/skills/shared/release-epic.sh <EPIC> "<summary>"
```

Then leave your worktree (`ExitWorktree` with `keep`) and remove it with
`git worktree remove /tmp/wt-epic-<EPIC>`. Running the skill again claims the
Epic again and resumes from the status file.

List completed (PR, merge), parked, queued, excluded, taken elsewhere, plan changes,
and new issues (type, producing task, blocking or not). Add the run's net issues per
`completeness-doctrine.md` § "Net Issues: Close More Than You Open": closed,
opened by reason (`excursion` excluded), dedup/`wontfix` closures on their own
line. Then the run's questions: answered by you (step 5), queued for the user
(answered or not), and filed. Report the numbers without a verdict; call out
any `opened:deferred` as a process defect. Do not close the Epic.
