---
title: CI and GitHub Actions Workflow Authoring Pitfalls
status: active
kind: guidance
description: >
  Pitfalls when writing or reading GitHub Actions workflows and the YAML that
  drives them: PyYAML's bare `on:` key, why a split test job derives its last
  part from the other parts' claims, matrix booleans coerced to strings,
  `actionlint` and block-scalar indentation, single-quoted apostrophes, the
  mandatory `notify-failure` wiring, its one-job-per-label rule, its bot-managed
  label and its cancellation safety, the
  `timeout-minutes` every job needs and the reusable-workflow exemption, why an
  automated find-or-file lookup must not go through the search index, why a
  `GITHUB_TOKEN`-raised event other than a dispatch never triggers another
  workflow, why a script
  must use the spellings macOS's bash 3.2 understands, why a capping `head`
  behind a pipe kills its own step, why a bot-filed issue
  gets a theme but no Epic parent, why an artifact name needs the run attempt,
  why a GitHub write is retried and a label swap is split, how to read a red CI
  job correctly, why a new pull-request step must be mirrored locally or
  excluded with a reason, why a check moved from a local gate to CI needs a
  job with no `paths` filter, why the `CI gate` must be re-run after a re-run
  check, why its `types` cover every other pull-request workflow's, why it
  has no concurrency group and never judges a cancelled run over a survivor,
  how to read the red checks its log names, why the ruleset requiring the gate
  admits no bypass actor, why a new pull-request check is verified on later
  pull requests rather than its own, why a conflicting pull request starts
  no workflow at all, and why a pull-request check fetches the merge base
  rather than the whole history.
related_notes:
  - notes/testing-pitfalls.md
  - notes/demo-ci-invariants.md
  - notes/demo-ci-scenario-coverage.md
  - notes/demo-ci-diagnostics.md
  - notes/demo-scenario-tree.md
  - notes/git-workflow-pitfalls.md
  - notes/lint-tooling.md
related_specs:
  - specs/ci-security.yaml
  - specs/demo-ci.yaml
  - specs/parallel-development.yaml
  - specs/testability.yaml
  - specs/vince-shadow-data.yaml
---

# CI and GitHub Actions Workflow Authoring Pitfalls

## A Red CI Job Is Not Evidence That Its Assertions Ran

A job that dies in an earlier step (artifact download, dependency setup,
container build) never reaches pytest, so its red status says nothing about what
the tests assert. Open the log and find the failing *step* before concluding a
test is wrong or "can never pass" (CONCERN-2243). The inverse trap: an
all-skipped pytest run exits 0 and reports **green** while checking nothing.
See [notes/demo-ci-invariants.md](demo-ci-invariants.md) for reading a red
Invariant Harness job.

## A New Pull-Request Step Is Mirrored Locally or Excluded With a Reason

`prepush-ci-mirror` runs the cheap steps a `pull_request` run executes, before
each push, and accounts for every other one. A step added to a pull-request
workflow, or to a local composite action one calls, fails
`test/ci/test_prepush_ci_mirror_parity.py` until it has an entry in
`vultron/metadata/planning/ci_mirror/_registry.py`. Add a `MirrorCheck`, which
runs the step's own `run:` script when it needs no GitHub expression. Or add an
`EXCLUSIONS` entry saying why it is CI's — it cannot run locally, or it answers
no sooner there than here. PAD-18-023 names the second kind: whole-project
pyright, the spec-corpus suite, the guard tests, the site build and the checks
that read the built site. A cheap step inside one of those jobs is still
mirrored on its own key, as the recorded-page check is (PAD-18-035). Without
an entry either way the mirror would silently fall behind CI, the gap it closes
(PAD-18-022, ADR-0221).

## A Check Moved From a Local Gate to CI Needs an Unfiltered Job

The `CI gate` passes on a skipped check, and a path-filtered workflow is
skipped on a pull request outside its paths. So a check a local gate stopped
running must land on a job the gate really judges, or nothing enforces it
(PAD-18-031). That is why `guard-tests.yml` carries no `paths` filter: its
tests read Markdown, `specs/`, `AGENTS.md` and `notes/`, and a filter would
have to be the union of those inputs and would fall behind the next guard
added (PAD-18-023, #5949). `vince-data-check.yml` carries none for the same
reason: a recorded VINCE response can land in any JSON file (VSD-02-001).

## The `CI gate` Judges Every Other Check, Once

`ci-gate.yml` has no `paths` filter, so its `CI gate` job is the one check a
ruleset can require (#5942). A path-filtered job never starts on a pull request
outside its paths, and a ruleset requiring it would wait forever. The gate
waits for the newest run of every other workflow on the head commit, and passes
only when each passed or was skipped. So a new pull-request workflow needs no
ruleset change: the gate judges it.

It is unrelated to the publish workflow's "CI gate" (`deploy_site.yml`,
ADR-0171), which checks that `main`'s CI is green before a site publish.

An empty set never passes: two workflows run on every pull request, so no
other check means GitHub has not started them, and the gate ends red at its
deadline.

The gate judges once per pull-request event, so a re-run or a dispatched run
on the head commit after it finished is never judged. After any such run,
re-run the `CI gate` job too before merging. Otherwise a flaky check re-run
green leaves the gate red, and a green check re-run red leaves it green.

### A Cancelled Run Is Never the Verdict Over Its Survivor

A burst of events on one commit (Dependabot's `opened`, then one `labeled` per
label) starts several runs of each workflow, and a `cancel-in-progress` group
lets one survive. GitHub does not admit them in id order, so the newest run by
id can be the one the group cancelled. Two rules follow (PR #6209):

- `ci-gate.yml` has no `concurrency` block. The ruleset judges one `CI gate`
  check run per commit, not always the survivor, so a cancelled gate blocks the
  merge; uncancelled duplicates judge the same commit and agree.
- `ci_gate.py` lets a cancelled newest run give way only to a run that was not
  cancelled and was still going when the cancelled one was created. A run that
  had already finished is stale: a timeout, a person or a re-run attempt
  cancelled the newer run, and judging the older verdict would turn the gate
  green. Other workflows keep their per-PR groups.

### The Gate's `types` Cover Every Other Pull-Request Workflow's

Because the gate judges once per event, an event that starts another workflow
but not the gate leaves the gate's earlier verdict standing over a check that
has since changed — and since the ruleset requires the gate and nothing else,
a check turned red behind a green gate is a merge GitHub admits. So a `types:`
list added to any `pull_request` workflow is added to `ci-gate.yml` too:
`edited` for `verification-debt-owners.yml` and
`ratchet-owner-close-guard.yml`, which read the body, and `labeled`/`unlabeled`
for `demo-verdict.yml`, whose verdict a label decides (#6026).
`test/ci/test_ci_gate.py` compares the gate's list with every sibling's,
defaulting an undeclared list to GitHub's `opened`, `synchronize`, `reopened`.

A red gate names what it judged, one `##[error]Red check: <name>: <conclusion>`
line per red check, so the gate's own log says which check to open instead of
leaving a reader to compare the whole check list (#5971).

### The Gate Is Required By a Ruleset No One Bypasses

Ruleset `main-3 Require CI gate` requires the `CI gate` context on `main`, from
`integration_id` 15368 (GitHub Actions) alone, with an empty `bypass_actors`
list. So a red or absent gate makes `mergeStateStatus: BLOCKED` a hard stop for
every account, the admin role every agent merges as included: a bypass list
would have left the rule advisory for exactly those merges, which is why the
sibling `main-2 Enforce CI on PRs` cannot carry this rule (#5945). That gives
the re-run caveat above teeth — an unjudged re-run now holds the merge, not just
the reader's confidence.

It sets `strict_required_status_checks_policy: false`, so a branch merely behind
`main` still does not block a merge (ADR-0221), and `BEHIND` remains a
state this repository does not produce. Emergency release is a human setting the
ruleset's `enforcement` to `disabled`, never a bypass actor.

## A New Pull-Request Check Is Verified On Later Pull Requests, Not Its Own

A `pull_request` workflow runs only on a pull request whose merge commit already
contains it: its own, and ones opened or updated after it merges. Its own pull
request therefore shows exactly one case — whichever that pull request happens
to be — and every other verdict has to be read off ordinary pull requests that
come later. So a new check destined for a ruleset needs a verification task
*after* the merge, listing the verdicts still unobserved, and the ruleset waits
on that task rather than on the pull request that added the check (#5971).

A **conflicting** pull request has no merge commit at all, so GitHub starts no
`pull_request` workflow on it — not the new one, and not any existing one. The
symptom is a pull request whose only check is a `pull_request_target`-style run
such as CodeQL, which reads as "my new workflow did not trigger" and sends a
reader hunting through `paths` and `types` that are in fact correct. Read
`mergeStateStatus` first: `DIRTY` means resolve the conflict, and every workflow
starts on the next push (#6026).

## Push-to-`main` and Scheduled Workflows MUST Wire `notify-failure`

Any workflow that triggers on `push: branches: [main]` or on `schedule:` MUST end
with the `.github/actions/notify-failure` composite action, or failures on `main`
and unattended runs go unseen. It needs two steps: one on failure (file or update
a `ci:main-failure` issue, CISEC-05-001) and one on success (close it,
CISEC-05-002).

Only one job per workflow runs that pair. The close step closes every open issue
carrying the label, so a passing job closes the issue a sibling job just filed.
When several jobs can run in the same run, the pair moves to a final `notify` job
that `needs:` all of them and keys on `needs.*.result`, as `python-app.yml` does
(CISEC-05-012, CISEC-05-013).

The job that runs the pair MUST hold `issues: write` (CISEC-02-002), or the
action's issue calls fail with 403. Grant it on the aggregate `notify` job and
keep the root at `contents: read`, as `python-app.yml` does; a single-job
workflow may grant it at the root instead.

The action deduplicates: it finds an open issue carrying both `ci:main-failure`
and the workflow-specific label, and `notify` comments on it or opens one while
`close` closes it. The `ci:main-failure` label is bot-managed (CISEC-05-005): an
`issues: labeled` workflow strips it when a human applies it, so nobody can spoof
or suppress a failure notification. `test/ci/test_workflow_failure_notification.py`
enforces the wiring.

### Cancellation Safety (CISEC-05-006)

A run cancelled by its concurrency group is not a failure on that ground alone,
but a genuine failure observed before the cancellation still files
(CISEC-05-014).

- A step keyed on **`failure()`** is already safe: it is false on cancellation.
- A step keyed on **`needs.*.result`** uses `contains(needs.*.result,
  'failure')` alone (CISEC-05-015). Adding `|| contains(needs.*.result,
  'cancelled')` files on cancellation, and adding
  `&& !contains(needs.*.result, 'cancelled')` suppresses a real failure whenever
  a newer push cancels a sibling job afterwards: the exclusion cannot tell a
  laundered failure from a real one.
- Close the laundering path at its source instead: skip artifact-consuming jobs
  when their producer was cancelled (CISEC-05-016; `notes/demo-ci-invariants.md`
  § "Separate CI Job Pattern (DEMOCI-04)").
- **Only the `close` step keeps a cancellation exclusion**, because a superseded
  run must not declare recovery either (CISEC-05-009,
  `test_close_step_does_not_close_on_cancellation`).

## Every Job Needs `timeout-minutes`, Except a Reusable-Workflow Call

Every job in every workflow MUST declare `timeout-minutes`, set well above its
observed run time (TB-14-006). An uncapped job that hangs holds a runner for
GitHub's six-hour default and reads as `cancelled`, not failed; a scheduled or
issue-triggered job hangs unseen. A step-level cap does not cover the job's
other steps, so a capped step still needs a job cap.

A job that calls a reusable workflow (`uses: ./.github/workflows/...`) cannot
carry `timeout-minutes`; GitHub rejects the key there. Cap the called
workflow's jobs instead. `test/metadata/test_gate_ceiling.py` enforces both.

## A Pull-Request Check Fetches the Merge Base, Not the Whole History

A pull-request checkout is GitHub's merge commit, whose first parent is the base
tip it merged against, so a job that diffs against the base checks out with
`fetch-depth: 2` and adds `uses: ./.github/actions/fetch-merge-base` right after
it; the action points `origin/<base>` at that parent and fetches nothing. A job
that checks out the head commit itself, or reads every branch commit rather
than the diff, calls `.github/scripts/fetch-merge-base.sh <base>`, which
deepens only as far as the real merge base, under a timeout and a retry. Do not
set `fetch-depth: 0` on a pull-request checkout: it fetches every branch's
history and every tag, and when that fetch hangs the job cap cancels it before
any test runs, which turns the `CI gate` red (#6535).
`test/ci/test_fetch_merge_base.py` fails a pull-request workflow with a literal
`fetch-depth: 0`. A `--deepen` fetch names the base tip by its id as well as by
refspec: git 2.56 drops an up-to-date ref from its wants and never deepens it.
The release, publish and tag workflows keep full history
because they read it, and so does the shared `build-site` action, whose build
must match the publish build (DOCBW-06-004).

## A Split Test Job Derives Its Last Part From the Others' Claims

The `test` job of `python-app.yml` runs the suite as matrix parts, each over a
slice of `test/`. Give each named part the paths it claims, and make the last
part select `test` while ignoring exactly those paths — never a fourth list of
directories (TB-11-002). Parts that each name their own paths drop a new test
directory in silence: no part selects it, every part is green, and nothing ran
it. `test/ci/test_python_app_test_parts.py` compares the ignores with the
claims, so a claim without its ignore (the directory runs twice) and an ignore
without its claim (it never runs) both fail.

Keep the parts inside one matrix job: `build` and `notify` reach all of them
through `needs: test`, while a part promoted to its own job id is one a
`needs:` list can omit (TB-11-003). Set `fail-fast: false`, or the first red
part cancels its siblings and a round reports one failure at a time. Rebalance
the parts from the durations CI reports, not from collected test counts — a
count is a first estimate, and the slowest part sets the round's length.

Two consequences land outside the workflow. A merge gate that looks for the
test result by name must match the **prefix** and require every declared part
(`verify-ci-gate.sh`): an exact name finds nothing, and a prefix with no count
reads one green part as a whole suite. And no test may assert over the whole
collection, because each part is its own session —
[testing-pitfalls](testing-pitfalls.md) § "A Test MUST Not Assert Over the
Whole Collection".

## A Find-or-File Lookup Must Not Use the Search Index

A step that files an issue only when none is open must find the open one through
the list-issues REST endpoint (`gh api "repos/$REPO/issues?labels=a,b"`), never
`gh issue list --label` or `gh search`. Both run a search query, and the search
index lags: it once returned nothing while a tracker was open, and a second one
was filed (#5105). Read the result through a command substitution, not
`mapfile < <(...)`, so an API error fails the step under `set -e` instead of
reading as "none open" (CISEC-05-011).

## Events Raised With `GITHUB_TOKEN` Never Trigger Other Workflows

GitHub does not dispatch events a workflow raises with its own `GITHUB_TOKEN`
(filing an issue, adding a label, pushing a commit) to other workflows, to
prevent recursion. So a bot-filed issue cannot be typed by labelling it and
waiting for `label-to-issue-type.yml`, and `gh issue create` cannot set a type.
A workflow that needs a typed issue calls
`.github/scripts/ensure-issue-type.sh <repo> <issue> <type>` on both its create
and update arms. The script resolves the type by name, applies it with
`updateIssue`, leaves a typed issue alone, and fails the step when the type does
not exist (CISEC-05-017 to CISEC-05-019). `notify-failure`,
`demo-recordings.yml` and `csaf-draft-watch-issue.sh` use it; never copy its
body into a workflow.

The one exception is a dispatch: `gh workflow run <file> --ref main` with
`GITHUB_TOKEN` and `actions: write` starts a run. Use it when an event fires on
a ref you must not run from, as `publish_after_release.yml` does for a release
tag that the Pages environment refuses (DOCBW-06-032).

## A Script Runs On The Host's bash, Which May Be 3.2

A `.github/scripts/*.sh` or `.agents/skills/**/*.sh` runs with the first `bash`
on `PATH`, and macOS still ships bash 3.2, so a bash 4 builtin exits 127 on a
contributor's host while the Linux runners stay green — the gate is then red
for a reason the diff cannot cause, which is how a real failure gets read past
([testing-pitfalls](testing-pitfalls.md) § "A Harness That Fails For The
Environment Hides Real Failures", #5698). Write the 3.2 spelling:

| Instead of | Write |
|---|---|
| `mapfile -t a < <(cmd)` | `out=$(cmd)`, then one `IFS= read -r` per field |
| `declare -A m` on numeric keys | `declare -a m` — an indexed array is sparse |
| `declare -A m` on text keys | parallel arrays, or a `case` lookup |
| `"${a[@]}"` on a maybe-empty array | `${a[@]+"${a[@]}"}` (`set -u`, pre-4.4) |
| `${v^^}` | `tr '[:lower:]' '[:upper:]'` |
| `[[ -v name ]]` | `[ -n "${name+set}" ]` |

The command-substitution form is also the one `set -e` can see: a process
substitution swallows the failure of the command inside it (§ "A Find-or-File
Lookup Must Not Use the Search Index", CISEC-05-011).
`test/ci/test_shell_script_portability.py` scans every tracked `*.sh`; it
cannot see the empty-array case, which is a question about the script's logic
rather than a construct.

## A Capping `head` Behind a Pipe Kills Its Own Step Under `pipefail`

`head -n LIMIT "$log" | head -c LIMIT` under `set -euo pipefail` exits 141 on
exactly the oversized input the caps exist for: the right-hand `head` exits at
its byte cap and SIGPIPEs the left-hand one, `pipefail` makes 141 the
pipeline's status, and `set -e` ends the shell there — inside any `{ … } >>
"$GITHUB_STEP_SUMMARY"` group, so the truncation pointer and the closing
fence are never written and the step goes red. Read it as two sequential
commands through a file instead:

```sh
head -n "$LINE_LIMIT" "$log" > "$RUNNER_TEMP/capped"
head -c "$BYTE_LIMIT" "$RUNNER_TEMP/capped"
```

Not `|| true`: that hides a real failure in the same step, and
`test/ci/_workflows.py`'s `neutering` flags it. The same shape bites any
early-exiting reader behind a pipe (`grep -q`, `head`, an `awk` with `exit`).
A test over the `run:` text cannot see it — presence of both `head` calls is
what stayed true while the behaviour broke — so the check that catches it runs
the step's own script over an oversized log and asserts the pointer landed and
the status was zero (#6026,
`test/ci/test_demo_verdict_workflow.py::test_an_oversized_diff_is_summarized_and_the_step_still_passes`).

## A Bot-Filed Issue Gets a Theme From the Filer, and No Parent

A workflow that files an issue MUST give it one `theme:` label and a
`Theme: <label> — <outcome>` line, and MUST NOT give it a parent (PAD-02-026,
PAD-02-027). Call `.github/scripts/ensure-issue-triage.sh` on both arms, after
`ensure-issue-type.sh`; it never overrides a theme a person set (PAD-02-029).
Reason: a workflow cannot calve an Epic, and a fixed Epic number (a literal or a
repository variable) breaks the step whenever that Epic closes, is rethemed or
split, or reaches GitHub's 100-sub-issue cap. The issue starts untriaged
(PAD-01-007), and `theme-fit` lists it for routing without counting it as a
finding (#5450).

## An Artifact a Later Job Downloads Needs the Run Attempt in Its Name

A re-run attempt uploads its artifact beside the earlier attempt's, under the same
name, and a download by that name can return the stale one: a re-run Invariant
Harness judged the first attempt's case log and failed a demo that had passed
(#4577). Put `${{ github.run_attempt }}` in the name, and have the consumer pick
the highest attempt not later than its own, since a consumer re-run alone keeps
its producer's earlier attempt (DEMOCI-04-008, DEMOCI-04-009).

## Retry a GitHub Write, and Never Swap Labels in One Call

GitHub sometimes answers a call with a server error that a retry clears. Wrap
each repeatable call in `retry` from `.github/scripts/retry.sh`, which is bounded.
Split a label swap into an add, then the removals: one `gh pr edit --add-label X
--remove-label Y` once removed Y, failed before adding X, and left the PR with no
size label (#4524).

## PyYAML Parses a Bare `on:` Key as `True`

PyYAML (YAML 1.1) loads a workflow's bare `on:` key as the boolean `True`, so
`wf_data.get("on", {})` is always `{}`, and a `parametrize` over it yields zero
cases: the tests SKIP instead of FAIL. Read triggers through
`test/ci/_workflows.py::triggers()`, which checks both keys (ISSUE-2184).

## Matrix Booleans Fail Differently in Job-Level and Step-Level `if:`

- **Job-level `if:`** is evaluated before the matrix expands, so `matrix` does
  not exist. The workflow fails at startup with zero jobs and no logs, which
  reads as noise rather than a regression (DEMOCI-06-004).
- **Step-level `if:`** sees `matrix`, but GitHub coerces JSON `false` to the
  string `"false"`, so `matrix.full_suite_only == false` is always false and the
  filter silently does nothing (CONCERN-2327).

Fix for both: filter before matrix expansion. The `scenarios` job in
`demo-integration.yml` runs `jq 'select(.full_suite_only == false)'` over
`.github/demo-scenarios.json` and exposes the result as a job output that the
downstream jobs expand with `fromJSON()` (DEMOCI-06-007, DEMOCI-06-008).

## Multi-Line `python3 -c` in a `run: |` Block Fails `actionlint`

A Python line indented less than the block's first content line ends the YAML
block scalar early, and `actionlint` fails with `could not find expected ':'`.
Collapse the script to a semicolon-separated one-liner, or write it to a file in
a prior step (ISSUE-2312).

## Apostrophes in a Single-Quoted YAML String

Inside a single-quoted YAML value an apostrophe must be doubled (`''`). A bare
`'s` ends the string, and the parser reports an opaque "did not find expected
key" at the apostrophe's column. Double it, or use a `>-` block scalar
(ISSUE-2393).
