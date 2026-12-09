---
name: pr-execute
description: >
  Execution phase of the PR review pipeline. Reads .claude/pr-{number}-triage.json,
  applies all FAIL/IMPROVE fixes inline, remediates CI failures, syncs the branch
  with its base and resolves merge conflicts, files GitHub issues for out-of-scope
  findings, resolves review thread comments, and writes
  .claude/pr-{number}-execute.json. Use after /pr-triage, or as the second step
  of /pr-ship.
---

# Skill: PR Execute

## Purpose

Execute consumes the closed finding list from `pr-triage` and processes it in
one batch pass. No new discovery happens here. The finding set is fixed at the
start; execute either resolves each item or records why it was skipped.

Execute's exit criterion is **CI green**: it does not hand off to pr-verify until
the branch is conflict-free against its base, the local gate passes, and all CI
checks have completed successfully (or the cap of four counted iterations is
reached; CI's first run on a draft is not counted, PAD-18-030).

After a PR's first push, CI is the full-suite authority (ADR-0221). Execute
therefore merges the base only when the PR conflicts with it (PAD-18-004,
ADR-0221), gates a conflict merge with the tests for the conflicted files,
and gates each fix push with the linters plus the targeted test set for the
branch diff, not the full suite (PAD-18-002). A PR GitHub reports `BEHIND` is
refreshed on GitHub with `gh pr update-branch`, which needs no local run
(PAD-18-014). A PR that merely shares files with the base is left alone:
whoever merges it refreshes it the same way first (PAD-18-019).

**One exception to "no new discovery"**: the CI loop (Phase 5) re-reads CI state
and merge state from live sources rather than trusting triage's snapshots. CI
failures and conflicts are moving targets — execute's own fixes can create them,
and other PRs can land on the base branch mid-run.

## Quick Start

```bash
# Execute against the current branch's open PR
/pr-execute

# Execute against a specific PR number
/pr-execute 1234
```

## Prerequisites

`.claude/pr-{number}-triage.json` must exist. If absent, stop immediately:

```text
❌ No triage artifact found for PR #N.
Run /pr-triage first (or /pr-ship to run the full pipeline).
```

## Workflow

### Phase 1 — Load Triage Artifact

1. Detect PR number (current branch or explicit argument).
2. Read `.claude/pr-{number}-triage.json`.
3. Validate `schema_version == "1.0"`. If mismatch, stop and report.
4. Extract `pr_metadata.domains` and load the same domain context that triage
   used. Run `PYTHONPATH= uv run build-context check` first
   (`.agents/skills/shared/build-context.md` § "Reading it"). On exit 0, load
   what the file lists, then invoke `deepen-context` only for the domains that
   no `hint=` line covers. On any other exit, invoke `deepen-context` with all
   of them, as with no file.
5. Note `pr_metadata.needs_integration_tests`. It is informational: Phase 5's
   gate does not read it: `targeted-tests` gates those paths by their
   importers, integration-marked ones included, and CI runs the rest
   (PAD-18-012, ADR-0221).
6. Note `pr_metadata.base_ref` — Phase 5 syncs against this branch, not
   necessarily `main`.

### Phase 2 — Apply fix-now Fixes

For each finding where `decision_outcome` is `fix-now` and `severity` is `FAIL`
or `IMPROVE`:

> Note: findings with `severity: NEW-ISSUE` are handled exclusively in Phase 3,
> regardless of their `decision_outcome`. Do not process them here. Phase 9
> docs-currency findings are handled in Phase 3b.

1. Apply the fix (edit files as needed).
2. Do not commit yet — batch all fixes, then commit once at the end of this phase.
3. After all fixes are applied: `uv run ruff format` then commit:

   ```text
   fix(pr-execute): address <N> findings from triage

   <bullet per finding: phase-name — short description>
   ```

4. Record `commit_ref` (short SHA) for each finding addressed in this commit.

**Do not push yet.** All pushes happen inside the CI loop (Phase 5) so that
every push includes any merge the base called for and passes the local gate
first.

### Phase 3 — Handle NEW-ISSUE Findings

For each finding with `severity: NEW-ISSUE`. **Filing a record is not the same
as deferring the work** — the default is to fix now and let the PR close the
issue. See `.claude/skills/shared/completeness-doctrine.md` § "Filing Is Not
Deferring" and "The Two Gates".

**`fix-now-file`** (an "also" excursion you fix now):

1. File a GitHub issue via `create-issue` capturing the finding, with reason
   `opened-as excursion`. Tell it this PR also closes the issue, and suggest
   the worked issue's Epic as parent: PAD-02-041 exempts it from the Focus
   and Now drop. It picks the theme, routes the issue to a same-theme Epic,
   and adds it to Project #24.
2. **Fix it in this PR** (fold into the Phase 2 batch). Add `- Closes #N` to the
   PR body and a one-line "why" in the Changes section (see `pr-body-guide.md`).
3. Record `outcome: fixed` with the `issue_number`.

**`defer-ask`** (Gate 1 — second-order work genuinely too big to finish now):

1. File a GitHub issue via `create-issue` with reason `opened-as deferred`.
2. Post the deferral-ask (see "User Prompts: The Two Gates and a Decision"
   below): describe the remainder in plain language with a **measured
   remainder** (what you did, what concretely remains, the ratio) — not an
   attempt count.
3. **On explicit approval**: record `outcome: deferred-ask` with `issue_number`
   and leave the work for the filed issue.
4. **On silence or no approval**: DEFER is unavailable. Fix it now (fold into
   the Phase 2 batch), `- Closes #N`, and record `outcome: fixed`. If it cannot
   be finished, hold the PR: record `outcome: halted`, mark the PR draft/blocked
   with the unfinished item stated, and stop work on it (§ "A halted run").
   Never leave the work on the filed issue and let the PR proceed. Silence is
   never consent to defer.

Only *second-order* findings are eligible for `defer-ask`. A first-order
finding is never deferred — fix it. The one exception is a missing test or
check the task needs (`completeness-doctrine.md` § "Depth").

**`inversion-halt`** (Gate 2 — the work inverts an issue/spec/ADR premise):

1. Do **not** file the inversion autonomously.
2. Rewrite the premise where it is written (spec, note or ADR) so it states its
   purpose and the case fits, and build on the rewrite
   (`shared/deciding-and-queuing.md` § 4). When a "no" would throw away most of
   that work, stop the finding instead of building it (§ 6 there).
3. Post the inversion-ask (see below): explain the overturned premise in plain
   language and ask whether it is real and what to file.
4. **On response**: act as directed (file and/or fix per the human's call).
5. **Until answered, on silence too**: record `outcome: halted` and keep the
   PR in draft; the rewrite changes shared text, so it holds the PR (§ 7
   there). The run still writes its artifact (§ "A halted run").

**Pre-existing findings are not exempt (BW-07-009, BW-07-010).** A finding in a
file this PR did not touch still gets an issue here, before the session ends — `Bug`,
`Task`, or `Concern` by the rule in `shared/issue-creation-requirements.md`
§ "Determining the right values". There is no advisory tier: posting it only as an
`[ADVISORY]` PR comment, or describing it in a `plan/incoming/learnings/`
file, does not count as tracking it — neither can be assigned, scheduled, or
closed. Nor does citing the PR that surfaced it: a merged PR number is not a
tracking reference. In the 2026-09-02 audit, nearly every finding parked this way
was eventually re-found and filed by a later session — the deferral bought
nothing but the rediscovery cost, and four findings fell through entirely.

### Phase 3b — Refresh the `Docs:` Line

Execute's fix commits can change behavior that `docs/` describes, which makes
the PR body's `Docs:` line stale (PD-03-007, PD-03-013). After Phases 2–3 and
before the CI loop:

1. Diff the fix commits this run made, and answer `check-docs-sync` Q1 and
   Q2 against that diff: which `docs/` pages describe what those commits
   changed. If triage flagged the `Docs:` line as missing or placeholder,
   answer them against the whole PR diff (`git diff origin/<base_ref>...HEAD`)
   instead — the author never recorded a determination. Phase 9
   docs-currency findings from triage already name their pages; this phase
   owns them, and Phase 2 skips them.
2. For each affected page, apply the update the way `check-docs-sync` Step 3
   does (`lint-docs` gate, then `build-docs`), and commit it as
   `docs: sync docs/ for PR #<number>`.
3. Rewrite the PR body's `Docs:` line so it lists every page the PR now
   updates, in the forms of `.agents/skills/shared/pr-body-guide.md`
   § "Implementation PR rules", then `gh pr edit <number> --body-file <file>`.
   Keep any `; deferred to #N` or `; no maintainer docs impact — <reason>`
   clause the line carries: on a tooling PR with no maintainer doc,
   `pr-body-lint` fails a line that loses it (PRB-12, PD-03-014).
   When the fix commits touch no described behavior, leave the line as written
   unless triage flagged it.
4. Record the result in the artifact's `docs_refresh` block (see
   [REFERENCE.md](REFERENCE.md) § "Execute Artifact Schema").
5. Add a `results` entry for every Phase 9 docs-currency finding this phase
   owns, so `results` still covers every triage finding. A page update gets
   `outcome: fixed` with the docs commit as `commit_ref`. A fix that only
   rewrote the `Docs:` line (for example a placeholder replaced by
   `Docs: no docs impact — …`) has no commit: record `commit_ref: null` and
   `fix_kind: "pr-body"`, and `pr-verify` checks it against the live body.

Phase 5's CI-fix commits land after this phase. Before Phase 6 writes the
artifact, repeat steps 1–3 for any CI-fix commit, add it to
`docs_refresh.fix_commits_checked`, and append any further docs commit to
`docs_refresh.docs_commit_refs`.

### Phase 4 — Resolve Review Thread Comments

For each unresolved review comment on the PR (fetched via
`gh api repos/CERTCC/Vultron/pulls/<number>/comments`):

Match each comment to the finding(s) it corresponds to. Then per
[REFERENCE.md](REFERENCE.md) § "Comment Resolution":

- ✅ Fully addressed → resolve with commit reference
- ⚠️ Partially addressed → reply explaining why; leave for reviewer to close
- ❌ Cannot address → reply explaining why; reference any filed issue

Do not mark a comment resolved unless the code actually addresses it.

### Phase 5 — CI Loop

This phase owns syncing, testing, pushing, and CI wait. It loops until CI is
green or the cap is reached. **Maximum 4 counted iterations.** One iteration =
one Sync (when needed) → Test → Push → Wait cycle.

**CI's first run on a draft is not counted** (PAD-18-030). An implementation
PR opens as a draft (PAD-18-028) and no full suite has run on it; CI's first
run is that suite, not a round spent on a fix. So when the PR is a draft and
no CI run on its head has been judged yet, the iteration that waits for that
run does not consume one of the four. Keep the count explicitly: start it at
zero, and increment it only when the iteration applied a fix in Step 1 or
Step 3. A draft PR that needs no fix therefore reaches green with the count
still at zero, and a draft PR whose first CI run is red still has all four
rounds for the fixes. Record the counted figure, not the number of loops.

#### Step 1 — Apply CI fixes

*Iteration 1*: apply any CI-failure findings from the triage artifact (triage
Phase 11). Fix lint/type/format failures directly. For test failures, apply Test
Failure Rules from [REFERENCE.md](REFERENCE.md).

*Subsequent iterations*: apply fixes for failures found in the previous
iteration's CI wait result. Fetch logs first:

```bash
gh run list --branch <head_ref> --limit 1
gh run view <run-id> --log-failed
```

**Repeated-failure rule**: if the same CI failure appears in two consecutive
iterations:

1. Apply Test Failure Rules from [REFERENCE.md](REFERENCE.md) to determine
   whether it is pre-existing.
2. Before filing or deferring: assess whether a fix is straightforward and
   context is in hand. If yes, fix it now — a pre-existing failure you can
   resolve is still a failure worth resolving.
3. Only file a bug issue (`create-issue`, `opened-as separate-defect`) and
   record `outcome: skipped` if the fix is genuinely non-trivial or requires
   design work outside this PR's scope.
   `skipped` does not clear the check: the CI stays red, `final_ci_status` is
   `"failing"`, and `pr-verify` returns `GAPS-FOUND`. "Pre-existing" never makes a red
   check mergeable (`completeness-doctrine.md` § "Never Merge on Red").
4. **Rerun exception.** A failed check may be re-run once only if it is already
   tracked by an open `flaky-test` issue with a reproduction (see
   [REFERENCE.md](REFERENCE.md) § "Flaky Test Dedup"); cite that issue in
   `skip_reason`. Re-run the `CI gate` job after it as well: the gate judges
   once per pull-request event and stays red over a re-run that passed
   (`notes/ci-workflow-authoring.md`). A rerun that passes with no such issue
   is not evidence —
   file the issue with the reproduction (`create-issue`, `opened-as
   separate-defect`) and
   leave the PR held.
5. **Never bypass a pre-commit hook** (`--no-verify`, `SKIP=`),
   including the spec-lint hook. Fix what the hook reports and re-stage. The
   sole exception is the devcontainer `actionlint` hang
   (`notes/devcontainer-tooling.md`).

Commit CI fixes separately from Phase 2 fixes:

```text
fix(ci): resolve CI failures — <summary>
```

Record `commit_ref` for each CI finding addressed.

#### Step 2 — Sync with base, only on conflict

Merge the base into the branch locally **only** when it conflicts with the
base (PAD-18-004). A conflict is the one sync that needs an agent: someone has
to read both sides and resolve it. Being behind the base, even when the base
changed files this PR also changes, is not a reason to merge here: CI tests
the PR merged into its base on every push, and the merger refreshes an
overlapping PR on GitHub (`gh pr update-branch`) right before merging it, at
no local cost (PAD-18-009, ADR-0221). Commit Phase 2 and CI fixes first, then
let the script decide:

```bash
bash .agents/skills/shared/sync-decision.sh <number> <base_ref>; rc=$?; echo "sync-decision exit: $rc"
```

It fetches `origin/<base_ref>`, runs `merge-state.sh`, a trial
`git merge-tree` and `targeted-tests --overlap`, and applies the decision table
in its header (DIRTY counts as `CONFLICTING`, first match wins). `merge-tree`
reads committed work only, and it sees a conflict even when GitHub answers
`UNKNOWN` or has not recomputed mergeability since the base moved. The script
prints one `verdict=` line, a `merge_reason`, the four inputs, and
one `conflict_path=` or `overlap_path=` line per path. Act on the verdict:

| `verdict=` | `merge_reason` | Action |
|---|---|---|
| `setup-error` (exit 2) | — | Stop and report its `reason=` (a failed fetch or an unknown base ref) |
| `merge` | `conflicting` | Merge locally (below) |
| `update-on-github` | `behind` | Update on GitHub (below) |
| `no-merge` | `deferred` | **Do not merge.** Record the `overlap_path=` paths; go to Step 3 |
| `no-merge` | `none` | **Do not merge.** Record `merge_reason: null`; go to Step 3 |

`merge_state.merge_required` is `true` if any iteration merged (locally or on
GitHub), and `false` only when every iteration's verdict was `no-merge`.

**`BEHIND`, updated on GitHub.** `BEHIND` is the one state in which GitHub
itself refuses the merge until the branch contains the base, and `pr-verify`
blocks on it (PAD-18-005). GitHub reports it only when a ruleset requires
up-to-date branches, which ADR-0221 found this repository does not set;
seeing it means that changed. `merge-tree` already showed the merge is clean,
so let GitHub make it. If this iteration has local commits not yet pushed,
gate and push them first (Steps 3 and 4), then update:

```bash
gh pr update-branch <number>; rc=$?; echo "update-branch exit: $rc"
git fetch origin <head_ref> && git merge --ff-only FETCH_HEAD
```

The new merge commit is GitHub's, so the local worktree must fast-forward to it before
any later commit (REFERENCE.md § "Merge, do not rewrite"). It changes no line the PR
wrote, so it needs no local gate: go to Step 5, where CI tests it. Record its SHA as
`sync_commit_ref`, and record triage's `BEHIND` finding as `outcome: fixed` with that
SHA as `commit_ref`. If `update-branch` fails, or GitHub reports a conflict, merge
locally as for the `merge` verdict instead.

When a local merge is called for (`"conflicting"`):

```bash
bash .agents/skills/shared/sync-with-main.sh <base_ref>
```

| Exit | Meaning | Action |
|---|---|---|
| `0` | Already current, or merged cleanly | Continue to Step 3 |
| `1` | Conflicts left in the worktree | Resolve them (see below) |
| `2` | Unexpected error (dirty tree, merge in progress) | Stop and report; do not force anything |

Resolve each conflicted path per [REFERENCE.md](REFERENCE.md) § "Conflict
Resolution Rules". Read both sides before editing. Never resolve by
wholesale `--ours`/`--theirs` on a file you have not read.

```bash
uv run ruff format
git add <resolved files>
git commit --no-edit
```

Verify no markers survived:

```bash
git grep -nE '^(<<<<<<<|>>>>>>>) ' -- . && echo "MARKERS PRESENT — do not push" || echo "clean"
```

**If a conflict cannot be resolved safely** (PAD-11-003 to PAD-11-005), do not
guess and do not push:

1. `bash .agents/skills/shared/sync-with-main.sh --abort`
2. Post a PR comment naming each conflicted path and why its resolution is
   unclear: `gh pr comment <number> --body-file <file>`.
3. `gh pr edit <number> --add-label needs-rebase` — the label name predates
   merge-based syncing; it means "a human must resolve this conflict".
4. Record the merge-state finding as `outcome: skipped` with the conflicted
   paths, set `merge_state.conflict_free: false`, and stop the run after
   Phase 6.

#### Step 3 — Run the local gate

The gate is the linters plus a **targeted test set**. No scope escalates it
to the full suite, whatever paths the diff touches (PAD-18-003). Which set
depends on what this iteration changed:

- **Fix commits** (Phase 2 fixes, CI fixes): the targeted set for the branch
  diff (PAD-18-002).
- **A Step 2 conflict merge and nothing else**: the tests for the conflicted
  files only (PAD-18-015). Pass the paths Step 2 recorded in
  `conflicts_resolved` as `targeted-tests --paths <file>...`. Each counts as
  wholly changed. A conflicted shared file (`conftest.py`, `pyproject.toml`,
  `uv.lock`, `vultron/__init__.py`, a test fixture, factory, helper or data
  file) is reported as one no targeted set bounds, and the gate is still the
  set it could select (PAD-18-012): the merge changed no other line the PR
  wrote, and CI runs both suites on the push.
- **A Step 2 merge that resolved no conflict, and nothing else**
  (`sync-with-main.sh` exit `0`: GitHub's `CONFLICTING` was stale, or
  `merge-tree` and `git merge` disagreed): the linters alone. The merge
  changed no line the PR wrote, `conflicts_resolved` is `[]`, and
  `targeted-tests --paths` with no path is a usage error, not an empty gate.
  Record no gate run.
- **Both**: the branch-diff set; it already covers the conflicted files the PR
  changed.

Run the linters first, as their own command, and stop on a non-zero
`lint exit:` — a lint failure must not be masked by the test-set step's status:

```bash
G=.agents/skills/shared/run-if-changed.sh
uv run ruff check && uv run ruff format --check \
  && "$G" pyright-changed-<base_ref> vultron/ test/ pyrightconfig.json uv.lock -- uv run pyright-changed --base <base_ref>; rc=$?; echo "lint exit: $rc"; (exit $rc)
```

ruff over the whole repository, and pyright on the branch's changed Python files
(PAD-18-026). The whole-project pyright run is CI's `lint-pyright` job, and the
required `CI gate` refuses a merge until it is green (PAD-18-027).
`pyright-changed` runs through `run-if-changed.sh`, so the mirror below reuses
its pass instead of type-checking the files a second time.

Then derive the set. `<scope>` is `--base origin/<base_ref>` for the
branch-diff set, or `--paths <conflicted files>` after a conflict merge alone:

```bash
git fetch -q origin <base_ref> || { echo "fetch failed — stop and report"; exit 1; }
logs="/tmp/vultron-$(basename "$(git rev-parse --show-toplevel)")"  # one set per worktree
PYTHONPATH= uv run targeted-tests <scope> > "$logs-targeted.txt"; rc=$?; cat "$logs-targeted.txt"; printf '\nexit: %s\n' "$rc"; (exit $rc)
```

This block is the step's one fetch. The two gate blocks below set `logs` and
`gate` again, because shell state does not persist between tool calls, but
they do not fetch again: the fetched `origin/<base_ref>` persists. That
re-derivation is the one declared exception to the canonical gate command
(PAD-18-034), and `test/metadata/test_gate_command_copies.py` states why.

`"$logs-targeted.txt"` holds the gate's file list, one path per line: the
change's own tests only, with no directory selected whole (PAD-18-002). CI
runs `test/architecture/`, `test/metadata/` and every other directory in full.
The list is empty when no test maps to the diff, and `--pytest` then prints an
`echo` that exits 0. Two kinds of note go to stderr, and neither is an error:

- `no test maps to <paths>` — nothing in the index reaches them; CI covers
  them.
- `no targeted set bounds <path>: <reason>` — shared test infrastructure,
  whose reach no index can see. The gate is still the set it could select,
  and CI's required full run covers the rest (PAD-18-003, PAD-18-012). An
  integration-bearing path is gated by its importers like any other
  (ADR-0221).

Run the command `targeted-tests --pytest` prints. It carries
`-m 'not ci_only'` so integration-marked tests among the selected files are not
deselected by the `addopts` default (PAD-18-011), the `ci_only` tests stay CI's
(TB-14-013), and it names paths. When no test maps to the
diff it is an `echo` that runs no test and exits 0:

```bash
logs="/tmp/vultron-$(basename "$(git rev-parse --show-toplevel)")"  # one set per worktree
gate=$(PYTHONPATH= uv run targeted-tests <scope> --pytest); rc=$?
[ "$rc" -eq 0 ] && { eval "$gate" > "$logs-gate.log" 2>&1; rc=$?; tail -20 "$logs-gate.log"; }; printf '\nexit: %s\n' "$rc"; (exit $rc)
```

**Add the CI failure being fixed when it is outside the set.**
`targeted-tests` cannot see CI (PAD-18-013). If the iteration's input
includes a CI test failure whose test file is not one of the printed paths,
pass that file to `--add`, not the full suite: CI runs everything else on the
push. Do not append it to the printed command: for an empty selection that
command is an `echo`, which would print the file and run nothing.

```bash
logs="/tmp/vultron-$(basename "$(git rev-parse --show-toplevel)")"  # one set per worktree
gate=$(PYTHONPATH= uv run targeted-tests <scope> --pytest --add <failing test file>); rc=$?
[ "$rc" -eq 0 ] && { eval "$gate" > "$logs-gate.log" 2>&1; rc=$?; tail -20 "$logs-gate.log"; }; printf '\nexit: %s\n' "$rc"; (exit $rc)
```

Read the `exit:` line, not just the tail — see `run-tests/SKILL.md` § Constraints.
A piped form would report 0 for a killed run and this step would push it.

**`exit: 75` with a `run-heavy: gave up after` line** means the gate never
started: no heavy-check slot came free within its slot wait (PAD-18-036). It
is not a failure and does not hold the push. Do not rerun it. Go on to the
mirror and push, and write in the summary comment that the targeted gate was
left to CI. It adds nothing to `suite_runs.targeted`.

**If the tail output is insufficient**, grep or read `"$logs-gate.log"`
— **do not re-run the test suite for more output**.

**Count every gate run** for the execute summary's `Suite runs:` line
(PAD-18-006, PAD-18-016): a targeted run, of either scope, adds one to
`suite_runs.targeted`; the no-test `echo` runs no test and adds nothing
(PAD-18-016 counts only runs that happened). `suite_runs.full` stays at
zero — no gate can produce a full local run (PAD-18-003, PAD-18-008,
PAD-18-015) — and the field stays
because merged comments and velocity reporting parse it. Single-test re-runs
while debugging a failure are not gate runs and are not counted.

If tests fail: fix branch-owned failures per [REFERENCE.md](REFERENCE.md)
§ "Test Failure Rules", commit, then **re-run Step 2's checks**. Return to the
merge only if they now find a conflict; otherwise re-run this step's gate
directly, now with the branch-diff scope (the fix is a fix commit). Do not
push failing code.

After tests pass, run the xfail ratchet per [REFERENCE.md](REFERENCE.md)
§ "xfail Ratchet".

**An overlap runs no test here** (PAD-18-024). When this iteration's Step 2
verdict was `no-merge` with `merge_reason` `deferred`, the base changed files
this PR also changes. Step 2 recorded those paths and nothing else is owed:
CI on the push tests this branch merged into its base, and the merger
refreshes the PR on GitHub right before merging it (PAD-18-019). Do not merge
the base in to test the combination (PAD-18-004), and do not run tests on a
scratch merge of the two — the local run only repeats what CI already gates,
more slowly.

**The CI mirror, before every push** (PAD-18-021). Run it last, on the
committed tree, with the PR number so the checks that read the PR run too:

```bash
logs="/tmp/vultron-$(basename "$(git rev-parse --show-toplevel)")"  # one set per worktree
timeout -k 30 5400 uv run prepush-ci-mirror --base <base_ref> --pr <number> > "$logs-mirror.txt" 2>&1; rc=$?; cat "$logs-mirror.txt"; printf '\nexit: %s\n' "$rc"; (exit $rc)
```

Act on the `exit:` line exactly as `create-pr` Phase 3c describes. A `FAIL`
is fixed, committed and rerun. A `NO-VERDICT` check is rerun as its reason
says, or run alone and passed with `--skip <id>`, the command and result recorded
in the summary comment. An `UNAVAILABLE` check is run another way,
then passed with `--skip <id>` and the way recorded in the summary comment.
Exit `2` is never a pass. The mirror is not a suite run and is not counted in
`Suite runs:`. A fix made for the mirror is a fix commit: rerun this step's
gate from the top before pushing it.

#### Step 4 — Push

```bash
upstream=$(git rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null)
if [[ "$upstream" == */"<head_ref>" ]]; then
  git push
else
  git push -u origin "HEAD:<head_ref>"
fi
```

A branch already tracking the PR head (including a fork remote from
`gh pr checkout`) keeps its bare push. One with no upstream, or tracking
`<base_ref>` because it was created from it, is pushed to the PR head by name
and gets that as its upstream — never to a branch named after the local
checkout, which would leave the PR head unmoved (#3893).

Never force-push (PAD-11-002). If git rejects the push as non-fast-forward,
fetch and inspect the remote head: another push may have landed on the PR
branch, or someone rewrote its history. Either way, stop and report — that
needs a human.

#### Step 5 — Wait for CI

```bash
WAIT_CI_HEAD_SHA="$(git rev-parse HEAD)" bash .agents/skills/shared/wait-for-ci.sh <number>
```

Local `HEAD` is now the PR head: Step 4 pushed it, or Step 2 fast-forwarded to
GitHub's `update-branch` commit. Pass it explicitly. Left unset, the script
checks the head only when the local branch is named `<head_ref>`, so a push
through `HEAD:<head_ref>` or from a detached checkout reads the previous head's
green run as a pass (#3902).

| Exit | Meaning | Action |
|---|---|---|
| `0` | All checks passed | CI is green — proceed to "On CI green" below |
| `1` | One or more checks failed | Start next iteration with the failures as input |
| `2` | Timed out (10 min) | Record `final_ci_status: "timeout"`; exit loop |

**On CI green**:

1. Run `merge-state.sh <number>` once more for the `merge_state` block. Do
   **not** return to Step 2 because the base moved during the wait, even onto
   this PR's files: that loop is what ADR-0221 removed. A conflict that lands
   after this point is caught by `pr-verify`'s live merge-state gate or by the
   merger's pre-merge check (PAD-18-009, PAD-18-018), which re-runs `pr-ship`.

2. **Mark the PR ready for review** (PAD-18-029), unless a result is
   `halted` (§ "A halted run"). A body item marked `**Queued, holds this
   PR:**` is a held result too (PAD-21-008): record it as `outcome: halted`
   with the item named, and leave the draft. Count held items with the one
   check in `shared/deciding-and-queuing.md` § 7. `wait-for-ci.sh` exited 0,
   which means every check on this exact head commit finished and passed, so
   the condition PAD-18-029 sets is met — and once it is met the transition
   is owed, not optional: a green draft may not be left a draft.

   ```bash
   gh pr ready <number>

   gh pr edit <number> --remove-label needs-rebase   # only if it carries one
   ```

   `gh pr ready` changes no commit, so it does not invalidate the run that
   just passed. Record `undrafted: true` when this ran. If `gh pr ready`
   fails, stop and report it: `pr-verify` withholds `READY-TO-MERGE` from a
   draft (`PR-IS-DRAFT`) and GitHub refuses to merge one, so a PR left as a
   draft here cannot merge at all.

3. Record `final_ci_status: "passing"`. Populate the `merge_state` block from
   this `merge-state.sh` call and the Step 2 decision.
4. Exit the loop.

**On the fourth counted iteration's failure (eject)**:

Record `final_ci_status: "failing"`. List the unresolved CI failures. Run
`merge-state.sh <number>` and populate the `merge_state` block. Exit the loop.

### Phase 6 — Emit Artifact and Post Comment

1. Build the execute artifact in memory throughout Phases 2–5; write it only now.
   Write `.claude/pr-{number}-execute.json` per [REFERENCE.md](REFERENCE.md)
   § "Execute Artifact Schema", with `execute_comment_url: null`, then check
   it:

   ```bash
   PYTHONPATH= uv run execute-artifact check .claude/pr-<number>-execute.json
   ```

   Exit `1` lists every field that does not match the schema. Fix the artifact
   and re-run the check until it exits `0`. Do not post the summary of an
   artifact that fails the check. `pr-verify` runs the same check and treats a
   failure as `MALFORMED-EXECUTE`. The `results` key is not the triage
   artifact's `findings`. Each `outcome` is one of the four in § "Outcome
   Values", and that section's mapping table places a partial fix or a
   decision to defer.
2. Render the execute summary comment by filling in the template in
   [REFERENCE.md](REFERENCE.md) § "Execute Comment Format" — copy its lines,
   do not write the summary freehand. It carries the `Suite runs: <N> full,
   <M> targeted` line, derived per [REFERENCE.md](REFERENCE.md) §
   "`suite_runs` Fields and the Suite runs count". That line is read by
   `scripts/velocity.py`: write it exactly, unbolded, numbers before the words,
   with nothing between them. The full count includes `create-pr`'s
   first-push run only when that run happened.
3. Write the summary to a file and post it. The script prints the URL of the
   comment it just posted, and nothing else:

   ```bash
   url=$(bash .agents/skills/shared/post-pr-comment.sh <number> <summary-file>)
   ```

   On exit `1` nothing was posted, or `gh` printed no URL for this PR. Leave
   `execute_comment_url` `null`, say so, and do not post again: the comment
   may already be on the PR, and a second post would duplicate it. Never
   look the URL up afterwards: a lookup can return an earlier comment, such
   as triage's.
4. On exit `0`, record `$url` as `execute_comment_url`, re-write the file,
   and run `execute-artifact check` again. The check refuses a URL that is
   not a comment on this PR.
5. Print artifact path and outcome summary to stdout.

## User Prompts: The Two Gates and a Decision

Execute runs to completion without user prompts, with three exceptions: the two
gates from `.claude/skills/shared/completeness-doctrine.md`, and a decision a
fix needs. Note the default is always fix-now; a gate is the exception, not the
reflex.

**Gate 1 — `defer-ask`**: after filing the issue, post the deferral-ask and ask:

> "This is genuinely too big to finish in this PR. Here's what I did and what
> concretely remains: <measured remainder — the ratio, in plain language>.
> Filed as #N. May I defer the remainder to that issue?
> (If no response, I'll fix it now rather than defer.)"

Wait for a response. **On silence: fix it now** — fold the work in, `- Closes #N`,
record `outcome: fixed`. If it cannot be finished, hold the PR (`outcome: halted`,
draft/blocked). Silence is never approval to defer, and an unsupervised run has
no DEFER. Do not present an attempt count in place of a measured remainder.

**Gate 2 — `inversion-halt`**: do not file autonomously. Build on the
rewritten premise as § "inversion-halt" above says, then post the
inversion-ask:

> "This work overturns an assumption the issue/spec/ADR rested on:
> <the premise, in plain language>. That may invalidate other issues or docs
> that shared it. Is this a real inversion, and if so what should I file?"

**Until answered, on silence too: halt** — record `outcome: halted` and keep
the PR in draft (§ "A halted run"). Do not merge the new premise unreviewed.

**A decision a fix needs**: when a FAIL or IMPROVE fix turns on a choice,
`shared/deciding-and-queuing.md` says whether it is yours or queued. Decide a
means choice and list it under the body's `## Decisions I made`. Ask a queued
one per `completeness-doctrine.md` § "Ask, Then Finish", with your choice
built; as a sub-agent, return the `Question:` block instead. **On silence**,
the item stays queued in the body, and holds the PR (`outcome: halted`, PR
draft) only when § 7 there says it does. Update the PR body's `Questions:`
line with each question asked, and each one filed in its place.

### A halted run

A halt holds the PR, not the run. Whichever path records `outcome: halted`
(Gate 1 unfinished, Gate 2, or a queued decision that holds the PR), execute
goes no further on that finding than its own rule allows, but finishes the rest:
the other findings, Phase 3b, the CI loop and Phase 6. So the artifact carries
`merge_state` and `docs_refresh` like any other, and `pr-verify` lists the
held finding as blocking (its Phase 6 step 4). The one step a halted run
skips is marking the PR ready on CI green (Phase 5, "On CI green" step 2):
the PR stays a draft until the held finding is answered, and `undrafted` is
`false`.

## Artifact Location

`.claude/pr-{number}-execute.json` — never committed; must be gitignored.
