---
status: accepted-provisional
date: 2026-12-02
created: 2026-12-02
updated: 2026-12-02
revision: 1
deciders: Allen D. Householder
consulted: Vultron maintainers
informed: Vultron implementers
stakeholder_type: [project-contributor]
---

# A Behavior Tree Node Catches Only the Errors It Expects, and Every Other Error Escapes the Tree

## Context and Problem Statement

A received handler reports `REFUSED` only when it rejected the inbound message ([ADR-0095](0095-received-side-handler-result.md)).
The reading that turns a finished tree run into the handler's verdict takes any failure that no node explains as a refusal.
So a node that turns an error into a plain `FAILURE` makes that error the sender's fault.

The node contract said the opposite.
A node's `update()` was the one place allowed to catch every exception and return `FAILURE`.
Many nodes did, around DataLayer writes, outbox writes and activity construction.

One example: the CASE_MANAGER receives a valid `Add(Note)`, and the store raises "database is locked" when it saves the note.
The node catches the error and returns `FAILURE`.
The sender's inbox outcome then reads `rejected`, with a reason that names only the node.
A trigger fails the same way: the same fault reaches the API client as a 422, a client error.

`BTBridge` already separates the two kinds of failure for an exception that leaves the tree.
It marks any exception that is not a `VultronError`, and our own composition faults, as an internal error.
The received verdict and the trigger base both raise on that mark.
A broad catch inside a node hides the exception from the bridge, so the mark is never set.

How does a node tell its handler "this failure is ours, not the sender's"?

## Decision Drivers

- A sender must never read our own fault as a judgment of its message.
- A tree must stop when a fault happens: a failure inside a `Selector` lets the next branch act on a false premise, for example sending a second answer.
- The classification already exists at the bridge; a second channel for the same fact can disagree with it.
- A rule that a reviewer can check at each catch site, and a ratchet can enforce.

## Considered Options

- Let an unexpected error escape the tree
- Mark the error on the blackboard and keep returning `FAILURE`
- Read every undeclared failure as an internal error

## Decision Outcome

Chosen option: "Let an unexpected error escape the tree", because it is the only option that stops the tree at the fault, and it needs no new mechanism.

A node's `update()` catches only the errors that mean the node's condition is not met: a `VultronError`, after it lets our own fault types (`INTERNAL_FAULTS`) through, or a narrower type.
A node that validates received data may also catch the validation error its parser raises.
Every other error leaves `update()`.
py_trees does not catch an exception in `tick()`, so the error leaves the tree, and `BTBridge` marks it as internal.

A node that runs a nested tree passes the nested run's internal error on, by raising `VultronBTInternalError`, so the outer bridge marks it too.

The genuine execution boundaries keep their broad catches, each with a stated reason: the bridge's tick loop and setup, and the inbox orchestration nodes that report a handler's raise as an internal error.

### Consequences

- Good, because a fault stops the tree where it happens, and no later branch acts on it.
- Good, because one classification, made at the bridge, decides both the received verdict and the trigger response.
- Good, because the bridge logs the fault once, at ERROR, with its traceback.
- Bad, because a `VultronError` that leaves a node is still read as a protocol outcome, so a node that raises a domain error for a local fault is still misread.
- Bad, because each catch site needs a decision about which errors it expects, and tests that inject an error and expect `FAILURE` change.

## Validation

`test/architecture/test_no_broad_except_outside_bt_update.py` fails on a broad catch in `vultron/core/behaviors/` that is neither a declared boundary nor in the shrinking per-file baseline that issue #3768 empties.
Ruff's `BLE001` rule reports each blind catch that carries no marker.
`test/core/use_cases/received/test_node_internal_error_not_refusal.py` checks that a store fault while saving a received note raises, and is not reported as a refusal.

## Pros and Cons of the Options

### Let an unexpected error escape the tree

- Good, because `BTBridge`, the received verdict and the trigger base already handle an escaping error.
- Good, because the handler raises, so the inbox records an internal error with its traceback, never a verdict on the sender.
- Neutral, because the failing node sets no status, so the failure reason is the bridge's composed message, which the failure-reason rules already allow for.
- Bad, because each broad catch in a node has to be narrowed, one site at a time.

### Mark the error on the blackboard and keep returning `FAILURE`

- Good, because the catch sites change less: each writes a mark beside its `FAILURE`.
- Bad, because the tree keeps running after the fault, and a `Selector` tries its next branch, which can act or succeed.
- Bad, because the mark needs a key scoped to one run on a process-wide blackboard, and readers in the received verdict, the trigger base and every nested tree run.
- Bad, because it is a second channel for the fact the bridge already records.

### Read every undeclared failure as an internal error

- Good, because no catch site changes on the received side.
- Bad, because most refusals today come from a guard's plain `FAILURE`, so every guard would have to declare its refusal.
- Bad, because it does not fix the trigger side or stop the tree at the fault.

## More Information

Generated spec requirements: `code-style.yaml` CS-23-001, CS-23-002; `behavior-tree-node-design.yaml` BTND-03-006, BTND-09-003, BTND-09-004.
Issue #3768 applies the rule across the node catch sites.
The second gap in `BTExecutionResult`, nested tree runs that drop the inner internal error, is tracked by #3019.

## Amendment — 2026-12-03

The decision outcome said a node catches "a `VultronError`, after it lets our own fault types (`INTERNAL_FAULTS`) through, or a narrower type", and the first Bad consequence said "a `VultronError` that leaves a node is still read as a protocol outcome".
That detail is replaced, closing the gap the consequence named.

A `VultronRefusalError`, a subclass of `VultronError`, is the sender's fault: a malformed message, a reference this receiver does not hold, a move the case's state does not allow, or a sender without standing.
`BTBridge` reports an escaping `VultronRefusalError` as a refusal, and every other exception, a `VultronError` or not, as an internal error.
`INTERNAL_FAULTS` and the re-raise it required are gone.
A node catches only the specific error types it expects; a catch of the whole `VultronError` or `VultronRefusalError` family needs a declared reason.
Every `VultronError` subclass declares its side by inheriting `VultronRefusalError` or not, and `test/architecture/test_error_sides.py` records each choice.

The chosen option is unchanged: an unexpected error still escapes the tree.
Decided by Allen D. Householder on #3768, 2026-12-03.
