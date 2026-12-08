---
title: BT Cross-Cutting Mechanics
status: active
kind: guidance
description: >
  Cross-cutting mechanics for py_trees BT integration: failure reason
  propagation, blackboard key semantics, execution-scoped key lifetime and
  the BTBridge exception-handler contract, idempotency patterns,
  memory=False partial-write behavior and the ActTransaction remedy, key
  namespacing, refusal-arm
  fail-closed rules, the received-tree CASE_MANAGER gate, and the pitfalls of
  asks, faults and delivery.
related_specs:
  - specs/architecture.yaml
  - specs/behavior-tree-integration.yaml
  - specs/behavior-tree-node-design.yaml
  - specs/case-ledger-processing.yaml
  - specs/case-management.yaml
  - specs/case-proposal.yaml
  - specs/code-style.yaml
  - specs/received-status-handling.yaml
  - specs/participant-case-replica.yaml
  - specs/protocol-asks.yaml
  - specs/outbox.yaml
related_notes:
  - notes/bt-integration.md
  - notes/structured-logging.md
  - notes/sync-ledger-replication.md
  - notes/call-out-configuration.md
  - notes/bt-canonical-reference.md
  - notes/bt-design-patterns.md
  - notes/domain-validation.md
  - notes/embargo-lifecycle.md
  - notes/received-status-authorization.md
  - notes/testing-pitfalls.md
  - notes/protocol-asks.md
  - notes/peer-broadcast-failure-semantics.md
  - notes/agentic-workflow.md
  - notes/case-proposal.md
  - notes/embargo-default-semantics.md
  - notes/status-dimension-objects.md
relevant_packages:
  - py_trees
  - vultron/core/behaviors
---

# BT Cross-Cutting Mechanics

> See also: [bt-integration.md](bt-integration.md) for design decisions,
> [bt-canonical-reference.md](bt-canonical-reference.md) for the canonical BT
> structure, and [bt-design-patterns.md](bt-design-patterns.md) for composite
> idioms. Domain-specific pitfalls live in per-directory `AGENTS.md` files under
> `vultron/core/behaviors/`.

## BT Failure Reason Propagation

A BT-failure log line MUST name which node failed and why: get it from
`BTBridge.get_failure_reason(tree)` (depth-first walk to the first failing leaf),
never from the root's `feedback_message`. A failing `Sequence` root's own
`feedback_message` is always `""`, so a log of it says only "BT failed" (BT-13-001).

First-failing-leaf is a transport rule, not a diagnostics budget. A node whose
validation can fail several ways MUST report all of them in its own
`feedback_message` (EH-07-001); a `memory=False` `Sequence` fails one leaf per
tick, so aggregating *within* a node is compatible with the walk, while
aggregating *across* sibling guards would need a restructure. See
[domain-validation.md](domain-validation.md) § "Rejecting as a Unit Does Not
License Reporting One Reason".

---

## py_trees `blackboard.get()` Raises KeyError for Unwritten READ Keys

`Client.get(key)` raises `KeyError`, not `None`, for a key registered `READ` but
never written. In a node's `update()`, convert that into an explicit `FAILURE`
with a `feedback_message` (via a raising helper, § BT-HELPER-01) or guarantee the
key is written first; an escaped `KeyError` becomes an opaque bridge-level failure.

- Read raw `Blackboard.storage.get("/key")` (leading `/`) only in tests, never in
  node code.
- After adding a node class to a file, check class boundaries with
  `grep -n "^class " <file>`: a class body pasted inside another silently replaces
  the earlier `update()`, and the node can return SUCCESS for the wrong reason.

---

## BT Result Channel for Domain Errors

When a BT node performs a strict state-machine transition, write the domain
exception into `result_out["error"]` and return `FAILURE`; the use case's
`execute()` re-raises it if it is a `VultronError`. Callers and tests then see the
original exception type (e.g. `VultronInvalidStateTransitionError`) instead of a
generic BT failure.

---

## BT-HELPER-01 — Helpers Raise; `update()` Catches

BT node helper methods MUST complete or raise a domain exception (e.g.
`BtNodePreconditionError`); they MUST NOT return `None` as a failure signal.
`update()` is the single `try/except`: it sets `self.feedback_message = str(e)` and
returns `FAILURE`. A helper returning `None` fails silently with no
`feedback_message` (ADR-0032).

When a helper raises for an unmet precondition, choose the class by where the
failing value came from. If the sender's message or a client's request named it,
raise a refusal (`BtNodePreconditionError`, `VultronNotFoundError`). If this
actor's own state holds it (its case, ledger or stored records, or a key an
earlier node of the run set), raise `VultronOwnStateError`, or
`VultronOwnRecordMissingError` for a missing record. Otherwise our own defect
reaches the sender as a refusal, with a refusal notice that blames it, and
`BTBridge` never reports the bug as internal (BTND-09-004, #6922). When a shared
lookup serves both kinds of caller, keep it on `VultronNotFoundError`, and wrap
each call whose id is our own in `own_record_expected()`.

Never turn a missing id into `""` (`x or ""`) to fit a `str` parameter. A blank
id type-checks, compares equal to another blank, and fails later on a field that
does not name it. Decide by where the value comes from. A slot the message's
meaning requires is a required slot of its event (`required_slots`, ARCH-10-001).
A value from this actor's own records or run is read through a helper that
raises when it is missing (`executing_actor_id`, `snapshot_sender_id`), or one
whose type rules the absence out (`reference_id` on a `list[NonEmptyString | X]`
entry). A genuine absence stays `None` in the type, and the reader handles the
`None` (CS-08-001, #3889). The one kept blank is a fixed part of a derived id,
`EmbargoConsent.build_id`'s "not yet seated": an encoding, not an id passed on.

When a node learns an id only when it ticks, type the constructor parameter
`str | None`: `None` means "read it at tick time", and a blank raises
`VultronWiringError` at construction (`reject_blank_id`). Declare the id as a
`LatchedId` attribute with its annotation (`case_id: LatchedId = LatchedId()`):
it holds `None` until latched, refuses a blank, and raises `VultronWiringError`
on a read while it is still `None`. Without the annotation, pyright widens the
attribute to what `__init__` assigns (#7118). When the error should name the
id in words, pass a label (`LatchedId("the proposer")`); without one, the error
names the attribute, its leading underscores dropped. To ask whether the id is
latched without raising, call `type(self).case_id.is_latched(self)`. Do not read
the `_latched_*` slot: pyright reports it as an unknown attribute, and the slot
name can change with the descriptor (#7119). If a subclass
passes `""` as a placeholder instead, nothing catches it: an unlatched read looks
up a blank id, and a lookup that finds nothing reaches the sender as a refusal of
its message (ARCH-15-002, `CreateParticipantStatusNode`).

`update()` catches only the specific error types that say its condition is
unmet, plus the parser's validation error at a node that validates received data.
Every other error leaves the tree. Only an escaping `VultronRefusalError` is a
refusal; `BTBridge` marks any other exception, a `VultronError` that is not a
refusal included, as internal (BTND-09-004, ADR-0223). The reason: a received
verdict reads a plain `FAILURE` as a refusal, so a node that catches a store fault
blames the sender for it (HP-01-003), and a `Selector` then tries its next branch
on a false premise. Model: `note/nodes/creation.py` (`CreateNoteNode`); a node with
nothing to catch, such as `SaveNoteNode`, has no `try` at all. An optional send (a
pre-seed, an Announce beside a backfill) catches only refusals too: a store fault
queuing it still fails the act. A new error class declares its side by inheriting
`VultronRefusalError` or not, recorded in `test/architecture/test_error_sides.py`.
`test/architecture/test_no_broad_except_outside_bt_update.py` fails on any broad
catch in a node, on a catch of all of `VultronError`, and on an undeclared catch of
every refusal.

A bare built-in (`RuntimeError`, `ValueError`, `TypeError`, `IndexError`, `KeyError`,
`AttributeError`) never says the condition is unmet, in a node or any helper under
`vultron/core/behaviors/`: our own bug or store fault raises the same type, and the
catch reads it as a refusal or a skip. A check that means "refused" raises a
`VultronRefusalError` subtype at its source (`VultronValidationError` where Pydantic
must absorb it); the ledger refusing our own commit is
`VultronLedgerCommitRefusedError`, internal unless caught by name; "no status yet" is
`current_status_or_none`; an optional blackboard key is read with `value_if_set`.
The same test fails on any such catch outside its declared list (BTND-09-004).

Call `_on_success()` (or any success-path side effect) **after** the `try` block,
not inside it: inside, an unexpected error from the side effect is caught by the
precondition handler and reported as a misleading precondition failure.

The exceptions are a port type mismatch (§ "`NoDataAvailable` Surfaces in
`initialise()`") and nodes in a refusal arm (§ "A Refusal Arm in a Selector Fails
Toward 'Admit'"), where letting the error escape is the safe outcome.

---

## Decomposed BT Nodes Must Preserve Alternate Context Seams

When replacing a god node with a leaf sequence, preserve every input seam the
original accepted (a `case_id` blackboard key, `case_obj`-derived context set in
setup), so call paths that supply context in only one form do not regress. Keep
the optional branch as a `Selector`/`Sequence` subtree with named blackboard
handoff keys, not inline `if/else` in one `update()` — see
[bt-design-patterns.md](bt-design-patterns.md) § "Handler / Routing BTs:
Precondition-Sequence".

---

## Use DataLayer Outbox for Idempotency, Not Module-Level Sets

An "already fired?" guard MUST query the DataLayer (e.g. the outbox), as
`CloseNotYetEmittedConditionNode` does. A module-level `set[str]` is
per-process — separate containers keep separate sets — and within one process a
wrong-actor fire can claim the slot first and silently suppress the legitimate one.

---

## `memory=False` Sequence: Partial-Write Behavior on FAILURE

A `Sequence(memory=False)` that fails at a later child leaves the earlier
children's side effects committed. Document which steps are non-transactional,
and assert the partial-write state in tests so nobody assumes FAILURE means no
writes (BTND-07-001). To make a failing guard leave nothing behind, put every
read-only guard (case existence, role resolution, routing prerequisite) before the
first mutation (BT-19-001). Worked example: `vultron/core/behaviors/note/AGENTS.md`
§ "`memory=False` Note Sequence". Where a later child's failure must keep nothing,
as for an act and the consequences its later nodes commit, make the
Sequence an `ActTransaction` (`core/behaviors/act_transaction.py`, CLP-07-016);
every received tree that commits to a case already gets one from its factory.

---

## An Idempotency `Selector(…, Success)` Masks a Real Downstream FAILURE

The skip-if-done idiom `Selector(Sequence(guard, work), Success)` returns SUCCESS
whatever `work` does. Where `work` can genuinely fail (case creation, a commit)
and that FAILURE must reach the caller, put the gate in front instead:
`Sequence(gate, existing_selector)`. The gate still short-circuits, and a real
failure is no longer swallowed.

### A Skip-If-Done Guard Only Skips What It Encloses

Put the guard around **every** effect the move earns, not just the write. A
guard nested inside the write node's own Selector leaves the siblings after it
unconditional, so a repeat skips the write and runs the rest: that is how a
redelivered `Join` queued a second `Announce(VulnerabilityCase)` while its
ledger entry stayed single (#5006). Build an RM one with
`unless_rm_already_recorded` (`report/rm_declaration_tree.py`), so the question
is asked in one place.

Two conditions on that guard:

- It must be the Selector's **first** child, so it reads the state *before* the
  write sets it. Asked after, it always answers yes and the effects never run —
  a failure mode no redelivery test sees, only a first-delivery one.
- Every child under it must settle in one tick. The enclosing `ActTransaction`
  rolls back and raises on a RUNNING child rather than re-ticking, which is
  what keeps a `memory=False` Selector from re-reading the guard after the write.

The received-tree runner reads the answer from any `CheckParticipantRMState`
that declares it changed nothing (`ReportsNoChange`, ADR-0195), so a second node
of that type asking about another actor or another RM state makes a handler
call a first delivery a repeat. Pin the set of questions a tree asks, not only
the node names (`test_engage_tree_node_names`).

---

## No-Op Path Must Clear Output Blackboard Keys

`Blackboard.storage` is process-global, and the bridge restores only the keys in
`execute_with_setup`'s `managed_keys`. A node that writes an output key on its
active path MUST clear it on every no-op path (`None` for a scalar, the empty
collection for a collection port), or the next execution reads a stale value
(BT-17-003). Example: `ResolveCaseManagerNode`
(`sender/nodes/actions.py`) writes `case_actor_id` as `None` on every path
that finds no CASE_MANAGER.

- A key the *caller* passes as a `context_data` kwarg is managed and restored; a
  key a node writes mid-tree is not, unless listed in `managed_keys` (next
  section). Name the key form, not the noun: the namespaced
  `suggested_roles_{id_segment}` written by `EvaluateDefaultRolesNode` is
  node-owned and follows this rule, cleared through its port.
- Consumers treat `KeyError` (never written) and `None` (cleared) alike as no-op
  (BT-17-004).
- Regression test: two back-to-back `execute_with_setup` runs on one blackboard,
  second takes the no-op path, assert it sees nothing from the first.

### BT Nodes Must Not Clear Blackboard Keys They Do Not Own

Only the node that writes a key on its active path clears it on its no-op path.
Clearing a shared key from a non-producer destroys a value an earlier node in
the same Sequence wrote (CONCERN-2711). The producer writes `None` on every
tick, before any early return (BT-17-003).

---

## Execution-Scoped Hand-off Keys Are Reset by the Bridge, Not by a Node

A key written by one node and consumed by a *later* node in the same run (e.g.
`BB_RM_ANOMALY`, written by `CheckParticipantStatusAcceptableNode`) cannot be
cleaned by any node on every outcome, because a short-circuiting Sequence may skip
the consumer. List it in `execute_with_setup`'s `managed_keys` so the bridge
restores it in `finally` on every outcome (#3101). Ownership stays with the
producer; *lifetime* is the bridge's.

- `rm_transition_anomaly` (`BB_RM_ANOMALY`) is managed for the same reason:
  `EmitRMGapNoteNode` runs as a refusal effect even when the adjudication guard
  never ran. Tests that inspect it wrap the tree in `RMAnomalyProbe`
  (`test/support/rm_declaration.py`) rather than reading the blackboard afterwards.
- `activity`, `is_leader` and every `context_data` key are added to `managed_keys`
  at the start of `execute_with_setup`, so a nested call restores the outer
  value. Consequently none of them can carry a result out: pass a mutable
  `result_out` dict instead.
- A call-out seam's answer is a hand-off key too, written through the seam's own
  blackboard client for a later sibling, so the seam cannot restore it. The
  bridge adds `call_out_written_keys(tree)`, every key of every seam's contract,
  to `managed_keys`; never list a contract's keys by hand (BT-17-020, #6789).
- The snapshot/restore lives in `vultron/core/behaviors/blackboard_scope.py`,
  shared with the inbox pipeline. Use it rather than re-implementing: a key absent
  before the call must be *removed* afterwards (not set to `None`, which reads as
  "cleared" under BT-17-003), and both the `/name` and bare spellings are covered.

### `/actor_id` Is Restored Too, Because Nodes Re-Read It Every Tick

`/actor_id` is in `managed_keys`. The `DataLayer*` node bases read it in
`initialise()`, which py_trees calls on every tick in which the node is not
`RUNNING`, so an unrestored inner actor from a nested `execute_with_setup` would
be read by every later sibling — up to a ledger commit's `payloadSnapshot.actor`
(CLP-07-003, #3516). Restoring is safe: the inner call's own `finally` puts back
the value it snapshotted. The general test for "may this key stay un-restored?"
is whether any **node** re-reads it, and when. Guards:
`test_an_inner_actor_id_does_not_clobber_the_outer_one` and
`test_a_later_sibling_reads_its_own_trees_actor` in `test_bridge.py`.

### A Key Written as an Output Port Is Not `context_data`, So Name It Explicitly

`managed_keys` picks up every `context_data` key automatically, so a key a use
case *passes in* is scoped for free. A key a **node publishes through an output
port** is not `context_data` and gets no entry, so its value outlives the
execution that wrote it. Every key a node publishes therefore goes in the fixed
`managed_keys` list by default, and an architecture test fails on one that is in
neither that list nor the exemption list below (BT-17-020).

`case_id` is the worked example. Six nodes declare it as an output port
(`CaseLookupNode`, the two `proposal_case_resolution` resolvers, the replay node
and the case-creation nodes), while `ReceivedPathNode` and
`CheckIsCaseManagerNode` read `/case_id` before the activity's case
(`activity_case_id`). An unscoped `/case_id`
therefore let one delivery's case decide a *later* delivery's path: a
`Read(Offer(VulnerabilityReport))`, whose tree names no case and declares the
no-case path alone, resolved a leaked case the reporter held a replica of and
was refused at the path stage as a replica of a case it never named
(RMB-08-003, HP-01-040). In a single-process run — every demo, every in-process
integration test — the writer can be a *different actor's* execution, so the
leak crosses the actor isolation BT-09 asks for. `case_actor_id` shares the
shape and is scoped the same way (#5803). Guards:
`test_execute_with_setup_does_not_leak_a_published_output_port_key` and
`test_execute_with_setup_restores_a_preexisting_output_port_key` in
`test_bridge.py`, one case per scoped key.

A multi-writer key may stay unscoped only when, on every path that reaches a
reader, a writer in the same execution ticks first and writes the key or a
sentinel. A failed writer does not end every path: a Selector arm after it
still runs, which is why `ReconstructChainTailNode` writes its `""` / `-1`
sentinel before failing. Record each such key and its reason in `_NOT_RESTORED`
of `test/architecture/test_bridge_managed_keys_cover_published_keys.py`, which
fails on a published key that is neither managed nor listed (BT-17-020); a new
reader that a writer does not precede on every path moves the key into the list.

The fix is the key's lifetime, never the reader: widening the declaration of the
tree that tripped over it would have masked the leak and left
`AddCaseStatusToCaseBT`, which passes `case_id or None` and declares the replica
path, able to *admit* a status on a leaked case's replica path.

### Every Classifying Exception Handler Is One Helper

Every `BTBridge` handler that builds a result — the tick loop in `execute_tree`
and the `setup_tree`/`execute_tree` phases of `execute_with_setup`, each split by
`VultronError` — goes through `BTBridge._exception_result(e, *, prefix,
internal_error=False)`. The helper derives message, log level and the
`internal_error` flag from one input so they cannot drift (#3080):
`False` → WARNING, no traceback; `True` → `logger.exception` (call it from inside
the `except`). `execute_with_setup` keeps two `try` blocks so the `prefix` names
the phase that failed. Ratchet:
`test/architecture/test_bridge_exception_handlers_use_helper.py`.

---

## Namespaced Inter-Node Handoff Keys

An inter-node handoff key in a tree factory that can run concurrently for several
messages of one type MUST carry the execution-scoped correlation id:
`{noun}_{id_segment}`, where `id_segment` is the last `/`-segment of an HTTP id
(or last `:`-segment of a URN), matching the `object_{id_segment}` keys in
`helpers/object_nodes.py`. A flat key is overwritten by the concurrent instance
before the downstream reader runs (BTND-03-004). When namespacing, audit every `register_key`
in the affected subtree, not only the key the issue names.

---

## Blackboard List Mutation: Write-Back Is Redundant (But Needed for New Lists)

Blackboard values are stored by reference, so mutating a retrieved list updates
the stored value; do not write it back. The write-back IS required when the list
was created fresh in an `except KeyError` branch — it is not stored until assigned.

---

## Always Check `BTBridge.execute_with_setup` Return Value

`execute_with_setup` never raises; it returns `BTExecutionResult(status=FAILURE,
…)`. A node that runs a subtree MUST check `result.status` and fail (raise inside
its `update()` `try`) when it is not `SUCCESS`; ignoring it reports success for a
failed subtree.

### …And That Idiom Is Why `internal_error` Cannot See a Nested Crash

`BTExecutionResult.internal_error` means "an internal error reached the bridge",
never "no bug occurred". The idiom above converts a nested failure into the outer
node's own `FAILURE`, and most nodes running a subtree discard the inner
`internal_error`, so a crash inside a subtree is invisible in the outer result.
A node that runs a subtree calls `result.raise_if_internal(what)` on the nested
result, which raises `VultronBTInternalError` that the bridge classifies as
internal (ADR-0095). A node that holds the subtree as its child instead
(`ComposesLedgerCommit`) needs no such call.
Call it at every nested site, and never wrap the nested run in a catch: the
bridge already returns every error as a result. Until the flag is propagated
everywhere (CONCERN-3019), do not branch on `internal_error is False` as proof a
failure was deliberate. Test-side mirror:
[testing-pitfalls.md](testing-pitfalls.md) § "A FAILURE Test Must Prove the
Harness Can Produce Its Named Reason".

---

## Inner BTBridge Inherits `is_leader` From the Outer Execution's Blackboard

A `BTBridge` built without `is_leader` inherits the callable the enclosing
`execute_with_setup` wrote to `/is_leader`, falling back to `_default_is_leader`
(always True) when there is none; an explicit `is_leader=fn` overrides it. Never
write `/is_leader` from a node — the outer bridge owns it. Without inheritance a
non-leader could mint a `CaseLedgerEntry` through an inner bridge (CLP-08-005,
SYNC-09-003).

---

## Guard Name Must Match the State-Machine Transition Precondition

Derive a guard's condition (and name) from the precondition of the transition it
protects, read from the state machine (`vultron/core/states/cs/`), not from the
issue's "not yet done" wording. "D bit unset" admits `vfd`/`Vfd`, but `vfd→VFD`
via `TransitionCStoFixDeployed` is valid only from `VFd` — see
`CheckCSFixNotYetDeployed` (#1825).

---

## `NoDataAvailable` Surfaces in `initialise()`, Not `setup_ports()`

`BehaviourWithPorts.get_input()` raises `NoDataAvailable` for an unset port key in
`initialise()`, at the start of the first tick; "early error detection" in
ADR-0044/BTND-03-011 means that point, not "before any tick". A missing-port test
must call `node.initialise()` inside `pytest.raises(NoDataAvailable)`; asserting on
`setup_ports()` passes vacuously.

Every `setup_ports(...)` call passes `logger=port_wiring_logger()` (from
`vultron/core/behaviors/node_logger.py`). Without it, py_trees writes one DEBUG
line per port to the node's own logger on every tree build. Those lines restate
the node's declared ports, and they were over half of each container's DEBUG
output in the CI demos (#4600).
`test/architecture/test_setup_ports_use_port_wiring_logger.py` fails a call that
omits the logger; see `notes/structured-logging.md` § "Static wiring stays out of
DEBUG too".

`get_input()` also raises `TypeError` when the value is not the port's declared
`data_type`, and `_try_get_input()` does not catch it: the whole tree fails via
`BTBridge` (BTND-03-021). A wiring error has no correct partial outcome, so do
not turn the `TypeError` into `None` — that reads junk as "not supplied" — nor
into a node-local `FAILURE`, which hands a Selector its fallback arm. See
`vultron/core/behaviors/AGENTS.md` § "Port `data_type` Is Enforced".

---

## Sentinel Blackboard Writes Enable Structured Failure Context for Selector Fallbacks

When a failing node's Selector sibling needs structured context, write sentinel
values before returning `FAILURE`, and make them distinct from every valid value
(e.g. `ReconstructChainTailNode` writes `tail_hash = ""` and `tail_index = -1`
for `SendRejectLogEntryNode`). Outside a Selector with a fallback sibling this is
unnecessary.

---

## Blackboard Bridge Channel for Guard-to-Effect Communication

When a guard must hand structured anomaly context to a later effect node, define a
module-level key constant and have the guard write it on **every** tick — `None`
on normal paths, a typed dict on anomaly paths including FAILURE. Reference:
`BB_RM_ANOMALY` in `vultron/core/behaviors/status/nodes/rm_rule.py`. An
emission node that needs `self.blackboard` uses `DataLayerAction`;
`DataLayerActionWithPorts` has no `self.blackboard`.

---

## SHOULD-Level Emission Nodes Must Always Return SUCCESS

A node that emits a SHOULD-level side effect (advisory note, audit record,
non-critical notification) MUST return `SUCCESS` even when the emission fails —
log a WARNING. Returning `FAILURE` would abort the Sequence and undo the work the
note describes (ADR-0067, RSH-06-004).

---

## Guarded-Commit BTs Must Execute Under the CASE_MANAGER Actor's Identity

`CheckIsCaseManagerNode` compares the blackboard `actor_id` with the case's
CASE_MANAGER, so a tree containing `GuardedCommitCaseLedgerEntryBT` MUST run as the
**receiving** actor: a received use case runs its tree through `run_received_tree`,
which resolves it with `resolve_receiving_actor_id` (ADR-0195);
`actor_id=case_manager_actor_id` in tests. Never fall back to `request.actor_id` — that
is the sender, and `actor_id` also selects the store. A node that also needs the sender
keeps it as a private attribute, since `DataLayerAction.setup()` overwrites the
blackboard `actor_id` (BT-17-005, BT-17-006).

## A BT's Store Follows Its Executing Actor

The blackboard `datalayer` is the store of the blackboard `actor_id`
(`BTBridge._store_for_actor`, BT-05-005). Seeding one actor's store and executing
as another reads an empty store, which shows up as a skipped role gate or a "case
not found" warning, not an error. For a role-gated tree, the role holder, the
receiving actor and the store owner must be one actor (BT-05-006).

### The Store Is Not the Subject

Which store a received tree runs in says nothing about whose state it writes. A
received activity is an assertion about the **sender's** state (HP-00-001), so the
subject of every received-side RM write is `request.actor_id` (RSH-08-001). The
receiver's own RM moves on receipt only when it is itself the mover — sender and
receiver coincide, or CM-23-002 has the CASE_MANAGER advance its own participant
on owner departure. When making the subject explicit (BTND-10-005), check that it
is the sender, not merely explicit (CONCERN-3473).

## BT Write Nodes Must Validate Transitions at Their Own Boundary

A node that writes CS/VFD/PXA/EM/RM state MUST validate the transition itself, not
rely on an upstream guard: guards are absent when the node is reused, and several
call sites reach write nodes with no guard (BTND-10-001, BTND-10-003).

- **`ParticipantStatus`** (`rm`/`vf`/`d`/`pxa`): call
  `validate_participant_status_write()` (`behaviors/case/nodes/participant/common.py`),
  which composes `participant_transition_violations()` and reports every
  violation. Never name an individual `is_valid_*_transition()` /
  `violation_*` predicate (BTND-10-002, EH-07-001); enforced by
  `test/architecture/test_participant_status_validation.py`.
- **`CaseStatus` and other dimensions**: call the relevant
  `is_valid_*_transition()` (CSB-16-003 for VFD; CSB-16-004, SM-09-001 for PXA).
- **EM**: route through `EmbargoLifecycle` (EMB-18-001); see
  [embargo-lifecycle.md](embargo-lifecycle.md).

## Never Construct `CreateParticipantStatusNode` Inside Another Node's `update()`

A node constructed inside another's `update()` never gets `setup()`, so its
DataLayer and blackboard wiring are empty, and a surrounding `try/except` swallows
the result. Build it in `__init__` and compose it as a child of the node's own
subtree, never a nested `BTBridge.execute_with_setup` run (BTND-10-004,
BT-25-001); `TransitionCStoFixReady` is the pattern. Enforced by
`test/architecture/test_participant_status_validation.py` and
`test/architecture/test_nodes_run_no_nested_tree.py`.

## A Tick-Time `case_id` Comes Only Through the Port

A node that declares an input port for a key of the act-key vocabulary, such as
`case_id`, reads it from that port in every tree, never also from a constructor
argument (BTND-01-006, BTND-01-007): a constructor value with a port fallback is
the dual channel that let a stale `/case_id` decide a later delivery above.
Ratchet: `test/architecture/test_act_key_one_channel.py`. A per-act value is
never a constructor argument, even one every tree knows at build time
(BTND-01-008, BTND-01-009; [bt-integration](bt-integration.md) § "One Fixed-Shape
Tree per Act"). Ratchet: `test/architecture/test_per_act_parameter_ratchet.py`,
whose known sites are each tagged with the Task that removes them.

A tree that knows a value at build time seeds the port, two ways:

- **Inside a tree**, wrap the node: `with_act_keys(node, {INVITEE_ID: …})`
  (`vultron/core/behaviors/act_key_scope.py`), or `with_case_id(node, case_id)`
  for `/case_id` alone. The `ActKeyScope` it returns writes each key for the
  node's own tick and restores its previous state on every outcome, so a later
  sibling still reads what an earlier node published and nothing outlives the
  execution (#5803, BT-09). Seeding the key for the whole tree instead would
  hand every other reader the build-time value in place of the one a resolver
  publishes. Seed a node's keys in one call, or wrap a scope again (its seeds
  merge): a seeded node then sits exactly one level down.
- **A node run alone**, as in a test or a nested call, takes
  `execute_with_setup(node, case_id=...)`, which scopes the key per execution.

`with_case_id(node, None)` returns the node unwrapped, so a tree that names no
case leaves the port to an earlier node of the same execution. Only
`ReceivedPathNode`, `CheckIsCaseManagerNode` and the post-close door
`CaseOpenToExternalWritesNode` then fall back to the case the activity names,
and `SenderIsCaseManagerNode` to the case its ledger entry names, as their
documented resolution step. The lenient CASE_MANAGER notes
(`EmitRMGapNoteNode`, `PxaEmInvariantDiagnosticNode`) commit nothing when no
`/case_id` is on the blackboard. Reason: an unseeded optional read sees an
earlier node's write, so a tree that must not act on a published case seeds
none and publishes none before the node.

A seeded node sits one level below where it used to. Code that reads a tree's
shape sees through the scope with `unscoped(node)`, and reads a seeded value
with `seeded_value(node, KEY)` or `seeded_case_id(node)`; never re-add a
`_case_id` attribute for it.

`CreateParticipantStatusNode` is the worked case: `case_id` comes only through
`CaseIdInputPortMixin`, and the subject actor is today an explicit constructor
argument, never a fallback to the blackboard `actor_id`, which is the executing
actor (BTND-10-005, ADR-0089); the per-act ratchet lists it, since BTND-01-009
gives the subject actor its own key, never `/actor_id`. Both rules are enforced
by `test/architecture/test_participant_status_validation.py`.

## `_mermaid_prefix_map` Is Scoped to the Rendering Node, Not the Named Node

In the simulator's `BtNode.to_mermaid()` (`vultron/bt/base/bt_node.py`), a node's
children are rendered with the **parent's** `_mermaid_prefix_map`. Put a prefix
override on the composite that owns the subtree; one on a leaf has no effect.

## Call-Out Bundle Factories Hand Out Guard-Wrapped Nodes (BT-18-011)

Every `CallOutBundle` factory returns its node wrapped in `TimeBoundedCallOut`,
the `SynchronousCallOut` that also holds it to the call-out time budget
(BT-18-015; applied in `CallOutBundle.__post_init__`). The wrapper is name- and
status-transparent, but a test asserting on the backend's concrete type or
attributes must use `unwrap_call_out(node)`. Code that runs a factory product
outside a tree must still run it as one, through
`BTBridge.execute_with_setup(node, actor_id=..., max_iterations=1)`, never bare
`tick_once()`, `update()` or `setup()`. Only the bridge wires the node's ports
(`datalayer`, `actor_id`); a bare tick leaves them `None` (#2707). The bridge
never raises, so the caller reads `result.status`. A backend that raises arrives as
FAILURE, and the bridge has already logged it at ERROR. Rationale: [protocol-asks.md](protocol-asks.md)
§ "Why there is nothing to suspend" (ADR-0080); bundle
configuration: [call-out-configuration.md](call-out-configuration.md).

---

## A Refusal Arm in a Selector Fails Toward "Admit"

A Selector runs its next child on FAILURE, so any failure inside a *refusal* arm
hands control to the permissive branch. `_EmitSingleActivityBase.update()` turns
every exception into FAILURE, so a missing payload or store error in a decline
arm becomes "proceed with accept" (CP-05-002). No ordering of arms fixes both this
and the reverse error (CLP-10-009).

**Fix with an act that fails the tree, not structure.** Run the decision and its
side effect in one `RefusalActTransaction`: a failure rolls both back and raises, so
`BTBridge` fails the whole tree instead of the Selector trying the permissive arm.
A record of the decision answers later deliveries:

```text
Selector
  ├─ CheckDeclineRecordExistsNode  # record exists → decision stands
  ├─ DeclineProposalArm            # Inverter(evaluate) → RefusalActTransaction[record, emit]
  └─ <accept act>
```

This also makes redelivery idempotent (the decision is not re-made), and the
record commits with the side effect, so "decided, nothing emitted" is not a state
the store can hold (CLP-07-015).

Rules for the arm:

- **Guards ahead of the durable write let errors propagate.** In a refusal arm a
  guard that cannot answer has no safe status — FAILURE and SUCCESS both admit —
  so it must raise; `BTBridge` turns that into whole-tree FAILURE. This inverts
  BT-HELPER-01 for these nodes.
- **When a check on the CASE_MANAGER's copy reads a participant record to
  answer "holds this role" or "is a participant", ask `has_role` or a sender
  guard, or call `require_indexed_record_readable_at_case_manager` first.**
  These raise `VultronOwnRecordMissingError` when the case's index names a
  record for the actor that neither the store nor an inline copy supplies. A
  check that reads the record directly answers "no role" instead, and refuses
  the sender for the manager's own broken state (BTND-09-004). Do not raise on
  a participant's copy: there the gap can be a copy that has not yet caught up
  with the manager. A missing record for the store's own actor also passes,
  because without it the store cannot tell from the roster that it is the
  manager.
- **When a guard or condition that can run on a participant's copy acts on
  `has_role`'s `False`, call `require_indexed_record_readable` first.** This
  applies where "holds no role" passes the act or picks a branch, such as the
  owner vs. non-owner Leave arm. Give it the same actor and case as
  `has_role`. If you omit it, a record that the index names but the store
  cannot supply reads as "holds no role" there, and the tree runs the wrong
  branch, for example it closes the Owner as an ordinary leaver (#4097).
- **An "already answered" guard covers every state the permissive path leaves
  behind**, probing the earliest durable evidence that it began, not its last
  step.
- **Answer a redelivery from the decision record, never the outbox.** The outbox
  pops a delivered refusal, so "is one queued?" re-emits on every later delivery.
- **Key every guard on the identity of the request being adjudicated**, never on
  a value the sender chooses (such as an embedded `report_id`), and write your own
  per-request evidence before the first effect. A gate keyed on a requester's
  value is one the requester can arrange to skip (#3399). For fixing every member
  of the affected set, see [agentic-workflow.md](agentic-workflow.md)
  § "Enumerate the Affected Set From Its Consumers".

---

## Emit and Broadcast Nodes Fail Loudly

- **An emit node in a case-scoped trigger BT resolves the CASE_MANAGER
  recipient before enqueueing** and returns FAILURE when it cannot (PCR-08-011);
  otherwise the miss surfaces later as `VultronOutboxToFieldMissingError`.
- **A peer broadcast node must not mask delivery failure**: it returns FAILURE
  when preparation or enqueueing fails (BT-14-001). See
  [peer-broadcast-failure-semantics.md](peer-broadcast-failure-semantics.md).

---

## A Received Tree Gets Its CASE_MANAGER Gate From the Factory (BT-17-008)

`create_receive_activity_tree` is the one place that applies the CASE_MANAGER
gate; hand-wrapping each tree let new trees leave it out. A received-tree module
never calls `create_case_manager_gated_tree` itself.

- **Two effect kinds.** `replica_effects` run on every replica, ungated;
  `manager_effects` are wrapped in a `CaseManagerGate` on `manager_case_id`
  (separate from the commit's `case_id`, which may be `None`). Stage order:
  doors → intake → guards → commit → `replica_effects` → `manager_effects`.
  `manager_gate_name`, `manager_body_name` and `manager_case_may_be_absent`
  configure the gate.
- **Emit-capable nodes carry `EmitCapable`** (`vultron/core/behaviors/emit_capable.py`).
  The factory raises `VultronWiringError` when a marked node sits in
  `replica_effects` outside both of BT-17-008's guards.
  Only `create_case_manager_gated_tree` builds a `CaseManagerGate`, and a
  `PathBranch` counts only when it names the manager path alone; one off that
  path runs at a replica, so the walk descends into it.
- **Ledger replication carries no marker.** Senders through `SyncActivityPort` or
  `create_commit_log_entry_tree` are gated by ledger authority
  (`DeclineForeignLedgerCommitNode`, ADR-0073) and pinned in
  `LEDGER_REPLICATION_SENDERS`.
- **BT-17-008's second arm is a marked leaf, not a shape.** A leaf that admits
  the executing actor alone — the Invite's invitee, the role Offer's target —
  carries `SpeaksForExecutingActor`
  (`vultron/core/behaviors/speaks_for_executing_actor.py`), and
  `ungated_emitters` stops at it: ahead of the emit in a `Sequence`, or as the
  inverted first arm of a `Selector`, it bounds what follows exactly as the
  gate does. Carry it only for an identity check; a node that checks the
  receiver holds the case, holds a role, or has its port wired says nothing
  about whom the emit speaks for. `ungated_nodes` does **not** read it: the
  state-write ratchet asks RSH-08-003's question, and a received-side write
  belongs to the CASE_MANAGER whoever it is about.
- **An exemption is a waiver of BT-17-008, never a satisfaction of it.** The
  requirement has two arms and no third, so `replica_emit_exemption` takes a
  `ReplicaEmitExemption` (`replica_emit_exemptions.py`) only for an emit that
  can carry neither, and its `reason` says which it lacks. The registry stays
  small by construction: an emit a path declaration can bound loses its entry,
  and so does one already behind a marked leaf. The factory refuses an
  unregistered exemption, an ungated emitter outside `covers`, and an
  exemption covering nothing (stale) — which is the enforcement the registry
  exists for, and why the registry is kept rather than retired with its
  entries. A sender check is no substitute: it says nothing about whether this
  replica owns the case.
- **Refusal effects are gated too**: `refusal_effects` run only when a guard
  refuses, inside `{name}RefusalIfCaseManager` with `case_may_be_absent=True`
  (CLP-10-022); see [bt-integration.md](bt-integration.md) § "The Four
  Received-Side Stages".
- **`manager_effects` run last, so a step that must follow gated work moves.** If
  the gate and an `OnPaths.off_case_manager` branch partition every receiver, put
  the step at the end of each arm. If the step is also CASE_MANAGER-only, put both in
  `manager_effects` in order. A gated emit inside a branch whose guards cannot be
  re-checked is not split from it — each arm builds the whole branch from one
  helper. Never keep the order with an in-place `Selector[Sequence[check, emit],
  Success]`: it reads a failed emit as a skip (BTND-07-005). A gated subtree a
  use case also runs standalone lives outside the received-tree modules and is
  pinned in `GATE_CALLERS_OUTSIDE_RECEIVED_TREES`.
- **State writes carry `StateWriteCapable`** (RSH-08-003), checked on the built
  tree by `test/architecture/test_received_tree_state_writes_are_gated.py`: a
  marked node outside every `CaseManagerGate` must be in the pinned
  `REPLICA_STATE_WRITES` set. A class reaching a state-write seam (`dl.save`,
  `EmbargoLifecycle`, `apply_pec_transition`, directly or via a helper) carries the
  marker or is pinned in `WRITES_NO_CASE_STATE` with its reason. Compose a
  writer as a child, never tick it from a leaf (BT-25-001): the walk then sees
  the writer itself, as it sees `RMClosureWriter`'s. Move a write into
  `manager_effects` only after its replay slot exists (RSH-08-004).
- **Ratchets**: `test/architecture/test_received_tree_case_manager_gate.py`
  (ARCH-18-001, ARCH-18-005).

## Asks, Faults and Delivery

**Every BT node outbox write goes through one seam:**
`_EmitSingleActivityBase._emit_through_seam()`
(`vultron/core/behaviors/helpers/emit.py`); subclasses override `_call_factory()` /
`_on_success()`. The ASK-04-008 correlation hook and the OX-14-001 dead-letter link
belong there.
`test/architecture/test_no_direct_outbox_append_in_bt_node_update.py` forbids a
direct `outbox_append` in a node's `update()`. The `Create(ProcessingFault)` NACK
(`_FaultMixin.emit_processing_fault()`) uses a separate outbox path.

**Delivery receipt is not agreement.** "Your message arrived" and "I agree to
what your message said" are different layers and must not be conflated. The
ledger keeps recording what an actor decided and observed at the time it
happened (OX-14-002): gating a commit on delivery would make an actor's own
history hostage to the network, invert CLP-10-006's ordering, and raise an
unanswerable partial-delivery question. A dead-lettered activity links to the
entry that claims its event happened instead (OX-14-001).

**`Question` is not the verb for an ask.** `as_Question` is an
`IntransitiveActivity` with no `object`, so the thing asked about has nowhere to
live and `find_protocol_pair`, which keys on an object ID, cannot pair it. Use
`Offer` for "may I". Do not use `Question` to make a choice either: competing
embargo terms resolve as sequential `Invite`s in earliest-expiration order (EP-08,
ADR-0100). Vultron sends no `Question` (ADR-0163). Design a request/response
exchange as a protocol ask.

**Do not relax a gate to make a blocked path proceed** (RSH-07-005).
`STATUS_AUTHORIZATION_PERMISSIVE` is for trusted-participant and demo
deployments; using it to route around an unreachable gate turns a protocol
guarantee into a configuration posture.

**A refusal, a `Reject` and a fault are different answers.** Four situations
look alike:

| Situation | Where it lands |
|---|---|
| I read your assertion, understood it, refuse it | refusal notice (`Refuse`) to you alone, not recorded (CLP-05-001, CLP-04-007) |
| I read your ask, my answer is no | `Reject` reply, ordinary recorded entry |
| I could not read what you sent | a fault; the unreadable message is **not** recorded (ASK-07-009) |
| I read what you sent, but processing it failed | an internal-error fault, once, after the rollback (ASK-07-010, ASK-07-015) |

Do not answer an unreadable message with the refusal notice: that answers an
assertion that was *understood and refused*. The inbox's
`answers_with_internal_error_fault()` exempts a received fault (ASK-07-019); a new
rule that answers some received activity with a fault excludes a fault, as
VP-03-010 does.
