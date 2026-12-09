# PR Execute — Reference

Detailed criteria consumed during execution. Referenced from SKILL.md.

---

## Integration Test Detection

`pr_metadata.needs_integration_tests` is set by `pr-triage` and is
informational for execute. The local gate's scope comes from `targeted-tests`
(SKILL.md Phase 5 Step 3), which gates these integration-bearing paths by
their importers, integration-marked ones included, and never escalates on
them (PAD-18-012, ADR-0221):

- `vultron/demo/` — any demo script or orchestration file
- `integration_tests/` — any integration test file
- `vultron/adapters/` — driving or driven adapters
- `vultron/core/behaviors/` — behavior tree logic
- `vultron/core/use_cases/` — use-case implementations
- `vultron/wire/as2/extractor/` — semantic extraction (a package)

No gate reports `full`, and none runs the full suite, whatever paths the
diff touches (PAD-18-003). Shared test infrastructure — `conftest.py`, test
fixtures, factories, helpers or data files, `pyproject.toml`, `uv.lock`, and
`vultron/__init__.py` — is named on stderr as a path no targeted set bounds,
and the gate is still the set it could select (PAD-18-012).
CI's required full run covers the reach beyond it.

The docker-driven scripts under `integration_tests/` are not pytest tests; CI
runs them.

---

## Test Failure Rules

### All Tests Pass ✅

Proceed to Phase 6.

### Unit Tests Fail ❌

**Default assumption**: current PR changes caused the failure until disproven.

**Action**:

1. Display failure output.
2. Fix branch-owned issues directly; re-run relevant tests.
3. Classify as pre-existing **only after**:
   - Clean-base proof: checkout main (or equivalent), run same test, confirm
     it fails there too.
   - At least one causality check: confirm no line in the PR diff plausibly
     causes the failure.
4. If pre-existing is proven: assess whether a fix is straightforward and
   context is in hand. If yes, fix it now — a pre-existing failure you can
   resolve is still a failure worth resolving. Only proceed to step 5 if the
   fix is genuinely non-trivial or requires design work outside this PR's scope.
5. If a fix is not possible in this PR: create/update a Bug issue with evidence
   via `create-issue` (`opened-as separate-defect`), wiring structured
   blockers; post a handoff comment.
   The PR stays held — a proven pre-existing failure is a blocker, not a
   license to merge on red. Record `outcome: skipped` with `skip_reason`; CI
   stays `failing`, so `pr-verify` returns `GAPS-FOUND`.
6. If evidence is incomplete: treat as PR-owned and continue debugging.

### Integration Tests Fail ❌

**Default assumption**: current PR changes caused the failure until disproven.

**Action**:

1. Display failure output (first 50 lines + last 20 for context).
2. Perform targeted causality checks against the PR diff.
3. Allow "unrelated/pre-existing" only with clean-base + causality evidence.
4. If pre-existing is proven: assess whether a fix is straightforward and
   context is in hand. If yes, fix it now. Only proceed to step 5 if the fix
   is genuinely non-trivial or requires design work outside this PR's scope.
5. If a fix is not possible in this PR: create/update a Bug issue with evidence
   via `create-issue` (`opened-as separate-defect`), wiring structured blockers;
   add a handoff comment. The PR stays held, not merged on red: record
   `outcome: skipped` with `skip_reason`.
6. Stop only after recording blocked/unblocked status with linked evidence.

Integration tests can fail due to: missing environment setup, timing issues
in demo orchestration, architectural breaking changes, or infrastructure
problems (docker, network). All require evidence-based triage — not just
"looks unrelated."

### Flaky Test Dedup (pre-existing failures)

When a test failure is confirmed pre-existing, use this fractal search before
creating a new issue — cheapest check first:

**Level 1 — Local catalog** (`notes/flaky-tests.md`):

- For unit tests: exact match on pytest node ID (e.g.
  `test/bt/test_vultrabot.py::MyTestCase::test_main`).
- For CI/demo jobs: exact match on job name (e.g. `rvcv-extension`).
- If match found: `gh issue view <N> --json state,title`
  - `open` → post a comment on the issue:

    ```text
    Blocked PR #<N> on <date>. Step: <failure description>. Evidence: <log excerpt>.
    ```

    Use that issue number in `skip_reason`. **Do not create a new issue.**
  - `closed` → evict the stale catalog entry; fall through to Level 2.

**Level 2 — Exact GitHub search**:

```bash
gh issue list --label flaky-test --state open --search '"<node_id_or_job_name>"'
```

If one match: post comment as above; use that issue.

**Level 3 — File-path GitHub search** (unit tests only):

Strip `::Class::method`, search on the file path alone. If exactly one match:
use it. If multiple: proceed to Level 4.

**Level 4 — Agent judgment**:

Read top 3 search results. If one is clearly the same failure: use it.
**When in doubt: create a new issue** rather than incorrectly merging two
distinct failures.

**Creating a new flaky-test issue** (through `create-issue`, type `Bug`, reason
`opened-as separate-defect`; it picks the theme, usually `theme:test-and-ci`,
and the same-theme Epic, and adds the issue to Project #24):

- Labels: `bug` + `flaky-test`
- Title: `Flaky: <job_name or test_node_id>`
- Body must include:
  - The exact node ID or job name (for future exact-phrase search)
  - A `## Blocked PRs` section with the first occurrence entry
  - Clean-base proof and causality check summary as evidence
- Add entry to `notes/flaky-tests.md`

### xfail Ratchet

After running the test suite, scan `XFAIL` lines in pytest output. For each:

1. Extract `#<N>` from the `reason` string (regex `#(\d+)`).
2. If no issue number found: this is an unmanaged xfail — file a new `bug` +
   `flaky-test` issue, update the `reason` string in the PR to reference it,
   record as `outcome: fixed` with the new `issue_number` (the xfail now points to
a live issue — the finding is resolved).
3. If issue number found: `gh issue view <N> --json state`
   - `open` → fine, no action needed.
   - `closed` → the fix landed without removing the marker; file a new tracking issue,
     update the reason string, record as `outcome: fixed` with the new `issue_number`
     (the xfail now points to
a live issue — the finding is resolved).

The rule: **every `xfail` must point to a live open issue**. An xfail with a
dead or missing reference is treated as unmanaged debt and triggers a
NEW-ISSUE finding — file a fresh tracking issue for it.

> **xfail-tracking issues vs flaky-test issues**: these are distinct categories.
> An xfail-tracking issue documents a known architectural violation or pre-existing
> test failure that cannot yet be fixed (e.g. ARCH-12 cleanup debt). A flaky-test
> issue tracks a test that *sometimes* fails due to timing/ordering/probabilistic
> behavior. xfail-tracking issues should use the `bug` label (not `flaky-test`),
> so they do not pollute the `--label flaky-test` GitHub search in Level 2 of the
> dedup procedure above.

### When to Stop and Report

Stop and surface to the user if:

- Integration test failure with unclear root cause after causality checks
- CI loop reaches 4 counted iterations with the same failure persisting (see
  Phase 5 eject condition in SKILL.md; CI's first run on a draft is not
  counted, PAD-18-030)
- Test output suggests missing context (env vars, setup, infrastructure)
- Error suggests architectural issue (breaking change to core logic)
- A merge conflict whose correct resolution is genuinely unclear (see
  § "Conflict Resolution Rules") — abort the merge, do not guess
- `merge-state.sh` still reports `CONFLICTING` after a resolution was pushed
- `git push` is rejected as non-fast-forward, meaning another push landed on
  the PR branch or someone rewrote it — never force-push to get past it

Report the state with linked Bug issue evidence, structured blockers, and
explicit blocked/unblocked status.

---

## Conflict Resolution Rules

### When sync runs, and why it runs late

The base is merged locally in Phase 5 (CI loop, Step 2) **only** when the PR
conflicts with it: GitHub reports `CONFLICTING` or `DIRTY`, or
`git merge-tree --write-tree` finds a conflict (PAD-18-004). A PR GitHub
reports `BEHIND` is updated on GitHub with `gh pr update-branch`, a clean
merge no agent has to test. Otherwise the branch is left behind its base, even
when the base changed files the PR also changes: CI already tests the PR
merged into its base on every push, no repository rule requires up-to-date
branches (ADR-0221), and the merger refreshes an overlapping PR on GitHub
right before merging it, so CI tests it against the base it lands on
(PAD-18-009, ADR-0221).

The check runs after all fixes, before the local gate. Three reasons:

1. **Execute's own fixes can create conflicts.** A fix touching a line a
   base-branch commit touched only conflicts once both exist.
2. **The base branch moves during the run.** Triage's merge state is stale by the
   time execute finishes; another PR can land mid-pipeline.
3. **The gate after a conflict merge is the conflicted files.** Each is
   treated as wholly changed (`targeted-tests --paths`), since both sides edited
   it, and its importers and mirror tests run. The rest of the merge changed no
   line the PR wrote; CI on the push runs both suites against the merged
   tree. A semantic conflict between files neither side shares is not caught
   here either; CI on `main` catches it after merge (ADR-0221).

### Merge, do not rewrite

Once a branch is pushed and a PR is open, use `sync-with-main.sh` (merge commit)
or `gh pr update-branch` (the same merge, made by GitHub), not
`freshen-branch.sh` (cherry-pick rewrite). Rewriting a pushed branch requires
a force-push, which orphans reviewers' line comments and breaks any `commit_ref`
already recorded in the triage/execute artifacts. `freshen-branch.sh` belongs to
`create-pr`, before the first push.

**After `gh pr update-branch`**, the PR head has a merge commit the local
worktree lacks. Fast-forward before any later local commit or push:

```bash
git fetch origin <head_ref> && git merge --ff-only FETCH_HEAD
```

Skipping this makes the next push non-fast-forward, which Step 4 treats as a
stop. `--ff-only` fails rather than creating a second merge if local commits
were made in between; push those first, then update.

### Resolving each path

| Situation | Resolution |
|---|---|
| Base changed a line the PR does not care about | Take base (`--theirs` in merge terms), then re-verify the PR's intent still holds |
| PR intentionally changed what base also changed | Combine by hand — keep the PR's semantic and base's refactor |
| Both added entries to a list/registry/index | Keep **both** entries; this is the most common false conflict |
| Generated or lock file (`uv.lock`, `board-ids.json`) | Take base, then regenerate from the merged sources |
| `CHANGELOG`/history/append-only file | Keep both blocks in chronological order — see `archived_notes/append-only-file-handling.md` |
| Conflict is in a file the PR never meant to touch | Take base wholesale, then confirm with `git diff <base_ref>...HEAD` that the file is absent from the PR diff |

Rules that do not bend:

- **Read both sides before resolving.** `git log --merge -p -- <path>` shows the
  competing commits. Blind `--ours`/`--theirs` on an unread file silently reverts
  someone's work.
- **Never resolve by deleting the base's changes** to make the PR's diff apply.
  That is a silent revert; it is worse than the conflict.
- **Verify no markers remain** before pushing:
  `git grep -nE '^(<<<<<<<|=======|>>>>>>>)'` must be empty.
- **Re-run the gate after resolving**, even if it passed pre-merge: the
  tests for the conflicted files, `targeted-tests --paths <conflicted files>`
  (PAD-18-015), never the full suite (SKILL.md Phase 5 Step 3).
- **Never resolve a conflict you do not understand.** Abort
  (`sync-with-main.sh --abort`), record the merge-state finding as `skipped` with
  the conflicted paths and why, and stop. An honest stop beats a wrong merge.

### Commit message

`git commit --no-edit` keeps git's generated `Merge branch 'main' into <branch>`
message, which is what tooling expects. If the resolution required judgment,
amend a body describing it:

```text
Merge branch 'main' into task/1234-slug

Resolved conflicts in:
- vultron/core/models/case/case.py — kept both new fields
- uv.lock — regenerated after taking main's version
```

---

## Comment Resolution

For each unresolved review comment, the resolution strategy is:

### ✅ Fully Addressed

The code change directly addresses what was asked.

**Resolution message template**:
> "Addressed in commit `{commit_ref}`: {one-sentence description of what changed}."

### ⚠️ Partially Addressed

The immediate issue is fixed but something related cannot be addressed now.

**Reply template**:
> "Addressed the immediate issue in commit `{commit_ref}`. The broader concern
> around {topic} is tracked in #{issue_number}. Leaving this thread open for
> the reviewer to close if the immediate fix is sufficient."

### ❌ Cannot Address / Needs Discussion

The comment raises something genuinely too big to finish now. "Separate
treatment" is a deferral — it must clear Gate 1 (measured remainder + explicit
approval), not be asserted by the act of filing. If you can just fix it, fix it.

**Reply template**:
> "This would require {brief explanation}. I did {what}, and {measured
> remainder} concretely remains. Filed as #{issue_number}. Can we discuss
> whether to fold it in here or leave it for #{issue_number}?"

### Do NOT Resolve If

- The code change doesn't actually address the comment
- The comment asks for something that requires reviewer decision
- The comment suggests a breaking change needing discussion
- The comment is about future work that's been deferred

Leave unresolved and reply — let the reviewer close it when satisfied.

### Architecture/Design Comments

If the comment asks "why X instead of Y":

- If decision is in an ADR or design note: resolve with reference.
- If it deserves discussion: reply, do not mark resolved.

---

## Execute Artifact Schema

File: `.claude/pr-{number}-execute.json`

This section is the artifact's one definition. `pr-verify` reads the artifact
by it and cites it rather than restating it.
`vultron/metadata/planning/execute_artifact.py` is its executable form: the
`execute-artifact check` command refuses an artifact that does not match it,
naming every wrong field. `test/metadata/test_execute_artifact.py` fails when
this section and the model disagree. Change both together.

```json
{
  "schema_version": "1.0",
  "pr_number": 1234,
  "timestamp": "2026-01-01T00:00:00Z",
  "integration_tests_run": true,
  "final_ci_status": "passing",
  "suite_runs": {
    "full": 0,
    "targeted": 2
  },
  "merge_state": {
    "base_ref": "main",
    "conflict_free": true,
    "merge_required": true,
    "merge_reason": "conflicting",
    "overlap_paths": ["vultron/core/models/case/case.py", "uv.lock"],
    "sync_commit_ref": "def5678",
    "conflicts_resolved": ["vultron/core/models/case/case.py", "uv.lock"],
    "mergeable_after_sync": "MERGEABLE",
    "merge_state_status_after_sync": "CLEAN",
    "undrafted": false
  },
  "docs_refresh": {
    "fix_commits_checked": ["abc1234"],
    "pages_updated": ["docs/reference/messages/em.md"],
    "docs_commit_refs": ["bcd2345"],
    "docs_line": "Docs: updated docs/reference/messages/em.md"
  },
  "results": [
    {
      "finding_id": "phase5-missing-nonemptystring-0",
      "outcome": "fixed",
      "commit_ref": "abc1234",
      "issue_number": null,
      "skip_reason": null,
      "comment_resolution": "Addressed in commit abc1234: changed field to OptionalNonEmptyString."
    },
    {
      "finding_id": "phase8-unused-import-0",
      "outcome": "fixed",
      "commit_ref": "abc1234",
      "issue_number": null,
      "skip_reason": null,
      "comment_resolution": null
    },
    {
      "finding_id": "phase9-retry-logic-0",
      "outcome": "fixed",
      "commit_ref": "abc1234",
      "issue_number": 999,
      "skip_reason": null,
      "comment_resolution": "'also' excursion — filed #999 and fixed it in this PR; PR closes #999."
    },
    {
      "finding_id": "phase5-draft-lifecycle-unwired-0",
      "outcome": "deferred-ask",
      "commit_ref": "abc1234",
      "issue_number": 1000,
      "skip_reason": null,
      "comment_resolution": "Applied the verification fix in abc1234; the remaining obligation went to #1000, which you approved."
    },
    {
      "finding_id": "phase9-docs-line-placeholder-0",
      "outcome": "fixed",
      "commit_ref": null,
      "fix_kind": "pr-body",
      "issue_number": null,
      "skip_reason": null,
      "comment_resolution": "Replaced the placeholder with `Docs: no docs impact — internal refactor`."
    }
  ],
  "execute_comment_url": "https://github.com/CERTCC/Vultron/pull/1234#issuecomment-1234567890"
}
```

The example is strict JSON: it carries no comments, so the test can parse it.
The field meanings are in the tables below. Booleans are JSON `true` and
`false`, and numbers are JSON numbers: the check refuses `"true"` or `"1234"`,
which `pr-verify` would not read as `true` or `1234`.

| Field | Meaning |
|---|---|
| `schema_version` | The string `"1.0"`, never the integer `1` |
| `final_ci_status` | `"passing"`, `"failing"` or `"timeout"` (Phase 5's exit) |
| `merge_state`, `docs_refresh` | Required on every artifact: execute runs Phase 5 and Phase 3b on every PR, a halted run's included (SKILL.md § "A halted run") |
| `results` | One entry per triage finding, keyed by the triage `id` as `finding_id`. Never `findings`, which is the triage artifact's key |
| `execute_comment_url` | `null` until Phase 6 posts the summary, then the URL `post-pr-comment.sh` printed for that comment. The check refuses a URL that is not a comment on this PR |

### Outcome Values

| Value | Meaning |
|---|---|
| `fixed` | Applied inline; commit_ref recorded. `issue_number` is `null` for a plain `fix-now`, or set for a `fix-now-file` excursion the PR closes |
| `deferred-ask` | Gate 1: the remainder has an issue (filed now, or an open one that already owns the work), and the user **explicitly approved** deferral. `issue_number` is required. Silence does not produce this outcome — silence produces `fixed` |
| `halted` | PR held: a Gate 2 inversion the user did not resolve, a queued decision that holds its PR (`deciding-and-queuing.md` § 7), or a Gate 1 item that could not be finished and has no approval to defer. PR set to draft/blocked and not marked ready; the run finishes its other work and writes this artifact (SKILL.md § "A halted run") |
| `skipped` | Could not address (e.g., unresolved conflict, pre-existing failure filed with evidence); skip_reason explains why |

`fix_kind` is `"code"` (the default when absent) or `"pr-body"`. A
`pr-body` fix changed only the PR body, so it has `commit_ref: null`;
`pr-verify` checks it against the live body instead of a commit.

Each outcome needs its evidence, and `execute-artifact check` refuses a result
without it: `fixed` needs a `commit_ref` (a `pr-body` fix needs `null`),
`deferred-ask` needs an `issue_number`, and `skipped` needs a `skip_reason`.

These four values are the complete set. Record a result that seems to need
another value as follows:

| Result | Record it as |
|---|---|
| Part of the fix applied, part not | The unapplied part decides. With approval to defer it, `deferred-ask` with the applied commit as `commit_ref` and the remainder's issue as `issue_number`. Without approval, finish it (`fixed`) or `halted` |
| The user or the owner decided the work belongs to another open issue | `deferred-ask` with that issue's number. Their decision is the approval. Cite it in `comment_resolution` |
| Left as it is, with no such decision | Not a result: an IMPROVE is fixed in this session. Fix it (`fixed`) or hold the PR (`halted`) |

There is no standalone `filed` outcome — filing a record is not an endpoint.
A filed finding is either `fixed` (the PR closes it) or `deferred-ask`
(explicitly approved). See `.claude/skills/shared/completeness-doctrine.md`
§ "Filing Is Not Deferring".

**Integrity check**: `len(results)` must equal `len(triage.findings)`. Every
finding must have an outcome, and only one: the check refuses a repeated
`finding_id`, which would hide a missing result from that count. `pr-verify`
checks this count and warns if they diverge (indicating execute was
interrupted before completion).

### `merge_state` Fields

| Field | Meaning |
|---|---|
| `base_ref` | Branch checked against — copied from `pr_metadata.base_ref`, not assumed to be `main` |
| `conflict_free` | `true` if, at the end of Phase 5, the branch has no unresolved conflict with the base: no merge was required, or the required merge completed with no markers left |
| `merge_required` | `true` if Phase 5 Step 2 merged in any iteration — locally on a conflict, or on GitHub for `BEHIND` (PAD-18-004, PAD-18-014); `false` otherwise, including when an overlap was deferred |
| `merge_reason` | `"conflicting"` (local merge), `"behind"` (`gh pr update-branch`), `"deferred"` (overlap only: no merge, left to the merger's update-branch, PAD-18-019), or `null` when Step 2 found none of these |
| `overlap_paths` | Paths `targeted-tests --overlap` listed; `[]` when none. Recorded for the merger, never acted on by execute |
| `sync_commit_ref` | Merge commit SHA (local, or GitHub's after `update-branch`), or `null` when `merge_required` is `false`. When a required merge finds the branch already contains the base (`sync-with-main.sh` exit `0` with nothing merged), record `HEAD`'s SHA: the merge was satisfied |
| `conflicts_resolved` | Paths that had conflict markers; `[]` for a clean merge or no merge |
| `mergeable_after_sync` | `merge-state.sh` `mergeable` from the "On CI green" (or eject) call in Phase 5 |
| `merge_state_status_after_sync` | `mergeStateStatus` from the same call |
| `undrafted` | `true` if execute ran `gh pr ready` on CI green (PAD-18-029), dropping `needs-rebase` if the PR carried one |

`merge_state` is **required**: `execute-artifact check` refuses an artifact
without it. `pr-verify` Phase 1 step 5 reads its values for `UNSYNCED-EXECUTE`.
`conflict_free` and `sync_commit_ref` must record what Phase 5 established,
because an execute run that never established the PR was conflict-free cannot
produce a READY-TO-MERGE verdict. Containing the
base tip is **not** required (PAD-18-005): a branch that is behind but neither
conflicts nor is reported `BEHIND` by GitHub is conflict-free, and a deferred
overlap (`merge_reason: "deferred"`, `sync_commit_ref: null`) is not a merge
that never happened.

`integration_tests_run` is `true` when a gate run in Phase 5 selected a test
file carrying the `integration` marker. Every gate carries `-m 'not ci_only'`,
so a selected integration test runs (PAD-18-011); no gate selects the whole
suite.

### `suite_runs` Fields and the Suite runs count

| Field | Meaning |
|---|---|
| `full` | Full-suite local runs this PR has cost. Always `0`: no gate can make one (PAD-18-003, PAD-18-008, PAD-18-015). The field stays because merged comments and velocity reporting parse it (PAD-18-016) |
| `targeted` | Targeted-set gate runs this PR has cost, including `create-pr`'s first-push run **only when it ran**; a no-test `echo` gate, and a gate that gave up waiting for a heavy-check slot (`exit: 75`, PAD-18-036), are not runs (PAD-18-016) |

Derivation, so the count is cumulative across every execute run on the PR:

1. Find the most recent `Suite runs: <N> full, <M> targeted` line in an earlier
   execute comment on this PR (PR reviews and comments; take the latest).
2. If there is one, start from its `N` and `M` — it already counts the
   first-push run, if any. If there is none, count only the runs that
   happened: start from `full = 0, targeted = 1` when `create-pr` ran the
   targeted set before the first push (an implementation PR that changes
   Python, on the happy path), and from `full = 0, targeted = 0` when it ran
   none — a docs-only PR gated without a test run (PAD-18-010, PAD-18-016),
   or a first push whose `Targeted gate:` line says it was left to CI
   (PAD-18-036).
   Decide from the PR body's `## Verification` section and the changed files:
   a PR whose diff changes no Python ran no first-push gate.
3. Add each Phase 5 Step 3 gate run of this execute run: one to `targeted`
   each. `full` is never incremented.

`scripts/velocity.py` reads the line from the most recent PR comment or review
that carries it (PAD-18-007), so keep it a plain line in exactly the form
`Suite runs: <N> full, <M> targeted` — no bold, no extra words between the
numbers. Agents writing the summary freehand produced `**Suite runs**: …` and
`Suite runs: full N, targeted M`; `velocity.py` reads those two forms too, but
any other wording is counted as absent.

### `docs_refresh` Fields

| Field | Meaning |
|---|---|
| `fix_commits_checked` | Short SHAs of the non-merge fix commits Phase 3b diffed, including Phase 5 CI-fix commits; `[]` when execute made none |
| `pages_updated` | `docs/` pages Phase 3b changed; `[]` when none were affected |
| `docs_commit_refs` | SHAs of every `docs: sync docs/ …` commit execute made (Phase 3b and after CI fixes); `[]` when none |
| `docs_line` | The PR body's `Docs:` line as execute left it |

`docs_refresh` is **required** on every artifact: `execute-artifact check`
refuses one without it. `docs_line` is `null` only when the PR body carries no
`Docs:` line, as on a docs-only PR. `pr-verify` Phase 3b reads the block, on
implementation and bug-fix PRs, to check that the `Docs:` line is not stale
relative to the fix commits.

---

## Execute Comment Format

```markdown
## PR Execute: #<number> — <title>

**Fixes applied**: <N> commits
**Excursions filed and fixed**: <M> (PR closes them)
**Deferred (you approved)**: <K>
**Halted (inversion, awaiting you)**: <H>
**Tests run**: targeted set (`<N>` files)
**CI status**: ✅ passing / ❌ failing / ⏳ timed out
**Base sync**: ✅ merged `<base_ref>` @ `def5678` (conflicting) — <N> conflicts resolved / ✅ updated on GitHub @ `def5678` (behind) / ✅ deferred — overlaps `<base_ref>` on <paths>, merger updates before merge / ✅ not needed — no conflict, GitHub does not report `BEHIND` (being behind `<base_ref>` is fine) / ❌ conflicts unresolved
**Docs line**: `<docs_refresh.docs_line>` — <N> pages updated by execute

Suite runs: <suite_runs.full> full, <suite_runs.targeted> targeted

---

### Conflicts Resolved

| Path | Resolution |
|---|---|
| `vultron/core/models/case/case.py` | Kept both new fields |
| `uv.lock` | Took `main`, regenerated |

_Omit this section entirely when the merge was clean._

---

### Fixed

| Finding | Commit | Closes |
|---|---|---|
| phase5-missing-nonemptystring-0: Field must use OptionalNonEmptyString | `abc1234` | — |
| phase8-unused-import-0: Remove unused import | `abc1234` | — |
| phase9-retry-logic-0: "also" excursion — rewrote retry logic | `abc1234` | #999 |

_The `Closes` column shows `fix-now-file` excursions the PR closes; `—` means a
plain `fix-now` recorded by the diff alone._

### Deferred — You Approved

| Finding | Issue | Measured remainder |
|---|---|---|
| phase9-migrate-callsites-0: Migrate remaining call sites | #1000 | 3 of 47 done; 44 remain, each a distinct signature change |

_Only appears when you **explicitly approved** deferral. Silence produces a fix,
not a deferral._

### Halted — Inversion, Awaiting You

| Finding | Overturned premise |
|---|---|
| phase6-embargo-premise-0 | Issue assumed embargo state is single-owner; the fix requires multi-owner, which contradicts ADR-0012 |

_PR is set to draft/blocked until you resolve the inversion._

### Skipped

| Finding | Reason |
|---|---|
| phase11-preexisting-test-fail-0 | Pre-existing failure; filed as Bug #1001 with evidence |

---

*Execute artifact: `.claude/pr-<number>-execute.json`*
*Next step: run `/pr-verify`, or `/pr-ship` will continue automatically.*
```
