---
title: Devcontainer and Toolchain Pitfalls
status: active
kind: guidance
description: >
  Environment-level pitfalls specific to this devcontainer: why every tool must
  run under `uv run`, why the image exports no `PYTHONPATH` and what to do in
  a container built before that fix, the `UV_NO_SYNC=1`
  workaround for a root-owned venv, the hooks that keep the launch checkout on
  `origin/main` and the question checker reading `main` itself, why an editor
  diagnostic is unverified until `pyright-changed` runs in the file's worktree,
  running `ruff`
  bare, why every heavy local
  check goes through the per-host `run-heavy.py` lock and where its slots file
  lives, why a gate that gave up waiting for a slot does not hold a push,
  the hanging
  `actionlint` hook, pushing to `origin`
  with `-u` rather than a token URL, the HTTP/2 push that never gets a reply,
  the `.claude/skills` symlink to `.agents/skills`, and the CodeQL name
  patterns an agent may dismiss.
related_notes:
  - notes/docker-build.md
  - notes/git-workflow-pitfalls.md
  - notes/parallel-development.md
  - notes/lint-tooling.md
  - notes/case-bootstrap-trust.md
  - notes/structured-logging.md
  - notes/demo-scenario-authoring.md
  - notes/testing-pitfalls.md
related_specs:
  - specs/tech-stack.yaml
  - specs/parallel-development.yaml
---

# Devcontainer and Toolchain Pitfalls

## Always Use `uv run <tool>`

Bare entry points resolve against the baked image, not the mounted working tree
(#1460).

## The Image Exports No `PYTHONPATH`; Rebuild if `$PYTHONPATH` Is `/app`

The devcontainer image MUST NOT export `PYTHONPATH`. Each checkout's editable
install already maps `vultron` to that checkout; an exported `PYTHONPATH=/app`
outranks it for every console script and script-path run, so hooks, tests and
`spec-dump` in a worktree silently check `/app`'s code instead (#5571).
`test/architecture/test_hook_vultron_resolution.py` guards the image always, and
the live environment only when run in a worktree: from `/app` itself the stale
path still names the running checkout, so that check passes.
A container built before that fix still exports it: if `echo $PYTHONPATH`
prints `/app`, rebuild with `./start-dev.sh <slot> --rebuild`. Until then,
prefix `uv run` and worktree `git commit` with `PYTHONPATH=`; the prefixes in
skills do exactly this and are a no-op in a rebuilt container. In such a
container a worktree hook failure wears two faces, and neither names the cause:
a stale-artifact report for a file that is in sync, and a `ModuleNotFoundError`
for a module the worktree has but `/app` does not. Re-run the hook's own command
with `PYTHONPATH=` before believing either (#5532).
A test's child Python process takes its environment from `child_env()`
regardless ([testing-pitfalls](testing-pitfalls.md) § "A Child Python
Process Gets Its Environment From `child_env()`").

## The Launch Checkout Follows `origin/main` by Hook

Read `main` from `origin/main`, never from a working tree. Every session starts in
the launch checkout (`$CLAUDE_PROJECT_DIR`, `/app` in a slot), and anything reading
its tree — `spec-dump`, `targeted-tests`, a grep — reads that tree's commit, which
nothing but these hooks moves (#6866). `.claude/settings.json` runs
`vultron/metadata/main_checkout.py` at `SessionStart`, at `UserPromptSubmit` and
before the `ask_check` hook on `AskUserQuestion`. It fast-forwards only a checkout that
is on `main`, has no staged or unstaged change and no merge in progress, whose `main` no
other worktree has checked out (the host may share `.git`), and that `origin/main`
contains; otherwise it prints why and changes nothing. It never overwrites an untracked
or ignored file, and runs `git` with no automatic `gc`, which would run `git worktree
prune` on the shared `.git`. A checkout on another branch is never moved: `orient-agent`
reports one whose PR has merged, and the user switches it. A `main-checkout: ... was not
moved` line means the checkout is still behind: read `git show origin/main:<path>` or a
worktree instead, and tell the user why it stays. The question checker's premise reader
never reads a working tree: it reads a `git archive` snapshot of `origin/main`
(`ask_check/main_tree.py`).

## An Editor Diagnostic Is Unverified Until `pyright-changed` Confirms It

An editor diagnostic on a file is unverified until
`PYTHONPATH= uv run pyright-changed`, run in that file's worktree, reports it;
report only what pyright confirms. Claude Code starts one `pyright-langserver` per
session, rooted at the launch checkout, and no config change fixes what it reports
(#6866, #7060):

- **Imports resolve against the launch checkout.** The venv's editable install is a
  setuptools import-hook finder, which pyright cannot follow, so a `vultron` import
  resolves only through the server's root. An `executionEnvironments` root must be a
  literal path, never a glob such as `/tmp/wt-*`, so a tracked config cannot name
  worktrees that come and go. A name new on a worktree's branch is "unknown".
- **The index is the one from server start.** The server does not re-read files
  that `git` changes on disk, so even after the launch checkout moves, it answers
  from the old tree until the session restarts: after a fast-forward it still put
  `path_preferences` at its old line and found no `EMBARGO_OUTLIVE_ALLOWANCE`.

## `uv run` Fails With "Permission Denied": Rebuild, or `UV_NO_SYNC=1`

A root-owned `.venv` makes `uv run` fail at its pre-run sync. Rebuild the image
with `./start-dev.sh <slot> --rebuild`. If you cannot rebuild, prefix the command
with `UV_NO_SYNC=1`, which skips only the sync and is safe because the venv is
already built (#2713).

## Run `ruff` Bare

Run `ruff check` and `ruff format` with no path operands. Their scope is declared
once in `[tool.ruff]` in `pyproject.toml` (IMPLTS-07-021), so a hand-picked path
list silently diverges from what the hook and CI check. The `ruff` pre-commit
hook checks only staged files and is fast, so a commit needs no long timeout.
pyright is not a hook: `run-linters` runs `pyright-changed` on the branch's
changed files through `.agents/skills/shared/run-if-changed.sh`, and CI alone
runs it over the whole project (PAD-18-026, PAD-18-027).

## Run Every Heavy Local Check Through the Per-Host Lock

A command that starts many processes or uses much memory runs through
`uv run python .agents/skills/shared/run-heavy.py`: `pytest -n auto` and the
site build. Neither `pyright` nor `merged-tree-tests` is on the list: the local
step runs pyright on the changed files only, which takes seconds, CI's
`lint-pyright` job owns the whole-project run (PAD-18-026, PAD-18-027), and a
base overlap now runs no local test (PAD-18-024). Every slot container on a
host shares one Docker VM, and each such command sizes itself to its own
container without seeing the others, so concurrent runs end in memory kills
and per-test timeouts (#5947). The 6-CPU slot cap is a ceiling, not a reserved
share (ADR-0221); the lock adds the missing limit on how many heavy checks run
at once.

- **Where it lives.** Slot lock files `heavy-<i>.lock` in
  `/home/vscode/.data/locks/`, inside the `${MAIN_NAME}-data` named volume every
  slot mounts. A named volume belongs to one Docker engine, so every slot on a
  host shares the lock and each host has its own.
- **How many slots.** `start-dev.sh` writes N to
  `/home/vscode/.data/locks/slots` each time it creates or attaches to a slot:
  the VM's CPUs divided by `SLOT_CPUS`, at least 1, or `HEAVY_SLOTS` when set.
  It is a file rather than an environment variable so running slots see a new
  value. With no readable file the wrapper uses 2.
- **Placement.** Put it before `timeout -k 30 1800`, never inside it, so waiting
  is not charged to the run; in a memoized command put it after
  `run-if-changed.sh ... --`, so a skip never waits. The printed
  `targeted-tests --pytest` command takes a slot itself. Do not wrap
  `prepush-ci-mirror`: PAD-18-023 left it no heavy check, so a wrapper would
  only make it queue behind another slot's suite for nothing.
- **A busy host does not hold a push.** The printed gate waits at most 300 s
  for a slot (`GATE_SLOT_WAIT`), then exits 75 with a `run-heavy: gave up
  after` line and no test run. Push once the cheap checks pass, and say in the
  PR body that the targeted gate was left to CI: a gate that never started
  found nothing, and CI's required run answers sooner than the queue
  (PAD-18-036, #7176).
- **A new host** needs nothing beyond `start-dev.sh`. Check the Docker VM's CPU
  allocation, since N is derived from it, and set `HEAVY_SLOTS` on the attach
  if the default does not suit the host.

## The `actionlint` Hook Hangs: `SKIP=actionlint`

`.pre-commit-config.yaml` pins `actionlint` as a **golang** hook, and the
devcontainer has neither Go nor Docker nor a route to the Go download servers, so
the hook hangs instead of failing (ISSUE-2627). Use `SKIP=actionlint git commit`
**only** when the commit touches no `.github/` workflow YAML; when it does, get
the lint some other way. A durable fix needs a preinstalled `actionlint` binary
and a `language: system` hook.

For the same reason, `prepush-ci-mirror` reports `UNAVAILABLE actionlint` on a
branch that changes a workflow, and that blocks the push. Lint the workflow
another way, then rerun with `--skip actionlint` and say in the PR body how it
was linted (PAD-18-021).

The way that works here is the PyPI wheel, which ships the compiled binary, so
it needs no Go toolchain and no Go download server:

```bash
uvx --from actionlint-py actionlint -no-color -oneline
```

No path arguments, as CI's job runs it: it finds every workflow itself. The
wheel builds in a second or two and the lint takes about one. `shellcheck` is
not installed, so `run:`-block shellcheck is the one part only CI's job covers;
say that in the PR body beside the `--skip actionlint` (#5949). This is a
one-off tool run, not a dependency: do not add it to `pyproject.toml`.

## Push With `git push -u origin HEAD`, Never to a Token URL

The credential helper (`!/usr/local/bin/gh auth git-credential`) works here, so
no token belongs in the URL. Without `-u` the branch gets no upstream and every
later bare `git push` fails; adding `-u` to a token URL would write the token
into `.git/config` (#3893). `-u origin HEAD` also handles a branch created from
`origin/main`, which `push.default=simple` would refuse for the name mismatch.

If a push fails with `gh: not found`, do **not** run `gh auth setup-git`:
`~/.gitconfig` is bind-mounted read-only. Override the helper for one command.
The empty first value clears the configured helper, and the single-quoted `'!'`
avoids history expansion:

```bash
git -c credential.https://github.com.helper= \
  -c credential.https://github.com.helper='!'"$(command -v gh)"' auth git-credential' \
  push -u origin HEAD
```

## `git push` Hangs After "Writing objects": Force HTTP/1.1

If the push prints `Writing objects: 100% ... done.` and then hangs while
`git fetch` still answers, the HTTP/2 `git-receive-pack` POST is getting no
reply. Retry over HTTP/1.1, which completes in seconds (#3905):

```bash
git -c http.version=HTTP/1.1 push -u origin HEAD
```

Raising `http.postBuffer` does not help: the upload has already finished.

## `.claude/skills` Is a Symlink: Edit Only `.agents/skills`

`.claude/skills` is a symlink to `../.agents/skills`, so there is one copy of each
skill. Edit the `.agents/skills/...` path: editing "both copies" applies the same
edit twice (duplicating an insertion), and a new file needs no linking step. Git
tracks only `.agents/`, so paths written for tooling use `.agents/` (ISSUE-3482).

## CodeQL Flags Names, Not Behaviour

Some CodeQL queries (for example `py/clear-text-logging-sensitive-data`) judge a
value by the name it travels under. A name containing one of these words draws
the query whatever the value holds:

- **Reads as trusted or safe**: `trusted`, `secure`, `internal`, `authenticated`,
  `verified`, `safe`.
- **Reads as a secret**: `password`, `secret`, `token`, `apikey`, `private_key`,
  `auth`.
- **Reads as tainted input**: `untrusted`, `raw`, `request`, `payload`, `input`,
  `param`, `dirty`.
- **Reads as a sanitizer**: `clean`, `sanitize`, `strip`, `escape`, `validate`,
  `is_valid`.

Fix a name-pattern alert by naming the value for the role it records, not by
suppressing it (#4020). An agent may dismiss a CodeQL alert **only** when it is
such a false positive: the value is demonstrably public (an actor id, a case id,
a URL) and only a listed word drew the query. Record the reason in the
dismissal. Every other alert is fixed or escalated, never dismissed by an agent
(#4000).
