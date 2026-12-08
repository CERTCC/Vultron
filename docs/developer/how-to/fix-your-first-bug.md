---
stakeholder_type: [project-contributor]
---

# How to fix your first bug

Use this guide when you've encountered a bug in Vultron and want to fix it following the test-first discipline.

## Overview

Vultron provides a `bugfix` skill that investigates a bug before it changes any code.
It posts what it found and the fix it will make, then proceeds, so you can correct it while it works.
This guide walks you through the workflow.

**When to use the bugfix skill**: Whenever you encounter reproducible misbehavior in the running system (tests, demo, protocol handling).

**When NOT to use it**: For speculative refactoring, optimization, or features (use the `build` skill instead).

## The workflow at a glance

1. **Identify** — Find or create an issue, claim it
2. **Investigate and brief** — The skill investigates, posts its plan, and proceeds
3. **Test-first** — Write a failing test that reproduces the bug
4. **Implement** — Fix the bug with minimal scope
5. **Validate** — Run linting, formatting, and full tests
6. **Finalize** — Archive progress, open PR

Most of these steps are handled by the `bugfix` skill; this guide focuses on the decisions *you* make at each step.

## Get started

Invoke the bugfix skill:

```bash
copilot bugfix
```

If you have an issue number in mind, give it to the skill. Otherwise, the skill will list open bugs for you to pick from, or let you create a new one.

## Phase 1: Identify (the skill does this)

The skill will:

- Fetch the issue and read its description
- Summarize the bug (title, symptoms, likely files)
- Claim the issue so others know you're working on it

Skim the summary to confirm you're fixing the right bug. If it doesn't match what you expected, tell the skill to pick a different one.

## Phase 2: Investigate and brief (the skill does this)

The skill investigates before it asks you anything.
It reproduces the symptom, traces the root cause, and searches nearby files for the same bug.

It then posts a briefing in the session and as a comment on the issue:

- what is broken, and where it reproduced the problem
- why it happens
- other places with the same bug
- the fix it will make, and the test that proves it
- the requirements that apply
- anything it queued for you

The skill does not wait for you to approve the briefing.
It starts on the fix straight away.
Read the briefing while it works, and interrupt if it is wrong.
You can point it at a different area, or narrow the scope so that some places are filed as separate bugs.

The skill asks you only about a gap in its plan that the issue does not settle.
For example, a fix that does more than the issue asks, or that changes what other participants receive.
It builds its recommended choice and lists the gap under "Decisions I made" in the pull request.
It waits for your answer only when a "no" would throw away most of the fix.

## Deciding where the bug is

Bugs live in different layers. Your decision tree:

### Is it a parsing or serialization issue?

**Symptoms**: Malformed AS2 input causes crashes, or valid input produces wrong output format.

**Layer**: Wire layer (`vultron/wire/as2/`).

**Test pattern**: Create an AS2 activity JSON or dict with edge-case values (missing fields, wrong types, boundary values). Invoke the extractor or parser;
verify it fails cleanly or produces the correct domain object.

**Example stub**:

```python
def test_malformed_activity_missing_actor():
    """Verify parser rejects activity without actor."""
    malformed = {
        "type": "Accept",
        "object": {"type": "Offer", "id": "..."},
        # "actor" field intentionally missing
    }
    with pytest.raises(ValidationError):
        VultronActivity.model_validate(malformed)
```

### Is it a state machine or use-case logic issue?

**Symptoms**: Wrong state transition, incorrect condition checked, or expected side-effect didn't happen.

**Layer**: Core layer (`vultron/core/`).

**Test pattern**: Create the relevant domain objects (Case, Embargo, Report), trigger the use-case or behavior-tree, and verify the resulting state or database record.

**Example stub**:

```python
def test_embargo_lifecycle_owner_transitions():
    """Verify embargo owner can only transition from ACTIVE to REVISE."""
    embargo = Embargo(...)
    embargo_bt = create_embargo_bt(embargo, ...)
    # Set blackboard with embargo_id, trigger_actor (owner)
    assert embargo_bt.tick_once() == py_trees.common.Status.SUCCESS
    # Verify embargo moved to REVISE
    updated = dl.load(Embargo, embargo.id)
    assert updated.state == EmbargoStatus.REVISE
```

### Is it a database or data layer issue?

**Symptoms**: Data doesn't persist, wrong data is returned, or constraint violations occur.

**Layer**: Adapters (`vultron/adapters/driven/`).

**Test pattern**: Call the DataLayer methods directly with test objects; verify the database state before and after.

**Example stub**:

```python
def test_datalay_save_case_with_valid_attachments(dl):
    """Verify case with attachments persists correctly."""
    case = VulnerabilityCase(...)
    dl.save(case)
    loaded = dl.load(VulnerabilityCase, case.id)
    assert loaded.vul_title == case.vul_title
    assert len(loaded.attachments) == len(case.attachments)
```

### Is it an HTTP or API routing issue?

**Symptoms**: POST to inbox returns wrong status, wrong handler gets invoked, or response format is incorrect.

**Layer**: Adapters (`vultron/adapters/driving/fastapi/`).

**Test pattern**: Use FastAPI's test client to POST to the endpoint; verify the response and any side-effects (database changes, background tasks submitted).

**Example stub**:

```python
def test_inbox_post_accept_activity():
    """Verify POST /inbox accepts Accept activity and returns 202."""
    app = create_app()
    client = TestClient(app)
    activity = {...}
    response = client.post("/inbox", json=activity)
    assert response.status_code == 202
```

### Is it a multi-layer integration issue?

**Symptoms**: Works in isolation but fails in end-to-end scenarios (demo, integration tests).

**Layer**: Multiple layers; use integration tests.

**Test pattern**: Mark the test with `@pytest.mark.integration`. Instantiate a real app with test data; trigger a workflow; verify the result.

**Run the test**:

```bash
uv run pytest -m "" -n auto --tb=short > /tmp/last-test-run.log 2>&1; rc=$?; tail -5 /tmp/last-test-run.log; echo "exit: $rc"; (exit $rc)
```

The `-m ""` flag includes integration and `ci_only` tests (CI runs all of them).

## Write your failing test first

Do **not** implement the fix before the test exists.

1. Create a test file in the `test/` directory mirroring the source layout.
2. Write a test that reproduces the bug. It should **fail** before you fix it.
3. Run the test to confirm it fails:

   ```bash
   uv run pytest test/path/to/test_file.py::test_your_bug -v
   ```

4. Only once the test fails, implement the fix.

**Why test-first?**

- Confirms you understand the bug (if your test doesn't fail with the current code, you may have misunderstood)
- Ensures your fix works (the test passes after the fix)
- Prevents regressions (the test catches it if the bug comes back later)

## Implement the fix

Once the test fails and the skill has posted its briefing:

1. Modify **only** the code needed to make the test pass.
2. Follow all Vultron conventions for naming and layer-specific rules. See [How to find your way around the codebase](find-your-way-around.md) for guidance on architecture layers and file organization.
3. Do not pursue incidental bugs you discover — file them separately and focus on this one.

## Before you open a PR

Run these checks **in order**:

### 1. Format your code

```bash
uv run ruff format
```

### 2. Run linters

```bash
uv run ruff check
uv run pyright-changed
```

If any checks fail, fix them and reformat.
`pyright-changed` type-checks the files you changed and the test files that import them; CI's `Lint (pyright)` job checks the whole project (PAD-18-027).

### 3. Run the test gate

Run the gate the pipeline runs — the test files `targeted-tests` derives from your diff:

```bash
(
  logs="/tmp/vultron-$(basename "$(git rev-parse --show-toplevel)")"
  git fetch -q origin main || { echo "fetch failed — stop and report"; exit 1; }
  gate=$(PYTHONPATH= uv run targeted-tests --base origin/main --pytest); rc=$?
  [ "$rc" -eq 0 ] && { eval "$gate" > "$logs-gate.log" 2>&1; rc=$?; tail -20 "$logs-gate.log"; }; echo "exit: $rc"; (exit $rc)
)
```

Keep the outer `( … )` when you paste it.
A failed fetch must stop the gate rather than let it run against a stale base, and inside a subshell `exit 1` ends the gate instead of closing your terminal.

No local gate runs the whole unit or integration suite (PAD-18-003, PAD-18-008).
CI runs both on your pull request, and the `CI gate` check that GitHub requires before a merge waits for them.
That holds for a change under `vultron/demo/` or `test/demo/` too: CI runs those tests — `demo-integration.yml` and `demo-verdict.yml` for the first, `python-app.yml`'s `rest` part for the second — and the gate's `-m 'not ci_only'` keeps a selected integration test in (PAD-18-011).
`demo-verdict.yml` is the one that fails when your change moved what a scenario records or checks; if the move is deliberate, it takes the `demo-verdict-change` label.
If you want the whole suite anyway, by hand, see [How to run maintainer tests](run-tests.md).

Read the `exit:` line first — it is the verdict; the tail is only detail.

### 4. (Optional) Format markdown if you updated docs

Pass the Markdown files you changed:

```bash
./mdlint.sh docs/example.md
```

## Troubleshooting

### Test hangs indefinitely

**Likely cause**: Async code not properly awaited or event loop not resolved.

**Solution**:

- Ensure all `async` functions are awaited in tests
- Check for `pytest-asyncio` markers if using async fixtures
- A hanging test fails at its per-test timeout with `Failed: Timeout`, which names it; read its stack trace in the log
- Use `pytest` `-v` flag to see which test is hanging, then inspect it

### Test fails with "blackboard key not found" or random failures

**Likely cause**: Behavior tree blackboard is shared between tests (global state), and a node left a key behind.

**Solution**: Do not add a clearing fixture of your own.
The root `test/conftest.py` already clears `py_trees.blackboard.Blackboard.storage` and the blackboard's client registry before and after every test (`clear_py_trees_blackboard`).
If a test still sees a stale key, the leak is inside one test: a node that writes its output key only on some paths breaks BT-17-003, which requires it to write `None` on a no-op path.

### Data layer test fails with "constraint violation"

**Likely cause**: Test is reusing an ID or violating a unique constraint.

**Solution**:

- Use unique IDs per test (e.g., UUIDs, or `test_case_id_<test_name>`)
- Check for leftover data in the test database; use a fresh SQLite instance per test

### Test passes locally but fails in CI

**Likely cause**: CI runs integration tests; your bug is in a demo or multi-layer scenario.

**Solution**: Read the failing CI job's log for the test that failed, then reproduce that test locally with the marker enabled:

```bash
uv run pytest -m "" -n auto --tb=short > /tmp/last-test-run.log 2>&1; rc=$?; tail -5 /tmp/last-test-run.log; echo "exit: $rc"; (exit $rc)
```

This is a diagnostic for a red CI run, not a step you take before pushing.
CI is the authority for the whole suite, and GitHub's required `CI gate` check refuses the merge until it passes.

If tests still pass locally, check for timing or environment differences (CI uses Python 3.14; your local interpreter may be newer).

## Finalizing (the skill does this)

Once all tests pass, the bugfix skill will:

1. Archive a history entry recording the bug and fix
2. Ask you to open a PR
3. Suggest commit message and PR title

Follow the skill's guidance. Your PR is now ready for review.

## Next steps

- Monitor your PR for review feedback
- If changes are requested, make them on the same branch
- Once merged, the fix is live in the next release

See also:

- [How to run tests](run-tests.md) — Test execution details
- [How to run linters and formatters](run-linters-and-formatters.md) — Full linting workflow
- [How to find your way around the codebase](find-your-way-around.md) — Codebase organization and key files
