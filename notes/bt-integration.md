---
title: Behavior Tree Integration Design Notes
status: active
kind: guidance
tags: [bt, behavior-trees, py_trees, blackboard, BT-nodes, protocol-cascades]
description: >
  Rules for integrating py_trees behavior trees with use cases: the design
  decisions that bind new trees, actor and identity isolation, the BT
  concurrency lock, why all protocol-significant behavior lives in the tree,
  why a delivery's trees are composed and never chained, the received-side
  stages including the path stage that asks the receiver's role once, declares
  the paths a message type handles and composes the refusal an undeclared path
  gets, why the authority boolean has one source and the two ingredient
  spellings that are forbidden, why a tree's shape is fixed by its act and a
  node never runs a tree of its own, how a tree declares its per-act inputs and
  where each is seeded or looked up, how a trigger finds what its request names
  and makes its store-reading admission checks with lookup nodes ahead of its
  clock decisions, loads through the trigger port only in its tree, makes every
  store write in a node of its tree, and forks in
  its tree on the CASE_MANAGER role or the act its lookup found, why an
  executing actor only the store can name is found at the edge, and how to
  translate a simulator tree.
related_specs:
  - specs/behavior-tree-integration.yaml
  - specs/behavior-tree-node-design.yaml
  - specs/handler-protocol.yaml
  - specs/inbox-endpoint.yaml
  - specs/case-ledger-processing.yaml
  - specs/embargo-policy.yaml
  - specs/participant-case-replica.yaml
  - specs/case-bootstrap-trust.yaml
  - specs/case-management.yaml
  - specs/case-proposal.yaml
  - specs/sync-ledger-replication.yaml
  - specs/vultron-as2-mapping.yaml
  - specs/received-status-handling.yaml
  - specs/actor-knowledge-model.yaml
  - specs/architecture.yaml
related_notes:
  - notes/bt-canonical-reference.md
  - notes/call-out-configuration.md
  - notes/bt-composability.md
  - notes/case-ledger-authority.md
  - notes/bt-pitfalls.md
  - notes/embargo-lifecycle.md
  - notes/protocol-event-cascades.md
  - notes/use-case-behavior-trees.md
  - notes/testing-pitfalls.md
  - notes/inbox-orchestration.md
  - notes/participant-embargo-consent.md
  - notes/case-proposal.md
  - notes/bt-design-patterns.md
  - notes/coordination-agents.md
  - notes/event-driven-control-flow.md
  - notes/received-status-authorization.md
  - notes/triggerable-behaviors.md
  - notes/flaky-tests.md
  - notes/activitystreams-semantics.md
  - notes/activitystreams-state-update.md
  - notes/codebase-structure.md
  - notes/documentation-strategy.md
  - notes/domain-validation.md
  - notes/protocol-asks.md
  - notes/structured-logging.md
  - notes/embargo-ending-basis.md
relevant_packages:
  - py_trees
  - vultron/bt
  - vultron/core/behaviors
  - vultron/core/use_cases
---

# Behavior Tree Integration Design Notes

Use cases in `vultron/core/use_cases/` run `py_trees` behavior trees through
the bridge in `vultron/core/behaviors/`. All protocol-significant behavior MUST
be BT nodes or subtrees (BT-06-001).

**Key boundary**: `vultron/bt/` is the simulation BT engine (custom; do NOT
modify it or reuse it in prototype handlers). `vultron/core/behaviors/` uses
`py_trees`. The two coexist and MUST NOT be merged (ADR-0008).

---

## Design Rules for New Trees

- **Handler-first** (ADR-0007): use cases call BTs; a BT never consumes
  ActivityStreams directly or replaces semantic extraction and dispatch.
- **DataLayer is the state store**: persistent state lives in the DataLayer;
  the py_trees blackboard holds transient in-execution state only.
- **Blackboard keys contain no slashes** (py_trees parses them as paths). Use
  `{noun}_{id_segment}`, where `id_segment` is the last path segment of the
  object's URI: `object_abc123`, `case_def456`, `actor_vendorco`.
- **One focused tree per workflow**: each BT-backed `MessageSemantics` has its
  own tree; compose larger workflows from subtrees
  (`notes/bt-composability.md`), never one monolithic protocol tree.
- **Single-shot execution**: a tree runs to completion per invocation and keeps
  no state between invocations; one execution commits its act's ledger entry,
  then one entry per further change to the case file (CLP-07-013).
- **Case authority is a role, not a per-case object** (CP-08-002/003). The
  CASE_MANAGER role is held by one actor per container with the stable identity
  `{case_actor_service_url}/actors/case-actor`. Never compute a per-case
  identity such as `.../actors/case-actor-{slug}`: nobody hosts it, so delivery
  404s. `case_actor_identity()` (`case/case_actor_identity.py`) derives the
  configured identity; `EnsureCaseActorHostedNode` provisions the record locally
  and returns `SUCCESS` when the actor is hosted elsewhere
  (`case/nodes/case_setup.py`).
- **CLI invocation** of individual BTs is supported for testing and agents
  (BT-08).

---

## Actor Isolation and BT Domains

Each actor has its own BT execution domain and blackboard. Actors interact
ONLY through ActivityStreams messages, and each actor's RM/EM/CS state is
private.

### The store follows the executing actor (BT-05-005)

Under per-actor storage the blackboard `actor_id` determines which store the
tree operates on, so `BTBridge` **reconciles** the injected store to the
executing actor (`BTBridge._store_for_actor` →
`vultron/core/behaviors/store_scope.py::store_for_actor`) instead of trusting
the caller. Divergence bites on delegated emits: a trigger emitting on the
CASE_MANAGER's behalf with the requester's DataLayer would create the activity
in one store and queue it in the other's outbox, so it is never delivered.

A store that reports no `actor_id` (a test double) is passed through untouched,
and a test may let the identities differ deliberately to assert the skip path.

### Role-gated trees: three identities must be one (BT-05-006)

Where a tree is gated on a role held in the case, the **role holder**, the
**receiving actor** and the **store owner** must be one actor. If any two
drift, the gate evaluates against an actor holding no role and returns
SUCCESS-by-skip with nothing written.

Gate on the role (`create_case_manager_gated_tree`), never by comparing
`actor_id` against a computed `case_actor_id` (CM-24-009). Once the emit is
role-gated, the executing actor *is* the case manager, so the activity and its
outbox entry land in one store by construction.

### The message subject is a fourth identity, and it must stay separate

The *subject* a message names (invitee, accepting, rejecting or target actor)
answers "whose consent/state is this about?". That is neither "whose replica am
I applying it to?" (`resolve_receiving_actor_id()`) nor "who is executing the
tree?" (blackboard `actor_id`).

Read subject identities **from the message** and seed each on its own vocabulary
key (BTND-01-008, BTND-03-022), never derived from the receiving actor
(ADR-0022).
They coincide with the receiving actor on direct delivery, so a conflation
passes tests and breaks only under CLI dispatch, log replay, CASE_MANAGER relay,
or a multi-recipient activity (ISSUE-2762). Watch for:

- **Reusing the resolved receiving actor as a subject.**
- **A tree factory that accepts a subject argument and only logs it**, behind a
  lookup that falls back to the execution actor when the subject is falsy. Log
  at WARNING when a named subject did not resolve, as
  `CanAnswerEmbargoInviteNode` does.

For an `Invite(EmbargoEvent)` the invitee is the Invite's *sole* `to:`
recipient (EP-09-010, ADR-0113). `resolve_invitee_id()`
(`vultron/core/use_cases/received/embargo/invite.py`) returns it in canonical
spelling and raises `VultronProtocolViolationError` naming the recipient count
otherwise, which the use case reports as `REFUSED`. A proposal addressed to the
CASE_MANAGER names the manager as sole recipient, but the manager adjudicates it
and is never its invitee, so its own record gets no RSVP deadline (CM-28-003).

Where a message legitimately names several recipients (the report `Offer`),
test membership with `is_addressed_to()` (`vultron/core/predicates/addressing.py`),
never a bare `in`: `to:`/`cc:` arrive as the sender wrote them, so a trailing
slash misses an exact match (#2667). Full rule: `vultron/core/AGENTS.md`
§ "A Message Subject Is Never `resolve_receiving_actor_id()`".

---

## Concurrency Model

Messages are processed sequentially per actor: the inbox endpoint returns 202
and queues work on `BackgroundTasks`. BT execution runs on a **thread pool**,
never on the event loop:

- Trigger routes are synchronous `def` endpoints, so Starlette runs them via
  `anyio.to_thread.run_sync`.
- The inbox background task (`run_inbox_pipeline`) is `async def` and so runs
  on the event loop; it hands the synchronous BT pipeline (`process_payload`
  and the replay loop) to `asyncio.to_thread` itself, inside the per-actor
  asyncio lock (IE-06-007). Without that hop every inbound activity stalls the
  whole container for its BT tick (#3033).

Two BT executions therefore run on different threads at once, and
`py_trees.blackboard.Blackboard.storage` is process-global and not thread-safe.
`BTBridge.execute_with_setup` wraps setup → execute → cleanup in a module-level
`threading.RLock`; it must be an `RLock` because `lifecycle.py` nodes call
`execute_with_setup` recursively. Without it one thread's `actor_id` overwrites
another's and an outbound activity lands in the wrong actor's outbox (PR-886).

---

## All Protocol-Significant Behavior MUST Be in the BT

There is no "simple enough to skip" threshold. Emitting activities,
transitioning RM/EM/CS state, creating or updating protocol-state objects, and
cascading to downstream behaviors (validate → engage/defer) are all BT nodes or
subtrees (BT-06-001, BT-06-005, BT-06-006). A behavior outside the tree is
invisible to analysis, audit, and explainability.

**Post-BT procedural cascade anti-pattern**: calling another use case from
`execute()` after the tree succeeds (`if bt.status == SUCCESS:
SvcEngageCaseUseCase(...).execute()`) hides the cascade. Express it as a child
subtree of the tree instead (`create_prioritize_subtree` in
`report/prioritize_tree.py` is the reusable engage/defer subtree).

### Procedural Glue Exception

`execute()` MAY contain infrastructure glue only: instantiate the BT, set up the
blackboard from the event, call `bridge.execute_with_setup()`, check the
status, extract output from the blackboard.

A call from `execute()` to a helper that writes to the DataLayer is **not**
glue, whatever the helper is named (CLP-10-020, ADR-0214). The ratchet
`test/architecture/test_no_dl_mutations_in_execute.py` resolves calls from a
received `execute()` transitively through anything defined under
`vultron/core/use_cases/` (module helper, `self._method()`, relative or
re-exported import, any depth), stopping at the package boundary, so a BT node's
write is never a violation. Its `KNOWN_VIOLATIONS` set is empty; a new entry
needs the issue that owns its removal. Trigger-side bodies get only the direct
rule (BT-15-001).

### Compose Trees, Never Chain Them (ADR-0214)

A received delivery runs **one** tree (CLP-10-005). If the work needs two trees,
write the tree that composes them: the door check, the expiry, the refusal and
the alternative branch are nodes, guards, `refusal_effects` and selectors inside
it, built by its factory. Python in a use case never chooses between trees or
runs one after another — not in `execute()`, and not in a helper it calls, which
counts as `execute()` (resolved transitively, as CLP-10-020 does for writes).
Reason: a step outside the tree is invisible to the ratchets and to a reader;
ADR-0022 rejected the Python-chosen cascade, and helpers had moved it one call
down (#4585). A one-node tree run by a helper "before the tree" is that
cascade: add the node to the tree instead.

Two shapes look like a second tree and are not:

- **A CASE_MANAGER clock decision** (an expiry) is a stage of the one tree,
  between the door guards and the precondition guards (CLP-10-025).
- **A drained out-of-order entry** is another delivery: replay the held
  `Add` that carried it through the receiving actor's inbox, never run its
  tree inline or from a node — a bridge run nested in a node hides the inner
  tree's internal error (SYNC-14-009). `ReplayHeldSuccessorNode` does this
  through `InboxReplayPort`, passed to the bridge as the `inbox_replay` context
  key; the port only queues.

### One Fixed-Shape Tree per Act (ADR-0207)

A tree's shape is fixed by the act; which case, which object and how many
entries are data, read from the blackboard in every tree (BT-25-003, BTND-01-008,
BTND-01-009). Reason: a tree built from its data must be rebuilt for each item, so
nodes end up building and running trees mid-run, which hides internal errors and
leaves subtrees no walk can reach.

- **Per-act values travel on named keys** (BTND-01-008, BTND-03-022). A node
  constructor and a tree factory take configuration only: a name, a port name, a
  role the node is built to check, a declared state, a child. A case, report,
  embargo or actor id, a carried object, or a role the act carries (the roles an
  Invite offers, a role Offer's role), is a key in the one key vocabulary.
- **A tree declares its inputs** (BT-25-006). The declaration is the tree's
  behavior contract, "given these values, this logic completes the act", and is
  what a published behavior spec renders. The runner raises a wiring error rather
  than tick a tree whose declared key has no source (BT-25-008).
- **The runner seeds what the message carries; a lookup node finds the rest**
  (BT-25-007, BT-25-009, BT-25-010). Copying an event's or a trigger request's
  value reads no store, so it happens before the tick. A value only the store
  holds (a report's case, a fault's refused entry) is published by a lookup node
  at the front of the tree, whose miss is a declared refusal; a pre-run read would
  put a store call back in the use case (ADR-0195).
- **One source per key per tree** (BT-25-011). A key is seeded or published, never
  both, so tick order cannot decide which value a node reads.
- **Where the pieces live.** Name a new key in `behaviors/act_keys.py`, reusing a
  key whose value means the same thing. Declare a tree's keys with
  `declare_inputs` (`behaviors/act_inputs.py`) on the node its factory returns;
  `tree_inputs` collects a composed tree's declarations. A key is seeded from the
  act's same-named attribute unless `declare_seeds` maps or withholds it. Reason:
  one checker, `seed_act_inputs`, serves both runners, so the rules cannot drift.
  A seeder that writes a key outside an output port implements
  `published_act_keys()` so the BT-25-011 check counts it, as `ActKeyScope` does.
  Bind ports only through the `PortRemappingHooks` hooks, never in `setup()`:
  the publisher check and the vocabulary ratchet read the hooks, not setup.
- **A received tree whose case only the store holds names it at run time**
  (BT-25-009, BT-25-011). Pass `case_lookup` to `create_receive_activity_tree`
  with `case_id=None`: the factory builds every case-scoped stage (commit,
  CASE_MANAGER gates, ledger position, sender sequence, clock decisions,
  refusal notice) to read `/case_id`, declares every key the lookup
  publishes, and refuses a lookup beside a build-time case. A tree that
  ledgers nothing (the ledger faults' `FindRefusedLedgerEntry`, SYNC-16-002)
  passes `commits_lookup_case=False`, so the case only gates and guards, as a
  build-time `manager_case_id` does. Reason: one shape whatever case the act
  is about, and no store read in the use case (ADR-0195).
- **A received use case only builds and runs its tree** (HP-01-044), and its
  refusals come from doors and node declarations, never a reader (HP-01-045).
  Reason: a store read or a reader refusal in the use case decides what no
  node declared (ADR-0195). Pinned by
  `test/architecture/test_received_use_cases_reach_no_store.py` and
  `test_received_readers_return_no_refusal.py`.
- **A trigger use case only sets up and starts its tree** (BT-25-009).
  `_prepare()` copies the request. Each value it names by id (the actor, the
  case, its CASE_MANAGER, a stored object, an Offer's report, a held Invite)
  is found by a `TriggerLookupNode`
  (`behaviors/trigger_lookups.py`) from `_input_lookups()`, run ahead of the
  clock decisions; a miss records the trigger's own error and logs at DEBUG.
  A lookup that reads a received activity subclasses
  `ReceivedActivityLookupNode`, which sets `READS_TRIGGER_PORT` to read the
  trigger's loader port, since core reads a received body only through that
  port (ADR-0149).
  An admission check that reads the store, such as an offer the CASE_MANAGER
  would decline, is a lookup too, keeping its refusal, and a record built from
  the store is built by a node from the seeded request fields
  (`case/nodes/content_offer_lookups.py`). Request-shape validation that reads
  no store stays in `_prepare()`.
  An arm that answers with nothing run, such as a pending repeat, goes in
  `_with_early_answer()`, behind the lookups and ahead of the clock decisions.
  Reason: a pre-run read puts a store call in the use case, and a check behind
  the clock decisions lets them commit for a request that is then refused.
  `_prepare()` writes nothing either: a write the request asks for, such as a
  peer it names, goes in `_after_lookups()`, behind every lookup and guard and
  ahead of the early answer, and a record the act authors is built in
  `_prepare()`, seeded with `with_act_keys`, and stored by a node of the tree
  (BT-15-001). Reason: a refused request then writes nothing, and a write
  beside the act's emit can share its `ActTransaction` (ADR-0146).
  Pinned by `test/architecture/test_trigger_use_cases_reach_no_store.py`, which
  fails on any DataLayer read or write outside the tree, and on any call of the
  trigger port there: its loader and builders read and write the adapter's
  store. A builder the tree runs, a closure or a method handed to a node, calls
  the port inside the tree. So the port is kept on the use case, never in a
  local the scan cannot follow.
- **A trigger whose act depends on a store value forks in its tree**: its
  lookup records the act, and a condition node picks the arm when the tree
  ticks (`behaviors/condition_fork.py`), never a factory chosen before the
  run. So the factories it forks between take no embargo and no act: they
  read `/embargo_id` or `/termination` from the lookup. The condition reads
  the lookup's record in the trigger's `result_out`, the record the use case
  reads after the run, so the fork and the result ask one question. Reason: a
  tree has one shape for every act (BTND-01-008, BT-25-009, ADR-0207), so the
  embargo accept and reject triggers build the owner's and a participant's
  arms both (`embargo/trigger_lookups.py`).
- **A trigger whose act differs at the CASE_MANAGER forks in its tree**, with
  `by_case_manager_role()` or `skip_at_case_manager()`
  (`behaviors/trigger_role_fork.py`), never on a `has_role` read before the
  run. Reason: the role is a store fact, so a pre-run fork is a store read in
  the use case, and the in-tree fork asks it once (BT-25-009, ARCH-24-008).
- **An executing actor that only the store can name is found by the driving
  adapter** and carried on the request, as the sync-log-entry committer is
  (`routers/demo_triggers/case_authority.py`, `committing_actor_id`). Reason:
  the runner needs the executing actor before the tree exists, since the
  tree's store follows it (BT-05-005), so no lookup node can find it; the edge
  already promotes references to full ids (ADR-0032), and the core use case
  still reads no store (BT-25-009).
- **Declare a key only once the composed tree has one source for it**
  (BT-25-011). The check counts every publisher in the tree, scopes included.
  So a case trigger cannot declare `/case_id` seeded while the clock-decision
  stage still wraps its nodes in `with_case_id`, and a received tree cannot
  while its shared stages use `with_case_id`. A key declared published needs
  exactly one lookup node, so a guard repeated across stages, such as
  `CheckIsCaseManagerNode` publishing `/case_actor_id` beside the path stage and
  `ResolveCaseManagerNode`, is folded first. Until then a reader of an
  undeclared multi-publisher key follows its own publisher in its own arm, as
  `terminate_embargo_bt`'s ask re-resolves the manager.
  Reason: a scoped copy and the seed can differ (a resolved case id against a
  short id), and tick order would choose between them. Pinned by
  `test_a_seeded_case_id_under_the_clock_decision_stage_has_two_sources`.
- **A subtree that is an act of its own publishes nothing to its tree.** A
  `RestoresActKeys` node (`ClockDecision`, or `with_local_act_keys(...)` from
  `behaviors/local_act_keys.py`) puts back every key its subtree publishes
  once its tick ends, and the one-source check counts no publisher below it.
  Wrap a subtree that finds its own embargo or case this way, as the owner's
  post-disclosure termination in the reject tree does. Reason: its value
  would otherwise replace the enclosing lookup's for every later node. The
  clock-decision stage's CASE_MANAGER gate seeds `/case_id` outside its
  decisions, so the bullet above still holds. Pinned by
  `test/core/behaviors/test_local_act_keys.py`.
- **A node moves to its keys before its factory does** (BTND-01-008/009). The
  factory still holds the value, so it seeds the moved node with
  `with_act_keys(node, {KEY: value})` (`behaviors/act_key_scope.py`) until its
  own Task removes the parameter; #6593 deletes the seeder. Reason: one PR per
  family stays reviewable. `test_per_act_parameter_ratchet.py` lists each
  remaining per-act parameter, tagged with its Task; delete an entry when its
  site moves, never add one.
- **A moved node declares and reads its keys through `behaviors/act_key_ports.py`**
  (`act_key_ports`, `act_key_remappings`, `act_value`, `optional_act_value`).
  Reason: one read gives every node the same answer to an unseeded key, a
  `VultronWiringError` naming it (BT-25-008). Read a key a later sibling inspects
  in `initialise()` and keep it on the node, since the seeding scope has ended by
  then (`ClassifySequenceNumberNode`). An optional read sees any `/case_id` on the
  blackboard, a seed or an earlier node's write, before it falls back.
- **A case trigger tree may declare `/case_id` seeded.** Reason: `run_trigger`
  resolves a short case id to the full id at the edge and refuses an unknown
  case there (ADR-0032, `adapters/driving/fastapi/case_reference.py`), so a
  request's `case_id` is a stored case's full id. Pinned by
  `test_trigger_routes_contract.py`.
- **Review every attribute-name seed.** `test/architecture/_act_seeding_table.py`
  records each act type's seeds, so a new property that matches a key is a
  reviewed diff. Withhold a match whose value means something else with
  `declare_seeds(type, {KEY: None})`, as the actor-recommendation answers do for
  their client-claimed `case_actor_id`.

- **A node never runs a tree** (BT-25-001). Compose the subtree as a child, and
  turn the parent's "branch on the nested result" into a Selector or Sequence.
  `test/architecture/test_nodes_run_no_nested_tree.py` fails on any site it
  finds, named `<path>::<qualname>`; only the act's own runners are pinned, in
  `TREE_RUNNER_EXEMPTIONS`.
- **A run-time count is a loop over a work list** (BT-25-002/003). An upstream
  node writes the list; `WorkListLoop` (`core/behaviors/work_list_loop.py`)
  writes each item to its item key and ticks one fixed subtree per item, which
  reads the item from there. The ledger commit is such a subtree. Write `[]`
  for nothing to do: a missing list is a wiring error, not an empty one.
  A node that commits several entries subclasses `ComposesLedgerCommits`
  (`core/behaviors/sync/commit_entries.py`): it plans every entry, publishes
  them with `_publish_entries`, and its refusal names `_refused_entry()`.
  A loop that must go on past a refused item puts a `Selector` under the loop
  whose last arm logs the refusal and succeeds, with each item seeded through a
  `SeededKeysDecorator` under `LocalActKeys` (`ExpireInvitationsNode`,
  `embargo/nodes/invitation_expiry.py`): the loop itself stops at a failure.
  A raise escapes every arm, so the first arm also turns a refusal an item
  raises into its `FAILURE`; that item's own transaction has rolled back.
- **A sent activity is built at its entry's turn, not in the step.** The build
  stamps the sender's ledger tail (SYNC-18-002), so an activity built before
  earlier entries commit states an old tail; plan it with
  `ComposesLedgerCommits._sent_at_its_turn()` and decide its rows from inputs
  known up front (the relay's RSVP stamp, a derived or minted id).
- **Build per act, release at the end of the run** (BT-25-004, BT-25-005). A reused
  tree carries node attributes across acts; py_trees releases no blackboard
  client, so the runner unregisters every client the tree registered with
  `clear=False`, leaving key restore to the bridge (BT-17-007).
- **Node code attaches its clients; only a runner builds a bare one**
  (BT-25-004). Reason: the release walks each node's `blackboards` list, which
  only `attach_blackboard_client` fills, so a bare `py_trees.blackboard.Client(`
  in a node is never released. The runners' own clients are pinned in
  `RUNNER_CLIENT_EXEMPTIONS` (`test_no_bare_blackboard_client_in_nodes.py`).
- **A built tree runs once** (BT-25-004, BT-25-005). Reason: the release ends
  every client the run held, and `setup()` re-attaches only its own, so a
  build-time client (a call-out seam, a `Capability`, an `Actuator`) reads as
  released on a second run. See `release_tree_clients` in
  `core/behaviors/blackboard_scope.py`.

### The Received-Side Stages (ADR-0214)

A received-side tree composed via `create_receive_activity_tree`
(`vultron/core/behaviors/case/receive_activity_tree.py`) runs its stages in a
fixed order (CLP-10-006, CLP-10-010): door guards, intake, the ledger-position
answer, clock decisions, guards, commit, effects. Each door can end the run, and
nothing is written before the last one admits the message (ADR-0214).

1. **Door guards** — in ADR-0214's order: the addressee check (HP-01-005),
   the seen-before door (`case/nodes/seen_before.py`), the path stage
   (HP-01-035), the post-close write boundary (CM-23-013), the closed-sender
   door (CM-23-018) and the sender guard (HP-01-006). A case the receiver does
   not hold is refused by the path stage, on the no-case path, never by a
   `read_case` in `execute()` (HP-01-039); a tree whose act names its case by
   reference passes the factory's `held_case`, so that refusal names the
   activity too (AKM-03-006). The received-tree runner
   reads a door's answer first, through `door_refusal`
   (`behaviors/case/received_run/`, ADR-0195); never run a door guard as a
   one-node tree ahead of the received tree, the chained shape CLP-10-005
   forbids (ADR-0214).

   The seen-before door answers a resend from the message's one record, by
   its stage, and the run ends there: a receipt stub is `REFUSED` with the
   stub's reason, an archive is `SKIPPED`, a record owed a replay is
   `SKIPPED`. A `HELD` or `HANDLED` record owing nothing passes, because runs
   are serialized per actor and such a record was left by a run with no
   verdict (CLP-10-074). A nested tree has no seen-before door of its own
   (`nested=True`, CLP-10-081). It compares no bodies; ingress does
   (IE-10-002).

   `CaseOpenToExternalWritesNode` (`case/nodes/post_close.py`) is the
   CM-23-013 write boundary, beside the sender guard, because whether a
   closed case takes the write is a question about the case once the message
   is known to be the receiver's: at the case's CASE_MANAGER, once the ledger
   holds its own `RM.CLOSED` status entry (`case_is_fully_closed`,
   `core/predicates/case_closure.py`), it fails the tree so no commit, effect,
   or emit runs; on every other store it passes, so replicas keep applying the
   closure fan-out. A tree opts out only with a `PostCloseExemption`.
   `post_close_reply` takes emit-only nodes that answer the refusal; only the
   close-case tree passes one (`Refuse(Leave)` under
   `ActorConfig.post_close_reply = refuse`). Every other late activity is
   dropped with no reply (ADR-0131, CM-23-045).

   The factory places the addressee check, `ActivityAddressedToReceiverNode`
   (`case/nodes/addressee.py`), in every received tree, labelled with the
   tree's name, as its first door: a copy not addressed to the receiver is
   `REFUSED`, leaves only a receipt stub, and acts on nothing (HP-01-005).
   "Addressed" has one definition,
   `addressed_to_receiver()`: the receiver sent it, is in `to`, or belongs to
   a `{case_id}/participants` collection `to` names; `cc` and an empty `to`
   address nobody. Never write a tree's own copy of the check or a Python
   pre-check in `execute()`; a tree that must differ passes a registered
   `AddresseeExemption` with its reason (a subtree whose enclosing tree runs the
   check), and
   `test/architecture/test_received_tree_addressee_guard.py` pins each use.
   The check reads `event.activity`, so a registry entry must set
   `include_activity` or every delivery of that message is refused.

   Ask the receiver's role once, in the path stage, and never again in the
   same tree. `ReceivedPathNode` (`case/nodes/received_path.py`) reads
   `has_role(actor_id, case_id, CVDRole.CASE_MANAGER, dl)` and the answer is
   the *manager*, *participant replica* or *no case yet* path; the sender
   guard's at-the-CASE_MANAGER and at-a-participant arms read that answer, so
   one cause gives one verdict (HP-01-012, HP-01-036). A tree gets the stage
   by declaring the paths its message type handles, once, as the factory's
   `paths=` argument (HP-01-038). Declare a branch per path the type does real
   work on, never a narrower set with an ungated effect making up the
   difference. A handler reads the answer with `received_path(tree)`
   (`behaviors/case/received_run/`), never by inferring "not the manager"
   from a gate skip anywhere in the tree.

   Read the declaration off the use case's sender rule, then narrow it. The
   non-empty sides of the rule are the baseline, because an empty side already
   admits no sender (HP-01-008) and HP-01-036 maps the three sides onto the
   three paths, so a declaration of exactly those sides refuses nothing the
   sender guard did not already refuse.

   Narrow by what the **receiver** on a path has to do, never by the sender
   kinds the side lists. A kind set that merely omits the `CASE_MANAGER` kind
   does not name an empty participant side: the CASE_MANAGER holds a
   participant record of its own, so `PARTICIPANT` and `ACTIVE_PARTICIPANT`
   both admit it as a sender at a participant. Reasoning from the kinds
   narrows the four RM declarations (`Engage`, `Defer`, `Validate`,
   `Invalidate`) to the manager path, and all four need both: the CASE_MANAGER
   fans the admitted act out to the roster, and each replica must pass the
   door to archive its copy and converge from the ledger (PCR-03-001,
   RSH-08-003). So keep the replica path wherever the act is relayed, even
   when every effect of the tree sits behind the CASE_MANAGER gate and the
   replica's own verdict is a refusal.

   Drop a path only where no receiver on it ever holds the message — the
   answer to a request the CASE_MANAGER alone made, which reaches that
   CASE_MANAGER and nobody else.

   What proves a dropped path depends on how the type picks its recipients.
   A **directed** type names one resolved addressee (`to=[case_manager_id]`),
   so its one emit site proves the narrowing: cite it. A **roster-broadcast**
   type takes its addressees from a selection in
   `core/participants/recipients/`, so the narrowing is a claim about roster
   shape that only an end-to-end run can falsify. Name the scenario that would
   deliver the type to the dropped path, and run it (`test/demo/` is
   marker-gated, so it needs `-m ""`). An owner that is its own CASE_MANAGER is
   a participant of its own case, so "the CASE_MANAGER sends it, so it does not
   receive it" does not hold. A wrong narrowing shows as `REFUSED`, which
   `expect_no_inbox_refusals` catches (#5042).

   A tree whose work is scoped to no case and identical on every path
   declares no paths at all, because no branch of it would use the answer a
   stage resolved (HP-01-038). Pin it in `UNDECLARED_PATH_EXEMPTIONS`
   (`test/core/behaviors/test_declared_received_paths.py`) with its own
   reason; there is no inventory of declarations still owed, so a tree that
   does path-dependent work declares: the intake-only trees archive and refuse,
   the malformed-Invite fault answers its sender wherever it landed, and the
   dead-letter tree stores the receiver's own diagnostic for any activity
   whose `object_` URI did not resolve — so it is no message type's tree, and
   there is no type whose paths it could name.

   Widen with the no-case path where the type precedes or establishes its
   case (HP-01-041), and with the manager path where a redelivery can reach
   the CASE_MANAGER of a case this actor created only after the first
   delivery — which is why `Create(CaseProposal)` declares the manager path
   beside the no-case one. Each declared path is judged by its own side of the
   sender rule — `at_case_manager`, `at_participant`, `outside_case` — so a
   widened declaration states that side in the rule too (`SenderRule.on_every_path`
   for the stub Invite and the first `Add`), or the path refuses every
   sender (HP-01-036). Every declaration in the
   migrated areas, and the disposition each gives a non-manager receiver, is
   pinned in `test/core/behaviors/test_declared_received_paths.py`.

   Work that belongs to some declared paths and not others is an `OnPaths`
   declaration in `precondition_guards` or `replica_effects`, which the
   factory builds into a `PathBranch` (`case/nodes/path_branch.py`):
   `OnPaths.at_case_manager` for the CASE_MANAGER's own adjudication guards,
   `OnPaths.off_case_manager` for what no CASE_MANAGER does, narrowed to the
   paths the tree declared. The branch reads the stage's answer, so it
   replaces a role gate the tree used to build for itself rather than adding a
   second role read (HP-01-036). Never build the branch in a tree module: the
   factory owns it, as it owns the CASE_MANAGER gate.

   A tree that declares one path runs its guards **bare**. A gate wrapped round
   a guard in a manager-only tree is dead code whose skip arm is unreachable,
   and it reads as a second asker of the role question
   (`test/architecture/test_received_path_role_question.py`); drop it in the
   same commit as the declaration, and let the guard keep the gate body's name
   so the built tree still reads the same.

   The declaration also says where a diversion may run, and nothing beside it
   does: a tree declaring the manager path alone has already refused every
   other receiver, so its diversion needs no gate of its own and may commit its
   own entry, while a tree that also declares a non-manager path has a
   diversion that is the receiver's own answer — no case-state write, no entry,
   and every emit behind one of BT-17-008's two guards (CLP-10-026,
   BT-17-008, RSH-08-003).

   A branch off the manager path is not itself a guard for an emit inside it:
   the path says the receiver is not the CASE_MANAGER, which is not the same
   as saying the emit is that receiver's own to send, so
   `ungated_emitters()` keeps walking into the branch. What bounds such an
   emit is the second arm — a leaf carrying `SpeaksForExecutingActor` that
   admits the executing actor alone, ahead of the emit in a `Sequence` or as
   the inverted first arm of a `Selector`. Most such emits already had one,
   which is why the exemption registry holds only the few that can carry
   neither guard (`notes/bt-pitfalls.md` § "A Received Tree Gets Its
   CASE_MANAGER Gate From the Factory").

   The reason an undeclared path is refused with is composed from the resolved
   path and the declaration, in `undeclared_path_reason()`, and nowhere else
   (HP-01-039). One fixed string will not do: "not the CASE_MANAGER of case X"
   is false of the receiver a replica-only declaration refuses, which is the
   case's actual CASE_MANAGER, and HP-01-005 wants a reason that names what is
   missing — a branch, not the role. Add a path to `ReceivedPath` and you owe
   that function a clause true of every receiver on it.

   The stage reads the role in the tree's commit case, else its
   `manager_case_id`, else the case its `sender_context` names (HP-01-040,
   `path_stage_case_id()` in `case/receive_stages/doors.py`). The last step is
   load-bearing: a tree that commits nothing passes `case_id=None`, and
   without it every such delivery would read the no-case path. A tree whose
   case only `case_resolution` resolves may declare the no-case path alone,
   and only with a rule whose `outside_case` side admits no sender; any other
   declaration raises `VultronWiringError`, because `case_resolution` runs
   after the path stage, which then reads the no-case path every time
   (`received_path_stage()`, HP-01-036).

   `has_role()` (`core/participants/role_predicate.py`) is the only sanctioned
   way to ask whether an actor holds a role in a case: it reads the roster
   fresh per message, because a role belongs to an `(actor, case)` pair and
   changes while the case runs (CM-02-011). It answers `CVDRole.CASE_MANAGER`
   from `resolve_case_manager_id`, never from its own roster scan, so the
   stage and every `CheckIsCaseManagerNode` in the tree cannot disagree on a
   roster that records the role twice (ARCH-24-007). No case yet either waits
   or proceeds: a case-scoped type is held by the inbox's defer check until
   its case is known, so only a type that precedes or establishes its case
   declares the no-case branch (HP-01-041; `CASE_PRECEDING_SEMANTICS`,
   `CASE_BOOTSTRAP_SEMANTICS` in `core/models/events/case_context.py`). A
   report-scoped verdict built with no case for its report declares it alone,
   with an empty `outside_case` side, since the inbox cannot hold it for a
   case it does not name.
   Every received-side site that still asks the role question another way is
   listed in `test/architecture/test_received_path_role_question.py`, and
   every site that still derives the authority *boolean* from an ingredient in
   `test/architecture/test_role_authority_resolver.py`; both sets only shrink
   (ARCH-18-001, ARCH-24-009).

   Two questions, two functions, and only the second is bounded.
   `resolve_case_manager_id` answers *who* the authority is and returns an id
   that addressing needs; most of its call sites want exactly that and are not
   in scope. `has_role(actor_id, case_id, CVDRole.CASE_MANAGER, dl)` answers
   *whether this actor* is the authority and is the only source of that
   boolean (ARCH-24-008) — for any actor, not only the receiver: the sender,
   an Offer's target and a stored act's author all go through it. Two
   spellings are forbidden because each answers differently from the
   predicate in a case that happens (ARCH-24-009):

   - **comparing the resolver's returned id** against another actor id, in
     any spelling including `same_actor_id`. It is exact on the id, so an id
     differing only by a trailing slash fails its own authority test
     (OID-01-006). Comparing against `None` is not this: "does the case name
     an authority at all" is a fact about the case and stays legal.
   - **testing a participant's role list** for `CVDRole.CASE_MANAGER`,
     directly or through a helper over a role list. A list says "this record
     holds the role" while the resolver names the first holder in roster
     order, so on a roster recording the role twice (CM-33) a tree admits on
     one answer and skips the effect gated on the other (HP-01-005). That is
     why `vultron/core/predicates/roles.py` has no `CASE_MANAGER` sibling to
     its `has_vendor_role`: the helper hid the one site the old name-keyed
     check could not see (#5921).

   The check is on the call, so it needs no list of sanctioned classes and a
   renamed node cannot drop out of its scope (#5535).

   A tree whose sender may already be closed on the case and whose answer must
   be told apart (a `Leave`, a stub or full-case Invite reply) passes
   `closed_sender=ClosedSenderCheck(sender_id=..., closes=...)`: the factory
   places the door after the addressee check, so a sender the case records as
   closed stops the tree with nothing committed or sent. For an act that does
   not close its sender (`closes=False`) the door declares the refusal itself;
   a tree whose act closes it passes `reader=closed_sender_reader`
   (`behaviors/case/received_run/`), which reads the repeat as `SKIPPED`
   (CM-23-018, ID-05-003). Declare it on the tree; never run the check as a
   tree of its own or write it per handler.

   When the case the sender is checked against is resolved at run time, the
   guard still comes from the factory (HP-01-025). Pass the read-only
   `CaseResolving` steps that resolve it as `case_resolution`; they run just
   before the guard, so an unknown case is refused as such (#2255). A tree
   whose case only the store holds passes `case_lookup` too (the report
   verdicts' `FindCaseForReport`): it runs ahead of the path stage, publishes
   `/case_id` and never refuses, so the path stage reads the role in the case
   it found, and the tree's miss guard (`CaseFoundForReport`) declares the
   refusal where the declaration puts it (BT-25-009, BT-25-010). Reason: the
   path stage needs the case, and a lookup that refused would replace the
   path stage's and the sender guard's reasons. The lookup is no door
   (ADR-0154): it decides nothing, so handling nodes may read its key. A
   ledger activity's tree passes a
   `LedgerActivityContext` instead: its nodes read the case from the entry the
   activity carries (`Add` and `Reject` of a `CaseLedgerEntry`). Never
   place a sender check after a write: a snapshot an activity carries is
   stored only once its sender is admitted (HP-01-006). Nor store it among the
   guards: a guard checks what the activity carries and writes nothing, and the
   store is an effect of the committed act, so a refusal stores nothing
   (CLP-10-006, CLP-10-010). A participant's `Join`, `Ignore` or `Leave` names
   its case and carries no snapshot, so its tree stores nothing from it
   (ADR-0165).

2. **Intake** — `IntakeReceivedActivityNode` (`case/nodes/intake.py`)
   records the received activity exactly as received, as the message's one
   `HELD` `ReceivedActivityRecord`, whose id the *receiver* derives
   (`build_id(sender_activity_id)`), carrying the sender's id for reverse
   lookup. It stores the event's sealed `received_evidence` and nothing
   derived from it (ADR-0149), and keeps nothing in memory for a later stage:
   whether a delivery is new is the seen-before door's answer (ADR-0214).
   Never store under the sender's id: one id-keyed table per actor lets a
   sender squat an id we derive for our own records. Readers load the record
   (`read_received_activity`), never parse it themselves. Intake decides
   nothing, ledgers nothing, and writes nothing else (CLP-10-038); it runs
   after the doors and before the guards, so the body is there for every
   stage that reads it, the refusal notice included. What the receiver
   *keeps* is decided after the tree, by the inbox's outcome stage: applied or
   skipped archives the body, refused leaves a bodiless receipt stub
   (CLP-10-018, CLP-10-073). An object carried inline (case, note, status,
   embargo) is a message shaped like that object; the record core keeps is
   written by an effect node after the guards, because a stored case row *is*
   the replica (PCR-03-004, CBT-01-005).

   After intake, in every tree whose `SenderCheckContext` names a case,
   the factory places the CASE_MANAGER's answer to the sender's stamped
   `ledgerPosition` (`create_ledger_position_stage`, SYNC-18-004/005/007): it
   records a held position, replays a lag and re-seeds a split, and never
   decides the act. It is the one write ahead of the commit besides the clock
   decisions (CLP-10-006, CLP-10-010 stage 2a): it records replication state and
   may queue a replay or re-seed, but commits no entry. Reason: it answers the
   sender's position whatever the act's outcome (SYNC-18-007). See
   `notes/sync-ledger-replication.md` § "Every Case Activity States Its Sender's
   Ledger Position (SYNC-18)".
3. **Clock decisions** — a decision the CASE_MANAGER takes from its own clock or policy
   before judging the activity: an expiry, or the embargo end-time check (CLP-10-025).
   It runs after the door guards, so an unentitled sender never makes it write, and
   before the guards, because it is ledgered even when the activity is then refused (an
   overdue invitation timed out before a late Accept is judged, CM-28-015). A deadline
   whose passing changes no case-file record, the ownership Offer's `end_time`, is no
   clock decision: the guard reads it and nothing is ledgered (CM-21-043, ADR-0152). It
   runs only at the CASE_MANAGER, commits only its own entries — one per AS2 activity it
   needs, never the received activity's — and reads only the clock, policy and the
   case's ledger and file. The end-time check is about the case, so the factory adds it
   to every tree with a case and both door guards (`case_clock_decisions`), and a
   case-scoped trigger runs the same gated stage in its own tree, after its input
   lookups and ahead of its effects (BT-15-003). A commit the ledger refuses logs a
   warning and does not end the tree; an internal error does. A decision built from
   CASE_MANAGER commit nodes, which raise on a failed commit, must judge the ledger's
   refusal (a gapped prefix, SYNC-10-001) as FAILURE before it commits, as
   `end_time_clock_decision` does with `CheckLedgerFreshnessNode`.
   Pass the decision as `clock_decisions`: the factory wraps each in a `ClockDecision`
   inside a `ClockDecisionStage` (`case/nodes/clock_decision_stage.py`) behind a
   CASE_MANAGER gate, and refuses one that holds the received activity's commit, or a
   tree with no `sender_rule` or with a `post_close_exemption`, where a door guard would
   not run before the decision writes (HP-01-006, CM-23-013). The embargo Invite expiry
   (`invite_expiry_decision`) is a clock decision, as is the overdue-invitation sweep
   (`embargo_clock_decisions`, CM-28-015), which every received embargo tree passes and
   `SvcEmbargoTriggerBase` adds to its triggers' stage; never run one as a tree of its
   own before the received tree.
4. **Guards** — read-only precondition checks that return FAILURE to refuse and
   write nothing. A guard whose failure refuses the activity returns
   `self._refuse(reason)` (`DeclaredRefusalMixin`, `ReportsRefusal`), so the
   received runner reports `REFUSED` with that reason and no handler reader
   names it; a local fault stays a plain FAILURE. A `Diversion` that answers
   a delivery it refuses sets `refuses=True`, so its `DiversionStage`
   declares the condition's reason once the answer completes (MSM-07-012);
   one whose answer only notifies a refusal that stands without it also sets
   `refuses_unanswered=True` (the P/X/A `Reject`, EMB-01-002).
   A refusal goes to the process log and, where the protocol calls for an
   answer, back to the sender — never to the ledger (CLP-04-007).
   The factory adds that answer, the refusal notice, to every tree that commits
   to a case and has precondition guards, unless the tree names a registered
   `RefusalNoticeExemption`; a tree passes only further feedback (the RSH-06-004
   note) as `refusal_effects` (CLP-02-005, CLP-10-041). The factory wraps the
   guards in a `PreconditionGuardStage` (`case/nodes/refusal_stage.py`) that
   runs the refusal effects, each best-effort on its own, only when a
   precondition guard (not the sender guard) fails, inside a CASE_MANAGER
   gate (a resend never reaches it: the seen-before door answered it), and
   skips them on a failed guard whose
   `failed_as_repeat` is set (`ReportsIdempotentRepeat`, the repeat a handler
   reports `SKIPPED`), on a delivery a `Diversion` among the guards took,
   which its diversion already answered (CLP-10-026), and on the re-run of a
   record a run left in holding, which its `first_run` condition reads from the
   record (CLP-10-044): the first run may have answered. The RSH-06-004 note's
   id is derived from the CASE_MANAGER, the received activity and the note's
   kind, so a re-run that reached the effects would record nothing twice. A
   guard turns only a `VultronRefusalError` into a refusal
   (`vultron/errors.py`): any other error is internal and is never answered
   with a notice. The stage then fails with the guard's reason, so nothing
   of the assertion commits and the handler reads `REFUSED`. A refusal effect
   must be `EmitCapable` and hold no `StateWriteCapable` node, except the
   CASE_MANAGER's own note (`_CommitCaseManagerNoteBase`, RSH-06-004), which
   commits itself as its own `add_note_to_case` entry: a participant refuses a
   direct `Add(Note)`, so a note reaches it only through the ledger (#4829). Do not
   hand-build a `Selector[guard, emit]`: the emit would run ahead of the commit
   on an admitted delivery.
5. **Commit** — the CASE_MANAGER ledgers the received activity as received, a
   postmark on the envelope (ADR-0107, CLP-07-011); it never rebuilds the
   assertion from processed state. Every commit goes through
   `CommitCaseLedgerEntryNode`; a received `execute()` never commits (BT-06-006).
6. **Effects** — apply the admitted assertion to the local replica and enqueue
   cascades. `replica_effects` run on every replica; `manager_effects` run only
   at the CASE_MANAGER, inside the gate the factory adds (BT-17-008; see
   `notes/bt-pitfalls.md` § "A Received Tree Gets Its CASE_MANAGER Gate From
   the Factory"). In a tree that commits to a case the factory runs the commit
   and both effect lists in one `ActTransaction` by default, so the act's
   entry becomes durable only when the act commits, and a failure keeps
   nothing (CLP-07-015, ADR-0214); only a registered `OneActExemption`
   (CLP-07-024) opts a tree out. So an effect that fails as a normal outcome
   (a withheld status adoption) must not return FAILURE, or the act loses its
   entry: make it the success arm of a Selector. Read the stages through
   `received_stages()`, which opens that block in place.

**Intake is the only path that stores the received activity** (CLP-10-019). Do
not add a per-tree store node or handler-local store helper. A receive tree
that does not compose through the factory runs no doors and no intake; the
exceptions are an exact set, `KNOWN_FACTORIES_BYPASSING_THE_STAGES`, in
`test/architecture/test_receive_side_staged_order.py`, each with its reason.
The ratchet also checks that the factory *returns* the shared factory's result
(`KNOWN_FACTORIES_NESTING_THE_STAGES`, empty): nesting it under a hand-built
root runs something before the doors. A tree that needs a branch ahead of the
receipt commit uses an outer factory with `case_id=None` (intake, no commit)
and an inner factory per arm that commits, built `nested=True` so it runs no
seen-before door or intake of its own: a second intake would read the first
run as a re-run (ADR-0214). Intake
records nothing when the event carries no activity, so
a semantic-registry entry must set `include_activity=True`. A slot a
message's meaning requires (its case id, its inline object) is a required slot
of its event subtype (`required_slots`, read through `VultronEvent._required`),
so a message without it fails extraction before dispatch and leaves no receipt
stub (ARCH-10-001, ADR-0032). Never refuse it from `execute()`:
`test/architecture/test_received_use_case_execute.py` fails on a
`HandlerResult.refused(...)` returned before the run (CLP-10-007). Factories that
still refuse a missing value return `create_incomplete_activity_received_tree`
(intake, then an `ActivityIncompleteNode` guard), never a separate refusal run
(CLP-10-005); a new required slot goes on the event instead.

**The factory commits only when given a `case_id`**, and CLP-10-013 requires a
commit exactly when the received `(type, object)` pair is a canonical payload
signature (`_CANONICAL_PAYLOAD_SIGNATURES`); otherwise the CASE_MANAGER would
refuse its own commit. The `Announce(VulnerabilityCase)` tree passes
`case_id=None` by decision: only the CASE_MANAGER sends it and only replicas
receive it, so the gate could only skip. The CASE_MANAGER's own acts
(`Update(VulnerabilityCase)`, `Create`/`Update(CaseParticipant)`,
`Create(EmbargoEvent)`, `Create`/`Update(EmbargoConsent)`) have no received
tree: the registry recognizes each and the dispatcher reports "no use case
found" (SE-05-005, ADR-0140). `Create(CaseStatus)`, `Create(ParticipantStatus)`
and a `Create` of any non-embargo `Event` have none either, and resolve to
`UNKNOWN`: storing the
record they carry would change the case file with no entry (CLP-07-013), and
the protocol does not allow them:
each record enters a case only by its one attaching message (VAM-01-011,
ADR-0137).
Every other tree whose activity is canonical passes `case_id`, with its
refusing nodes in `precondition_guards`, so a refused activity leaves no entry.

### Trigger/Received Parity

The BTBridge requirement applies equally to trigger-side `execute()` methods.
RM transitions, `EmbargoLifecycle` calls, and `ParticipantStatus` writes with a
specific `rm` state are protocol-significant (BT-15-001, BT-06-006): they live in
BT leaf nodes run via `bridge.execute_with_setup()`, never inline in
`execute()`. On a non-`SUCCESS` status the trigger raises with
`BTBridge.get_failure_reason(tree)`.

---

## Simulation-to-Prototype Translation Strategy

Use the simulation trees in `vultron/bt/` as **architectural reference**, not
code to reuse; the custom engine's initialization is incompatible with
py_trees.

1. Find the simulation tree in `vultron/bt/report_management/_behaviors/` (or
   the embargo/case equivalents).
2. Keep its sequence/fallback composition and node ordering.
3. Map condition nodes (e.g. `RMinStateValid`) to `Behaviour` subclasses that
   check DataLayer state.
4. Replace fuzzer nodes with call-out points (`notes/call-out-configuration.md`);
   the fuzzer catalog is `docs/developer/reference/bt-fuzzer/index.md`.
5. Preserve state-transition order and precondition checks; wrap state changes
   in DataLayer updates; emit ActivityStreams activities to the outbox where the
   simulation emits messages.

`vultron/bt/case_state/` has only `conditions.py` and `transitions.py` (no
`_behaviors/`): build case nodes from the ActivityPub how-to docs, using those
as state-machine reference. In `vultron/bt/embargo_management/`, `Accept` is an
**activity type** that triggers `PROPOSED → ACTIVE` (or `REVISE → ACTIVE`), not
a state; `states.py` is the authoritative state list.

**Source of truth priority** when the sources conflict:

1. `docs/howto/activitypub/activities/*.md` — process descriptions, message
   examples, workflow steps.
2. `vultron/bt/report_management/_behaviors/*.py` — state-machine logic, tree
   composition.
3. `docs/topics/behavior_logic/*.md` — conceptual diagrams, motivation.

### py_trees Fuzzer Node Home: `vultron/demo/fuzzer/`

py_trees re-implementations of `vultron/bt/` fuzzer nodes go in
**`vultron/demo/fuzzer/`**, never `vultron/core/behaviors/` (BT-16-004): they
are simulation stubs for call-out points, not protocol
behavior. Modules mirror the simulator: `base.py` (probabilistic base types),
`embargo.py`, `messaging.py`, and `report_management/`.
`vultron/bt/vul_discovery/fuzzer.py` is intentionally not ported: discovery
happens upstream of Vultron, which starts at `Offer(VulnerabilityReport)`.

Each fuzzer node's docstring names (BT-16-005):

1. its semantic function in the CVD process;
2. the external input it simulates — **system integration**, **human
   decision**, or **environmental check**;
3. its approximate success probability (the `WeightedBehavior` subclass);
4. its automation potential (High / Medium / Low / N/A).

---

## EvaluateCasePriority: Outgoing Direction Only

`EvaluateCasePriority` (`vultron/core/behaviors/report/nodes/conditions.py`) is
for the **outgoing direction**: the local actor deciding whether to engage or
defer a validated report. The receive-side `EngageCaseBT` and `DeferCaseBT`
(`report/prioritize_tree.py`) do not use it; they record the **sender's
already-made decision** in the sender's
`CaseParticipant.participant_statuses[].rm.state`. Activities are state-change
notifications, not commands, so a received `Join`/`Ignore(VulnerabilityCase)`
needs no policy evaluation.

## RM Is Participant-Specific

Each `CaseParticipant` carries its own RM state in
`participant_statuses[].rm.state`. Handlers such as engage/defer update
participant-level RM state; there is no case-level or flat report RM status. The
CASE_MANAGER creates the case and its participants from the report receiver's
`Create(CaseProposal)` (ADR-0041; `notes/case-proposal.md`).

---

## Related

- `notes/bt-canonical-reference.md` — canonical CVD protocol BT subtree map,
  node symbol legend, BT-IDM anti-patterns
- `notes/bt-composability.md` — composing trees from subtrees
- `notes/bt-pitfalls.md` — per-pitfall notes on blackboard semantics,
  idempotency, role guards
- `notes/use-case-behavior-trees.md` — tree-is-the-documentation and no
  post-tree cascades
- `notes/protocol-event-cascades.md` — cascade gaps and BT subtree fixes
- `notes/vultron-bt.txt` — full canonical CVD protocol BT dump (read-only)
