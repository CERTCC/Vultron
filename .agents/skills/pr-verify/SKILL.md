---
name: pr-verify
description: >
  Verification phase of the PR review pipeline. Reads .claude/pr-{number}-execute.json,
  re-checks mergeability as a hard gate, spot-checks each claimed fix against HEAD
  (not just the commit diff), validates CI and test suite, and posts a per-finding
  verdict comment on the PR. Cleans up both artifact files as its final step. Makes
  NO code changes. Use after /pr-execute, or as the third step of /pr-ship.
---

# Skill: PR Verify

## Purpose

Verify closes the loop. It checks what execute *claimed* to do against what
actually exists at HEAD, posts a verdict, and cleans up the session artifacts.
It does not fix anything — if gaps are found, they are flagged for the user to
re-run `/pr-execute` or fix manually.

Verify is also the **last and authoritative mergeability check**. Because it runs
after every mutation in the pipeline, its merge-state reading is the only one
that can be trusted at verdict time. `READY-TO-MERGE` is impossible without a
live `MERGEABLE` result — a PR that cannot merge is never ready to merge,
regardless of how many findings were confirmed.

## Quick Start

```bash
# Verify the current branch's open PR
/pr-verify

# Verify a specific PR
/pr-verify 1234
```

## Prerequisites

`.claude/pr-{number}-execute.json` must exist. If absent, stop immediately:

```text
❌ No execute artifact found for PR #N.
Run /pr-execute first (or /pr-ship to run the full pipeline).
```

Also requires `.claude/pr-{number}-triage.json` for finding descriptions. If
the triage artifact is missing but the execute artifact exists, proceed using
only the execute artifact data — but note the missing triage artifact in the
comment.

## Workflow

### Phase 1 — Load Artifacts

1. Detect PR number (current branch or explicit argument).
2. Check `.claude/pr-{number}-execute.json` against its schema,
   `pr-execute/REFERENCE.md` § "Execute Artifact Schema". This skill reads the
   artifact by that section and does not restate it:

   ```bash
   PYTHONPATH= uv run execute-artifact check .claude/pr-<number>-execute.json
   ```

   On exit `1`, flag `MALFORMED-EXECUTE` and quote the fields the check
   names. The artifact cannot be read, so do not read any value from it.
   Skip every step that reads it: steps 4 and 5 below, Phase 3b steps 2 and
   3, Phases 4–5, and Phase 6 steps 1 and 4. Run Phase 2 with
   `--check-markers`, the strict choice. Run Phase 3 without
   `--integration`, and say in the comment that whether integration tests
   were owed is unknown: with the flag, a green PR that ran no integration
   workflow reads as failing. In the comment, the check's error list takes
   the place of the per-finding table. The overall verdict is `GAPS-FOUND`.
   The remedy is a re-run of `/pr-execute`, which writes a new artifact. Do
   not re-derive what the artifact should have said: execute owns that
   record.

   Exit `2` means the file cannot be read: stop as for an absent artifact
   (§ "Prerequisites").
3. Read `.claude/pr-{number}-triage.json` if present.
4. **Integrity check**: verify `len(execute.results) == len(triage.findings)`.
   If counts diverge, flag `INCOMPLETE-EXECUTE` and **continue to Phase 2**
   (merge state and CI must still be checked). After Phase 3, skip Phases 4–5
   and go directly to Phase 6 with an overall verdict of `GAPS-FOUND`.
5. **Merge-state block check**: flag `UNSYNCED-EXECUTE` if
   `merge_state.conflict_free` is not `true`, or if
   `merge_state.merge_required` is `true` with a null
   `sync_commit_ref` (PAD-18-004 called for a merge that never happened).
   A valid artifact always carries the block (step 2), so the flag is about
   what execute recorded, never about a missing block.
   `merge_reason: "deferred"` with `merge_required: false` and a null
   `sync_commit_ref` is **not** that: execute found an overlap and, by design,
   left it to the merger's `gh pr update-branch` (PAD-18-019, ADR-0221). Do not
   flag it.
   Continue to Phase 2 — the live check there is what decides the verdict —
   but this flag alone blocks `READY-TO-MERGE`, because it means execute never
   established the branch was conflict-free.

   This check reads the artifact and nothing else. **Do not compare the branch
   to the base tip** (`git merge-base --is-ancestor`, `rev-list` counts, or
   similar): a branch behind its base that does not conflict is
   conflict-free, overlapping files or not, and execute was right not to
   merge (PAD-18-005). Whether being behind blocks the merge is GitHub's call,
   read in Phase 2 as `BEHIND`, which execute clears with
   `gh pr update-branch`.

### Phase 2 — Merge State Gate

This is a hard gate and runs before the per-finding spot checks: a conflicted PR
cannot be ready to merge no matter what those checks find.

1. Re-check merge state live — never reuse the value from either artifact.
   Add `--check-markers` when `execute.merge_state.conflicts_resolved` is
   non-empty: a resolved-then-recommitted marker passes CI lint on some file
   types and would otherwise ship.

   ```bash
   bash .agents/skills/shared/verify-merge-gate.sh <number> [--check-markers]
   ```

   The script runs `merge-state.sh` once and applies the flag table in its
   header. `CONFLICTING`, `DIRTY` or a surviving `<<<<<<<`/`>>>>>>>` marker
   raises `MERGE-CONFLICT`, even if `mergeable` says `MERGEABLE`. `UNKNOWN`
   raises `MERGE-STATE-UNKNOWN`, `BEHIND` raises `BRANCH-BEHIND`, and
   `is_draft: true` raises `PR-IS-DRAFT` — the field, not the status, because
   GitHub reports a draft whose checks all pass as `CLEAN` and sets
   `mergeStateStatus: DRAFT` only when the draft state is itself the block.
   `BLOCKED` splits on the head commit's newest `CI gate`
   run, reported as `ci_gate=`: green leaves it a note, as it always was, and
   anything else raises `CI-GATE-NOT-GREEN`. A PR onto a base the ruleset does
   not target reports `not-required` and stays a note. It prints one `verdict=`
   line, one `flag=` line per flag, and the supporting fields.

2. Act on the verdict:

   | `verdict=` | Flags | Effect on overall verdict |
   |---|---|---|
   | `conflicts-found` | `MERGE-CONFLICT` | Forces `CONFLICTS-FOUND` |
   | `pending-merge-check` | `MERGE-STATE-UNKNOWN` | Forces `PENDING-MERGE-CHECK` |
   | `blocks-ready` | `BRANCH-BEHIND`, `PR-IS-DRAFT`, `CI-GATE-NOT-GREEN` | Blocks `READY-TO-MERGE` |
   | `clear` | none | No block from this phase |

   - `CI-GATE-NOT-GREEN` — ruleset `main-3 Require CI gate` requires the
     `CI gate` check on `main` and lists no bypass actor, so a gate that is
     red, pending or absent refuses the merge for every account, the admin
     role included (#5945). Read `ci_gate=`: `FAILURE` means open the gate's
     log, which names each red check; `CANCELLED` or `TIMED_OUT`
     means re-run the `CI gate` job itself, as any re-run of another check also
     requires; `absent` means no gate run reached the head commit at all; and
     `unknown` means the rollup could not be read, which blocks rather than
     clears because a merge gate never passes on missing evidence. A green gate
     beside a red sibling check is not this flag's business — the gate judges
     the siblings.

     A conclusion is reported as GitHub gave it, so that list is not closed:
     any other value (`STARTUP_FAILURE` from a broken `ci-gate.yml`,
     `ACTION_REQUIRED`, `NEUTRAL`, `SKIPPED`, `STALE`) blocks the same way and
     is read the same way — open the gate run and say what it concluded. Only
     `SUCCESS` and `not-required` clear.

     `PENDING` means a run on the head commit is unfinished, which makes
     Phase 2's reading **stale by construction**: Phase 3 is about to wait for
     exactly that run. So on `ci_gate=PENDING`, finish Phase 3 and then take
     the reading again, and apply the second one — the flag is judged on the
     gate's state at verdict time, not on a reading from before the wait. A
     second `PENDING` (Phase 3 answered `ci-pending` too) keeps the flag and
     the verdict is `PENDING-CI`; a gate that went green drops it, and one that
     went red keeps it. Without the re-read a PR that merely started its CI
     late would be reported `GAPS-FOUND` after Phase 3 waited it green, because
     row 4 no longer matches and the stale flag disqualifies row 5.

   - `ci_gate=not-required` — `main-3` targets `refs/heads/main` only, so a PR
     onto another base is blocked by some other rule. Report it as the note it
     is; do not send anyone to a gate nothing requires on that base.
   - `BRANCH-BEHIND` — GitHub reports `BEHIND` only when a ruleset requires
     up-to-date branches, which this repository does not set (ADR-0221).
     `pr-execute` updates the branch on GitHub when it sees `BEHIND`
     (PAD-18-014), so a live `BEHIND` here means the base moved again after
     execute's last check: re-run `/pr-execute`, which clears it.
   - `PR-IS-DRAFT` — report the `needs_rebase=` line: whether the
     `needs-rebase` label is still attached. `unknown` means the labels could
     not be read: say so, never report it as absent. Every implementation PR
     opens as a draft (PAD-18-028), so a draft here means the transition that
     was owed did not happen: `pr-execute`'s CI-green step marks it ready once
     CI's run on the head passes (PAD-18-029). Name that step as the remedy —
     with `needs_rebase=true`, the sync has to land first.
   - `note=blocked` — note it in the comment (missing required review, etc.).
     It does *not* block the verdict: it is a repo policy state a human
     resolves, not a defect in the PR.

3. On `MERGE-CONFLICT`, list the `conflict=` lines (the trial merge's
   `CONFLICT` messages) and any `marker=` hits as evidence. On
   `conflict_evidence=unavailable`, state that no evidence could be gathered;
   the conflict verdict stands. Verify does not resolve them. Report and stop
   after posting the comment.

### Phase 3 — CI and Test Suite Check

1. Wait for and read CI. Add `--integration` when
   `execute.integration_tests_run == true`. The integration-bearing check must
   then be green, not just the unit tests.

   ```bash
   bash .agents/skills/shared/verify-ci-gate.sh <number> [--integration]
   ```

   The script waits with `wait-for-ci.sh` and applies the rule table in its
   header. It prints one `verdict=` line, one `failing_check=` line per failed
   check, and, with `--integration`, the integration check's bucket.

   | `verdict=` | Action |
   |---|---|
   | `ci-green` | Proceed with CI green |
   | `ci-failing` | Mark all findings `UNVERIFIED-CI-FAILING`; set verdict to `GAPS-FOUND`. The code changes may be correct, but CI must be green before the PR is ready |
   | `ci-pending` | Note it; proceed with spot-checks; set overall verdict to `PENDING-CI` |

2. **Never merge on red.** This gate has no override: a check that failed stays
   failed whether it is labelled "pre-existing", "unrelated" or "flaky", and
   `skipped` findings do not clear it (`completeness-doctrine.md` § "Never Merge
   on Red"). A check that is red on `main` too is fixed by the single fix PR
   for `main`; this PR waits for it to land, then re-runs CI, which tests the
   PR merged into the fixed base (no rebase, PAD-11-006). The only exception is one
   re-run of a check already tracked by an open `flaky-test` issue holding a
   reproduction: name that issue in the verdict comment, and expect the `CI gate`
   job to have been re-run after it, since the gate judges once per pull-request
   event (`notes/ci-workflow-authoring.md`). A pass on re-run with no
   such issue is not evidence — the verdict stays `GAPS-FOUND`.

   A `ci-pending` verdict is a fallback for a genuine race condition (CI
   re-triggered after execute finished, or unusually slow CI). Under normal
   operation execute already waited for CI, so this path should be rare.

### Phase 3b — Docs Line Freshness

For implementation and bug-fix PRs (scope in
`.agents/skills/shared/pr-body-guide.md` § "Implementation PR rules"), check
that the PR body's `Docs:` line is
not stale relative to execute's fix commits (PD-03-013):

1. Read the live PR body (`gh pr view <number> --json body`). A missing `Docs:`
   line or `Docs: pending check-docs-sync` → flag `STALE-DOCS-LINE`.
2. Read `execute.docs_refresh`. A valid artifact always carries it (Phase 1
   step 2). Steps 3 and 4 compare its contents to the PR.
3. List execute's fix commits: the non-merge commits on the branch's own
   line after the commit triage judged
   (`git log --no-merges --first-parent <triage.pr_metadata.head_sha>..HEAD`),
   excluding every SHA in `docs_refresh.docs_commit_refs`. With no
   `head_sha` (an older triage artifact), use
   `git log --no-merges --first-parent origin/<base_ref>..HEAD`; the extra
   author commits are then answered by the Q1 fallback below. Base-sync
   merge commits carry the base's changes, not the PR's, so neither they nor
   the base commits they bring in are checked: `--first-parent` keeps the
   base's commits out of the list, which a plain range would include. Every
   listed commit must appear in `docs_refresh.fix_commits_checked`, and the
   live `Docs:` line must equal `docs_refresh.docs_line`. Otherwise answer
   `check-docs-sync` Q1 for the unchecked commits yourself: if any of them
   changes behavior a `docs/` page describes and that page is neither listed
   on the line nor updated in the diff → flag `STALE-DOCS-LINE`.
4. Every page named on an `updated` line must be changed in the PR diff; one
   that is not → flag `STALE-DOCS-LINE`.

`STALE-DOCS-LINE` blocks `READY-TO-MERGE`. Verify does not fix it — re-run
`/pr-execute`.

### Phase 3c — Spec Amendment Section

```bash
bash .agents/skills/shared/spec-amendments.sh origin/<base_ref>
```

Exit `1` lists requirements whose `statement:` or `priority:` the PR changed or
removed. The live PR body must then carry a `## Spec amended` section naming each
listed ID (`.agents/skills/shared/pr-body-guide.md` § "Spec amended"). A missing
section, a listed ID the section omits, a leftover `<TODO>` in it, or a change
that obliges something different with no recorded user approval → flag
`MISSING-SPEC-AMENDED`, which
blocks `READY-TO-MERGE`. Exit `0` needs nothing.

### Phase 4 — Spot-Verify FAIL Findings

For each finding with `severity: FAIL` and `outcome: fixed`:

A `fix_kind: "pr-body"` result has no commit to check. It is `CONFIRMED`
when Phase 3b read a final-form `Docs:` line and flagged no
`STALE-DOCS-LINE`, and `UNRESOLVED` otherwise. Steps 1–3 apply to every
other fix.

1. Confirm `commit_ref` exists on the PR branch:
   `git log --oneline <commit_ref>` must not error.
2. **Check the file at HEAD** (not just the commit diff) — verify the corrected
   state is present in the current working tree. A fix that was applied and
   then reverted shows a clean diff at the commit ref but a broken HEAD.
   - If `file` and `line` are recorded in the triage finding: read the file at
     that location and confirm the fix is present.
   - If no file/line: diff the relevant section against the commit ref to
     confirm the change persists.
3. Assign verdict:
   - `CONFIRMED` — fix present at HEAD, commit ref valid
   - `UNRESOLVED` — commit ref exists but HEAD does not show the fix
   - `MISSING-COMMIT` — commit ref not found on branch

### Phase 5 — Spot-Verify IMPROVE Findings

Lighter check:

1. Confirm `commit_ref` exists on the branch (a `fix_kind: "pr-body"`
   result is judged against the live body as in Phase 4).
2. Check the file at HEAD for the improvement (same HEAD-check as Phase 4).
3. Assign `CONFIRMED` or `UNRESOLVED`.

For findings with `outcome: deferred-ask`, `halted`, or `skipped`: assign
`NOTED`. No code check is needed. When the result has an `issue_number`,
confirm the issue is real: `gh issue view <issue_number> --json number,state`
must return an open issue. A `deferred-ask` always has one. A `deferred-ask`
with a `commit_ref` is a partial fix: also confirm that commit is on the
branch, as in Phase 4 step 1. A commit that is not there makes the finding
`MISSING-COMMIT`, not `NOTED`, and for a FAIL finding that blocks (Phase 6,
row 2).

### Phase 6 — Render Verdict and Post Comment

1. Build the per-finding verdict table.
2. Determine the overall verdict. Evaluate the blocking conditions **in this
   order** and take the first that matches:

   | # | Condition | Verdict |
   |---|---|---|
   | 1 | `MERGE-CONFLICT` flagged | `CONFLICTS-FOUND` |
   | 2 | Any FAIL `UNRESOLVED`/`MISSING-COMMIT`, or `MALFORMED-EXECUTE`, `INCOMPLETE-EXECUTE`, `UNVERIFIED-CI-FAILING`, `STALE-DOCS-LINE`, or `MISSING-SPEC-AMENDED` | `GAPS-FOUND` |
   | 3 | `MERGE-STATE-UNKNOWN` flagged | `PENDING-MERGE-CHECK` |
   | 4 | CI still pending | `PENDING-CI` |
   | 5 | All FAIL findings `CONFIRMED`, CI green, `mergeable == MERGEABLE`, and no `MALFORMED-EXECUTE` / `INCOMPLETE-EXECUTE` / `UNVERIFIED-CI-FAILING` / `STALE-DOCS-LINE` / `MISSING-SPEC-AMENDED` / `UNSYNCED-EXECUTE` / `BRANCH-BEHIND` / `CI-GATE-NOT-GREEN` / `PR-IS-DRAFT` flag | `READY-TO-MERGE` |
   | 6 | Otherwise | `GAPS-FOUND` (name the flag that blocked it) |

   `READY-TO-MERGE` requires a live `MERGEABLE`. There is no path to it via
   confirmed findings alone — row 5 is the only rule that emits it, and it is
   reachable only when every merge-state flag is clear.

3. Always print the merge-state line in the comment, including on the happy path.
   A verdict that does not state its merge state is the bug this gate exists to
   prevent.
4. If `deferred-ask` or `halted` items exist: list them explicitly for user decision (a
   `halted` item, an unresolved inversion, an unfinished item or a queued item
   that holds the PR (`shared/deciding-and-queuing.md` § 7), means the PR is
   blocked, not mergeable).
5. Write the verdict to a file and post it with the pipeline's posting
   script, as triage and execute do:

   ```bash
   bash .agents/skills/shared/post-pr-comment.sh <number> <verdict-file>
   ```

See [REFERENCE.md](REFERENCE.md) § "Verify Comment Format" for the template.

### Phase 7 — Cleanup

Only runs if overall verdict is `READY-TO-MERGE`.

Do **not** clean up on `PENDING-CI`, `CONFLICTS-FOUND`, or `PENDING-MERGE-CHECK`
— all three may need a follow-up pass, which needs the artifacts.

1. Delete `.claude/pr-{number}-triage.json`
2. Delete `.claude/pr-{number}-execute.json`, and the pre-push artifact if
   present, at the path
   `bash .agents/skills/pr-triage/prepush-delta.sh --path <head_ref>` prints
   for the PR's `pr_metadata.head_ref`
3. Delete the build context file if present, at the path
   `PYTHONPATH= uv run build-context path --branch <head_ref>` prints. It is
   the only use verify makes of it: verify loads no task context
   (`.agents/skills/shared/build-context.md`).
4. Print:

   ```text
   Artifacts cleaned up.
   PR #N is READY-TO-MERGE.
   ```

If verdict is `PENDING-CI`, `GAPS-FOUND`, `CONFLICTS-FOUND`, or
`PENDING-MERGE-CHECK`: do NOT delete artifacts. The user or a retry of
`/pr-verify` or `/pr-execute` will need them.

## This Skill Does Not Fix

If `UNRESOLVED` or `MISSING-COMMIT` findings appear, verify posts the gap and
stops. The user re-runs `/pr-execute` or fixes manually. Verify never mutates
files, never commits, never creates issues.

This includes merge conflicts. Verify **detects** conflicts; `pr-execute` Phase 5
**resolves** them. Verify must not run `sync-with-main.sh`, `git merge`, or any
other mutation — its job is to be the honest reporter that the pipeline's earlier
phases cannot be, because they run before the last thing that can change.
