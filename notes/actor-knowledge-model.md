---
title: Actor Knowledge Model — Implementation Notes
status: active
kind: guidance
description: >
  Rules for enforcing the Actor Knowledge Model: no cross-actor DataLayer
  access, this codebase's full-inline-object rule for outbound activities (a
  prototype shortcut, not a protocol rule, except for the bootstrap `Create`'s
  case and participant records, CBT-01-007), the outbox last-resort guard, and
  the peer-record subtree a trigger's tree runs to resolve and record a peer it
  names, and how an actor known only by URI travels (AKM-05, AKM-02-006).
related_specs:
  - specs/actor-knowledge-model.yaml
  - specs/testability.yaml
  - specs/case-bootstrap-trust.yaml
  - specs/message-validation.yaml
  - specs/behavior-tree-node-design.yaml
  - specs/behavior-tree-integration.yaml
relevant_packages:
  - vultron/wire/as2
  - vultron/wire/as2/factories
  - vultron/core/behaviors
  - vultron/core/use_cases
  - vultron/adapters/driving/fastapi
  - vultron/adapters/driven
  - vultron/core/ports
related_notes:
  - notes/case-bootstrap-trust.md
  - notes/spec-authoring-rules.md
---

# Actor Knowledge Model — Implementation Notes

Companion to `specs/actor-knowledge-model.yaml`.

## The Core Invariant

An Actor knows only what it has **received** via AS2 activities. There is no side
channel, no shared memory, and no DataLayer access across Actor boundaries, even
for co-located actors. Do not describe isolation as "avoiding a round-trip to the
sender's DataLayer": that framing implies the access is possible but skipped.

Corollary: **a bare object URI is resolvable only if the recipient holds the
object or can dereference it.** The protocol allows an object inline or by a
reference the recipient can fetch (AKM-02-002, AKM-03-001), except in the
bootstrap `Create(VulnerabilityCase)`, which carries its case and participant
records inline because its receiver has no trusted source to fetch from yet
(CBT-01-007, ADR-0170); nothing in it is fetched (AKM-05-007). Its report may go
by reference: the receiver offered it. This codebase
dereferences narrowly: the inbox fetches an object only for an activity no
pattern matches because of it (`UNKNOWN_UNRESOLVABLE_OBJECT`), a replica's
replaced embargo, and a proposer's profile (AKM-05-007). A bare `object` matches
no pattern that tests the object by its type (SE-01-006), so an activity whose
`object` the recipient lacks is fetched for before it reaches a handler. A bare
`target` or `context` still matches (SE-01-007) and its handler decides. A typed
reference (`id` and `type` only) of any type routes by its type. In the `object`
chain, rehydration puts the held object of that type in its place; a reference the
receiver lacks becomes its bare id and is fetched like one, and one held as another
type becomes its bare id and is refused. In `target`, `context` and the other slots
it is not rehydrated: it reaches core as an id and type, like a bare `target`
(MV-10-011, ADR-0198, `vultron/wire/as2/typed_reference.py`).
Keep inlining: every fetch is a round trip. The fetch runs inline, holding the activity;
a queue that resolves references ahead of handling is a possible later step, not
planned.

## This Codebase Carries Full Inline Objects

Inlining is a prototype shortcut, not a Vultron rule (maintainer ruling
2026-10-14, #4599; see `notes/spec-authoring-rules.md`), except for what the
receiver cannot already hold: the bootstrap's case and participant records
(CBT-01-007). The bootstrap's report is inlined only as a prototype choice: its
receiver offered it (maintainer ruling 2026-11-02, #5691). The project specs are
AKM-02-004 (inline every object the recipient cannot hold), AKM-03-003 (inline
every activity `object`) and AKM-02-005 (`target` reduces a case to its URI).
A ledger snapshot inlines nothing of its own: it records the activity as sent,
references included, so what a sender inlines is what the hash chain covers
(CLP-07-006, CLP-07-011).

- Pass the domain object, not its `.id_`, as `object_` and as `target` (e.g. the
  full `VulnerabilityCase` as the `target` of an `Add`); the factory reduces a
  case in `target` to its URI (AKM-02-003, AKM-02-005).
- `actor` is an ID reference, and must be the sender's own ID.
- When in doubt, include the full object. Tracking what a peer has already seen,
  to skip redundant transmission, is a `PROD_ONLY` MAY, not prototype work.
- Builders in `vultron/core/use_cases/` and `vultron/core/behaviors/` take domain
  objects, never raw string IDs where an object is expected.
- Test fixtures that construct activities use full domain objects as `object_`
  (TB-05-004).

- An activity that introduces an object carries it inline (AKM-02-004).
  A factory whose activity class would accept an id there (a generic `as_Create`,
  or a class that admits a URI for received activities) guards it with
  `require_inline` (`vultron/wire/as2/factories/_inline.py`).

The ratchet `test/architecture/test_introduced_objects_inline.py` classifies every
factory by what it introduces and checks every example activity of an
introducing type (`Create`, `Add`, `Offer`, `Invite`, `Announce`), so a new
factory or example that sends a bare id fails it. Activities built outside the
factories escape it: grep demo and adapter code for a raw `as_*(` activity
constructor or a bare-ID `"object"` literal.

## The Outbox Guard Is a Last Resort, Not a Bridge

`vultron/adapters/driving/fastapi/outbox_delivery.py` raises
`VultronOutboxObjectIntegrityError` when an outbound initiating activity's sealed
body has a bare-string or `Link` `object`. The outbox is a dumb relay
(VM-08-003): it never expands a reference, so code must not count on anything
downstream to fill in a bare ID. If the error fires, fix the activity builder.

## AKM-05: Actor Addressing and Resolution

- **A deliverable `http(s)` URI is enough to address a peer (AKM-05-001).** A
  local `CoreActor` record is enrichment, never a precondition: under per-actor
  storage (ADR-0073) the inviter almost never holds the peer's record, so
  requiring one refuses every cross-node invitee.
- **An actor travels as held, or as an id-and-type actor reference (AKM-05-005,
  AKM-05-017, ADR-0159).** Carry the sender's held profile unchanged; with only the URI,
  carry exactly `id` and `type`. A receiver reads a reference's missing fields as
  unknown and never lets it replace a fuller record (AKM-05-018, AKM-05-019). Not a
  stub: it is the actor case of the typed reference (MV-10-011, ADR-0198). Factories
  take the held record or the URI (`carried_actor`,
  `vultron/wire/as2/factories/_actor.py`); the trigger adapter reads the held record
  first (`_held_actor`), and a bare `CoreActor` minimal peer travels as a reference,
  since its type names no wire actor. Marker tests:
  `test/wire/as2/factories/test_actor_references.py`.
- **Never record or send a value you do not know (AKM-02-006).** A clock-read
  `published`/`updated` or an `inbox`/`outbox` derived from an id is invented: a
  receiver cannot tell it from an asserted value, and a rebuild under the same id
  stops matching (OX-06-002). Leave the field absent. Delivery to a derived
  `{actor}/inbox/` is addressing, used only when no inbox is held (OX-12-010).
- **Only a hosted actor states its own endpoints.** Neither actor model derives
  `inbox`/`outbox` from the id; the node states them for the actor it hosts at
  creation (`hosted_endpoints`, `vultron/core/models/actor.py`), so its published
  profile carries both (ISSUE-3616). A peer record built with no endpoints
  states `published=None, updated=None` too: the base class requires both and
  reads no clock for them (ADR-0176).
- **Actor resolution is the `ResolveActorDetails` Retriever (AKM-05-002).** A
  trigger that names a peer by URI runs the peer-record subtree in its own tree,
  after its lookups and guards (`create_peer_record_tree`,
  `vultron/core/behaviors/actor_resolution_tree.py`; ADR-0207). Reason: a request
  they refuse then records nothing. With no local record, the subtree asks the
  injected `ActorResolutionCallOutBundle` with the peer's URI on `peer_actor_id`.
  On *yes* the capability writes the peer's record to its `resolved_actor:
  CoreActor` output port, and the tree stores it only when its id is the peer's.
  Otherwise, on *no*, *error* or a record of another actor, it stores a minimal
  `CoreActor` holding only the id (AKM-05-001, AKM-02-006). Reason: a record of
  another actor under the peer's id is an invented value. Any other raise, or a
  `RUNNING` return, is the backend's fault and fails the trigger as an internal
  error (BTND-09-004, BT-18-011). The DETERMINISTIC default is `always_succeed_as`
  the declaration: its placeholder record names no peer, so it yields the minimal
  record and logs at INFO. A *no* or an *error* logs a WARNING (AKM-05-016).
- **A source answers through `ActorResolutionPort` (`vultron/core/ports/`).** Give it
  a peer id and it returns that peer's profile, or `None` for *no*.
  `actor_resolution_bundle(port)` builds the bundle. The static adapter returns a
  declared profile and the live one fetches the peer's profile through
  `ActorProfileFetchPort` (`vultron/adapters/driven/actor_resolution.py`). The port
  is synchronous: the live adapter runs the async fetch on its own loop in a daemon
  thread, with one attempt and a wait of 80% of the call-out budget, so a slow
  peer is its *error*, not a seam overrun. It reads the budget at each call, as
  the seam does. A fetched `inbox`/`outbox` meets the profile-URL rule, and a time
  the profile body omits is stored as absent, not stamped from the clock
  (AKM-02-006). Reason: a call-out answers in one tick within that budget
  (BT-18-011, BT-18-015).
- **The live wait holds the bridge's process-wide lock.** The tree run holds
  `BTBridge`'s `RLock` ([bt-integration](bt-integration.md)), so a slow peer
  delays every tree run in the process by up to the wait. Keep the wait a share of
  the call-out budget, never a separate timeout. Reason: the budget is what bounds
  that stall (BT-18-015).
- **The seam lives in the use case's `_prepare()`, not a BT node.** Recording a
  peer changes no protocol-observable state, so BT-15-001 does not apply. The
  backend still runs as a one-tick tree through `BTBridge`, acting as the acting
  actor, so its ports are wired (#2707). Promote it to a BT
  subtree only if a real directory service needs async or blackboard
  interaction; the ADR-0025 bundle factory already supports that without
  changing call sites.
