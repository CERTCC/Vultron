---
source: CONCERN-3019
timestamp: '2026-12-07T17:58:34.387419+00:00'
title: BT execution cannot distinguish a programming error from a protocol failure
type: learning
---

Theme: theme:protocol-correctness — let BT execution distinguish programming errors from protocol failures.

## Concern

`BTBridge.execute_tree` (`vultron/core/behaviors/bridge.py:469`) wraps the whole
tick loop in `except Exception` and returns
`BTExecutionResult(status=Status.FAILURE, ...)`. `BTExecutionResult` carries only
`status`, `feedback_message`, and `errors`, so a `TypeError`/`KeyError`/
`AttributeError` from broken code is **indistinguishable** from a deliberate
protocol failure. Callers then make protocol decisions from a bare `FAILURE`.

The traceback *is* logged — the bridge calls `logger.exception()` at ERROR before
returning — so this is a lost-classification problem, not a silent-swallow
problem.

## Why the obvious fixes do not work

**Deleting the catch breaks working behavior.** 28 deliberate
`raise VultronError(...)` / `raise VultronCanonicalEntryError(...)` calls inside
node code (`sync/nodes/chain.py`, `sync/nodes/canonical_entry.py`,
`sync/nodes/replay.py`) rely on this catch to become a tree `FAILURE`. It is the
intended domain-raise-to-FAILURE mechanism.

**Letting it propagate only moves the problem.**
`vultron/core/use_cases/received/sync.py:133` already wraps `_run_announce_bt` in
its own `except Exception` and re-buffers the ledger entry. Propagating from the
bridge lands the exception one frame up in a handler with the same blindness.

## Concrete harm

Two sites make a decision from an unclassified `FAILURE`:

- **`vultron/core/use_cases/received/sync.py:288`** — logs `FAILURE` at **DEBUG**.
  At the default INFO level a genuine bug leaves only the bridge's own ERROR
  line, without the caller's context.
- **`vultron/core/use_cases/received/sync.py:147`** — re-buffers the ledger entry
  for retry when the BT returns `FAILURE`. If the cause is a code bug, this is a
  retry of something that can never succeed: a programming error becomes a
  permanent redelivery loop instead of a loud stop.

No caller branches on `errors`; the two that read it
(`received/case/validate.py:130`, `received/report.py:181`) only log it.

## Structural gap underneath

The documented convention is "`update()` is the sole `try/except` in BT nodes"
(root `AGENTS.md`). That covers `update()` only — `setup()` and `initialise()`
have **no** node-level protection, which is how a port `data_type` `TypeError`
introduced in #2907 reaches the bridge in the first place. Every node-level net
sits downstream of where these failures occur.

## Test-visibility hazard

`BTTestScenario.assert_failure` (`test/core/behaviors/bt_harness.py`) asserts only
`status == Status.FAILURE`. A test asserting `FAILURE` passes just as happily when
the cause is a crash, so this class of bug stays green.

## Proposed direction

Classify rather than remove:

1. Add `internal_error: bool = False` to `BTExecutionResult`.
2. In `execute_tree`, split the handler: `except VultronError` keeps today's
   meaning; `except Exception` still returns `FAILURE` but sets
   `internal_error=True`.
3. Update the two decision sites in `received/sync.py` so an internal error is
   not re-buffered for retry and is logged at ERROR, not DEBUG.
4. Make `BTTestScenario.assert_failure` reject an internal error unless a test
   opts in via `allow_internal=True`.

Steps 1, 2 and 4 are the narrow slice being implemented now. Step 3 and the
broader question — the 78 `except Exception` blocks across
`vultron/core/behaviors/`, and whether `initialise()`/`setup()` need a node-level
net — remain open under this Concern.

## Source

Raised by the maintainer while reviewing #3018 (issue #2907). Background:
`plan/incoming/learnings/20260901-2907-port-type-error-fails-whole-tree.md`.

**Resolved**: 2026-12-07 — planning found the Concern's core addressed and its remaining work owned elsewhere.

- Classification: #3768 and ADR-0223 split every error into a refusal (`VultronRefusalError`, the sender's fault) and internal (every other error); `BTBridge` flags any non-refusal `internal_error`, and the bridge logs refusals at WARNING, internal errors at ERROR.
- Callers: a trigger raises `VultronBTInternalError` on an internal error (an HTTP 500, not 422); the received runner raises on one instead of reporting a refusal; the sync re-buffer sites are gone.
- Node catches: the broad-catch ratchet (`test/architecture/test_no_broad_except_outside_bt_update.py`) keeps nodes to the errors they expect; the embargo `except VultronError` sites named in the 2026-10-20 comment no longer exist.
- Nested tree runs that drop the inner `internal_error`: BT-25-001 forbids them, `test/architecture/test_nodes_run_no_nested_tree.py` lists every remaining site, and Epic #6644 (#6551, #6552, #6553, #6700, then #6554) removes them.
- Error classes that mix the two sides (`VultronActivityConstructionError`, the `VultronNotFoundError` raise sites and others): #6922.
- The emit node base's refusal logged at ERROR: #7023.
- A refusal re-raised by a trigger outside the four mapped classes answers a 500: #7022.
