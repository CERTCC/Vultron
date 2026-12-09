---
title: Adapter Patterns and Boundary Invariants
status: active
kind: guidance
description: >
  Stub-adapter and transport-role naming rules, the boundary ratchet, and how to
  open and cross actor stores. The pipeline and delivery rules are ARCH-04,
  ARCH-19 and OX-12; adapter categories live in notes/architecture-hexagonal.md.
related_specs:
  - specs/outbox.yaml
  - specs/datalayer.yaml
  - specs/architecture.yaml
related_notes:
  - notes/architecture-hexagonal.md
  - notes/outbox.md
  - vultron/core/ports/AGENTS.md
  - vultron/adapters/driven/AGENTS.md
  - notes/inbox-orchestration.md
  - notes/inbox-pipeline.md
relevant_packages:
  - vultron/adapters
  - vultron/adapters/driven
  - vultron/adapters/driving
---

# Adapter Patterns and Boundary Invariants

Adapter categories (driving, driven, connector, wire) and the rule against
mixing directions in one module: `notes/architecture-hexagonal.md` § "Adapter
Categories". Outbound construction goes through driven ports, and the adapter
owns the domain → wire → persist → outbox pipeline (ARCH-04-003, ARCH-20-001).
The outbound delivery stages are ARCH-19; uniform HTTP delivery is OX-12
(ADR-0042).

---

## Adapter Rules

### Stub adapters raise `NotImplementedError`

**Any stub adapter raises `NotImplementedError` when instantiated** (OX-10-004,
OX-11-004). A docstring-only placeholder imports and constructs cleanly, so a
caller wired to it fails silently instead of at startup. The current stubs are
`adapters/driven/prod_http_delivery.py` (signed remote HTTP delivery, OX-10) and
`adapters/driving/shared_inbox.py` (ActivityPub shared-inbox fan-out, OX-11).
Both are transport-only; core never references them.

### Transport-role naming stays explicit

Delivery adapter module and class names state their transport role:
`http_delivery.py` / `HttpDeliveryAdapter` is the sole delivery path (ADR-0042),
and `prod_http_delivery.py` / `ProdHttpDeliveryAdapter` is the signed-remote stub.
`demo_http_delivery.py` is a deprecated re-export shim; import from
`http_delivery` instead. A rename of a transport-role adapter changes
the core ports docs, adapter notes, ADR references and
`docs/reference/codebase/` pages in the same change.

### Architecture boundary ratchet test

`test/architecture/test_core_no_adapter_imports.py` enforces core->adapters
boundary with a ratchet (`KNOWN_VIOLATIONS`) so new violations fail immediately.

---

## DataLayer Scope Boundaries

Store isolation is DL-07 and ARCH-13 (ADR-0073). Each actor's store is its own
SQLite file, named by `actor_slug(actor_id)`, and holds that actor's inbox and
outbox queues too. Open it under `actor.id_`; where a request carries a path
segment, resolve it with `canonical_actor_uri()` first, as `get_actor_dl` does.
A node-wide view enumerates `hosted_actor_ids()` from the node's own deployment.

### Crossing to another actor's store

`clone_for_actor(actor_id)` is the only sanctioned route (DL-07-005), and
`vultron/core/behaviors/store_scope.py::store_for_actor` holds the guard logic
around it so the decision is not re-derived per call site. Pass
`require_same_authority=True` whenever the caller executes or writes as the named
actor: `clone_for_actor` succeeds for any well-formed id, so without the guard a
remote actor's id silently opens a fresh empty local store. With it the call
raises `VultronUnhostedActorError`; nothing runs as an actor this container does
not host (BT-05-005, ADR-0109). Ask `hosts_actor()` first where a remote actor is
a normal topology rather than a fault (CaseActor provisioning).

No separate scope-enforcing protocol is needed: a DataLayer cannot exist
unscoped, so the boundary holds by construction.
