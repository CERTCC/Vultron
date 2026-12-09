---
name: create-pr
description: >
  Branch-freshening PR submission. Cherry-picks the task branch onto a fresh
  origin/main base immediately before pushing, validates (linters for docs PRs;
  linters plus the targeted test set for implementation PRs), and opens the PR
  — as a draft for an implementation PR. Called by build, plan-issue, bugfix,
  and learn. Can also be invoked conversationally ("pr that for me"). Returns
  the PR URL.
---

# Skill: Create PR

Centralized PR submission that freshens the task branch onto `origin/main`
before every push, regardless of how the PR is triggered.

## Interface

All parameters are optional. Supply what you have; the skill derives what's
missing from `git log origin/main..HEAD` and the current diff.

| Parameter | Description |
|---|---|
| `title` | PR title (derived from commits if omitted) |
| `body` | Full PR body text (derived from diff if omitted) |
| `type` | `docs` or `implementation` (inferred from changed files if omitted) |
| `labels` | Space-separated label names (e.g., `"size:M specs-notes"`) |
| `issue_number` | Issue to close (parsed from branch name if omitted; optional) |
| `draft` | `true` to open as draft. Default: `true` for an implementation PR (PAD-18-028), and for any PR whose body carries a `**Queued, holds this PR:**` item (PAD-21-008); otherwise `false` for a docs PR. A caller may not pass `false` for either |
| `manifest` | Path of the Spec manifest file `spec-backstop` resolved, e.g. `/tmp/spec-manifest-<issue>.txt` (implementation PRs) |

**Returns**: the PR URL as a string. Callers own `archive-history`, and for
implementation PRs they own replacing the `Docs:` placeholder (Phase 1c).

---

## Phase 1 — Pre-flight Checks

### 1a — Uncommitted changes

```bash
git status --porcelain
```

- **Called from another skill** (clean tree expected): if any uncommitted
  changes are detected, hard stop with:
  > "❌ Uncommitted changes detected. Commit or stash before calling create-pr."
- **Conversational invocation** (user said "pr that for me"): ask the user
  what to do:
  > "There are uncommitted changes. Should I (a) commit them now with an
  > auto-generated message, (b) stash and discard after the PR, or (c) abort?"

  Wait for the user's answer and act accordingly before continuing.

### 1b — Infer missing parameters

If any required values were not passed by the caller, derive them now:

```bash
# Commits on this branch not on main
git log origin/main..HEAD --oneline

# Full diff
git diff origin/main..HEAD

# Changed files — determines PR type if not provided
git diff --name-only origin/main..HEAD
```

**Type inference rule**: if any `.py` file appears in the diff → `implementation`;
otherwise → `docs`.

**Issue number inference**: if not provided, parse from the branch name
(e.g., `task/1466-create-pr-skill` → `1466`, `plan/1362-lifecycle-staged` → `1362`).
If still absent, proceed without a closing reference.

**Title inference** (if not provided): use the most recent commit subject,
stripping any commit-hash prefix.

**Body inference** (if not provided): compose using the exact scaffold below
(also in `.agents/skills/shared/pr-body-guide.md`). Do not invent different
section names — use these verbatim.

For `implementation`:

```markdown
- Closes #N
<!-- ⚠️  MUST BE FIRST — before any ## header -->

## Summary

<1–2 sentences, present tense>

Issues: closed <N>, opened <M>
Questions: asked <A>, filed <F>

## Decisions I made

- <one plain line per decision; **Queued:** marks a queued one, or write None.>

## Changes

- **`path/to/file.py`**: <what changed and why>

## Specs

<Spec manifest from deepen-context, verbatim>

## Docs

Docs: pending check-docs-sync

## Verification

- Targeted gate: N tests pass over M files (K new), `exit: 0`
- ruff and `pyright-changed` clean (the whole-project type check is CI's, PAD-18-027)
```

Under `## Specs`, paste the `manifest` file's contents verbatim: Phase 3b
checks the copy line by line (PRB-06). If the caller supplied no manifest,
write `Spec manifest: not provided — deepen-context was not run` rather than
omitting the section; `pr-body-lint` then fails the body (PRB-05), so an
implementation PR without one does not reach the push.

For `docs`:

```markdown
- Closes #N
<!-- ⚠️  MUST BE FIRST — before any ## header -->

## Summary

<1–2 sentences>

## Decisions I made

- <one plain line per decision; **Queued:** marks a queued one, or write None.>

## Changes

- **`path/to/file.md`**: <what changed>
```

The `Closes #N` bullet **must be the very first line** of the body string
passed to `gh pr create --body`. If it ends up after a `##` header, GitHub
will not link the issue in the sidebar and triage will flag a FAIL.

### 1c — Docs placeholder (implementation PRs)

Every implementation or bug-fix PR body carries a `Docs:` line (PD-03-013;
scope defined in `.agents/skills/shared/pr-body-guide.md` § "Implementation PR
rules"), whether the body was inferred above or supplied by the caller. Apply
this whenever `type` is `implementation` (passed or inferred) **or** the
closed issue is a `Task`, `Feature`, or `Bug` — a skill-only or docs-only PR
that closes a Task is still in scope — **or** the diff changes a workflow or
tooling file and no maintainer-facing doc (the path lists in `pr-body-guide.md`
§ "Implementation PR rules"; `pr-body-lint` reports such a body with no
`Docs:` line as PRB-12, PD-03-014):

```bash
bash .agents/skills/shared/query-issue-type.sh <ISSUE_NUMBER> \
  | jq -r '.data.repository.issue.issueType.name'
```

If the body has no line beginning `Docs:`, insert this section immediately
before `## Verification` (or at the end of the body if there is no
Verification section):

```markdown
## Docs

Docs: pending check-docs-sync
```

A caller-supplied `Docs:` line is left as written. The placeholder is not a
final value: the caller runs `check-docs-sync` after the push and replaces it
with one of the final forms in `.agents/skills/shared/pr-body-guide.md`
§ "Implementation PR rules". A `docs` PR that closes no Task, Feature, or
Bug issue carries no `Docs:` line, unless it changes a workflow or tooling
file and no maintainer-facing doc: then it carries the placeholder too, and
its final form names the follow-up docs issue or says why no maintainer doc
needs the change (PRB-12, PD-03-014).

### 1d — Spec-amended placeholder (any PR type)

```bash
bash .agents/skills/shared/spec-amendments.sh origin/main
```

Exit `2` is a load error (bad ref, unreadable spec file): stop and report it;
it is not "no amendment". Exit `0`: add nothing. Exit `1`: the diff changed or
removed a `statement:` or
`priority:` in `specs/`, so the body MUST carry a `## Spec amended` section
(`.agents/skills/shared/pr-body-guide.md` § "Spec amended"). If the body has
none, insert this placeholder immediately after `## Specs` (after `## Changes`
on a docs PR), one `### <ID>` block per ID the script listed:

```markdown
## Spec amended

### <SPEC-ID>

- Before: <TODO — the statement or priority as it stood on main>
- After: <TODO — the statement or priority as now written>
- Reason: <TODO — why; and whether it changes what the requirement obliges>
```

The placeholder is not a final value. The caller fills every `<TODO>` from the
diff (`git diff origin/main..HEAD -- specs/`) before the session ends;
`pr-triage` FAILs a body that still contains one. A change to what a requirement
obliges needs the user's approval first (see `notes/agentic-workflow.md`
§ "Spec Text Conflicts With Code"), not a filled-in section alone.

---

## Phase 2 — Freshen Branch

Bring the task branch current with `origin/main` by cherry-picking its commits
onto a fresh branch rooted at `origin/main`. This avoids the git sequencer
duplicate-pick bug that `git rebase` triggers on large single-commit branches.

```bash
bash .agents/skills/shared/freshen-branch.sh
```

### Exit codes

| Code | Meaning | Action |
|------|---------|--------|
| `0`  | Branch freshened (or already current) | Proceed to Phase 3 |
| `1`  | Cherry-pick conflict | Run Phase 3, then open a draft PR with `needs-rebase` label (see Phase 4) |
| `2`  | Unexpected error | Stop and investigate |

A clean freshen leaves `build`'s pre-push review standing: the post-push
triage measures its delta on the branch's own lines, so the new base adds
nothing to it. A conflict sends that triage back to a full run, because the
resolution came after the review (PAD-07-008).

---

## Phase 3 — Post-Freshen Validation

Run the appropriate suite based on PR type:

**Docs PR** (`type: docs`):

```bash
# Linters only — no Python changed. Each tool reads its scope from config.
# ruff over the repository, pyright on the changed files: the whole-project
# pyright run is CI's (PAD-18-026, PAD-18-027). pyright-changed goes through
# run-if-changed.sh, so Phase 3c reuses the pass.
G=.agents/skills/shared/run-if-changed.sh
uv run ruff check && uv run ruff format --check
"$G" pyright-changed-main vultron/ test/ pyrightconfig.json uv.lock -- uv run pyright-changed
```

If any linter fails, fix the failure, stage, and amend the relevant commit
before proceeding. Do not open a PR with lint failures.

**Implementation PR** (`type: implementation`):

The linters, then the branch diff's **targeted test set** — never the full
unit or integration suite (PAD-18-001, PAD-18-008). CI runs both suites on
this push, faster than a 2-CPU slot does, and GitHub's required `CI gate`
refuses the merge until that run passes. That is also why Phase 4 opens the
PR as a draft (PAD-18-028).

```bash
G=.agents/skills/shared/run-if-changed.sh
uv run ruff check --fix && uv run ruff format
uv run ruff check && "$G" pyright-changed-main vultron/ test/ pyrightconfig.json uv.lock -- uv run pyright-changed; rc=$?; echo "lint exit: $rc"; (exit $rc)
```

ruff over the whole repository, and pyright on the branch's changed Python
files (PAD-18-026). The whole-project pyright run is CI's `lint-pyright` job,
and the required `CI gate` refuses a merge until it is green (PAD-18-027). A
pyright finding in an unchanged file, such as a caller of a changed signature,
is therefore invisible here and arrives in CI's first round; that is expected,
not a gate failure.

Stop on a non-zero `lint exit:` — a lint failure must not be masked by the
test step's status. Then the targeted set, over the freshened branch's diff
with `origin/main`:

```bash
logs="/tmp/vultron-$(basename "$(git rev-parse --show-toplevel)")"  # one set per worktree
git fetch -q origin main || { echo "fetch failed — stop and report"; exit 1; }
gate=$(PYTHONPATH= uv run targeted-tests --base origin/main --pytest); rc=$?
[ "$rc" -eq 0 ] && { eval "$gate" > "$logs-gate.log" 2>&1; rc=$?; tail -20 "$logs-gate.log"; }; printf '\nexit: %s\n' "$rc"; (exit $rc)
```

Run each block as one shell command, so `logs` is set for each line. The log
name carries the worktree's directory name because parallel sessions share
`/tmp`: a fixed name lets one session read, or overwrite, another session's
run.

The printed command starts with `run-heavy.py`, so the gate takes one of the
host's heavy-check slots, and it carries `-m 'not ci_only'`, so
integration-marked tests among the selected files still run (PAD-18-011) and
the `ci_only` tests are left to CI (TB-14-013). No diff escalates it: a path
whose reach the index cannot bound — `conftest.py`, `pyproject.toml`,
`uv.lock`, `vultron/__init__.py`, a test fixture, factory, helper or data
file — is named on stderr, and the gate is the set it could select
(PAD-18-003, PAD-18-012). The set holds only the change's own tests; CI runs
`test/architecture/`, `test/metadata/` and every other directory in full
(PAD-18-002). Paths printed as `no test maps to` are left to CI; that is
expected, not an error. A diff that maps to no test prints an `echo` that
exits 0 instead of a `pytest` command.

Read the `exit:` line, not just the tail. **This run counts as one targeted
run** in the PR's `Suite runs:` line, and the full count stays zero
(PAD-18-016). The no-test `echo` ran no test, so it is not counted: its
targeted count stays zero.

**`exit: 75` with a `run-heavy: gave up after` line in the log** means the
gate never started: every heavy-check slot on the host stayed busy for the
gate's 300 s slot wait (PAD-18-036). It found nothing, so it does not hold the
push. Do not rerun it, and do not wait for a slot. Go on to Phases 3b and 3c,
which run the remaining cheap checks (ruff and `pyright-changed` already ran
above), and push the draft in Phase 4. CI's required run tests the files the
gate would have. In the body's `## Verification` section, replace the
`Targeted gate:` line with this one:

```markdown
- Targeted gate: not run, no heavy-check slot came free in 300 s (`exit: 75`); left to CI
```

That gate is not a run in the `Suite runs:` count (PAD-18-016).

If any step fails, fix, re-validate, and continue. Do not open a PR with
failing tests or lint errors. A gate that never started is not a failing one.
See `run-tests` § "The Targeted Gate" for the command's shape and how to read
its outcomes.

### 3b — Pre-push body and spec gates (every PR type)

Run these after the gate, on the freshened branch, immediately before the
push (PAD-20-002, PAD-20-003, PAD-20-007). Write the composed body to a file
first; Phase 4 opens the PR from that same file.

```bash
# Spec rules scoped to what the branch changed: a protocol requirement whose
# verification names unmarked tests (MS-10-011), an added spec line over 88
# characters (PD-10-002), an added or reworded statement with more than one
# RFC 2119 keyword (MS-03-007), an edit to an untested protocol or
# foundation requirement's statement, priority or verification that leaves it
# without a marker (SR-05-019). Every PR type.
PYTHONPATH= uv run spec-lint --changed-since origin/main

# Implementation PRs: the manifest must resolve against the diff (SR-12-019).
PYTHONPATH= uv run spec-backstop --manifest <manifest>

# The composed body against pr-body-guide.md's mechanical rules.
PYTHONPATH= uv run pr-body-lint --body /tmp/pr-body-<issue>.md \
  --manifest <manifest>   # implementation PRs; add --closes-work-item on a
                          # docs PR that closes a Task, Feature or Bug (1c)
```

Each command must exit 0 before the push:

- `spec-lint` exit 1 names each requirement or line; fix it and amend the
  commit. Exit 2 is an unresolvable base, never a pass.
- `spec-backstop` exit 1 lists unresolved MUST groups. Resolve each per
  `deepen-context` § "Backstop": load it and check the diff against it, or
  dismiss it in `Considered, skipped` with a reason. Then update the manifest
  file and re-paste it into the body. Never write an exit status by hand.
- `pr-body-lint` exit 1 lists findings by rule ID
  (`.agents/skills/shared/pr-body-guide.md` § "Mechanical Checks"); fix the
  body file and re-run. Exit 2 is a setup error, never a pass.

The placeholders this skill writes (`Docs: pending check-docs-sync`, `<TODO>`
in `## Spec amended`) pass at this stage; the caller's final-stage run after
`check-docs-sync` refuses them (PAD-20-005).

### 3c — CI mirror (every PR type)

Run CI's cheap pull-request checks on the whole branch diff, last, right before
the push (PAD-18-021). The gate above does not cover them. The mirror runs CI's
generated-file sync, front matter, ADR index, spec-lint, Markdown and workflow
checks — the ones that answer in a few minutes — on whatever PR type this is,
and pyright on the branch's changed files. It runs none of CI's expensive
checks: whole-project pyright, the spec-corpus suite, the guard tests and the
site build are CI's, and the required `CI gate` judges the jobs that run them
(PAD-18-023, PAD-18-031). The tree must be clean: commit every fix from Phases
3 and 3b first.

```bash
logs="/tmp/vultron-$(basename "$(git rev-parse --show-toplevel)")"  # one set per worktree
timeout -k 30 5400 uv run prepush-ci-mirror --base main > "$logs-mirror.txt" 2>&1; rc=$?; cat "$logs-mirror.txt"; printf '\nexit: %s\n' "$rc"; (exit $rc)
```

Do not wrap the mirror in `run-heavy.py`. No check it still runs is heavy
enough to need a per-host slot — PAD-18-023 made all four of those CI's — so
wrapping it would only make this step queue behind another agent's suite for
nothing. The honest run is a few minutes. The 5400-second ceiling stays a
backstop well above that: each check runs under its own `--timeout` (1200 s)
over `--jobs 4`, so a run where several hang needs room above the sum of their
trips before the ceiling is what ends it. A SIGTERM from the ceiling stops
every running check (#5947).

Read the `exit:` line. `0` lets the push go. `1` means a `FAIL`, `NO-VERDICT`
or `UNAVAILABLE` line: fix each `FAIL` (its `log:` path holds the output), commit,
and rerun. `NO-VERDICT` is not a finding: the check's environment stopped it
before it judged the diff (a `--timeout` trip, a kill with no output, or no
heavy-check slot), and its reason names the remedy. Rerun it once as the reason
says, with `--timeout <seconds>` for a trip (#5735). If it still has no verdict,
run that check's command alone, then pass `--skip <id>` and give the command
and its result in the PR body. `UNAVAILABLE` means the check's tool is not
installed, as with `actionlint` in the devcontainer. Run that check some other
way, then pass `--skip <id>` and say in the PR body how it was satisfied. `2` is
a setup error
(dirty tree, unknown base), never a pass. `NOT-TRIGGERED` and `N/A` lines are
checks CI would not run on this diff, or that need the PR number.

---

## Phase 4 — Push and Open PR

### Happy path

```bash
git push -u origin HEAD

gh pr create --repo CERTCC/Vultron \
  --head "$(git branch --show-current)" \
  --base main \
  --draft \
  --title "<title>" \
  --body-file /tmp/pr-body-<issue>.md \
  --label "<labels>"
```

Capture and return the PR URL emitted by `gh pr create`.

**`--draft` on every implementation PR** (PAD-18-028). Phase 3 ran no full
suite, so when the branch is first pushed nothing has yet tested all of it;
the draft state says so to a human reader, and the Issue stays
`In Progress` until the draft is marked ready (PAD-16-008). Drop `--draft`
only for a docs PR, which has no suite to wait for (PAD-18-010), and never for
a body that carries a `**Queued, holds this PR:**` item: that PR waits for the
maintainer's answer (PAD-21-008, `deciding-and-queuing.md` § 7, whose check
counts held items).

**The draft does not stay one.** `pr-ship` marks it ready for review once
CI's run on its head has finished and passed — that is an obligation, not an
option, so a green PR cannot sit in draft (PAD-18-029) unless its body
carries a held item (PAD-21-008). Report the PR as a
draft when you return the URL, and name `pr-ship` as what moves it: a caller
that stops here leaves the Issue `In Progress` and the PR unmergeable, since
GitHub refuses to merge a draft.

Always push with `-u` to the named remote `origin`. Without `-u` the branch
gets no upstream, so every later bare `git push` fails ("has no upstream
branch"). Never push to a token-embedded URL: with `-u`, git would record that
URL — token included — as the branch's remote in `.git/config` (#3893).

### Draft-with-conflict path (unresolvable conflicts)

If Phase 2 exited with code `1` (cherry-pick conflict): run Phase 3 on the
un-freshened branch first — the first-push gate applies to this push too
(PAD-18-001), and no other skill runs a test of its own before it
(PAD-18-017). Then push the branch as-is with the same
`git push -u origin HEAD`, and add the `needs-rebase` label to the draft per
[REFERENCE.md](REFERENCE.md) § "Conflict PR template". The PR is already a
draft on the happy path; the label is what says *why* this one cannot be
marked ready yet.

---

## Constraints

- **Never push before freshening.** The `freshen-branch.sh` step in Phase 2 is
  mandatory and must run immediately before the push in Phase 4.
- **Never open a PR with lint failures or a failing targeted gate.** A gate
  that gave up waiting for a heavy-check slot (`exit: 75`) never ran; it does
  not hold the push (PAD-18-036, Phase 3).
- **Never open an implementation PR without `--draft`** (PAD-18-028), and
  never run `gh pr ready` here: nothing has tested the whole branch yet.
  `pr-ship` marks it ready once CI's run on its head passes (PAD-18-029).
- **Never run the full unit or integration suite** (PAD-18-008). Phase 3's
  gate is the linters plus `targeted-tests`.
- **Never push past a failing Phase 3b gate** (`spec-lint --changed-since`,
  `spec-backstop --manifest`, `pr-body-lint`).
- **Never push past a failing Phase 3c mirror** (`prepush-ci-mirror`).
- **Callers own `archive-history`.** This skill does not call it.
- **Every implementation PR body gets a `Docs:` line** (Phase 1c). This skill
  writes the placeholder; it never runs `check-docs-sync` itself.
- If called from another skill, a dirty working tree is a hard stop, not a
  prompt — callers must arrive with a clean tree.
