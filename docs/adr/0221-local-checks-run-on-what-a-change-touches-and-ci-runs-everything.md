---
status: accepted-provisional
date: 2026-12-02
created: 2026-12-02
updated: 2026-12-02
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; ADR-0094 and ADR-0209 (the records this one consolidates);
  specs/parallel-development.yaml PAD-18; specs/tech-stack.yaml IMPLTS-07;
  Epic #6849 and its planning on 2026-12-02; Concern #6373; issues #6105,
  #6797, #6852, #6853, #6854, #6855
informed: []
supersedes:
  - 0094-ruff-replaces-flake8-isort-black.md
  - 0209-which-checks-run-locally-which-run-only-in-ci-and-when-to-merge-the-base-branch.md
stakeholder_type: [project-contributor]
---

# Local Checks Run on What a Change Touches, and CI Runs Everything

## Context and Problem Statement

Agents work Pull Requests in parallel, often several in one container, and `main` moves several times an hour.
Two records decided which checks an agent runs and where.
ADR-0094 replaced flake8, isort and black with ruff, and put each tool's scope in its configuration file.
ADR-0209 made CI the full-suite authority, kept a cheap local gate of linters plus a targeted test set, and merged the base locally only on a conflict.

Measurements taken while planning Epic #6849 on 2026-12-02 showed that the local gate still cost too much and caught too little:

- A gate that ran only the always-selected `test/architecture/` and `test/metadata/` (about 10,500 tests) took 2.5 to 6 minutes.
  A typical feature gate took 11 to 17 minutes, where CI ran the whole suite in about 4 to 5.
- Four of twelve gate logs showed a crashed worker or a timeout, because each run sized itself as if it owned the container.
- pyright caused 95 of 150 failed CI runs read, and in all 93 that could be traced to a Pull Request, every pyright error was in a file that Pull Request changed.
  pyright ran only in CI.
- mypy ran locally over the whole project in about 2¼ minutes, skipped the bodies of unannotated functions, and failed 4 of those 150 runs, each time beside a pyright failure.

This record states the two earlier decisions and the 2026-12-02 decisions as one.

Which checks does an agent run locally, which does CI run, and when does an agent merge the base into a Pull Request?

## Decision Drivers

- **Never merge on red.** Only a check that GitHub enforces may be left to CI alone (`completeness-doctrine.md`).
- **A local check earns its cost only when it answers before CI would**, and only on what the change touches.
  A local run over unchanged code repeats a CI run that is about to happen, more slowly.
- **The most frequent CI failures are mechanical and local to the change**: type errors and lint findings in the changed files.
  A check of those files takes seconds.
- **Several agents share one host and often one container.**
  A heavy local run slows every other agent there; a CI run slows none of them.
- **The cost must not grow with fan-out.** A rule that restarts work each time `main` moves gets worse as throughput rises.
- **The local gate must not drift from CI**, and one check must not be written differently in many places.
- **A gate that is configured but not run is worse than none**, because it lets drift build up unseen.

## Considered Options

1. **Local checks run on what the change touches; CI runs everything.**
2. **Keep ADR-0209's gate**: the linters, mypy and the targeted set with the always-selected directories; pyright in CI only.
3. **Run whole-project pyright locally as well as in CI.**
4. **Keep mypy beside pyright.**
5. **Run the full suites locally at the gates.**
6. **Merge the base and re-test locally whenever the Pull Request is behind or shares files with the base.**
7. **Add more pre-commit hooks** in place of a pre-push mirror.
8. **Adopt GitHub's merge queue.**

## Decision Outcome

Chosen option: **"Local checks run on what the change touches; CI runs everything"**, because it keeps the local checks that find the most frequent CI failures, in seconds, and leaves every whole-repository check to the CI run that GitHub requires.

### Decision details

1. **The rule.**
   A local check stays only when it answers before CI would, and it runs on what the change touches.
   A check is left to CI alone only when GitHub refuses a merge into the base while that check is red or has not run (PAD-18-031).
   The current lists of local and CI-only checks are in PAD-18; this record fixes the rule and its precondition, not the lists.

2. **ruff is the one linter and formatter, and runs over the whole repository.**
   ruff replaces flake8, isort and black (IMPLTS-07-017).
   A whole-tree run takes about a second, so it runs on everything, locally and in CI, with no memoization.
   Configuration lives in `[tool.ruff]` in `pyproject.toml`: rule families are selected, and each excluded rule carries a comment saying what it suppresses and why (IMPLTS-07-019).
   A finding that cannot be fixed at once is baselined as an inline `# noqa` marker citing the issue that removes it, and the selected `RUF100` fails a marker that is no longer needed (IMPLTS-07-020).
   Lint covers the whole tracked Python surface, with no `lint.exclude`; a complexity finding is refactored, not raised past `max-complexity = 10` (IMPLTS-07-008).
   `force-exclude = true` keeps the pre-commit hook, which passes file names, on the configured scope, and `ruff format` excludes Markdown so it does not rewrite fenced Python in history entries and docs.

3. **pyright is the one type checker: locally on the changed files, in CI on everything.**
   mypy is removed: its configuration, its CI job, its dependency and every reference that runs it.
   The local linter step runs `pyright-changed`, which type-checks the branch's changed Python files inside the scope `pyrightconfig.json` declares, and passes without running pyright when no such file changed (PAD-18-026).
   No local gate runs pyright over the whole project; CI's `lint-pyright` job does, on every push (PAD-18-027).
   The slice misses an unchanged file that calls a changed signature wrongly, and CI's whole-project run reports it.

4. **Scope lives in each tool's configuration file** (IMPLTS-07-021).
   CI jobs, hooks, skills and documented commands run each tool with no path operands, so every caller checks the same files.
   The one caller that passes paths is `pyright-changed`, and it passes only changed files that lie inside pyright's configured scope, so the scope is still written once.

5. **CI runs the full suites, and no local gate does.**
   No gate runs the full unit or integration suites, before the first push or after it, whatever paths the diff touches (PAD-18-003, PAD-18-008).
   A skill that hands off to `create-pr` runs no suite itself (PAD-18-017).

6. **Every local test gate is the linters plus the change's own tests.**
   The local tests are each changed module's own tests, each test file that imports a changed name, and each changed test file, with the integration marker enabled (PAD-18-002, PAD-18-011).
   Whole-repository checks, such as the ratchets and sync checks in `test/architecture/` and `test/metadata/`, run in CI in full and are not added to every local set (#6852).
   This gate runs before an implementation Pull Request's first push and on each fix commit after it (PAD-18-001, PAD-18-002).
   A Pull Request that changes no Python is gated by the linters and the mirror (PAD-18-010).
   When the paths include shared test infrastructure, whose reach no import index can bound, the gate runs what it can select, and CI's full run covers the rest (PAD-18-012).
   A fix for a CI failure outside the set adds that test's file to the gate (PAD-18-013).
   One canonical command carries the gate, so a copy cannot fall behind (#6105).

7. **A local test run takes a fixed share of the container, and a heavy test is made cheap or runs in CI only.**
   An orchestrator states how many agents share the container, and each test run sizes its workers to its share (#6797).
   Each test has a measured time and memory budget.
   An outlier is made cheap first; one that cannot be is marked to run in CI only, and local gates skip it (#6855).

8. **Every push runs the mirror of CI's cheap checks.**
   Before each push, the first included, the agent runs `prepush-ci-mirror` on the whole branch diff and pushes only on a pass (PAD-18-021).
   The mirror covers what pre-commit hooks and the local test set miss: hooks see only staged files, some guards are tests outside the set, and a Pull Request with no Python runs no tests.
   Every step a pull-request CI run can execute is either mirrored, on the diff or narrowed with a reason, or excluded in the mirror's registry with a reason, and a test fails a step that is neither (PAD-18-022).
   pyright is mirrored on the changed files.
   The heavy checks — the spec-corpus suite, the separate guard-test run, the site build and the checks that read the built site — are excluded, because CI answers them sooner (PAD-18-023).

9. **The base is merged into a pushed Pull Request locally only on a conflict.**
   A conflict is GitHub reporting the Pull Request `CONFLICTING` or `DIRTY`, or a trial merge that conflicts; files changed on both sides without a conflict are not one (PAD-18-004).
   The trial merge moves no branch and writes no worktree (PAD-18-025).
   A conflict resolution is lines an agent wrote, so its gate is the linters and the local tests for the conflicted files alone, each counted as wholly changed (PAD-18-015).
   A clean merge holds no line an agent wrote: a Pull Request GitHub reports `BEHIND` is updated on GitHub with `gh pr update-branch`, with no local merge and no local run (PAD-18-014).
   No ruleset requires a branch to be up to date with its base before a merge: the required CI gate is not strict, so being behind is not itself a reason to merge.
   No agent runs tests on an uncommitted scratch merge, because CI already tests the branch merged with its base (PAD-18-024).
   `pr-verify` defers to GitHub's reported merge state and does not compute base-tip containment itself (PAD-18-005).

10. **The merger checks only the Pull Request it is about to merge.**
    Right before a merge, the merging agent checks that Pull Request alone against the current base (PAD-18-009).
    A conflict sends it back through the review pipeline (PAD-18-018).
    A Pull Request that is `BEHIND`, or whose files the base also changed, is updated on GitHub at most once and merged only after CI passes on the updated head (PAD-18-019).
    A merge that moves the base re-checks no other open Pull Request (PAD-18-020).

11. **An implementation Pull Request is a draft until CI passes.**
    It meets the full suite first in CI, so `create-pr` opens it as a draft (PAD-18-028).
    An agent marks it ready when, and only when, CI's latest run on its head has passed (PAD-18-029).
    That first CI run is the full-suite run the local gate does not make, so it does not count against `pr-execute`'s limit on CI rounds (PAD-18-030).

12. **The trade is measured.**
    `pr-execute` records each Pull Request's local runs as `Suite runs: <N> full, <M> targeted`, counting only runs that happened (PAD-18-006, PAD-18-016).
    Velocity reporting gives, per Pull Request and by week, CI runs and failed CI runs, merges from the base, local suite runs and open-to-merge time, plus failed CI runs on `main` (PAD-18-007).
    A material rise in failed runs on `main` would mean the required gate is not holding, or the residual risk below is larger than accepted.

### Consequences

- Good, because a type error in a Pull Request's own files fails locally in seconds, where it used to cost a CI round.
- Good, because the local gate no longer pays for the whole-repository test directories or a whole-project type check on every run.
- Good, because one type checker means one set of findings and one suppression syntax to keep correct.
- Good, because every caller runs ruff the same way, over the same files, and the lint gate takes about a second.
- Good, because a finished Pull Request no longer re-runs a suite and re-waits for CI each time `main` moves, and an overlapping one is tested by CI on the exact tree it lands on.
- Good, because each test run takes only its share of the container, so several agents can run side by side.
- Bad, because a whole-repository check that the change breaks, such as a ratchet in `test/metadata/` that no changed test imports, is found by CI, a round later.
- Bad, because a caller in an unchanged file broken by a changed signature is found only by CI's whole-project pyright run.
- Bad, because the errors only mypy reported are no longer reported.
  The measured cost was 4 failed runs in 150, each also failed by pyright.
- Bad, because a **semantic** conflict between two Pull Requests that share no file is caught only by CI on `main`, after the merge.
  This is the deliberate trade; a merge queue would close it, and was set aside because the measured rate of such conflicts fell to near zero (#1863).
- Bad, because the residue of a ruff rule is baselined as in-tree `# noqa` markers, which is visible churn in a diff.
- Bad, because every push waits for the mirror.

## Validation

- PAD-18 in `specs/parallel-development.yaml` carries each gate rule with a `verification:` clause naming the skill step or command that implements it.
- `test/metadata/test_pyright_changed.py` pins the changed-file selection, and `test/metadata/test_gate_ceiling.py` fails an agent file that runs whole-project pyright, an agent file or workflow that names mypy, and a linter skill without ruff and `pyright-changed`.
- `test/metadata/test_targeted_tests.py` covers the local test set and the shared-test-infrastructure paths.
- `test/ci/test_prepush_ci_mirror_parity.py` fails a pull-request CI step that is neither mirrored nor excluded with a reason (PAD-18-022).
- `RUF100` fails a stale baseline marker (IMPLTS-07-020).
- The PAD-18-007 velocity data checks the trade: CI runs failed by pyright, open-to-merge time and local suite runs per Pull Request should fall, and failed CI runs on `main` should not rise.

## Pros and Cons of the Options

### Local checks on what the change touches, CI on everything

- Good, because the checks that stay local are the ones that find the most frequent CI failures, and they finish in seconds to minutes on a shared host.
- Bad, because a failure outside the change's own files moves from a local gate to a CI round.

### Keep ADR-0209's gate

- Good, because it is in place and needs no change.
- Bad, because the always-selected directories make even a one-line change pay for about 10,500 tests.
- Bad, because the local type check was mypy, which failed no CI run alone, while pyright, the check behind most failed runs, had no local run at all.

### Whole-project pyright locally

- Good, because it would also catch a broken caller in an unchanged file.
- Bad, because a whole-project run took 467 s on a loaded host and enough memory to starve a parallel test run, against 81 to 149 s in CI, which runs it anyway.

### Keep mypy beside pyright

- Good, because each checker reports some errors the other does not.
- Bad, because it cost about 2¼ minutes per local run, skipped the bodies of unannotated functions, and in the measured history never failed a run that pyright passed.
- Bad, because two checkers need two suppression syntaxes and two configurations kept in step.

### Run the full suites locally at the gates

- Good, because a broken change is found on the developer's machine before CI sees it.
- Bad, because the local run repeats CI's, more slowly, and the full runs were the main source of shared-host memory exhaustion.

### Merge and re-test locally when behind or overlapping

- Good, because the reviewer sees a tree merged with the latest base.
- Bad, because the files most often shared merge cleanly and say nothing about tests, yet each merge paid for a local run, and the cost is unbounded under fan-out.

### Add more pre-commit hooks

- Good, because hooks run without anyone remembering to.
- Bad, because a hook sees only one commit's staged files, and cannot see the base moving after the commit.

### Adopt GitHub's merge queue

- Good, because it tests each candidate against the tree it lands on, which closes the semantic-conflict gap.
- Bad, because it needs a `merge_group` trigger on every required workflow and does not by itself stop the local runs this record removes.

## More Information

This record supersedes, whole:

- [ADR-0094](archived/0094-ruff-replaces-flake8-isort-black.md): ruff as the one linter and formatter, the declared exclusions, the `RUF100` baseline and the scope in configuration are details 2 and 4; its mypy job has been removed.
  Its measurements of the ruleset stay in that record.
- [ADR-0209](archived/0209-which-checks-run-locally-which-run-only-in-ci-and-when-to-merge-the-base-branch.md): the rule, the CI-only suites, the mirror, the merge only on conflict, the merger's check, the draft until CI passes and the measured trade are details 1, 5, 8, 9, 10, 11 and 12; its local gate is replaced by details 3, 6 and 7.

Related:

- [ADR-0139](0139-a-fresh-agent-reviews-the-branch-before-its-first-push.md) decides the fresh-agent review before the first push.
- Each detail that cites an issue is carried out by that issue, some still open when this record was written: #6853 removes mypy and adds `pyright-changed`; #6852 drops the always-selected directories from the local test set; #6797 sizes each test run to its share of the container; #6855 sets the test budgets and the CI-only marker; #6105 makes the gate one canonical command; #6854 turns on ruff's annotation, pytest-style and performance rules.
- #5945 is the ruleset that requires the CI gate before a merge into `main`, the precondition of detail 1.

Generated spec requirements: `specs/parallel-development.yaml` PAD-18, with PAD-18-026 and PAD-18-027 amended; `specs/tech-stack.yaml` IMPLTS-07-017 through IMPLTS-07-021, with IMPLTS-07-002, IMPLTS-07-005 and IMPLTS-07-021 amended and IMPLTS-07-003, IMPLTS-07-011 and IMPLTS-07-012 retired.
